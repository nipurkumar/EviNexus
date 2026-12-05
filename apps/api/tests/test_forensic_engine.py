"""Synthetic known answers, parser limits and real restricted worker integration."""

import hashlib
import io
import json
import os
import struct
import subprocess
import sys
import zlib
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep
from uuid import UUID
from zipfile import ZipFile

import pytest
from minio.error import S3Error
from PIL import Image
from pypdf import PdfWriter
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_operations import set_membership
from test_preservation import (
    build_case,
    capture_input,
    command,
    grant,
    login,
    prepare_buckets,
    wait_result,
)
from test_preservation import workspace as workspace_fixture

from evinexus.celery_app import create_celery
from evinexus.forensic_worker import (
    QUEUE,
    TASK,
    ForensicSettings,
    RelaySettings,
    checked_sessions,
    claim_job,
    finish,
    relay_once,
)
from evinexus.forensics.profile import INPUT_LIMIT
from evinexus.forensics.runner import compare_labels, parse_staged, sha256_stream
from evinexus.health import Dependencies
from evinexus.operations_models import DerivedArtifact, Finding, OperationalJob
from evinexus.preservation_models import Evidence, EvidenceObject, Publication

forensic_workspace = workspace_fixture

MINIMAL_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de"
    "0000000c49444154789c63606060000000040001f61738550000000049454e44ae426082"
)


def stage(tmp_path, data, *, timeout=10):
    path = tmp_path / "input"
    path.write_bytes(data)
    with path.open("rb") as file:
        return parse_staged(file, tmp_path, timeout=timeout)


def jpeg_bytes():
    output = io.BytesIO()
    exif = Image.Exif()
    exif[271] = "Fixture Camera"
    exif[274] = 6
    Image.new("RGB", (3, 4)).save(output, format="JPEG", exif=exif)
    return output.getvalue()


def office_bytes(kind, *, path=None, xml=None, bomb=False):
    part = {"DOCX": "word/document.xml", "XLSX": "xl/workbook.xml", "PPTX": "ppt/presentation.xml"}[
        kind
    ]
    mime = {
        "DOCX": "wordprocessingml.document",
        "XLSX": "spreadsheetml.sheet",
        "PPTX": "presentationml.presentation",
    }[kind]
    target = io.BytesIO()
    with ZipFile(target, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            (
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                f'<Override PartName="/{part}" ContentType="application/vnd.openxmlformats-officedocument.{mime}.main+xml"/>'
                "</Types>"
            ),
        )
        archive.writestr(part, "<synthetic/>")
        archive.writestr(
            "docProps/core.xml",
            xml
            or (
                '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"'
                ' xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Fixture title</dc:title></cp:coreProperties>'
            ),
        )
        if path:
            archive.writestr(path, "synthetic")
        if bomb:
            from zipfile import ZIP_DEFLATED

            archive.writestr(
                "compressed-example.txt", b"Z" * 1024 * 1024, compress_type=ZIP_DEFLATED
            )
    return target.getvalue()


@pytest.mark.parametrize(
    "payload,expected",
    [
        (b"", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
        (b"abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
        (b"a" * 1_000_000, "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0"),
    ],
)
def test_independent_known_answers(payload, expected):
    observed, size = sha256_stream(io.BytesIO(payload))
    assert (observed.hex(), size) == (expected, len(payload))
    with pytest.raises(ValueError, match="size limit"):
        sha256_stream(io.BytesIO(b"abc"), limit=2)


def test_streaming_hash_accepts_short_reads_at_the_exact_limit():
    class ShortReads(io.BytesIO):
        def read(self, size=-1):
            return super().read(min(size, 1))

    digest, size = sha256_stream(ShortReads(b"abc"), limit=3)
    assert size == 3
    assert digest.hex() == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    with pytest.raises(ValueError, match="size limit"):
        sha256_stream(ShortReads(b"abcd"), limit=3)


@pytest.mark.parametrize("kind", ["DOCX", "XLSX", "PPTX"])
def test_ooxml_metadata_is_read_without_extraction(tmp_path, kind):
    result = stage(tmp_path, office_bytes(kind))
    assert result.status == "SUCCEEDED", result
    assert result.format == kind
    assert result.metadata == {"Title": "Fixture title"}
    assert {path.name for path in tmp_path.iterdir()} == {"input"}


def test_image_pdf_and_mime_label_observations(tmp_path):
    result = stage(tmp_path, jpeg_bytes())
    assert (result.status, result.format) == ("SUCCEEDED", "JPEG"), result
    assert result.metadata["Width"] == "3" and result.exif["Camera make"] == "Fixture Camera"
    assert compare_labels(result, "renamed.pdf", "application/pdf") == [
        "EXTENSION_MISMATCH",
        "DECLARED_MIME_MISMATCH",
    ]
    assert not compare_labels(result, "scan.jpg", "application/octet-stream")
    result = stage(tmp_path, MINIMAL_PNG)
    assert result.status == "SUCCEEDED" and result.metadata["Width"] == "1", result
    writer = PdfWriter()
    writer.add_blank_page(72, 72)
    writer.add_metadata({"/Title": "Synthetic PDF title"})
    output = io.BytesIO()
    writer.write(output)
    assert stage(tmp_path, output.getvalue()).metadata["Title"] == "Synthetic PDF title"


def test_reject_malformed_oversized_active_and_unsupported_inputs(tmp_path):
    assert stage(tmp_path, b"%PDF-1.7\ninvalid").status == "FAILED"
    assert stage(tmp_path, b"synthetic unknown content").status == "UNSUPPORTED"
    assert stage(tmp_path, office_bytes("DOCX", path="../synthetic.txt")).status == "FAILED"
    assert stage(tmp_path, office_bytes("DOCX", bomb=True)).status == "FAILED"
    assert (
        stage(
            tmp_path, office_bytes("DOCX", xml='<!DOCTYPE x SYSTEM "urn:synthetic:external"><x/>')
        ).status
        == "FAILED"
    )
    assert stage(tmp_path, office_bytes("DOCX", path="word/vbaProject.bin")).status == "UNSUPPORTED"
    png = bytearray(MINIMAL_PNG)
    png[16:24] = struct.pack(">II", 30_000, 30_000)
    png[29:33] = struct.pack(">I", zlib.crc32(png[12:29]))
    assert stage(tmp_path, bytes(png)).status == "FAILED"
    large = tmp_path / "large"
    with large.open("wb") as file:
        file.truncate(INPUT_LIMIT + 1)
    with large.open("rb") as file:
        assert parse_staged(file, tmp_path).warning == "INPUT_LIMIT"
    assert stage(tmp_path, MINIMAL_PNG, timeout=0.001).warning == "PARSER_TIMEOUT"


def test_parser_syscalls_fail_closed(tmp_path):
    program = """
import errno, sys, os, socket
from evinexus.forensics.sandbox import install
install(os.getppid())
assert os.environ.get("FORENSIC_PROBE") is None
try:
    open(sys.argv[1], "rb")
except OSError as error:
    assert error.errno == errno.EPERM
else:
    raise AssertionError("filesystem open allowed")
try:
    socket.socket()
except OSError as error:
    assert error.errno == errno.EPERM
else:
    raise AssertionError("network socket allowed")
try:
    os.fork()
except OSError as error:
    assert error.errno == errno.EPERM
else:
    raise AssertionError("process creation allowed")
print("denied")
"""
    path = tmp_path / "private"
    path.write_text("synthetic outside the input descriptor")
    output = subprocess.run(
        [sys.executable, "-I", "-c", program, str(path)],
        env={},
        cwd=tmp_path,
        check=True,
        capture_output=True,
        timeout=10,
    )
    assert output.stdout == b"denied\n"


def acquire(custodian, collect, case_path, data, dep, broker):
    reserve = custodian.post(
        f"{case_path}/acquisitions",
        headers=command(collect),
        json={
            **capture_input(data),
            "filename": "renamed.pdf",
            "declared_mime_type": "APPLICATION/PDF",
        },
    )
    assert reserve.status_code == 201, reserve.text
    url = reserve.headers["Location"]
    assert (
        custodian.put(
            f"{url}/content",
            headers={**collect, "Content-Type": "application/octet-stream"},
            content=data,
        ).status_code
        == 202
    )
    finished = wait_result(dep, broker, custodian, url)
    assert finished["state"] == "COMPLETE", finished
    return finished["evidence_id"]


def done(relay_sessions, broker, http, location):
    deadline = monotonic() + 16
    while monotonic() < deadline:
        relay_once(relay_sessions, broker)
        response = http.get(location)
        assert response.status_code == 200, response.text
        view = response.json()
        if view["state"] in {"SUCCEEDED", "FAILED", "UNSUPPORTED", "CANCELLED"}:
            return view
        sleep(0.2)
    pytest.fail("Forensic worker did not finish")


@pytest.mark.integration
def test_real_forensic_dispatch_readonly_storage_and_fencing(forensic_workspace):
    if os.getenv("EVINEXUS_RUN_FORENSIC_TEST") != "1":
        pytest.skip("Requires a restricted forensic worker and disposable services")
    investigator, custodian, write, collect, accounts, settings, owner = forensic_workspace
    worker_settings, relay_settings = ForensicSettings(), RelaySettings()
    worker_engine, worker_sessions = checked_sessions(
        worker_settings.database_url, "evi_forensic_worker"
    )
    relay_engine, relay_sessions = checked_sessions(
        relay_settings.relay_database_url, "evi_forensic_relay"
    )
    dep = Dependencies(settings)
    try:
        prepare_buckets(dep)
        with worker_sessions() as db, pytest.raises(DBAPIError, match="permission denied"):
            db.execute(text("SELECT password_hash FROM users"))
        with relay_sessions() as db, pytest.raises(DBAPIError, match="permission denied"):
            db.execute(text("SELECT email FROM users"))
        case = build_case(investigator, write)
        etag = grant(investigator, write, accounts["EVIDENCE_CUSTODIAN"][1], case)
        path, analyst = case.headers["Location"], accounts["FORENSIC_ANALYST"]
        set_membership(investigator, write, path, analyst[1], "FORENSIC_ANALYST", etag)
        from fastapi.testclient import TestClient

        with (
            TestClient(investigator.app, base_url=investigator.base_url) as analyst_http,
            create_celery(
                settings.redis_url.get_secret_value(),
            ) as broker,
        ):
            headers = login(analyst_http, analyst[0])
            data = jpeg_bytes()
            first, second = (acquire(custodian, collect, path, data, dep, broker) for _ in range(2))
            assert first != second
            evidence_path = f"/api/v1/evidence/{first}"
            duplicates = analyst_http.get(f"{evidence_path}/duplicates").json()["items"]
            assert [row["id"] for row in duplicates] == [second]
            custody = []
            for evidence_id in (first, second):
                response = investigator.get(f"/api/v1/evidence/{evidence_id}/custody-events")
                assert response.status_code == 200
                events = response.json()["items"]
                assert [event["event_type"] for event in events] == ["CUSTODY_INITIAL"]
                custody.append(events[0])
            assert custody[0]["stream_id"] != custody[1]["stream_id"]
            assert custody[0]["sha256"] != custody[1]["sha256"]
            request = analyst_http.post(
                f"{evidence_path}/analysis-jobs",
                headers=command(headers),
                json={"profile": "FILE_METADATA_V1"},
            )
            assert request.status_code == 202, request.text
            job_id = UUID(request.json()["id"])
            first_claim = claim_job(worker_sessions, job_id)
            assert first_claim is not None and claim_job(worker_sessions, job_id) is None
            with Session(owner) as db, db.begin():
                row = db.get(OperationalJob, job_id)
                row.lease_until = datetime.now(UTC) - timedelta(seconds=1)
                row.available_at = datetime.now(UTC)
            broker.send_task(TASK, args=[str(job_id)], queue=QUEUE)
            broker.send_task(TASK, args=[str(job_id)], queue=QUEUE)
            view = done(relay_sessions, broker, analyst_http, request.headers["Location"])
            assert view["state"] == "SUCCEEDED", view
            assert view["attempts"] == 2
            finish(worker_sessions, worker_settings, job_id, first_claim, mismatch=True)
            assert investigator.get(evidence_path).json()["state"] == "AVAILABLE"
            assert set(view["diagnostics"]["warnings"]) == {
                "EXTENSION_MISMATCH",
                "DECLARED_MIME_MISMATCH",
            }
            artifacts = analyst_http.get(f"{request.headers['Location']}/derived-artifacts").json()[
                "items"
            ]
            assert len(artifacts) == 1
            result = analyst_http.post(
                f"/api/v1/derived-artifacts/{artifacts[0]['id']}/downloads", headers=headers
            )
            assert result.status_code == 200, result.text
            assert hashlib.sha256(result.content).hexdigest() == artifacts[0]["sha256"]
            parsed = json.loads(result.content)
            assert parsed["input_sha256"] == hashlib.sha256(data).hexdigest()
            assert {entry["kind"] for entry in parsed["findings"]} >= {
                "signature",
                "mime",
                "exif",
                "duplicate",
            }
            assert investigator.post(f"{evidence_path}/downloads", headers=write).content == data
            with Session(owner) as db, db.begin():
                assert len(
                    db.scalars(select(Finding.id).where(Finding.job_id == job_id)).all()
                ) == len(parsed["findings"])
                assert (
                    len(
                        db.scalars(
                            select(DerivedArtifact.id).where(DerivedArtifact.job_id == job_id)
                        ).all()
                    )
                    == 1
                )
                target = db.get(Publication, UUID(second))
                # Operator-controlled fixture simulates a broken pinned expectation for a separate synthetic original.
                db.get(EvidenceObject, target.attempt_id).sha256 = bytes(32)
            mismatch = analyst_http.post(
                f"/api/v1/evidence/{second}/analysis-jobs",
                headers=command(headers),
                json={"profile": "FILE_METADATA_V1"},
            )
            failed = done(relay_sessions, broker, analyst_http, mismatch.headers["Location"])
            assert failed["state"] == "FAILED" and failed["failure_code"] == "INTEGRITY_MISMATCH"
            with Session(owner) as db:
                assert db.get(Evidence, UUID(second)).state == "QUARANTINED"
                assert (
                    db.scalar(
                        select(DerivedArtifact.id).where(
                            DerivedArtifact.job_id == UUID(failed["id"])
                        )
                    )
                    is None
                )
            with pytest.raises(S3Error, match="AccessDenied"):
                from urllib3 import PoolManager

                from evinexus.forensic_worker import storage

                reader = storage(
                    worker_settings,
                    PoolManager(),
                    worker_settings.original_access_key,
                    worker_settings.original_secret_key,
                )
                reader.put_object(dep.buckets[0], "originals/forbidden", io.BytesIO(b"x"), 1)
    finally:
        dep.close()
        worker_engine.dispose()
        relay_engine.dispose()
