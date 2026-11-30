from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

from backend.api.admin import router as admin_router
from backend.api.agent_routes import router as agent_router
from backend.api.auth_routes import router as auth_router
from backend.api.openai_compat import router as openai_router
from backend.api.provider_routes import router as provider_router
from backend.config import BackendSettings
from backend.coordinator.engine import Coordinator
from backend.db import Database
from backend.relay.hub import RelayHub


def create_app(settings: BackendSettings | None = None) -> FastAPI:
    cfg = settings or BackendSettings()
    db = Database(cfg.database_url)
    relay = RelayHub()
    coordinator = Coordinator(db=db, relay=relay, settings=cfg)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await db.init()
        try:
            yield
        finally:
            await db.close()

    app = FastAPI(
        title="P2P AI Compute Platform — Phase 1",
        version="0.2.0",
        lifespan=lifespan,
    )
    if cfg.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cfg.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-Admin-Secret", "x-csrf-token"],
        )
    app.state.settings = cfg
    app.state.db = db
    app.state.relay = relay
    app.state.coordinator = coordinator

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "phase": "1"}

    # Installer serving endpoints
    installers_dir = Path(__file__).resolve().parent.parent / "agent" / "installers"

    @app.get("/install/linux.sh", response_class=PlainTextResponse)
    async def get_linux_installer():
        script = installers_dir / "install.sh"
        if not script.exists():
            raise HTTPException(status_code=404, detail="Linux installer not found")
        return PlainTextResponse(script.read_text(encoding="utf-8"), media_type="text/x-shellscript")

    @app.get("/install/windows.ps1", response_class=PlainTextResponse)
    async def get_windows_installer():
        script = installers_dir / "install.ps1"
        if not script.exists():
            raise HTTPException(status_code=404, detail="Windows installer not found")
        return PlainTextResponse(script.read_text(encoding="utf-8"), media_type="text/plain")

    app.include_router(openai_router)
    app.include_router(agent_router)
    app.include_router(admin_router)
    app.include_router(auth_router)
    app.include_router(provider_router)

    # Serve built frontend if present (for single-container deployments like Render/Fly.io)
    dist_path = Path(__file__).resolve().parent.parent / "web" / "ops-console" / "dist"
    if dist_path.exists():
        assets_dir = dist_path / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            candidate = dist_path / full_path
            if candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(dist_path / "index.html")

    return app


app = create_app()


def main() -> None:
    cfg = BackendSettings()
    uvicorn.run("backend.app:app", host=cfg.host, port=cfg.port, reload=False)


if __name__ == "__main__":
    main()
