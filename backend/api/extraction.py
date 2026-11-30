"""抓取任务路由（阶段A：卖家抓取 / 产品抓取）"""

from flask import Blueprint, request, jsonify
from api.auth import login_required
from tasks import task_manager, run_seller_fetch_task, run_product_fetch_task
from config import CURL_FILE_PATH
import os

extraction_bp = Blueprint('extraction', __name__)


def _validate_and_start(start_func):
    """校验参数并启动任务"""
    data = request.get_json()
    category_ids = data.get("category_ids", [])
    force = data.get("force", False)

    if not category_ids:
        return jsonify({"success": False, "error": "请选择至少一个分类"}), 400

    if not os.path.exists(CURL_FILE_PATH):
        return jsonify({"success": False, "error": "请先配置 product-list-search"}), 400

    task_id = start_func(category_ids, force)

    return jsonify({
        "success": True,
        "data": {"task_id": task_id, "message": "任务已启动"}
    })


@extraction_bp.route('/api/seller-fetch', methods=['POST'])
@login_required
def seller_fetch():
    """启动卖家抓取任务（阶段A1）：搜索卖家写入 tracking 表"""
    try:
        return _validate_and_start(run_seller_fetch_task)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@extraction_bp.route('/api/product-fetch', methods=['POST'])
@login_required
def product_fetch():
    """启动产品抓取任务（阶段A2）：从 tracking 表取卖家抓产品写库"""
    try:
        return _validate_and_start(run_product_fetch_task)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@extraction_bp.route('/api/tasks/<task_id>', methods=['GET'])
@login_required
def get_task_status(task_id):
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
            "current": task.get("current", 0),
            "total": task.get("total", 0),
            "message": task["message"],
            "start_time": task["start_time"],
            "end_time": task["end_time"],
            "recent_logs": task["logs"][-50:],
            "category_ids": task.get("category_ids", [])
        }
    })


@extraction_bp.route('/api/tasks/latest', methods=['GET'])
@login_required
def get_latest_task():
    """获取指定类型的最新任务（用于前端判断是否有运行中任务）"""
    task_type = request.args.get('task_type', '')
    task = task_manager.get_latest_task(task_type)
    if not task:
        return jsonify({"success": True, "data": None})
    return jsonify({"success": True, "data": task})
