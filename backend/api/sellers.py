"""卖家信息路由（卖家信息菜单）

提供：
- GET /api/sellers          卖家列表（含产品数、产品最后同步时间、库存同步时间）
- GET /api/sellers/<id>     卖家详情（含其产品列表摘要）
- POST /api/sellers/sync    指定卖家手动同步（支持表中不存在的卖家ID）
"""

import os

from flask import Blueprint, request, jsonify
from api.auth import login_required
from tasks import task_manager, run_seller_sync_task, stop_task
from database import DatabaseManager
from models.seller import SellerModel
from services.export_service import ExportService
from datetime import datetime

sellers_bp = Blueprint('sellers', __name__)


def _fmt_time(ts):
    """格式化 ISO 时间戳为 yyyy-mm-dd hh:mm:ss"""
    if not ts:
        return ''
    try:
        if isinstance(ts, str) and 'T' in ts:
            ts = ts.replace('T', ' ')
        if '.' in ts:
            ts = ts.split('.')[0]
        dt = datetime.strptime(ts[:19], '%Y-%m-%d %H:%M:%S')
        return dt.strftime('%Y-%m-%d %H:%M:%S')
    except (ValueError, TypeError):
        return str(ts)[:19] if ts else ''


@sellers_bp.route('/api/sellers', methods=['GET'])
@login_required
def list_sellers():
    """卖家列表：基本信息 + 产品数 + 产品同步时间 + 库存同步时间

    支持分页(page/page_size)、卖家匹配（店铺ID/店铺Code/店铺名模糊）、
    产品同步时间与库存同步时间范围过滤（yyyy-mm-dd）
    """
    try:
        db = DatabaseManager()
        filters = {
            'keyword': request.args.get('keyword', '').strip(),
            'product_sync_start': request.args.get('product_sync_start', '').strip(),
            'product_sync_end': request.args.get('product_sync_end', '').strip(),
            'inventory_sync_start': request.args.get('inventory_sync_start', '').strip(),
            'inventory_sync_end': request.args.get('inventory_sync_end', '').strip(),
        }
        page = max(1, request.args.get('page', 1, type=int))
        page_size = max(1, min(200, request.args.get('page_size', 20, type=int)))

        seller_model = SellerModel(db)
        rows, total = seller_model.query_sellers(filters, page, page_size)

        sellers = []
        for r in rows:
            item = dict(r)
            item["product_count"] = item.get("product_count") or 0
            item["last_fetched_at"] = _fmt_time(item.get("last_fetched_at"))
            item["last_inventory_sync_time"] = _fmt_time(item.get("last_inventory_sync_time"))
            sellers.append(item)

        return jsonify({
            "success": True,
            "data": sellers,
            "total": total,
            "page": page,
            "page_size": page_size
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@sellers_bp.route('/api/sellers/export', methods=['POST'])
@login_required
def export_sellers():
    """按当前查询条件导出卖家信息"""
    try:
        data = request.get_json(silent=True) or {}
        filters = {
            'keyword': (data.get('keyword') or '').strip(),
            'product_sync_start': (data.get('product_sync_start') or '').strip(),
            'product_sync_end': (data.get('product_sync_end') or '').strip(),
            'inventory_sync_start': (data.get('inventory_sync_start') or '').strip(),
            'inventory_sync_end': (data.get('inventory_sync_end') or '').strip(),
        }

        service = ExportService()
        try:
            limit = int(data.get('limit'))
        except (TypeError, ValueError):
            limit = None
        if limit is not None and limit <= 0:
            limit = None

        filepath, total = service.export_sellers(filters, limit=limit)
        if not filepath:
            return jsonify({"success": False, "error": "没有符合条件的数据"}), 400

        return jsonify({"success": True, "data": {"filename": os.path.basename(filepath), "total": total}})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@sellers_bp.route('/api/sellers/<int:seller_id>', methods=['GET'])
@login_required
def get_seller(seller_id):
    """卖家详情：基本信息 + 其产品列表摘要"""
    try:
        db = DatabaseManager()
        with db.get_connection() as conn:
            seller = conn.execute(
                "SELECT * FROM sellers WHERE seller_id = ?", (seller_id,)
            ).fetchone()
            if not seller:
                return jsonify({"success": False, "error": "卖家不存在"}), 404

            item = dict(seller)
            item["product_count"] = conn.execute(
                "SELECT COUNT(DISTINCT product_id) as c FROM seller_products WHERE seller_id = ?",
                (seller_id,)
            ).fetchone()["c"]
            item["last_fetched_at"] = _fmt_time(conn.execute(
                "SELECT MAX(last_fetched_at) as t FROM products WHERE seller_id = ?",
                (seller_id,)
            ).fetchone()["t"])
            item["last_inventory_sync_time"] = _fmt_time(conn.execute(
                "SELECT MAX(inventory_sync_time) as t FROM products WHERE seller_id = ?",
                (seller_id,)
            ).fetchone()["t"])
            return jsonify({"success": True, "data": item})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@sellers_bp.route('/api/sellers/sync', methods=['POST'])
@login_required
def sync_seller():
    """指定卖家手动同步：产品同步（抓取卖家产品详情）和/或库存同步

    支持输入 sellers 表中不存在的卖家ID（产品同步时自动写入卖家信息）
    """
    try:
        data = request.get_json(silent=True) or {}
        seller_id = data.get("seller_id")
        sync_products = data.get("sync_products", True)
        sync_inventory = data.get("sync_inventory", True)

        if not seller_id:
            return jsonify({"success": False, "error": "请填写卖家ID"}), 400
        try:
            seller_id = int(seller_id)
        except (ValueError, TypeError):
            return jsonify({"success": False, "error": "卖家ID必须为数字"}), 400

        if not sync_products and not sync_inventory:
            return jsonify({"success": False, "error": "请至少选择产品同步或库存同步"}), 400

        # 发起前检查原子能力锁：该卖家已有能力在执行时不创建任务、不排队，直接返回提示
        task_id, holder = run_seller_sync_task(
            seller_id, sync_products=bool(sync_products), sync_inventory=bool(sync_inventory)
        )
        if holder:
            return jsonify({
                "success": False,
                "error": f"卖家 {seller_id} 正在执行{holder['capability_name']}，本次请求已忽略"
            }), 409

        mode = "产品同步" if sync_products and not sync_inventory else (
            "库存同步" if sync_inventory and not sync_products else "产品+库存同步")
        return jsonify({
            "success": True,
            "data": {
                "task_id": task_id,
                "seller_id": seller_id,
                "message": f"卖家 {seller_id} {mode}任务已启动"
            }
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@sellers_bp.route('/api/sellers/tasks/<task_id>', methods=['GET'])
@login_required
def get_seller_task(task_id):
    """获取卖家同步任务状态"""
    task = task_manager.get_task(task_id)
    if not task:
        return jsonify({"success": False, "error": "任务不存在"}), 404

    return jsonify({
        "success": True,
        "data": {
            "id": task["id"],
            "type": task["type"],
            "status": task["status"],
            "progress": task["progress"],
            "message": task["message"],
            "start_time": task["start_time"],
            "end_time": task["end_time"],
            "current_category": task.get("current_category"),
            "sync_mode": task.get("sync_mode"),
            "logs": task["logs"][-100:],
        }
    })


@sellers_bp.route('/api/sellers/tasks/<task_id>/stop', methods=['POST'])
@login_required
def stop_seller_task(task_id):
    """停止卖家同步任务"""
    success = stop_task(task_id)
    return jsonify({"success": success, "data": {"message": "已发送停止信号" if success else "无法停止任务"}})
