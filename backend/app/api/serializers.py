from __future__ import annotations

import json
from typing import Any

from app.models import ImageRecord, Job, Project, Reference, Review, Scene, Sketch, StyleBible
from app.storage import rel_data_url


def _loads(val: str, default: Any) -> Any:
    if not val:
        return default
    try:
        return json.loads(val)
    except Exception:
        return default


def serialize_project(p: Project, stats: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "id": p.id,
        "name": p.name,
        "description": p.description,
        "cover_url": rel_data_url(p.cover_image_path),
        "archived": p.archived,
        "created_at": p.created_at.isoformat(),
        "updated_at": p.updated_at.isoformat(),
        **(stats or {}),
    }


def serialize_ref(r: Reference) -> dict[str, Any]:
    return {
        "id": r.id,
        "project_id": r.project_id,
        "category": r.category,
        "filename": r.filename,
        "file_url": rel_data_url(r.cropped_path or r.file_path),
        "original_url": rel_data_url(r.file_path),
        "thumb_url": rel_data_url(r.thumb_path or r.file_path),
        "sha256": r.sha256,
        "width": r.width,
        "height": r.height,
        "note": r.note,
        "weight": r.weight,
        "tags": _loads(r.tags_json, []),
        "crop_box": _loads(r.crop_box_json, None),
        "suggested_crop": _loads(r.suggested_crop_json, None),
        "collage_panels": _loads(r.collage_panels_json, []),
        "has_watermark": r.has_watermark,
        "sort_order": r.sort_order,
        "analysis": _loads(r.analysis_json, None),
        "created_at": r.created_at.isoformat(),
    }


def serialize_sketch(s: Sketch) -> dict[str, Any]:
    return {
        "id": s.id,
        "project_id": s.project_id,
        "scene_id": s.scene_id,
        "filename": s.filename,
        "file_url": rel_data_url(s.file_path),
        "thumb_url": rel_data_url(s.thumb_path or s.file_path),
        "overlay_url": rel_data_url(s.overlay_path),
        "lineart_url": rel_data_url(s.lineart_path),
        "width": s.width,
        "height": s.height,
        "sketch_type": s.sketch_type,
        "uses_color_legend": s.uses_color_legend,
        "building_map": _loads(s.building_map_json, {}),
        "camera": _loads(s.camera_json, {}),
        "analysis": _loads(s.analysis_json, None),
        "created_at": s.created_at.isoformat(),
    }


def serialize_bible(b: StyleBible) -> dict[str, Any]:
    return {
        "id": b.id,
        "project_id": b.project_id,
        "version": b.version,
        "summary_zh": b.summary_zh,
        "content": _loads(b.content_json, {}),
        "conflicts": _loads(b.conflicts_json, []),
        "created_by": b.created_by,
        "created_at": b.created_at.isoformat(),
    }


def serialize_scene(s: Scene) -> dict[str, Any]:
    return {
        "id": s.id,
        "project_id": s.project_id,
        "name": s.name,
        "prompt_zh": s.prompt_zh,
        "content_notes_zh": s.content_notes_zh,
        "building_map": _loads(s.building_map_json, {}),
        "render_preset": s.render_preset,
        "aspect_ratio": s.aspect_ratio,
        "created_at": s.created_at.isoformat(),
        "updated_at": s.updated_at.isoformat(),
    }


def serialize_job(j: Job) -> dict[str, Any]:
    return {
        "id": j.id,
        "project_id": j.project_id,
        "scene_id": j.scene_id,
        "job_type": j.job_type,
        "engine_mode": j.engine_mode,
        "provider": j.provider,
        "model": j.model,
        "tier": j.tier,
        "style_bible_version": j.style_bible_version,
        "brief": _loads(j.brief_json, {}),
        "params": _loads(j.params_json, {}),
        "status": j.status,
        "progress": j.progress,
        "status_message": j.status_message,
        "error_message": j.error_message,
        "cost_estimate": j.cost_estimate,
        "cost_actual": j.cost_actual,
        "created_at": j.created_at.isoformat(),
        "updated_at": j.updated_at.isoformat(),
    }


def serialize_review(r: Review) -> dict[str, Any]:
    return {
        "id": r.id,
        "image_id": r.image_id,
        "reviewer": r.reviewer,
        "model_used": r.model_used,
        "overall": r.overall,
        "scores": _loads(r.scores_json, {}),
        "issues": _loads(r.issues_json, []),
        "edit_plan": _loads(r.edit_plan_json, {}),
        "comment_zh": r.comment_zh,
        "created_at": r.created_at.isoformat(),
    }


def serialize_image(im: ImageRecord, reviews: list[Review] | None = None) -> dict[str, Any]:
    return {
        "id": im.id,
        "project_id": im.project_id,
        "scene_id": im.scene_id,
        "job_id": im.job_id,
        "parent_id": im.parent_id,
        "file_url": rel_data_url(im.file_path),
        "thumb_url": rel_data_url(im.thumb_path or im.file_path),
        "width": im.width,
        "height": im.height,
        "variant_label": im.variant_label,
        "round_num": im.round_num,
        "prompt_used": im.prompt_used,
        "render_preset": im.render_preset,
        "selected": im.selected,
        "rating": im.rating,
        "meta": _loads(im.meta_json, {}),
        "reviews": [serialize_review(r) for r in (reviews or [])],
        "created_at": im.created_at.isoformat(),
    }
