from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image


def load_rgb_image(path: str | Path) -> Image.Image:
    """统一用 Pillow 加载图片，完全兼容 Windows 中文路径与动图首帧。"""
    with Image.open(path) as im:
        if getattr(im, "is_animated", False):
            im.seek(0)
        return im.convert("RGB")


def detect_letterbox_bars(image_path: str | Path) -> list[int] | None:
    """
    自动检测顶部或底部的黑边/深色版权标题栏（如游戏概念图底部的 Logo 黑条）。
    返回建议保留的裁剪区域 [x, y, w, h]；若无明显黑条则返回 None。
    """
    im = load_rgb_image(image_path)
    arr = np.asarray(im, dtype=np.float32)
    h, w, _ = arr.shape
    if h < 120 or w < 120:
        return None

    gray = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    # 使用 90 分位数而非均值，以便容忍底部黑色标题栏里少量白色 Logo 文字
    row_p75 = np.percentile(gray, 75, axis=1)
    row_median = np.median(gray, axis=1)

    max_bar = int(h * 0.20)

    def _scan_from_bottom() -> int:
        cut = 0
        for i in range(h - 1, h - max_bar - 1, -1):
            if row_median[i] < 16.0 and row_p75[i] < 24.0:
                cut = h - i
            else:
                # 容忍标题栏最上缘 2px 的亮色分隔细线
                if cut > 8 and i >= 2 and row_median[i - 1] < 16.0 and row_median[i - 2] < 16.0:
                    cut = h - i
                else:
                    break
        return cut

    def _scan_from_top() -> int:
        cut = 0
        for i in range(0, max_bar):
            if row_median[i] < 16.0 and row_p75[i] < 24.0:
                cut = i + 1
            else:
                break
        return cut

    bottom_cut = _scan_from_bottom()
    top_cut = _scan_from_top()

    # 确认与相邻画面区存在明显亮度或内容跳变，防止把纯夜空误裁
    if bottom_cut >= int(h * 0.03):
        above_band = gray[max(0, h - bottom_cut - 24) : h - bottom_cut, :]
        if above_band.size > 0 and float(np.percentile(above_band, 75)) > 30.0:
            pass
        else:
            bottom_cut = 0
    else:
        bottom_cut = 0

    if top_cut >= int(h * 0.03):
        below_band = gray[top_cut : min(h, top_cut + 24), :]
        if below_band.size > 0 and float(np.percentile(below_band, 75)) > 30.0:
            pass
        else:
            top_cut = 0
    else:
        top_cut = 0

    if bottom_cut == 0 and top_cut == 0:
        return None

    new_y = top_cut
    new_h = h - top_cut - bottom_cut
    if new_h < int(h * 0.6):
        return None
    return [0, int(new_y), int(w), int(new_h)]


def detect_collage_panels(image_path: str | Path) -> list[list[int]]:
    """
    检测上下或左右硬拼接的多画面参考图（例如 design_01.jpg 上下两张 16:9 拼为 1:1）。
    返回面板列表 [[x, y, w, h], ...]；若判断为单画面则返回空列表。
    """
    im = load_rgb_image(image_path)
    arr = np.asarray(im, dtype=np.float32)
    h, w, _ = arr.shape
    if h < 200 or w < 200:
        return []

    # 1. 检测水平分割缝（上下拼图）
    row_diffs = np.mean(np.abs(arr[1:, :, :] - arr[:-1, :, :]), axis=(1, 2))
    # 检查画面中部 25% ~ 75% 范围
    y_lo, y_hi = int(h * 0.25), int(h * 0.75)
    local_slice = row_diffs[y_lo:y_hi]
    if local_slice.size > 0:
        best_rel = int(np.argmax(local_slice))
        seam_y = y_lo + best_rel + 1
        peak = float(local_slice[best_rel])
        # 比较缝隙处的跳变与周边 20 行邻域平均跳变
        nbr_lo = max(0, seam_y - 25)
        nbr_hi = min(len(row_diffs), seam_y + 25)
        nbr_vals = np.concatenate([row_diffs[nbr_lo : max(nbr_lo, seam_y - 3)], row_diffs[min(nbr_hi, seam_y + 2) : nbr_hi]])
        baseline = float(np.median(nbr_vals)) if nbr_vals.size > 0 else 1.0
        # 另外确认该行横向大部分列都存在颜色跳变（排除局部物体水平边）
        col_diff_at_seam = np.mean(np.abs(arr[seam_y, :, :] - arr[seam_y - 1, :, :]), axis=1)
        strong_col_ratio = float(np.mean(col_diff_at_seam > max(12.0, baseline * 2.2)))

        if peak > max(22.0, baseline * 4.0) and strong_col_ratio > 0.65:
            return [
                [0, 0, int(w), int(seam_y)],
                [0, int(seam_y), int(w), int(h - seam_y)],
            ]

    # 2. 检测垂直分割缝（左右拼图）
    col_diffs = np.mean(np.abs(arr[:, 1:, :] - arr[:, :-1, :]), axis=(0, 2))
    x_lo, x_hi = int(w * 0.25), int(w * 0.75)
    c_slice = col_diffs[x_lo:x_hi]
    if c_slice.size > 0:
        best_rel = int(np.argmax(c_slice))
        seam_x = x_lo + best_rel + 1
        peak = float(c_slice[best_rel])
        nbr_lo = max(0, seam_x - 25)
        nbr_hi = min(len(col_diffs), seam_x + 25)
        nbr_vals = np.concatenate([col_diffs[nbr_lo : max(nbr_lo, seam_x - 3)], col_diffs[min(nbr_hi, seam_x + 2) : nbr_hi]])
        baseline = float(np.median(nbr_vals)) if nbr_vals.size > 0 else 1.0
        row_diff_at_seam = np.mean(np.abs(arr[:, seam_x, :] - arr[:, seam_x - 1, :]), axis=1)
        strong_row_ratio = float(np.mean(row_diff_at_seam > max(12.0, baseline * 2.2)))

        if peak > max(22.0, baseline * 4.0) and strong_row_ratio > 0.65:
            return [
                [0, 0, int(seam_x), int(h)],
                [int(seam_x), 0, int(w - seam_x), int(h)],
            ]

    return []


def apply_crop(src_path: str | Path, dst_path: str | Path, crop_box: list[int]) -> dict[str, Any]:
    """按 [x, y, w, h] 裁剪图片并保存。"""
    im = load_rgb_image(src_path)
    img_w, img_h = im.size
    x, y, w, h = [int(v) for v in crop_box]
    x = max(0, min(x, img_w - 1))
    y = max(0, min(y, img_h - 1))
    x2 = max(x + 1, min(x + w, img_w))
    y2 = max(y + 1, min(y + h, img_h))
    cropped = im.crop((x, y, x2, y2))
    Path(dst_path).parent.mkdir(parents=True, exist_ok=True)
    cropped.save(dst_path, format="PNG")
    return {"width": cropped.width, "height": cropped.height, "crop_box": [x, y, x2 - x, y2 - y]}
