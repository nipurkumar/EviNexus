"""Immutable investigation report snapshots and scoped attachment rendering."""

import hashlib
import json
from datetime import UTC, datetime
from html import escape
from uuid import UUID

import rfc8785
from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .auth import AuthError
from .authorization import can_access
from .evidence import evidence_projection
from .jobs import job_view, save_result
from .ledger_core import case_event
from .operations_models import Finding, OperationalJob, Report, ReportVersion
from .preservation_models import Evidence
from .processing_outputs import FindingView, findings_query
from .workspace import (
    CSRF,
    Cookie,
    Cursor,
    Input,
    Key,
    Limit,
    Order,
    Page,
    Version,
    authorized,
    command_result,
    conflict,
    paginate,
    receipt,
    require_version,
    scoped_case,
    unavailable,
)

router = APIRouter(prefix="/api/v1")


class DraftInput(Input):
    title: str = Field(min_length=1, max_length=200)
    narrative: str = Field(min_length=1, max_length=12000)
    limitations: str = Field(min_length=1, max_length=4000)


class PublishInput(Input):
    evidence_ids: list[UUID] = Field(min_length=1, max_length=100)


class ReportBase(BaseModel):
    id: UUID
    created_at: datetime
    version: int
    case_id: UUID
    title: str


class ReportView(ReportBase):
    latest_version: int | None


class DraftView(ReportBase):
    narrative: str
    limitations: str


class VersionView(BaseModel):
    id: UUID
    created_at: datetime
    report_id: UUID
    number: int
    sha256: str
    published_at: datetime


def metadata(report):
    return {
        "id": report.id,
        "created_at": report.created_at,
        "version": report.row_version,
        "case_id": report.case_id,
        "title": report.title,
    }


def head(db, report_id):
    return db.scalar(
        select(func.max(ReportVersion.number)).where(ReportVersion.report_id == report_id)
    )


def visible_report(db, reporter, report_id, *, edit=False, lock=False):
    report = db.get(Report, report_id)
    if not report:
        raise unavailable()
    permission = "report.publish" if edit else "report.read"
    case = scoped_case(db, reporter.id, report.case_id, permission, lock=lock)
    if lock:
        db.refresh(report, with_for_update=True)
    return report, case


def version_view(row):
    return VersionView(
        id=row.id,
        created_at=row.published_at,
        report_id=row.report_id,
        number=row.number,
        sha256=row.digest.hex(),
        published_at=row.published_at,
    )


@router.get("/cases/{caseId}/reports", operation_id="listReports")
def reports(
    caseId: UUID,
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
) -> Page[ReportView]:
    with authorized(request, cookie) as (db, _, user):
        scoped_case(db, user.id, caseId, "report.read")
        query = select(Report).where(Report.case_id == caseId)
        drafts_visible = can_access(db, user.id, "report.publish", case_id=caseId)
        if not drafts_visible:
            query = query.where(
                select(ReportVersion.id).where(ReportVersion.report_id == Report.id).exists()
            )

        def project(row):
            version = head(db, row.id)
            base = metadata(row)
            if not drafts_visible:
                published = db.scalar(
                    select(ReportVersion).where(
                        ReportVersion.report_id == row.id,
                        ReportVersion.number == version,
                    )
                )
                base["title"] = stored_snapshot(published)["report"]["title"]
                base["version"] = version
            return ReportView(**base, latest_version=version)

        return paginate(
            db,
            request,
            query,
            user.id,
            ReportView,
            (Report.created_at, Report.id),
            limit,
            cursor,
            sort,
            None,
            project=project,
        )


@router.post("/cases/{caseId}/reports", status_code=201, operation_id="createReport")
def create_report(
    caseId: UUID,
    body: DraftInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
) -> ReportView:
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        case = scoped_case(db, user.id, caseId, "report.publish", lock=True)
        entry, replay = receipt(db, request, user.id, caseId, key, body)
        if replay:
            return command_result(entry, True, response, ReportView)
        if case.state != "OPEN":
            raise conflict()
        row = Report(case_id=case.id, created_by=user.id, **body.model_dump())
        db.add(row)
        db.flush()
        case_event(db, request, caseId, "REPORT_DRAFT_CREATED", user.id, report_id=str(row.id))
        response.headers["ETag"] = f'"{row.row_version}"'
        view = save_result(
            entry,
            ReportView(**metadata(row), latest_version=None),
            response,
            f"/api/v1/reports/{row.id}/draft",
        )
        entry.response = {
            **entry.response,
            "headers": {**entry.response["headers"], "ETag": response.headers["ETag"]},
        }
        return view


@router.get("/reports/{reportId}/draft", operation_id="getReportDraft")
def report_draft(reportId: UUID, request: Request, response: Response, cookie: Cookie) -> DraftView:
    with authorized(request, cookie) as (db, _, user):
        report, _ = visible_report(db, user, reportId, edit=True)
        response.headers["ETag"] = f'"{report.row_version}"'
        return DraftView(
            **metadata(report), narrative=report.narrative, limitations=report.limitations
        )


@router.put("/reports/{reportId}/draft", operation_id="editReportDraft")
def edit_draft(
    reportId: UUID,
    body: DraftInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    version: Version = None,
) -> DraftView:
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        report, case = visible_report(db, user, reportId, edit=True, lock=True)
        require_version(report, version)
        if case.state != "OPEN":
            raise conflict()
        report.title, report.narrative, report.limitations = (
            body.title,
            body.narrative,
            body.limitations,
        )
        report.row_version += 1
        case_event(db, request, case.id, "REPORT_DRAFT_EDITED", user.id, report_id=str(report.id))
        response.headers["ETag"] = f'"{report.row_version}"'
        return DraftView(
            **metadata(report), narrative=report.narrative, limitations=report.limitations
        )


def snapshot_evidence(db, evidence):
    latest = db.scalar(
        select(OperationalJob)
        .where(
            OperationalJob.kind == "INTEGRITY",
            OperationalJob.evidence_id == evidence.id,
            OperationalJob.state == "COMPLETE",
        )
        .order_by(OperationalJob.finished_at.desc(), OperationalJob.id.desc())
        .limit(1)
    )
    captured = []
    remaining = 8192
    for row in db.scalars(
        findings_query(evidence.id).order_by(Finding.job_id, Finding.ordinal).limit(65)
    ):
        finding = FindingView.model_validate(row).model_dump(mode="json")
        remaining -= len(rfc8785.dumps(finding))
        if remaining < 0 or len(captured) >= 64:
            break
        captured.append(finding)
    return {
        **evidence_projection(db, evidence).model_dump(mode="json"),
        "integrity_check": job_view(db, latest).model_dump(mode="json") if latest else None,
        "findings": captured,
        "findings_truncated": remaining < 0 or len(captured) >= 64,
    }


@router.post("/reports/{reportId}/versions", status_code=201, operation_id="publishReport")
def publish_report(
    reportId: UUID,
    body: PublishInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
    version: Version = None,
) -> VersionView:
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        report, case = visible_report(db, user, reportId, edit=True, lock=True)
        entry, replay = receipt(db, request, user.id, case.id, key, body, version)
        if replay:
            return command_result(entry, True, response, VersionView)
        require_version(report, version)
        if case.state != "OPEN" or len(set(body.evidence_ids)) != len(body.evidence_ids):
            raise conflict()
        records = db.scalars(
            select(Evidence)
            .where(
                Evidence.id.in_(body.evidence_ids),
                Evidence.case_id == case.id,
            )
            .order_by(Evidence.id)
        ).all()
        if len(records) != len(body.evidence_ids):
            raise unavailable()
        number = (head(db, report.id) or 0) + 1
        snapshot = rfc8785.dumps(
            {
                "schema_version": 1,
                "report_id": str(report.id),
                "number": number,
                "report": {
                    "title": report.title,
                    "narrative": report.narrative,
                    "limitations": report.limitations,
                },
                "evidence": [snapshot_evidence(db, record) for record in records],
                "processing_limitations": "Findings reflect published jobs at snapshot time, with up to 64 findings and 8 KiB per evidence item. An empty list means no findings were captured.",
            }
        )
        row = ReportVersion(
            report_id=report.id,
            number=number,
            published_by=user.id,
            published_at=datetime.now(UTC),
            snapshot=snapshot,
            digest=hashlib.sha256(snapshot).digest(),
        )
        db.add(row)
        db.flush()
        report.row_version += 1
        case_event(
            db,
            request,
            case.id,
            "REPORT_PUBLISHED",
            user.id,
            report_id=str(report.id),
            number=number,
        )
        return save_result(
            entry, version_view(row), response, f"/api/v1/reports/{report.id}/versions/{number}"
        )


@router.get("/reports/{reportId}/versions", operation_id="listReportVersions")
def versions(
    reportId: UUID,
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
) -> Page[VersionView]:
    with authorized(request, cookie) as (db, _, user):
        report, case = visible_report(db, user, reportId)
        if not head(db, report.id) and not can_access(
            db, user.id, "report.publish", case_id=case.id
        ):
            raise unavailable()
        query = select(ReportVersion).where(ReportVersion.report_id == report.id)
        return paginate(
            db,
            request,
            query,
            user.id,
            VersionView,
            (ReportVersion.published_at, ReportVersion.id),
            limit,
            cursor,
            sort,
            None,
            project=version_view,
        )


def get_version(db, report, number):
    row = db.scalar(
        select(ReportVersion).where(
            ReportVersion.report_id == report.id, ReportVersion.number == number
        )
    )
    if row is None:
        raise unavailable()
    return row


@router.get("/reports/{reportId}/versions/{version}", operation_id="getReportVersion")
def report_version(reportId: UUID, version: int, request: Request, cookie: Cookie) -> VersionView:
    with authorized(request, cookie) as (db, _, user):
        report, _ = visible_report(db, user, reportId)
        return version_view(get_version(db, report, version))


def stored_snapshot(row):
    if hashlib.sha256(row.snapshot).digest() != row.digest:
        raise AuthError(503, "SERVICE_UNAVAILABLE", "Report snapshot verification failed")
    return json.loads(row.snapshot)


@router.get(
    "/reports/{reportId}/versions/{version}/download",
    response_class=HTMLResponse,
    operation_id="downloadReport",
)
def download_report(reportId: UUID, version: int, request: Request, cookie: Cookie):
    with authorized(request, cookie) as (db, _, user):
        report, case = visible_report(db, user, reportId)
        row = get_version(db, report, version)
        snapshot = stored_snapshot(row)
        case_event(
            db,
            request,
            case.id,
            "REPORT_DOWNLOAD_AUTHORIZED",
            user.id,
            report_id=str(report.id),
            number=version,
        )
    fields = snapshot["report"]
    title, narrative, limitations = (
        escape(fields[name]) for name in ("title", "narrative", "limitations")
    )
    evidence = escape(json.dumps(snapshot["evidence"], indent=2, ensure_ascii=False))
    processing = escape(snapshot["processing_limitations"])
    return HTMLResponse(
        f'<!doctype html><html lang="en"><meta charset="utf-8"><title>{title}</title>'
        f"<h1>{title}</h1><h2>Narrative</h2><pre>{narrative}</pre><h2>Limitations</h2><pre>{limitations}</pre>"
        f"<p>{processing}</p><h2>Evidence and integrity observations</h2><pre>{evidence}</pre></html>",
        headers={
            "Content-Disposition": f'attachment; filename="report-v{version}.html"',
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )
