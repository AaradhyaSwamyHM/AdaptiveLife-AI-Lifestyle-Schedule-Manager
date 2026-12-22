from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1.auth_profile import router as auth_profile_router
from app.api.v1.chat_notifications import chat_router, notif_router
from app.api.v1.reports import router as reports_router
from app.api.v1.schedule import router as schedule_router
from app.api.v1.tasks import router as tasks_router
from app.chatbot.ollama_client import warmup_ollama_async
from app.chatbot.speech_service import warmup_whisper_async
from app.core.config import get_settings
from app.core.db import get_store
from app.core.logging_config import get_logger, request_id_ctx
from app.workers.reminder_worker import start_reminder_worker, stop_reminder_worker

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    if settings.app_env.lower() == "production" and settings.local_jwt_secret.startswith("dev-local-"):
        logger.warning("LOCAL_JWT_SECRET is using the development default in production — set a strong secret!")
    get_store(settings)
    if settings.enable_scheduler_worker:
        start_reminder_worker()
        warmup_ollama_async(settings)
        if not settings.disable_local_whisper and not settings.groq_api_key:
            warmup_whisper_async(settings)
    try:
        yield
    finally:
        stop_reminder_worker()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        req_id = request.headers.get("X-Request-Id") or str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        try:
            response = await call_next(request)
            response.headers["X-Request-Id"] = req_id
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
            logger.info("%s %s -> %s", request.method, request.url.path, response.status_code)
            return response
        except Exception:
            logger.exception("Unhandled error during %s %s", request.method, request.url.path)
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={"detail": "Unexpected server error.", "request_id": req_id},
            )
        finally:
            request_id_ctx.reset(token)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={"detail": "Validation failed.", "errors": jsonable_encoder(exc.errors())},
        )

    prefix = settings.api_prefix
    app.include_router(auth_profile_router, prefix=prefix)
    app.include_router(tasks_router, prefix=prefix)
    app.include_router(schedule_router, prefix=prefix)
    app.include_router(reports_router, prefix=prefix)
    app.include_router(chat_router, prefix=prefix)
    app.include_router(notif_router, prefix=prefix)

    # Serve built PWA frontend if present (single-container production & local demo)
    frontend_dist = (Path(__file__).resolve().parents[2] / "frontend" / "dist").resolve()
    if frontend_dist.exists():
        assets_dir = frontend_dist / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "Not found"})
            candidate = (frontend_dist / full_path).resolve()
            if full_path and candidate.is_file() and frontend_dist in candidate.parents:
                headers = (
                    {"Cache-Control": "no-cache"}
                    if candidate.name in ("sw.js", "push-sw.js", "index.html", "manifest.webmanifest")
                    else None
                )
                return FileResponse(str(candidate), headers=headers)
            return FileResponse(str(frontend_dist / "index.html"), headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
