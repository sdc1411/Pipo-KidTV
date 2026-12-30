from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.admin import admin_router
from app.api.analytics_system import analytics_router, system_router
from app.api.auth import router as auth_router
from app.api.control_tv import control_router, devices_router, tv_router
from app.api.family import family_router
from app.api.overtime_messages import messages_router, overtime_router
from app.api.profiles import router as profiles_router
from app.api.rewards import rewards_router
from app.api.subjects_questions import questions_router, subjects_router
from app.api.ws_routes import router as ws_router
from app.config import Settings
from app.db.database import OWNER_FAMILY_ID, Database
from app.integrations.bot_manager import BotManager
from app.integrations.daily_report import DailyReportWorker
from app.integrations.telegram_bot import TelegramBotWorker
from app.integrations.zalo_bot import ZaloBotWorker
from app.security import LoginRateLimiter, ParentOrTvDep
from app.ws.hub import RealtimeHub


def _get_rss_mb() -> float | None:
    try:
        status_path = Path("/proc/self/status")
        if not status_path.is_file():
            return None
        for line in status_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("VmRSS:"):
                kb = int(line.split()[1])
                return round(kb / 1024.0, 1)
    except Exception:
        return None
    return None


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = Database(cfg)
        await db.connect()
        cfg.media_dir.mkdir(parents=True, exist_ok=True)

        app.state.settings = cfg
        app.state.db = db
        app.state.secret_key = await db.get_setting("secret_key")
        app.state.tv_token = await db.get_setting("tv_token")
        app.state.login_limiter = LoginRateLimiter()
        app.state.user_login_limiter = LoginRateLimiter(max_attempts=50, window_sec=300)
        app.state.pin_limiter = LoginRateLimiter(max_attempts=5, window_sec=60)
        app.state.pair_limiter = LoginRateLimiter(max_attempts=8, window_sec=60)
        app.state.activation_limiter = LoginRateLimiter(max_attempts=10, window_sec=300)
        app.state.activation_lock = asyncio.Lock()
        app.state.ai_quota_lock = asyncio.Lock()
        app.state.guard_alert_at = 0.0
        app.state.guard_alert_map = {}
        app.state.background_tasks = set()
        app.state.hub = RealtimeHub(timezone=cfg.timezone)
        app.state.telegram = TelegramBotWorker(app.state, family_id=OWNER_FAMILY_ID)
        app.state.zalo = ZaloBotWorker(app.state, family_id=OWNER_FAMILY_ID)
        app.state.bot_manager = BotManager(app.state)
        app.state.daily_report = DailyReportWorker(app.state)

        if cfg.enable_background_workers:
            await app.state.bot_manager.start()
            app.state.daily_report.start()

        try:
            yield
        finally:
            await app.state.daily_report.stop()
            await app.state.bot_manager.stop()
            pending = set(app.state.background_tasks)
            if pending:
                _done, unfinished = await asyncio.wait(pending, timeout=3)
                for task in unfinished:
                    task.cancel()
                await asyncio.gather(*unfinished, return_exceptions=True)
            await db.close()

    app = FastAPI(title="Pipo KidTV Companion Server", version=__version__, lifespan=lifespan)

    @app.get("/health")
    async def health() -> dict:
        return {
            "ok": True,
            "service": "pipo-kidtv",
            "version": __version__,
            "tv_clients": len(app.state.hub.tv_sockets),
            "parent_clients": len(app.state.hub.parent_sockets),
            "active_bots": app.state.bot_manager.active_counts(),
            "rss_mb": _get_rss_mb(),
        }

    app.include_router(auth_router)
    app.include_router(admin_router)
    app.include_router(family_router)
    app.include_router(profiles_router)
    app.include_router(subjects_router)
    app.include_router(questions_router)
    app.include_router(overtime_router)
    app.include_router(messages_router)
    app.include_router(control_router)
    app.include_router(devices_router)
    app.include_router(rewards_router)
    app.include_router(tv_router)
    app.include_router(analytics_router)
    app.include_router(system_router)
    app.include_router(ws_router)

    allowed_media_exts = {".png", ".jpg", ".jpeg", ".webp", ".gif"}

    @app.get("/api/media/{filename}", dependencies=[ParentOrTvDep])
    async def serve_question_media(filename: str, request: Request) -> FileResponse:
        if not filename or "/" in filename or "\\" in filename or ".." in filename:
            raise HTTPException(status_code=400, detail="Tên tệp không hợp lệ.")
        suffix = Path(filename).suffix.lower()
        if suffix not in allowed_media_exts:
            raise HTTPException(status_code=400, detail="Định dạng ảnh không được hỗ trợ.")
        media_root = cfg.media_dir.resolve()
        candidate = (media_root / filename).resolve()
        if media_root not in candidate.parents or not candidate.is_file():
            raise HTTPException(status_code=404, detail="Không tìm thấy hình ảnh.")

        # Enforce per-family ownership (NULL family_id = shared asset readable by all families)
        fam_id = getattr(request.state, "family_id", OWNER_FAMILY_ID)
        db = request.app.state.db
        mf = await db.fetch_one(
            "SELECT family_id FROM media_files WHERE filename = ?", (filename,)
        )
        if mf is not None:
            if mf["family_id"] is not None and mf["family_id"] != fam_id:
                raise HTTPException(status_code=404, detail="Không tìm thấy hình ảnh.")
        else:
            media_url = f"/api/media/{filename}"
            av = await db.fetch_one(
                "SELECT family_id FROM child_profiles WHERE avatar_url = ? LIMIT 1",
                (media_url,),
            )
            if av is not None and av["family_id"] != fam_id:
                raise HTTPException(status_code=404, detail="Không tìm thấy hình ảnh.")
            q_refs = await db.fetch_all(
                "SELECT family_id FROM questions WHERE image_url = ?", (media_url,)
            )
            if q_refs and all(r["family_id"] is not None and r["family_id"] != fam_id for r in q_refs):
                raise HTTPException(status_code=404, detail="Không tìm thấy hình ảnh.")

        return FileResponse(
            candidate,
            headers={"Cache-Control": "public, max-age=86400"},
        )

    # Serve built Parent Web PWA if present
    static_dir = cfg.static_dir
    if static_dir.is_dir():
        assets_dir = static_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/") or full_path.startswith("ws/"):
                raise HTTPException(status_code=404, detail="Not found")
            candidate = (static_dir / full_path).resolve()
            if full_path and candidate.is_file() and static_dir.resolve() in candidate.parents:
                return FileResponse(candidate)
            index_file = static_dir / "index.html"
            if index_file.is_file():
                return FileResponse(index_file)
            raise HTTPException(status_code=404, detail="Parent Web PWA chưa được build.")

    return app
