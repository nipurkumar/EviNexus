"""Process configuration. Settings are loaded when the application starts."""

from ipaddress import IPv4Address, IPv6Address
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EVINEXUS_", hide_input_in_errors=True)

    environment: Literal["development", "test", "production"] = "production"
    database_url: SecretStr
    redis_url: SecretStr
    minio_endpoint: str
    minio_access_key: SecretStr
    minio_secret_key: SecretStr
    auth_origin: str | None = None
    auth_key: SecretStr | None = None
    trusted_gateway_ip: IPv4Address | IPv6Address | None = None
    minio_secure: bool = True
    originals_bucket: str = "evinexus-originals"
    derived_bucket: str = "evinexus-derived"

    @field_validator("database_url")
    @classmethod
    def require_postgres(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
            valid = url.drivername == "postgresql+psycopg" and bool(
                url.host and url.database and url.username and url.password
            )
        except (ArgumentError, ValueError):
            valid = False
        if not valid:
            raise ValueError("database URL requires postgresql+psycopg and explicit credentials")
        return value

    @field_validator("redis_url")
    @classmethod
    def require_redis(cls, value: SecretStr) -> SecretStr:
        try:
            url = urlsplit(value.get_secret_value())
            valid = url.scheme in {"redis", "rediss"} and bool(url.hostname and url.password)
            _ = url.port
            query = parse_qs(url.query, keep_blank_values=True)
            valid = (
                valid
                and all(mode == "required" for mode in query.get("ssl_cert_reqs", []))
                and all(mode.lower() == "true" for mode in query.get("ssl_check_hostname", []))
            )
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("broker URL requires a password and verified TLS when using rediss")
        return value

    @field_validator("minio_endpoint")
    @classmethod
    def endpoint_only(cls, value: str) -> str:
        parsed = urlsplit(f"//{value}")
        if not parsed.hostname or parsed.username or parsed.path or parsed.query or parsed.fragment:
            raise ValueError("MinIO endpoint must be a host with an optional port")
        return value

    @model_validator(mode="after")
    def enforce_security(self) -> "Settings":
        if (
            not self.minio_access_key.get_secret_value()
            or not self.minio_secret_key.get_secret_value()
        ):
            raise ValueError("MinIO credentials must be present")
        if self.originals_bucket == self.derived_bucket:
            raise ValueError("original and derived buckets must be distinct")
        if (self.auth_origin is None) != (self.auth_key is None):
            raise ValueError("auth origin and signing key must be configured together")
        if self.auth_key is not None:
            key = self.auth_key.get_secret_value()
            if len(key) != 64 or any(c not in "0123456789abcdef" for c in key):
                raise ValueError("authentication key must use 64 lowercase hex characters")
            origin = urlsplit(self.auth_origin or "")
            if (
                origin.scheme not in {"http", "https"}
                or not origin.hostname
                or (origin.path or origin.query or origin.fragment or origin.username is not None)
            ):
                raise ValueError("authentication origin must be an exact HTTP origin")
            _ = origin.port
        if self.environment == "production":
            url = make_url(self.database_url.get_secret_value())
            if url.query.get("sslmode") != "verify-full":
                raise ValueError("production PostgreSQL requires sslmode=verify-full")
            if not self.minio_secure or not self.redis_url.get_secret_value().startswith(
                "rediss://"
            ):
                raise ValueError("production Redis and MinIO require TLS")
            if not self.auth_origin or not self.auth_origin.startswith("https://"):
                raise ValueError(
                    "production authentication requires an HTTPS origin and signing key"
                )
        return self
