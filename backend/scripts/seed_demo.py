from __future__ import annotations

import asyncio
import io
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlmodel import select

from app.config import get_assets_dir, load_config
from app.db import get_session, init_db
from app.models import Job, Project, Reference, Scene, Sketch, StyleBible
from app.pipeline.analyze_sketch import analyze_sketch_item
from app.pipeline.brief import assemble_brief
from app.pipeline.common import effective_ref_path, load_sample_bibles, normalize_style_bible
from app.providers.mock import MockVLMProvider
from app.storage import ensure_project_dirs, make_thumbnail, sanitize_filename, sha256_bytes
from app.vision.generate_legend_assets import generate_all as generate_legend_assets
from app.vision.palette import extract_palette
from app.vision.preprocess import apply_crop, detect_collage_panels, detect_letterbox_bars, load_rgb_image

DEMO_REFS_DIR = Path(r"C:\Users\admin\.gemini\antigravity\brain\324b31b2-2a43-4767-a92f-45d868bc5223\demo_refs")
WHITEBOX_DIR = Path(r"C:\Users\admin\.gemini\antigravity\scratch\baisui-giant-tree-whitebox")


def _import_ref(session, project_id: int, category: str, src_path: Path, note: str = "", weight: int = 2, has_watermark: bool = False, auto_crop: bool = False) -> Reference:
    raw = src_path.read_bytes()
    digest = sha256_bytes(raw)
    existing = session.exec(select(Reference).where(Reference.project_id == project_id, Reference.sha256 == digest)).first()
    if existing:
        return existing
    dirs = ensure_project_dirs(project_id)
    dst = dirs[f"refs_{category}"] / f"{digest[:10]}_{sanitize_filename(src_path.name)}"
    dst.write_bytes(raw)
    thumb = dirs["refs_thumbs"] / f"{digest[:10]}_thumb.jpg"
    w, h = make_thumbnail(dst, thumb)
    suggested = detect_letterbox_bars(dst)
    panels = detect_collage_panels(dst)

    cropped_path = ""
    crop_box_json = ""
    if auto_crop and suggested:
        cdst = dirs["refs_cropped"] / f"{digest[:10]}_crop.png"
        info = apply_crop(dst, cdst, suggested)
        cropped_path = str(cdst)
        crop_box_json = json.dumps(info["crop_box"])
        make_thumbnail(cdst, thumb)

    ref = Reference(
        project_id=project_id,
        category=category,
        filename=src_path.name,
        file_path=str(dst),
        thumb_path=str(thumb),
        cropped_path=cropped_path,
        sha256=digest,
        width=w,
        height=h,
        note=note,
        weight=weight,
        crop_box_json=crop_box_json,
        suggested_crop_json=json.dumps(suggested) if suggested else "",
        collage_panels_json=json.dumps(panels),
        has_watermark=has_watermark,
    )
    session.add(ref)
    session.commit()
    session.refresh(ref)
    return ref


def _import_sketch(session, project_id: int, scene_id: int, src_path: Path, sketch_type: str, uses_color_legend: bool, building_map: dict[str, str]) -> Sketch:
    raw = src_path.read_bytes()
    digest = sha256_bytes(raw)
    existing = session.exec(select(Sketch).where(Sketch.project_id == project_id, Sketch.sha256 == digest)).first()
    if existing:
        return existing
    dirs = ensure_project_dirs(project_id)
    dst = dirs["sketches"] / f"{digest[:10]}_{sanitize_filename(src_path.name)}"
    dst.write_bytes(raw)
    thumb = dirs["sketches"] / f"{digest[:10]}_thumb.jpg"
    w, h = make_thumbnail(dst, thumb)
    sk = Sketch(
        project_id=project_id,
        scene_id=scene_id,
        filename=src_path.name,
        file_path=str(dst),
        thumb_path=str(thumb),
        sha256=digest,
        width=w,
        height=h,
        sketch_type=sketch_type,
        uses_color_legend=uses_color_legend,
        building_map_json=json.dumps(building_map, ensure_ascii=False),
    )
    session.add(sk)
    session.commit()
    session.refresh(sk)
    return sk


async def seed_all() -> dict[str, int]:
    init_db()
    load_config()
    generate_legend_assets(
        Path(r"C:\Users\admin\.gemini\antigravity\brain\324b31b2-2a43-4767-a92f-45d868bc5223\sketch_color_legend_example.svg")
    )
    vlm = MockVLMProvider()
    ids: dict[str, int] = {}

    with get_session() as session:
        # 1. 示例项目 1：色块关卡约定演示
        p_legend = session.exec(select(Project).where(Project.name == "色块关卡约定演示 · 江南祠堂水乡")).first()
        if not p_legend:
            p_legend = Project(
                name="色块关卡约定演示 · 江南祠堂水乡",
                description="展示 §6.2 手绘色块地图自动识别（6栋建筑+跨河桥+密林+水体+视觉焦点+镜头）与赛璐璐二分平涂预设。",
            )
            session.add(p_legend)
            session.commit()
            session.refresh(p_legend)
            ensure_project_dirs(p_legend.id or 0)

            cel_preset = load_sample_bibles()[0]["bible"]
            sb_cel = StyleBible(
                project_id=p_legend.id or 0,
                version=1,
                summary_zh=cel_preset["summary_zh"],
                content_json=json.dumps(normalize_style_bible(cel_preset, 1), ensure_ascii=False),
                created_by="preset",
            )
            session.add(sb_cel)
            sc_cel = Scene(
                project_id=p_legend.id or 0,
                name="水乡祠堂俯视转透视",
                prompt_zh="依据色块地图从东南侧 45° 鸟瞰向西北主祠堂望去，赛璐璐二分平涂暖光冷影，河上石拱桥串联民居与茶铺。",
                content_notes_zh="沿河带状聚落，背山面水，竹林成片，湖边小亭与石拱桥清晰可读。",
                building_map_json=json.dumps(
                    {"1": "主祠堂（视觉焦点）", "2": "沿河民居", "3": "临路茶铺", "4": "渡口仓库", "5": "湖边凉亭"},
                    ensure_ascii=False,
                ),
                render_preset="cel_2tone",
                aspect_ratio="16:9",
            )
            session.add(sc_cel)
            session.commit()
            session.refresh(sc_cel)

            demo_map = get_assets_dir() / "legend" / "demo_topdown_map.png"
            sk_map = _import_sketch(
                session,
                p_legend.id or 0,
                sc_cel.id or 0,
                demo_map,
                sketch_type="topdown",
                uses_color_legend=True,
                building_map={"1": "主祠堂", "2": "民居", "3": "茶铺", "4": "渡口仓库", "5": "湖边亭"},
            )
            await analyze_sketch_item(session, sk_map, vlm=vlm)
            p_legend.cover_image_path = sk_map.overlay_path or sk_map.thumb_path
            session.add(p_legend)
            session.commit()
        ids["legend_project_id"] = p_legend.id or 0

        # 2. 用户真实 Demo 项目：白髓古木云崖 · 类只狼关卡
        p_sekiro = session.exec(select(Project).where(Project.name == "白髓古木云崖 · 类只狼关卡")).first()
        if not p_sekiro:
            p_sekiro = Project(
                name="白髓古木云崖 · 类只狼关卡",
                description="《对马岛之魂》冷青灰水雾厚涂表现 × 巨树依崖木构寺社设计 × 既有 56m 断桥朝圣白盒关卡设定。",
            )
            session.add(p_sekiro)
            session.commit()
            session.refresh(p_sekiro)
            ensure_project_dirs(p_sekiro.id or 0)

        pid = p_sekiro.id or 0
        ids["sekiro_project_id"] = pid

        # 导入 4 张美术表现参考（自动裁除底部黑边版权栏）
        render_notes = {
            "render_01.jpg": "只学冷青灰雨夜雾气色调、暗前景压框与潮湿岩壁笔触，不要复制海边船与人物",
            "render_02.jpg": "只学湿润峭壁、飞瀑水雾强逆光体积光与远景空气透视，权重高",
            "render_03.jpg": "只学峡谷栈道明暗层次与深幽青苔石质厚涂表现",
            "render_04.jpg": "只学阴天漫射光、湿木茅草青苔细节与低饱和中的暖橙点缀比例",
        }
        render_refs: list[Reference] = []
        for idx, (fname, note) in enumerate(render_notes.items()):
            src = DEMO_REFS_DIR / fname
            if src.exists():
                r = _import_ref(session, pid, "render", src, note=note, weight=3 if idx in (1, 3) else 2, auto_crop=True)
                render_refs.append(r)

        # 导入设计参考并自动拆出上下两张独立设计图（远景巨树整体 + 近景木构檐角）
        design_refs: list[Reference] = []
        d_src = DEMO_REFS_DIR / "design_01.jpg"
        if d_src.exists():
            d_main = _import_ref(
                session,
                pid,
                "design",
                d_src,
                note="核心设计参考：写实日式寺社多层叠檐深褐木构+石基座+平顶巨树盘根包裹，忽略画面文字水印",
                weight=3,
                has_watermark=True,
                auto_crop=False,
            )
            design_refs.append(d_main)
            panels = detect_collage_panels(d_main.file_path)
            if len(panels) >= 2:
                im = load_rgb_image(d_main.file_path)
                sub_notes = [
                    "拆分远景：巨树平顶伞盖与建筑依附岩体垂直堆叠的宏大比例关系（忽略水印）",
                    "拆分近景：深褐风化木构、歇山顶唐破风、青苔瓦片与注连绳门楣细节（忽略水印）",
                ]
                for i, (x, y, w, h) in enumerate(panels[:2]):
                    sub = im.crop((x, y, x + w, y + h))
                    buf = io.BytesIO()
                    sub.save(buf, format="PNG")
                    sub_path = ensure_project_dirs(pid)["refs_design"] / f"design_01_split_{i + 1}.png"
                    sub_path.write_bytes(buf.getvalue())
                    r_sub = _import_ref(session, pid, "design", sub_path, note=sub_notes[i], weight=3, has_watermark=True)
                    design_refs.append(r_sub)

        # 用程序 KMeans 从裁剪后的 4 张 render 图提取真实 HEX 色板
        palette = extract_palette([effective_ref_path(r) for r in render_refs], k=6)
        role_labels = [
            "湿润暗岩与前景压框基底",
            "冷青灰峭壁与山雾中景",
            "深幽阴影与湿木/暗苔",
            "中灰石质与空气透视过渡",
            "水雾散射与云海冷亮部",
            "瀑布飞沫逆光高光区",
        ]
        for i, item in enumerate(palette):
            if i < len(role_labels):
                item["role"] = role_labels[i]

        # 写入校准后的项目 Style Bible v1
        existing_bible = session.exec(select(StyleBible).where(StyleBible.project_id == pid)).first()
        if not existing_bible:
            bible_content = normalize_style_bible(
                {
                    "summary_zh": "《对马岛之魂》低饱和冷青灰写实厚涂水雾氛围 × 日式古木苔瓦寺社与平顶巨树盘根垂直堆叠 × 类只狼 56m 断桥朝圣立体关卡。",
                    "design": {
                        "genre": "战国东方黑暗奇幻（类只狼）",
                        "cultural_sources": ["战国日本山地寺社", "悬崖栈道城郭", "巨树自然侵蚀奇观"],
                        "proportion": {
                            "roof_to_height_ratio": 0.36,
                            "building_chunkiness": "写实厚重",
                            "notes": "单体建筑严格写实比例（变形等级 1/5），宏大夸张体现在 84m 平顶巨树伞盖、56m 三平台峭壁垂直堆叠与建筑悬挑关系。",
                        },
                        "exaggeration_level": 1,
                        "shape_language": ["垂直陡峭", "盘根绞杀", "多层叠檐", "残破悬挑"],
                        "silhouette_notes": "山巅平顶巨树伞盖与多层歇山顶构成清晰天际线地标（Weenie），跨谷断桥剪影极具辨识度。",
                        "must_have": ["深褐风化古木构", "覆苔青灰瓦顶", "石砌高基座", "注连绳与苔藓石灯笼", "树根藤蔓穿插"],
                        "avoid": ["夸张Q版变形", "高饱和大红朱漆", "水印与版权黑条", "现代工业元素"],
                    },
                    "render": {
                        "preset": "realistic_soft",
                        "shadow_edge": "soft",
                        "outline": "none",
                        "palette": palette,
                        "light_temp": "冷青灰阴天漫射与水雾强逆光体积光，配局部微弱琥珀石灯笼/火盆暖光寻路引导",
                        "saturation": "低饱和冷色调为主（70%冷青灰雾岩 + 20%风化暗木青苔瓦 + 10%白髓奇观与微弱暖琥珀灯火）",
                        "value_range": "前景暗岩压框、中景雾气逆光提亮主体、远景高雾度剪影分层",
                        "material_approach": "写实厚涂 Matte Painting：湿滑页岩、厚苔藓、腐朽暗木、翻涌瀑布水雾，细节聚焦中景",
                        "atmosphere": "浓厚山谷水雾与强空气透视，远景峭壁大幅雾化",
                        "must_have": ["水雾体积光", "前景暗部压框", "清晰动线明度引导"],
                        "avoid": ["赛璐璐黑描边", "塑料3D白盒块面", "高饱和艳丽红叶泛滥"],
                    },
                    "content": {
                        "elements": [
                            {"name": "山巅多层暗木主殿与 84m 白髓平顶巨树", "category": "建筑/地标", "function": "56m 终局核心地标", "priority": "high"},
                            {"name": "跨谷 6m 残破石拱断桥", "category": "建筑/动线", "function": "中轴断裂咽喉与双线绕行核心", "priority": "high"},
                            {"name": "山腰接引殿与中轴山门", "category": "建筑", "function": "共线中轴仪式节点", "priority": "high"},
                            {"name": "西峡坠珠藤气根钩索点 / 东崖悬空断栈道与火油亭", "category": "玩法结构", "function": "双线绕越与单向平推木桥捷径机关", "priority": "high"},
                            {"name": "白骨古墓坪银苇潜行区 / 12m 绝壁白岩抓手", "category": "生态/玩法", "function": "类只狼潜行与攀岩纵深", "priority": "medium"},
                        ],
                        "building_functions": ["山麓浅滩关门与肋骨拱门", "白骨古墓坪中轴山门", "跨谷断桥与火油罐亭台", "山腰接引殿", "山巅多层古殿"],
                        "vegetation": {"species": ["平顶巨伞盖神木", "绞杀盘根与坠珠藤", "悬崖古松", "厚苔藓", "银苇高草潜行带"], "density": "中", "distribution": "巨树扎根山巅主殿，苔藓与古松沿湿岩缝分布，银苇丛生于墓坪空地"},
                        "rocks_terrain": "湿润分层玄武/页岩垂直双峰峭壁与深渊裂谷（0m→28m→56m三平台）",
                        "water": {"forms": ["沉骨瀑渊飞瀑", "裂谷雾气深潭", "山麓浅滩"], "notes": "瀑布扬起强烈水雾形成逆光层"},
                        "layout_patterns": ["Plane_mid→山门→跨谷断桥→接引殿→山巅主殿与巨树严格共线中轴", "屋顶可行走+钩索点+潜行草带清晰可读"],
                    },
                    "prompt_fragments": {
                        "en_positive": "AAA Sekiro and Ghost of Tsushima inspired feudal dark fantasy mountain temple environment concept art, cinematic painterly matte painting, misty basalt twin-peak gorge, broken stone arch bridge across foggy chasm, weathered dark timber multi-tiered shrine wrapped by colossal flat-canopy ancient sacred tree roots on cliff summit, cold blue-grey overcast volumetric mist backlighting, wet mossy rocks, subtle warm amber stone lantern path guidance, epic vertical level scale, no outlines",
                        "zh_positive": "类只狼与对马岛之魂风格山地古刹概念原画，冷青灰水雾厚涂写实光影，双峰裂谷残破石拱断桥、悬空栈道与钩索垂藤、山腰接引殿与山巅多层暗木苔瓦主殿，巨大平顶神木盘根缠绕穿顶而出，微弱暖琥珀灯笼寻路引导",
                        "negative": "watermark, text, logo footer bar, bright saturated red torii, clean untextured 3D whitebox geometry, cartoon proportions, anime outlines, modern structures",
                    },
                    "reference_picks": {
                        "design": [r.id for r in design_refs[:2] if r.id],
                        "render": [r.id for r in render_refs[:2] if r.id],
                        "content": [],
                    },
                },
                version=1,
                palette=palette,
            )
            dirs = ensure_project_dirs(pid)
            (dirs["bible"] / "style_bible.v1.json").write_text(
                json.dumps(bible_content, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            session.add(
                StyleBible(
                    project_id=pid,
                    version=1,
                    summary_zh=bible_content["summary_zh"],
                    content_json=json.dumps(bible_content, ensure_ascii=False),
                    created_by="agent",
                )
            )
            session.commit()

        # 创建两个代表性场景并导入 4 张白盒草图
        building_map = {
            "1": "山麓浅滩古驿坪与暗木关门（0m）",
            "2": "沉骨瀑渊与 12m 绝壁白岩抓手攀岩墙（11.5m→28m）",
            "3": "白骨古墓坪（银苇潜行）与中轴山门（28m→33.5m）",
            "4": "跨谷 6m 残破石拱断桥 + 西峡垂珠藤钩索 + 东崖悬空断栈道与火油亭（36m）",
            "5": "山腰接引殿（42m）",
            "6": "山巅多层暗木苔瓦主殿（56m）与穿顶 84m 白髓平顶巨伞神木",
        }
        content_inject = (
            "类只狼垂直山地朝圣关卡（0m→28m→56m→84m 共线中轴）："
            "右下为 28m 白骨古墓坪（开阔碑林与银苇潜行区）及中轴山门；"
            "山门正北衔接跨越深渊裂谷的残破石拱断桥（中段崩塌 6m 天堑）；"
            "断桥西侧悬崖垂挂绞杀盘根与坠珠藤作为双连钩索摆荡路线，东侧峭壁贴建断裂悬空木栈道通往火油罐亭台（可触发单向平推木桥捷径）；"
            "过桥拾级而上为 42m 山腰接引殿，顶端 56m 矗立多层深褐暗木苔瓦主殿，一株 84m 巨大平顶伞盖苍白盘根神木穿透主殿冲入云雾。"
            "屋顶可行走，沿路点缀微弱暖琥珀石灯笼作零 UI 寻路引导。"
        )

        sc1 = session.exec(select(Scene).where(Scene.project_id == pid, Scene.name == "双峰断桥与山巅巨树古殿 · 45°鸟瞰")).first()
        if not sc1:
            sc1 = Scene(
                project_id=pid,
                name="双峰断桥与山巅巨树古殿 · 45°鸟瞰",
                prompt_zh="严格沿用白盒 q05b 45° 鸟瞰构图与共线中轴：右下古墓坪山门→跨谷 6m 断桥（左侧气根钩索、右侧崖壁断栈道与火油亭）→山腰接引殿→山巅多层暗木苔瓦主殿与巨大平顶神木，冷青灰瀑布水雾逆光写实厚涂。",
                content_notes_zh=content_inject,
                building_map_json=json.dumps(building_map, ensure_ascii=False),
                render_preset="realistic_soft",
                aspect_ratio="16:9",
            )
            session.add(sc1)
            session.commit()
            session.refresh(sc1)

        sc2 = session.exec(select(Scene).where(Scene.project_id == pid, Scene.name == "跨山断桥仰望巨树殿 · 玩家视角")).first()
        if not sc2:
            sc2 = Scene(
                project_id=pid,
                name="跨山断桥仰望巨树殿 · 玩家视角",
                prompt_zh="严格沿用白盒 q05a 玩家仰视角：前景立于残破青苔石拱断桥南端，正对 6m 雾气深渊与对岸山腰接引殿，左侧苍白悬根垂藤提示钩索点，右侧崖壁火油亭微光，上方 56m 多层古殿与 84m 平顶巨树耸入云端逆光。",
                content_notes_zh=content_inject,
                building_map_json=json.dumps(building_map, ensure_ascii=False),
                render_preset="realistic_soft",
                aspect_ratio="16:9",
            )
            session.add(sc2)
            session.commit()
            session.refresh(sc2)

        ids["scene1_id"] = sc1.id or 0
        ids["scene2_id"] = sc2.id or 0

        # 导入 4 张白盒底图/视角图
        wb_imports = [
            (sc1.id or 0, WHITEBOX_DIR / "concept_art_baisui" / "白盒机位底图" / "q05b_山巅巨树古殿与双峰断桥_鸟瞰图.png", "birdseye"),
            (sc1.id or 0, WHITEBOX_DIR / "wb_shots" / "03_俯视共线平面与两山裂谷.png", "topdown"),
            (sc1.id or 0, WHITEBOX_DIR / "wb_shots" / "01_全关轴测_总览.png", "axonometric"),
            (sc2.id or 0, WHITEBOX_DIR / "concept_art_baisui" / "白盒机位底图" / "q05a_跨山断桥与山巅巨树殿_玩家视角.png", "perspective"),
        ]
        for sc_id, path, stype in wb_imports:
            if path.exists():
                sk = _import_sketch(session, pid, sc_id, path, sketch_type=stype, uses_color_legend=False, building_map=building_map)
                if not sk.analysis_json:
                    await analyze_sketch_item(session, sk, vlm=vlm, scene_notes=content_inject)

        # 为两个场景各预建一条待办任务（供步骤 6 真实 Agent 模式出图回填）
        existing_jobs = session.exec(select(Job).where(Job.project_id == pid)).all()
        if not existing_jobs:
            b1 = assemble_brief(session, sc1, render_preset_id="realistic_soft", aspect_ratio="16:9", num_variants=1)
            j1 = Job(
                project_id=pid,
                scene_id=sc1.id,
                job_type="generate",
                engine_mode="agent",
                provider="agent",
                model="image-generator (Nano Banana)",
                tier="agent_zero_api",
                style_bible_version=1,
                brief_json=json.dumps(b1, ensure_ascii=False),
                status="awaiting_agent",
                progress=10,
                status_message="等待 Agent 执行：双峰断桥与山巅巨树古殿 · 45°鸟瞰（写实厚涂）",
            )
            b2 = assemble_brief(session, sc2, render_preset_id="realistic_soft", aspect_ratio="16:9", num_variants=2, variant_dimension="style_mix")
            j2 = Job(
                project_id=pid,
                scene_id=sc2.id,
                job_type="generate",
                engine_mode="agent",
                provider="agent",
                model="image-generator (Nano Banana)",
                tier="agent_zero_api",
                style_bible_version=1,
                brief_json=json.dumps(b2, ensure_ascii=False),
                status="awaiting_agent",
                progress=10,
                status_message="等待 Agent 执行：跨山断桥仰望巨树殿（写实厚涂 + 赛璐璐三阶对照）",
            )
            session.add(j1)
            session.add(j2)
            session.commit()
            session.refresh(j1)
            session.refresh(j2)
            ids["job1_id"] = j1.id or 0
            ids["job2_id"] = j2.id or 0
        else:
            ids["job1_id"] = existing_jobs[0].id or 0
            ids["job2_id"] = existing_jobs[-1].id or 0

    return ids


if __name__ == "__main__":
    res = asyncio.run(seed_all())
    print("SEED_RESULT:", json.dumps(res, ensure_ascii=False))
