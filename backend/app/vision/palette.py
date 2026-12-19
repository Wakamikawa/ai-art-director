from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from sklearn.cluster import KMeans

from app.vision.preprocess import load_rgb_image


def _rgb_to_hex(rgb: np.ndarray) -> str:
    r, g, b = [int(max(0, min(255, round(c)))) for c in rgb]
    return f"#{r:02X}{g:02X}{b:02X}"


def _auto_role_hint(rgb: np.ndarray, rank: int) -> str:
    r, g, b = float(rgb[0]), float(rgb[1]), float(rgb[2])
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    mx, mn = max(r, g, b), min(r, g, b)
    sat = (mx - mn) / max(1.0, mx)
    warmth = r - b

    if lum < 55:
        return "暗部压框/阴影基底"
    if lum > 185:
        return "高光/雾气逆光区"
    if sat > 0.35 and warmth > 25:
        return "暖色点缀/光源焦点"
    if g >= r and g >= b and sat > 0.15:
        return "植被/青苔过渡色"
    if b >= r and sat > 0.10:
        return "冷青灰氛围/空气透视"
    return "主色调基底" if rank == 0 else "中景过渡灰调"


def extract_palette(image_paths: list[str | Path], k: int = 6) -> list[dict[str, Any]]:
    """
    使用 KMeans 从一组（或单张）美术表现参考图提取 k 个真实主色 HEX 及像素占比。
    """
    k = max(2, min(10, int(k)))
    pixel_chunks: list[np.ndarray] = []
    for p in image_paths:
        path = Path(p)
        if not path.exists():
            continue
        im = load_rgb_image(path)
        im.thumbnail((220, 220))
        arr = np.asarray(im, dtype=np.float32).reshape(-1, 3)
        # 过滤纯黑边噪点（若非整图纯黑）
        non_black = arr[np.max(arr, axis=1) > 8.0]
        pixel_chunks.append(non_black if len(non_black) > 50 else arr)

    if not pixel_chunks:
        return []

    pixels = np.vstack(pixel_chunks)
    if len(pixels) > 30000:
        rng = np.random.default_rng(42)
        idx = rng.choice(len(pixels), size=30000, replace=False)
        pixels = pixels[idx]

    n_clusters = min(k, len(pixels))
    km = KMeans(n_clusters=n_clusters, n_init=5, random_state=42)
    labels = km.fit_predict(pixels)
    counts = np.bincount(labels, minlength=n_clusters)
    total = float(np.sum(counts)) or 1.0

    order = np.argsort(-counts)
    palette: list[dict[str, Any]] = []
    for rank, cluster_idx in enumerate(order):
        center = km.cluster_centers_[cluster_idx]
        ratio = round(float(counts[cluster_idx]) / total, 4)
        palette.append(
            {
                "hex": _rgb_to_hex(center),
                "role": _auto_role_hint(center, rank),
                "ratio": ratio,
            }
        )

    # 归一化比例确保总和为 1.0
    s = sum(item["ratio"] for item in palette)
    if palette and s > 0:
        diff = round(1.0 - s, 4)
        palette[0]["ratio"] = round(palette[0]["ratio"] + diff, 4)
    return palette
