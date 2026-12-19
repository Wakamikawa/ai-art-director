from __future__ import annotations

import base64
import io
import json
import time
from pathlib import Path
from typing import Any

from PIL import Image

from app.config import AppConfig, get_effective_proxy, get_secret_key
from app.cost import TIER_UNIT_PRICE_USD
from app.providers.base import ImageInput, ImageResult, build_httpx_async_client
from app.vision.preprocess import load_rgb_image


def _make_openai_client(cfg: AppConfig):
    from openai import AsyncOpenAI

    api_key = get_secret_key("openai_api_key")
    if not api_key:
        raise RuntimeError("尚未配置 OpenAI API Key，请在设置页填入。")
    proxy = get_effective_proxy(cfg)
    http_client = build_httpx_async_client(proxy_url=proxy, timeout=120.0)
    return AsyncOpenAI(api_key=api_key, http_client=http_client)


def _image_to_data_url(path: Path) -> str:
    im = load_rgb_image(path)
    im.thumbnail((1280, 1280))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=88)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def _aspect_to_openai_size(aspect_ratio: str) -> str:
    if aspect_ratio in ("16:9", "21:9", "4:3"):
        return "1536x1024"
    if aspect_ratio == "9:16":
        return "1024x1536"
    return "1024x1024"


class OpenAIVLMProvider:
    name = "openai"

    def __init__(self, cfg: AppConfig) -> None:
        self.cfg = cfg

    async def analyze(
        self,
        images: list[ImageInput],
        prompt: str,
        schema: dict[str, Any] | None = None,
    ) -> dict[str, Any] | str:
        client = _make_openai_client(self.cfg)
        content: list[dict[str, Any]] = []
        for idx, img in enumerate(images, start=1):
            if img.path.exists():
                content.append({"type": "text", "text": f"[参考图 {idx} | 类别={img.role} | 备注={img.note or '无'}]"})
                content.append({"type": "image_url", "image_url": {"url": _image_to_data_url(img.path)}})
        content.append({"type": "text", "text": prompt})

        kwargs: dict[str, Any] = {
            "model": self.cfg.models.openai_vlm,
            "messages": [{"role": "user", "content": content}],
            "temperature": 0.3,
        }
        if schema is not None:
            kwargs["response_format"] = {"type": "json_object"}

        resp = await client.chat.completions.create(**kwargs)
        text = resp.choices[0].message.content or ""
        if schema is not None:
            return json.loads(text)
        return text


class OpenAIImageProvider:
    name = "openai"
    capabilities = {"multi_ref", "instruct_edit", "mask_edit", "max_refs:4"}

    def __init__(self, cfg: AppConfig) -> None:
        self.cfg = cfg

    async def generate(
        self,
        prompt: str,
        refs: list[ImageInput],
        aspect_ratio: str = "16:9",
        tier: str = "standard_2k",
        n: int = 1,
    ) -> list[ImageResult]:
        client = _make_openai_client(self.cfg)
        model_id = self.cfg.models.openai_image_draft if tier == "draft_1k" else self.cfg.models.openai_image_standard
        size = _aspect_to_openai_size(aspect_ratio)
        unit_cost = TIER_UNIT_PRICE_USD.get(tier, 0.134)

        resp = await client.images.generate(
            model=model_id,
            prompt=prompt,
            size=size,
            n=max(1, n),
        )
        out: list[ImageResult] = []
        for item in resp.data:
            raw = base64.b64decode(item.b64_json)
            out.append(ImageResult(image_bytes=raw, mime_type="image/png", model=model_id, cost_usd=unit_cost))
        return out

    async def edit(
        self,
        image: ImageInput,
        instruction: str,
        mask: ImageInput | None = None,
        refs: list[ImageInput] | None = None,
        aspect_ratio: str = "16:9",
        tier: str = "standard_2k",
    ) -> list[ImageResult]:
        client = _make_openai_client(self.cfg)
        model_id = self.cfg.models.openai_image_standard
        unit_cost = TIER_UNIT_PRICE_USD.get(tier, 0.134)

        base_im = load_rgb_image(image.path).convert("RGBA")
        img_buf = io.BytesIO()
        base_im.save(img_buf, format="PNG")
        img_buf.name = "source.png"  # type: ignore[attr-defined]
        img_buf.seek(0)

        kwargs: dict[str, Any] = {
            "model": model_id,
            "image": img_buf,
            "prompt": instruction,
            "n": 1,
        }
        if mask and mask.path.exists():
            m_im = Image.open(mask.path).convert("RGBA").resize(base_im.size, Image.Resampling.NEAREST)
            m_buf = io.BytesIO()
            m_im.save(m_buf, format="PNG")
            m_buf.name = "mask.png"  # type: ignore[attr-defined]
            m_buf.seek(0)
            kwargs["mask"] = m_buf

        resp = await client.images.edit(**kwargs)
        raw = base64.b64decode(resp.data[0].b64_json)
        return [ImageResult(image_bytes=raw, mime_type="image/png", model=model_id, cost_usd=unit_cost, meta={"edited": True})]


async def test_openai_connection(cfg: AppConfig) -> dict[str, Any]:
    api_key = get_secret_key("openai_api_key")
    proxy = get_effective_proxy(cfg)
    if not api_key:
        return {"ok": False, "provider": "openai", "latency_ms": 0, "error": "未配置 OpenAI API Key", "proxy": proxy}
    t0 = time.perf_counter()
    try:
        async with build_httpx_async_client(proxy_url=proxy, timeout=15.0) as client:
            r = await client.get(
                "https://api.openai.com/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            latency = int((time.perf_counter() - t0) * 1000)
            if r.status_code == 200:
                models = sorted([m["id"] for m in r.json().get("data", []) if "id" in m])
                return {"ok": True, "provider": "openai", "latency_ms": latency, "model_count": len(models), "models": models[:60], "proxy": proxy}
            return {"ok": False, "provider": "openai", "latency_ms": latency, "error": f"HTTP {r.status_code}: {r.text[:200]}", "proxy": proxy}
    except Exception as exc:
        latency = int((time.perf_counter() - t0) * 1000)
        return {"ok": False, "provider": "openai", "latency_ms": latency, "error": str(exc), "proxy": proxy}
