# gigab2b-fetch

从 `gigab2b/web` 抽取出的独立 Web 数据平台（页面标识 v1.2.0，API 自报 v2.0.0）。技术栈为 **Flask + 原生 HTML/CSS/JS + SQLite + APScheduler**，通过浏览器导出的 cURL 配置复用 GigaB2B 平台登录态，完成卖家/产品抓取、库存同步、动销分析、数据查询与 Excel 导出。

本工程只保留代码；数据库、导出文件、运行日志和 cURL 凭据均在运行时生成，不纳入版本管理。

---

## 目录结构

```
gigab2b-fetch/
├── backend/
│   ├── app.py                  # Flask 入口，注册蓝图、静态资源与调度器
│   ├── config.py               # 路径、分类、限流、调度与账号配置
│   ├── database.py             # SQLite 建表与旧表迁移
│   ├── tasks.py                # 后台线程任务编排与内存态管理
│   ├── scheduler.py            # APScheduler 定时任务与执行日志
│   ├── api/                    # 认证、分类、产品、卖家、抓取、同步、导出、日志、设置、调度等蓝图
│   ├── models/                 # products / sellers / seller_products / sync_tracking 数据模型
│   ├── services/               # API 封装、解析器、抓取/同步服务、原子能力、Excel 导出
│   └── requirements.txt
├── frontend/                   # 单页前端：index.html + css/style.css + js/app.js
├── start.bat / stop.bat        # Windows 启停脚本
└── product-list-search.txt     # 运行时生成：cURL 配置（含登录凭据，勿提交）
```

运行期还会生成 `database/gigab2b_products.db`、`products/`（导出文件）、`logs/` 和 `categories/` 目录，均已被 `.gitignore` 忽略。

---

## 快速开始

环境：Python 3.8+（代码使用 `sqlite3` JSON 函数，建议 SQLite 3.38+）。

```bash
pip install -r backend/requirements.txt
python backend/app.py
```

在 Windows 上也可直接双击根目录的 `start.bat`，它会安装依赖并启动服务。

- 应用首页：<http://localhost:5000/>（自动跳转到 `/web/index.html`）
- API 信息：<http://localhost:5000/api>
- 默认账号：`admin` / `admin`
- 服务监听 `0.0.0.0:5000`，`debug=False`

建议在生产环境通过环境变量覆盖默认凭据：

| 变量 | 作用 | 默认值 |
| --- | --- | --- |
| `ADMIN_USER` | 登录用户名 | `admin` |
| `ADMIN_PASS` | 登录密码 | `admin` |
| `SECRET_KEY` | Flask session 签名密钥 | 每次启动随机生成 |
| `RATE_LIMIT_DELAY_MS` | 上游 API 最小请求间隔（毫秒），默认 10 | `10` |

### 首次使用必须配置 cURL

抓取、同步和动销趋势都依赖 GigaB2B 的登录态。进入「设置 → Product List Search 配置」，粘贴从浏览器开发者工具复制的 `product/list/search` 请求 cURL 命令并保存；也可以直接写入工程根目录的 `product-list-search.txt`。

解析器（`backend/services/curl_parser.py`）识别以下形式：

```text
curl '<url>' -H '<header>: <value>' -b '<cookie-string>' --data-raw '<json>'
```

注意：

- URL 需包含 `/product/list/search`，程序据此推导出 `/product/list/list` 详情接口；
- Cookie 可来自 `-b` 参数或 `-H 'Cookie: ...'`；
- `--data-raw` 中的 JSON 作为基础 payload，其中 `search` 字段会被移除；
- 令牌过期时任务会失败并提示更新该配置；
- 该文件包含 Cookie/令牌，**已加入 `.gitignore`，请勿提交或公开分享**。

启动后 `DatabaseManager()` 会自动建库，并预置 17 个一级分类（家具、花园与户外、健身与运动等，见 `config.py` 的 `CATEGORY_IDS`）。

---

## 功能与数据流

侧边栏共 9 个模块：

| 模块 | 主要能力 |
| --- | --- |
| 数据概览 | 产品/卖家总数、最近抓取与库存同步时间、按分类的抓取与同步统计 |
| 卖家抓取 | 选择分类搜索卖家，卖家 ID 写入 `seller_sync_tracking`；查看分类抓取记录与任务进度 |
| 产品抓取 | 从 tracking 表取待抓取卖家，搜索产品 ID、批量取详情并写入 `products`；支持强制重抓 |
| 库存同步 | 按分类同步产品库存趋势，计算 3/7/14/30 天库存变化；单次手动同步仅支持一个分类 |
| 定时任务 | 三类任务独立配置，支持每天固定时间或间隔 N 小时，保存即生效，可查看执行日志与细节 |
| 产品数据 | 多条件筛选、分页、收藏、备注、Excel 导出与下载 |
| 产品动销 | 按库存变化区间（3/7/14/30 天）排序筛选，查看实时库存/价格趋势，导出 Excel |
| 卖家信息 | 卖家列表与详情、按同步时间筛选、指定卖家手动同步产品/库存、导出卖家信息 |
| 设置 | 查看和保存 cURL 配置 |

### 抓取与同步链路

1. **卖家抓取（A1）**：按分类分页搜索卖家 → 去重 → UPSERT 到 `seller_sync_tracking`（`pending`）。
2. **产品抓取（A2）**：逐卖家搜索产品 ID → 按 100 个一批取详情 → 解析后写 `products` / `seller_products`，刷新卖家状态。任务会忽略已被其它任务占用的卖家。
3. **库存同步（B）**：调用库存趋势接口 → 以最新日期为基准回看 3/7/14/30 天 → 更新当前库存、同步时间和区间变化；无趋势数据时仅刷新同步时间，避免反复重试。
4. **指定卖家同步**：复用同一套「同步产品 / 同步库存」原子能力。同一卖家同一时刻只允许一个原子能力执行，重复请求直接返回 409，不排队；运行态记录在进程内存中。

所有上游请求经过全局线程安全限流器，跨任务线程共享最小请求间隔；`requests.Session` 禁用系统代理以避免 Windows 代理未启动时连接失败。

### 定时任务

- 任务类型：`seller_fetch`（卖家抓取）、`product_fetch`（产品抓取）、`inventory_sync`（库存同步）。
- 配置持久化在 `schedule_configs` 表，时区固定 `Asia/Shanghai`；保存配置后立即重载调度。
- 同类型任务已在运行时，本次触发默认跳过并记 `skipped` 日志；产品抓取例外，按卖家粒度避让。
- 执行结果写入 `schedule_logs`：状态、耗时、统计摘要及逐条明细日志；库存同步配置多个分类时按顺序逐个执行。
- 调度器与任务状态均为进程内存态，**服务重启后需重新配置任务调度（配置本身保留在数据库），未完成任务不会恢复**。

---

## API 概览

除 `/api/auth/login`、`/api/auth/logout`、`/api/auth/me` 外，所有接口都需要 Flask session（浏览器请求自动携带 Cookie）。统一响应格式为 `{"success": bool, "data": ..., "error": ...}`。

| 分组 | 接口 |
| --- | --- |
| 认证 | `POST /api/auth/login`、`POST /api/auth/logout`、`GET /api/auth/me` |
| 概览与分类 | `GET /api/stats`、`GET /api/categories` |
| 抓取 | `POST /api/seller-fetch`、`POST /api/product-fetch`、`GET /api/tasks/<id>`、`GET /api/tasks/latest` |
| 兼容同步接口 | `POST /api/sync-tasks/seller-sync`、`POST /api/sync-tasks/product-sync`、`GET /api/sync-tasks`、`GET /api/sync-tasks/<id>`、`POST /api/sync-tasks/<id>/stop` |
| 卖家 | `GET /api/sellers`、`GET /api/sellers/<id>`、`POST /api/sellers/sync`、`GET /api/sellers/tasks/<id>`、`POST /api/sellers/tasks/<id>/stop`、`POST /api/sellers/export` |
| 原子能力 | `GET /api/atomic-tasks/running`、`GET /api/atomic-tasks/last` |
| 产品 | `GET /api/products`、`GET /api/dates`、`POST /api/products/favorite`、`GET/POST /api/products/remark`、`GET /api/products/movement`、`GET /api/products/movement/trend` |
| 导出 | `POST /api/products/export`、`POST /api/products/movement/export`、`GET/DELETE /api/export/history`、`GET /api/download/<filename>` |
| 日志与设置 | `GET /api/logs`、`GET/POST /api/settings/curl` |
| 定时任务 | `GET/PUT /api/schedule/configs`、`GET /api/schedule/logs`、`GET /api/schedule/logs/<id>` |
| 元数据 | `GET /api`（接口清单） |

前端在任务执行期间通过轮询刷新状态（通常每 2 秒），页面数据来自上述接口。

---

## 主要配置（`backend/config.py`）

| 配置项 | 含义 |
| --- | --- |
| `PROJECT_ROOT` | 指向本工程根目录；数据库、导出文件等运行数据都放在这里 |
| `CATEGORY_IDS` / `CATEGORY_NAME_MAP` | 17 个预制一级分类及名称 |
| `DEFAULT_COUNTRY_ID` | 预制分类的国家/站点 ID（223） |
| `SELLER_SEARCH_LIMIT` | 搜索接口分页大小（36） |
| `PRODUCT_LIST_BATCH_SIZE` | 产品详情批量接口每批数量（100） |
| `RATE_LIMIT_DELAY_MS` | 上游 API 请求最小间隔（默认 10ms） |
| `SCHEDULE_DEFAULT` | 三类定时任务的默认启用状态与时间 |
| `DEFAULT_USERNAME` / `DEFAULT_PASSWORD` | 可经 `ADMIN_USER` / `ADMIN_PASS` 覆盖 |

数据库表包括 `products`、`sellers`、`seller_products`、`seller_sync_tracking`、`categories`、`extraction_logs`、`schedule_configs`、`schedule_logs`、`export_history`；`DatabaseManager` 启动时会对旧表结构做兼容迁移。

---

## 使用注意

- 这是面向单进程部署的桌面/内网工具：任务进度、原子能力锁和调度器都在进程内存中，多实例部署会导致状态不一致。
- 上游 GigaB2B 接口地址与部分接口路径硬编码在 `backend/services/web_api.py`；登录态依赖 cURL 配置中的 Cookie，有效期以平台为准。
- 导出的 Excel 位于 `products/`，可在页面「导出历史」下载；该目录被 Git 忽略。
- `stop.bat` 通过占用 5000 端口关闭进程，请确认该端口未被其它服务使用。
- 本工程从原 `gigab2b/web` 抽取，未包含原始数据文件；首次运行需要从零执行抓取与同步。
