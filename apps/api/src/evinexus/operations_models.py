"""Operational records for custody, audit, reports, retention and verification."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Created, Identity, Versioned


class LedgerStream(Identity, Base):
    __tablename__ = "ledger_streams"
    __table_args__ = (
        UniqueConstraint("kind", "scope_id"),
        CheckConstraint("kind IN ('SYSTEM','CASE','CUSTODY')", name="kind"),
        CheckConstraint("last_sequence >= 0 AND octet_length(last_digest) = 32", name="head"),
    )
    kind: Mapped[str] = mapped_column(String(8))
    scope_id: Mapped[UUID] = mapped_column()
    last_sequence: Mapped[int] = mapped_column(BigInteger)
    last_digest: Mapped[bytes] = mapped_column(LargeBinary)


class LedgerEvent(Identity, Base):
    __tablename__ = "ledger_events"
    __table_args__ = (
        UniqueConstraint("stream_id", "sequence"),
        CheckConstraint(
            "sequence > 0 AND octet_length(previous_digest) = 32 AND octet_length(digest) = 32",
            name="chain",
        ),
    )
    stream_id: Mapped[UUID] = mapped_column(ForeignKey("ledger_streams.id"))
    sequence: Mapped[int] = mapped_column(BigInteger)
    event_type: Mapped[str] = mapped_column(String(48))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    correlation_id: Mapped[UUID] = mapped_column()
    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    previous_digest: Mapped[bytes] = mapped_column(LargeBinary)
    digest: Mapped[bytes] = mapped_column(LargeBinary)
    canonical_bytes: Mapped[bytes] = mapped_column(LargeBinary)


class AuditCheckpoint(Identity, Base):
    __tablename__ = "audit_checkpoints"
    external_ref: Mapped[str] = mapped_column(String(512), unique=True)
    manifest_digest: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    signature: Mapped[bytes] = mapped_column(LargeBinary)
    key_id: Mapped[str] = mapped_column(String(80))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CheckpointHead(Base):
    __tablename__ = "checkpoint_heads"
    checkpoint_id: Mapped[UUID] = mapped_column(
        ForeignKey("audit_checkpoints.id"), primary_key=True
    )
    stream_id: Mapped[UUID] = mapped_column(
        ForeignKey("ledger_streams.id"), primary_key=True, index=True
    )
    sequence: Mapped[int] = mapped_column(BigInteger)
    head_digest: Mapped[bytes] = mapped_column(LargeBinary)


class CustodyHolder(Base):
    __tablename__ = "custody_holders"
    evidence_id: Mapped[UUID] = mapped_column(
        ForeignKey("evidence_publications.evidence_id"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


class CustodyTransfer(Identity, Created, Versioned, Base):
    __tablename__ = "custody_transfers"
    __table_args__ = (
        Index(
            "uq_proposed_transfer",
            "evidence_id",
            unique=True,
            postgresql_where=text("state = 'PROPOSED'"),
        ),
        CheckConstraint(
            "state IN ('PROPOSED','ACCEPTED','DECLINED','CANCELLED','EXPIRED')", name="state"
        ),
        CheckConstraint("from_user_id <> to_user_id", name="different_users"),
    )
    evidence_id: Mapped[UUID] = mapped_column(
        ForeignKey("evidence_publications.evidence_id"), index=True
    )
    from_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    to_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    proposed_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    state: Mapped[str] = mapped_column(String(12), server_default="PROPOSED")
    recovery: Mapped[bool] = mapped_column(default=False)
    recovery_approver_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    recovery_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OperationalJob(Identity, Created, Base):
    __tablename__ = "operational_jobs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["attempt_id", "evidence_id"],
            ["evidence_objects.attempt_id", "evidence_objects.evidence_id"],
        ),
        CheckConstraint("kind IN ('INTEGRITY','ANALYSIS')", name="kind"),
        CheckConstraint(
            "state IN ('QUEUED','RUNNING','RETRY_WAIT','COMPLETE','FAILED','CANCELLED','SUCCEEDED','UNSUPPORTED')",
            name="state",
        ),
        Index(
            "uq_active_operational_job",
            "kind",
            "evidence_id",
            "attempt_id",
            unique=True,
            postgresql_where=text("state IN ('QUEUED','RUNNING','RETRY_WAIT')"),
        ),
        Index("ix_operational_job_due", "kind", "available_at"),
    )
    kind: Mapped[str] = mapped_column(String(10))
    evidence_id: Mapped[UUID] = mapped_column(index=True)
    attempt_id: Mapped[UUID] = mapped_column()
    requested_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    correlation_id: Mapped[UUID] = mapped_column()
    state: Mapped[str] = mapped_column(String(12), server_default="QUEUED")
    attempts: Mapped[int] = mapped_column(BigInteger, server_default="0")
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fence: Mapped[UUID | None] = mapped_column()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(String(16))
    observed_sha256: Mapped[bytes | None] = mapped_column(LargeBinary)
    observed_size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    failure_code: Mapped[str | None] = mapped_column(String(32))
    analysis_config_sha256: Mapped[str | None] = mapped_column(String(64))
    analysis_diagnostics: Mapped[dict | None] = mapped_column(JSONB)
    retry_after_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Report(Identity, Created, Versioned, Base):
    __tablename__ = "reports"
    case_id: Mapped[UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(200))
    narrative: Mapped[str] = mapped_column(Text)
    limitations: Mapped[str] = mapped_column(Text)


class ReportVersion(Identity, Base):
    __tablename__ = "report_versions"
    __table_args__ = (
        UniqueConstraint("report_id", "number"),
        CheckConstraint("octet_length(digest) = 32", name="digest"),
    )
    report_id: Mapped[UUID] = mapped_column(ForeignKey("reports.id"))
    number: Mapped[int] = mapped_column(BigInteger)
    published_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    snapshot: Mapped[bytes] = mapped_column(LargeBinary)
    digest: Mapped[bytes] = mapped_column(LargeBinary)


class RetentionPolicy(Identity, Created, Base):
    __tablename__ = "retention_policies"
    __table_args__ = (UniqueConstraint("code", "revision"),)
    code: Mapped[str] = mapped_column(String(64))
    revision: Mapped[int] = mapped_column(BigInteger)
    review_interval_days: Mapped[int] = mapped_column(BigInteger)
    description: Mapped[str] = mapped_column(Text)


class CaseRetention(Versioned, Base):
    __tablename__ = "case_retention"
    case_id: Mapped[UUID] = mapped_column(ForeignKey("cases.id"), primary_key=True)
    policy_id: Mapped[UUID] = mapped_column(ForeignKey("retention_policies.id"))
    review_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CaseHold(Identity, Created, Base):
    __tablename__ = "case_holds"
    case_id: Mapped[UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    reason: Mapped[str] = mapped_column(String(1000))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ArchiveApproval(Base):
    __tablename__ = "archive_approvals"
    incident_id: Mapped[UUID] = mapped_column(ForeignKey("evidence_incidents.id"), primary_key=True)
    case_version: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    auditor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class QuarantineReview(Identity, Created, Base):
    __tablename__ = "quarantine_reviews"
    incident_id: Mapped[UUID] = mapped_column(ForeignKey("evidence_incidents.id"), index=True)
    reviewer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(String(1000))
    approver_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    job_id: Mapped[UUID | None] = mapped_column(ForeignKey("operational_jobs.id"), unique=True)


class Finding(Identity, Base):
    __tablename__ = "findings"
    __table_args__ = (
        UniqueConstraint("job_id", "ordinal"),
        CheckConstraint("ordinal >= 1 AND schema_version >= 1", name="ordering"),
        CheckConstraint(
            "kind IN ('signature','mime','exif','pdf_metadata','duplicate','image_metadata','office_metadata')",
            name="kind",
        ),
        CheckConstraint(
            "jsonb_typeof(fields) = 'array' AND jsonb_array_length(fields) <= 64", name="fields"
        ),
    )
    job_id: Mapped[UUID] = mapped_column(ForeignKey("operational_jobs.id"))
    ordinal: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(String(16))
    schema_version: Mapped[int] = mapped_column(BigInteger)
    fields: Mapped[list] = mapped_column(JSONB)


class DerivedArtifact(Identity, Created, Base):
    __tablename__ = "derived_artifacts"
    __table_args__ = (
        UniqueConstraint("storage_namespace", "bucket", "object_key", "version_id"),
        CheckConstraint(
            "octet_length(sha256) = 32 AND size_bytes BETWEEN 0 AND 268435456", name="bytes"
        ),
        CheckConstraint("version_id <> '' AND version_id <> 'null'", name="version"),
        Index("ix_derived_artifacts_job_order", "job_id", "created_at", "id"),
    )
    job_id: Mapped[UUID] = mapped_column(ForeignKey("operational_jobs.id"))
    sha256: Mapped[bytes] = mapped_column(LargeBinary)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    media_type: Mapped[str] = mapped_column(String(100))
    tool: Mapped[str] = mapped_column(String(120))
    tool_version: Mapped[str] = mapped_column(String(64))
    storage_namespace: Mapped[str] = mapped_column(String(253))
    bucket: Mapped[str] = mapped_column(String(63))
    object_key: Mapped[str] = mapped_column(String(256))
    version_id: Mapped[str] = mapped_column(String(256))
