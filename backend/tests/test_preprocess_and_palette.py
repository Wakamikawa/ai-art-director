from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageDraw

from app.vision.palette import extract_palette
from app.vision.preprocess import detect_collage_panels, detect_letterbox_bars

DEMO_REFS_DIR = Path(r"C:\Users\admin\.gemini\antigravity\brain\324b31b2-2a43-4767-a92f-45d868bc5223\demo_refs")


def test_detect_letterbox_bars_on_real_or_synthetic(tmp_path: Path):
    real_img = DEMO_REFS_DIR / "render_01.jpg"
    if real_img.exists():
        box = detect_letterbox_bars(real_img)
        assert box is not None
        x, y, w, h = box
        assert x == 0 and y == 0 and w == 1024 and 400 <= h <= 460
    else:
        syn = tmp_path / "syn_bar.png"
        im = Image.new("RGB", (800, 460), (90, 120, 130))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 410, 800, 460], fill=(4, 4, 4))
        im.save(syn)
        box = detect_letterbox_bars(syn)
        assert box is not None
        assert box[3] <= 415


def test_detect_collage_panels_on_real_or_synthetic(tmp_path: Path):
    real_img = DEMO_REFS_DIR / "design_01.jpg"
    if real_img.exists():
        panels = detect_collage_panels(real_img)
        assert len(panels) == 2
        assert panels[0][1] == 0
        assert panels[1][1] == panels[0][3]
    else:
        syn = tmp_path / "syn_collage.png"
        im = Image.new("RGB", (600, 600), (190, 195, 200))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 300, 600, 600], fill=(35, 30, 28))
        im.save(syn)
        panels = detect_collage_panels(syn)
        assert len(panels) == 2


def test_extract_palette_returns_valid_hex_and_sum(tmp_path: Path):
    img_path = DEMO_REFS_DIR / "render_04.jpg"
    if not img_path.exists():
        img_path = tmp_path / "pal.png"
        im = Image.new("RGB", (300, 300), (45, 70, 80))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, 150, 150], fill=(220, 160, 80))
        d.rectangle([150, 150, 300, 300], fill=(80, 130, 90))
        im.save(img_path)

    palette = extract_palette([img_path], k=6)
    assert len(palette) == 6
    hex_re = re.compile(r"^#[0-9A-F]{6}$")
    for c in palette:
        assert hex_re.match(c["hex"])
        assert c["role"]
        assert 0.0 < c["ratio"] <= 1.0
    assert abs(sum(c["ratio"] for c in palette) - 1.0) < 0.01
