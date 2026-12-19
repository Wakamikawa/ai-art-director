from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app.vision.preprocess import load_rgb_image

# 规格书 §6.2 色块语义约定标准色表
LEGEND_SPEC: list[dict[str, Any]] = [
    {"key": "building", "label_zh": "建筑/桥", "hex": "#E53935", "rgb": (229, 57, 53)},
    {"key": "dense_forest", "label_zh": "密林", "hex": "#2E7D32", "rgb": (46, 125, 50)},
    {"key": "grassland", "label_zh": "草地/开阔地", "hex": "#9CCC65", "rgb": (156, 204, 101)},
    {"key": "water", "label_zh": "水体", "hex": "#1E88E5", "rgb": (30, 136, 229)},
    {"key": "rock", "label_zh": "山石/岩体", "hex": "#757575", "rgb": (117, 117, 117)},
    {"key": "highland", "label_zh": "高地/崖壁", "hex": "#8D6E63", "rgb": (141, 110, 99)},
    {"key": "road", "label_zh": "道路", "hex": "#FDD835", "rgb": (253, 216, 53)},
    {"key": "focal_point", "label_zh": "视觉焦点", "hex": "#8E24AA", "rgb": (142, 36, 170)},
    {"key": "camera", "label_zh": "镜头/标注", "hex": "#212121", "rgb": (33, 33, 33)},
]


def _get_font(size: int = 16) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"):
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _in_ranges(hsv: np.ndarray, ranges: list[tuple[tuple[int, int, int], tuple[int, int, int]]]) -> np.ndarray:
    mask = np.zeros(hsv.shape[:2], dtype=np.uint8)
    for lo, hi in ranges:
        m = cv2.inRange(hsv, np.array(lo, dtype=np.uint8), np.array(hi, dtype=np.uint8))
        mask = cv2.bitwise_or(mask, m)
    return mask


def _fill_holes_and_clean(mask: np.ndarray, kernel_size: int = 9, fill_holes: bool = True) -> np.ndarray:
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
    cleaned = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    if not fill_holes:
        return cleaned
    contours, _ = cv2.findContours(cleaned, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(cleaned)
    cv2.drawContours(filled, contours, -1, 255, thickness=cv2.FILLED)
    return filled


def _detect_camera_from_black(rgb_arr: np.ndarray, hsv: np.ndarray) -> dict[str, Any]:
    """检测黑色实心圆点 + 箭头推算镜头位置与朝向（若无则返回默认南侧 45° 鸟瞰）。"""
    h, w = hsv.shape[:2]
    # 纯黑像素：低亮度、低饱和
    black_mask = cv2.inRange(hsv, np.array((0, 0, 0), dtype=np.uint8), np.array((180, 90, 55), dtype=np.uint8))
    # 过滤掉细轮廓线（只保留较粗的实心圆点与箭头块）
    open_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    thick_black = cv2.morphologyEx(black_mask, cv2.MORPH_OPEN, open_k)
    contours, _ = cv2.findContours(thick_black, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    # 寻找面积在合理范围的圆形实心点（镜头起点）与附近箭头
    circles: list[tuple[float, float, float]] = []
    blobs: list[tuple[float, float, float, float]] = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < 120 or area > (w * h * 0.05):
            continue
        perim = cv2.arcLength(cnt, True) or 1.0
        circularity = 4.0 * math.pi * area / (perim * perim)
        m = cv2.moments(cnt)
        if m["m00"] <= 0:
            continue
        cx, cy = m["m10"] / m["m00"], m["m01"] / m["m00"]
        blobs.append((cx, cy, area, circularity))
        if circularity > 0.65:
            circles.append((cx, cy, area))

    if circles:
        # 取靠近图像下/右半部或最大的圆点作为镜头起点
        cam_x, cam_y, _ = max(circles, key=lambda c: c[2])
        # 寻找距圆点 25~180px 内的其他粗黑块（箭头尖端）
        best_arrow = None
        best_dist = 1e9
        for bx, by, area, circ in blobs:
            d = math.hypot(bx - cam_x, by - cam_y)
            if 20 < d < min(w, h) * 0.35 and d < best_dist:
                best_dist = d
                best_arrow = (bx, by)
        if best_arrow:
            dx = best_arrow[0] - cam_x
            dy = best_arrow[1] - cam_y
            # 屏幕坐标 y 向下；计算罗盘方位角（北=0, 东=90, 南=180, 西=270）
            angle_deg = (math.degrees(math.atan2(dx, -dy)) + 360.0) % 360.0
            dirs = ["正北", "东北", "正东", "东南", "正南", "西南", "正西", "西北"]
            dir_zh = dirs[int(((angle_deg + 22.5) % 360) // 45)]
            return {
                "detected": True,
                "position_norm": [round(cam_x / w, 3), round(cam_y / h, 3)],
                "target_norm": [round(best_arrow[0] / w, 3), round(best_arrow[1] / h, 3)],
                "azimuth_deg": round(angle_deg, 1),
                "direction_zh": f"朝向{dir_zh}（方位角 {angle_deg:.0f}°）",
                "elevation_hint": "中低角度鸟瞰或玩家透视",
            }
        return {
            "detected": True,
            "position_norm": [round(cam_x / w, 3), round(cam_y / h, 3)],
            "azimuth_deg": 315.0,
            "direction_zh": "检测到镜头点，默认向画心方向眺望",
            "elevation_hint": "45° 鸟瞰",
        }

    return {
        "detected": False,
        "position_norm": [0.5, 0.92],
        "azimuth_deg": 0.0,
        "direction_zh": "未标注镜头，默认从南侧 45° 鸟瞰向北望",
        "elevation_hint": "45° 鸟瞰",
    }


def _describe_zone(cx_norm: float, cy_norm: float) -> str:
    horiz = "左侧" if cx_norm < 0.35 else ("右侧" if cx_norm > 0.65 else "中部")
    vert = "后景(北)" if cy_norm < 0.35 else ("前景(南)" if cy_norm > 0.65 else "中景")
    return f"{vert}{horiz}"


def analyze_color_legend(
    image_path: str | Path,
    overlay_out_path: str | Path | None = None,
    building_map: dict[str, str] | None = None,
    crop_right_legend_if_poster: bool = True,
) -> dict[str, Any]:
    """
    按规格书 §6.2 约定的 9 色 HSV 容差识别俯视/色块草图中的全部区域，
    可选导出半透明识别预览图 overlay_out_path。
    """
    im = load_rgb_image(image_path)
    full_w, full_h = im.size
    work_im = im

    # 若输入是 1280×760 这类右侧附带图例栏的完整示例图，自动只分析左侧地图区避免重复计入图例色块
    crop_offset_x, crop_offset_y = 0, 0
    if crop_right_legend_if_poster and full_w >= 1150 and full_h >= 680:
        arr_full = np.asarray(im)
        # 检查右侧 25% 是否为浅灰白背景的图例区
        right_strip = arr_full[:, int(full_w * 0.72) :, :]
        white_ratio = float(np.mean(np.min(right_strip, axis=2) > 235))
        if white_ratio > 0.65:
            # 找到左侧地图边框
            work_im = im.crop((35, 65, int(full_w * 0.68), full_h - 35))
            crop_offset_x, crop_offset_y = 35, 65

    rgb = np.asarray(work_im, dtype=np.uint8)
    h, w = rgb.shape[:2]
    total_area = float(w * h) or 1.0
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)

    # OpenCV HSV: H∈[0,179], S∈[0,255], V∈[0,255]
    # 对应标准色：
    # 红 #E53935 -> H≈1, S≈196, V≈229
    # 深绿 #2E7D32 -> H≈61, S≈161, V≈125
    # 浅绿 #9CCC65 -> H≈44, S≈128, V≈204
    # 蓝 #1E88E5 -> H≈104, S≈221, V≈229
    # 灰 #757575 -> S<28, V∈[80,165]
    # 棕 #8D6E63 -> H≈8, S≈75, V≈141
    # 黄 #FDD835 -> H≈24, S≈201, V≈253
    # 紫 #8E24AA -> H≈144, S≈201, V≈170
    color_masks: dict[str, np.ndarray] = {
        "building": _fill_holes_and_clean(
            _in_ranges(hsv, [((0, 120, 110), (7, 255, 255)), ((170, 120, 110), (179, 255, 255))]),
            kernel_size=11,
            fill_holes=True,
        ),
        "dense_forest": _fill_holes_and_clean(
            _in_ranges(hsv, [((52, 90, 50), (80, 255, 165))]),
            kernel_size=9,
            fill_holes=True,
        ),
        "grassland": _fill_holes_and_clean(
            _in_ranges(hsv, [((34, 60, 145), (54, 210, 245))]),
            kernel_size=7,
            fill_holes=False,
        ),
        "water": _fill_holes_and_clean(
            _in_ranges(hsv, [((92, 110, 110), (122, 255, 255))]),
            kernel_size=9,
            fill_holes=True,
        ),
        "rock": _fill_holes_and_clean(
            _in_ranges(hsv, [((0, 0, 80), (179, 28, 168))]),
            kernel_size=7,
            fill_holes=True,
        ),
        "highland": _fill_holes_and_clean(
            _in_ranges(hsv, [((4, 35, 85), (18, 130, 185))]),
            kernel_size=9,
            fill_holes=True,
        ),
        "road": _fill_holes_and_clean(
            _in_ranges(hsv, [((19, 120, 160), (33, 255, 255))]),
            kernel_size=7,
            fill_holes=False,
        ),
        "focal_point": _fill_holes_and_clean(
            _in_ranges(hsv, [((132, 90, 90), (160, 255, 235))]),
            kernel_size=5,
            fill_holes=True,
        ),
    }

    water_dilated = cv2.dilate(color_masks["water"], cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
    road_dilated = cv2.dilate(color_masks["road"], cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))

    regions: list[dict[str, Any]] = []
    counts_by_type: dict[str, int] = {}
    building_idx = 0
    bridge_count = 0

    min_area_by_key = {
        "building": 350,
        "focal_point": 180,
        "rock": 280,
        "dense_forest": 500,
        "grassland": 1000,
        "water": 500,
        "highland": 500,
        "road": 400,
    }

    spec_map = {item["key"]: item for item in LEGEND_SPEC}

    for key, mask in color_masks.items():
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        # 按从上到下、从左到右排序
        sorted_cnts = sorted(contours, key=lambda c: (cv2.boundingRect(c)[1] // 40, cv2.boundingRect(c)[0]))
        for cnt in sorted_cnts:
            area = float(cv2.contourArea(cnt))
            if area < min_area_by_key.get(key, 300):
                continue
            x, y, bw, bh = cv2.boundingRect(cnt)
            cx = x + bw / 2.0
            cy = y + bh / 2.0
            cx_n, cy_n = cx / w, cy / h
            sub_type = key
            label_zh = spec_map[key]["label_zh"]
            extra_note = ""

            if key == "building":
                # 判断是否为跨水桥梁：细长且紧邻水体和道路（检查包围盒外扩 10px 的边界环）
                aspect = max(bw / max(1, bh), bh / max(1, bw))
                pad = 10
                ry1, ry2 = max(0, y - pad), min(h, y + bh + pad)
                rx1, rx2 = max(0, x - pad), min(w, x + bw + pad)
                roi_w = color_masks["water"][ry1:ry2, rx1:rx2]
                roi_r = color_masks["road"][ry1:ry2, rx1:rx2]
                touches_water = float(np.mean(roi_w > 0)) > 0.08
                touches_road = float(np.mean(roi_r > 0)) > 0.05
                if aspect >= 2.0 and touches_water and touches_road:
                    sub_type = "bridge"
                    bridge_count += 1
                    label_zh = f"桥 #{bridge_count}"
                else:
                    building_idx += 1
                    label_zh = f"建筑 #{building_idx}"
                    if building_map and str(building_idx) in building_map:
                        extra_note = building_map[str(building_idx)]

            counts_by_type[sub_type] = counts_by_type.get(sub_type, 0) + 1
            regions.append(
                {
                    "id": f"{sub_type}_{counts_by_type[sub_type]}",
                    "category": key,
                    "sub_type": sub_type,
                    "label_zh": label_zh,
                    "note": extra_note,
                    "hex": spec_map[key]["hex"],
                    "bbox": [int(x + crop_offset_x), int(y + crop_offset_y), int(bw), int(bh)],
                    "bbox_norm": [
                        round(x / w, 3),
                        round(y / h, 3),
                        round(bw / w, 3),
                        round(bh / h, 3),
                    ],
                    "centroid_norm": [round(cx_n, 3), round(cy_n, 3)],
                    "area_ratio": round(area / total_area, 4),
                    "zone_zh": _describe_zone(cx_n, cy_n),
                }
            )

    camera = _detect_camera_from_black(rgb, hsv)

    # 生成半透明标注预览图
    if overlay_out_path is not None:
        overlay_im = im.convert("RGBA")
        draw = ImageDraw.Draw(overlay_im)
        font = _get_font(14)
        for reg in regions:
            if reg["category"] == "grassland":
                continue
            bx, by, bw, bh = reg["bbox"]
            hex_c = reg["hex"].lstrip("#")
            r, g, b = int(hex_c[0:2], 16), int(hex_c[2:4], 16), int(hex_c[4:6], 16)
            draw.rectangle([bx, by, bx + bw, by + bh], outline=(r, g, b, 255), fill=(r, g, b, 45), width=2)
            tag = reg["label_zh"] + (f" ({reg['note']})" if reg["note"] else "")
            draw.rectangle([bx, max(0, by - 18), bx + max(60, len(tag) * 11), by], fill=(20, 24, 28, 210))
            draw.text((bx + 3, max(0, by - 17)), tag, fill=(255, 255, 255, 255), font=font)
        Path(overlay_out_path).parent.mkdir(parents=True, exist_ok=True)
        overlay_im.convert("RGB").save(overlay_out_path, format="PNG")

    summary_parts = [
        f"识别到建筑 {counts_by_type.get('building', 0)} 处",
    ]
    if bridge_count:
        summary_parts.append(f"桥梁 {bridge_count} 座")
    for k, zh in [
        ("dense_forest", "密林"),
        ("water", "水体"),
        ("rock", "山石"),
        ("highland", "高地崖壁"),
        ("road", "道路"),
        ("focal_point", "视觉焦点"),
    ]:
        if counts_by_type.get(k, 0):
            summary_parts.append(f"{zh} {counts_by_type[k]} 处")

    return {
        "image_size": [full_w, full_h],
        "counts": counts_by_type,
        "regions": regions,
        "camera": camera,
        "summary_zh": "、".join(summary_parts) + f"；镜头：{camera['direction_zh']}。",
    }
