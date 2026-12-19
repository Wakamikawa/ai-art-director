from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlmodel import Session

from app.models import Sketch
from app.pipeline.common import render_prompt
from app.providers.base import ImageInput, VLMProvider
from app.storage import ensure_project_dirs, resolve_stored_path
from app.vision.color_legend import analyze_color_legend
from app.vision.lineart import extract_lineart


async def analyze_sketch_item(
    session: Session,
    sketch: Sketch,
    vlm: VLMProvider | None = None,
    scene_notes: str = "",
) -> dict[str, Any]:
    """
    M2 草图解析：
    - 生成线稿预览图；
    - 若使用色块约定（或 topdown），运行 HSV 颜色语义识别并导出叠加预览图；
    - 调用 VLM 生成空间构图与镜头描述（对 axonometric 强制注入无消失点约束）。
    """
    dirs = ensure_project_dirs(sketch.project_id)
    src = resolve_stored_path(sketch.file_path)
    stem = src.stem

    # 1. 线稿提取
    lineart_out = dirs["sketches"] / f"{stem}_lineart.png"
    extract_lineart(src, lineart_out)
    sketch.lineart_path = str(lineart_out)

    # 2. 色块识别
    building_map: dict[str, str] = {}
    try:
        building_map = json.loads(sketch.building_map_json or "{}")
    except Exception:
        building_map = {}

    legend_result: dict[str, Any] | None = None
    if sketch.uses_color_legend:
        overlay_out = dirs["sketches"] / f"{stem}_legend_overlay.png"
        legend_result = analyze_color_legend(src, overlay_out_path=overlay_out, building_map=building_map)
        sketch.overlay_path = str(overlay_out)
        if not sketch.camera_json or sketch.camera_json == "{}":
            sketch.camera_json = json.dumps(legend_result.get("camera", {}), ensure_ascii=False)

    # 3. VLM 空间构图分析
    vlm_analysis: dict[str, Any] = {}
    if vlm is not None:
        prompt = render_prompt(
            "analyze_sketch.j2",
            sketch_type=sketch.sketch_type,
            uses_color_legend=sketch.uses_color_legend,
            building_map_json=json.dumps(building_map, ensure_ascii=False),
            color_legend_json=json.dumps(legend_result or {}, ensure_ascii=False),
            scene_notes=scene_notes,
        )
        res = await vlm.analyze(
            images=[ImageInput(path=src, role="sketch", label=sketch.filename, note=sketch.sketch_type)],
            prompt=prompt,
            schema={"title": "SketchAnalysis"},
        )
        if isinstance(res, dict):
            vlm_analysis = res

    if sketch.sketch_type == "axonometric":
        iso_rule = "严格保持等轴/轴测平行投影，无透视消失点，平行线保持平行。"
        comp = vlm_analysis.get("composition_zh", "")
        if "轴测" not in comp:
            vlm_analysis["composition_zh"] = f"{iso_rule} {comp}".strip()
        vlm_analysis["projection_constraint"] = (
            "Strict isometric / axonometric parallel projection, orthographic camera, NO vanishing point perspective distortion, parallel edges stay strictly parallel."
        )
    elif sketch.sketch_type == "topdown":
        vlm_analysis["recommended_workflow"] = "L2_two_stage_composition_first"

    combined = {
        "sketch_type": sketch.sketch_type,
        "uses_color_legend": sketch.uses_color_legend,
        "building_map": building_map,
        "color_legend": legend_result,
        "camera": json.loads(sketch.camera_json or "{}") if sketch.camera_json else (legend_result or {}).get("camera", {}),
        "composition_zh": vlm_analysis.get("composition_zh")
        or (legend_result.get("summary_zh") if legend_result else "按草图透视与空间结构构建完整场景。"),
        "foreground": vlm_analysis.get("foreground", ""),
        "midground": vlm_analysis.get("midground", ""),
        "background": vlm_analysis.get("background", ""),
        "focal_point": vlm_analysis.get("focal_point", ""),
        "camera_suggestion": vlm_analysis.get("camera_suggestion", ""),
        "projection_constraint": vlm_analysis.get("projection_constraint", ""),
    }

    sketch.analysis_json = json.dumps(combined, ensure_ascii=False)
    session.add(sketch)
    session.commit()
    session.refresh(sketch)
    return combined
