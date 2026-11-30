"""GigaB2B 数据平台 - Flask 应用入口

按功能拆分后的主入口，注册所有蓝图路由
"""

import os
import sys
import secrets
from flask import Flask, redirect, jsonify
from flask_cors import CORS

# 确保能导入同目录模块
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from config import FRONTEND_DIR, DEFAULT_USERNAME, DEFAULT_PASSWORD
from database import DatabaseManager

# 初始化数据库
DatabaseManager()

app = Flask(__name__, static_folder=FRONTEND_DIR, static_url_path='/web')
app.secret_key = os.environ.get('SECRET_KEY', secrets.token_hex(32))
CORS(app, supports_credentials=True)

# ========== 注册蓝图 ==========
from api.auth import auth_bp
from api.categories import categories_bp
from api.products import products_bp
from api.extraction import extraction_bp
from api.sync_tasks import sync_tasks_bp
from api.export import export_bp
from api.stats import stats_bp
from api.settings import settings_bp
from api.logs import logs_bp
from api.sellers import sellers_bp
from api.schedule import schedule_bp
from api.atomic_tasks import atomic_tasks_bp
from scheduler import schedule_manager

app.register_blueprint(auth_bp)
app.register_blueprint(categories_bp)
app.register_blueprint(products_bp)
app.register_blueprint(extraction_bp)
app.register_blueprint(sync_tasks_bp)
app.register_blueprint(export_bp)
app.register_blueprint(stats_bp)
app.register_blueprint(settings_bp)
app.register_blueprint(logs_bp)
app.register_blueprint(sellers_bp)
app.register_blueprint(schedule_bp)
app.register_blueprint(atomic_tasks_bp)

# 启动定时任务调度器
schedule_manager.start()


# ========== 基础路由 ==========

@app.route('/')
def index():
    return redirect('/web/index.html')


@app.route('/api', methods=['GET'])
def api_info():
    return jsonify({
        "success": True,
        "data": {
            "name": "GigaB2B API Web",
            "version": "2.0.0",
            "endpoints": [
                {"path": "/api/auth/login", "method": "POST", "desc": "登录"},
                {"path": "/api/auth/logout", "method": "POST", "desc": "登出"},
                {"path": "/api/auth/me", "method": "GET", "desc": "当前用户"},
                {"path": "/api/settings/curl", "method": "GET/POST", "desc": "curl配置"},
                {"path": "/api/categories", "method": "GET", "desc": "获取分类列表"},
                {"path": "/api/stats", "method": "GET", "desc": "获取统计信息"},
                {"path": "/api/seller-fetch", "method": "POST", "desc": "启动卖家抓取"},
                {"path": "/api/product-fetch", "method": "POST", "desc": "启动产品抓取"},
                {"path": "/api/tasks/<id>", "method": "GET", "desc": "获取任务状态"},
                {"path": "/api/sync-tasks/seller-sync", "method": "POST", "desc": "卖家抓取（兼容旧接口）"},
                {"path": "/api/sync-tasks/product-sync", "method": "POST", "desc": "产品详情同步"},
                {"path": "/api/sync-tasks/inventory-fill", "method": "POST", "desc": "库存补全"},
                {"path": "/api/sync-tasks", "method": "GET", "desc": "同步任务列表"},
                {"path": "/api/products", "method": "GET", "desc": "获取产品列表"},
                {"path": "/api/products/movement", "method": "GET", "desc": "产品动销"},
                {"path": "/api/products/export", "method": "POST", "desc": "导出产品"},
                {"path": "/api/export/history", "method": "GET/DELETE", "desc": "导出历史"},
                {"path": "/api/dates", "method": "GET", "desc": "获取日期列表"},
            ]
        }
    })


if __name__ == '__main__':
    print("=" * 60)
    print("GigaB2B 数据平台 v2.0")
    print("=" * 60)
    print(f"API Endpoint: http://localhost:5000")
    print(f"Frontend: http://localhost:5000/web/")
    print(f"Default Account: {DEFAULT_USERNAME} / {DEFAULT_PASSWORD}")
    print("=" * 60)
    app.run(host='0.0.0.0', port=5000, debug=False)
