from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Tuple

from PIL import Image

from app.config import get_data_dir

ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".heic", ".tiff"}
MAX_IMAGE_BYTES = 30 * 1024 * 1024


def sanitize_filename(name: str) -> str:
    stem = Path(name).stem or "image"
    ext = Path(name).suffix.lower() or ".png"
    stem = re.sub(r"[^\w\-\u4e00-\u9fff]+", "_", stem).strip("_")[:60] or "image"
    if ext not in ALLOWED_IMAGE_EXTS:
        ext = ".png"
    return f"{stem}{ext}"


def project_dir(project_id: int) -> Path:
    p = get_data_dir() / "projects" / str(project_id)
    p.mkdir(parents=True, exist_ok=True)
    return p


def ensure_project_dirs(project_id: int) -> dict[str, Path]:
    base = project_dir(project_id)
    dirs = {
        "root": base,
        "refs_design": base / "refs" / "design",
        "refs_render": base / "refs" / "render",
        "refs_content": base / "refs" / "content",
        "refs_supplement": base / "refs" / "supplement",
        "refs_thumbs": base / "refs" / "_thumbs",
        "refs_cropped": base / "refs" / "_cropped",
        "sketches": base / "sketches",
        "bible": base / "bible",
        "jobs": base / "jobs",
        "exports": base / "exports",
    }
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
    return dirs


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_thumbnail(src_path: Path, dst_path: Path, max_side: int = 480) -> Tuple[int, int]:
    """用 Pillow 读取图像（安全兼容中文路径与 GIF 首帧），生成缩略图并返回原图宽高。"""
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src_path) as im:
        if getattr(im, "is_animated", False):
            im.seek(0)
        width, height = im.size
        thumb = im.convert("RGB")
        thumb.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        thumb.save(dst_path, format="JPEG", quality=85)
    return width, height


def _extract_rel_from_projects(stored: str | Path) -> str | None:
    """从绝对或相对路径中提取 `projects/...` 片段（兼容 Windows 反斜杠与目录迁移）。"""
    s = str(stored).replace("\\", "/").strip()
    if not s:
        return None
    if s.startswith("projects/"):
        return s
    marker = "/projects/"
    idx = s.rfind(marker)
    if idx >= 0:
        return s[idx + 1 :]  # "projects/..."
    return None


def resolve_stored_path(stored: str | Path) -> Path:
    """
    将数据库中保存的路径（可能是旧机器/旧目录的绝对路径，或相对路径）
    解析为当前 get_data_dir() 下的实际本地文件路径。
    """
    if not stored:
        return Path("")
    data_root = get_data_dir().resolve()
    rel = _extract_rel_from_projects(stored)
    if rel:
        candidate = data_root / Path(rel)
        if candidate.exists():
            return candidate
    raw_p = Path(stored)
    if not raw_p.is_absolute():
        candidate2 = data_root / raw_p
        if candidate2.exists():
            return candidate2
    if raw_p.exists():
        return raw_p
    if rel:
        return data_root / Path(rel)
    return raw_p


def rel_data_url(abs_path: str | Path) -> str:
    """将 data/ 下的路径映射为前端可访问的 /files/... URL（兼容目录迁移与打包版）。"""
    if not abs_path:
        return ""
    data_root = get_data_dir().resolve()
    resolved = resolve_stored_path(abs_path)
    try:
        rel = resolved.resolve().relative_to(data_root)
        return "/files/" + rel.as_posix()
    except ValueError:
        rel_proj = _extract_rel_from_projects(abs_path)
        if rel_proj:
            return "/files/" + rel_proj
        return ""
