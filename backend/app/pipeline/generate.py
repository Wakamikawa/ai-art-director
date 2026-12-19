from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlmodel import Session

from app.config import AppConfig, load_config
from app.cost import record_cost
from app.db import get_session
from app.models import ImageRecord, Job, Project
from app.pipeline.review import review_generated_image
from app.providers.base import ImageInput, ImageProvider, VLMProvider
from app.providers.factory import get_image_provider, get_vlm_provider
from app.storage import ensure_project_dirs, make_thumbnail, resolve_stored_path
from app.ws import ws_manager


def _save_image_bytes(
    session: Session,
    job: Job,
    image_bytes: bytes,
    variant_label: str,
    round_num: int,
    prompt_used: str,
    render_preset: str,
    parent_id: int | None = None,
    meta: dict[str, Any] | None = None,
) -> ImageRecord:
    dirs = ensure_project_dirs(job.project_id)
    job_dir = dirs["jobs"] / str(job.id)
    job_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    img_path = job_dir / f"r{round_num}_{ts}.png"
    img_path.write_bytes(image_bytes)
    thumb_path = job_dir / f"r{round_num}_{ts}_thumb.jpg"
    width, height = make_thumbnail(img_path, thumb_path)

    rec = ImageRecord(
        project_id=job.project_id,
        scene_id=job.scene_id,
        job_id=job.id or 0,
        parent_id=parent_id,
        file_path=str(img_path),
        thumb_path=str(thumb_path),
        width=width,
        height=height,
        variant_label=variant_label,
        round_num=round_num,
        prompt_used=prompt_used,
        render_preset=render_preset,
        meta_json=json.dumps(meta or {}, ensure_ascii=False),
    )
    session.add(rec)

    # 若项目还没有封面，用首张图作封面
    proj = session.get(Project, job.project_id)
    if proj and not proj.cover_image_path:
        proj.cover_image_path = str(thumb_path)
        session.add(proj)

    session.commit()
    session.refresh(rec)
    return rec


def _is_job_cancelled(job_id: int) -> bool:
    """用独立短会话读取数据库最新状态，检测用户是否已取消任务。"""
    with get_session() as check_session:
        latest = check_session.get(Job, job_id)
        return bool(latest and latest.status == "cancelled")


async def execute_generation_job(
    job_id: int,
    img_provider: ImageProvider | None = None,
    review_vlm: VLMProvider | None = None,
) -> Job:
    """
    M4 + M5 异步执行器：
    - 若为 agent 模式，保持 awaiting_agent 等待 Antigravity MCP 接单；
    - 否则按变体执行生成（失败自动重试 1 次），按配置自动执行审稿与低分迭代修改并构建 parent_id 版本树。
    """
    cfg = load_config()
    with get_session() as session:
        job = session.get(Job, job_id)
        if not job:
            raise ValueError(f"Job {job_id} not found")

        if job.engine_mode == "agent":
            job.status = "awaiting_agent"
            job.progress = 10
            job.status_message = "已进入 Agent 待办队列：请在 Antigravity 对话中输入“处理 AI 主美待办”或 /ai-art-director。"
            session.add(job)
            session.commit()
            await ws_manager.broadcast("job_updated", {"job_id": job.id, "status": job.status, "progress": job.progress})
            return job

        if job.status == "cancelled":
            return job

        job.status = "running"
        job.progress = 10
        job.status_message = "正在准备任务单与参考图…"
        session.add(job)
        session.commit()
        await ws_manager.broadcast("job_updated", {"job_id": job.id, "status": job.status, "progress": job.progress})

        try:
            brief = json.loads(job.brief_json or "{}")
            params = json.loads(job.params_json or "{}")
            variants = brief.get("variants") or [{"index": 1, "label": "变体 1", "prompt": brief.get("prompt_final", "")}]
            refs = [
                ImageInput(
                    path=resolve_stored_path(item["path"]),
                    role=item.get("category") or item.get("kind", "reference"),
                    label=item.get("label", ""),
                    note=f"提取:{item.get('extract', '')}; 禁止:{item.get('forbid', '')}",
                )
                for item in brief.get("images_to_send", [])
                if item.get("path") and resolve_stored_path(item["path"]).exists()
            ]
            aspect_ratio = brief.get("aspect_ratio", "16:9")
            render_preset = brief.get("render_preset", "realistic_soft")
            tier = job.tier or "standard_2k"

            provider_override = "mock" if job.engine_mode == "mock" else (job.provider or None)
            gen_provider = img_provider or get_image_provider(cfg, override=provider_override)
            rev_override = "mock" if job.engine_mode == "mock" else (
                cfg.review_provider if cfg.review_provider in ("gemini", "openai", "mock") else cfg.vlm_provider
            )
            vlm_reviewer = review_vlm or get_vlm_provider(cfg, override=rev_override)

            total_cost = 0.0
            auto_review = bool(params.get("auto_review", cfg.auto_review_enabled))
            threshold = float(params.get("review_threshold", cfg.review_threshold))
            max_rounds = int(params.get("max_review_rounds", cfg.max_review_rounds))
            extra_review_hint = str(params.get("extra_review_hint", ""))

            for v_idx, var in enumerate(variants):
                if _is_job_cancelled(job_id):
                    session.refresh(job)
                    return job
                v_label = var.get("label") or f"变体 {v_idx + 1}"
                v_prompt = var.get("prompt") or brief.get("prompt_final", "")

                job.status_message = f"正在生成 [{v_label}] ({v_idx + 1}/{len(variants)})…"
                job.progress = 15 + int(50 * v_idx / max(1, len(variants)))
                session.add(job)
                session.commit()
                await ws_manager.broadcast("job_updated", {"job_id": job.id, "status": job.status, "progress": job.progress})

                # 失败自动重试 1 次
                gen_results = None
                last_exc: Exception | None = None
                for attempt in range(2):
                    try:
                        gen_results = await gen_provider.generate(
                            prompt=v_prompt,
                            refs=refs,
                            aspect_ratio=aspect_ratio,
                            tier=tier,
                            n=1,
                        )
                        break
                    except Exception as exc:
                        last_exc = exc
                        if attempt == 0:
                            await asyncio.sleep(1.0)
                if not gen_results:
                    raise RuntimeError(f"变体 {v_label} 生成失败：{last_exc}")
                if _is_job_cancelled(job_id):
                    session.refresh(job)
                    return job

                res0 = gen_results[0]
                total_cost += res0.cost_usd
                if res0.cost_usd > 0:
                    record_cost(session, job.id, gen_provider.name, res0.model, "generate", res0.cost_usd)

                current_img = _save_image_bytes(
                    session,
                    job,
                    res0.image_bytes,
                    variant_label=v_label,
                    round_num=1,
                    prompt_used=v_prompt,
                    render_preset=render_preset,
                    parent_id=None,
                    meta=res0.meta,
                )
                await ws_manager.broadcast("image_created", {"job_id": job.id, "image_id": current_img.id})

                # M5 自动审稿循环
                if auto_review:
                    if _is_job_cancelled(job_id):
                        session.refresh(job)
                        return job
                    job.status = "reviewing"
                    session.add(job)
                    session.commit()
                    for r_num in range(1, max(1, max_rounds) + 1):
                        if _is_job_cancelled(job_id):
                            session.refresh(job)
                            return job
                        rev = await review_generated_image(
                            session,
                            current_img,
                            cfg,
                            vlm_reviewer,
                            reviewer_tag="ai",
                            extra_test_hint=extra_review_hint,
                        )
                        await ws_manager.broadcast(
                            "review_created",
                            {"job_id": job.id, "image_id": current_img.id, "overall": rev.overall},
                        )
                        if rev.overall >= threshold or r_num >= max_rounds:
                            break
                        # 低于阈值 -> 按 edit_plan 自动修改一轮形成版本树
                        edit_plan = json.loads(rev.edit_plan_json or "{}")
                        instr = edit_plan.get("instruction_en") or edit_plan.get("instruction_zh") or "Improve adherence to style bible."
                        job.status_message = f"[{v_label}] 第 {r_num} 轮审稿 {rev.overall} 分低于 {threshold}，自动修改第 {r_num + 1} 轮…"
                        session.add(job)
                        session.commit()
                        edit_results = await gen_provider.edit(
                            image=ImageInput(path=resolve_stored_path(current_img.file_path), role="source"),
                            instruction=instr,
                            mask=None,
                            refs=refs[:3],
                            aspect_ratio=aspect_ratio,
                            tier=tier,
                        )
                        e0 = edit_results[0]
                        total_cost += e0.cost_usd
                        if e0.cost_usd > 0:
                            record_cost(session, job.id, gen_provider.name, e0.model, "edit", e0.cost_usd)
                        current_img = _save_image_bytes(
                            session,
                            job,
                            e0.image_bytes,
                            variant_label=f"{v_label} · 自动精修 R{r_num + 1}",
                            round_num=r_num + 1,
                            prompt_used=instr,
                            render_preset=render_preset,
                            parent_id=current_img.id,
                            meta={"auto_revised_from_review": rev.id, **(e0.meta or {})},
                        )
                        await ws_manager.broadcast("image_created", {"job_id": job.id, "image_id": current_img.id})

            if _is_job_cancelled(job_id):
                session.refresh(job)
                return job

            job.status = "succeeded"
            job.progress = 100
            job.cost_actual = round(total_cost, 4)
            job.status_message = "任务完成"
            job.updated_at = datetime.now(timezone.utc)
            session.add(job)
            session.commit()
            session.refresh(job)
            await ws_manager.broadcast("job_updated", {"job_id": job.id, "status": job.status, "progress": 100})
            return job

        except Exception as exc:
            job.status = "failed"
            job.error_message = str(exc)
            job.status_message = f"执行失败：{exc}"
            job.updated_at = datetime.now(timezone.utc)
            session.add(job)
            session.commit()
            session.refresh(job)
            await ws_manager.broadcast("job_updated", {"job_id": job.id, "status": "failed", "error": str(exc)})
            return job
