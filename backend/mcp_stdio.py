from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# 确保可直接作为脚本从任意工作目录启动
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import httpx
try:
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:
    from mcp.server.fastmcp import FastMCP  # type: ignore[no-redef]
from sqlmodel import select

from app.config import load_config
from app.db import get_session, init_db
from app.models import ImageRecord, Job, Project, Reference, Review, Scene, Sketch, StyleBible
from app.pipeline.common import effective_ref_path, normalize_style_bible
from app.pipeline.review import normalize_review_payload
from app.storage import ensure_project_dirs, make_thumbnail, resolve_stored_path
from app.vision.color_legend import analyze_color_legend
from app.vision.lineart import extract_lineart
from app.vision.palette import extract_palette
from app.vision.preprocess import detect_collage_panels, detect_letterbox_bars

init_db()
mcp = FastMCP("ai-art-director-mcp")


def _notify_web_ui(event_type: str, payload: dict[str, Any]) -> None:
    """若本机 FastAPI 正在运行，推送实时刷新事件；若未运行则静默跳过。"""
    cfg = load_config()
    try:
        httpx.post(
            f"http://127.0.0.1:{cfg.port}/api/internal/notify",
            json={"event_type": event_type, "payload": payload},
            timeout=1.5,
        )
    except Exception:
        pass


@mcp.tool()
def list_pending_jobs() -> dict[str, Any]:
    """列出所有状态为 awaiting_agent 的待办任务（含参考解析、概念图生成、指令/遮罩改图）。"""
    with get_session() as session:
        jobs = session.exec(
            select(Job).where(Job.status == "awaiting_agent").order_by(Job.id)
        ).all()
        items = []
        for j in jobs:
            proj = session.get(Project, j.project_id)
            sc = session.get(Scene, j.scene_id) if j.scene_id else None
            items.append(
                {
                    "job_id": j.id,
                    "job_type": j.job_type,
                    "project_id": j.project_id,
                    "project_name": proj.name if proj else "",
                    "scene_id": j.scene_id,
                    "scene_name": sc.name if sc else "",
                    "status_message": j.status_message,
                    "created_at": j.created_at.isoformat(),
                }
            )
        return {"count": len(items), "jobs": items}


@mcp.tool()
def get_project_context(project_id: int) -> dict[str, Any]:
    """获取项目全部上下文：三类参考图本地绝对路径、备注、权重、KMeans 提取主色板、草图与现有 Style Bible。"""
    with get_session() as session:
        proj = session.get(Project, project_id)
        if not proj:
            return {"error": f"项目 {project_id} 不存在"}
        refs = session.exec(
            select(Reference).where(Reference.project_id == project_id).order_by(Reference.category, Reference.sort_order)
        ).all()
        sketches = session.exec(
            select(Sketch).where(Sketch.project_id == project_id).order_by(Sketch.id)
        ).all()
        scenes = session.exec(
            select(Scene).where(Scene.project_id == project_id).order_by(Scene.id)
        ).all()
        latest_bible = session.exec(
            select(StyleBible).where(StyleBible.project_id == project_id).order_by(StyleBible.version.desc())
        ).first()

        render_paths = [effective_ref_path(r) for r in refs if r.category == "render"]
        if not render_paths:
            render_paths = [effective_ref_path(r) for r in refs]
        palette = extract_palette(render_paths, k=6) if render_paths else []

        return {
            "project": {"id": proj.id, "name": proj.name, "description": proj.description},
            "kmeans_palette": palette,
            "references": [
                {
                    "id": r.id,
                    "category": r.category,
                    "filename": r.filename,
                    "effective_path": str(effective_ref_path(r)),
                    "note": r.note,
                    "weight": r.weight,
                    "has_watermark": r.has_watermark,
                }
                for r in refs
            ],
            "sketches": [
                {
                    "id": s.id,
                    "scene_id": s.scene_id,
                    "filename": s.filename,
                    "file_path": str(resolve_stored_path(s.file_path)),
                    "sketch_type": s.sketch_type,
                    "uses_color_legend": s.uses_color_legend,
                    "building_map": json.loads(s.building_map_json or "{}"),
                    "analysis": json.loads(s.analysis_json or "{}") if s.analysis_json else None,
                }
                for s in sketches
            ],
            "scenes": [
                {
                    "id": sc.id,
                    "name": sc.name,
                    "prompt_zh": sc.prompt_zh,
                    "content_notes_zh": sc.content_notes_zh,
                    "building_map": json.loads(sc.building_map_json or "{}"),
                    "render_preset": sc.render_preset,
                    "aspect_ratio": sc.aspect_ratio,
                }
                for sc in scenes
            ],
            "latest_style_bible": json.loads(latest_bible.content_json) if latest_bible else None,
        }


@mcp.tool()
def get_job_detail(job_id: int) -> dict[str, Any]:
    """读取待办任务的完整 Brief、参考图路径清单、Style Bible 与关联草图。"""
    with get_session() as session:
        job = session.get(Job, job_id)
        if not job:
            return {"error": f"任务 {job_id} 不存在"}
        proj_ctx = get_project_context(job.project_id)
        return {
            "job": {
                "id": job.id,
                "project_id": job.project_id,
                "scene_id": job.scene_id,
                "job_type": job.job_type,
                "status": job.status,
                "tier": job.tier,
                "brief": json.loads(job.brief_json or "{}"),
                "params": json.loads(job.params_json or "{}"),
            },
            "project_context": proj_ctx,
        }


@mcp.tool()
def run_vision_tools(project_id: int) -> dict[str, Any]:
    """对项目内全部参考图与草图执行本地视觉分析（黑边建议、拼图检测、KMeans 色板、色块识别、线稿提取）。"""
    with get_session() as session:
        refs = session.exec(select(Reference).where(Reference.project_id == project_id)).all()
        sketches = session.exec(select(Sketch).where(Sketch.project_id == project_id)).all()
        dirs = ensure_project_dirs(project_id)

        ref_reports = []
        render_paths = []
        for r in refs:
            eff = effective_ref_path(r)
            if r.category == "render":
                render_paths.append(eff)
            ref_reports.append(
                {
                    "ref_id": r.id,
                    "filename": r.filename,
                    "suggested_crop": detect_letterbox_bars(resolve_stored_path(r.file_path)),
                    "collage_panels": detect_collage_panels(resolve_stored_path(r.file_path)),
                }
            )

        palette = extract_palette(render_paths or [effective_ref_path(r) for r in refs], k=6)
        sketch_reports = []
        for s in sketches:
            src = resolve_stored_path(s.file_path)
            lineart_path = dirs["sketches"] / f"{src.stem}_lineart.png"
            extract_lineart(src, lineart_path)
            s.lineart_path = str(lineart_path)
            legend = None
            if s.uses_color_legend:
                ov_path = dirs["sketches"] / f"{src.stem}_legend_overlay.png"
                legend = analyze_color_legend(src, overlay_out_path=ov_path)
                s.overlay_path = str(ov_path)
            session.add(s)
            sketch_reports.append({"sketch_id": s.id, "filename": s.filename, "legend": legend})
        session.commit()
        return {"palette": palette, "refs": ref_reports, "sketches": sketch_reports}


@mcp.tool()
def save_style_bible(project_id: int, bible_json: str, conflicts_json: str = "[]") -> dict[str, Any]:
    """保存 Agent 解析生成的 Style Bible（自动按 §5 Schema 规范化并递增版本号）。"""
    raw = json.loads(bible_json)
    conflicts = json.loads(conflicts_json or "[]")
    with get_session() as session:
        latest = session.exec(
            select(StyleBible).where(StyleBible.project_id == project_id).order_by(StyleBible.version.desc())
        ).first()
        next_ver = (latest.version + 1) if latest else 1
        normalized = normalize_style_bible(raw, version=next_ver)
        dirs = ensure_project_dirs(project_id)
        (dirs["bible"] / f"style_bible.v{next_ver}.json").write_text(
            json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        sb = StyleBible(
            project_id=project_id,
            version=next_ver,
            summary_zh=normalized["summary_zh"],
            content_json=json.dumps(normalized, ensure_ascii=False),
            conflicts_json=json.dumps(conflicts, ensure_ascii=False),
            created_by="agent",
        )
        session.add(sb)
        session.commit()
        session.refresh(sb)
    _notify_web_ui("bible_updated", {"project_id": project_id, "version": next_ver})
    return {"saved": True, "bible_id": sb.id, "version": next_ver}


@mcp.tool()
def save_sketch_analysis(sketch_id: int, analysis_json: str) -> dict[str, Any]:
    """保存 Agent 对草图的空间构图解析结果。"""
    parsed = json.loads(analysis_json)
    with get_session() as session:
        sk = session.get(Sketch, sketch_id)
        if not sk:
            return {"error": f"草图 {sketch_id} 不存在"}
        sk.analysis_json = json.dumps(parsed, ensure_ascii=False)
        session.add(sk)
        session.commit()
    _notify_web_ui("sketch_updated", {"sketch_id": sketch_id})
    return {"saved": True, "sketch_id": sketch_id}


@mcp.tool()
def save_brief(job_id: int, brief_json: str) -> dict[str, Any]:
    """更新指定任务的 Brief JSON。"""
    parsed = json.loads(brief_json)
    with get_session() as session:
        job = session.get(Job, job_id)
        if not job:
            return {"error": f"任务 {job_id} 不存在"}
        job.brief_json = json.dumps(parsed, ensure_ascii=False)
        job.updated_at = datetime.now(timezone.utc)
        session.add(job)
        session.commit()
    _notify_web_ui("job_updated", {"job_id": job_id})
    return {"saved": True, "job_id": job_id}


@mcp.tool()
def submit_generated_image(
    job_id: int,
    image_path: str,
    variant_label: str = "Agent 生成概念图",
    round_num: int = 1,
    parent_id: int | None = None,
    prompt_used: str = "",
    render_preset: str = "realistic_soft",
) -> dict[str, Any]:
    """将 Agent / Nano Banana 子代理生成的本地图片复制归档到任务目录并入库画廊。"""
    src = Path(image_path)
    if not src.exists():
        return {"error": f"源图片不存在：{image_path}"}

    with get_session() as session:
        job = session.get(Job, job_id)
        if not job:
            return {"error": f"任务 {job_id} 不存在"}
        dirs = ensure_project_dirs(job.project_id)
        job_dir = dirs["jobs"] / str(job.id)
        job_dir.mkdir(parents=True, exist_ok=True)

        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
        ext = src.suffix.lower() if src.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") else ".png"
        dst = job_dir / f"agent_r{round_num}_{ts}{ext}"
        shutil.copy2(src, dst)
        thumb = job_dir / f"agent_r{round_num}_{ts}_thumb.jpg"
        width, height = make_thumbnail(dst, thumb)

        rec = ImageRecord(
            project_id=job.project_id,
            scene_id=job.scene_id,
            job_id=job.id or 0,
            parent_id=parent_id,
            file_path=str(dst),
            thumb_path=str(thumb),
            width=width,
            height=height,
            variant_label=variant_label,
            round_num=round_num,
            prompt_used=prompt_used,
            render_preset=render_preset,
            meta_json=json.dumps({"source": "agent_mcp", "original_path": str(src)}, ensure_ascii=False),
        )
        session.add(rec)
        proj = session.get(Project, job.project_id)
        if proj and not proj.cover_image_path:
            proj.cover_image_path = str(thumb)
            session.add(proj)
        session.commit()
        session.refresh(rec)
        image_id = rec.id

    _notify_web_ui("image_created", {"job_id": job_id, "image_id": image_id})
    return {"submitted": True, "image_id": image_id, "archived_path": str(dst)}


@mcp.tool()
def save_review(image_id: int, review_json: str, model_used: str = "Antigravity Agent") -> dict[str, Any]:
    """保存 Agent 主美对指定概念图的 9 维打分、问题框与修改建议。"""
    raw = json.loads(review_json)
    normalized = normalize_review_payload(raw)
    with get_session() as session:
        im = session.get(ImageRecord, image_id)
        if not im:
            return {"error": f"图片 {image_id} 不存在"}
        rev = Review(
            image_id=image_id,
            reviewer="agent",
            model_used=model_used,
            overall=normalized["overall"],
            scores_json=json.dumps(normalized["scores"], ensure_ascii=False),
            issues_json=json.dumps(normalized["issues"], ensure_ascii=False),
            edit_plan_json=json.dumps(normalized["edit_plan"], ensure_ascii=False),
            comment_zh=normalized["edit_plan"].get("instruction_zh", ""),
        )
        session.add(rev)
        session.commit()
        session.refresh(rev)
        rev_id = rev.id
    _notify_web_ui("review_created", {"image_id": image_id, "overall": normalized["overall"]})
    return {"saved": True, "review_id": rev_id, "overall": normalized["overall"]}


@mcp.tool()
def update_job_status(job_id: int, status: str, message: str = "", progress: int = 100) -> dict[str, Any]:
    """更新任务状态（running / reviewing / succeeded / failed / cancelled / awaiting_agent）。"""
    with get_session() as session:
        job = session.get(Job, job_id)
        if not job:
            return {"error": f"任务 {job_id} 不存在"}
        job.status = status
        job.progress = max(0, min(100, int(progress)))
        if message:
            job.status_message = message
        job.updated_at = datetime.now(timezone.utc)
        session.add(job)
        session.commit()
    _notify_web_ui("job_updated", {"job_id": job_id, "status": status, "progress": progress})
    return {"updated": True, "job_id": job_id, "status": status}


@mcp.tool()
def cancel_job(job_id: int, message: str = "已由用户取消待办任务") -> dict[str, Any]:
    """取消指定的待办或运行中任务（已完成/失败任务不可取消）。"""
    with get_session() as session:
        job = session.get(Job, job_id)
        if not job:
            return {"error": f"任务 {job_id} 不存在"}
        if job.status in ("succeeded", "failed"):
            return {"error": f"任务 {job_id} 已结束（{job.status}），无法取消"}
        if job.status in ("queued", "awaiting_agent"):
            job.progress = 0
        job.status = "cancelled"
        job.status_message = message
        job.updated_at = datetime.now(timezone.utc)
        session.add(job)
        session.commit()
        progress = job.progress
    _notify_web_ui("job_updated", {"job_id": job_id, "status": "cancelled", "progress": progress})
    return {"cancelled": True, "job_id": job_id, "status": "cancelled"}


if __name__ == "__main__":
    mcp.run(transport="stdio")
