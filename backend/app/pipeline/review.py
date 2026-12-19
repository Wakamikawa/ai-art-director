from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlmodel import Session, select

from app.config import AppConfig
from app.cost import VLM_CALL_ESTIMATE_USD, record_cost
from app.models import ImageRecord, Job, Review, Scene, StyleBible
from app.pipeline.common import get_render_preset, render_prompt
from app.providers.base import ImageInput, VLMProvider
from app.storage import resolve_stored_path

REQUIRED_SCORE_KEYS = (
    "proportion",
    "exaggeration",
    "render_style",
    "palette",
    "materials",
    "content_completeness",
    "layout_match",
    "projection",
    "artifacts",
)


def normalize_review_payload(raw: dict[str, Any]) -> dict[str, Any]:
    scores_in = raw.get("scores") or {}
    scores: dict[str, float] = {}
    for k in REQUIRED_SCORE_KEYS:
        val = scores_in.get(k, 7.5)
        try:
            f = float(val)
        except Exception:
            f = 7.5
        scores[k] = round(max(0.0, min(10.0, f)), 1)

    overall_raw = raw.get("overall")
    try:
        overall = round(max(0.0, min(10.0, float(overall_raw))), 1)
    except Exception:
        overall = round(sum(scores.values()) / len(scores), 1)

    issues_clean = []
    for item in raw.get("issues") or []:
        if not isinstance(item, dict):
            continue
        reg = item.get("region")
        if not (isinstance(reg, list) and len(reg) == 4):
            reg = [0.1, 0.1, 0.8, 0.8]
        else:
            reg = [round(max(0.0, min(1.0, float(x))), 3) for x in reg]
        issues_clean.append(
            {
                "dimension": str(item.get("dimension") or "render_style"),
                "severity": str(item.get("severity") or "medium"),
                "desc_zh": str(item.get("desc_zh") or ""),
                "region": reg,
            }
        )

    ep = raw.get("edit_plan") or {}
    edit_plan = {
        "mode": str(ep.get("mode") or "instruct_edit"),
        "instruction_zh": str(ep.get("instruction_zh") or ""),
        "instruction_en": str(ep.get("instruction_en") or ""),
    }
    return {
        "scores": scores,
        "overall": overall,
        "issues": issues_clean,
        "edit_plan": edit_plan,
    }


async def review_generated_image(
    session: Session,
    image_record: ImageRecord,
    cfg: AppConfig,
    vlm: VLMProvider,
    reviewer_tag: str = "ai",
    extra_test_hint: str = "",
) -> Review:
    """M5 审稿：调用 VLM 按 9 维标准对照 Style Bible 与草图评分并存库。"""
    bible = session.exec(
        select(StyleBible)
        .where(StyleBible.project_id == image_record.project_id)
        .order_by(StyleBible.version.desc())
    ).first()
    bible_json = bible.content_json if bible else "{}"

    scene = session.get(Scene, image_record.scene_id) if image_record.scene_id else None
    job = session.get(Job, image_record.job_id)
    brief: dict[str, Any] = {}
    if job and job.brief_json:
        try:
            brief = json.loads(job.brief_json)
        except Exception:
            brief = {}

    sketch_type = brief.get("primary_sketch_type", "perspective")
    preset = get_render_preset(image_record.render_preset or "realistic_soft")

    prompt = render_prompt(
        "review_image.j2",
        bible_json=bible_json,
        preset=preset,
        sketch_type=sketch_type,
        scene_prompt_zh=scene.prompt_zh if scene else "",
        extra_test_hint=extra_test_hint,
    )

    inputs = [ImageInput(path=resolve_stored_path(image_record.file_path), role="generated", label="待审概念图")]
    for item in brief.get("images_to_send", []):
        if item.get("kind") == "sketch" and item.get("path") and resolve_stored_path(item["path"]).exists():
            inputs.append(ImageInput(path=resolve_stored_path(item["path"]), role="sketch", label=item.get("label", "草图")))
            break

    raw = await vlm.analyze(images=inputs, prompt=prompt, schema={"title": "ReviewResult"})
    if not isinstance(raw, dict):
        raw = {}
    normalized = normalize_review_payload(raw)

    rev = Review(
        image_id=image_record.id or 0,
        reviewer=reviewer_tag,
        model_used=getattr(vlm, "name", "unknown"),
        overall=normalized["overall"],
        scores_json=json.dumps(normalized["scores"], ensure_ascii=False),
        issues_json=json.dumps(normalized["issues"], ensure_ascii=False),
        edit_plan_json=json.dumps(normalized["edit_plan"], ensure_ascii=False),
        comment_zh=normalized["edit_plan"].get("instruction_zh", ""),
    )
    session.add(rev)
    session.commit()
    session.refresh(rev)

    if reviewer_tag == "ai" and getattr(vlm, "name", "") in ("gemini", "openai"):
        est = VLM_CALL_ESTIMATE_USD.get(vlm.name, 0.008)
        record_cost(session, image_record.job_id, vlm.name, getattr(cfg.models, f"{vlm.name}_vlm", vlm.name), "review", est)

    return rev
