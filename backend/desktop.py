from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import httpx
import uvicorn

from app.config import get_data_dir, get_frontend_dist_dir, load_config
from app.db import init_db
from app.main import app


def _pick_free_port(preferred: int, host: str) -> int:
    for port in (preferred, preferred + 1, preferred + 2, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, port))
                return s.getsockname()[1]
            except OSError:
                continue
    return preferred


def _start_server(host: str, port: int) -> tuple[uvicorn.Server, threading.Thread]:
    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    return server, t


def _wait_health(port: int, timeout: float = 15.0) -> bool:
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{port}/api/health"
    while time.time() < deadline:
        try:
            r = httpx.get(url, timeout=1.5)
            if r.status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(0.2)
    return False


def _ensure_stdio_for_windowed() -> None:
    """在 pythonw.exe 无控制台模式下避免 sys.stdout / sys.stderr 为 None 导致 uvicorn 报错。"""
    if sys.stdout is None or sys.stderr is None:
        log_path = get_data_dir() / "desktop.log"
        log_file = log_path.open("a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = log_file
        if sys.stderr is None:
            sys.stderr = log_file


def main() -> int:
    _ensure_stdio_for_windowed()
    parser = argparse.ArgumentParser(description="AI 主美 · 场景概念图工作台")
    parser.add_argument("--self-test", action="store_true", help="启动内部服务并执行健康自检后退出")
    parser.add_argument("--browser", action="store_true", help="以系统默认浏览器打开而不是 pywebview 窗口")
    parser.add_argument("--port", type=int, default=0, help="覆盖监听端口")
    args = parser.parse_args()

    init_db()
    cfg = load_config()
    host = "0.0.0.0" if cfg.allow_lan else "127.0.0.1"
    port = args.port or _pick_free_port(cfg.port, host)
    server, _ = _start_server(host, port)

    if not _wait_health(port):
        print("ERROR: 内部 FastAPI 服务启动超时", file=sys.stderr)
        return 1

    if args.self_test:
        r_idx = httpx.get(f"http://127.0.0.1:{port}/", timeout=5.0)
        r_proj = httpx.get(f"http://127.0.0.1:{port}/api/projects", timeout=5.0)
        img_checked = 0
        img_ok = True
        if r_proj.status_code == 200 and r_proj.json():
            for p in r_proj.json():
                det = httpx.get(f"http://127.0.0.1:{port}/api/projects/{p['id']}", timeout=5.0).json()
                urls = (
                    [r.get("thumb_url") for r in det.get("refs", [])]
                    + [r.get("file_url") for r in det.get("refs", [])]
                    + [s.get("thumb_url") for s in det.get("sketches", [])]
                    + [im.get("thumb_url") for im in det.get("images", [])]
                    + [im.get("file_url") for im in det.get("images", [])]
                )
                for u in urls:
                    if not u or not u.startswith("/files/"):
                        img_ok = False
                        print(f"INVALID_IMAGE_URL: {u!r}", file=sys.stderr)
                        break
                    ri = httpx.get(f"http://127.0.0.1:{port}{u}", timeout=5.0)
                    ct = ri.headers.get("content-type", "")
                    if ri.status_code != 200 or not ct.startswith("image/"):
                        img_ok = False
                        print(f"BROKEN_IMAGE: {u} status={ri.status_code} ct={ct}", file=sys.stderr)
                        break
                    img_checked += 1
        ok = r_idx.status_code == 200 and r_proj.status_code == 200 and "AI 主美" in r_idx.text and img_ok
        server.should_exit = True
        if ok:
            print(f"SELF_TEST_OK port={port} images_verified={img_checked} data_dir={get_data_dir()} dist={get_frontend_dist_dir()}")
            return 0
        print(f"SELF_TEST_FAIL status={r_idx.status_code}/{r_proj.status_code} img_ok={img_ok}", file=sys.stderr)
        return 2

    url = f"http://127.0.0.1:{port}"
    print(f"AI 主美工作台已启动：{url} (监听 {host}:{port})")

    if args.browser:
        webbrowser.open(url)
        try:
            while True:
                time.sleep(1.0)
        except KeyboardInterrupt:
            server.should_exit = True
            return 0

    try:
        import webview

        webview.create_window(
            "AI 主美 · 场景概念图工作台",
            url=url,
            width=1440,
            height=920,
            min_size=(1024, 680),
        )
        webview.start(debug=False)
    except Exception as exc:
        print(f"原生桌面窗口初始化失败（{exc}），自动切换至浏览器打开 {url}")
        webbrowser.open(url)
        try:
            while True:
                time.sleep(1.0)
        except KeyboardInterrupt:
            pass
    finally:
        server.should_exit = True
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
