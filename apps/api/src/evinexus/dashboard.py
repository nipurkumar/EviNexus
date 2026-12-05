"""Server-side command center aggregates over the caller's current permissions."""

from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import func, select

from .authorization import access_query
from .models import Case, Investigation
from .operations_models import OperationalJob
from .preservation_models import Evidence
from .workspace import Cookie, authorized, investigation_scope, scoped_case

router = APIRouter(prefix="/api/v1")


class DashboardSummary(BaseModel):
    investigations: int
    cases: int
    evidence: dict[str, int]
    latest_integrity: dict[str, int]
    analysis: dict[str, int]


class CaseAccess(BaseModel):
    permissions: list[str]


@router.get("/cases/{caseId}/access", operation_id="getCaseAccess")
def case_access(caseId: UUID, request: Request, cookie: Cookie) -> CaseAccess:
    with authorized(request, cookie) as (db, _, user):
        scoped_case(db, user.id, caseId)
        values = db.scalars(access_query(user.id, None, caseId).distinct()).all()
        return CaseAccess(permissions=sorted(values))


@router.get("/dashboard/summary", operation_id="getDashboardSummary")
def dashboard(request: Request, cookie: Cookie) -> DashboardSummary:
    with authorized(request, cookie) as (db, _, user):
        investigations = db.scalar(
            select(func.count()).select_from(Investigation).where(investigation_scope(user.id))
        )
        cases = db.scalar(
            select(func.count())
            .select_from(Case)
            .where(
                access_query(user.id, "case.read", Case.id).correlate(Case).exists(),
            )
        )
        evidence = dict(
            db.execute(
                select(Evidence.state, func.count())
                .where(
                    access_query(user.id, "evidence.read", Evidence.case_id)
                    .correlate(Evidence)
                    .exists(),
                )
                .group_by(Evidence.state)
            ).all()
        )
        completed = (
            select(OperationalJob.evidence_id, OperationalJob.outcome)
            .join(
                Evidence,
                Evidence.id == OperationalJob.evidence_id,
            )
            .where(
                OperationalJob.kind == "INTEGRITY",
                OperationalJob.state == "COMPLETE",
                OperationalJob.outcome.is_not(None),
                access_query(user.id, "integrity.read", Evidence.case_id)
                .correlate(Evidence)
                .exists(),
            )
            .distinct(OperationalJob.evidence_id)
            .order_by(
                OperationalJob.evidence_id,
                OperationalJob.finished_at.desc().nulls_last(),
                OperationalJob.id.desc(),
            )
            .subquery()
        )
        latest = dict(
            db.execute(
                select(completed.c.outcome, func.count()).group_by(completed.c.outcome)
            ).all()
        )
        jobs = dict(
            db.execute(
                select(OperationalJob.state, func.count())
                .join(
                    Evidence,
                    Evidence.id == OperationalJob.evidence_id,
                )
                .where(
                    OperationalJob.kind == "ANALYSIS",
                    access_query(user.id, "analysis.read", Evidence.case_id)
                    .correlate(Evidence)
                    .exists(),
                )
                .group_by(OperationalJob.state)
            ).all()
        )
        return DashboardSummary(
            investigations=investigations,
            cases=cases,
            evidence=evidence,
            latest_integrity=latest,
            analysis=jobs,
        )
