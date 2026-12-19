from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlmodel import Session, select

from app.api.serializers import serialize_bible, serialize_image, serialize_project, serialize_ref, serialize_scene, serialize_sketch
from app.config import get_effective_proxy, load_config
from app.db import session_dep
from app.models import ImageRecord, Job, Project, Reference, Review, Scene, Sketch, StyleBible
from app.pipeline.analyze_refs import analyze_project_references
from app.pipeline.common import load_sample_bibles, normalize_style_bible
from app.providers.base import build_httpx_async_client
from app.providers.factory import get_vlm_provider
from app.storage import (
    MAX_IMAGE_BYTES,
    ensure_project_dirs,
    make_thumbnail,
    resolve_stored_path,
    sanitize_filename,
    sha256_bytes,
)
from app.vision.preprocess import apply_crop, detect_collage_panels, detect_letterbox_bars, load_rgb_image

router = APIRouter(prefix="/api", tags=["projects"])


class ProjectCreate(BaseModel):
    name: str
    description: str = ""


class ProjectUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    archived: bool | None = None


class RefFromUrlRequest(BaseModel):
    url: str
    category: str = "render"
    note: str = ""


class RefUpdateRequest(BaseModel):
    category: str | None = None
    note: str | None = None
    weight: int | None = None
    has_watermark: bool | None = None
    sort_order: int | None = None
    crop_box: list[int] | None = None
    reset_crop: bool = False


class BibleSaveRequest(BaseModel):
    content: dict[str, Any]
    summary_zh: str | None = None
    conflicts: list[Any] | None = None


class AnalyzeRefsRequest(BaseModel):
    engine_mode: str | None = None


def _save_ref_bytes(
    session: Session,
    project_id: int,
    category: str,
    filename: str,
    raw_bytes: bytes,
    note: str = "",
) -> tuple[Reference, bool]:
    if category not in ("design", "render", "content", "supplement"):
        category = "render"
    if len(raw_bytes) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="单张图片不能超过 30MB")

    digest = sha256_bytes(raw_bytes)
    existing = session.exec(
        select(Reference).where(Reference.project_id == project_id, Reference.sha256 == digest)
    ).first()
    if existing:
        return existing, True

    dirs = ensure_project_dirs(project_id)
    cat_dir = dirs[f"refs_{category}"]
    safe_name = sanitize_filename(filename)
    dst = cat_dir / f"{digest[:10]}_{safe_name}"
    dst.write_bytes(raw_bytes)

    thumb = dirs["refs_thumbs"] / f"{digest[:10]}_thumb.jpg"
    try:
        width, height = make_thumbnail(dst, thumb)
    except Exception as exc:
        dst.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"无法解析图片文件：{exc}")

    suggested_crop = detect_letterbox_bars(dst)
    collage_panels = detect_collage_panels(dst)

    existing_count = len(
        session.exec(
            select(Reference).where(Reference.project_id == project_id, Reference.category == category)
        ).all()
    )

    ref = Reference(
        project_id=project_id,
        category=category,
        filename=filename,
        file_path=str(dst),
        thumb_path=str(thumb),
        sha256=digest,
        width=width,
        height=height,
        note=note,
        weight=2,
        suggested_crop_json=json.dumps(suggested_crop) if suggested_crop else "",
        collage_panels_json=json.dumps(collage_panels),
        sort_order=existing_count,
    )
    session.add(ref)
    session.commit()
    session.refresh(ref)
    return ref, False


@router.get("/projects")
def list_projects(include_archived: bool = False, session: Session = Depends(session_dep)) -> list[dict[str, Any]]:
    stmt = select(Project).order_by(Project.updated_at.desc(), Project.id.desc())
    if not include_archived:
        stmt = stmt.where(Project.archived == False)  # noqa: E712
    projects = session.exec(stmt).all()
    result = []
    for p in projects:
        ref_count = len(session.exec(select(Reference).where(Reference.project_id == p.id)).all())
        img_count = len(session.exec(select(ImageRecord).where(ImageRecord.project_id == p.id)).all())
        scene_count = len(session.exec(select(Scene).where(Scene.project_id == p.id)).all())
        latest_bible = session.exec(
            select(StyleBible).where(StyleBible.project_id == p.id).order_by(StyleBible.version.desc())
        ).first()
        result.append(
            serialize_project(
                p,
                {
                    "ref_count": ref_count,
                    "image_count": img_count,
                    "scene_count": scene_count,
                    "bible_version": latest_bible.version if latest_bible else 0,
                },
            )
        )
    return result


@router.post("/projects")
def create_project(body: ProjectCreate, session: Session = Depends(session_dep)) -> dict[str, Any]:
    proj = Project(name=body.name.strip() or "未命名场景项目", description=body.description.strip())
    session.add(proj)
    session.commit()
    session.refresh(proj)
    ensure_project_dirs(proj.id or 0)
    # 自动创建默认场景
    default_scene = Scene(project_id=proj.id or 0, name="主场景概念", prompt_zh="", render_preset="realistic_soft")
    session.add(default_scene)
    session.commit()
    return serialize_project(proj, {"ref_count": 0, "image_count": 0, "scene_count": 1, "bible_version": 0})


@router.get("/projects/{project_id}")
def get_project_detail(project_id: int, session: Session = Depends(session_dep)) -> dict[str, Any]:
    proj = session.get(Project, project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="项目不存在")
    refs = session.exec(
        select(Reference)
        .where(Reference.project_id == project_id)
        .order_by(Reference.category, Reference.sort_order, Reference.id)
    ).all()
    bibles = session.exec(
        select(StyleBible).where(StyleBible.project_id == project_id).order_by(StyleBible.version.desc())
    ).all()
    scenes = session.exec(
        select(Scene).where(Scene.project_id == project_id).order_by(Scene.id)
    ).all()
    sketches = session.exec(
        select(Sketch).where(Sketch.project_id == project_id).order_by(Sketch.id)
    ).all()
    images = session.exec(
        select(ImageRecord).where(ImageRecord.project_id == project_id).order_by(ImageRecord.id.desc())
    ).all()
    img_payloads = []
    for im in images:
        revs = session.exec(select(Review).where(Review.image_id == im.id).order_by(Review.id.desc())).all()
        img_payloads.append(serialize_image(im, revs))
    return {
        "project": serialize_project(proj),
        "refs": [serialize_ref(r) for r in refs],
        "bibles": [serialize_bible(b) for b in bibles],
        "scenes": [serialize_scene(s) for s in scenes],
        "sketches": [serialize_sketch(s) for s in sketches],
        "images": img_payloads,
    }


@router.patch("/projects/{project_id}")
def update_project(project_id: int, body: ProjectUpdate, session: Session = Depends(session_dep)) -> dict[str, Any]:
    proj = session.get(Project, project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="项目不存在")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(proj, k, v)
    proj.updated_at = datetime.now(timezone.utc)
    session.add(proj)
    session.commit()
    session.refresh(proj)
    return serialize_project(proj)


@router.post("/projects/{project_id}/duplicate")
def duplicate_project(project_id: int, session: Session = Depends(session_dep)) -> dict[str, Any]:
    src = session.get(Project, project_id)
    if not src:
        raise HTTPException(status_code=404, detail="源项目不存在")
    copy_p = Project(name=f"{src.name} (副本)", description=src.description)
    session.add(copy_p)
    session.commit()
    session.refresh(copy_p)
    ensure_project_dirs(copy_p.id or 0)
    # 复制最新 Style Bible
    latest_b = session.exec(
        select(StyleBible).where(StyleBible.project_id == project_id).order_by(StyleBible.version.desc())
    ).first()
    if latest_b:
        session.add(
            StyleBible(
                project_id=copy_p.id or 0,
                version=1,
                summary_zh=latest_b.summary_zh,
                content_json=latest_b.content_json,
                conflicts_json=latest_b.conflicts_json,
                created_by="user",
            )
        )
    session.add(Scene(project_id=copy_p.id or 0, name="主场景概念"))
    session.commit()
    return serialize_project(copy_p)


@router.post("/projects/{project_id}/refs")
async def upload_refs(
    project_id: int,
    category: str = Form("render"),
    note: str = Form(""),
    files: list[UploadFile] = File(...),
    session: Session = Depends(session_dep),
) -> dict[str, Any]:
    proj = session.get(Project, project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="项目不存在")
    imported = []
    duplicates = []
    for f in files:
        raw = await f.read()
        ref, is_dup = _save_ref_bytes(session, project_id, category, f.filename or "paste.png", raw, note=note)
        if is_dup:
            duplicates.append(ref.filename)
        else:
            imported.append(serialize_ref(ref))
    proj.updated_at = datetime.now(timezone.utc)
    session.add(proj)
    session.commit()
    return {"imported": imported, "duplicates": duplicates}


@router.post("/projects/{project_id}/refs/from-url")
async def upload_ref_from_url(
    project_id: int,
    body: RefFromUrlRequest,
    session: Session = Depends(session_dep),
) -> dict[str, Any]:
    proj = session.get(Project, project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="项目不存在")
    url = body.url.strip()
    if not (url.startswith("http://") or url.startswith("https://")):
        raise HTTPException(status_code=400, detail="请输入合法的 http/https 图片链接")

    cfg = load_config()
    proxy = get_effective_proxy(cfg)
    try:
        async with build_httpx_async_client(proxy_url=proxy, timeout=15.0) as client:
            resp = await client.get(url, headers={"User-Agent": "Mozilla/5.0 AIArtDirector/1.0"})
            if resp.status_code != 200:
                raise HTTPException(
                    status_code=400,
                    detail="该网站限制直接拖取（HTTP %s），请右键复制图片后按 Ctrl+V 粘贴。" % resp.status_code,
                )
            raw = resp.content
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="无法直接下载该网页图片（可能存在防盗链或网络超时），请右键复制图片后按 Ctrl+V 粘贴。",
        )

    filename = Path(url.split("?")[0]).name or "web_image.png"
    ref, is_dup = _save_ref_bytes(session, project_id, body.category, filename, raw, note=body.note)
    return {"ref": serialize_ref(ref), "duplicate": is_dup}


@router.patch("/refs/{ref_id}")
def update_ref(ref_id: int, body: RefUpdateRequest, session: Session = Depends(session_dep)) -> dict[str, Any]:
    ref = session.get(Reference, ref_id)
    if not ref:
        raise HTTPException(status_code=404, detail="参考图不存在")

    if body.category and body.category in ("design", "render", "content", "supplement"):
        ref.category = body.category
    if body.note is not None:
        ref.note = body.note
    if body.weight is not None:
        ref.weight = max(1, min(3, int(body.weight)))
    if body.has_watermark is not None:
        ref.has_watermark = body.has_watermark
    if body.sort_order is not None:
        ref.sort_order = body.sort_order

    dirs = ensure_project_dirs(ref.project_id)
    src_path = resolve_stored_path(ref.file_path)
    thumb_path = resolve_stored_path(ref.thumb_path)
    if body.reset_crop:
        ref.crop_box_json = ""
        ref.cropped_path = ""
        make_thumbnail(src_path, thumb_path)
    elif body.crop_box and len(body.crop_box) == 4:
        dst = dirs["refs_cropped"] / f"ref_{ref.id}_crop.png"
        info = apply_crop(src_path, dst, body.crop_box)
        ref.crop_box_json = json.dumps(info["crop_box"])
        ref.cropped_path = str(dst)
        make_thumbnail(dst, thumb_path)

    session.add(ref)
    session.commit()
    session.refresh(ref)
    return serialize_ref(ref)


@router.post("/refs/{ref_id}/auto-crop")
def auto_crop_ref(ref_id: int, session: Session = Depends(session_dep)) -> dict[str, Any]:
    ref = session.get(Reference, ref_id)
    if not ref:
        raise HTTPException(status_code=404, detail="参考图不存在")
    src_path = resolve_stored_path(ref.file_path)
    box = detect_letterbox_bars(src_path)
    if not box:
        return {"cropped": False, "message": "未检测到明显黑边或版权标题栏", "ref": serialize_ref(ref)}
    dirs = ensure_project_dirs(ref.project_id)
    dst = dirs["refs_cropped"] / f"ref_{ref.id}_crop.png"
    info = apply_crop(src_path, dst, box)
    ref.crop_box_json = json.dumps(info["crop_box"])
    ref.cropped_path = str(dst)
    make_thumbnail(dst, resolve_stored_path(ref.thumb_path))
    session.add(ref)
    session.commit()
    session.refresh(ref)
    return {"cropped": True, "crop_box": info["crop_box"], "ref": serialize_ref(ref)}


@router.post("/refs/{ref_id}/split-collage")
def split_collage_ref(ref_id: int, session: Session = Depends(session_dep)) -> dict[str, Any]:
    ref = session.get(Reference, ref_id)
    if not ref:
        raise HTTPException(status_code=404, detail="参考图不存在")
    src_path = resolve_stored_path(ref.file_path)
    panels = detect_collage_panels(src_path)
    if len(panels) < 2:
        raise HTTPException(status_code=400, detail="未检测到明显的拼图分割缝")
    im = load_rgb_image(src_path)
    created = []
    import io

    for idx, (x, y, w, h) in enumerate(panels, start=1):
        sub = im.crop((x, y, x + w, y + h))
        buf = io.BytesIO()
        sub.save(buf, format="PNG")
        new_name = f"{Path(ref.filename).stem}_子图{idx}.png"
        sub_note = f"{ref.note} (拼图拆分 {idx}/{len(panels)})".strip()
        new_ref, _ = _save_ref_bytes(session, ref.project_id, ref.category, new_name, buf.getvalue(), note=sub_note)
        new_ref.has_watermark = ref.has_watermark
        session.add(new_ref)
        session.commit()
        session.refresh(new_ref)
        created.append(serialize_ref(new_ref))
    return {"created": created}


@router.delete("/refs/{ref_id}")
def delete_ref(ref_id: int, session: Session = Depends(session_dep)) -> dict[str, Any]:
    ref = session.get(Reference, ref_id)
    if not ref:
        raise HTTPException(status_code=404, detail="参考图不存在")
    session.delete(ref)
    session.commit()
    return {"deleted": True, "id": ref_id}


@router.post("/projects/{project_id}/analyze-refs")
async def trigger_analyze_refs(
    project_id: int,
    body: AnalyzeRefsRequest | None = None,
    session: Session = Depends(session_dep),
) -> dict[str, Any]:
    proj = session.get(Project, project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="项目不存在")
    cfg = load_config()
    mode = (body.engine_mode if body and body.engine_mode else cfg.engine_mode)

    if mode == "agent":
        # 创建一个 awaiting_agent 的参考解析任务供 Antigravity 领取
        job = Job(
            project_id=project_id,
            job_type="analyze_refs",
            engine_mode="agent",
            provider="agent",
            tier="agent_zero_api",
            status="awaiting_agent",
            progress=10,
            status_message="等待 Antigravity Agent 解析参考图并生成 Style Bible。",
        )
        session.add(job)
        session.commit()
        session.refresh(job)
        return {"queued_for_agent": True, "job_id": job.id, "message": job.status_message}

    vlm_override = "mock" if mode == "mock" else cfg.vlm_provider
    vlm = get_vlm_provider(cfg, override=vlm_override)
    sb = await analyze_project_references(session, proj, cfg, vlm, created_by="ai")
    return {"queued_for_agent": False, "bible": serialize_bible(sb)}


@router.get("/projects/{project_id}/bibles")
def list_bibles(project_id: int, session: Session = Depends(session_dep)) -> list[dict[str, Any]]:
    bibles = session.exec(
        select(StyleBible).where(StyleBible.project_id == project_id).order_by(StyleBible.version.desc())
    ).all()
    return [serialize_bible(b) for b in bibles]


@router.post("/projects/{project_id}/bibles")
def save_bible_version(
    project_id: int,
    body: BibleSaveRequest,
    session: Session = Depends(session_dep),
) -> dict[str, Any]:
    proj = session.get(Project, project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="项目不存在")
    latest = session.exec(
        select(StyleBible).where(StyleBible.project_id == project_id).order_by(StyleBible.version.desc())
    ).first()
    next_ver = (latest.version + 1) if latest else 1
    normalized = normalize_style_bible(body.content, version=next_ver)
    if body.summary_zh:
        normalized["summary_zh"] = body.summary_zh

    dirs = ensure_project_dirs(project_id)
    (dirs["bible"] / f"style_bible.v{next_ver}.json").write_text(
        json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    sb = StyleBible(
        project_id=project_id,
        version=next_ver,
        summary_zh=normalized["summary_zh"],
        content_json=json.dumps(normalized, ensure_ascii=False),
        conflicts_json=json.dumps(body.conflicts or [], ensure_ascii=False),
        created_by="user",
    )
    session.add(sb)
    session.commit()
    session.refresh(sb)
    return serialize_bible(sb)


@router.post("/projects/{project_id}/bibles/load-preset/{preset_id}")
def load_preset_bible(project_id: int, preset_id: str, session: Session = Depends(session_dep)) -> dict[str, Any]:
    presets = {item["id"]: item for item in load_sample_bibles()}
    if preset_id not in presets:
        raise HTTPException(status_code=404, detail="预置规范不存在")
    latest = session.exec(
        select(StyleBible).where(StyleBible.project_id == project_id).order_by(StyleBible.version.desc())
    ).first()
    next_ver = (latest.version + 1) if latest else 1
    normalized = normalize_style_bible(presets[preset_id]["bible"], version=next_ver)
    sb = StyleBible(
        project_id=project_id,
        version=next_ver,
        summary_zh=normalized["summary_zh"],
        content_json=json.dumps(normalized, ensure_ascii=False),
        conflicts_json="[]",
        created_by="preset",
    )
    session.add(sb)
    session.commit()
    session.refresh(sb)
    return serialize_bible(sb)
