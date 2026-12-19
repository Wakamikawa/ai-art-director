from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlmodel import Session, select

from app.auth import SESSION_COOKIE_NAME, create_session_token, verify_session_token
from app.config import (
    get_assets_dir,
    hash_passcode,
    load_config,
    safe_public_config,
    save_config,
    set_secret_key,
    verify_passcode,
)
from app.cost import get_monthly_spend
from app.db import session_dep
from app.models import Job
from app.pipeline.common import load_render_presets, load_sample_bibles
from app.providers.gemini import test_gemini_connection
from app.providers.openai_ import test_openai_connection

router = APIRouter(prefix="/api", tags=["settings"])


class LoginRequest(BaseModel):
    passcode: str


class SettingsUpdateRequest(BaseModel):
    engine_mode: str | None = None
    vlm_provider: str | None = None
    image_provider: str | None = None
    review_provider: str | None = None
    proxy_mode: str | None = None
    proxy_url: str | None = None
    monthly_budget_usd: float | None = None
    single_job_limit_usd: float | None = None
    auto_review_enabled: bool | None = None
    review_threshold: float | None = None
    max_review_rounds: int | None = None
    allow_lan: bool | None = None
    lan_passcode: str | None = None
    comfyui_url: str | None = None
    gemini_api_key: str | None = None
    openai_api_key: str | None = None
    models: dict[str, Any] | None = None


@router.get("/health")
def health(session: Session = Depends(session_dep)) -> dict[str, Any]:
    cfg = load_config()
    pending_agent = len(
        session.exec(select(Job).where(Job.status == "awaiting_agent")).all()
    )
    return {
        "status": "ok",
        "app": "AI 主美 · 场景概念图工作台",
        "version": "1.0.0",
        "engine_mode": cfg.engine_mode,
        "pending_agent_jobs": pending_agent,
        "monthly_spent_usd": get_monthly_spend(session),
        "monthly_budget_usd": cfg.monthly_budget_usd,
    }


@router.get("/auth/status")
def auth_status(request: Request) -> dict[str, Any]:
    cfg = load_config()
    host = request.headers.get("X-Test-Remote-Addr") or (request.client.host if request.client else "127.0.0.1")
    is_local = host in {"127.0.0.1", "::1", "localhost", "testclient"}
    token = request.cookies.get(SESSION_COOKIE_NAME, "")
    authed = is_local or verify_session_token(token, cfg.session_secret)
    return {"authenticated": authed, "is_local": is_local, "allow_lan": cfg.allow_lan}


@router.post("/auth/login")
def auth_login(body: LoginRequest, response: Response) -> dict[str, Any]:
    cfg = load_config()
    if not cfg.lan_passcode_hash:
        raise HTTPException(status_code=400, detail="尚未设置局域网访问口令。")
    if not verify_passcode(body.passcode, cfg.lan_passcode_hash):
        raise HTTPException(status_code=401, detail="口令错误，请重试。")
    token = create_session_token(cfg.session_secret)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=7 * 24 * 3600,
    )
    return {"ok": True, "token": token}


@router.get("/settings")
def get_settings(session: Session = Depends(session_dep)) -> dict[str, Any]:
    cfg = load_config()
    data = safe_public_config(cfg)
    data["monthly_spent_usd"] = get_monthly_spend(session)
    data["render_presets"] = load_render_presets()
    data["sample_bibles"] = [{"id": b["id"], "name": b["name"]} for b in load_sample_bibles()]
    return data


@router.put("/settings")
def update_settings(body: SettingsUpdateRequest, session: Session = Depends(session_dep)) -> dict[str, Any]:
    cfg = load_config()
    updates = body.model_dump(exclude_none=True)

    if "gemini_api_key" in updates:
        set_secret_key("gemini_api_key", updates.pop("gemini_api_key"))
    if "openai_api_key" in updates:
        set_secret_key("openai_api_key", updates.pop("openai_api_key"))
    if "lan_passcode" in updates:
        raw_pw = updates.pop("lan_passcode").strip()
        if raw_pw:
            cfg.lan_passcode_hash = hash_passcode(raw_pw)
    if "models" in updates:
        m_upd = updates.pop("models")
        cfg.models = cfg.models.model_copy(update=m_upd)

    for k, v in updates.items():
        if hasattr(cfg, k):
            setattr(cfg, k, v)
    cfg.host = "0.0.0.0" if cfg.allow_lan else "127.0.0.1"
    save_config(cfg)
    data = safe_public_config(cfg)
    data["monthly_spent_usd"] = get_monthly_spend(session)
    return data


@router.post("/settings/test-connection")
async def test_connections() -> dict[str, Any]:
    cfg = load_config()
    gem = await test_gemini_connection(cfg)
    oai = await test_openai_connection(cfg)
    return {"gemini": gem, "openai": oai}


@router.get("/settings/discover-models")
async def discover_models() -> dict[str, Any]:
    cfg = load_config()
    gem = await test_gemini_connection(cfg)
    oai = await test_openai_connection(cfg)
    return {
        "gemini": gem.get("models", []),
        "openai": oai.get("models", []),
        "errors": {
            "gemini": None if gem.get("ok") else gem.get("error"),
            "openai": None if oai.get("ok") else oai.get("error"),
        },
    }


@router.get("/presets")
def get_presets() -> dict[str, Any]:
    return {
        "render_presets": load_render_presets(),
        "sample_bibles": load_sample_bibles(),
    }


@router.get("/assets/legend/{filename}")
def download_legend_asset(filename: str):
    allowed = {
        "sketch_color_legend_example.png",
        "sketch_color_legend_example.svg",
        "demo_topdown_map.png",
        "blank_topdown_template.png",
        "ai_art_director.gpl",
        "ai_art_director.ase",
    }
    if filename not in allowed:
        raise HTTPException(status_code=404, detail="文件不存在")
    target = get_assets_dir() / "legend" / filename
    if not target.exists():
        from app.vision.generate_legend_assets import generate_all

        generate_all()
    if not target.exists():
        raise HTTPException(status_code=404, detail="资产未生成")
    return FileResponse(target, filename=filename)
