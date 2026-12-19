"""FastAPI application factory and ASGI entrypoint for Cedalion AI Backend."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from cedalion.api.deps import AppContainer
from cedalion.api.v1.router import api_v1_router
from cedalion.core.config import Settings, get_settings
from cedalion.core.exceptions import register_exception_handlers
from cedalion.core.logging import configure_logging, request_id_ctx

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the Cedalion FastAPI application."""
    cfg = settings or get_settings()
    configure_logging(level=cfg.log_level, json_logs=cfg.log_json)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        container = AppContainer.build(cfg)
        container.auth_verifier.initialize()
        application.state.container = container
        logger.info("Cedalion AI Backend started (env=%s, auth_mode=%s)", cfg.env, cfg.auth_mode)
        yield
        container.realtime_bridge.close()
        container.clinical_recognizer.close()
        logger.info("Cedalion AI Backend shutting down.")

    app = FastAPI(
        title=cfg.app_name,
        version=cfg.version,
        description=(
            "MED-04 Two-Way Indian Sign Language Telehealth Bridge — AI/ML, CV, "
            "SOV Clinical Language Processing, Speech, Sign Kit Adapter & Safety API."
        ),
        openapi_url=f"{cfg.api_prefix}/openapi.json",
        docs_url=f"{cfg.api_prefix}/docs",
        redoc_url=f"{cfg.api_prefix}/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_origin_regex=cfg.cors_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next) -> Response:
        req_id = request.headers.get("X-Request-ID") or uuid4().hex[:16]
        token = request_id_ctx.set(req_id)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = req_id
            return response
        finally:
            request_id_ctx.reset(token)

    register_exception_handlers(app)
    app.include_router(api_v1_router, prefix=cfg.api_prefix)
    return app


app = create_app()
