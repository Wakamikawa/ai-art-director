from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from typing import Any

from sqlmodel import Session, select

from app.config import AppConfig
from app.models import Project, Reference, StyleBible
from app.pipeline.common import effective_ref_path, normalize_style_bible, render_prompt
from app.providers.base import ImageInput, VLMProvider
from app.storage import ensure_project_dirs
from app.vision.palette import extract_palette

CATEGORY_LABELS = {
    "design": "设计参考（建筑比例/夸张变形/造型语言）",
    "render": "美术表现参考（光影画法/色调/材质氛围）",
    "content": "内容参考（元素清单/功能/自然分布）",
    "supplement": "补充参考",
}


def _ref_cache_key(ref: Reference) -> str:
    raw = f"{ref.sha256}|{ref.category}|{ref.note}|{ref.crop_box_json}|{ref.has_watermark}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


async def analyze_project_references(
    session: Session,
    project: Project,
    cfg: AppConfig,
    vlm: VLMProvider,
    created_by: str = "ai",
) -> StyleBible:
    """
    M1 参考解析全流程：
    1. 单图解析（命中 SHA256+备注缓存跳过重算，支持并行）；
    2. 程序 KMeans 从 render 参考提取真实 HEX 色板；
    3. 汇总生成严格合规的 Style Bible + 冲突项；
    4. 按权重每类精选 1~3 张代表图写入 reference_picks；
    5. 落盘 style_bible.v{n}.json 并写入 SQLite。
    """
    assert project.id is not None
    refs = session.exec(
        select(Reference)
        .where(Reference.project_id == project.id)
        .order_by(Reference.category, Reference.sort_order, Reference.id)
    ).all()

    async def _analyze_one(ref: Reference) -> dict[str, Any]:
        ck = _ref_cache_key(ref)
        if ref.analysis_json and ref.analysis_cache_key == ck:
            try:
                return json.loads(ref.analysis_json)
            except Exception:
                pass
        img_path = effective_ref_path(ref)
        prompt = render_prompt(
            "analyze_single_ref.j2",
            category=ref.category,
            category_label=CATEGORY_LABELS.get(ref.category, ref.category),
            note=ref.note,
            has_watermark=ref.has_watermark,
        )
        res = await vlm.analyze(
            images=[ImageInput(path=img_path, role=ref.category, label=ref.filename, note=ref.note)],
            prompt=prompt,
            schema={"title": "SingleRefAnalysis"},
        )
        if not isinstance(res, dict):
            res = {"category": ref.category, "summary_zh": str(res), "key_traits": [], "avoid_traits": []}
        ref.analysis_json = json.dumps(res, ensure_ascii=False)
        ref.analysis_cache_key = ck
        session.add(ref)
        return res

    # 并行解析全部参考图
    analyses: list[dict[str, Any]] = []
    if refs:
        results = await asyncio.gather(*[_analyze_one(r) for r in refs])
        for ref, res in zip(refs, results):
            analyses.append(
                {
                    "ref_id": ref.id,
                    "filename": ref.filename,
                    "category": ref.category,
                    "weight": ref.weight,
                    "note": ref.note,
                    "analysis": res,
                }
            )
        session.commit()

    # 程序 KMeans 提取 render 类参考图主色板（若无 render 则回退所有参考图）
    render_paths = [effective_ref_path(r) for r in refs if r.category == "render"]
    if not render_paths:
        render_paths = [effective_ref_path(r) for r in refs]
    palette = extract_palette(render_paths, k=6) if render_paths else []

    # 汇总生成 Style Bible
    synth_prompt = render_prompt(
        "synthesize_bible.j2",
        project_name=project.name,
        project_description=project.description,
        single_analyses_json=json.dumps(analyses, ensure_ascii=False, indent=2),
        palette_json=json.dumps(palette, ensure_ascii=False, indent=2),
    )
    # 选取代表图传给汇总 VLM（每类按权重前 2 张）
    picks: dict[str, list[int]] = {"design": [], "render": [], "content": []}
    synth_images: list[ImageInput] = []
    for cat in ("design", "render", "content"):
        cat_refs = sorted(
            [r for r in refs if r.category == cat],
            key=lambda x: (-x.weight, x.sort_order, x.id or 0),
        )
        chosen = cat_refs[:3]
        picks[cat] = [r.id for r in chosen if r.id is not None]
        for r in chosen[:2]:
            synth_images.append(
                ImageInput(path=effective_ref_path(r), role=cat, label=r.filename, note=r.note)
            )

    raw_bible = await vlm.analyze(
        images=synth_images,
        prompt=synth_prompt,
        schema={"title": "StyleBibleSynthesis"},
    )
    if not isinstance(raw_bible, dict):
        raw_bible = {"summary_zh": str(raw_bible)}

    # 合并 VLM 对色板 role 的语义标注（但强制锁定程序 KMeans 提取的真实 HEX 与比例）
    vlm_palette = ((raw_bible.get("render") or {}).get("palette")) or []
    merged_palette = []
    for i, item in enumerate(palette):
        role = item["role"]
        if i < len(vlm_palette) and isinstance(vlm_palette[i], dict) and vlm_palette[i].get("role"):
            role = str(vlm_palette[i]["role"])
        merged_palette.append({"hex": item["hex"], "role": role, "ratio": item["ratio"]})

    # 版本号 +1
    existing_latest = session.exec(
        select(StyleBible)
        .where(StyleBible.project_id == project.id)
        .order_by(StyleBible.version.desc())
    ).first()
    next_version = (existing_latest.version + 1) if existing_latest else 1

    raw_bible["reference_picks"] = picks
    normalized = normalize_style_bible(raw_bible, version=next_version, palette=merged_palette or None)
    conflicts = raw_bible.get("conflicts") or []

    # 落盘版本化 JSON
    dirs = ensure_project_dirs(project.id)
    bible_file = dirs["bible"] / f"style_bible.v{next_version}.json"
    bible_file.write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")

    sb = StyleBible(
        project_id=project.id,
        version=next_version,
        summary_zh=normalized["summary_zh"],
        content_json=json.dumps(normalized, ensure_ascii=False),
        conflicts_json=json.dumps(conflicts, ensure_ascii=False),
        created_by=created_by,
    )
    session.add(sb)
    session.commit()
    session.refresh(sb)
    return sb
