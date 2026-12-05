import json
from uuid import UUID

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from evinexus.celery_app import create_celery
from evinexus.health import Dependencies
from evinexus.main import create_app
from evinexus.settings import Settings


def test_liveness_and_runtime_openapi(test_settings):
    with TestClient(create_app(lambda: test_settings)) as http:
        response = http.get("/api/v1/health/live")
        assert response.json() == {"status": "alive"}
        assert response.headers["cache-control"] == "no-store"
        UUID(response.headers["x-correlation-id"])
        schema = http.get("/api/v1/openapi.json").json()
        assert {"/api/v1/health/live", "/api/v1/health/ready", "/api/v1/sessions"} <= set(
            schema["paths"]
        )
        errors = schema["paths"]["/api/v1/health/ready"]["get"]["responses"]["503"]["content"]
        assert set(errors) == {"application/problem+json"}
        assert "HealthProblem" in schema["components"]["schemas"]


def test_readiness_is_unavailable_without_dependencies(test_settings):
    with TestClient(create_app(lambda: test_settings)) as http:
        response = http.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["code"] == "DEPENDENCY_UNAVAILABLE"
    assert body["correlation_id"] == response.headers["x-correlation-id"]
    assert set(body["dependencies"].values()) == {"unavailable"}


def test_request_logs_and_problems_omit_sensitive_data(test_settings, caplog):
    app = create_app(lambda: test_settings)

    @app.get("/probe/{item}")
    def failing(item: str):
        raise RuntimeError(f"private credentials: {item}")

    @app.get("/rejected/{item}")
    def rejected(item: str):
        raise HTTPException(status_code=403, detail=f"private evidence: {item}")

    with caplog.at_level("INFO", logger="evinexus.http"), TestClient(app) as http:
        for path, status in [("probe", 500), ("rejected", 403), ("missing", 404)]:
            response = http.get(
                f"/{path}/secret-path?secret-query=1",
                headers={
                    "Authorization": "Bearer secret-token",
                    "X-Correlation-ID": "secret-incoming",
                },
            )
            assert response.status_code == status
            assert response.headers["content-type"] == "application/problem+json"
            assert response.json()["correlation_id"] == response.headers["x-correlation-id"]
            assert "secret" not in response.text
    logs = [json.loads(row.getMessage()) for row in caplog.records if row.name == "evinexus.http"]
    assert [row["route"] for row in logs] == ["/probe/{item}", "/rejected/{item}", "unmatched"]
    assert "secret" not in json.dumps(logs)


def test_production_requires_verified_tls(test_settings):
    config = test_settings.model_dump()
    config["environment"] = "production"
    with pytest.raises(ValidationError, match="verify-full"):
        Settings(**config)
    config["database_url"] = (
        "postgresql+psycopg://unused:offline@127.0.0.1:1/offline?sslmode=verify-full"
    )
    for insecure_option in ("ssl_cert_reqs=none", "ssl_check_hostname=false"):
        config["redis_url"] = f"rediss://:offline@127.0.0.1:1/0?{insecure_option}"
        with pytest.raises(ValidationError) as error:
            Settings(**config)
        assert "offline" not in str(error.value)
    config.update(
        redis_url="rediss://:offline@127.0.0.1:1/0",
        minio_secure=True,
        auth_key="a" * 64,
        auth_origin="https://example.test",
    )
    assert Settings(**config).environment == "production"


def test_celery_disables_non_json_payloads_and_result_storage(monkeypatch):
    monkeypatch.setenv("EVINEXUS_ENVIRONMENT", "test")
    worker = create_celery("redis://:offline@127.0.0.1:1/0")
    try:
        assert worker.conf.accept_content == ["json"]
        assert worker.conf.task_ignore_result is True
        assert worker.conf.result_backend is None
    finally:
        worker.close()


def test_readiness_catches_private_dependency_failure(test_settings, monkeypatch):
    def unavailable(_self):
        raise RuntimeError("postgres://private:private@internal-host/database")

    monkeypatch.setattr(Dependencies, "postgres_ready", unavailable)
    with TestClient(create_app(lambda: test_settings)) as http:
        response = http.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert "internal-host" not in response.text


def test_ingress_rejects_untrusted_peer_and_duplicate_identity(test_settings):
    settings = test_settings.model_copy(update={"trusted_gateway_ip": "192.0.2.2"})
    app = create_app(lambda: settings)
    header = "X-EviNexus-Client-IP"
    with TestClient(app, client=("192.0.2.3", 1234)) as direct:
        assert (
            direct.get("/api/v1/sessions/current", headers={header: "192.0.2.8"}).json()["code"]
            == "INGRESS_REQUIRED"
        )
    with TestClient(app, client=("192.0.2.2", 1234)) as gateway:
        for headers in (
            [],
            [(header, "not-an-ip")],
            [(header, "192.0.2.3"), (header, "192.0.2.4")],
        ):
            assert gateway.get("/api/v1/health/live", headers=headers).status_code == 403
        assert gateway.get("/api/v1/health/live", headers={header: "192.0.2.8"}).status_code == 200
    with TestClient(app, client=("127.0.0.1", 1234)) as local:
        assert local.get("/api/v1/health/live").status_code == 200
        assert local.get("/api/v1/sessions/current").status_code == 403
