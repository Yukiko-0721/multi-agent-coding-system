# carla_admin

CARLA 安全仿真管理台：FastAPI 后端 + 原生 HTML/CSS/JS 前端，用于管理场景、下发 Mock / 真实 CARLA 运行、查看运行记录与演示。

- 启动：`powershell -NoProfile -ExecutionPolicy Bypass -File E:\carla-host\start_admin_gui.ps1`（默认 http://127.0.0.1:8765/）
- 手动启动：在仓库根目录执行 `python -m uvicorn carla_admin.app:app --host 127.0.0.1 --port 8765`
- 详细说明见 `E:\carla-host\ADMIN_GUI_GUIDE.md`

目录：

- `app.py`：接口、任务队列、CARLA 启停与探测、静态资源挂载
- `static/index.html`、`static/style.css`、`static/app.js`：管理台页面（离线可用，不依赖 CDN）
- `../tests/test_carla_admin.py`：接口测试
