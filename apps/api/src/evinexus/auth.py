"""Password authentication, scoped account tokens and revocable browser sessions."""

import hashlib
import hmac
import json
import logging
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address, ip_network
from secrets import token_urlsafe
from typing import Annotated, Literal
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Request, Response, Security
from fastapi.security import APIKeyCookie, APIKeyHeader
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from redis.exceptions import RedisError
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DatabaseSession
from sqlalchemy.orm import undefer

from .authorization import can_access
from .ledger_core import system_event
from .models import AccountToken, Session, User
from .settings import Settings

COOKIE = "__Host-evinexus"
IDLE = timedelta(minutes=30)
ABSOLUTE = timedelta(hours=8)
FRESH = timedelta(minutes=5)
TOKEN_LIFETIME = timedelta(minutes=30)
HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
DUMMY_HASH = HASHER.hash(token_urlsafe(32))
router = APIRouter(prefix="/api/v1")
log = logging.getLogger("evinexus.http")
cookie_scheme = APIKeyCookie(name=COOKIE, scheme_name="sessionCookie", auto_error=False)
csrf_scheme = APIKeyHeader(name="X-CSRF-Token", scheme_name="csrfHeader", auto_error=False)
LIMIT_SCRIPT = """
local wait = 0
for i, key in ipairs(KEYS) do
    if tonumber(redis.call('GET', key) or '0') >= tonumber(ARGV[i]) then
        wait = math.max(wait, redis.call('TTL', key), 1)
    end
end
if wait > 0 then return wait end
for _, key in ipairs(KEYS) do
    if redis.call('INCR', key) == 1 then
        redis.call('EXPIRE', key, ARGV[#KEYS + 1])
    end
end
return 0
"""


class AuthError(Exception):
    def __init__(self, status: int, code: str, title: str, retry_after: int | None = None):
        self.status = status
        self.code = code
        self.title = title
        self.retry_after = retry_after


class PasswordInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: Annotated[SecretStr, Field(min_length=1, max_length=128)]


class Login(PasswordInput):
    email: Annotated[str, Field(min_length=1, max_length=254)]


class AccountTokenUse(PasswordInput):
    token: Annotated[SecretStr, Field(min_length=1, max_length=128)]
    password: Annotated[SecretStr, Field(min_length=15, max_length=128)]


class SessionView(BaseModel):
    user_id: UUID
    csrf_token: str
    authenticated_at: datetime
    idle_expires_at: datetime
    absolute_expires_at: datetime


class BootstrapToken(BaseModel):
    token: str
    expires_at: datetime


def normalize_email(value: str) -> str:
    return value.strip().lower()


def valid_email(value: str) -> bool:
    local, sep, domain = value.partition("@")
    return bool(
        sep
        and local
        and "." in domain
        and not domain.startswith(".")
        and not domain.endswith(".")
        and "@" not in domain
        and len(value) <= 254
        and all(c.isprintable() and not c.isspace() for c in value)
    )


def digest(secret: str) -> bytes:
    return hashlib.sha256(secret.encode()).digest()


def signing_key(settings: Settings) -> bytes:
    if settings.auth_key is None:
        raise AuthError(503, "SERVICE_UNAVAILABLE", "Authentication unavailable")
    return bytes.fromhex(settings.auth_key.get_secret_value())


def sign(key: bytes, purpose: str, value: str) -> bytes:
    return hmac.digest(key, f"{purpose}:{value}".encode(), "sha256")


def trusted_origin(request: Request) -> None:
    settings = request.app.state.settings
    signing_key(settings)
    if request.headers.getlist("origin") != [settings.auth_origin]:
        raise AuthError(403, "CSRF_FAILED", "Request origin rejected")


def request_ip(value: str):
    address = ip_address(value)
    if "%" in value:
        raise ValueError("Scoped address is not accepted")
    return getattr(address, "ipv4_mapped", None) or address


def gateway_client(request: Request) -> str:
    """Accept one address only from the configured socket peer."""
    peer = request.client.host if request.client else ""
    trusted = request.app.state.settings.trusted_gateway_ip
    if trusted is None:
        return peer
    try:
        if request_ip(peer) != request_ip(str(trusted)):
            raise ValueError("Peer is not the gateway")
        forwarded = request.headers.getlist("x-evinexus-client-ip")
        if len(forwarded) != 1:
            raise ValueError("One gateway address is required")
        return str(request_ip(forwarded[0]))
    except ValueError:
        raise AuthError(403, "INGRESS_REQUIRED", "Request must use the approved gateway") from None


def rate_limit(request: Request, operation: str, subject: str | None = None) -> None:
    key = signing_key(request.app.state.settings)
    source = gateway_client(request) or "unknown"
    try:
        address = request_ip(source)
        source = (
            str(ip_network(f"{address}/64", strict=False)) if address.version == 6 else str(address)
        )
    except ValueError:
        # ASGI test transports and absent clients share an unattributed bucket.
        source = "unknown"
    budgets = [("global", "", 600), ("source", source, 60)]
    if subject is not None:
        # One origin cannot exhaust a global account quota for that account.
        budgets.append(("source-subject", f"{source}|{subject}", 8))
    keys = [
        "evinexus:auth:" + sign(key, f"limit:{operation}:{category}", value).hex()
        for category, value, _ in budgets
    ]
    try:
        wait = request.app.state.dependencies.broker.eval(
            LIMIT_SCRIPT, len(keys), *keys, *(maximum for _, _, maximum in budgets), 300
        )
    except RedisError:
        raise AuthError(503, "SERVICE_UNAVAILABLE", "Authentication unavailable") from None
    if wait:
        raise AuthError(429, "RATE_LIMITED", "Too many authentication attempts", wait)


def lock_user(db: DatabaseSession, *conditions) -> User | None:
    return db.scalar(
        select(User).options(undefer(User.password_hash)).where(*conditions).with_for_update()
    )


def verify_password(user: User | None, password: SecretStr) -> bool:
    encoded = user.password_hash if user and user.status == "ACTIVE" else None
    try:
        HASHER.verify(encoded or DUMMY_HASH, password.get_secret_value())
    except (VerificationError, InvalidHashError):
        return False
    return encoded is not None


def unauthenticated() -> AuthError:
    return AuthError(401, "AUTH_REQUIRED", "Authentication required")


def credential_error() -> AuthError:
    return AuthError(401, "INVALID_CREDENTIALS", "Invalid credentials")


def active_session(
    db: DatabaseSession,
    request: Request,
    token: str | None,
    csrf: str | None = None,
    *,
    mutation: bool = False,
    also_lock: UUID | tuple[UUID, ...] | None = None,
) -> tuple[Session, User, datetime]:
    key = signing_key(request.app.state.settings)
    if mutation:
        trusted_origin(request)
    if token is None or len(token) != 43:
        raise unauthenticated()
    criteria = Session.token_digest == digest(token)
    user_id = db.scalar(select(Session.user_id).where(criteria))
    if user_id is None:
        raise unauthenticated()
    others = also_lock if isinstance(also_lock, tuple) else (also_lock,) if also_lock else ()
    locked = db.scalars(
        select(User)
        .options(undefer(User.password_hash))
        .where(
            User.id.in_((user_id, *others)),
        )
        .order_by(User.id)
        .with_for_update()
    ).all()
    user = next((row for row in locked if row.id == user_id), None)
    session = db.scalar(select(Session).where(criteria).with_for_update())
    now = datetime.now(UTC)
    if (
        not user
        or user.status != "ACTIVE"
        or not session
        or session.revoked_at
        or now >= min(session.last_seen_at + IDLE, session.absolute_expires_at)
        or not hmac.compare_digest(session.csrf_digest, digest(sign(key, "csrf", token).hex()))
    ):
        raise unauthenticated()
    if mutation and (
        csrf is None
        or len(csrf) != 64
        or not hmac.compare_digest(digest(csrf), session.csrf_digest)
        or len(request.headers.getlist("x-csrf-token")) != 1
    ):
        raise AuthError(403, "CSRF_FAILED", "Request token rejected")
    return session, user, now


def session_view(settings: Settings, session: Session, token: str) -> SessionView:
    return SessionView(
        user_id=session.user_id,
        csrf_token=sign(signing_key(settings), "csrf", token).hex(),
        authenticated_at=session.authenticated_at,
        idle_expires_at=min(session.last_seen_at + IDLE, session.absolute_expires_at),
        absolute_expires_at=session.absolute_expires_at,
    )


def issue_session(
    db: DatabaseSession,
    response: Response,
    settings: Settings,
    user: User,
    now: datetime,
    absolute: datetime,
) -> SessionView:
    token = token_urlsafe(32)
    session = Session(
        user_id=user.id,
        created_at=now,
        authenticated_at=now,
        last_seen_at=now,
        absolute_expires_at=absolute,
        token_digest=digest(token),
        csrf_digest=digest(sign(signing_key(settings), "csrf", token).hex()),
    )
    db.add(session)
    response.set_cookie(
        COOKIE,
        token,
        max_age=int((absolute - now).total_seconds()),
        httponly=True,
        secure=True,
        samesite="lax",
        path="/",
    )
    return session_view(settings, session, token)


@router.post("/sessions", status_code=201, operation_id="createSession")
def login(body: Login, request: Request, response: Response) -> SessionView:
    trusted_origin(request)
    email = normalize_email(body.email)
    rate_limit(request, "login", email)
    with request.app.state.dependencies.sessions.begin() as db:
        user = lock_user(db, User.email == email) if valid_email(email) else None
        if not verify_password(user, body.password) or user is None:
            raise credential_error()
        if HASHER.check_needs_rehash(user.password_hash):
            user.password_hash = HASHER.hash(body.password.get_secret_value())
        now = datetime.now(UTC)
        previous = request.cookies.get(COOKIE)
        if previous and len(previous) == 43:
            db.execute(
                update(Session)
                .where(
                    Session.user_id == user.id,
                    Session.token_digest == digest(previous),
                    Session.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )
        system_event(db, request, "SESSION_CREATED", user.id)
        response.headers["Location"] = "/api/v1/sessions/current"
        return issue_session(db, response, request.app.state.settings, user, now, now + ABSOLUTE)


@router.get("/sessions/current", operation_id="getSession")
def current(
    request: Request,
    token: Annotated[str | None, Security(cookie_scheme)],
) -> SessionView:
    with request.app.state.dependencies.sessions.begin() as db:
        session, _, now = active_session(db, request, token)
        session.last_seen_at = now
        return session_view(request.app.state.settings, session, token)


@router.delete("/sessions/current", status_code=204, operation_id="revokeSession")
def logout(
    request: Request,
    response: Response,
    token: Annotated[str | None, Security(cookie_scheme)],
    csrf: Annotated[str | None, Security(csrf_scheme)],
) -> None:
    with request.app.state.dependencies.sessions.begin() as db:
        session, actor, now = active_session(db, request, token, csrf, mutation=True)
        session.revoked_at = now
        system_event(db, request, "SESSION_REVOKED", actor.id)
    response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="lax", path="/")


@router.post("/sessions/current/reauthentication", operation_id="refreshAuthentication")
def reauthenticate(
    body: PasswordInput,
    request: Request,
    response: Response,
    token: Annotated[str | None, Security(cookie_scheme)],
    csrf: Annotated[str | None, Security(csrf_scheme)],
) -> SessionView:
    trusted_origin(request)
    rate_limit(request, "reauthenticate", token if token and len(token) == 43 else None)
    with request.app.state.dependencies.sessions.begin() as db:
        session, user, now = active_session(db, request, token, csrf, mutation=True)
        if not verify_password(user, body.password):
            raise credential_error()
        session.revoked_at = now
        system_event(db, request, "SESSION_REAUTHENTICATED", user.id)
        return issue_session(
            db, response, request.app.state.settings, user, now, session.absolute_expires_at
        )


def consume_token(
    body: AccountTokenUse, request: Request, purpose: Literal["INVITE", "RESET"]
) -> None:
    trusted_origin(request)
    rate_limit(request, purpose, body.token.get_secret_value())
    with request.app.state.dependencies.sessions.begin() as db:
        criteria = AccountToken.secret_digest == digest(body.token.get_secret_value())
        user_id = db.scalar(select(AccountToken.user_id).where(criteria))
        if user_id is None:
            raise credential_error()
        user = lock_user(db, User.id == user_id)
        record = db.scalar(select(AccountToken).where(criteria).with_for_update())
        now = datetime.now(UTC)
        required_status = "INVITED" if purpose == "INVITE" else "ACTIVE"
        if (
            not user
            or user.status != required_status
            or record is None
            or record.purpose != purpose
            or record.revoked_at
            or record.consumed_at
            or record.expires_at <= now
        ):
            raise credential_error()
        user.password_hash = HASHER.hash(body.password.get_secret_value())
        user.status = "ACTIVE"
        user.row_version += 1
        record.consumed_at = now
        system_event(db, request, "ACCOUNT_TOKEN_CONSUMED", user.id, purpose=purpose)
        db.execute(
            update(Session)
            .where(Session.user_id == user.id, Session.revoked_at.is_(None))
            .values(revoked_at=now)
        )


@router.post("/account-activations", status_code=204, operation_id="activateAccount")
def activate(body: AccountTokenUse, request: Request) -> None:
    consume_token(body, request, "INVITE")


@router.post("/password-resets", status_code=204, operation_id="resetPassword")
def reset(body: AccountTokenUse, request: Request) -> None:
    consume_token(body, request, "RESET")


def issue_account_token(
    request: Request,
    user_id: UUID,
    token: str | None,
    csrf: str | None,
    purpose: Literal["INVITE", "RESET"],
) -> BootstrapToken:
    with request.app.state.dependencies.sessions.begin() as db:
        session, admin, now = active_session(db, request, token, csrf, mutation=True)
        if not can_access(db, admin.id, "account.manage"):
            raise AuthError(403, "FORBIDDEN", "Permission denied")
        if now - session.authenticated_at >= FRESH:
            raise AuthError(403, "FRESH_AUTH_REQUIRED", "Fresh authentication required")
        target = lock_user(db, User.id == user_id)
        if target is None:
            raise AuthError(404, "NOT_FOUND", "Resource unavailable")
        if target.status != ("INVITED" if purpose == "INVITE" else "ACTIVE"):
            raise AuthError(409, "STATE_CONFLICT", "Account state prevents token issuance")
        now = datetime.now(UTC)
        db.execute(
            update(AccountToken)
            .where(
                AccountToken.user_id == target.id,
                AccountToken.purpose == purpose,
                AccountToken.consumed_at.is_(None),
                AccountToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        secret = token_urlsafe(32)
        expiry = now + TOKEN_LIFETIME
        db.add(
            AccountToken(
                user_id=user_id,
                purpose=purpose,
                secret_digest=digest(secret),
                expires_at=expiry,
                created_at=now,
            )
        )
        actor_id = admin.id
        system_event(
            db, request, "ACCOUNT_TOKEN_ISSUED", actor_id, purpose=purpose, target_id=str(user_id)
        )
    log.info(
        json.dumps(
            {
                "event": "account_token_issued",
                "purpose": purpose,
                "actor_id": str(actor_id),
                "user_id": str(user_id),
                "correlation_id": str(request.state.correlation_id),
            }
        )
    )
    return BootstrapToken(token=secret, expires_at=expiry)


@router.post(
    "/admin/users/{userId}/activation-token", status_code=201, operation_id="issueActivationToken"
)
def issue_invite(
    request: Request,
    userId: UUID,
    token: Annotated[str | None, Security(cookie_scheme)],
    csrf: Annotated[str | None, Security(csrf_scheme)],
) -> BootstrapToken:
    return issue_account_token(request, userId, token, csrf, "INVITE")


@router.post("/admin/users/{userId}/reset-token", status_code=201, operation_id="issueResetToken")
def issue_reset(
    request: Request,
    userId: UUID,
    token: Annotated[str | None, Security(cookie_scheme)],
    csrf: Annotated[str | None, Security(csrf_scheme)],
) -> BootstrapToken:
    return issue_account_token(request, userId, token, csrf, "RESET")
