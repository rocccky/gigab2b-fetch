# gigab2b-fetch

从 `gigab2b/web` 抽取出来的独立 Web 工程，包含 Flask 后端（`backend/`）与前端静态页面（`frontend/`）。

## 运行

```bash
cd backend
pip install -r requirements.txt
python app.py
```

Windows 下也可直接双击工程根目录的 `start.bat`（会安装依赖并启动服务）。服务地址：`http://localhost:5000`，前端页面：`http://localhost:5000/web/`。

默认登录账号密码为 `admin` / `admin`，可通过环境变量 `ADMIN_USER`、`ADMIN_PASS` 覆盖；`SECRET_KEY` 也建议在生产环境中显式设置。

## 目录说明

- `backend/`：Flask 应用入口、API 蓝图、数据模型与同步服务
- `frontend/`：页面、样式与脚本
- `start.bat` / `stop.bat`：Windows 启停脚本

运行数据目录（`categories/`、`products/`、`logs/`、`database/`）不包含在本仓库中，程序会在运行时按需创建。相关路径由 `backend/config.py` 中的 `PROJECT_ROOT` 统一指向本工程根目录。
