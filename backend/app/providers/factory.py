from __future__ import annotations

from app.config import AppConfig
from app.providers.base import ImageProvider, VLMProvider
from app.providers.gemini import GeminiImageProvider, GeminiVLMProvider
from app.providers.mock import MockImageProvider, MockVLMProvider
from app.providers.openai_ import OpenAIImageProvider, OpenAIVLMProvider


def get_vlm_provider(cfg: AppConfig, override: str | None = None) -> VLMProvider:
    choice = override or (cfg.vlm_provider if cfg.engine_mode == "api" else "mock")
    if choice == "gemini":
        return GeminiVLMProvider(cfg)
    if choice == "openai":
        return OpenAIVLMProvider(cfg)
    return MockVLMProvider()


def get_image_provider(cfg: AppConfig, override: str | None = None) -> ImageProvider:
    choice = override or (cfg.image_provider if cfg.engine_mode == "api" else "mock")
    if choice == "gemini":
        return GeminiImageProvider(cfg)
    if choice == "openai":
        return OpenAIImageProvider(cfg)
    return MockImageProvider()
