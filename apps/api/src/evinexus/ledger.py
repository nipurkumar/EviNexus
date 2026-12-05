"""Transactional event envelopes for scoped, append-only audit streams."""

import base64
import hmac
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import select

from .auth import AuthError, sign, signing_key
from .authorization import can_access
from .ledger_core import SYSTEM_SCOPE, verify_event_integrity
from .operations_models import AuditCheckpoint, CheckpointHead, LedgerEvent, LedgerStream
from .workspace import Cookie, Cursor, Limit, Order, Page, authorized, paginate, scoped_case

router = APIRouter(prefix="/api/v1")


def invalid_ledger():
    return AuthError(503, "SERVICE_UNAVAILABLE", "Ledger record verification failed")


class LedgerView(BaseModel):
    id: UUID
    stream_id: UUID
    sequence: str
    event_type: str
    occurred_at: datetime
    previous_sha256: str
    sha256: str
    canonical_base64: str


class CheckpointView(BaseModel):
    id: UUID
    stream_id: UUID
    external_ref: str
    manifest_sha256: str
    sequence: str
    head_sha256: str
    key_id: str
    issued_at: datetime


def verify_scoped_event(row, *, kind, scope_id, deployment_id):
    try:
        verify_event_integrity(row, kind=kind, scope_id=scope_id, deployment_id=deployment_id)
    except ValueError:
        raise invalid_ledger() from None


def view_event(row, *, kind, scope_id, deployment_id):
    verify_scoped_event(row, kind=kind, scope_id=scope_id, deployment_id=deployment_id)
    return LedgerView(
        id=row.id,
        stream_id=row.stream_id,
        sequence=str(row.sequence),
        event_type=row.event_type,
        occurred_at=row.occurred_at,
        previous_sha256=row.previous_digest.hex(),
        sha256=row.digest.hex(),
        canonical_base64=base64.b64encode(row.canonical_bytes).decode(),
    )


def stream_id(db, kind, scope):
    return db.scalar(
        select(LedgerStream.id).where(LedgerStream.kind == kind, LedgerStream.scope_id == scope)
    )


def event_page(db, request, user, kind, scope_id, limit, cursor, sort, *, event_type=None):
    stream = stream_id(db, kind, scope_id)
    if not stream:
        return Page[LedgerView](items=[], next_cursor=None)
    deployment_id = stream if kind == "SYSTEM" else stream_id(db, "SYSTEM", SYSTEM_SCOPE)
    scope = f"{user.id}:{stream}:{sort}:{event_type}"
    key = signing_key(request.app.state.settings)
    query = select(LedgerEvent).where(LedgerEvent.stream_id == stream)
    if event_type is not None:
        query = query.where(LedgerEvent.event_type == event_type)
    if cursor:
        try:
            point, mac = cursor.split(".")
            if not hmac.compare_digest(sign(key, "ledger-page", f"{scope}:{point}").hex(), mac):
                raise ValueError
            sequence = int(point)
        except ValueError:
            raise AuthError(400, "INVALID_CURSOR", "Invalid ledger cursor") from None
        query = query.where(
            LedgerEvent.sequence < sequence if sort == "newest" else LedgerEvent.sequence > sequence
        )
    query = query.order_by(
        LedgerEvent.sequence.desc() if sort == "newest" else LedgerEvent.sequence
    )
    rows = db.scalars(query.limit(limit + 1)).all()
    next_cursor = None
    if len(rows) > limit:
        point = str(rows[limit - 1].sequence)
        next_cursor = f"{point}.{sign(key, 'ledger-page', f'{scope}:{point}').hex()}"
    return Page[LedgerView](
        items=[
            view_event(row, kind=kind, scope_id=scope_id, deployment_id=deployment_id)
            for row in rows[:limit]
        ],
        next_cursor=next_cursor,
    )


@router.get("/cases/{caseId}/audit-events", operation_id="listCaseAudit")
def case_audit(
    caseId: UUID,
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
) -> Page[LedgerView]:
    with authorized(request, cookie) as (db, _, user):
        scoped_case(db, user.id, caseId, "audit.read")
        return event_page(db, request, user, "CASE", caseId, limit, cursor, sort)


@router.get("/admin/audit-events", operation_id="listSystemAudit")
def system_audit(
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
) -> Page[LedgerView]:
    with authorized(request, cookie) as (db, _, user):
        if not can_access(db, user.id, "account.manage"):
            raise AuthError(403, "FORBIDDEN", "Permission denied")
        return event_page(db, request, user, "SYSTEM", SYSTEM_SCOPE, limit, cursor, sort)


@router.get("/cases/{caseId}/audit-checkpoints", operation_id="listCaseCheckpoints")
def case_checkpoints(
    caseId: UUID,
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
) -> Page[CheckpointView]:
    with authorized(request, cookie) as (db, _, user):
        scoped_case(db, user.id, caseId, "audit.read")
        record = db.scalar(
            select(LedgerStream).where(LedgerStream.kind == "CASE", LedgerStream.scope_id == caseId)
        )
        if record is None:
            return Page[CheckpointView](items=[], next_cursor=None)
        stream = record.id
        if record.last_sequence:
            first_event = db.scalar(
                select(LedgerEvent).where(
                    LedgerEvent.stream_id == stream, LedgerEvent.sequence == 1
                )
            )
            if first_event is None:
                raise invalid_ledger()
            verify_scoped_event(
                first_event,
                kind="CASE",
                scope_id=caseId,
                deployment_id=stream_id(db, "SYSTEM", SYSTEM_SCOPE),
            )
        query = select(AuditCheckpoint).join(
            CheckpointHead, CheckpointHead.checkpoint_id == AuditCheckpoint.id
        )
        query = query.where(CheckpointHead.stream_id == stream)

        def project(row):
            head = db.get(CheckpointHead, (row.id, stream))
            if head.sequence > record.last_sequence:
                raise invalid_ledger()
            return CheckpointView(
                id=row.id,
                stream_id=stream,
                external_ref=row.external_ref,
                manifest_sha256=row.manifest_digest.hex(),
                sequence=str(head.sequence),
                head_sha256=head.head_digest.hex(),
                key_id=row.key_id,
                issued_at=row.issued_at,
            )

        return paginate(
            db,
            request,
            query,
            user.id,
            CheckpointView,
            (AuditCheckpoint.issued_at, AuditCheckpoint.id),
            limit,
            cursor,
            sort,
            None,
            project=project,
        )
