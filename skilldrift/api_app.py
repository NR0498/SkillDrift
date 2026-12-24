from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import threading
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

import requests
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from skilldrift.config import Settings, get_settings
from skilldrift.db import (
    dispose_engines,
    get_jobs_engine,
    get_trends_engine,
    initialize_databases,
)
from skilldrift.logging import configure_logging, request_id_var
from skilldrift.observability import init_sentry
from skilldrift.repository import TrendRepository
from skilldrift.schemas import (
    DatasetStatsResponse,
    HealthResponse,
    SearchResponse,
    SkillDetail,
    SkillSummary,
)
from skilldrift.search import SearchUnavailable, SolrSearch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = PROJECT_ROOT / "static"
logger = logging.getLogger(__name__)

DAILY_CACHE_CONTROL = "public, max-age=60, s-maxage=300, stale-while-revalidate=3600"
SEARCH_CACHE_CONTROL = "public, max-age=60, s-maxage=120"
SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class SlidingWindowRateLimiter:
    """Lightweight per-IP sliding-window rate limiter for public read endpoints."""

    def __init__(self, search_per_min: int = 60, default_per_min: int = 120) -> None:
        self.search_per_min = search_per_min
        self.default_per_min = default_per_min
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()

    def check(self, client_ip: str, bucket: str, limit: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - 60.0
        key = (client_ip, bucket)
        with self._lock:
            window = self._hits[key]
            while window and window[0] < cutoff:
                window.popleft()
            if len(window) >= limit:
                retry_after = max(1, math.ceil(60.0 - (now - window[0])))
                return False, retry_after
            window.append(now)
            return True, 0


def _client_ip_from_scope(scope: Scope, headers: Headers) -> str:
    forwarded = headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    client = scope.get("client")
    if client and client[0]:
        return str(client[0])
    return "unknown"


class SecurityAndObservabilityMiddleware:
    """Pure ASGI middleware for X-Request-ID, rate limiting, security headers, and access logs."""

    def __init__(
        self,
        app: ASGIApp,
        settings: Settings,
        csp_header: str,
        rate_limiter: SlidingWindowRateLimiter,
    ) -> None:
        self.app = app
        self.settings = settings
        self.csp_header = csp_header
        self.rate_limiter = rate_limiter

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        incoming_id = (headers.get("x-request-id") or "").strip()
        req_id = (
            incoming_id
            if incoming_id and SAFE_REQUEST_ID_RE.match(incoming_id)
            else uuid.uuid4().hex
        )
        token = request_id_var.set(req_id)
        started = time.perf_counter()
        path = scope.get("path", "")
        method = scope.get("method", "GET")
        status_code = 500

        try:
            if self.settings.rate_limit_enabled and (
                path in {"/search", "/stats"} or path.startswith("/skills")
            ):
                is_search = path == "/search"
                bucket = "search" if is_search else "default"
                limit = (
                    self.rate_limiter.search_per_min
                    if is_search
                    else self.rate_limiter.default_per_min
                )
                allowed, retry_after = self.rate_limiter.check(
                    _client_ip_from_scope(scope, headers), bucket, limit
                )
                if not allowed:
                    status_code = status.HTTP_429_TOO_MANY_REQUESTS
                    resp = JSONResponse(
                        status_code=status_code,
                        content={"detail": "Rate limit exceeded. Please retry shortly."},
                        headers={"Retry-After": str(retry_after), "X-Request-ID": req_id},
                    )
                    await resp(scope, receive, send)
                    return

            async def send_wrapper(message: Message) -> None:
                nonlocal status_code
                if message["type"] == "http.response.start":
                    status_code = message["status"]
                    resp_headers = MutableHeaders(scope=message)
                    resp_headers["X-Request-ID"] = req_id
                    if "x-content-type-options" not in resp_headers:
                        resp_headers["X-Content-Type-Options"] = "nosniff"
                    if "x-frame-options" not in resp_headers:
                        resp_headers["X-Frame-Options"] = "DENY"
                    if "referrer-policy" not in resp_headers:
                        resp_headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
                    if "permissions-policy" not in resp_headers:
                        resp_headers["Permissions-Policy"] = (
                            "camera=(), microphone=(), geolocation=(self)"
                        )
                    if "content-security-policy" not in resp_headers:
                        resp_headers["Content-Security-Policy"] = self.csp_header
                    if (
                        self.settings.is_production
                        and "strict-transport-security" not in resp_headers
                    ):
                        resp_headers["Strict-Transport-Security"] = (
                            "max-age=63072000; includeSubDomains; preload"
                        )
                    if "cache-control" not in resp_headers:
                        if path.startswith("/static/fonts/"):
                            resp_headers["Cache-Control"] = "public, max-age=31536000, immutable"
                        elif path.startswith("/static/media/"):
                            resp_headers["Cache-Control"] = (
                                "public, max-age=86400, stale-while-revalidate=604800"
                            )
                        elif path.startswith("/static/") or path == "/styles.css":
                            resp_headers["Cache-Control"] = (
                                "public, max-age=3600, stale-while-revalidate=86400"
                            )
                await send(message)

            await self.app(scope, receive, send_wrapper)
            duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            logger.info(
                "http_request",
                extra={
                    "request_id": req_id,
                    "method": method,
                    "path": path,
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                },
            )
        finally:
            request_id_var.reset(token)


def _build_csp(settings: Settings) -> str:
    connect_sources = ["'self'"]
    if not settings.is_production:
        connect_sources.extend(["http://localhost:8000", "http://127.0.0.1:8000"])
    connect_directive = " ".join(connect_sources)
    return (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "font-src 'self'; "
        "img-src 'self' data:; "
        "media-src 'self'; "
        f"connect-src {connect_directive}; "
        "object-src 'none'; "
        "base-uri 'self'; "
        "frame-ancestors 'none'"
    )


def _cached_json_response(
    request: Request,
    payload: Any,
    cache_control: str,
) -> Response:
    encoded = jsonable_encoder(payload)
    canonical = json.dumps(encoded, sort_keys=True, separators=(",", ":")).encode("utf-8")
    etag = f'W/"{hashlib.sha256(canonical).hexdigest()[:16]}"'
    headers = {"ETag": etag, "Cache-Control": cache_control}

    inm = request.headers.get("if-none-match", "")
    candidates = [token.strip() for token in inm.split(",") if token.strip()]
    if "*" in candidates or etag in candidates or etag.removeprefix("W/") in candidates:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    return JSONResponse(content=encoded, headers=headers)


def create_app(app_settings: Settings | None = None) -> FastAPI:
    active_settings = app_settings or get_settings()
    configure_logging(active_settings.log_level, json_logs=active_settings.use_json_logs)
    init_sentry(active_settings)

    rate_limiter = SlidingWindowRateLimiter(
        search_per_min=active_settings.rate_limit_search_per_minute,
        default_per_min=active_settings.rate_limit_default_per_minute,
    )

    @asynccontextmanager
    async def lifespan(instance: FastAPI):
        instance.state.settings = active_settings
        instance.state.http_session = requests.Session()
        instance.state.rate_limiter = rate_limiter
        # In production, schema migrations are managed explicitly via Alembic.
        if not active_settings.is_production and not active_settings.is_vercel:
            try:
                initialize_databases(active_settings)
            except SQLAlchemyError:
                logger.warning("Skipping startup DB init because database is unreachable")
        yield
        instance.state.http_session.close()
        dispose_engines()

    docs_url = None if active_settings.is_production else "/docs"
    redoc_url = None if active_settings.is_production else "/redoc"
    openapi_url = None if active_settings.is_production else "/openapi.json"

    application = FastAPI(
        title="SkillDrift API",
        version="1.0.0",
        description="Skill demand trend analytics and full-text job search.",
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )

    application.add_middleware(GZipMiddleware, minimum_size=500)
    allow_credentials = "*" not in active_settings.allowed_origins
    application.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.allowed_origins,
        allow_credentials=allow_credentials,
        allow_methods=["GET", "OPTIONS"],
        allow_headers=["Accept", "Content-Type"],
    )

    csp_header = _build_csp(active_settings)
    application.add_middleware(
        SecurityAndObservabilityMiddleware,
        settings=active_settings,
        csp_header=csp_header,
        rate_limiter=rate_limiter,
    )

    if STATIC_DIR.is_dir():
        application.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @application.get("/", include_in_schema=False)
    def root() -> FileResponse:
        return FileResponse(PROJECT_ROOT / "index.html", media_type="text/html")

    @application.get("/styles.css", include_in_schema=False)
    def styles() -> FileResponse:
        return FileResponse(PROJECT_ROOT / "styles.css", media_type="text/css")

    @application.get("/robots.txt", include_in_schema=False)
    def robots() -> FileResponse:
        return FileResponse(PROJECT_ROOT / "robots.txt", media_type="text/plain")

    @application.get("/sitemap.xml", include_in_schema=False)
    def sitemap() -> FileResponse:
        return FileResponse(PROJECT_ROOT / "sitemap.xml", media_type="application/xml")

    @application.get("/site.webmanifest", include_in_schema=False)
    def manifest() -> FileResponse:
        return FileResponse(
            PROJECT_ROOT / "site.webmanifest", media_type="application/manifest+json"
        )

    @application.get("/favicon.ico", include_in_schema=False)
    def favicon() -> FileResponse:
        return FileResponse(STATIC_DIR / "img" / "favicon.svg", media_type="image/svg+xml")

    @application.get("/health", response_model=HealthResponse)
    def health(
        response: Response,
        repository: Annotated[TrendRepository, Depends(get_repository)],
        search: Annotated[SolrSearch, Depends(get_search)],
    ) -> HealthResponse:
        response.headers["Cache-Control"] = "no-store"
        database_ok = repository.ping()
        solr_ok = search.ping()
        fallback_ok = database_ok or (
            hasattr(search, "database_fallback_available")
            and search.database_fallback_available()
        )

        if solr_ok:
            search_mode: Literal["solr", "database_fallback", "unavailable"] = "solr"
            search_status: Literal["ok", "degraded", "unavailable"] = "ok"
        elif fallback_ok:
            search_mode = "database_fallback"
            search_status = "degraded"
        else:
            search_mode = "unavailable"
            search_status = "unavailable"

        if not database_ok:
            overall: Literal["ok", "degraded", "unhealthy"] = "unhealthy"
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        elif not solr_ok:
            overall = "degraded"
        else:
            overall = "ok"

        return HealthResponse(
            status=overall,
            database="ok" if database_ok else "unavailable",
            solr="ok" if solr_ok else "unavailable",
            search=search_status,
            search_mode=search_mode,
        )

    @application.get("/stats", response_model=DatasetStatsResponse)
    def dataset_stats(
        request: Request,
        repository: Annotated[TrendRepository, Depends(get_repository)],
    ) -> Response:
        try:
            data = DatasetStatsResponse.model_validate(repository.dataset_stats())
        except (SQLAlchemyError, RuntimeError) as exc:
            logger.exception("Could not load dataset statistics")
            raise HTTPException(
                status_code=503, detail="Dataset statistics are unavailable."
            ) from exc
        return _cached_json_response(request, data, DAILY_CACHE_CONTROL)

    @application.get("/skills/trending", response_model=list[SkillSummary])
    def trending_skills(
        request: Request,
        repository: Annotated[TrendRepository, Depends(get_repository)],
        direction: Literal["rising", "declining", "all"] = "all",
        limit: int = Query(default=10, ge=1, le=100),
    ) -> Response:
        try:
            items = [
                SkillSummary.model_validate(row)
                for row in repository.list_trending(direction, limit)
            ]
        except (SQLAlchemyError, RuntimeError) as exc:
            logger.exception("Could not load trend data")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Trend data is unavailable. Run the pipeline or configure DATABASE_URL.",
            ) from exc
        return _cached_json_response(request, items, DAILY_CACHE_CONTROL)

    @application.get("/skills/{skill_name}", response_model=SkillDetail)
    def skill_detail(
        skill_name: str,
        request: Request,
        repository: Annotated[TrendRepository, Depends(get_repository)],
        window_days: int | None = Query(default=None, ge=1, le=365),
    ) -> Response:
        try:
            if window_days is not None:
                result = repository.get_skill(skill_name, window_days=window_days)
            else:
                result = repository.get_skill(skill_name)
        except (SQLAlchemyError, json.JSONDecodeError, RuntimeError) as exc:
            logger.exception("Could not load skill detail")
            raise HTTPException(status_code=503, detail="Trend data is unavailable.") from exc
        if result is None:
            raise HTTPException(status_code=404, detail=f"Skill '{skill_name}' was not found")
        model = SkillDetail.model_validate(result)
        return _cached_json_response(request, model, DAILY_CACHE_CONTROL)

    @application.get("/search", response_model=SearchResponse)
    def search_jobs(
        request: Request,
        search: Annotated[SolrSearch, Depends(get_search)],
        q: str = Query(default="", max_length=200),
        location: str | None = Query(default=None, max_length=120),
        include_remote: bool = Query(default=True),
        limit: int = Query(default=20, ge=1, le=100),
        offset: int = Query(default=0, ge=0, le=1000),
    ) -> Response:
        cleaned_q = q.strip()
        cleaned_location = location.strip() if location else None
        if len(cleaned_q) < 2 and not cleaned_location:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Enter at least 2 characters for a search query or provide a location.",
            )
        try:
            try:
                result = search.search(
                    cleaned_q,
                    limit,
                    offset,
                    location=cleaned_location,
                    include_remote=include_remote,
                )
            except TypeError:
                try:
                    result = search.search(cleaned_q, limit, offset)
                except TypeError:
                    result = search.search(cleaned_q, limit)
        except SearchUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        payload = {
            "limit": limit,
            "offset": offset,
            "engine": "solr",
            "location": cleaned_location,
            "include_remote": include_remote,
            **result,
        }
        model = SearchResponse(query=cleaned_q, **payload)
        return _cached_json_response(request, model, SEARCH_CACHE_CONTROL)

    return application


def get_repository(request: Request) -> TrendRepository:
    cfg: Settings = getattr(request.app.state, "settings", get_settings())
    return TrendRepository(
        engine=get_trends_engine(cfg),
        jobs_engine=get_jobs_engine(cfg),
    )


def get_search(request: Request) -> SolrSearch:
    cfg: Settings = getattr(request.app.state, "settings", get_settings())
    session: requests.Session | None = getattr(request.app.state, "http_session", None)
    return SolrSearch(
        settings=cfg,
        jobs_engine=get_jobs_engine(cfg),
        session=session,
    )


app = create_app()
