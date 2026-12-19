from __future__ import annotations

import shutil
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app.config import get_assets_dir
from app.vision.color_legend import LEGEND_SPEC


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"):
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _draw_demo_map(width: int = 820, height: int = 650) -> Image.Image:
    """绘制 820×650 纯地图画布，与 sketch_color_legend_example.svg 保持一致（6栋编号建筑+1座红桥）。"""
    im = Image.new("RGB", (width, height), _hex_rgb("#9CCC65"))
    d = ImageDraw.Draw(im)

    # 高地/崖壁（棕 #8D6E63）
    d.polygon(
        [(0, 0), (820, 0), (820, 85), (690, 118), (580, 92), (460, 128), (310, 95), (170, 122), (0, 115)],
        fill=_hex_rgb("#8D6E63"),
    )

    # 山石/岩体（灰 #757575）
    for poly in [
        [(60, 22), (128, 92), (12, 92)],
        [(155, 14), (242, 98), (95, 98)],
        [(560, 18), (642, 90), (502, 90)],
        [(652, 8), (760, 80), (612, 80)],
    ]:
        d.polygon(poly, fill=_hex_rgb("#757575"), outline=_hex_rgb("#212121"))
    d.ellipse([660, 534, 740, 586], fill=_hex_rgb("#757575"), outline=_hex_rgb("#212121"), width=2)
    d.ellipse([725, 576, 769, 606], fill=_hex_rgb("#757575"), outline=_hex_rgb("#212121"), width=2)

    # 水体（蓝 #1E88E5）：河道 + 湖泊
    river_pts = [
        (400, 100), (355, 220), (288, 340), (285, 480), (300, 650),
        (362, 650), (348, 480), (346, 345), (412, 220), (452, 100),
    ]
    d.polygon(river_pts, fill=_hex_rgb("#1E88E5"))
    d.ellipse([50, 400, 270, 540], fill=_hex_rgb("#1E88E5"))
    d.line([(230, 442), (305, 382)], fill=_hex_rgb("#1E88E5"), width=26)

    # 道路（黄 #FDD835）
    d.line([(820, 420), (650, 392), (520, 360), (380, 355), (275, 360), (205, 325), (190, 260)],
           fill=_hex_rgb("#FDD835"), width=24, joint="curve")
    d.line([(560, 372), (566, 510), (600, 650)], fill=_hex_rgb("#FDD835"), width=18, joint="curve")

    # 桥（红 #E53935，细长跨水体）
    d.rectangle([286, 344, 362, 372], fill=_hex_rgb("#E53935"), outline=_hex_rgb("#212121"), width=2)

    # 密林（深绿 #2E7D32）
    d.ellipse([595, 136, 795, 290], fill=_hex_rgb("#2E7D32"))
    d.ellipse([8, 152, 154, 295], fill=_hex_rgb("#2E7D32"))
    d.ellipse([638, 456, 778, 528], fill=_hex_rgb("#2E7D32"))

    # 6 栋建筑（红 #E53935 + 白色编号）
    buildings = [
        (470, 230, 560, 300, "1"),
        (610, 320, 660, 360, "2"),
        (680, 330, 725, 368, "2"),
        (620, 430, 668, 470, "3"),
        (430, 400, 485, 445, "4"),
        (140, 230, 200, 280, "5"),
    ]
    f_num = _font(22)
    for x1, y1, x2, y2, num in buildings:
        d.rectangle([x1, y1, x2, y2], fill=_hex_rgb("#E53935"), outline=_hex_rgb("#212121"), width=2)
        cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
        d.text((cx - 6, cy - 13), num, fill=(255, 255, 255), font=f_num)

    # 视觉焦点（紫星 #8E24AA）
    star = [
        (515, 184), (523, 204), (545, 204), (527, 217), (534, 238),
        (515, 225), (496, 238), (503, 217), (485, 204), (507, 204),
    ]
    d.polygon(star, fill=_hex_rgb("#8E24AA"), outline=_hex_rgb("#212121"))

    # 镜头点 + 朝向箭头（黑 #212121）
    d.ellipse([746, 606, 774, 634], fill=_hex_rgb("#212121"))
    d.line([(760, 620), (702, 558)], fill=_hex_rgb("#212121"), width=5)
    d.polygon([(690, 544), (714, 554), (700, 570)], fill=_hex_rgb("#212121"))

    # 外边框
    d.rectangle([0, 0, width - 1, height - 1], outline=_hex_rgb("#212121"), width=2)
    return im


def _draw_full_poster(demo_map: Image.Image) -> Image.Image:
    poster = Image.new("RGB", (1280, 760), (255, 255, 255))
    d = ImageDraw.Draw(poster)
    d.text((40, 20), "草图色块语义约定 · 示例（俯视关卡图）", fill=_hex_rgb("#212121"), font=_font(26))
    poster.paste(demo_map, (40, 70))

    # 右侧图例栏
    lx, ly = 895, 70
    d.rectangle([lx, ly, lx + 350, ly + 650], fill=(250, 250, 250), outline=(189, 189, 189), width=2)
    d.text((lx + 20, ly + 18), "图例（请用纯色填涂）", fill=_hex_rgb("#212121"), font=_font(20))

    f_item = _font(16)
    for idx, item in enumerate(LEGEND_SPEC):
        y = ly + 62 + idx * 44
        d.rectangle([lx + 20, y, lx + 64, y + 28], fill=item["rgb"], outline=_hex_rgb("#212121"), width=1)
        d.text((lx + 78, y + 4), f"{item['label_zh']} · {item['hex']}", fill=_hex_rgb("#212121"), font=f_item)

    d.line([(lx + 20, ly + 472), (lx + 330, ly + 472)], fill=(189, 189, 189), width=1)
    d.text((lx + 20, ly + 486), "建筑编号（写在场景需求中）", fill=_hex_rgb("#212121"), font=_font(17))
    f_note = _font(15)
    d.text((lx + 20, ly + 518), "1 = 主祠堂（视觉焦点）", fill=(66, 66, 66), font=f_note)
    d.text((lx + 20, ly + 544), "2 = 民居 ×2  ·  3 = 茶铺", fill=(66, 66, 66), font=f_note)
    d.text((lx + 20, ly + 570), "4 = 渡口仓库 ·  5 = 湖边亭", fill=(66, 66, 66), font=f_note)
    d.text((lx + 20, ly + 606), "黑色细线可用于轮廓与标注，", fill=(117, 117, 117), font=_font(13))
    d.text((lx + 20, ly + 626), "其余颜色尽量不要混涂以便程序识别。", fill=(117, 117, 117), font=_font(13))
    return poster


def _draw_blank_template() -> Image.Image:
    im = Image.new("RGB", (1024, 768), (248, 250, 248))
    d = ImageDraw.Draw(im)
    # 浅灰网格方便手绘比例
    for x in range(0, 1024, 64):
        d.line([(x, 0), (x, 768)], fill=(230, 235, 230), width=1)
    for y in range(0, 768, 64):
        d.line([(0, y), (1024, y)], fill=(230, 235, 230), width=1)
    d.rectangle([1, 1, 1022, 766], outline=(160, 165, 160), width=2)
    return im


def write_gpl(path: Path) -> None:
    lines = [
        "GIMP Palette",
        "Name: AI Art Director Sketch Legend",
        "Columns: 3",
        "# AI 主美草图色块语义约定色板（支持 Krita / GIMP / Aseprite）",
    ]
    for item in LEGEND_SPEC:
        r, g, b = item["rgb"]
        lines.append(f"{r:3d} {g:3d} {b:3d}\t{item['label_zh']} ({item['hex']})")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_ase(path: Path) -> None:
    """生成标准 Adobe Swatch Exchange (.ase) 二进制色板文件（供 Photoshop 导入）。"""
    blocks: list[bytes] = []
    for item in LEGEND_SPEC:
        name = f"{item['label_zh']} {item['hex']}"
        name_utf16 = name.encode("utf-16-be") + b"\x00\x00"
        name_len_chars = len(name) + 1
        r, g, b = [c / 255.0 for c in item["rgb"]]
        body = (
            struct.pack(">H", name_len_chars)
            + name_utf16
            + b"RGB "
            + struct.pack(">fffH", r, g, b, 2)  # 2 = Normal color
        )
        blocks.append(struct.pack(">HI", 0x0001, len(body)) + body)

    header = b"ASEF" + struct.pack(">HHI", 1, 0, len(blocks))
    path.write_bytes(header + b"".join(blocks))


def generate_all(svg_source: Path | None = None) -> dict[str, str]:
    out_dir = get_assets_dir() / "legend"
    out_dir.mkdir(parents=True, exist_ok=True)

    if svg_source and svg_source.exists():
        shutil.copy2(svg_source, out_dir / "sketch_color_legend_example.svg")

    demo_map = _draw_demo_map()
    demo_map_path = out_dir / "demo_topdown_map.png"
    demo_map.save(demo_map_path, format="PNG")

    poster = _draw_full_poster(demo_map)
    poster_path = out_dir / "sketch_color_legend_example.png"
    poster.save(poster_path, format="PNG")

    blank_path = out_dir / "blank_topdown_template.png"
    _draw_blank_template().save(blank_path, format="PNG")

    gpl_path = out_dir / "ai_art_director.gpl"
    write_gpl(gpl_path)

    ase_path = out_dir / "ai_art_director.ase"
    write_ase(ase_path)

    return {
        "demo_topdown_map": str(demo_map_path),
        "sketch_color_legend_example": str(poster_path),
        "blank_topdown_template": str(blank_path),
        "gpl": str(gpl_path),
        "ase": str(ase_path),
    }


if __name__ == "__main__":
    svg = Path(r"C:\Users\admin\.gemini\antigravity\brain\324b31b2-2a43-4767-a92f-45d868bc5223\sketch_color_legend_example.svg")
    res = generate_all(svg if svg.exists() else None)
    for k, v in res.items():
        print(f"{k}: {v}")
