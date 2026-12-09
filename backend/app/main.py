import logging
from contextlib import asynccontextmanager
from threading import Lock

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.ai.service import AIService
from app.api.routes import (
    auth,
    bug_memory,
    dashboard,
    dependencies,
    findings,
    fixes,
    github,
    health,
    projects,
    reviews,
    scanner,
    scans,
    tests,
)
from app.core.config import Settings
from app.database.session import create_db_engine, create_session_factory, init_db
from app.scanner.exceptions import ProjectError
from app.services.bug_memory_service import BugMemoryService
from app.services.fix_pr_service import FixPRService
from app.services.fix_service import FixService
from app.services.github_service import GitHubService
from app.services.mail_service import MailService
from app.services.scan_service import ScanService
from app.services.test_service import TestService


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build an application instance with isolated configuration and services."""
    config = settings or Settings()
    logger = logging.getLogger("bugdna")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.setLevel(config.log_level)
        logger.info("BugDNA service started")
        try:
            yield
        finally:
            app.state.db_engine.dispose()
        logger.info("BugDNA service stopped")

    service = FastAPI(
        title=config.app_name, version=config.app_version, lifespan=lifespan
    )
    service.state.settings = config
    if config.app_env != "production":
        # Pin Host for trusted-local routes to prevent DNS rebinding into a workspace.
        service.add_middleware(
            TrustedHostMiddleware,
            allowed_hosts=["localhost", "127.0.0.1", "testserver"],
        )
    service.add_middleware(
        CORSMiddleware,
        allow_origins=[str(o).rstrip("/") for o in config.cors_origins],
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "Authorization"],
    )

    @service.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, exc: RequestValidationError):
        return JSONResponse({"detail": "Invalid request"}, status_code=422)

    @service.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        logger.error("Unhandled application error (%s)", type(exc).__name__)
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    @service.exception_handler(ProjectError)
    async def project_error(request: Request, exc: ProjectError):
        return JSONResponse({"detail": str(exc)}, status_code=exc.status)

    engine = create_db_engine(config.database_url)
    bootstrap_lock = Lock()
    bootstrap_local_db = engine.dialect.name == "sqlite" and config.app_env != "production"
    session_factory = create_session_factory(engine)

    def database_session():
        nonlocal bootstrap_local_db
        if bootstrap_local_db:
            with bootstrap_lock:
                if bootstrap_local_db:
                    init_db(engine)
                    bootstrap_local_db = False
        return session_factory()

    service.state.db_engine = engine
    service.state.db_session_factory = database_session
    service.state.ai = AIService(config)
    service.state.mail = MailService(config)
    service.state.scanner = ScanService(config)
    service.state.fixes = FixService(config, service.state.scanner)
    service.state.tests = TestService(config, service.state.scanner)
    service.state.github = GitHubService(config)
    service.state.bug_memory = BugMemoryService(config)
    service.state.fix_pr = FixPRService(config)
    service.include_router(auth.router, prefix=config.api_v1_prefix)
    service.include_router(projects.router, prefix=config.api_v1_prefix)
    service.include_router(reviews.router, prefix=config.api_v1_prefix)
    service.include_router(scans.router, prefix=config.api_v1_prefix)
    service.include_router(dashboard.router, prefix=config.api_v1_prefix)
    service.include_router(github.router, prefix=config.api_v1_prefix)
    service.include_router(dependencies.router, prefix=config.api_v1_prefix)
    service.include_router(findings.router, prefix=config.api_v1_prefix)
    service.include_router(fixes.router, prefix=config.api_v1_prefix)
    service.include_router(tests.router, prefix=config.api_v1_prefix)
    service.include_router(bug_memory.router, prefix=config.api_v1_prefix)
    service.include_router(scanner.router, prefix=config.api_v1_prefix)
    service.include_router(health.router)
    return service


app = create_app()
