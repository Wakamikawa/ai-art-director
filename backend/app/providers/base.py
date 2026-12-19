from __future__ import annotations

import inspect
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import httpx


@dataclass
class ImageInput:
    path: Path
    role: str = ""
    label: str = ""
    note: str = ""


@dataclass
class ImageResult:
    image_bytes: bytes
    mime_type: str = "image/png"
    model: str = ""
    cost_usd: float = 0.0
    meta: dict[str, Any] = field(default_factory=dict)


class VLMProvider(Protocol):
    name: str

    async def analyze(
        self,
        images: list[ImageInput],
        prompt: str,
        schema: dict[str, Any] | None = None,
    ) -> dict[str, Any] | str: ...


class ImageProvider(Protocol):
    name: str
    capabilities: set[str]

    async def generate(
        self,
        prompt: str,
        refs: list[ImageInput],
        aspect_ratio: str = "16:9",
        tier: str = "standard_2k",
        n: int = 1,
    ) -> list[ImageResult]: ...

    async def edit(
        self,
        image: ImageInput,
        instruction: str,
        mask: ImageInput | None = None,
        refs: list[ImageInput] | None = None,
        aspect_ratio: str = "16:9",
        tier: str = "standard_2k",
    ) -> list[ImageResult]: ...


def build_httpx_async_client(proxy_url: str | None = None, timeout: float = 120.0) -> httpx.AsyncClient:
    """
    自动兼容 httpx >= 0.28 (`proxy=`) 与旧版 (`proxies=`)，
    仅作用于对外云端请求，绝不影响 127.0.0.1 / 局域网流量。
    """
    kwargs: dict[str, Any] = {"timeout": timeout, "follow_redirects": True}
    if proxy_url:
        params = inspect.signature(httpx.AsyncClient.__init__).parameters
        if "proxy" in params:
            kwargs["proxy"] = proxy_url
        elif "proxies" in params:
            kwargs["proxies"] = proxy_url
    return httpx.AsyncClient(**kwargs)


def build_httpx_sync_kwargs(proxy_url: str | None = None, timeout: float = 120.0) -> dict[str, Any]:
    kwargs: dict[str, Any] = {"timeout": timeout}
    if proxy_url:
        params = inspect.signature(httpx.Client.__init__).parameters
        if "proxy" in params:
            kwargs["proxy"] = proxy_url
        elif "proxies" in params:
            kwargs["proxies"] = proxy_url
    return kwargs
