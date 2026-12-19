from __future__ import annotations

from pathlib import Path

from app.config import get_assets_dir
from app.vision.color_legend import analyze_color_legend
from app.vision.generate_legend_assets import generate_all


def test_color_legend_detects_demo_map_regions(tmp_path: Path):
    generate_all()
    demo_map = get_assets_dir() / "legend" / "demo_topdown_map.png"
    assert demo_map.exists()

    overlay_out = tmp_path / "overlay.png"
    result = analyze_color_legend(
        demo_map,
        overlay_out_path=overlay_out,
        building_map={"1": "主祠堂", "2": "民居", "3": "茶铺", "4": "渡口仓库", "5": "湖边亭"},
    )
    assert overlay_out.exists()
    counts = result["counts"]
    # 严格验收标准：6 栋红色建筑 + 1 座跨河红桥 + 密林/水体/山石/高地/道路/视觉焦点 + 镜头检测
    assert counts.get("building") == 6, f"Expected 6 buildings, got {counts}"
    assert counts.get("bridge") == 1, f"Expected 1 bridge, got {counts}"
    assert counts.get("dense_forest", 0) >= 2
    assert counts.get("water", 0) >= 1
    assert counts.get("rock", 0) >= 2
    assert counts.get("highland", 0) >= 1
    assert counts.get("road", 0) >= 1
    assert counts.get("focal_point", 0) == 1
    assert result["camera"]["detected"] is True
    assert 290.0 <= result["camera"]["azimuth_deg"] <= 345.0


def test_palette_files_exist_and_valid():
    generate_all()
    gpl = get_assets_dir() / "legend" / "ai_art_director.gpl"
    ase = get_assets_dir() / "legend" / "ai_art_director.ase"
    assert gpl.exists()
    assert gpl.read_text(encoding="utf-8").startswith("GIMP Palette")
    assert ase.exists()
    assert ase.read_bytes()[:4] == b"ASEF"
