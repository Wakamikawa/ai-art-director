# AI 主美 · 场景概念图工作台（AI Art Director）

面向游戏场景概念设计的本地优先桌面应用与 Antigravity 双引擎工作台：将「主美大脑（参考解析 / Style Bible / 9维审稿）」与「画师手层（多参考出图 / 局部遮罩重绘 / 变体迭代）」彻底解耦，并支持通过 MCP 复用 Antigravity Agent 套餐（0 API 费）或直连 Gemini / OpenAI API。

## 快速启动

1. **双击打包好的独立程序**：`dist\AI主美\AI主美.exe`（自动打开原生桌面窗口，同时可在浏览器访问 `http://127.0.0.1:7860`）。
2. **源码模式极速启动**：双击根目录 `启动AI主美.bat`（或运行 `backend\.venv\Scripts\python.exe backend\desktop.py`）。
3. **浏览器模式**：`启动AI主美.bat --browser`。

## 核心能力

- **三类参考板（§9.1 无痛导入）**：直接拖入文件/文件夹、从浏览器网页直接拖图、悬停/点击栏位按 `Ctrl+V` 粘贴截图或图片链接、卡片跨列拖拽换类别；自动检测版权黑边一键裁剪、多画面拼图一键拆分、KMeans 真实 HEX 色板提取。
- **风格规范 Style Bible**：表单与 JSON 双视图编辑、夸张变形 0~5 级、4 套一等公民渲染预设（赛璐璐二分/三阶、写实厚涂、自然写实过渡）、版本递增历史。
- **四类草图支持**：俯视关卡图（内置 §6.2 色块语义 HSV 自动识别 + 示例图与 PS `.ase` / Krita `.gpl` 色板下载）、透视鸟瞰、轴测图（强制无透视消失点平行投影约束）、玩家透视速写与 3D 白盒截图。
- **双引擎协同**：
  - **Agent 模式**：任务进入待办后，在 Antigravity 中说「处理 AI 主美待办」或使用 `/ai-art-director`，由插件 `ai-art-director`（MCP `ai-art-director-mcp`）接单，消耗 Agent 套餐完成解析、出图与独立审稿并实时回传画廊。
  - **API 模式**：内置代理配置与连通性测试，API Key 加密存入 Windows 凭据管理器，支持月度预算守卫（默认 `$40` 对应 Google AI Ultra 5x）。
- **主美审稿画廊**：9 维 SVG 雷达图、悬停高亮问题区域红框、并排对比视图、遮罩涂抹局部重绘、版本演化树、一键导出高清 PNG + `设计说明.md`。

## 手机 / 异地安全访问（Tailscale）

1. 在本机与手机/外网电脑安装个人免费版 [Tailscale](https://tailscale.com/) 并登录同一账号。
2. 在应用「设置与代理」页勾选 **允许局域网/Tailscale 访问**，设置访问口令并保存重启。
3. 在远端设备打开 `http://<本机Tailscale_IP>:7860`，输入口令登录即可使用（本机 `127.0.0.1` 免口令）。

## 开发与测试

```powershell
# 运行后端单元与集成测试
cd backend
$env:PYTHONPATH = "."
.\.venv\Scripts\python.exe -m pytest -v

# 构建前端
cd ..\frontend
npm.cmd run build

# 重新打包独立桌面 exe
cd ..
backend\.venv\Scripts\python.exe packaging\build_exe.py
```
