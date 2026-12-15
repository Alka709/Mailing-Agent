"""FastAPI application entrypoint for Jarvis Lead Discovery."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.research.router import router as research_router
from app.routers.discovery import router as discovery_router


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = get_settings()

    application = FastAPI(
        title="Jarvis Outbound Intelligence API",
        version="0.2.0",
        description="Structured Lead Discovery and Deep Company Research for Jarvis.",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(discovery_router)
    application.include_router(research_router)

    @application.get("/health", tags=["Health"])
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    return application


app = create_app()
