from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader

from app.config import get_assets_dir, get_prompts_dir
from app.storage import resolve_stored_path


def render_prompt(template_name: str, **kwargs: Any) -> str:
    env = Environment(
        loader=FileSystemLoader(str(get_prompts_dir())),
        autoescape=False,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    return env.get_template(template_name).render(**kwargs)


@lru_cache(maxsize=4)
def load_render_presets() -> dict[str, dict[str, Any]]:
    path = get_assets_dir() / "presets" / "render_presets.json"
    return json.loads(path.read_text(encoding="utf-8"))


def get_render_preset(preset_id: str) -> dict[str, Any]:
    presets = load_render_presets()
    return presets.get(preset_id, presets["realistic_soft"])


def load_sample_bibles() -> list[dict[str, Any]]:
    path = get_assets_dir() / "presets" / "sample_bibles.json"
    return json.loads(path.read_text(encoding="utf-8"))


def effective_ref_path(ref) -> Path:
    if ref.cropped_path:
        cp = resolve_stored_path(ref.cropped_path)
        if cp.exists():
            return cp
    return resolve_stored_path(ref.file_path)


def normalize_style_bible(raw: dict[str, Any], version: int, palette: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """确保 Style Bible 符合 §5 完整 Schema，缺失字段补默认值。"""
    design = raw.get("design") or {}
    prop = design.get("proportion") or {}
    render = raw.get("render") or {}
    content = raw.get("content") or {}
    veg = content.get("vegetation") or {}
    water = content.get("water") or {}
    pf = raw.get("prompt_fragments") or {}
    picks = raw.get("reference_picks") or {}

    final_palette = palette if palette else (render.get("palette") or [])

    return {
        "version": version,
        "summary_zh": raw.get("summary_zh") or "未填写风格总纲",
        "design": {
            "genre": design.get("genre") or "东方幻想",
            "cultural_sources": list(design.get("cultural_sources") or []),
            "proportion": {
                "roof_to_height_ratio": float(prop.get("roof_to_height_ratio", 0.38)),
                "building_chunkiness": prop.get("building_chunkiness") or "写实适中",
                "notes": prop.get("notes") or "",
            },
            "exaggeration_level": int(max(0, min(5, int(design.get("exaggeration_level", 1))))),
            "shape_language": list(design.get("shape_language") or []),
            "silhouette_notes": design.get("silhouette_notes") or "",
            "must_have": list(design.get("must_have") or []),
            "avoid": list(design.get("avoid") or []),
        },
        "render": {
            "preset": render.get("preset") or "realistic_soft",
            "shadow_edge": render.get("shadow_edge") or "soft",
            "outline": render.get("outline") or "none",
            "palette": final_palette,
            "light_temp": render.get("light_temp") or "自然冷暖对比",
            "saturation": render.get("saturation") or "中低",
            "value_range": render.get("value_range") or "暗前景压框、中景主体清晰",
            "material_approach": render.get("material_approach") or "写实厚涂质感",
            "atmosphere": render.get("atmosphere") or "明显空气透视",
            "must_have": list(render.get("must_have") or []),
            "avoid": list(render.get("avoid") or []),
        },
        "content": {
            "elements": list(content.get("elements") or []),
            "building_functions": list(content.get("building_functions") or []),
            "vegetation": {
                "species": list(veg.get("species") or []),
                "density": veg.get("density") or "中",
                "distribution": veg.get("distribution") or "",
            },
            "rocks_terrain": content.get("rocks_terrain") or "",
            "water": {
                "forms": list(water.get("forms") or []),
                "notes": water.get("notes") or "",
            },
            "layout_patterns": list(content.get("layout_patterns") or []),
        },
        "prompt_fragments": {
            "en_positive": pf.get("en_positive") or "",
            "zh_positive": pf.get("zh_positive") or "",
            "negative": pf.get("negative") or "watermark, copyright bar, logo, blurry, deformed",
        },
        "reference_picks": {
            "design": list(picks.get("design") or []),
            "render": list(picks.get("render") or []),
            "content": list(picks.get("content") or []),
        },
        "user_overrides": dict(raw.get("user_overrides") or {}),
    }
