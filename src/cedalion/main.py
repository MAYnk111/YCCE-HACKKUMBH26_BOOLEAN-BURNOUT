"""FastAPI application factory and ASGI entrypoint for Cedalion AI Backend."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from cedalion.agents import (
    AgentOrchestrator,
    AgentSettings,
    AgentsSQLiteStore,
    PatientScopedVectorRAG,
    PersistentReminderScheduler,
    SentenceTransformerEmbeddingProvider,
    agents_router,
    get_agent_settings,
)
from cedalion.api.deps import AppContainer
from cedalion.api.v1.router import api_v1_router
from cedalion.core.config import Settings, get_settings
from cedalion.core.exceptions import register_exception_handlers
from cedalion.core.logging import configure_logging, request_id_ctx

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    agent_orchestrator: AgentOrchestrator | None = None,
) -> FastAPI:
    """Create and configure the Cedalion FastAPI application."""
    cfg = settings or get_settings()
    configure_logging(level=cfg.log_level, json_logs=cfg.log_json)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        container = AppContainer.build(cfg)
        container.auth_verifier.initialize()
        application.state.container = container

        owns_scheduler = False
        orchestrator = agent_orchestrator
        if orchestrator is None:
            agent_cfg: AgentSettings = get_agent_settings()
            agent_dir = (cfg.data_dir / "agents").resolve()
            store = AgentsSQLiteStore(agent_dir / "cedalion_agents.db")
            embedder = SentenceTransformerEmbeddingProvider(agent_cfg.embedding_model)
            rag = PatientScopedVectorRAG(
                rag_dir=agent_dir / "rag",
                embedder=embedder,
                default_top_k=agent_cfg.rag_top_k,
            )
            scheduler = PersistentReminderScheduler(
                store=store,
                timezone_name=agent_cfg.app_timezone,
            )
            scheduler.start()
            owns_scheduler = True
            orchestrator = AgentOrchestrator(
                settings=agent_cfg,
                store=store,
                rag=rag,
                scheduler=scheduler,
            )
        application.state.agent_orchestrator = orchestrator

        logger.info("Cedalion AI Backend started (env=%s, auth_mode=%s)", cfg.env, cfg.auth_mode)
        yield
        container.realtime_bridge.close()
        if owns_scheduler:
            orchestrator.scheduler.shutdown()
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
    app.include_router(agents_router)
    return app


app = create_app()
