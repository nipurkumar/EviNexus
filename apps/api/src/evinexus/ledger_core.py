"""Write canonical ledger envelopes through restricted PostgreSQL functions."""

import hashlib
import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

import rfc8785
from sqlalchemy import text

SYSTEM_SCOPE = UUID(int=0)
GENESIS = bytes(32)


def append(db, kind, scope_id, event_type, correlation_id, actor_id, **public_payload):
    stream = db.execute(
        text("SELECT * FROM public.lock_event_stream(:kind, :scope)"),
        {"kind": kind, "scope": scope_id},
    ).one()
    event_id, now = uuid4(), datetime.now(UTC)
    envelope = {
        "domain": f"evinexus.ledger.{kind.lower()}.v1",
        "deployment_id": str(stream.deployment_id),
        "stream_id": str(stream.stream_id),
        "event_id": str(event_id),
        "scope_id": str(scope_id),
        "sequence": str(stream.last_sequence + 1),
        "event_type": event_type,
        "schema_version": 1,
        "occurred_at": now.isoformat(timespec="microseconds").replace("+00:00", "Z"),
        "previous_sha256": stream.last_digest.hex(),
        "correlation_id": str(correlation_id),
        "actor": {"user_id": str(actor_id)} if actor_id else {"service": "preservation"},
        "payload": public_payload,
    }
    db.execute(
        text(
            "SELECT public.append_ledger_event(:stream, :event, :code, :at, :actor, :corr, :body)"
        ),
        {
            "stream": stream.stream_id,
            "event": event_id,
            "code": event_type,
            "at": now,
            "actor": actor_id,
            "corr": correlation_id,
            "body": rfc8785.dumps(envelope),
        },
    )


def case_event(db, request, case_id, code, actor_id, **payload):
    append(db, "CASE", case_id, code, request.state.correlation_id, actor_id, **payload)


def system_event(db, request, code, actor_id, **payload):
    append(db, "SYSTEM", SYSTEM_SCOPE, code, request.state.correlation_id, actor_id, **payload)


def verify_event_integrity(row, *, kind, scope_id, deployment_id):
    envelope = json.loads(row.canonical_bytes)
    expected_actor = (
        {"user_id": str(row.actor_user_id)} if row.actor_user_id else {"service": "preservation"}
    )
    expected = {
        "domain": f"evinexus.ledger.{kind.lower()}.v1",
        "scope_id": str(scope_id),
        "deployment_id": str(deployment_id),
        "schema_version": 1,
        "event_id": str(row.id),
        "stream_id": str(row.stream_id),
        "sequence": str(row.sequence),
        "event_type": row.event_type,
        "correlation_id": str(row.correlation_id),
        "occurred_at": row.occurred_at.astimezone(UTC)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z"),
        "previous_sha256": row.previous_digest.hex(),
        "actor": expected_actor,
    }
    if (
        deployment_id is None
        or not isinstance(envelope, dict)
        or any(envelope.get(key) != value for key, value in expected.items())
        or type(envelope.get("schema_version")) is not int
        or rfc8785.dumps(envelope) != row.canonical_bytes
        or hashlib.sha256(row.canonical_bytes).digest() != row.digest
    ):
        raise ValueError("Ledger event failed canonical verification")
