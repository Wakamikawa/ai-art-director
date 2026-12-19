from __future__ import annotations

import json
from typing import Any

from sqlmodel import Session, select

from app.models import Reference, Scene, Sketch, StyleBible
from app.pipeline.common import effective_ref_path, get_render_preset, render_prompt
from app.storage import resolve_stored_path

VARIANT_TEMPLATES: dict[str, list[dict[str, str]]] = {
    "lighting": [
        {"label": "阴雾逆光（基准）", "modifier": "Overcast misty daylight with strong volumetric backlighting breaking through canyon fog."},
        {"label": "深秋黄昏金光", "modifier": "Late autumn golden-hour sunset cutting obliquely through mist with warm amber rim lights and cool deep shadows."},
        {"label": "暴雨夜色灯火", "modifier": "Heavy stormy rain at twilight, wet reflective roofs and rocks, dramatic warm lantern and brazier focal points."},
        {"label": "薄雪寒晨清雾", "modifier": "Cold misty dawn with light frost and snow dusting eaves and boulders, crisp atmospheric perspective."},
    ],
    "camera": [
        {"label": "基准构图", "modifier": "Keep exact camera angle and framing from the primary sketch."},
        {"label": "宽银幕宏大远景", "modifier": "Pull back slightly for an epic cinematic establishing shot emphasizing vertical elevation scale."},
        {"label": "低角度仰视压迫感", "modifier": "Slightly lower camera elevation looking upward to accentuate vertical cliff and giant tree grandeur."},
        {"label": "中景细节聚焦", "modifier": "Push slightly closer toward the hero architectural gateway and bridge focal area."},
    ],
    "style_mix": [
        {"label": "写实厚涂（基准）", "modifier": "Full cinematic painterly realism matching the render references."},
        {"label": "强化笔触概念画感", "modifier": "Expressive bold concept-art brushwork with heightened graphic silhouette contrast."},
        {"label": "赛璐璐三阶对照", "modifier": "3-tone stylized cel-shaded interpretation with crisp stepped shadow planes while keeping exact layout."},
        {"label": "暗调电影压框", "modifier": "Moodier high-contrast chiaroscuro lighting with deep foreground framing."},
    ],
}


def assemble_brief(
    session: Session,
    scene: Scene,
    bible: StyleBible | None = None,
    sketch_ids: list[int] | None = None,
    render_preset_id: str | None = None,
    aspect_ratio: str | None = None,
    num_variants: int = 2,
    variant_dimension: str = "lighting",
    topdown_stage: str = "final_render",  # composition_draft (L2第一阶段) | final_render
) -> dict[str, Any]:
    """
    M3 任务单组装：
    将 Style Bible + 草图解析 + 场景内容注入 + 渲染预设 合并为结构化 brief.json，
    并显式构建每张参考图的“提取/禁止”职责清单。
    """
    bible_dict: dict[str, Any] = {}
    bible_version = 0
    if bible is None:
        bible = session.exec(
            select(StyleBible)
            .where(StyleBible.project_id == scene.project_id)
            .order_by(StyleBible.version.desc())
        ).first()
    if bible is not None:
        bible_version = bible.version
        try:
            bible_dict = json.loads(bible.content_json)
        except Exception:
            bible_dict = {}

    if not bible_dict:
        from app.pipeline.common import normalize_style_bible

        bible_dict = normalize_style_bible({}, version=0)

    preset_id = render_preset_id or scene.render_preset or bible_dict.get("render", {}).get("preset", "realistic_soft")
    preset = get_render_preset(preset_id)
    ratio = aspect_ratio or scene.aspect_ratio or "16:9"

    # 获取草图
    sketches: list[Sketch] = []
    if sketch_ids:
        for sid in sketch_ids:
            sk = session.get(Sketch, sid)
            if sk and sk.project_id == scene.project_id:
                sketches.append(sk)
    else:
        sketches = list(
            session.exec(
                select(Sketch)
                .where(Sketch.project_id == scene.project_id, Sketch.scene_id == scene.id)
                .order_by(Sketch.id)
            ).all()
        )
        if not sketches:
            sketches = list(
                session.exec(
                    select(Sketch)
                    .where(Sketch.project_id == scene.project_id)
                    .order_by(Sketch.id)
                ).all()
            )[:2]

    # 构建发送图像有序清单（草图优先，再按 Style Bible 精选参考每类 1~2 张）
    images_to_send: list[dict[str, Any]] = []
    projection_constraints: list[str] = []
    sketch_compositions: list[str] = []

    for sk in sketches[:2]:
        sk_analysis: dict[str, Any] = {}
        try:
            sk_analysis = json.loads(sk.analysis_json or "{}")
        except Exception:
            pass
        comp = sk_analysis.get("composition_zh", "")
        if comp:
            sketch_compositions.append(f"[{sk.filename} / {sk.sketch_type}] {comp}")
        if sk.sketch_type == "axonometric":
            projection_constraints.append(
                "强制等轴/轴测平行投影（Axonometric / Isometric projection），绝对禁止透视消失点（No vanishing points），所有平行建筑边线与山体阶梯严格保持平行。"
            )
        elif sk.sketch_type == "topdown" and topdown_stage == "composition_draft":
            projection_constraints.append(
                "L2 第一阶段：仅根据俯视关卡图与镜头方向输出干净的黑白线稿/灰度白模透视构图稿，确认空间布局与建筑高低关系，暂不上色渲染。"
            )

        images_to_send.append(
            {
                "kind": "sketch",
                "id": sk.id,
                "path": str(resolve_stored_path(sk.file_path)),
                "label": f"构图草图({sk.sketch_type}): {sk.filename}",
                "extract": "空间布局、地形高差、建筑体量位置与镜头透视/投影角度",
                "forbid": "直接保留草图色块、白盒灰模塑料感或文字标注",
                "note": f"类型={sk.sketch_type}",
            }
        )

    # 挑选代表性参考图
    picks = bible_dict.get("reference_picks") or {}
    all_refs = list(
        session.exec(
            select(Reference)
            .where(Reference.project_id == scene.project_id)
            .order_by(Reference.weight.desc(), Reference.sort_order, Reference.id)
        ).all()
    )
    ref_by_id = {r.id: r for r in all_refs if r.id is not None}

    role_rules = {
        "render": (
            "美术表现参考",
            "光影画法、色板色调、空气透视、雾气与材质笔触表现",
            "抄袭原图的无关构图、角色、底部版权黑条或文字Logo",
        ),
        "design": (
            "建筑设计参考",
            "建筑风格、屋檐木构形制、比例关系、夸张变形尺度与自然侵蚀语言",
            "照搬原图的水印、文字或拼图边框",
        ),
        "content": (
            "内容参考",
            "场景元素种类、植被/山石/水体自然分布形态与建筑功能氛围",
            "破坏草图既定的关卡布局",
        ),
        "supplement": (
            "补充参考",
            "用户指定的局部补充细节",
            "覆盖主风格规范",
        ),
    }

    for cat, limit in (("render", 2), ("design", 2), ("content", 1), ("supplement", 1)):
        chosen_refs: list[Reference] = []
        for rid in picks.get(cat, []):
            if rid in ref_by_id:
                chosen_refs.append(ref_by_id[rid])
        if not chosen_refs:
            chosen_refs = [r for r in all_refs if r.category == cat]
        for r in chosen_refs[:limit]:
            label_prefix, extract_rule, forbid_rule = role_rules[cat]
            images_to_send.append(
                {
                    "kind": "reference",
                    "category": cat,
                    "id": r.id,
                    "path": str(effective_ref_path(r)),
                    "label": f"{label_prefix}: {r.filename}",
                    "extract": extract_rule,
                    "forbid": forbid_rule + ("；忽略画面水印" if r.has_watermark else ""),
                    "note": r.note,
                }
            )

    # 建筑编号说明合并
    building_map: dict[str, str] = {}
    try:
        building_map.update(json.loads(scene.building_map_json or "{}"))
    except Exception:
        pass
    for sk in sketches:
        try:
            for k, v in json.loads(sk.building_map_json or "{}").items():
                building_map.setdefault(k, v)
        except Exception:
            pass
    building_map_text = "；".join(f"{k}={v}" for k, v in building_map.items())

    projection_text = " ".join(dict.fromkeys(projection_constraints))
    sketch_comp_text = "\n".join(sketch_compositions)

    # 生成变体列表
    pool = VARIANT_TEMPLATES.get(variant_dimension, VARIANT_TEMPLATES["lighting"])
    n_var = max(1, min(4, int(num_variants)))
    variants = []
    for i in range(n_var):
        tpl = pool[i % len(pool)]
        prompt_v = render_prompt(
            "build_brief.j2",
            preset=preset,
            bible=bible_dict,
            images_to_send=images_to_send,
            scene_prompt_zh=scene.prompt_zh,
            content_notes_zh=scene.content_notes_zh,
            building_map_text=building_map_text,
            sketch_composition=sketch_comp_text,
            projection_constraint=projection_text,
            variant_modifier=tpl["modifier"],
        )
        variants.append(
            {
                "index": i + 1,
                "label": tpl["label"],
                "modifier": tpl["modifier"],
                "prompt": prompt_v.strip(),
            }
        )

    negative_parts = [
        preset.get("negative_en", ""),
        bible_dict.get("prompt_fragments", {}).get("negative", ""),
        "watermark, logo, copyright footer bar, UI text",
    ]
    if any(sk.sketch_type == "axonometric" for sk in sketches):
        negative_parts.append("vanishing point perspective, fisheye lens, wide-angle perspective distortion")

    return {
        "style_bible_version": bible_version,
        "render_preset": preset_id,
        "aspect_ratio": ratio,
        "topdown_stage": topdown_stage,
        "primary_sketch_type": sketches[0].sketch_type if sketches else "perspective",
        "projection_constraint": projection_text,
        "prompt_final": variants[0]["prompt"] if variants else "",
        "negative": ", ".join(p for p in negative_parts if p),
        "images_to_send": images_to_send,
        "variants": variants,
    }
