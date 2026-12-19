from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from app.providers.base import ImageInput, ImageResult
from app.vision.preprocess import load_rgb_image


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"):
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _aspect_to_size(aspect_ratio: str, tier: str) -> tuple[int, int]:
    base = 768 if tier == "draft_1k" else 1024
    mapping = {
        "16:9": (base, int(base * 9 / 16)),
        "21:9": (base, int(base * 9 / 21)),
        "4:3": (base, int(base * 3 / 4)),
        "9:16": (int(base * 9 / 16), base),
        "1:1": (base, base),
    }
    return mapping.get(aspect_ratio, (1024, 576))


class MockVLMProvider:
    """离线测试与本地无 Key 演练用确定性 VLM Provider。"""

    name = "mock"

    def __init__(self, low_score_first_round: bool = False) -> None:
        self.low_score_first_round = low_score_first_round
        self._review_calls = 0

    async def analyze(
        self,
        images: list[ImageInput],
        prompt: str,
        schema: dict[str, Any] | None = None,
    ) -> dict[str, Any] | str:
        schema_title = (schema or {}).get("title", "")

        if schema_title == "SingleRefAnalysis":
            cat = images[0].role if images else "render"
            note = images[0].note if images else ""
            return {
                "category": cat,
                "summary_zh": f"Mock 解析({cat})：{note or '风格特征提取完成'}",
                "key_traits": [note] if note else ["写实厚涂氛围", "清晰空间层次"],
                "avoid_traits": ["版权黑边", "水印文字"],
            }

        if schema_title == "StyleBibleSynthesis":
            is_cel = ("赛璐璐" in prompt) or ("cel_" in prompt)
            preset = "cel_2tone" if is_cel else "realistic_soft"
            return {
                "summary_zh": (
                    "赛璐璐平涂东方聚落风格，二分硬阴影与清晰轮廓。"
                    if is_cel
                    else "冷青灰低饱和写实厚涂山地古建风格，雾气逆光强空气透视，建筑依崖垂直堆叠。"
                ),
                "design": {
                    "genre": "东方幻想" if is_cel else "战国黑暗奇幻",
                    "cultural_sources": ["江南水乡", "宋式民居"] if is_cel else ["战国日本寺社", "悬崖古木构"],
                    "proportion": {
                        "roof_to_height_ratio": 0.45 if is_cel else 0.36,
                        "building_chunkiness": "粗壮风格化" if is_cel else "写实厚重",
                        "notes": "屋檐比例饱满" if is_cel else "单体写实，依靠巨树与崖壁堆叠塑造奇观尺度",
                    },
                    "exaggeration_level": 3 if is_cel else 1,
                    "shape_language": ["圆润稳重"] if is_cel else ["陡峭垂直", "盘根缠绕", "悬挑古构"],
                    "silhouette_notes": "天际线层次分明，视觉焦点突出",
                    "must_have": ["坡屋顶木构", "石砌基座"],
                    "avoid": ["现代设施", "版权文字水印"],
                },
                "render": {
                    "preset": preset,
                    "shadow_edge": "hard" if is_cel else "soft",
                    "outline": "thin_dark" if is_cel else "none",
                    "light_temp": "暖光冷影" if is_cel else "冷天光雾气逆光配微弱琥珀火光",
                    "saturation": "中高" if is_cel else "低饱和为主，局部暖色点缀",
                    "value_range": "中明度透亮" if is_cel else "暗前景压框、亮雾气中景",
                    "material_approach": "简洁平涂色块" if is_cel else "湿岩、厚苔藓、风化深褐旧木厚涂质感",
                    "atmosphere": "清爽薄雾" if is_cel else "强烈空气透视与瀑布水雾体积光",
                    "must_have": ["清晰主体光影", "明确景深层次"],
                    "avoid": ["写实噪点"] if is_cel else ["黑描边漫画风", "塑料白盒感"],
                },
                "content": {
                    "elements": [
                        {"name": "山门/主建筑", "category": "建筑", "function": "视觉焦点与关卡节点", "priority": "high"},
                        {"name": "跨谷断桥/石桥", "category": "建筑", "function": "核心动线咽喉", "priority": "high"},
                        {"name": "悬崖植被与巨树", "category": "植被", "function": "生态剪影与钩索引导", "priority": "high"},
                    ],
                    "building_functions": ["山门", "古殿", "桥梁", "哨塔"],
                    "vegetation": {"species": ["古松", "苔藓", "高草潜行带"], "density": "中", "distribution": "沿崖壁与水岸分布"},
                    "rocks_terrain": "湿润分层绝壁与险峻谷底",
                    "water": {"forms": ["飞瀑", "浅滩溪流"], "notes": "带动水雾和倒影"},
                    "layout_patterns": ["强垂直多平台动线", "清晰视线引导至终局地标"],
                },
                "prompt_fragments": {
                    "en_positive": (
                        "stylized eastern village concept art, 2-tone cel shading, crisp hard shadows"
                        if is_cel
                        else "AAA dark feudal mountain temple concept art, cinematic painterly realism, misty cliffs, volumetric light"
                    ),
                    "zh_positive": (
                        "东方水乡赛璐璐二分平涂概念图"
                        if is_cel
                        else "类只狼战国山地古殿写实厚涂概念原画，冷青灰水雾逆光"
                    ),
                    "negative": "watermark, logo bar, modern objects, blurry artifacts",
                },
                "conflicts": [],
            }

        if schema_title == "SketchAnalysis":
            is_iso = ("axonometric" in prompt) or ("轴测" in prompt)
            return {
                "composition_zh": (
                    "等轴测无消失点投影构图，平行线严格保持平行，完整展现多平台地形与建筑布局关系。"
                    if is_iso
                    else "前景暗岩/浅滩压框，中景沿中轴道路与断桥逐级抬升，远景山巅主殿与巨树矗立于云雾逆光之中。"
                ),
                "foreground": "暗部岩石、潜行草丛或入口浅滩",
                "midground": "主要动线、桥梁、山门与建筑群落",
                "background": "高耸主地标与雾化层叠远山",
                "focal_point": "山巅核心古殿与巨树奇观",
                "camera_suggestion": "等轴 35° 正交俯视（无透视消失点）" if is_iso else "宽银幕 28~35mm 电影镜头，低仰角或 45° 鸟瞰",
            }

        if schema_title == "ReviewResult":
            self._review_calls += 1
            force_low = self.low_score_first_round or ("FORCE_LOW_SCORE_ROUND_1" in prompt and self._review_calls == 1)
            if force_low and self._review_calls == 1:
                return {
                    "scores": {
                        "proportion": 6.5,
                        "exaggeration": 7.0,
                        "render_style": 5.0,
                        "palette": 6.0,
                        "materials": 6.0,
                        "content_completeness": 7.0,
                        "layout_match": 6.5,
                        "projection": 7.0,
                        "artifacts": 6.5,
                    },
                    "overall": 6.2,
                    "issues": [
                        {
                            "dimension": "render_style",
                            "severity": "high",
                            "desc_zh": "中景建筑光影对比不足，质感偏白盒，需要强化参考图冷青灰雾气逆光与湿苔厚涂笔触。",
                            "region": [0.28, 0.22, 0.42, 0.46],
                        }
                    ],
                    "edit_plan": {
                        "mode": "instruct_edit",
                        "instruction_zh": "增强中景主建筑的湿润古木与青苔细节，拉强冷青灰水雾逆光体积光，压暗前景岩石轮廓。",
                        "instruction_en": "Enhance weathered dark timber and thick moss on midground architecture, strengthen volumetric cold blue-grey mist backlighting, darken foreground rock framing.",
                    },
                }
            return {
                "scores": {
                    "proportion": 8.5,
                    "exaggeration": 8.5,
                    "render_style": 8.6,
                    "palette": 8.8,
                    "materials": 8.4,
                    "content_completeness": 8.5,
                    "layout_match": 8.7,
                    "projection": 9.0,
                    "artifacts": 8.6,
                },
                "overall": 8.6,
                "issues": [
                    {
                        "dimension": "materials",
                        "severity": "low",
                        "desc_zh": "远景岩壁边缘可进一步虚化以突出空气透视。",
                        "region": [0.65, 0.12, 0.28, 0.30],
                    }
                ],
                "edit_plan": {
                    "mode": "instruct_edit",
                    "instruction_zh": "微调远景雾气浓度，强化主殿暖色灯火引导点。",
                    "instruction_en": "Soften distant cliff edges into atmospheric fog and slightly boost warm lantern glow at main hall.",
                },
            }

        if schema_title == "FeedbackToEdit":
            return {
                "mode": "instruct_edit",
                "instruction_zh": f"按主美反馈微调：{prompt[:160]}",
                "instruction_en": f"Apply art director revision while preserving overall composition and style: {prompt[:200]}",
            }

        return {"status": "ok", "echo": prompt[:120]}


class MockImageProvider:
    """离线模拟生图，生成带构图参考混合、色带与提示摘要的真实 PNG 文件。"""

    name = "mock"
    capabilities = {"multi_ref", "instruct_edit", "mask_edit", "max_refs:8"}

    def _render_mock_canvas(
        self,
        title: str,
        prompt: str,
        refs: list[ImageInput],
        aspect_ratio: str,
        tier: str,
        seed_idx: int,
    ) -> ImageResult:
        w, h = _aspect_to_size(aspect_ratio, tier)
        digest = hashlib.sha256(f"{prompt}:{seed_idx}".encode("utf-8")).digest()
        is_cel = ("cel_2tone" in prompt) or ("cel_3tone" in prompt) or ("赛璐璐" in prompt)

        bg_top = (68, 128, 178) if is_cel else (30, 44, 48)
        bg_bot = (224, 198, 148) if is_cel else (76, 98, 96)
        im = Image.new("RGB", (w, h), bg_top)
        draw = ImageDraw.Draw(im)

        # 简易渐变天空/雾气背景
        for y in range(h):
            t = y / max(1, h - 1)
            r = int(bg_top[0] * (1 - t) + bg_bot[0] * t)
            g = int(bg_top[1] * (1 - t) + bg_bot[1] * t)
            b = int(bg_top[2] * (1 - t) + bg_bot[2] * t)
            draw.line([(0, y), (w, y)], fill=(r, g, b))

        # 若传入了草图/底图参考，做半透明叠底以直观看出空间继承
        if refs:
            first_ref = next((r for r in refs if r.path.exists()), None)
            if first_ref:
                try:
                    ref_im = load_rgb_image(first_ref.path).resize((w, h), Image.Resampling.LANCZOS)
                    im = Image.blend(im, ref_im, alpha=0.45)
                    draw = ImageDraw.Draw(im)
                except Exception:
                    pass

        # 绘制远山剪影与中心视觉焦点建筑示意
        offset = (digest[0] % 40) - 20
        mtn_color = (56, 84, 96) if is_cel else (24, 34, 36)
        draw.polygon(
            [(0, h), (0, int(h * 0.62)), (int(w * 0.25) + offset, int(h * 0.38)), (int(w * 0.55), int(h * 0.55)),
             (int(w * 0.78) - offset, int(h * 0.28)), (w, int(h * 0.52)), (w, h)],
            fill=mtn_color,
        )
        # 暖光灯火焦点点缀
        fx, fy = int(w * 0.52) + offset, int(h * 0.44)
        draw.ellipse([fx - 18, fy - 18, fx + 18, fy + 18], fill=(240, 178, 92))
        draw.ellipse([fx - 8, fy - 8, fx + 8, fy + 8], fill=(255, 240, 200))

        # 顶部半透明标注条（表明为 Mock 模式预览）
        draw.rectangle([0, 0, w, 46], fill=(16, 20, 24))
        mode_tag = "赛璐璐预设" if is_cel else "写实厚涂预设"
        draw.text((16, 12), f"[MOCK 演示出图 · {mode_tag}] {title}  |  参考图 {len(refs)} 张", fill=(235, 240, 242), font=_font(18))

        buf = io.BytesIO()
        im.save(buf, format="PNG")
        return ImageResult(
            image_bytes=buf.getvalue(),
            mime_type="image/png",
            model="mock-image-v1",
            cost_usd=0.0,
            meta={"mock": True, "variant_index": seed_idx, "width": w, "height": h},
        )

    async def generate(
        self,
        prompt: str,
        refs: list[ImageInput],
        aspect_ratio: str = "16:9",
        tier: str = "standard_2k",
        n: int = 1,
    ) -> list[ImageResult]:
        return [
            self._render_mock_canvas(f"变体 #{i + 1}", prompt, refs, aspect_ratio, tier, i)
            for i in range(max(1, n))
        ]

    async def edit(
        self,
        image: ImageInput,
        instruction: str,
        mask: ImageInput | None = None,
        refs: list[ImageInput] | None = None,
        aspect_ratio: str = "16:9",
        tier: str = "standard_2k",
    ) -> list[ImageResult]:
        all_refs = [image] + (refs or [])
        tag = "遮罩局部重绘" if mask else "指令迭代修改"
        return [self._render_mock_canvas(f"{tag}: {instruction[:22]}", instruction, all_refs, aspect_ratio, tier, 99)]
