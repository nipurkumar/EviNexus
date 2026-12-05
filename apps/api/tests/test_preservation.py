"""Real database, broker and original-storage checks for Batch 6C."""

import hashlib
import io
import os
from datetime import UTC, datetime, timedelta
from secrets import token_hex
from time import monotonic, sleep
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from minio.versioningconfig import ENABLED, VersioningConfig
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from evinexus.auth import HASHER
from evinexus.celery_app import create_celery
from evinexus.database import engine_for
from evinexus.health import Dependencies
from evinexus.main import create_app
from evinexus.models import InvestigationCreationGrant, User, UserRoleEligibility
from evinexus.preservation_models import Acquisition, EvidenceObject, VerificationDispatch
from evinexus.preservation_worker import reconcile_expired, relay_once

pytestmark = pytest.mark.integration
PASSWORD = "synthetic phase six evidence password"
ORIGIN = "https://testserver"


@pytest.fixture
def workspace(service_settings):
    settings = service_settings.model_copy(update={"auth_key": SecretStr(token_hex(32))})
    engine = engine_for(os.environ["EVINEXUS_MIGRATION_DATABASE_URL"])
    accounts = {}
    with Session(engine) as db, db.begin():
        for role in (
            "INVESTIGATOR",
            "EVIDENCE_CUSTODIAN",
            "ADMINISTRATOR",
            "BACKUP_CUSTODIAN",
            "AUDITOR",
            "FORENSIC_ANALYST",
        ):
            user = User(
                email=f"{uuid4().hex}@example.test",
                status="ACTIVE",
                password_hash=HASHER.hash(PASSWORD),
            )
            db.add(user)
            db.flush()
            db.add(
                UserRoleEligibility(
                    user_id=user.id,
                    role_code=("EVIDENCE_CUSTODIAN" if role == "BACKUP_CUSTODIAN" else role),
                )
            )
            if role == "INVESTIGATOR":
                db.add(InvestigationCreationGrant(user_id=user.id, issued_by=user.id))
            accounts[role] = (user.email, user.id)
    app = create_app(lambda: settings)
    with (
        TestClient(app, base_url=ORIGIN) as investigator,
        TestClient(app, base_url=ORIGIN) as custodian,
    ):
        write = login(investigator, accounts["INVESTIGATOR"][0])
        collect = login(custodian, accounts["EVIDENCE_CUSTODIAN"][0])
        yield investigator, custodian, write, collect, accounts, settings, engine
    engine.dispose()


def login(http, email):
    reply = http.post(
        "/api/v1/sessions", headers={"Origin": ORIGIN}, json={"email": email, "password": PASSWORD}
    )
    assert reply.status_code == 201
    return {"Origin": ORIGIN, "X-CSRF-Token": reply.json()["csrf_token"]}


def command(headers, key=None, version=None):
    values = {**headers, "Idempotency-Key": key or uuid4().hex}
    if version is not None:
        values["If-Match"] = version
    return values


def build_case(http, headers, title="Synthetic case"):
    investigation = http.post(
        "/api/v1/investigations",
        headers=command(headers),
        json={"title": "Synthetic investigation"},
    )
    assert investigation.status_code == 201, investigation.text
    case = http.post(
        f"{investigation.headers['location']}/cases",
        headers=command(headers),
        json={"title": title},
    )
    assert case.status_code == 201, case.text
    return case


def grant(http, headers, target_id, case):
    reply = http.put(
        f"{case.headers['location']}/memberships/{target_id}",
        headers={**headers, "If-Match": case.headers["etag"]},
        json={"role": "EVIDENCE_CUSTODIAN", "reason": "Synthetic workflow"},
    )
    assert reply.status_code == 200, reply.text
    return reply.headers["etag"]


def test_case_scope_idempotency_versions_and_membership(workspace):
    http, custodian, write, _, accounts, _, _ = workspace
    headers = command(write)
    data = {"title": "First synthetic investigation"}
    created = http.post("/api/v1/investigations", headers=headers, json=data)
    assert created.status_code == 201, created.text
    repeated = http.post("/api/v1/investigations", headers=headers, json=data)
    assert repeated.json() == created.json()
    assert (
        http.post(
            "/api/v1/investigations", headers=headers, json={"title": "Different"}
        ).status_code
        == 409
    )
    case = build_case(http, write)
    second = build_case(http, write, "Private case")
    page = http.get("/api/v1/cases?limit=1").json()
    assert page["next_cursor"]
    newer_id = page["items"][0]["id"]
    next_page = http.get("/api/v1/cases", params={"cursor": page["next_cursor"], "limit": 1})
    assert next_page.json()["items"][0]["id"] != newer_id
    assert (
        http.get(
            "/api/v1/cases", params={"cursor": page["next_cursor"], "sort": "oldest"}
        ).status_code
        == 400
    )
    path = case.headers["location"]
    assert custodian.get(path).status_code == 404
    fresh_etag = grant(http, write, accounts["EVIDENCE_CUSTODIAN"][1], case)
    assert custodian.get(path).status_code == 200
    assert custodian.get(second.headers["location"]).status_code == 404
    assert (
        http.put(
            path, headers={**write, "If-Match": case.headers["etag"]}, json={"title": "Stale"}
        ).status_code
        == 412
    )
    edited = http.put(path, headers={**write, "If-Match": fresh_etag}, json={"title": "Updated"})
    assert edited.status_code == 200
    revoked = http.post(
        f"{path}/memberships/{accounts['EVIDENCE_CUSTODIAN'][1]}/revocation",
        headers={**write, "If-Match": edited.headers["etag"]},
        json={"reason": "Synthetic revocation"},
    )
    assert revoked.status_code == 204, revoked.text
    assert custodian.get(path).status_code == 404


def capture_input(content, label="Sample"):
    return {
        "label": label,
        "filename": "synthetic.bin",
        "declared_source": "Generated bytes",
        "method": "Test fixture",
        "declared_size_bytes": len(content),
        "declared_sha256": hashlib.sha256(content).hexdigest(),
    }


def prepare_buckets(dep):
    for bucket in dep.buckets:
        if not dep.storage.bucket_exists(bucket):
            dep.storage.make_bucket(bucket)
        dep.storage.set_bucket_versioning(bucket, VersioningConfig(ENABLED))


def wait_result(dep, broker, http, url):
    deadline = monotonic() + 18
    while monotonic() < deadline:
        reconcile_expired(dep)
        relay_once(dep, broker)
        status = http.get(url).json()
        if status.get("state") not in {"CREATED", "STREAMING", "VERIFYING"}:
            return status
        sleep(0.25)
    pytest.fail("The preservation worker did not finish within the test timeout")


def test_broker_verified_storage_download_and_interruption(workspace):
    if os.getenv("EVINEXUS_RUN_STORAGE_TEST") != "1":
        pytest.skip("Requires disposable MinIO and a live preservation worker")
    http, custodian, write, collect, accounts, settings, engine = workspace
    case = build_case(http, write)
    grant(http, write, accounts["EVIDENCE_CUSTODIAN"][1], case)
    path = case.headers["location"]
    dep = Dependencies(settings)
    try:
        prepare_buckets(dep)
        content = b"synthetic versioned test bytes"
        upload_headers = {**collect, "Content-Type": "application/octet-stream"}
        bad = custodian.post(
            f"{path}/acquisitions", headers=command(collect), json=capture_input(content)
        )
        assert bad.status_code == 201, bad.text
        short = custodian.put(
            f"{bad.headers['location']}/content",
            headers={**upload_headers, "Transfer-Encoding": "chunked"},
            content=iter([content[:-1]]),
        )
        assert short.status_code == 400, short.text
        assert custodian.get(bad.headers["location"]).json()["state"] == "INTERRUPTED"
        assert (
            http.post(
                f"{path}/acquisitions", headers=command(write), json=capture_input(content)
            ).status_code
            == 403
        )
        good = custodian.post(
            f"{path}/acquisitions", headers=command(collect), json=capture_input(content)
        )
        url = good.headers["location"]
        uploaded = custodian.put(f"{url}/content", headers=upload_headers, content=content)
        assert uploaded.status_code == 202, uploaded.text
        assert uploaded.json()["state"] == "VERIFYING"
        assert (
            custodian.put(f"{url}/content", headers=upload_headers, content=content).status_code
            == 409
        )

        class DownBroker:
            def send_task(self, *_args, **_kwargs):
                raise ConnectionError("synthetic transport failure")

        relay_once(dep, DownBroker())
        with Session(engine) as db, db.begin():
            pending = db.get(VerificationDispatch, UUID(uploaded.json()["id"]))
            assert pending.finished_at is None
            pending.available_at = datetime.now(UTC)
        with create_celery(settings.redis_url.get_secret_value()) as broker:
            completed = wait_result(dep, broker, custodian, url)
            assert completed["state"] == "COMPLETE", completed
            evidence_url = f"/api/v1/evidence/{completed['evidence_id']}"
            detail = http.get(evidence_url)
            assert detail.json()["sha256"] == hashlib.sha256(content).hexdigest()
            listing = http.get(f"{path}/evidence", params={"state": "AVAILABLE"})
            assert listing.status_code == 200
            assert listing.json()["items"] == [detail.json()]
            assert http.post(f"{evidence_url}/downloads", headers=write).content == content
            assert (
                http.post(
                    f"{evidence_url}/downloads", headers={**write, "Range": "bytes=0-1"}
                ).status_code
                == 400
            )
            with Session(engine) as db:
                pinned = db.get(EvidenceObject, UUID(completed["id"]))
                assert pinned and pinned.version_id and pinned.object_key != "synthetic.bin"
            newer = b"synthetic replacement"
            dep.storage.put_object(pinned.bucket, pinned.object_key, io.BytesIO(newer), len(newer))
            assert http.post(f"{evidence_url}/downloads", headers=write).content == content
            dep.storage.remove_object(
                pinned.bucket, pinned.object_key, version_id=pinned.version_id
            )
            blocked = http.post(f"{evidence_url}/downloads", headers=write)
            assert blocked.status_code == 503 and content not in blocked.content
            assert http.get(evidence_url).json()["state"] == "UNAVAILABLE"
            wrong = capture_input(content, "Mismatch")
            wrong["declared_sha256"] = "0" * 64
            reserved = custodian.post(f"{path}/acquisitions", headers=command(collect), json=wrong)
            assert (
                custodian.put(
                    f"{reserved.headers['location']}/content",
                    headers=upload_headers,
                    content=content,
                ).status_code
                == 202
            )
            failed = wait_result(dep, broker, custodian, reserved.headers["location"])
            assert failed["failure_code"] == "DECLARED_HASH_MISMATCH"
            assert (
                http.post(
                    f"/api/v1/evidence/{failed['evidence_id']}/downloads", headers=write
                ).status_code
                == 409
            )
    finally:
        dep.close()


def test_expired_reservation_can_be_replaced(workspace):
    http, custodian, write, collect, accounts, settings, engine = workspace
    case = build_case(http, write)
    grant(http, write, accounts["EVIDENCE_CUSTODIAN"][1], case)
    payload = capture_input(b"synthetic")
    reserved = custodian.post(
        f"{case.headers['location']}/acquisitions", headers=command(collect), json=payload
    )
    assert reserved.status_code == 201
    with Session(engine) as db, db.begin():
        row = db.get(Acquisition, UUID(reserved.json()["id"]))
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    dep = Dependencies(settings)
    try:
        with dep.sessions() as runtime, pytest.raises(DBAPIError, match="permission denied"):
            runtime.execute(
                text("UPDATE acquisition_workflows SET object_key = 'overwritten' WHERE false")
            )
        reconcile_expired(dep)
    finally:
        dep.close()
    assert custodian.get(reserved.headers["location"]).json()["state"] == "EXPIRED"
    evidence_path = f"/api/v1/evidence/{reserved.json()['evidence_id']}"
    version = custodian.get(evidence_path).headers["etag"]
    del payload["label"]
    retry_headers = command(collect, version=version)
    retry = custodian.post(f"{evidence_path}/acquisitions", headers=retry_headers, json=payload)
    assert retry.status_code == 201, retry.text
    assert retry.json()["id"] != reserved.json()["id"]
    repeated = custodian.post(f"{evidence_path}/acquisitions", headers=retry_headers, json=payload)
    assert repeated.json() == retry.json()


def test_custody_review_when_collector_loses_membership(workspace):
    if os.getenv("EVINEXUS_RUN_STORAGE_TEST") != "1":
        pytest.skip("Requires disposable MinIO and a live preservation worker")
    http, custodian, write, collect, accounts, settings, _ = workspace
    case = build_case(http, write)
    case_path = case.headers["location"]
    etag = grant(http, write, accounts["EVIDENCE_CUSTODIAN"][1], case)
    backup_id = accounts["BACKUP_CUSTODIAN"][1]
    etag = http.put(
        f"{case_path}/memberships/{backup_id}",
        headers={**write, "If-Match": etag},
        json={"role": "EVIDENCE_CUSTODIAN", "reason": "Synthetic backup"},
    ).headers["etag"]
    dep = Dependencies(settings)
    try:
        prepare_buckets(dep)
    finally:
        dep.close()
    content = b"synthetic custody review"
    reserved = custodian.post(
        f"{case_path}/acquisitions", headers=command(collect), json=capture_input(content)
    )
    assert reserved.status_code == 201, reserved.text
    url = reserved.headers["location"]
    assert (
        custodian.put(
            f"{url}/content",
            headers={**collect, "Content-Type": "application/octet-stream"},
            content=content,
        ).status_code
        == 202
    )
    old_id = accounts["EVIDENCE_CUSTODIAN"][1]
    revoked = http.post(
        f"{case_path}/memberships/{old_id}/revocation",
        headers={**write, "If-Match": etag},
        json={"reason": "Synthetic privilege removal"},
    )
    assert revoked.status_code == 204
    dep = Dependencies(settings)
    try:
        with create_celery(settings.redis_url.get_secret_value()) as broker:
            relay_once(dep, broker)
            deadline = monotonic() + 10
            while monotonic() < deadline:
                status = http.get(url).json()
                if status["workflow_reason"] == "CUSTODY_REVIEW":
                    break
                sleep(0.25)
            else:
                pytest.fail("The worker did not place the acquisition into custody review")
            evidence_url = f"/api/v1/evidence/{status['evidence_id']}"
            assert http.post(f"{evidence_url}/downloads", headers=write).status_code == 409
            with TestClient(create_app(lambda: settings), base_url=ORIGIN) as backup:
                accept = login(backup, accounts["BACKUP_CUSTODIAN"][0])
                accepted = backup.post(
                    f"{url}/custody-acceptance",
                    headers=command(accept),
                    json={"reason": "Synthetic transfer acceptance"},
                )
                assert accepted.status_code == 202, accepted.text
                assert wait_result(dep, broker, backup, url)["state"] == "COMPLETE"
            assert http.get(evidence_url).json()["holder_id"] == str(backup_id)
    finally:
        dep.close()
