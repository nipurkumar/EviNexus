"""Case-scoped custody proposals, decisions and history."""

from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from .auth import FRESH, AuthError
from .authorization import can_access
from .evidence import evidence_in_case
from .ledger import LedgerView, event_page
from .ledger_core import append, case_event
from .operations_models import CustodyHolder, CustodyTransfer
from .preservation_models import Publication
from .workspace import (
    CSRF,
    Cookie,
    Cursor,
    Key,
    Limit,
    Order,
    Page,
    Reason,
    Version,
    authorized,
    command_result,
    conflict,
    paginate,
    receipt,
    require_version,
    unavailable,
)

router = APIRouter(prefix="/api/v1")
TransferState = Literal["PROPOSED", "ACCEPTED", "DECLINED", "CANCELLED", "EXPIRED"]


class TransferInput(Reason):
    recipient_id: UUID


class TransferDecision(Reason):
    action: Literal["accept", "decline", "cancel", "approve_recovery"]


class TransferView(BaseModel):
    model_config = ConfigDict(from_attributes=True, validate_by_name=True)
    id: UUID
    created_at: datetime
    version: int = Field(validation_alias="row_version")
    evidence_id: UUID
    from_user_id: UUID
    to_user_id: UUID
    state: TransferState
    recovery: bool
    recovery_approved_at: datetime | None
    expires_at: datetime
    decided_at: datetime | None


def holder(db, evidence_id):
    current = db.get(CustodyHolder, evidence_id)
    if current:
        return current.user_id
    publication = db.get(Publication, evidence_id)
    return publication.accepted_by if publication else None


def transfer_event(db, request, case_id, actor, row, event, reason):
    payload = {
        "evidence_id": str(row.evidence_id),
        "transfer_id": str(row.id),
        "from_user_id": str(row.from_user_id),
        "to_user_id": str(row.to_user_id),
        "state": row.state,
    }
    append(
        db,
        "CUSTODY",
        row.evidence_id,
        event,
        request.state.correlation_id,
        actor,
        **payload,
        reason=reason,
    )
    case_event(db, request, case_id, event, actor, **payload)


def propose(evidence_id, body, request, response, cookie, csrf, key, recovery):
    with authorized(request, cookie, csrf, mutation=True, also_lock=body.recipient_id) as (
        db,
        _,
        user,
    ):
        evidence, case = evidence_in_case(db, user.id, evidence_id, "custody.transfer", lock=True)
        entry, replay = receipt(db, request, user.id, evidence.id, key, body)
        if replay:
            return command_result(entry, True, response, TransferView)
        current = holder(db, evidence_id)
        if (
            case.state != "OPEN"
            or evidence.state != "AVAILABLE"
            or not current
            or current == body.recipient_id
        ):
            raise conflict()
        holder_has_access = can_access(db, current, "custody.transfer", case_id=case.id)
        if recovery and holder_has_access or not recovery and current != user.id:
            raise AuthError(403, "FORBIDDEN", "Holder authorization is required")
        if not can_access(db, body.recipient_id, "custody.transfer", case_id=case.id):
            raise AuthError(409, "STATE_CONFLICT", "Recipient is ineligible")
        now = datetime.now(UTC)
        existing = db.scalar(
            select(CustodyTransfer).where(
                CustodyTransfer.evidence_id == evidence.id,
                CustodyTransfer.state == "PROPOSED",
            )
        )
        if existing:
            if existing.expires_at > now:
                raise conflict()
            existing.state, existing.decided_at = "EXPIRED", now
            existing.row_version += 1
            transfer_event(
                db,
                request,
                case.id,
                user.id,
                existing,
                "CUSTODY_EXPIRED",
                "Decision deadline passed",
            )
            db.flush()
        row = CustodyTransfer(
            evidence_id=evidence_id,
            from_user_id=current,
            to_user_id=body.recipient_id,
            proposed_by=user.id,
            recovery=recovery,
            expires_at=now + timedelta(days=1),
        )
        db.add(row)
        db.flush()
        transfer_event(db, request, case.id, user.id, row, "CUSTODY_PROPOSED", body.reason)
        return command_result(entry, False, response, TransferView, row)


@router.post(
    "/evidence/{evidenceId}/custody-transfers", status_code=201, operation_id="proposeTransfer"
)
def propose_transfer(
    evidenceId: UUID,
    body: TransferInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
) -> TransferView:
    return propose(evidenceId, body, request, response, cookie, csrf, key, False)


@router.post(
    "/evidence/{evidenceId}/custody-recoveries", status_code=201, operation_id="proposeRecovery"
)
def propose_recovery(
    evidenceId: UUID,
    body: TransferInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
) -> TransferView:
    return propose(evidenceId, body, request, response, cookie, csrf, key, True)


def related_users(db, transfer_id):
    transfer = db.get(CustodyTransfer, transfer_id)
    if not transfer:
        return ()
    return tuple(
        {
            x
            for x in (
                transfer.from_user_id,
                transfer.to_user_id,
                transfer.proposed_by,
                transfer.recovery_approver_id,
            )
            if x
        }
    )


@router.post("/custody-transfers/{transferId}/decisions", operation_id="decideTransfer")
def decide(
    transferId: UUID,
    body: TransferDecision,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
    version: Version = None,
) -> TransferView:
    with authorized(
        request, cookie, csrf, mutation=True, also_lock=lambda db: related_users(db, transferId)
    ) as (db, session, user):
        transfer = db.get(CustodyTransfer, transferId)
        if not transfer:
            raise unavailable()
        permission = (
            "quarantine.approve" if body.action == "approve_recovery" else "custody.transfer"
        )
        evidence, case = evidence_in_case(db, user.id, transfer.evidence_id, permission, lock=True)
        db.refresh(transfer)
        entry, replay = receipt(db, request, user.id, case.id, key, body, version)
        if replay:
            return command_result(entry, True, response, TransferView)
        require_version(transfer, version)
        now = datetime.now(UTC)
        if (
            case.state != "OPEN"
            or evidence.state != "AVAILABLE"
            or (
                transfer.state != "PROPOSED"
                or transfer.expires_at <= now
                or holder(db, evidence.id) != transfer.from_user_id
            )
        ):
            raise conflict()
        if body.action == "approve_recovery":
            if (
                not transfer.recovery
                or transfer.recovery_approved_at
                or now - session.authenticated_at >= FRESH
                or user.id in {transfer.from_user_id, transfer.to_user_id, transfer.proposed_by}
                or can_access(db, transfer.from_user_id, "custody.transfer", case_id=case.id)
            ):
                raise AuthError(403, "FORBIDDEN", "Recovery approval is unavailable")
            transfer.recovery_approver_id = user.id
            transfer.recovery_approved_at = now
            event = "CUSTODY_RECOVERY_APPROVED"
        else:
            expected = transfer.proposed_by if body.action == "cancel" else transfer.to_user_id
            if user.id != expected:
                raise AuthError(403, "FORBIDDEN", "Transfer authority required")
            if body.action == "accept":
                previous = can_access(
                    db, transfer.from_user_id, "custody.transfer", case_id=case.id
                )
                if transfer.recovery:
                    if (
                        previous
                        or not transfer.recovery_approver_id
                        or not can_access(
                            db,
                            transfer.recovery_approver_id,
                            "quarantine.approve",
                            case_id=case.id,
                        )
                        or not can_access(
                            db, transfer.proposed_by, "custody.transfer", case_id=case.id
                        )
                    ):
                        raise conflict()
                elif not previous:
                    raise conflict()
                current = db.get(CustodyHolder, evidence.id)
                if current:
                    current.user_id = user.id
                else:
                    db.add(CustodyHolder(evidence_id=evidence.id, user_id=user.id))
                evidence.row_version += 1
            transfer.state = {"accept": "ACCEPTED", "decline": "DECLINED", "cancel": "CANCELLED"}[
                body.action
            ]
            transfer.decided_at = now
            event = f"CUSTODY_{transfer.state}"
        transfer.row_version += 1
        transfer_event(db, request, case.id, user.id, transfer, event, body.reason)
        return command_result(entry, False, response, TransferView, transfer)


@router.get("/evidence/{evidenceId}/custody-transfers", operation_id="listTransfers")
def transfers(
    evidenceId: UUID,
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
    state: TransferState | None = None,
) -> Page[TransferView]:
    with authorized(request, cookie) as (db, _, user):
        evidence_in_case(db, user.id, evidenceId, "custody.read")
        query = select(CustodyTransfer).where(CustodyTransfer.evidence_id == evidenceId)
        now = datetime.now(UTC)
        expired = (CustodyTransfer.state == "PROPOSED") & (CustodyTransfer.expires_at <= now)
        if state == "EXPIRED":
            query = query.where(expired | (CustodyTransfer.state == state))
        elif state == "PROPOSED":
            query = query.where(~expired, CustodyTransfer.state == state)
        elif state:
            query = query.where(CustodyTransfer.state == state)

        def project(row):
            view = TransferView.model_validate(row)
            if row.state == "PROPOSED" and row.expires_at <= now:
                view.state = "EXPIRED"
            return view

        return paginate(
            db,
            request,
            query,
            user.id,
            TransferView,
            (CustodyTransfer.created_at, CustodyTransfer.id),
            limit,
            cursor,
            sort,
            state,
            project=project,
        )


@router.get("/evidence/{evidenceId}/custody-events", operation_id="listCustodyEvents")
def custody_events(
    evidenceId: UUID,
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
) -> Page[LedgerView]:
    with authorized(request, cookie) as (db, _, user):
        evidence_in_case(db, user.id, evidenceId, "custody.read")
        return event_page(db, request, user, "CUSTODY", evidenceId, limit, cursor, sort)
