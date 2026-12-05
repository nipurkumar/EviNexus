import os
from datetime import UTC, datetime, timedelta
from secrets import token_hex
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session as DatabaseSession

from evinexus.auth import COOKIE, HASHER, digest
from evinexus.authorization import can_access
from evinexus.database import engine_for, make_sessions
from evinexus.main import create_app
from evinexus.models import Case, CaseMembership, Investigation, Session, User, UserRoleEligibility

pytestmark = pytest.mark.integration
PASSWORD = "local synthetic testing phrase"


@pytest.fixture
def auth_environment(service_settings):
    engine = engine_for(os.environ["EVINEXUS_MIGRATION_DATABASE_URL"])
    with DatabaseSession(engine) as owner:
        with owner.begin():
            investigator, admin, invited = (
                User(email=f"{uuid4().hex}@example.test", status=status, password_hash=credential)
                for status, credential in [
                    ("ACTIVE", HASHER.hash(PASSWORD)),
                    ("ACTIVE", HASHER.hash(PASSWORD)),
                    ("INVITED", None),
                ]
            )
            owner.add_all([investigator, admin, invited])
            owner.flush()
            investigation = Investigation(owner_id=investigator.id, title="Synthetic investigation")
            owner.add(investigation)
            owner.flush()
            case = Case(investigation_id=investigation.id, title="Assigned case")
            other = Case(investigation_id=investigation.id, title="Unassigned case")
            owner.add_all([case, other])
            owner.flush()
            owner.add_all(
                [
                    UserRoleEligibility(user_id=investigator.id, role_code="INVESTIGATOR"),
                    UserRoleEligibility(user_id=admin.id, role_code="ADMINISTRATOR"),
                    CaseMembership(
                        case_id=case.id,
                        user_id=investigator.id,
                        role_code="INVESTIGATOR",
                        granted_by=investigator.id,
                    ),
                ]
            )
        settings = service_settings.model_copy(update={"auth_key": SecretStr(token_hex(32))})
        with TestClient(create_app(lambda: settings), base_url="https://testserver") as http:
            yield http, owner, investigator, admin, invited, case, other
    engine.dispose()


def login(http, user):
    return http.post(
        "/api/v1/sessions",
        headers={"Origin": "https://testserver"},
        json={"email": user.email, "password": PASSWORD},
    )


def mutation_headers(csrf):
    return {"Origin": "https://testserver", "X-CSRF-Token": csrf}


def test_login_rotation_logout_and_expiry(auth_environment):
    http, owner, investigator, *_ = auth_environment
    current_path = "/api/v1/sessions/current"
    assert http.get(current_path).status_code == 401
    assert (
        http.post(
            "/api/v1/sessions",
            json={
                "email": investigator.email,
                "password": PASSWORD,
            },
        ).json()["code"]
        == "CSRF_FAILED"
    )
    response = login(http, investigator)
    assert response.status_code == 201
    assert response.headers["Location"] == current_path
    cookie = response.headers["set-cookie"]
    assert all(s in cookie for s in ("HttpOnly", "Secure", "Path=/", "SameSite=lax"))
    original = http.cookies[COOKIE]
    first = response.json()
    assert http.get(current_path).json()["csrf_token"] == first["csrf_token"]
    assert http.delete(current_path, headers=mutation_headers("wrong")).status_code == 403
    renewed = http.post(
        f"{current_path}/reauthentication",
        json={"password": PASSWORD},
        headers=mutation_headers(first["csrf_token"]),
    )
    assert renewed.status_code == 200
    assert renewed.json()["absolute_expires_at"] == first["absolute_expires_at"]
    assert http.cookies[COOKIE] != original
    with TestClient(http.app, base_url="https://testserver") as replay:
        replay.cookies.set(COOKIE, original)
        assert replay.get(current_path).status_code == 401
    now = datetime.now(UTC)
    owner.execute(
        update(Session)
        .where(Session.token_digest == digest(http.cookies[COOKIE]))
        .values(
            created_at=now - timedelta(hours=2),
            authenticated_at=now - timedelta(hours=2),
            last_seen_at=now - timedelta(hours=1),
        )
    )
    owner.commit()
    assert http.get(current_path).status_code == 401
    new_session = login(http, investigator)
    assert (
        http.delete(
            current_path, headers=mutation_headers(new_session.json()["csrf_token"])
        ).status_code
        == 204
    )
    assert http.get(current_path).status_code == 401


def test_case_policy_and_token_privilege(auth_environment, service_settings):
    http, owner, investigator, admin, invited, case, other = auth_environment
    runtime = make_sessions(service_settings)
    try:
        with runtime() as db:
            assert can_access(db, investigator.id, "case.manage", case_id=case.id)
            assert not can_access(db, investigator.id, "case.manage", case_id=other.id)
            assert not can_access(db, admin.id, "case.read", case_id=case.id)
            assert not can_access(db, investigator.id, "account.manage")
            assert not can_access(db, investigator.id, "unknown", case_id=case.id)
        response = login(http, investigator)
        path = f"/api/v1/admin/users/{invited.id}/activation-token"
        assert (
            http.post(path, headers=mutation_headers(response.json()["csrf_token"])).status_code
            == 403
        )
        response = login(http, admin)
        headers = mutation_headers(response.json()["csrf_token"])
        initial = http.post(path, headers=headers)
        assert initial.status_code == 201
        replacement = http.post(path, headers=headers)
        assert replacement.status_code == 201
        for token, code in [(initial.json()["token"], 401), (replacement.json()["token"], 204)]:
            result = http.post(
                "/api/v1/account-activations",
                headers={"Origin": "https://testserver"},
                json={"token": token, "password": PASSWORD},
            )
            assert result.status_code == code
        assert (
            http.post(
                "/api/v1/account-activations",
                headers={"Origin": "https://testserver"},
                json={"token": replacement.json()["token"], "password": PASSWORD},
            ).status_code
            == 401
        )
        owner.execute(
            update(UserRoleEligibility)
            .where(
                UserRoleEligibility.user_id == investigator.id,
            )
            .values(revoked_at=datetime.now(UTC), revoked_by=admin.id)
        )
        owner.commit()
        with runtime() as db:
            assert not can_access(db, investigator.id, "case.read", case_id=case.id)
    finally:
        runtime.kw["bind"].dispose()


def test_reset_revokes_sessions_and_login_is_rate_limited(auth_environment):
    http, owner, investigator, admin, *_ = auth_environment
    with TestClient(http.app, base_url="https://testserver") as user_http:
        assert login(user_http, investigator).status_code == 201
        admin_result = login(http, admin)
        result = http.post(
            f"/api/v1/admin/users/{investigator.id}/reset-token",
            headers=mutation_headers(admin_result.json()["csrf_token"]),
        )
        assert result.status_code == 201
        reset = http.post(
            "/api/v1/password-resets",
            headers={"Origin": "https://testserver"},
            json={"token": result.json()["token"], "password": PASSWORD + " updated"},
        )
        assert reset.status_code == 204
        assert user_http.get("/api/v1/sessions/current").status_code == 401
        assert owner.scalar(select(Session.revoked_at).where(Session.user_id == investigator.id))
    email = f"{uuid4().hex}@example.test"
    for _ in range(8):
        failed = http.post(
            "/api/v1/sessions",
            headers={"Origin": "https://testserver"},
            json={"email": email, "password": PASSWORD},
        )
        assert failed.status_code == 401
    limited = http.post(
        "/api/v1/sessions",
        headers={"Origin": "https://testserver"},
        json={"email": email, "password": PASSWORD},
    )
    assert limited.status_code == 429
    assert 0 < int(limited.headers["Retry-After"]) <= 300
    assert owner.scalar(text("SELECT current_user")) == "evi_owner"


def test_gateway_rate_limits_allow_other_clients_and_other_nat_accounts(auth_environment):
    http, _, investigator, admin, *_ = auth_environment
    base_settings = http.app.state.settings
    settings = base_settings.model_copy(update={"trusted_gateway_ip": "192.0.2.2"})
    app = create_app(lambda: settings)
    with TestClient(app, base_url="https://testserver", client=("192.0.2.2", 1234)) as gateway:

        def attempt(source, email, password, claimed):
            return gateway.post(
                "/api/v1/sessions",
                headers={
                    "Origin": "https://testserver",
                    "X-EviNexus-Client-IP": source,
                    "X-Forwarded-For": claimed,
                },
                json={"email": email, "password": password},
            )

        for index in range(8):
            assert (
                attempt(
                    "198.51.100.10",
                    investigator.email.upper(),
                    "wrong-password",
                    f"192.0.2.{index + 10}",
                ).status_code
                == 401
            )
        assert (
            attempt("198.51.100.10", investigator.email, PASSWORD, "192.0.2.99").status_code == 429
        )
        assert attempt("198.51.100.10", admin.email, PASSWORD, "192.0.2.99").status_code == 201
        assert (
            attempt("198.51.100.11", investigator.email, PASSWORD, "192.0.2.99").status_code == 201
        )
