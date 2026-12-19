from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.db import init_db, reset_engine
from app.main import create_app
from app.storage import rel_data_url, resolve_stored_path


def test_portable_path_resolution_after_data_dir_move(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """验证即使数据库保留旧目录绝对路径，迁移到新 data_dir（或打包 exe 目录）后图片 URL 与文件访问均正常。"""
    monkeypatch.setenv("AI_ART_DIRECTOR_DATA_DIR", str(tmp_path))
    reset_engine()
    init_db()

    # 在新 data_dir 放置真实图片
    actual_img = tmp_path / "projects" / "2" / "refs" / "_thumbs" / "abc_thumb.jpg"
    actual_img.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), (30, 120, 110)).save(actual_img, format="JPEG")

    # 模拟数据库里保存的是旧目录绝对路径（例如迁移前/打包前路径）
    stale_abs = r"D:\old_workspace\ai-art-director\data\projects\2\refs\_thumbs\abc_thumb.jpg"

    resolved = resolve_stored_path(stale_abs)
    assert resolved == actual_img
    assert resolved.exists()

    url = rel_data_url(stale_abs)
    assert url == "/files/projects/2/refs/_thumbs/abc_thumb.jpg"

    app = create_app()
    with TestClient(app) as client:
        resp = client.get(url)
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("image/")
        assert len(resp.content) > 100

    reset_engine()
