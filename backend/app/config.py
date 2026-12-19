from __future__ import annotations

import hashlib
import json
import os
import secrets
import sys
from pathlib import Path
from typing import Any, Literal

import keyring
from pydantic import BaseModel, Field

KEYRING_SERVICE = "ai-art-director"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def get_project_root() -> Path:
    """返回只读资源根目录（兼容源码运行与 PyInstaller 冻结运行）。"""
    if is_frozen():
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    # backend/app/config.py -> parents[2] == repo root
    return Path(__file__).resolve().parents[2]


def get_data_dir() -> Path:
    """
    返回可写运行时数据目录：
    - 若设置了 AI_ART_DIRECTOR_DATA_DIR，优先使用；
    - 打包模式下，若 exe 位于仓库内 dist/AI主美/，则与源码/MCP 共享仓库根 data/ 目录；
      若用户将 AI主美 文件夹独立拷走作为便携版使用，则使用 exe 同级 data/ 目录。
    """
    env_dir = os.environ.get("AI_ART_DIRECTOR_DATA_DIR")
    if env_dir:
        p = Path(env_dir)
    elif is_frozen():
        exe_dir = Path(sys.executable).resolve().parent
        repo_candidate = exe_dir.parents[1] if len(exe_dir.parents) >= 2 else None
        if repo_candidate and (repo_candidate / "backend" / "mcp_stdio.py").exists():
            p = repo_candidate / "data"
        else:
            p = exe_dir / "data"
    else:
        p = get_project_root() / "data"
    p.mkdir(parents=True, exist_ok=True)
    return p


def resource_path(*parts: str) -> Path:
    return get_project_root().joinpath(*parts)


def get_frontend_dist_dir() -> Path:
    candidates = [
        resource_path("frontend", "dist"),
        resource_path("backend", "app", "static"),
    ]
    for c in candidates:
        if c.exists() and (c / "index.html").exists():
            return c
    return candidates[0]


def get_prompts_dir() -> Path:
    candidates = [
        resource_path("backend", "app", "prompts"),
        Path(__file__).resolve().parent / "prompts",
    ]
    for c in candidates:
        if c.exists():
            return c
    return candidates[-1]


def get_assets_dir() -> Path:
    return resource_path("assets")


class ModelSettings(BaseModel):
    gemini_vlm: str = "gemini-4-hydrogen"
    gemini_vlm_fallbacks: list[str] = Field(
        default_factory=lambda: ["gemini-4-carbon", "gemini-4-neon", "gemini-3.8-flash"]
    )
    gemini_image_draft: str = "gemini-3.1-flash-image"
    gemini_image_standard: str = "gemini-nano-banana-3"
    gemini_image_final: str = "gemini-nano-banana-3"
    gemini_image_fallbacks: list[str] = Field(
        default_factory=lambda: ["gemini-3-pro-image-preview", "gemini-2.5-flash-image"]
    )
    openai_vlm: str = "gpt-6.2-sol"
    openai_image_draft: str = "gpt-image-2.6-flare"
    openai_image_standard: str = "gpt-image-2.6-sunburst"


class AppConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 7860
    allow_lan: bool = False
    lan_passcode_hash: str = ""
    session_secret: str = ""
    engine_mode: Literal["agent", "api", "mock"] = "agent"
    vlm_provider: Literal["gemini", "openai", "mock"] = "gemini"
    image_provider: Literal["gemini", "openai", "mock"] = "gemini"
    review_provider: Literal["agent", "gemini", "openai", "mock"] = "agent"
    proxy_mode: Literal["system", "custom", "none"] = "system"
    proxy_url: str = "http://127.0.0.1:7890"
    monthly_budget_usd: float = 40.0
    single_job_limit_usd: float = 2.0
    auto_review_enabled: bool = True
    review_threshold: float = 7.0
    max_review_rounds: int = 2
    comfyui_url: str = "http://127.0.0.1:8188"
    models: ModelSettings = Field(default_factory=ModelSettings)


def _config_file() -> Path:
    return get_data_dir() / "config.json"


def load_config() -> AppConfig:
    path = _config_file()
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            cfg = AppConfig.model_validate(raw)
        except Exception:
            cfg = AppConfig()
    else:
        cfg = AppConfig()
    if not cfg.session_secret:
        cfg.session_secret = secrets.token_hex(32)
        save_config(cfg)
    return cfg


def save_config(cfg: AppConfig) -> AppConfig:
    path = _config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(cfg.model_dump_json(indent=2), encoding="utf-8")
    return cfg


def hash_passcode(passcode: str) -> str:
    salt = secrets.token_hex(8)
    digest = hashlib.sha256(f"{salt}:{passcode}".encode("utf-8")).hexdigest()
    return f"{salt}${digest}"


def verify_passcode(passcode: str, stored_hash: str) -> bool:
    if not stored_hash or "$" not in stored_hash:
        return False
    salt, expected = stored_hash.split("$", 1)
    actual = hashlib.sha256(f"{salt}:{passcode}".encode("utf-8")).hexdigest()
    return secrets.compare_digest(actual, expected)


def set_secret_key(name: str, value: str) -> None:
    """将 API Key 存入 Windows 凭据管理器，不落明文文件。"""
    clean = value.strip()
    if not clean:
        try:
            keyring.delete_password(KEYRING_SERVICE, name)
        except Exception:
            pass
        return
    keyring.set_password(KEYRING_SERVICE, name, clean)


def get_secret_key(name: str) -> str:
    env_map = {
        "gemini_api_key": "GEMINI_API_KEY",
        "openai_api_key": "OPENAI_API_KEY",
    }
    try:
        val = keyring.get_password(KEYRING_SERVICE, name)
        if val:
            return val.strip()
    except Exception:
        pass
    env_name = env_map.get(name)
    if env_name:
        return os.environ.get(env_name, "").strip()
    return ""


def mask_key(val: str) -> str:
    if not val:
        return ""
    if len(val) <= 8:
        return "****"
    return f"{val[:4]}****{val[-4:]}"


def get_effective_proxy(cfg: AppConfig) -> str | None:
    if cfg.proxy_mode == "none":
        return None
    if cfg.proxy_mode == "custom":
        return cfg.proxy_url.strip() or None
    # system mode: check common env vars
    for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        v = os.environ.get(key)
        if v:
            return v.strip()
    return None


def safe_public_config(cfg: AppConfig) -> dict[str, Any]:
    data = cfg.model_dump()
    data.pop("lan_passcode_hash", None)
    data.pop("session_secret", None)
    gemini_key = get_secret_key("gemini_api_key")
    openai_key = get_secret_key("openai_api_key")
    data["has_lan_passcode"] = bool(cfg.lan_passcode_hash)
    data["gemini_api_key_masked"] = mask_key(gemini_key)
    data["openai_api_key_masked"] = mask_key(openai_key)
    data["has_gemini_key"] = bool(gemini_key)
    data["has_openai_key"] = bool(openai_key)
    return data
