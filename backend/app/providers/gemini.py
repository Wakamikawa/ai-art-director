from __future__ import annotations

import asyncio
import io
import json
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from app.config import AppConfig, get_effective_proxy, get_secret_key
from app.cost import TIER_UNIT_PRICE_USD
from app.providers.base import ImageInput, ImageResult, build_httpx_async_client, build_httpx_sync_kwargs
from app.vision.preprocess import load_rgb_image


def _make_genai_client(cfg: AppConfig):
    from google import genai
    from google.genai import types

    api_key = get_secret_key("gemini_api_key")
    if not api_key:
        raise RuntimeError("尚未配置 Gemini API Key，请在设置页填入或切换到 Agent/Mock 模式。")

    proxy = get_effective_proxy(cfg)
    http_opts = None
    if proxy:
        sync_kw = build_httpx_sync_kwargs(proxy_url=proxy, timeout=120.0)
        http_opts = types.HttpOptions(client_args=sync_kw, async_client_args=sync_kw)
    return genai.Client(api_key=api_key, http_options=http_opts)


def _strip_json_fences(text: str) -> str:
    s = text.strip()
    if s.startswith("```"):
        lines = s.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        s = "\n".join(lines).strip()
    return s


def _overlay_mask_for_gemini(base_path: Path, mask_path: Path) -> Image.Image:
    """
    Gemini 图像编辑无独立 alpha mask 参数时，采用半透明洋红遮罩高亮叠加图 + 显式文字指令兜底。
    """
    base = load_rgb_image(base_path).convert("RGBA")
    mask = Image.open(mask_path).convert("RGBA").resize(base.size, Image.Resampling.NEAREST)
    # 约定前端导出的遮罩中 alpha == 0 或白色区域表示待重绘区；统一支持“alpha < 128”的 OpenAI 规范遮罩
    alpha_band = mask.getchannel("A")
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    paint = Image.new("RGBA", base.size, (255, 0, 180, 120))
    # alpha < 128 区域贴洋红高亮
    inv_mask = alpha_band.point(lambda a: 255 if a < 128 else 0)
    overlay.paste(paint, (0, 0), inv_mask)
    return Image.alpha_composite(base, overlay).convert("RGB")


class GeminiVLMProvider:
    name = "gemini"

    def __init__(self, cfg: AppConfig) -> None:
        self.cfg = cfg

    async def analyze(
        self,
        images: list[ImageInput],
        prompt: str,
        schema: dict[str, Any] | None = None,
    ) -> dict[str, Any] | str:
        from google.genai import types

        client = _make_genai_client(self.cfg)
        contents: list[Any] = []
        for idx, img in enumerate(images, start=1):
            if img.path.exists():
                contents.append(f"[参考图 {idx} | 类别={img.role} | 备注={img.note or '无'}]")
                contents.append(load_rgb_image(img.path))
        contents.append(prompt)

        cfg_kwargs: dict[str, Any] = {"temperature": 0.3}
        if schema is not None:
            cfg_kwargs["response_mime_type"] = "application/json"

        models_to_try = [self.cfg.models.gemini_vlm] + [
            m for m in self.cfg.models.gemini_vlm_fallbacks if m != self.cfg.models.gemini_vlm
        ]

        last_err: Exception | None = None
        for model_id in models_to_try:
            for attempt in range(2):
                try:
                    def _call():
                        return client.models.generate_content(
                            model=model_id,
                            contents=contents,
                            config=types.GenerateContentConfig(**cfg_kwargs),
                        )

                    resp = await asyncio.to_thread(_call)
                    text = resp.text or ""
                    if schema is not None:
                        return json.loads(_strip_json_fences(text))
                    return text
                except Exception as exc:
                    last_err = exc
                    if attempt == 0 and schema is not None:
                        contents.append("请严格输出合法的 JSON 对象，不要包含额外解释文字。")
                    else:
                        break
        raise RuntimeError(f"Gemini VLM 调用失败：{last_err}")


class GeminiImageProvider:
    name = "gemini"
    capabilities = {"multi_ref", "instruct_edit", "mask_edit_overlay", "max_refs:10"}

    def __init__(self, cfg: AppConfig) -> None:
        self.cfg = cfg

    def _pick_model(self, tier: str) -> list[str]:
        if tier == "draft_1k":
            primary = self.cfg.models.gemini_image_draft
        elif tier == "final_4k":
            primary = self.cfg.models.gemini_image_final
        else:
            primary = self.cfg.models.gemini_image_standard
        fallbacks = [m for m in self.cfg.models.gemini_image_fallbacks if m != primary]
        return [primary] + fallbacks

    @staticmethod
    def _tier_to_size(tier: str) -> str:
        return {"draft_1k": "1K", "standard_2k": "2K", "final_4k": "4K"}.get(tier, "2K")

    async def generate(
        self,
        prompt: str,
        refs: list[ImageInput],
        aspect_ratio: str = "16:9",
        tier: str = "standard_2k",
        n: int = 1,
    ) -> list[ImageResult]:
        from google.genai import types

        client = _make_genai_client(self.cfg)
        models = self._pick_model(tier)
        img_size = self._tier_to_size(tier)
        unit_cost = TIER_UNIT_PRICE_USD.get(tier, 0.134)

        results: list[ImageResult] = []
        for idx in range(max(1, n)):
            contents: list[Any] = []
            for r_i, ref in enumerate(refs[:10], start=1):
                if ref.path.exists():
                    contents.append(f"Reference Image {r_i} ({ref.label or ref.role}): {ref.note}")
                    contents.append(load_rgb_image(ref.path))
            contents.append(prompt)

            last_err: Exception | None = None
            generated: ImageResult | None = None
            for model_id in models:
                try:
                    def _call():
                        return client.models.generate_content(
                            model=model_id,
                            contents=contents,
                            config=types.GenerateContentConfig(
                                response_modalities=["IMAGE", "TEXT"],
                                image_config=types.ImageConfig(
                                    aspect_ratio=aspect_ratio,
                                    image_size=img_size,
                                ),
                            ),
                        )

                    resp = await asyncio.to_thread(_call)
                    for cand in getattr(resp, "candidates", []) or []:
                        for part in getattr(cand.content, "parts", []) or []:
                            inline = getattr(part, "inline_data", None)
                            if inline and getattr(inline, "data", None):
                                generated = ImageResult(
                                    image_bytes=bytes(inline.data),
                                    mime_type=getattr(inline, "mime_type", "image/png") or "image/png",
                                    model=model_id,
                                    cost_usd=unit_cost,
                                    meta={"aspect_ratio": aspect_ratio, "tier": tier, "variant_index": idx},
                                )
                                break
                        if generated:
                            break
                    if generated:
                        break
                except Exception as exc:
                    last_err = exc
            if not generated:
                raise RuntimeError(f"Gemini 图像生成失败（第 {idx + 1} 变体）：{last_err}")
            results.append(generated)
        return results

    async def edit(
        self,
        image: ImageInput,
        instruction: str,
        mask: ImageInput | None = None,
        refs: list[ImageInput] | None = None,
        aspect_ratio: str = "16:9",
        tier: str = "standard_2k",
    ) -> list[ImageResult]:
        from google.genai import types

        client = _make_genai_client(self.cfg)
        models = self._pick_model(tier)
        img_size = self._tier_to_size(tier)
        unit_cost = TIER_UNIT_PRICE_USD.get(tier, 0.134)

        contents: list[Any] = [
            "Original image to edit:",
            load_rgb_image(image.path),
        ]
        edit_prompt = instruction
        if mask and mask.path.exists():
            contents.append("Highlighted magenta edit mask (modify ONLY inside the magenta-tinted region, keep all outside areas strictly unchanged, remove all magenta tint in output):")
            contents.append(_overlay_mask_for_gemini(image.path, mask.path))
            edit_prompt = (
                "Edit ONLY the area highlighted in magenta in the second image while preserving everything else from the first image seamlessly, without leaving any magenta tint. "
                + instruction
            )
        for ref in (refs or [])[:4]:
            if ref.path.exists():
                contents.append(f"Additional reference ({ref.role}): {ref.note}")
                contents.append(load_rgb_image(ref.path))
        contents.append(edit_prompt)

        last_err: Exception | None = None
        for model_id in models:
            try:
                def _call():
                    return client.models.generate_content(
                        model=model_id,
                        contents=contents,
                        config=types.GenerateContentConfig(
                            response_modalities=["IMAGE", "TEXT"],
                            image_config=types.ImageConfig(aspect_ratio=aspect_ratio, image_size=img_size),
                        ),
                    )

                resp = await asyncio.to_thread(_call)
                for cand in getattr(resp, "candidates", []) or []:
                    for part in getattr(cand.content, "parts", []) or []:
                        inline = getattr(part, "inline_data", None)
                        if inline and getattr(inline, "data", None):
                            return [
                                ImageResult(
                                    image_bytes=bytes(inline.data),
                                    mime_type=getattr(inline, "mime_type", "image/png") or "image/png",
                                    model=model_id,
                                    cost_usd=unit_cost,
                                    meta={"edited": True, "has_mask": bool(mask)},
                                )
                            ]
            except Exception as exc:
                last_err = exc
        raise RuntimeError(f"Gemini 图像编辑失败：{last_err}")


async def test_gemini_connection(cfg: AppConfig) -> dict[str, Any]:
    api_key = get_secret_key("gemini_api_key")
    proxy = get_effective_proxy(cfg)
    if not api_key:
        return {"ok": False, "provider": "gemini", "latency_ms": 0, "error": "未配置 Gemini API Key", "proxy": proxy}
    t0 = time.perf_counter()
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
    try:
        async with build_httpx_async_client(proxy_url=proxy, timeout=15.0) as client:
            r = await client.get(url)
            latency = int((time.perf_counter() - t0) * 1000)
            if r.status_code == 200:
                models = [m.get("name", "").replace("models/", "") for m in r.json().get("models", [])]
                return {"ok": True, "provider": "gemini", "latency_ms": latency, "model_count": len(models), "models": models[:50], "proxy": proxy}
            return {"ok": False, "provider": "gemini", "latency_ms": latency, "error": f"HTTP {r.status_code}: {r.text[:200]}", "proxy": proxy}
    except Exception as exc:
        latency = int((time.perf_counter() - t0) * 1000)
        return {"ok": False, "provider": "gemini", "latency_ms": latency, "error": str(exc), "proxy": proxy}
