from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from app.db import get_session, init_db, reset_engine
from app.models import Job, Project, Scene


def test_mcp_stdio_tools_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AI_ART_DIRECTOR_DATA_DIR", str(tmp_path))
    reset_engine()
    init_db()

    import mcp_stdio

    # 创建项目与待办任务
    with get_session() as s:
        p = Project(name="MCP测试项目", description="测试 Agent 接单")
        s.add(p)
        s.commit()
        s.refresh(p)
        sc = Scene(project_id=p.id or 0, name="场景1", prompt_zh="古刹悬崖")
        s.add(sc)
        s.commit()
        s.refresh(sc)
        j = Job(
            project_id=p.id or 0,
            scene_id=sc.id,
            job_type="generate",
            engine_mode="agent",
            status="awaiting_agent",
            status_message="等待接单",
        )
        s.add(j)
        s.commit()
        s.refresh(j)
        pid, jid = p.id or 0, j.id or 0

    pending = mcp_stdio.list_pending_jobs()
    assert pending["count"] == 1
    assert pending["jobs"][0]["job_id"] == jid

    detail = mcp_stdio.get_job_detail(jid)
    assert detail["job"]["id"] == jid

    sb_res = mcp_stdio.save_style_bible(pid, json.dumps({"summary_zh": "Agent 生成规范"}))
    assert sb_res["saved"] is True and sb_res["version"] == 1

    # 模拟提交外部生成图与审稿评分
    gen_img = tmp_path / "agent_out.png"
    Image.new("RGB", (640, 360), (40, 65, 70)).save(gen_img)

    sub = mcp_stdio.submit_generated_image(jid, str(gen_img), variant_label="Agent 主视图", round_num=1)
    assert sub["submitted"] is True
    img_id = sub["image_id"]

    rev = mcp_stdio.save_review(
        img_id,
        json.dumps(
            {
                "scores": {
                    "proportion": 8.5,
                    "exaggeration": 9.0,
                    "render_style": 8.8,
                    "palette": 9.0,
                    "materials": 8.4,
                    "content_completeness": 8.5,
                    "layout_match": 8.6,
                    "projection": 9.0,
                    "artifacts": 8.9,
                },
                "overall": 8.7,
                "issues": [],
                "edit_plan": {"mode": "instruct_edit", "instruction_zh": "达标", "instruction_en": "OK"},
            }
        ),
    )
    assert rev["saved"] is True and rev["overall"] == 8.7

    upd = mcp_stdio.update_job_status(jid, "succeeded", "Agent 执行完成", 100)
    assert upd["updated"] is True
    assert mcp_stdio.list_pending_jobs()["count"] == 0
    reset_engine()
