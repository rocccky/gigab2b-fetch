"""原子能力运行态路由

- GET /api/atomic-tasks/running  查询正在执行的指定卖家同步原子能力
- GET /api/atomic-tasks/last     查询指定卖家最近一次的原子能力执行情况

卖家信息页据此为对应按钮加亮色（原子能力执行中），并在「任务状态」弹窗中查看
最近一次执行情况（含产品抓取、库存同步菜单及定时任务发起的执行）。
"""

from flask import Blueprint, request, jsonify
from api.auth import login_required
from services.atomic_sync import atomic_sync_registry

atomic_tasks_bp = Blueprint('atomic_tasks', __name__)


@atomic_tasks_bp.route('/api/atomic-tasks/running', methods=['GET'])
@login_required
def list_running_atomic_tasks():
    """查询运行中的原子能力；传 seller_id 时仅返回该卖家"""
    try:
        seller_id = request.args.get('seller_id', type=int)
        if seller_id:
            item = atomic_sync_registry.get_running(seller_id)
            return jsonify({"success": True, "data": [item] if item else []})
        return jsonify({"success": True, "data": atomic_sync_registry.get_running()})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@atomic_tasks_bp.route('/api/atomic-tasks/last', methods=['GET'])
@login_required
def get_last_atomic_tasks():
    """查询指定卖家最近一次的原子能力执行情况（products / inventory 各一条）"""
    try:
        seller_id = request.args.get('seller_id', type=int)
        if not seller_id:
            return jsonify({"success": False, "error": "缺少 seller_id"}), 400
        return jsonify({"success": True, "data": atomic_sync_registry.get_last(seller_id)})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500
