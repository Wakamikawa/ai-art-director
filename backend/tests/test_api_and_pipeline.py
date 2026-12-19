from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.config import hash_passcode, load_config, save_config
from app.db import init_db, reset_engine
from app.main import create_app


def _png_bytes(color: tuple[int, int, int] = (70, 110, 120), size: tuple[int, int] = (320, 200)) -> bytes:
    im = Image.new("RGB", size, color)
    d = ImageDraw.Draw(im)
    d.rectangle([40, 40, 140, 120], fill=(210, 150, 90))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AI_ART_DIRECTOR_DATA_DIR", str(tmp_path))
    reset_engine()
    init_db()
    app = create_app()
    with TestClient(app) as c:
        yield c
    reset_engine()


def test_full_mock_pipeline_and_review_iteration(client: TestClient):
    # 1. 新建项目
    r = client.post("/api/projects", json={"name": "测试项目", "description": "单元测试用"})
    assert r.status_code == 200
    pid = r.json()["id"]

    # 2. 上传参考图 + 重复哈希去重测试
    img1 = _png_bytes((50, 80, 95))
    r_up = client.post(
        f"/api/projects/{pid}/refs",
        data={"category": "render", "note": "只学雾气光影"},
        files=[("files", ("ref1.png", img1, "image/png"))],
    )
    assert r_up.status_code == 200
    assert len(r_up.json()["imported"]) == 1
    ref_id = r_up.json()["imported"][0]["id"]

    r_dup = client.post(
        f"/api/projects/{pid}/refs",
        data={"category": "render"},
        files=[("files", ("ref1_copy.png", img1, "image/png"))],
    )
    assert r_dup.status_code == 200
    assert len(r_dup.json()["duplicates"]) == 1

    # 3. 跨栏拖动改类别
    r_mv = client.patch(f"/api/refs/{ref_id}", json={"category": "design", "weight": 3})
    assert r_mv.status_code == 200
    assert r_mv.json()["category"] == "design"
    assert r_mv.json()["weight"] == 3

    # 4. 离线参考解析 -> 生成 Style Bible v1，修改保存 -> v2
    r_an = client.post(f"/api/projects/{pid}/analyze-refs", json={"engine_mode": "mock"})
    assert r_an.status_code == 200
    b1 = r_an.json()["bible"]
    assert b1["version"] == 1
    assert len(b1["content"]["render"]["palette"]) >= 2

    b1["content"]["summary_zh"] = "用户手动修订版规范"
    r_b2 = client.post(f"/api/projects/{pid}/bibles", json={"content": b1["content"]})
    assert r_b2.status_code == 200
    assert r_b2.json()["version"] == 2

    # 5. 上传轴测草图 -> 验证 Brief 包含轴测平行投影约束
    scenes = client.get(f"/api/projects/{pid}/scenes").json()
    scene_id = scenes[0]["id"]
    r_sk = client.post(
        f"/api/projects/{pid}/sketches",
        data={"scene_id": str(scene_id), "sketch_type": "axonometric", "uses_color_legend": "false"},
        files=[("files", ("iso_level.png", _png_bytes((180, 185, 190)), "image/png"))],
    )
    assert r_sk.status_code == 200
    sk_id = r_sk.json()[0]["id"]

    r_brief = client.post(
        f"/api/scenes/{scene_id}/prepare-brief",
        json={"sketch_ids": [sk_id], "render_preset": "cel_2tone", "num_variants": 1, "engine_mode": "mock"},
    )
    assert r_brief.status_code == 200
    brief = r_brief.json()["brief"]
    assert "无透视消失点" in brief["projection_constraint"] or "平行投影" in brief["projection_constraint"]
    assert "vanishing point" in brief["negative"].lower()

    # 6. 提交 Mock 生成并强制第 1 轮低分 -> 自动触发第 2 轮精修形成 parent_id 版本链
    r_job = client.post(
        f"/api/scenes/{scene_id}/jobs",
        json={
            "brief": brief,
            "engine_mode": "mock",
            "auto_review": True,
            "run_sync": True,
            "extra_review_hint": "FORCE_LOW_SCORE_ROUND_1",
        },
    )
    assert r_job.status_code == 200
    job_id = r_job.json()["id"]
    job_detail = client.get(f"/api/jobs/{job_id}").json()
    assert job_detail["status"] == "succeeded"
    imgs = job_detail["images"]
    assert len(imgs) == 2, f"Expected 2 rounds of images (auto-revision), got {len(imgs)}"
    assert imgs[0]["parent_id"] is None
    assert imgs[1]["parent_id"] == imgs[0]["id"]
    assert imgs[0]["reviews"][0]["overall"] < 7.0
    assert imgs[1]["reviews"][0]["overall"] >= 7.0

    # 7. 导出原图 + 设计说明.md
    r_exp = client.post(f"/api/images/{imgs[1]['id']}/export")
    assert r_exp.status_code == 200
    assert Path(r_exp.json()["image_path"]).exists()
    assert Path(r_exp.json()["design_doc_path"]).exists()


def test_budget_guard_and_lan_auth(client: TestClient):
    # 预算超限拦截
    cfg = load_config()
    cfg.single_job_limit_usd = 0.05
    cfg.allow_lan = True
    cfg.lan_passcode_hash = hash_passcode("secret123")
    save_config(cfg)

    p = client.post("/api/projects", json={"name": "预算测试"}).json()
    scene_id = client.get(f"/api/projects/{p['id']}/scenes").json()[0]["id"]
    r_block = client.post(
        f"/api/scenes/{scene_id}/jobs",
        json={
            "brief": {"variants": [{"label": "v1", "prompt": "test"}]},
            "engine_mode": "api",
            "tier": "standard_2k",
            "force_confirm": False,
        },
    )
    assert r_block.status_code == 402

    # 模拟非本机 IP 访问受保护接口 -> 必须返回 401
    r_unauth = client.get("/api/projects", headers={"X-Test-Remote-Addr": "100.64.0.9"})
    assert r_unauth.status_code == 401

    # 口令登录后持 Bearer token 放行
    r_login = client.post("/api/auth/login", json={"passcode": "secret123"})
    assert r_login.status_code == 200
    token = r_login.json()["token"]
    r_ok = client.get(
        "/api/projects",
        headers={"X-Test-Remote-Addr": "100.64.0.9", "Authorization": f"Bearer {token}"},
    )
    assert r_ok.status_code == 200


def test_cancel_pending_and_finished_jobs(client: TestClient):
    p = client.post("/api/projects", json={"name": "取消任务测试"}).json()
    pid = p["id"]
    scene_id = client.get(f"/api/projects/{pid}/scenes").json()[0]["id"]

    # 提交 1 个 agent 参考解析任务 + 1 个 agent 生成任务
    r_an = client.post(f"/api/projects/{pid}/analyze-refs", json={"engine_mode": "agent"})
    assert r_an.status_code == 200
    job1_id = r_an.json()["job_id"]

    r_gen = client.post(
        f"/api/scenes/{scene_id}/jobs",
        json={
            "brief": {"variants": [{"label": "v1", "prompt": "test"}]},
            "engine_mode": "agent",
        },
    )
    assert r_gen.status_code == 200

    assert client.get("/api/health").json()["pending_agent_jobs"] == 2

    # 单条取消 + 幂等重复调用
    r_c1 = client.post(f"/api/jobs/{job1_id}/cancel")
    assert r_c1.status_code == 200
    assert r_c1.json()["status"] == "cancelled"
    r_c1_again = client.post(f"/api/jobs/{job1_id}/cancel")
    assert r_c1_again.status_code == 200
    assert r_c1_again.json()["status"] == "cancelled"
    assert client.get("/api/health").json()["pending_agent_jobs"] == 1

    # 批量取消剩余 awaiting_agent 待办
    r_all = client.post("/api/jobs/cancel-pending")
    assert r_all.status_code == 200
    assert r_all.json()["cancelled_count"] == 1
    assert client.get("/api/health").json()["pending_agent_jobs"] == 0

    # 已完成的任务不可取消 -> 返回 400
    r_done = client.post(
        f"/api/scenes/{scene_id}/jobs",
        json={
            "brief": {"variants": [{"label": "v1", "prompt": "done"}]},
            "engine_mode": "mock",
            "auto_review": False,
            "run_sync": True,
        },
    )
    assert r_done.status_code == 200
    done_id = r_done.json()["id"]
    r_err = client.post(f"/api/jobs/{done_id}/cancel")
    assert r_err.status_code == 400
