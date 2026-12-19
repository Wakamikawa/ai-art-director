from __future__ import annotations

import asyncio
import base64
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel
from sqlmodel import Session, select

from app.api.serializers import serialize_image, serialize_job, serialize_review, serialize_scene, serialize_sketch
from app.config import get_effective_proxy, load_config
from app.cost import check_budget_guard, estimate_generation_cost, record_cost
from app.db import session_dep
from app.models import ImageRecord, Job, Project, Reference, Review, Scene, Sketch, StyleBible
from app.pipeline.analyze_sketch import analyze_sketch_item
from app.pipeline.brief import assemble_brief
from app.pipeline.common import render_prompt
from app.pipeline.generate import _save_image_bytes, execute_generation_job
from app.pipeline.postprocess import export_concept_package
from app.pipeline.review import review_generated_image
from app.providers.base import ImageInput, build_httpx_async_client
from app.providers.factory import get_image_provider, get_vlm_provider
from app.storage import MAX_IMAGE_BYTES, ensure_project_dirs, make_thumbnail, resolve_stored_path, sanitize_filename, sha256_bytes
from app.ws import ws_manager

router = APIRouter(prefix="/api", tags=["scenes_jobs"])


class SceneCreate(BaseModel):
    name: str
    prompt_zh: str = ""
    content_notes_zh: str = ""
    building_map: dict[str, str] = {}
    render_preset: str = "realistic_soft"
    aspect_ratio: str = "16:9"


class SceneUpdate(BaseModel):
    name: str | None = None
    prompt_zh: str | None = None
    content_notes_zh: str | None = None
    building_map: dict[str, str] | None = None
    render_preset: str | None = None
    aspect_ratio: str | None = None


class SketchFromUrlRequest(BaseModel):
    url: str
    scene_id: int | None = None
    sketch_type: str = "perspective"
    uses_color_legend: bool = False


class SketchUpdateRequest(BaseModel):
    scene_id: int | None = None
    sketch_type: str | None = None
    uses_color_legend: bool | None = None
    building_map: dict[str, str] | None = None
    camera: dict[str, Any] | None = None


class PrepareBriefRequest(BaseModel):
    sketch_ids: list[int] | None = None
    render_preset: str | None = None
    aspect_ratio: str | None = None
    tier: str = "standard_2k"
    engine_mode: str | None = None
    num_variants: int = 2
    variant_dimension: str = "lighting"
    topdown_stage: str = "final_render"


class SubmitJobRequest(BaseModel):
    brief: dict[str, Any]
    engine_mode: str | None = None
    provider: str | None = None
    tier: str = "standard_2k"
    auto_review: bool | None = None
    force_confirm: bool = False
    run_sync: bool = False
    extra_review_hint: str = ""


class ImageUpdateRequest(BaseModel):
    selected: bool | None = None
    rating: int | None = None


class ImageEditRequest(BaseModel):
    instruction: str
    mask_data_url: str | None = None
    engine_mode: str | None = None
    tier: str = "standard_2k"
    force_confirm: bool = False


class InternalNotifyRequest(BaseModel):
    event_type: str
    payload: dict[str, Any] = {}


def _guess_sketch_type(filename: str, uses_color_legend: bool) -> str:
    low = filename.lower()
    if uses_color_legend or any(k in low for k in ("topdown", "俯视", "平面", "map", "plan")):
        return "topdown"
    if any(k in low for k in ("iso", "axon", "轴测")):
        return "axonometric"
    if any(k in low for k in ("bird", "鸟瞰", "aerial", "overview")):
        return "birdseye"
    return "perspective"


def _save_sketch_bytes(
    session: Session,
    project_id: int,
    scene_id: int | None,
    filename: str,
    raw_bytes: bytes,
    sketch_type: str | None,
    uses_color_legend: bool,
) -> Sketch:
    if len(raw_bytes) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="草图文件不能超过 30MB")
    digest = sha256_bytes(raw_bytes)
    dirs = ensure_project_dirs(project_id)
    safe = sanitize_filename(filename)
    dst = dirs["sketches"] / f"{digest[:10]}_{safe}"
    dst.write_bytes(raw_bytes)
    thumb = dirs["sketches"] / f"{digest[:10]}_thumb.jpg"
    width, height = make_thumbnail(dst, thumb)

    guessed = sketch_type if sketch_type in ("topdown", "birdseye", "axonometric", "perspective") else _guess_sketch_type(filename, uses_color_legend)
    sk = Sketch(
        project_id=project_id,
        scene_id=scene_id,
        filename=filename,
        file_path=str(dst),
        thumb_path=str(thumb),
        sha256=digest,
        width=width,
        height=height,
        sketch_type=guessed,
        uses_color_legend=uses_color_legend,
    )
    session.add(sk)
    session.commit()
    session.refresh(sk)
    return sk


@router.get("/projects/{project_id}/scenes")
def list_scenes(project_id: int, session: Session = Depends(session_dep)) -> list[dict[str, Any]]:
    scenes = session.exec(select(Scene).where(Scene.project_id == project_id).order_by(Scene.id)).all()
    return [serialize_scene(s) for s in scenes]


@router.post("/projects/{project_id}/scenes")
def create_scene(project_id: int, body: SceneCreate, session: Session = Depends(session_dep)) -> dict[str, Any]:
    if not session.get(Project, project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    sc = Scene(
        project_id=project_id,
        name=body.name.strip() or "新场景",
        prompt_zh=body.prompt_zh,
        content_notes_zh=body.content_notes_zh,
        building_map_json=json.dumps(body.building_map, ensure_ascii=False),
        render_preset=body.render_preset,
        aspect_ratio=body.aspect_ratio,
    )
    session.add(sc)
    session.commit()
    session.refresh(sc)
    return serialize_scene(sc)


@router.patch("/scenes/{scene_id}")
def update_scene(scene_id: int, body: SceneUpdate, session: Session = Depends(session_dep)) -> dict[str, Any]:
    sc = session.get(Scene, scene_id)
    if not sc:
        raise HTTPException(status_code=404, detail="场景不存在")
    upd = body.model_dump(exclude_none=True)
    if "building_map" in upd:
        sc.building_map_json = json.dumps(upd.pop("building_map"), ensure_ascii=False)
    for k, v in upd.items():
        setattr(sc, k, v)
    sc.updated_at = datetime.now(timezone.utc)
    session.add(sc)
    session.commit()
    session.refresh(sc)
    return serialize_scene(sc)


@router.post("/projects/{project_id}/sketches")
async def upload_sketches(
    project_id: int,
    scene_id: int | None = Form(None),
    sketch_type: str | None = Form(None),
    uses_color_legend: bool = Form(False),
    files: list[UploadFile] = File(...),
    session: Session = Depends(session_dep),
) -> list[dict[str, Any]]:
    if not session.get(Project, project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    cfg = load_config()
    vlm = get_vlm_provider(cfg, override="mock" if cfg.engine_mode != "api" else cfg.vlm_provider)
    out = []
    for f in files:
        raw = await f.read()
        sk = _save_sketch_bytes(session, project_id, scene_id, f.filename or "sketch.png", raw, sketch_type, uses_color_legend)
        await analyze_sketch_item(session, sk, vlm=vlm)
        out.append(serialize_sketch(sk))
    return out


@router.post("/projects/{project_id}/sketches/from-url")
async def upload_sketch_from_url(
    project_id: int,
    body: SketchFromUrlRequest,
    session: Session = Depends(session_dep),
) -> dict[str, Any]:
    cfg = load_config()
    proxy = get_effective_proxy(cfg)
    try:
        async with build_httpx_async_client(proxy_url=proxy, timeout=15.0) as client:
            r = await client.get(body.url.strip(), headers={"User-Agent": "Mozilla/5.0 AIArtDirector/1.0"})
            if r.status_code != 200:
                raise HTTPException(status_code=400, detail="无法下载该草图链接，请改用复制粘贴。")
            raw = r.content
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=400, detail="草图链接下载失败，请改用复制粘贴。")
    sk = _save_sketch_bytes(
        session,
        project_id,
        body.scene_id,
        Path(body.url.split("?")[0]).name or "web_sketch.png",
        raw,
        body.sketch_type,
        body.uses_color_legend,
    )
    vlm = get_vlm_provider(cfg, override="mock" if cfg.engine_mode != "api" else cfg.vlm_provider)
    await analyze_sketch_item(session, sk, vlm=vlm)
    return serialize_sketch(sk)


@router.patch("/sketches/{sketch_id}")
async def update_sketch(
    sketch_id: int,
    body: SketchUpdateRequest,
    session: Session = Depends(session_dep),
) -> dict[str, Any]:
    sk = session.get(Sketch, sketch_id)
    if not sk:
        raise HTTPException(status_code=404, detail="草图不存在")
    if body.scene_id is not None:
        sk.scene_id = body.scene_id
    if body.sketch_type is not None:
        sk.sketch_type = body.sketch_type
    if body.uses_color_legend is not None:
        sk.uses_color_legend = body.uses_color_legend
    if body.building_map is not None:
        sk.building_map_json = json.dumps(body.building_map, ensure_ascii=False)
    if body.camera is not None:
        sk.camera_json = json.dumps(body.camera, ensure_ascii=False)
    session.add(sk)
    session.commit()
    session.refresh(sk)
    # 重新运行解析（更新叠加框与投影约束）
    cfg = load_config()
    vlm = get_vlm_provider(cfg, override="mock" if cfg.engine_mode != "api" else cfg.vlm_provider)
    await analyze_sketch_item(session, sk, vlm=vlm)
    return serialize_sketch(sk)


@router.delete("/sketches/{sketch_id}")
def delete_sketch(sketch_id: int, session: Session = Depends(session_dep)) -> dict[str, Any]:
    sk = session.get(Sketch, sketch_id)
    if not sk:
        raise HTTPException(status_code=404, detail="草图不存在")
    session.delete(sk)
    session.commit()
    return {"deleted": True}


@router.post("/scenes/{scene_id}/prepare-brief")
def prepare_brief_endpoint(
    scene_id: int,
    body: PrepareBriefRequest,
    session: Session = Depends(session_dep),
) -> dict[str, Any]:
    sc = session.get(Scene, scene_id)
    if not sc:
        raise HTTPException(status_code=404, detail="场景不存在")
    cfg = load_config()
    mode = body.engine_mode or cfg.engine_mode
    brief = assemble_brief(
        session=session,
        scene=sc,
        sketch_ids=body.sketch_ids,
        render_preset_id=body.render_preset,
        aspect_ratio=body.aspect_ratio,
        num_variants=body.num_variants,
        variant_dimension=body.variant_dimension,
        topdown_stage=body.topdown_stage,
    )
    tier = "agent_zero_api" if mode == "agent" else ("mock" if mode == "mock" else body.tier)
    cost = estimate_generation_cost(
        engine_mode=mode,
        tier=tier,
        num_variants=len(brief.get("variants", [])),
        include_review=cfg.auto_review_enabled,
        max_review_rounds=cfg.max_review_rounds,
        review_provider=cfg.review_provider,
    )
    guard = check_budget_guard(session, cfg, cost["total_usd"], force_confirm=False)
    return {"brief": brief, "cost_estimate": cost, "budget_guard": guard}


@router.post("/scenes/{scene_id}/jobs")
async def submit_generation_job(
    scene_id: int,
    body: SubmitJobRequest,
    session: Session = Depends(session_dep),
) -> dict[str, Any]:
    sc = session.get(Scene, scene_id)
    if not sc:
        raise HTTPException(status_code=404, detail="场景不存在")
    cfg = load_config()
    mode = body.engine_mode or cfg.engine_mode
    tier = "agent_zero_api" if mode == "agent" else ("mock" if mode == "mock" else body.tier)
    n_var = max(1, len(body.brief.get("variants") or [1]))
    cost = estimate_generation_cost(
        engine_mode=mode,
        tier=tier,
        num_variants=n_var,
        include_review=body.auto_review if body.auto_review is not None else cfg.auto_review_enabled,
        max_review_rounds=cfg.max_review_rounds,
        review_provider=cfg.review_provider,
    )
    guard = check_budget_guard(session, cfg, cost["total_usd"], force_confirm=body.force_confirm)
    if not guard["allowed"]:
        raise HTTPException(status_code=402, detail={"message": "超出预算限制，需要二次确认", "budget_guard": guard})

    job = Job(
        project_id=sc.project_id,
        scene_id=sc.id,
        job_type="generate",
        engine_mode=mode,
        provider=body.provider or (cfg.image_provider if mode == "api" else mode),
        tier=tier,
        style_bible_version=int(body.brief.get("style_bible_version", 0)),
        brief_json=json.dumps(body.brief, ensure_ascii=False),
        params_json=json.dumps(
            {
                "auto_review": body.auto_review if body.auto_review is not None else cfg.auto_review_enabled,
                "extra_review_hint": body.extra_review_hint,
            },
            ensure_ascii=False,
        ),
        status="awaiting_agent" if mode == "agent" else "queued",
        progress=10 if mode == "agent" else 0,
        status_message=(
            "已提交至 Agent 待办队列，请在 Antigravity 中说“处理 AI 主美待办”。"
            if mode == "agent"
            else "任务已加入队列"
        ),
        cost_estimate=cost["total_usd"],
    )
    session.add(job)
    session.commit()
    session.refresh(job)

    if mode != "agent":
        if body.run_sync:
            job = await execute_generation_job(job.id or 0)
        else:
            asyncio.create_task(execute_generation_job(job.id or 0))
    else:
        await ws_manager.broadcast("job_updated", {"job_id": job.id, "status": job.status, "progress": job.progress})

    return serialize_job(job)


@router.get("/jobs")
def list_jobs(project_id: int | None = None, status: str | None = None, session: Session = Depends(session_dep)) -> list[dict[str, Any]]:
    stmt = select(Job).order_by(Job.id.desc())
    if project_id is not None:
        stmt = stmt.where(Job.project_id == project_id)
    if status is not None:
        stmt = stmt.where(Job.status == status)
    return [serialize_job(j) for j in session.exec(stmt).all()]


@router.post("/jobs/cancel-pending")
async def cancel_pending_jobs(
    project_id: int | None = None,
    session: Session = Depends(session_dep),
) -> dict[str, Any]:
    stmt = select(Job).where(Job.status == "awaiting_agent").order_by(Job.id)
    if project_id is not None:
        stmt = stmt.where(Job.project_id == project_id)
    jobs = session.exec(stmt).all()
    now = datetime.now(timezone.utc)
    cancelled_ids: list[int] = []
    for j in jobs:
        j.status = "cancelled"
        j.progress = 0
        j.status_message = "已由用户手动取消"
        j.updated_at = now
        session.add(j)
        if j.id is not None:
            cancelled_ids.append(j.id)
    if cancelled_ids:
        session.commit()
        for jid in cancelled_ids:
            await ws_manager.broadcast("job_updated", {"job_id": jid, "status": "cancelled", "progress": 0})
    return {"cancelled_count": len(cancelled_ids), "job_ids": cancelled_ids}


@router.post("/jobs/{job_id}/cancel")
async def cancel_job_endpoint(job_id: int, session: Session = Depends(session_dep)) -> dict[str, Any]:
    job = session.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")
    if job.status == "cancelled":
        return serialize_job(job)
    if job.status in ("succeeded", "failed"):
        raise HTTPException(status_code=400, detail=f"任务已结束（{job.status}），无法取消")
    if job.status in ("queued", "awaiting_agent"):
        job.progress = 0
    job.status = "cancelled"
    job.status_message = "已由用户手动取消"
    job.updated_at = datetime.now(timezone.utc)
    session.add(job)
    session.commit()
    session.refresh(job)
    await ws_manager.broadcast("job_updated", {"job_id": job.id, "status": "cancelled", "progress": job.progress})
    return serialize_job(job)


@router.get("/jobs/{job_id}")
def get_job(job_id: int, session: Session = Depends(session_dep)) -> dict[str, Any]:
    job = session.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")
    images = session.exec(select(ImageRecord).where(ImageRecord.job_id == job_id).order_by(ImageRecord.id)).all()
    out = serialize_job(job)
    out["images"] = [
        serialize_image(im, session.exec(select(Review).where(Review.image_id == im.id).order_by(Review.id.desc())).all())
        for im in images
    ]
    return out


@router.patch("/images/{image_id}")
def update_image(image_id: int, body: ImageUpdateRequest, session: Session = Depends(session_dep)) -> dict[str, Any]:
    im = session.get(ImageRecord, image_id)
    if not im:
        raise HTTPException(status_code=404, detail="图片不存在")
    if body.selected is not None:
        im.selected = body.selected
    if body.rating is not None:
        im.rating = max(0, min(5, int(body.rating)))
    session.add(im)
    session.commit()
    session.refresh(im)
    revs = session.exec(select(Review).where(Review.image_id == im.id).order_by(Review.id.desc())).all()
    return serialize_image(im, revs)


@router.post("/images/{image_id}/review")
async def trigger_image_review(image_id: int, session: Session = Depends(session_dep)) -> dict[str, Any]:
    im = session.get(ImageRecord, image_id)
    if not im:
        raise HTTPException(status_code=404, detail="图片不存在")
    cfg = load_config()
    vlm_override = "mock" if cfg.engine_mode != "api" else (
        cfg.review_provider if cfg.review_provider in ("gemini", "openai", "mock") else cfg.vlm_provider
    )
    vlm = get_vlm_provider(cfg, override=vlm_override)
    rev = await review_generated_image(session, im, cfg, vlm, reviewer_tag="ai")
    return serialize_review(rev)


@router.post("/images/{image_id}/edit")
async def edit_image_endpoint(
    image_id: int,
    body: ImageEditRequest,
    session: Session = Depends(session_dep),
) -> dict[str, Any]:
    parent = session.get(ImageRecord, image_id)
    if not parent:
        raise HTTPException(status_code=404, detail="原图不存在")
    cfg = load_config()
    mode = body.engine_mode or cfg.engine_mode
    job = session.get(Job, parent.job_id)

    # 保存可选的遮罩 PNG
    mask_path: Path | None = None
    if body.mask_data_url and "," in body.mask_data_url:
        b64 = body.mask_data_url.split(",", 1)[1]
        dirs = ensure_project_dirs(parent.project_id)
        mask_dir = dirs["jobs"] / str(parent.job_id)
        mask_dir.mkdir(parents=True, exist_ok=True)
        mask_path = mask_dir / f"mask_img{parent.id}_{int(datetime.now(timezone.utc).timestamp())}.png"
        mask_path.write_bytes(base64.b64decode(b64))

    if mode == "agent":
        edit_job = Job(
            project_id=parent.project_id,
            scene_id=parent.scene_id,
            job_type="edit",
            engine_mode="agent",
            provider="agent",
            tier="agent_zero_api",
            brief_json=json.dumps(
                {
                    "parent_image_id": parent.id,
                    "parent_image_path": str(resolve_stored_path(parent.file_path)),
                    "mask_path": str(mask_path) if mask_path else "",
                    "instruction": body.instruction,
                },
                ensure_ascii=False,
            ),
            status="awaiting_agent",
            progress=10,
            status_message=f"等待 Agent 对图 #{parent.id} 执行修改：{body.instruction[:40]}",
        )
        session.add(edit_job)
        session.commit()
        session.refresh(edit_job)
        await ws_manager.broadcast("job_updated", {"job_id": edit_job.id, "status": "awaiting_agent", "progress": 10})
        return {"queued_for_agent": True, "job": serialize_job(edit_job)}

    # 非 agent 模式立即执行指令/遮罩重绘
    provider_override = "mock" if mode == "mock" else cfg.image_provider
    img_provider = get_image_provider(cfg, override=provider_override)
    vlm = get_vlm_provider(cfg, override="mock" if mode == "mock" else cfg.vlm_provider)

    # 将自然语言修改意见转译为结构化编辑指令
    latest_bible = session.exec(
        select(StyleBible).where(StyleBible.project_id == parent.project_id).order_by(StyleBible.version.desc())
    ).first()
    edit_prompt = render_prompt(
        "user_feedback_to_edit.j2",
        user_feedback=body.instruction,
        bible_summary=latest_bible.summary_zh if latest_bible else "",
        has_mask=bool(mask_path),
    )
    plan = await vlm.analyze([], edit_prompt, schema={"title": "FeedbackToEdit"})
    final_instr = (plan.get("instruction_en") or body.instruction) if isinstance(plan, dict) else body.instruction

    results = await img_provider.edit(
        image=ImageInput(path=resolve_stored_path(parent.file_path), role="source"),
        instruction=final_instr,
        mask=ImageInput(path=mask_path, role="mask") if mask_path else None,
        refs=[],
        tier=body.tier,
    )
    r0 = results[0]
    if r0.cost_usd > 0:
        record_cost(session, parent.job_id, img_provider.name, r0.model, "edit", r0.cost_usd)

    assert job is not None
    child = _save_image_bytes(
        session,
        job,
        r0.image_bytes,
        variant_label=f"{parent.variant_label} · {'遮罩重绘' if mask_path else '指令改图'} R{parent.round_num + 1}",
        round_num=parent.round_num + 1,
        prompt_used=body.instruction,
        render_preset=parent.render_preset,
        parent_id=parent.id,
        meta={"user_instruction": body.instruction, "has_mask": bool(mask_path)},
    )
    await ws_manager.broadcast("image_created", {"job_id": job.id, "image_id": child.id})
    return {"queued_for_agent": False, "image": serialize_image(child)}


@router.post("/images/{image_id}/export")
def export_image_endpoint(image_id: int, session: Session = Depends(session_dep)) -> dict[str, Any]:
    im = session.get(ImageRecord, image_id)
    if not im:
        raise HTTPException(status_code=404, detail="图片不存在")
    return export_concept_package(session, im)


@router.post("/internal/notify")
async def internal_notify(body: InternalNotifyRequest, request: Request) -> dict[str, Any]:
    host = request.client.host if request.client else "127.0.0.1"
    if host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
        raise HTTPException(status_code=403, detail="仅允许本机内部通知")
    await ws_manager.broadcast(body.event_type, body.payload)
    return {"ok": True}
