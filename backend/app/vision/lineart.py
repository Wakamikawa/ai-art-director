from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from app.vision.preprocess import load_rgb_image


def extract_lineart(src_path: str | Path, dst_path: str | Path) -> Path:
    """提取干净的黑白线稿预览图（白底黑线），兼容中文路径。"""
    im = load_rgb_image(src_path)
    arr = np.asarray(im, dtype=np.uint8)
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)

    # 结合自适应阈值与 Canny 边缘，兼顾手绘草图与 3D 白盒截图
    edges = cv2.Canny(blurred, 45, 135)
    adap = cv2.adaptiveThreshold(
        blurred, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 13, 6
    )
    combined = cv2.bitwise_or(edges, cv2.bitwise_and(adap, cv2.dilate(edges, np.ones((3, 3), np.uint8))))
    lineart = 255 - combined

    out = Path(dst_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(lineart, mode="L").convert("RGB").save(out, format="PNG")
    return out
