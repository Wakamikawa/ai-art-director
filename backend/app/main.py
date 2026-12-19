from __future__ import annotations

import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path

mimetypes.add_type("image/webp", ".webp")

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes_projects import router as projects_router
from app.api.routes_scenes_jobs import router as scenes_jobs_router
from app.api.routes_settings import router as settings_router
from app.auth import LanAuthMiddleware
from app.config import get_data_dir, get_frontend_dist_dir, load_config
from app.db import init_db
from app.ws import ws_manager


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    load_config()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="AI 主美 · 场景概念图工作台",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:7860", "http://127.0.0.1:7860"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(LanAuthMiddleware)

    app.include_router(settings_router)
    app.include_router(projects_router)
    app.include_router(scenes_jobs_router)

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket):
        await ws_manager.connect(ws)
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            await ws_manager.disconnect(ws)
        except Exception:
            await ws_manager.disconnect(ws)

    # 动态提供 data/ 下的图片文件（兼容测试切换 AI_ART_DIRECTOR_DATA_DIR）
    @app.get("/files/{file_path:path}")
    def serve_data_file(file_path: str):
        data_root = get_data_dir().resolve()
        target = (data_root / file_path).resolve()
        try:
            target.relative_to(data_root)
        except ValueError:
            return JSONResponse(status_code=403, content={"detail": "非法路径"})
        if not target.exists() or not target.is_file():
            return JSONResponse(status_code=404, content={"detail": "文件不存在"})
        return FileResponse(target)

    # 挂载前端生产构建产物
    dist_dir = get_frontend_dist_dir()
    assets_sub = dist_dir / "assets"
    if assets_sub.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_sub)), name="frontend_assets")

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("files/"):
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        cur_dist = get_frontend_dist_dir()
        candidate = cur_dist / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(candidate)
        index_html = cur_dist / "index.html"
        if index_html.exists():
            return FileResponse(index_html)
        return JSONResponse(
            status_code=200,
            content={"message": "AI 主美后端运行中。请先构建前端或通过 Vite 开发服务器访问。"},
        )

    return app


app = create_app()
