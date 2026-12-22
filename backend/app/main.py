from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.ai import router as ai_router
from app.api.auth import router as auth_router
from app.api.complaints import router as complaints_router
from app.api.connections import router as connections_router
from app.api.escalations import router as escalations_router
from app.api.media import router as media_router
from app.api.reminders import router as reminders_router
from app.api.submissions import router as submissions_router
from app.core.config import Settings, get_settings
from app.core.security import SecurityMiddleware, check_startup
from app.db.session import get_db


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    is_dev = settings.app_env == "development"

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        check_startup(settings)  # an unsafe production-like configuration does not start
        yield

    application = FastAPI(
        title="JanAwaz API",
        version="0.1.0",
        lifespan=lifespan,
        # The interactive docs and schema are a map of the API: development only.
        docs_url="/docs" if is_dev else None,
        redoc_url="/redoc" if is_dev else None,
        openapi_url="/openapi.json" if is_dev else None,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
    )
    # Added last so it is outermost: headers and the size cap apply to every response.
    application.add_middleware(
        SecurityMiddleware, max_body_bytes=settings.max_request_body_bytes, hsts=not is_dev
    )

    @application.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/health/ready")
    def ready(db: Session = Depends(get_db)) -> dict[str, str]:  # noqa: B008
        """For uptime monitors: 200 only when the database answers."""
        try:
            db.execute(text("SELECT 1"))
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Database is not available") from None
        return {"status": "ok"}

    for router in (
        auth_router,
        connections_router,
        complaints_router,
        ai_router,
        media_router,
        submissions_router,
        reminders_router,
        escalations_router,
    ):
        application.include_router(router)
    return application


app = create_app()
