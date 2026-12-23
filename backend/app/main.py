"""FastAPI application entrypoint for Jarvis Lead Discovery."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.email_generation.router import router as email_generation_router
from app.research.router import router as research_router
from app.routers.discovery import router as discovery_router
from app.sales_signals.router import router as sales_signals_router


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = get_settings()

    application = FastAPI(
        title="Jarvis Outbound Intelligence API",
        version="0.3.0",
        description="Structured Lead Discovery, Deep Company Research, and Email Generation for Jarvis.",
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
    application.include_router(email_generation_router)
    application.include_router(sales_signals_router)

    @application.get("/health", tags=["Health"])
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    return application


app = create_app()
