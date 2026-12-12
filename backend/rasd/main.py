"""FastAPI application factory: middleware, structured errors, health endpoints and /api/v1 routers."""

from __future__ import annotations

import json
import logging
import time

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from rasd.api.common import ApiError, client_ip_var, new_request_id, request_id_var
from rasd.api.ratelimit import limiter
from rasd.config import get_settings
from rasd.db import system_session
from rasd.services import register_handlers

log = logging.getLogger("rasd.api")

API_PREFIX = "/api/v1"

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
    "Cache-Control": "no-store",
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {"ts": self.formatTime(record), "level": record.levelname, "logger": record.name,
               "msg": record.getMessage(), "request_id": request_id_var.get()}
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out)


def configure_logging() -> None:
    root = logging.getLogger()
    if not any(isinstance(h.formatter, JsonFormatter) for h in root.handlers):
        h = logging.StreamHandler()
        h.setFormatter(JsonFormatter())
        root.handlers = [h]
        root.setLevel(logging.INFO)


def _error(status: int, code: str, message: str, details=None, headers: dict | None = None) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "request_id": request_id_var.get()}}
    if details is not None:
        body["error"]["details"] = details
    return JSONResponse(body, status_code=status, headers=headers)


def _client_ip(request: Request) -> str:
    # Only the direct peer is trusted. A reverse proxy must be configured to overwrite, not append, this header.
    if get_settings().trust_proxy_headers:
        fwd = request.headers.get("x-real-ip")
        if fwd:
            return fwd[:64]
    return request.client.host if request.client else "unknown"


def create_app() -> FastAPI:
    s = get_settings()
    configure_logging()
    register_handlers()
    docs = s.environment != "production"
    app = FastAPI(
        title="RASD API", version="1.0.0",
        description="RASD financial intelligence and compliance orchestration API (synthetic environment build).",
        docs_url=f"{API_PREFIX}/docs" if docs else None, redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json" if docs else None,
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = new_request_id(request.headers.get("x-request-id"))
        request_id_var.set(rid)
        ip = _client_ip(request)
        client_ip_var.set(ip)
        start = time.perf_counter()
        path = request.url.path
        # Rate limiting: a strict bucket for authentication endpoints, a general one for everything else.
        if path.startswith(API_PREFIX):
            if path.startswith(f"{API_PREFIX}/auth/login") or path.startswith(f"{API_PREFIX}/auth/mfa"):
                ok, reset = limiter().hit(f"auth:{ip}", s.login_rate_limit_per_minute)
            else:
                ok, reset = limiter().hit(f"api:{ip}", s.rate_limit_per_minute)
            if not ok:
                resp = _error(429, "rate_limited", "Too many requests", headers={"Retry-After": str(reset)})
                resp.headers["X-Request-ID"] = rid
                return resp
        if request.method in ("POST", "PUT", "PATCH") and path.startswith(API_PREFIX):
            ctype = request.headers.get("content-type", "")
            if not (ctype.startswith("application/json") or ctype.startswith("multipart/form-data") or ctype == ""):
                return _error(415, "unsupported_media_type", "Use application/json or multipart/form-data")
            length = request.headers.get("content-length")
            if length and length.isdigit() and int(length) > (s.max_upload_mb + 1) * 1024 * 1024:
                return _error(413, "payload_too_large", f"Request body exceeds {s.max_upload_mb} MB")
        try:
            response = await call_next(request)
        except Exception:
            log.exception("unhandled error on %s %s", request.method, path)
            response = _error(500, "internal_error", "An internal error occurred")
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if s.cookie_secure:
            response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        response.headers["X-Request-ID"] = rid
        if path.startswith(f"{API_PREFIX}/docs"):
            # Swagger UI needs its own scripts; the docs are disabled in production anyway.
            del response.headers["Content-Security-Policy"]
        log.info("%s %s %s %.1fms", request.method, path, response.status_code, (time.perf_counter() - start) * 1000)
        return response

    if s.trusted_hosts and "*" not in s.trusted_hosts:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=s.trusted_hosts)
    if s.cors_origins:
        app.add_middleware(
            CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Content-Type", "X-CSRF-Token", "Idempotency-Key", "If-Match", "X-Request-ID"],
            expose_headers=["X-Request-ID", "Retry-After", "Content-Disposition"],
        )

    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):
        return _error(exc.status, exc.code, exc.message, exc.details)

    @app.exception_handler(StaleDataError)
    async def _stale(request: Request, exc: StaleDataError):
        return _error(409, "version_conflict", "The record was changed by someone else; reload and retry")

    @app.exception_handler(IntegrityError)
    async def _integrity(request: Request, exc: IntegrityError):
        log.warning("integrity error: %s", type(exc.orig).__name__)
        return _error(409, "conflict", "The change conflicts with existing data")

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        details = [{"loc": [str(x) for x in e.get("loc", [])], "msg": e.get("msg"), "type": e.get("type")}
                   for e in exc.errors()[:30]]
        return _error(422, "validation_error", "Request validation failed", details)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return _error(exc.status_code, code, str(exc.detail))

    @app.get(f"{API_PREFIX}/health/live", tags=["health"])
    def live() -> dict:
        return {"status": "ok"}

    @app.get(f"{API_PREFIX}/health/ready", tags=["health"])
    def ready():
        checks = {}
        try:
            with system_session() as db:
                db.execute(text("SELECT 1"))
                head = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
            checks["database"] = "ok"
            checks["schema_version"] = head
        except Exception as exc:  # noqa: BLE001
            checks["database"] = f"error: {type(exc).__name__}"
        checks["rate_limiter"] = limiter().backend
        ok = checks["database"] == "ok"
        return JSONResponse({"status": "ready" if ok else "not_ready", "checks": checks}, status_code=200 if ok else 503)

    from rasd.api.routers import ROUTERS

    for r in ROUTERS:
        app.include_router(r, prefix=API_PREFIX)
    return app


app = create_app()
