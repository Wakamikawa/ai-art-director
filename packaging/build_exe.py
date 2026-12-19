from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND_DIST = ROOT / "frontend" / "dist"
ASSETS = ROOT / "assets"
PROMPTS = BACKEND / "app" / "prompts"


def main() -> int:
    if not (FRONTEND_DIST / "index.html").exists():
        print("ERROR: 请先构建 frontend/dist (npm.cmd run build)")
        return 1

    py = BACKEND / ".venv" / "Scripts" / "python.exe"
    cmd = [
        str(py),
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--name",
        "AI主美",
        "--paths",
        str(BACKEND),
        "--add-data",
        f"{FRONTEND_DIST};frontend/dist",
        "--add-data",
        f"{ASSETS};assets",
        "--add-data",
        f"{PROMPTS};backend/app/prompts",
        "--collect-submodules",
        "uvicorn",
        "--collect-submodules",
        "webview",
        "--collect-submodules",
        "keyring.backends",
        "--hidden-import",
        "sklearn.utils._typedefs",
        "--hidden-import",
        "sklearn.neighbors._partition_nodes",
        "--distpath",
        str(ROOT / "dist"),
        "--workpath",
        str(ROOT / "build"),
        "--specpath",
        str(ROOT / "packaging"),
        str(BACKEND / "desktop.py"),
    ]
    print("Running PyInstaller...")
    res = subprocess.run(cmd, cwd=str(ROOT))
    if res.returncode != 0:
        return res.returncode

    # 同步最新预置 data/ 数据库至 dist/AI主美/data 方便开箱即用
    src_data = ROOT / "data"
    dst_data = ROOT / "dist" / "AI主美" / "data"
    if src_data.exists():
        import shutil

        if dst_data.exists():
            shutil.rmtree(dst_data)
        shutil.copytree(src_data, dst_data)
        print(f"已同步最新预置示例数据至 {dst_data}")

    print(f"打包完成：{ROOT / 'dist' / 'AI主美' / 'AI主美.exe'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
