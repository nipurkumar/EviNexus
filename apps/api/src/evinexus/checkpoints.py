"""Export ledger heads and verify externally signed checkpoint receipts."""

import argparse
import hashlib
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import rfc8785
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from .database import engine_for
from .ledger_core import GENESIS, SYSTEM_SCOPE, verify_event_integrity
from .operations_models import AuditCheckpoint, CheckpointHead, LedgerEvent, LedgerStream


class Head(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stream_id: UUID
    sequence: str = Field(pattern="^(0|[1-9][0-9]{0,18})$")
    sha256: str = Field(pattern="^[0-9a-f]{64}$")


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: int
    deployment_id: UUID
    issued_at: AwareDatetime
    heads: list[Head] = Field(min_length=1, max_length=100000)


def deployment(db):
    return db.scalar(
        select(LedgerStream.id).where(
            LedgerStream.kind == "SYSTEM",
            LedgerStream.scope_id == SYSTEM_SCOPE,
        )
    )


def export_manifest(db):
    streams = db.scalars(select(LedgerStream).order_by(LedgerStream.id)).all()
    system = next(
        row.id for row in streams if row.kind == "SYSTEM" and row.scope_id == SYSTEM_SCOPE
    )
    heads = [
        Head(stream_id=row.id, sequence=str(row.last_sequence), sha256=row.last_digest.hex())
        for row in streams
    ]
    for head, stream in zip(heads, streams, strict=True):
        verify_prefix(db, head, stream, system)
    return rfc8785.dumps(
        {
            "schema_version": 1,
            "deployment_id": str(system),
            "issued_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "heads": [head.model_dump(mode="json") for head in heads],
        }
    )


def verify_prefix(db, head, stream, deployment_id):
    prior, sequence = GENESIS, 0
    query = (
        select(LedgerEvent)
        .where(
            LedgerEvent.stream_id == head.stream_id,
            LedgerEvent.sequence <= int(head.sequence),
        )
        .order_by(LedgerEvent.sequence)
        .execution_options(yield_per=256)
    )
    for event in db.scalars(query):
        sequence += 1
        verify_event_integrity(
            event, kind=stream.kind, scope_id=stream.scope_id, deployment_id=deployment_id
        )
        if event.sequence != sequence or event.previous_digest != prior:
            raise ValueError("Ledger chain verification failed")
        prior = event.digest
    if sequence != int(head.sequence) or prior.hex() != head.sha256:
        raise ValueError("Signed checkpoint head differs from ledger")


def import_manifest(db, raw, signature, public_key: Ed25519PublicKey, key_id, external_ref):
    public_key.verify(signature, raw)
    manifest = Manifest.model_validate_json(raw)
    expected = rfc8785.dumps(manifest.model_dump(mode="json"))
    if raw != expected or manifest.schema_version != 1 or manifest.deployment_id != deployment(db):
        raise ValueError("Checkpoint format or deployment is invalid")
    ids = [entry.stream_id for entry in manifest.heads]
    if ids != sorted(set(ids)) or manifest.deployment_id not in ids:
        raise ValueError("Checkpoint stream inventory is invalid")
    if manifest.issued_at > datetime.now(UTC) + timedelta(minutes=5):
        raise ValueError("Checkpoint timestamp is in the future")
    streams = {
        row.id: row for row in db.scalars(select(LedgerStream).where(LedgerStream.id.in_(ids)))
    }
    if streams.keys() != set(ids):
        raise ValueError("Checkpoint references an unknown ledger stream")
    for entry in manifest.heads:
        verify_prefix(db, entry, streams[entry.stream_id], manifest.deployment_id)
    row = AuditCheckpoint(
        external_ref=external_ref,
        manifest_digest=hashlib.sha256(raw).digest(),
        signature=signature,
        key_id=key_id,
        issued_at=manifest.issued_at,
    )
    db.add(row)
    db.flush()
    db.add_all(
        [
            CheckpointHead(
                checkpoint_id=row.id,
                stream_id=entry.stream_id,
                sequence=int(entry.sequence),
                head_digest=bytes.fromhex(entry.sha256),
            )
            for entry in manifest.heads
        ]
    )
    return row.id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="mode", required=True)
    export = actions.add_parser("export")
    export.add_argument("manifest", type=Path)
    load = actions.add_parser("import")
    load.add_argument("manifest", type=Path)
    load.add_argument("signature", type=Path)
    load.add_argument("public_key", type=Path)
    load.add_argument("key_id")
    load.add_argument("external_ref")
    args = parser.parse_args()
    url = os.environ["EVINEXUS_CHECKPOINT_DATABASE_URL"]
    if (
        os.environ.get("EVINEXUS_ENVIRONMENT", "production") not in {"development", "test"}
        and make_url(url).query.get("sslmode") != "verify-full"
    ):
        raise ValueError("Production checkpoint access requires verified PostgreSQL TLS")
    engine = engine_for(url)
    try:
        with Session(engine) as db, db.begin():
            if args.mode == "export":
                raw = export_manifest(db)
                with args.manifest.open("xb") as file:
                    file.write(raw)
            else:
                with args.manifest.open("rb") as file:
                    raw = file.read(25 * 1024 * 1024 + 1)
                with args.signature.open("rb") as file:
                    signature = file.read(65)
                if len(raw) > 25 * 1024 * 1024 or len(signature) != 64:
                    raise ValueError("Checkpoint size exceeds approval limit")
                with args.public_key.open("rb") as file:
                    key = load_pem_public_key(file.read(8192))
                if not isinstance(key, Ed25519PublicKey):
                    raise ValueError("An independently trusted Ed25519 public key is required")
                print(import_manifest(db, raw, signature, key, args.key_id, args.external_ref))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
