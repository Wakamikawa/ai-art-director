from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlmodel import Session, select

from app.models import ImageRecord, Job, Project, Reference, Review, Scene, StyleBible
from app.storage import ensure_project_dirs, resolve_stored_path


def export_concept_package(session: Session, image_record: ImageRecord) -> dict[str, Any]:
    """
    M6 后期导出：
    导出高清原图 PNG 与配套 `设计说明.md`（风格要点、色板、元素清单、所用参考、提示词、审稿与版本链）。
    """
    dirs = ensure_project_dirs(image_record.project_id)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    export_dir = dirs["exports"] / f"concept_img{image_record.id}_{ts}"
    export_dir.mkdir(parents=True, exist_ok=True)

    src_img = resolve_stored_path(image_record.file_path)
    out_png = export_dir / f"concept_{image_record.id}.png"
    if src_img.exists():
        shutil.copy2(src_img, out_png)

    proj = session.get(Project, image_record.project_id)
    scene = session.get(Scene, image_record.scene_id) if image_record.scene_id else None
    job = session.get(Job, image_record.job_id)
    bible = session.exec(
        select(StyleBible)
        .where(StyleBible.project_id == image_record.project_id)
        .order_by(StyleBible.version.desc())
    ).first()
    reviews = session.exec(
        select(Review).where(Review.image_id == image_record.id).order_by(Review.id.desc())
    ).all()
    refs = session.exec(
        select(Reference).where(Reference.project_id == image_record.project_id)
    ).all()

    # 追溯版本链
    chain: list[ImageRecord] = []
    cur: ImageRecord | None = image_record
    visited: set[int] = set()
    while cur and cur.id and cur.id not in visited:
        visited.add(cur.id)
        chain.append(cur)
        cur = session.get(ImageRecord, cur.parent_id) if cur.parent_id else None
    chain.reverse()

    bible_data = json.loads(bible.content_json) if (bible and bible.content_json) else {}
    palette = (bible_data.get("render") or {}).get("palette") or []
    elements = (bible_data.get("content") or {}).get("elements") or []

    md_lines = [
        f"# 场景概念图设计说明 · {proj.name if proj else '未命名项目'}",
        "",
        f"- **导出时间**：{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- **场景名称**：{scene.name if scene else '未命名场景'}",
        f"- **变体 / 轮次**：{image_record.variant_label}（第 {image_record.round_num} 轮）",
        f"- **渲染预设**：`{image_record.render_preset}` | 分辨率：`{image_record.width}×{image_record.height}`",
        f"- **概念图文件**：`{out_png.name}`",
        "",
        "## 1. 风格规范要点（Style Bible）",
        "",
        f"> {bible_data.get('summary_zh', '无')}",
        "",
        "### 主色板（HEX）",
        "| 色值 | 占比 | 角色说明 |",
        "|---|---|---|",
    ]
    for c in palette:
        md_lines.append(f"| `{c.get('hex', '')}` | {round(float(c.get('ratio', 0)) * 100, 1)}% | {c.get('role', '')} |")

    md_lines.extend(
        [
            "",
            "## 2. 场景内容与元素清单",
            "",
            f"**场景需求**：{scene.prompt_zh if scene else '无'}",
            "",
            "| 元素 | 类别 | 功能/用途 | 优先级 |",
            "|---|---|---|---|",
        ]
    )
    for el in elements:
        md_lines.append(
            f"| {el.get('name', '')} | {el.get('category', '')} | {el.get('function', '')} | {el.get('priority', '')} |"
        )

    md_lines.extend(["", "## 3. 所用参考来源（个人学习归档）", ""])
    for r in refs:
        md_lines.append(f"- `[{r.category}]` {r.filename}（权重 {r.weight}）{(' · 备注：' + r.note) if r.note else ''}")

    md_lines.extend(["", "## 4. 审稿评分记录", ""])
    if reviews:
        rev0 = reviews[0]
        scores = json.loads(rev0.scores_json or "{}")
        issues = json.loads(rev0.issues_json or "[]")
        md_lines.append(f"- **综合评分**：**{rev0.overall} / 10**（审稿者：{rev0.reviewer} / {rev0.model_used}）")
        md_lines.append("- **分项评分**：" + " / ".join(f"{k}: {v}" for k, v in scores.items()))
        if issues:
            md_lines.append("- **审稿指出问题**：")
            for iss in issues:
                md_lines.append(f"  - `[{iss.get('severity')}]` {iss.get('dimension')}: {iss.get('desc_zh')}")
    else:
        md_lines.append("- 暂无审稿记录")

    md_lines.extend(["", "## 5. 版本演化链", ""])
    for node in chain:
        md_lines.append(f"- Image #{node.id} · Round {node.round_num} · {node.variant_label}")

    md_lines.extend(
        [
            "",
            "## 6. 生成提示词快照",
            "",
            "```text",
            image_record.prompt_used or (job.brief_json if job else ""),
            "```",
            "",
        ]
    )

    out_md = export_dir / "设计说明.md"
    out_md.write_text("\n".join(md_lines), encoding="utf-8")

    return {
        "export_dir": str(export_dir),
        "image_path": str(out_png),
        "design_doc_path": str(out_md),
    }
