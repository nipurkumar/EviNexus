"""ASGI entry point for the versioned backend."""

import json
import logging
from collections.abc import Callable
from contextlib import asynccontextmanager
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException
from starlette.routing import Route

from .administration import router as administration_router
from .auth import AuthError, gateway_client
from .auth import router as auth_router
from .custody import router as custody_router
from .dashboard import router as dashboard_router
from .evidence import router as evidence_router
from .health import Dependencies, DependencyState, Readiness
from .jobs import router as jobs_router
from .ledger import router as ledger_router
from .processing_outputs import router as outputs_router
from .quarantine import router as quarantine_router
from .reports import router as reports_router
from .retention import router as retention_router
from .settings import Settings
from .workspace import router as workspace_router

log = logging.getLogger("evinexus.http")


class Problem(BaseModel):
    type: str
    title: str
    status: int
    code: str
    correlation_id: UUID


class HealthProblem(Problem):
    dependencies: DependencyState


class Liveness(BaseModel):
    status: Literal["alive"] = "alive"


def problem(request: Request, status: int, code: str, title: str) -> JSONResponse:
    body = Problem(
        type="about:blank",
        title=title,
        status=status,
        code=code,
        correlation_id=request.state.correlation_id,
    )
    return JSONResponse(body.model_dump(mode="json"), status, media_type="application/problem+json")


def create_app(settings_factory: Callable[[], Settings] = Settings) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings_factory()
        dependencies = Dependencies(app.state.settings)
        app.state.dependencies = dependencies
        try:
            yield
        finally:
            dependencies.close()

    app = FastAPI(
        title="EviNexus API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/v1/openapi.json",
    )

    @app.middleware("http")
    async def request_metadata(request: Request, next_handler):
        started = monotonic()
        request.state.correlation_id = uuid4()
        try:
            if request.app.state.settings.trusted_gateway_ip is not None:
                local_probe = (
                    request.method == "GET"
                    and request.url.path in {"/api/v1/health/live", "/api/v1/health/ready"}
                    and request.client is not None
                    and request.client.host in {"127.0.0.1", "::1"}
                )
                if not local_probe:
                    gateway_client(request)
            response = await next_handler(request)
        except AuthError as error:
            response = problem(request, error.status, error.code, error.title)
        except Exception:  # noqa: BLE001
            response = problem(request, 500, "INTERNAL_ERROR", "Internal server error")
        response.headers["X-Correlation-ID"] = str(request.state.correlation_id)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        route = request.scope.get("route")
        template = route.path if isinstance(route, Route) else "unmatched"
        # Log only server-controlled route templates and fixed metadata. Never log URLs,
        # headers, bodies, exception strings or validation input.
        log.log(
            logging.ERROR if response.status_code >= 500 else logging.INFO,
            json.dumps(
                {
                    "event": "http_request",
                    "route": template,
                    "status": response.status_code,
                    "correlation_id": str(request.state.correlation_id),
                    "duration_ms": round((monotonic() - started) * 1000, 1),
                }
            ),
        )
        return response

    @app.exception_handler(AuthError)
    async def auth_problem(request: Request, error: AuthError):
        result = problem(request, error.status, error.code, error.title)
        if error.retry_after is not None:
            result.headers["Retry-After"] = str(error.retry_after)
        return result

    app.include_router(auth_router)
    app.include_router(workspace_router)
    app.include_router(evidence_router)
    app.include_router(dashboard_router)
    app.include_router(quarantine_router)
    app.include_router(outputs_router)
    for router in (
        administration_router,
        custody_router,
        jobs_router,
        ledger_router,
        reports_router,
        retention_router,
    ):
        app.include_router(router)

    @app.exception_handler(HTTPException)
    async def http_problem(request: Request, exception: HTTPException):
        messages = {
            404: ("NOT_FOUND", "Resource unavailable"),
            405: ("METHOD_NOT_ALLOWED", "Method not allowed"),
        }
        code, title = messages.get(exception.status_code, ("REQUEST_REJECTED", "Request rejected"))
        result = problem(request, exception.status_code, code, title)
        if exception.status_code == 405 and exception.headers and "Allow" in exception.headers:
            result.headers["Allow"] = exception.headers["Allow"]
        return result

    @app.exception_handler(RequestValidationError)
    async def validation_problem(request: Request, _exception: RequestValidationError):
        return problem(request, 422, "VALIDATION_FAILED", "Request validation failed")

    @app.get("/api/v1/health/live", response_model=Liveness)
    def live() -> Liveness:
        return Liveness()

    @app.get(
        "/api/v1/health/ready",
        response_model=Readiness,
        responses={
            503: {
                "description": "A dependency is unavailable",
                "content": {
                    "application/problem+json": {
                        "schema": {"$ref": "#/components/schemas/HealthProblem"}
                    },
                },
                "model": HealthProblem,
            }
        },
    )
    def ready(request: Request):
        result = request.app.state.dependencies.readiness()
        if result.status == "ready":
            return result
        body = HealthProblem(
            type="about:blank",
            title="Dependency unavailable",
            status=503,
            code="DEPENDENCY_UNAVAILABLE",
            correlation_id=request.state.correlation_id,
            dependencies=result.dependencies,
        )
        return JSONResponse(
            body.model_dump(mode="json"),
            status_code=503,
            media_type="application/problem+json",
        )

    original_openapi = app.openapi

    def openapi():
        schema = original_openapi()
        response = schema["paths"]["/api/v1/health/ready"]["get"]["responses"]["503"]
        response["content"].pop("application/json", None)
        problem_schema = Problem.model_json_schema()
        schema["components"]["schemas"]["Problem"] = problem_schema
        for path, operations in schema["paths"].items():
            if path.startswith("/api/v1/health/"):
                continue
            for method, operation in operations.items():
                for parameter in operation.get("parameters", ()):
                    if parameter["name"] == "If-Match":
                        parameter["required"] = True
                if method != "get" and "security" in operation:
                    operation["security"] = [{"sessionCookie": [], "csrfHeader": []}]
                for status in ("401", "403", "422", "429", "500", "503"):
                    operation["responses"][status] = {
                        "description": "Request declined",
                        "content": {
                            "application/problem+json": {
                                "schema": {"$ref": "#/components/schemas/Problem"},
                            }
                        },
                    }
                if path.startswith(
                    (
                        "/api/v1/admin/",
                        "/api/v1/cases",
                        "/api/v1/evidence",
                        "/api/v1/investigations",
                        "/api/v1/acquisitions",
                    )
                ):
                    for status in ("400", "404", "409", "412", "413", "415", "428"):
                        operation["responses"][status] = operation["responses"]["403"]
        return schema

    app.openapi = openapi

    return app


app = create_app()
