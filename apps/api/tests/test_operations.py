"""Integration checks for operational permissions and immutable records."""

import hashlib
import io
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime
from time import monotonic, sleep
from uuid import UUID, uuid4

import pytest
import rfc8785
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_preservation import (
    ORIGIN,
    build_case,
    capture_input,
    command,
    grant,
    login,
    prepare_buckets,
    wait_result,
)
from test_preservation import (
    workspace as workspace_fixture,
)

from evinexus.auth import AuthError
from evinexus.celery_app import create_celery
from evinexus.checkpoints import Manifest, export_manifest, import_manifest, verify_prefix
from evinexus.health import Dependencies
from evinexus.ledger import view_event
from evinexus.ledger_core import append
from evinexus.main import create_app
from evinexus.operations_models import (
    DerivedArtifact,
    Finding,
    LedgerEvent,
    LedgerStream,
    OperationalJob,
)
from evinexus.preservation_models import Evidence, EvidenceIncident, Publication
from evinexus.preservation_worker import relay_once

pytestmark = pytest.mark.integration
operations_workspace = workspace_fixture


@dataclass(frozen=True)
class LedgerSample:
    id: UUID
    stream_id: UUID
    sequence: int
    event_type: str
    occurred_at: datetime
    correlation_id: UUID
    actor_user_id: UUID | None
    previous_digest: bytes
    digest: bytes
    canonical_bytes: bytes


def test_ledger_scope_concurrent_appends_and_checkpoint_detection(operations_workspace):
    http, _, headers, _, accounts, settings, engine = operations_workspace
    case = build_case(http, headers)
    case_id = UUID(case.json()["id"])
    dep = Dependencies(settings)

    def record(index):
        with dep.sessions() as db, db.begin():
            append(
                db,
                "CASE",
                case_id,
                "CASE_EDITED",
                uuid4(),
                accounts["INVESTIGATOR"][1],
                synthetic_index=index,
            )

    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(record, range(8)))
        with dep.sessions() as db:
            for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                assert not db.scalar(
                    text("SELECT has_table_privilege('ledger_events', :privilege)"),
                    {"privilege": privilege},
                )
    finally:
        dep.close()

    with Session(engine) as db, db.begin():
        raw = export_manifest(db)
        manifest = Manifest.model_validate_json(raw)
        stream = db.scalar(select(LedgerStream).where(LedgerStream.scope_id == case_id))
        head = next(head for head in manifest.heads if head.stream_id == stream.id)
        rows = db.scalars(
            select(LedgerEvent)
            .where(LedgerEvent.stream_id == stream.id)
            .order_by(LedgerEvent.sequence)
        ).all()
        assert [row.sequence for row in rows] == list(range(1, 10))
        assert head.sha256 == rows[-1].digest.hex()
        assert http.get(f"{case.headers['Location']}/audit-events").status_code == 200
        with pytest.raises(AuthError) as denied:
            view_event(rows[0], kind="CASE", scope_id=uuid4(), deployment_id=manifest.deployment_id)
        assert denied.value.status == 503

        key = Ed25519PrivateKey.generate()
        wrong = manifest.model_copy(
            update={
                "heads": [
                    item.model_copy(update={"sha256": "ab" * 32}) if item == head else item
                    for item in manifest.heads
                ]
            }
        )
        encoded = rfc8785.dumps(wrong.model_dump(mode="json"))
        with pytest.raises(ValueError, match="Signed checkpoint head differs"):
            import_manifest(
                db, encoded, key.sign(encoded), key.public_key(), "phase13", "test:wrong"
            )

        # Perturb only detached copies of synthetic records.
        samples = [
            LedgerSample(**{name: getattr(row, name) for name in LedgerSample.__dataclass_fields__})
            for row in rows
        ]

        class Snapshot:
            def __init__(self, events):
                self.events = events

            def scalars(self, _query):
                return iter(self.events)

        for damaged in (
            [replace(samples[0], canonical_bytes=b"{}"), *samples[1:]],
            samples[:1] + samples[2:],
            [samples[1], samples[0], *samples[2:]],
            samples[:-1],
        ):
            with pytest.raises(ValueError, match="verification|differs"):
                verify_prefix(Snapshot(damaged), head, stream, manifest.deployment_id)


def set_membership(http, headers, path, user_id, role, version):
    result = http.put(
        f"{path}/memberships/{user_id}",
        headers={**headers, "If-Match": version},
        json={"role": role, "reason": "Synthetic acceptance test"},
    )
    assert result.status_code == 200, result.text
    return result.headers["ETag"]


def test_account_policies_ledger_restrictions_and_external_checkpoint(operations_workspace):
    investigator, custodian, write, collect, accounts, settings, engine = operations_workspace
    case = build_case(investigator, write)
    case_path = case.headers["location"]
    etag = grant(investigator, write, accounts["EVIDENCE_CUSTODIAN"][1], case)
    with TestClient(create_app(lambda: settings), base_url=ORIGIN) as admin:
        auth = login(admin, accounts["ADMINISTRATOR"][0])
        assert admin.get(case_path).status_code == 404
        created = admin.post(
            "/api/v1/admin/users",
            headers=command(auth),
            json={"email": f"{uuid4().hex}@example.test"},
        )
        assert created.status_code == 201, created.text
        target_id = created.json()["id"]
        eligibility = admin.put(
            f"/api/v1/admin/users/{target_id}/eligibilities",
            headers={**auth, "If-Match": created.headers["ETag"]},
            json={"enabled": True, "role": "INVESTIGATOR", "reason": "Synthetic grant"},
        )
        assert eligibility.status_code == 200, eligibility.text
        issued = admin.post(f"/api/v1/admin/users/{target_id}/activation-token", headers=auth)
        assert issued.status_code == 201
        audit = admin.get("/api/v1/admin/audit-events")
        assert audit.status_code == 200
        assert any(item["event_type"] == "ACCOUNT_TOKEN_ISSUED" for item in audit.json()["items"])
        assert issued.json()["token"] not in audit.text
        policy = admin.post(
            "/api/v1/admin/retention-policies",
            headers=command(auth),
            json={"code": "SYNTHETIC", "review_interval_days": 365, "description": "Test policy"},
        )
        assert policy.status_code == 201, policy.text
    assignment = custodian.put(
        f"{case_path}/retention",
        headers={**collect, "If-Match": etag},
        json={
            "policy_id": policy.json()["id"],
            "review_at": "2090-01-01T00:00:00Z",
            "reason": "Synthetic assignment",
        },
    )
    assert assignment.status_code == 200, assignment.text
    hold = custodian.post(
        f"{case_path}/holds", headers=command(collect), json={"reason": "Synthetic hold"}
    )
    assert hold.status_code == 201, hold.text
    assert custodian.get(f"{case_path}/holds").json()["items"][0]["released_at"] is None
    closed = investigator.post(
        f"{case_path}/transitions",
        headers=command(write, version=investigator.get(case_path).headers["ETag"]),
        json={"action": "close", "reason": "Synthetic closure"},
    )
    assert closed.status_code == 200
    archived = custodian.post(
        f"{case_path}/archival",
        headers=command(collect, version=closed.headers["ETag"]),
        json={"reason": "Synthetic archive and preserve"},
    )
    assert archived.status_code == 200, archived.text
    assert custodian.get(f"{case_path}/holds").json()["items"][0]["released_at"] is None
    audit = investigator.get(f"{case_path}/audit-events")
    assert audit.status_code == 200
    events = audit.json()["items"]
    assert events[0]["event_type"] == "CASE_ARCHIVED"
    assert events[0]["previous_sha256"] == events[1]["sha256"]
    dep = Dependencies(settings)
    try:
        with dep.sessions() as runtime, pytest.raises(DBAPIError, match="permission denied"):
            runtime.execute(text("UPDATE ledger_events SET event_type = 'OTHER' WHERE false"))
    finally:
        dep.close()
    key = Ed25519PrivateKey.generate()
    with Session(engine) as db, db.begin():
        manifest = export_manifest(db)
        with pytest.raises(InvalidSignature):
            import_manifest(
                db, manifest, key.sign(b"wrong"), key.public_key(), "test-key", "test:wrong"
            )
        import_manifest(
            db, manifest, key.sign(manifest), key.public_key(), "test-key", f"test:{uuid4()}"
        )
    checkpoint = investigator.get(f"{case_path}/audit-checkpoints")
    assert checkpoint.status_code == 200
    assert checkpoint.json()["items"][0]["manifest_sha256"] == hashlib.sha256(manifest).hexdigest()


def test_custody_worker_integrity_report_and_queue(operations_workspace):
    if os.getenv("EVINEXUS_RUN_STORAGE_TEST") != "1":
        pytest.skip("Requires versioned MinIO and an active preservation worker")
    investigator, custodian, write, collect, accounts, settings, engine = operations_workspace
    case = build_case(investigator, write)
    path = case.headers["location"]
    etag = grant(investigator, write, accounts["EVIDENCE_CUSTODIAN"][1], case)
    back_up = accounts["BACKUP_CUSTODIAN"]
    etag = set_membership(investigator, write, path, back_up[1], "EVIDENCE_CUSTODIAN", etag)
    analyst = accounts["FORENSIC_ANALYST"]
    etag = set_membership(investigator, write, path, analyst[1], "FORENSIC_ANALYST", etag)
    auditor = accounts["AUDITOR"]
    set_membership(investigator, write, path, auditor[1], "AUDITOR", etag)
    dep = Dependencies(settings)
    try:
        prepare_buckets(dep)
        content = b"synthetic report verification material"
        reservation = custodian.post(
            f"{path}/acquisitions", headers=command(collect), json=capture_input(content)
        )
        assert reservation.status_code == 201
        url = reservation.headers["Location"]
        assert (
            custodian.put(
                f"{url}/content",
                headers={**collect, "Content-Type": "application/octet-stream"},
                content=content,
            ).status_code
            == 202
        )
        with create_celery(settings.redis_url.get_secret_value()) as broker:
            completed = wait_result(dep, broker, custodian, url)
            assert completed["state"] == "COMPLETE", completed
            evidence_id = completed["evidence_id"]
            evidence = f"/api/v1/evidence/{evidence_id}"
            requested = investigator.post(f"{evidence}/integrity-checks", headers=command(write))
            assert requested.status_code == 202, requested.text
            deadline = monotonic() + 12
            while monotonic() < deadline:
                relay_once(dep, broker)
                result = investigator.get(requested.headers["Location"]).json()
                if result["state"] == "COMPLETE":
                    break
                sleep(0.25)
            else:
                pytest.fail("Verification did not finish")
            assert result["outcome"] == "MATCH"
            assert result["observed_sha256"] == hashlib.sha256(content).hexdigest()
        proposed = custodian.post(
            f"{evidence}/custody-transfers",
            headers=command(collect),
            json={"recipient_id": str(back_up[1]), "reason": "Synthetic transfer"},
        )
        assert proposed.status_code == 201, proposed.text
        assert (
            investigator.post(
                f"/api/v1/custody-transfers/{proposed.json()['id']}/decisions",
                headers=command(write, version=proposed.headers["ETag"]),
                json={"action": "accept", "reason": "Wrong role"},
            ).status_code
            == 403
        )
        with TestClient(create_app(lambda: settings), base_url=ORIGIN) as recipient:
            accept = login(recipient, back_up[0])
            decision = recipient.post(
                f"/api/v1/custody-transfers/{proposed.json()['id']}/decisions",
                headers=command(accept, version=proposed.headers["ETag"]),
                json={"action": "accept", "reason": "Accepted synthetic original"},
            )
            assert decision.status_code == 200, decision.text
        assert investigator.get(evidence).json()["holder_id"] == str(back_up[1])
        custody = investigator.get(f"{evidence}/custody-events").json()["items"]
        assert [event["event_type"] for event in custody] == [
            "CUSTODY_ACCEPTED",
            "CUSTODY_PROPOSED",
            "CUSTODY_INITIAL",
        ]
        draft = investigator.post(
            f"{path}/reports",
            headers=command(write),
            json={
                "title": "Synthetic report",
                "narrative": "<script>literal</script>",
                "limitations": "Synthetic case",
            },
        )
        assert draft.status_code == 201, draft.text
        report = f"/api/v1/reports/{draft.json()['id']}"
        published = investigator.post(
            f"{report}/versions",
            headers=command(write, version=draft.headers["ETag"]),
            json={"evidence_ids": [evidence_id]},
        )
        assert published.status_code == 201, published.text
        attachment = investigator.get(f"{published.headers['Location']}/download")
        assert attachment.status_code == 200
        assert "&lt;script&gt;literal&lt;/script&gt;" in attachment.text
        assert (
            "<script>" not in attachment.text
            and "MATCH" in attachment.text
            and content not in attachment.content
        )
        with TestClient(create_app(lambda: settings), base_url=ORIGIN) as analyzer:
            analysis_auth = login(analyzer, analyst[0])
            assert analyzer.get(f"{report}/draft").status_code == 403
            assert analyzer.get(f"{published.headers['Location']}/download").status_code == 200
            queued = analyzer.post(
                f"{evidence}/analysis-jobs",
                headers=command(analysis_auth),
                json={"profile": "FILE_METADATA_V1"},
            )
            assert queued.status_code == 202, queued.text
            cancelled = analyzer.post(
                f"{queued.headers['Location']}/cancellation",
                headers=command(analysis_auth),
                json={"reason": "Synthetic cancellation"},
            )
            assert cancelled.status_code == 200
            assert cancelled.json()["state"] == "CANCELLED"
            ready = analyzer.post(
                f"{evidence}/analysis-jobs",
                headers=command(analysis_auth),
                json={"profile": "FILE_METADATA_V1"},
            )
            assert ready.status_code == 202
            job_id = UUID(ready.json()["id"])
            artifact_content = b"synthetic derived metadata fixture"
            object_key = f"derived/synthetic-{uuid4().hex}"
            versioned = dep.storage.put_object(
                dep.buckets[1],
                object_key,
                io.BytesIO(artifact_content),
                len(artifact_content),
            )
            with Session(engine) as db, db.begin():
                db.get(OperationalJob, job_id).state = "SUCCEEDED"
                # Synthetic completed payload seeded by the test owner. Production only reads this data.
                db.add(
                    Finding(
                        job_id=job_id,
                        ordinal=1,
                        kind="mime",
                        schema_version=1,
                        fields=[{"name": "MIME", "value": "synthetic fixture"}],
                    )
                )
                artifact = DerivedArtifact(
                    job_id=job_id,
                    sha256=hashlib.sha256(artifact_content).digest(),
                    size_bytes=len(artifact_content),
                    media_type="text/plain",
                    tool="synthetic fixture",
                    tool_version="1",
                    storage_namespace=settings.minio_endpoint,
                    bucket=dep.buckets[1],
                    object_key=object_key,
                    version_id=versioned.version_id,
                )
                db.add(artifact)
                db.flush()
                artifact_id = artifact.id
            assert (
                analyzer.get(f"{ready.headers['Location']}/findings").json()["items"][0]["kind"]
                == "mime"
            )
            assert analyzer.get(f"{ready.headers['Location']}/derived-artifacts").json()["items"][
                0
            ]["id"] == str(artifact_id)
            artifact_path = f"/api/v1/derived-artifacts/{artifact_id}/downloads"
            assert analyzer.post(artifact_path, headers=analysis_auth).content == artifact_content
            assert (
                "synthetic fixture"
                not in analyzer.get(f"{published.headers['Location']}/download").text
            )
            with Session(engine) as db, db.begin():
                selected = db.get(Evidence, UUID(evidence_id))
                selected.state = "QUARANTINED"
                publication = db.get(Publication, selected.id)
                cause = EvidenceIncident(
                    evidence_id=selected.id,
                    attempt_id=publication.attempt_id,
                    code="INTEGRITY_MISMATCH",
                )
                db.add(cause)
                db.flush()
                cause_id = cause.id
            denied = analyzer.post(artifact_path, headers=analysis_auth)
            assert denied.status_code == 409 and artifact_content not in denied.content
        reviewed = custodian.post(
            f"{evidence}/incidents/{cause_id}/reviews",
            headers=command(collect),
            json={"reason": "Synthetic incident review"},
        )
        assert reviewed.status_code == 201, reviewed.text
        approval_url = f"/api/v1/quarantine-reviews/{reviewed.json()['id']}/approval"
        assert (
            custodian.post(
                approval_url, headers=command(collect), json={"reason": "Reviewer cannot approve"}
            ).status_code
            == 403
        )
        with TestClient(create_app(lambda: settings), base_url=ORIGIN) as audit_client:
            review_auth = login(audit_client, auditor[0])
            approved = audit_client.post(
                approval_url,
                headers=command(review_auth),
                json={"reason": "Independent synthetic approval"},
            )
            assert approved.status_code == 202, approved.text
            with create_celery(settings.redis_url.get_secret_value()) as broker:
                deadline = monotonic() + 12
                while monotonic() < deadline:
                    relay_once(dep, broker)
                    state = investigator.get(approved.headers["Location"]).json()
                    if state["state"] == "COMPLETE":
                        break
                    sleep(0.25)
                else:
                    pytest.fail("Approved integrity check did not finish")
        assert investigator.get(evidence).json()["state"] == "AVAILABLE"

    finally:
        dep.close()
