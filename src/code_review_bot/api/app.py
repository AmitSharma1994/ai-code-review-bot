"""FastAPI app factory."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles

from .. import __version__
from ..core.config import get_settings
from ..core.logging import configure_logging, get_logger
from .routes import router

log = get_logger(__name__)


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(level=settings.log_level)

    app = FastAPI(
        title="AI Code Review Bot",
        version=__version__,
        description="Enterprise-grade AI code review for Java, powered by Groq.",
    )
    app.include_router(router)

    dashboard_dir = Path("dashboard")
    if dashboard_dir.exists():
        app.mount("/dashboard", StaticFiles(directory=str(dashboard_dir), html=True), name="dashboard")

    @app.get("/", include_in_schema=False)
    def root() -> HTMLResponse:
        return HTMLResponse(
            f"""
            <html><head><title>AI Code Review Bot</title></head>
            <body style="font-family: sans-serif">
              <h1>🤖 AI Code Review Bot v{__version__}</h1>
              <ul>
                <li><a href="/docs">OpenAPI / Swagger UI</a></li>
                <li><a href="/dashboard">Dashboard</a></li>
                <li><a href="/api/v1/health">Health</a></li>
              </ul>
            </body></html>
            """
        )

    return app


app = create_app()
