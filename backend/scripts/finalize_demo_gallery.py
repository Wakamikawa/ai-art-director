from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import mcp_stdio
from app.db import get_session, init_db
from app.models import ImageRecord, Project
from app.pipeline.postprocess import export_concept_package

BRAIN_DIR = Path(r"C:\Users\admin\.gemini\antigravity\brain\324b31b2-2a43-4767-a92f-45d868bc5223")

IMG_AERIAL = BRAIN_DIR / "sekiro_mountain_temple_aerial_concept_v2_1797618854454.jpg"
IMG_POV_REAL = BRAIN_DIR / "sekiro_white_marrow_tree_bridge_pov_v2_1797618867263.jpg"
IMG_POV_CEL = BRAIN_DIR / "cel_3tone_giant_tree_temple_final_1797618890576.jpg"


def main() -> None:
    init_db()
    with get_session() as s:
        existing = s.query(ImageRecord).filter(ImageRecord.project_id == 2).all()
        if existing:
            print(f"项目 2 已有 {len(existing)} 张概念图，跳过重复入库。")
            return

    # 1. Job #1：45° 鸟瞰写实厚涂版
    sub1 = mcp_stdio.submit_generated_image(
        job_id=1,
        image_path=str(IMG_AERIAL),
        variant_label="双峰断桥与山巅巨树古殿 · 45°鸟瞰（写实厚涂）",
        round_num=1,
        prompt_used="45°鸟瞰严格锁死白盒 q05b 共线中轴，融合对马岛冷青灰水雾体积光厚涂表现与日式暗木苔瓦巨树寺社设计，忽略水印与版权黑条。",
        render_preset="realistic_soft",
    )
    img1_id = sub1["image_id"]
    rev1 = {
        "scores": {
            "proportion": 9.2,
            "exaggeration": 9.0,
            "render_style": 9.4,
            "palette": 9.5,
            "materials": 9.3,
            "content_completeness": 8.5,
            "layout_match": 8.8,
            "projection": 9.3,
            "artifacts": 9.5,
        },
        "overall": 9.2,
        "issues": [
            {
                "dimension": "content_completeness",
                "severity": "medium",
                "desc_zh": "原白盒中 42m 山腰接引殿与 56m 山巅主殿呈明显前后二级台阶分离，本图中两殿前庭略微合并为连体台基群。",
                "region": [0.46, 0.36, 0.17, 0.22],
            },
            {
                "dimension": "layout_match",
                "severity": "low",
                "desc_zh": "西侧峭壁垂挂的苍白盘根略贴近崖壁，后续若局部重绘可适当向外悬挑，提升只狼式钩索摆荡可读性。",
                "region": [0.24, 0.44, 0.18, 0.28],
            },
        ],
        "edit_plan": {
            "mode": "masked_edit",
            "instruction_zh": "可微调断桥北端至主殿间的石阶留白以拉开接引殿与主殿层次，并将西崖盘根向外悬挑增强钩索提示。",
            "instruction_en": "Slightly separate the lower reception gate from the upper summit sanctuary with longer stone steps and extend pale gnarled roots further outward on the left cliff for clearer grapple readability.",
        },
    }
    mcp_stdio.save_review(img1_id, json.dumps(rev1, ensure_ascii=False), model_used="Antigravity 主美 Agent")
    mcp_stdio.update_job_status(1, "succeeded", "Agent 套餐出图与 9 维主美审稿完成（9.2 分）", 100)

    # 2. Job #2 变体 1：玩家仰视角写实厚涂版
    sub2 = mcp_stdio.submit_generated_image(
        job_id=2,
        image_path=str(IMG_POV_REAL),
        variant_label="跨山断桥仰望巨树殿 · 写实厚涂版",
        round_num=1,
        prompt_used="低角度玩家仰视角严格锁死白盒 q05a：前景残破断桥、左壁三块攀爬踏石与双根缠绳苍白钩索根、中景注连绳接引门楼与暖琥珀灯笼、右侧火油亭、山巅多层古殿与平顶巨树。",
        render_preset="realistic_soft",
    )
    img2_id = sub2["image_id"]
    rev2 = {
        "scores": {
            "proportion": 9.3,
            "exaggeration": 9.1,
            "render_style": 9.5,
            "palette": 9.4,
            "materials": 9.5,
            "content_completeness": 9.2,
            "layout_match": 8.9,
            "projection": 9.2,
            "artifacts": 9.6,
        },
        "overall": 9.3,
        "issues": [
            {
                "dimension": "layout_match",
                "severity": "low",
                "desc_zh": "上层多层主殿紧贴在接引门楼正后上方，略微压缩了白盒中 42m 接引殿到 56m 山巅主殿之间的纵向进深。",
                "region": [0.36, 0.18, 0.28, 0.30],
            }
        ],
        "edit_plan": {
            "mode": "instruct_edit",
            "instruction_zh": "保持前景断桥、攀爬踏石、双钩索根与门楼完全不变，在门楼与上层主殿间增加一层薄雾留白以拉开纵深。",
            "instruction_en": "Add a subtle band of pale mountain mist between the midground reception hall roof and the upper summit sanctuary to accentuate vertical depth while keeping all foreground gameplay landmarks unchanged.",
        },
    }
    mcp_stdio.save_review(img2_id, json.dumps(rev2, ensure_ascii=False), model_used="Antigravity 主美 Agent")

    # 3. Job #2 变体 2：玩家仰视角赛璐璐三阶平涂对照版
    sub3 = mcp_stdio.submit_generated_image(
        job_id=2,
        image_path=str(IMG_POV_CEL),
        variant_label="跨山断桥仰望巨树殿 · 赛璐璐三阶平涂对照版",
        round_num=1,
        prompt_used="同一 q05a 玩家仰视构图切换 cel_3tone 赛璐璐三阶平涂预设：清晰亮/中/暗三阶硬边阴影与细彩描边，验证双风格预设可控性。",
        render_preset="cel_3tone",
    )
    img3_id = sub3["image_id"]
    rev3 = {
        "scores": {
            "proportion": 8.8,
            "exaggeration": 9.0,
            "render_style": 9.4,
            "palette": 8.0,
            "materials": 8.9,
            "content_completeness": 8.3,
            "layout_match": 9.2,
            "projection": 9.3,
            "artifacts": 9.5,
        },
        "overall": 8.9,
        "issues": [
            {
                "dimension": "palette",
                "severity": "medium",
                "desc_zh": "天空采用偏清亮的白日青蓝晴云，相较项目冷灰阴郁雾气色板偏明亮，若追求暗黑氛围可压暗天光云层。",
                "region": [0.02, 0.02, 0.96, 0.42],
            },
            {
                "dimension": "content_completeness",
                "severity": "medium",
                "desc_zh": "山巅巨树下的多层暗木主殿被简化为高石台与小神龛，后续可补回多层歇山顶飞檐剪影。",
                "region": [0.36, 0.22, 0.26, 0.18],
            },
        ],
        "edit_plan": {
            "mode": "instruct_edit",
            "instruction_zh": "保持赛璐璐三阶硬边平涂质感与所有前景构图，将天空压暗为冷青灰阴云并在石台上补全多层飞檐古殿。",
            "instruction_en": "Keep crisp 3-tone cel-shaded style and exact foreground layout, shift the sky to overcast slate-blue mist clouds, and restore multi-tiered dark timber temple eaves beneath the giant pale tree.",
        },
    }
    mcp_stdio.save_review(img3_id, json.dumps(rev3, ensure_ascii=False), model_used="Antigravity 主美 Agent")
    mcp_stdio.update_job_status(2, "succeeded", "Agent 套餐双风格对照出图与 9 维主美审稿完成（9.3 / 8.9 分）", 100)

    # 设置精选收藏、评分、项目封面并导出设计说明.md
    exports = []
    with get_session() as s:
        im1 = s.get(ImageRecord, img1_id)
        im2 = s.get(ImageRecord, img2_id)
        im3 = s.get(ImageRecord, img3_id)
        if im1:
            im1.selected = True
            im1.rating = 5
            s.add(im1)
            p2 = s.get(Project, 2)
            if p2:
                p2.cover_image_path = im1.thumb_path
                s.add(p2)
        if im2:
            im2.selected = True
            im2.rating = 5
            s.add(im2)
        if im3:
            im3.rating = 4
            s.add(im3)
        s.commit()

        for im in (im1, im2, im3):
            if im:
                exports.append(export_concept_package(s, im))

    print("FINALIZE_OK", json.dumps({"image_ids": [img1_id, img2_id, img3_id], "exports": exports}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
