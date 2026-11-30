"""定时任务配置与执行日志路由"""

import json

from flask import Blueprint, request, jsonify
from api.auth import login_required
from config import SCHEDULE_TASK_NAMES, CATEGORY_NAME_MAP
from scheduler import schedule_manager

schedule_bp = Blueprint('schedule', __name__)


def _fmt_time(ts):
    """格式化 ISO 时间戳为 yyyy-mm-dd hh:mm:ss"""
    if not ts:
        return ''
    try:
        if isinstance(ts, str) and 'T' in ts:
            ts = ts.replace('T', ' ')
        if '.' in ts:
            ts = ts.split('.')[0]
        return ts[:19]
    except (ValueError, TypeError):
        return str(ts)[:19] if ts else ''


@schedule_bp.route('/api/schedule/configs', methods=['GET'])
@login_required
def get_schedule_configs():
    """获取定时任务配置（三个阶段独立配置）"""
    try:
        return jsonify({"success": True, "data": schedule_manager.get_configs()})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@schedule_bp.route('/api/schedule/configs', methods=['PUT'])
@login_required
def save_schedule_configs():
    """保存定时任务配置（保存后即时重载调度）"""
    try:
        data = request.get_json(silent=True) or {}
        configs = data.get('configs') or []
        return jsonify({"success": True, "data": schedule_manager.save_configs(configs)})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@schedule_bp.route('/api/schedule/logs', methods=['GET'])
@login_required
def list_schedule_logs():
    """定时任务执行日志列表（支持按阶段过滤，最多返回 100 条）"""
    try:
        from database import DatabaseManager
        db = DatabaseManager()
        task_type = request.args.get('task_type', '')
        limit = min(request.args.get('limit', 100, type=int), 200)

        sql = 'SELECT * FROM schedule_logs'
        params = []
        if task_type:
            sql += ' WHERE task_type = ?'
            params.append(task_type)
        sql += ' ORDER BY id DESC LIMIT ?'
        params.append(limit)

        with db.get_connection() as conn:
            rows = conn.execute(sql, params).fetchall()

        records = []
        for r in rows:
            try:
                category_ids = json.loads(r['category_ids'] or '[]')
            except (ValueError, TypeError):
                category_ids = []
            cat_names = [f"{cid}({CATEGORY_NAME_MAP.get(cid, '')})" for cid in category_ids]
            records.append({
                "id": r['id'],
                "task_type": r['task_type'],
                "name": SCHEDULE_TASK_NAMES.get(r['task_type'], r['task_type']),
                "trigger_time": _fmt_time(r['trigger_time']),
                "status": r['status'],
                "category_ids": category_ids,
                "category_text": '，'.join(cat_names) if cat_names else '全部分类',
                "duration_ms": r['duration_ms'],
                "message": r['message'] or '',
                "has_detail": bool(r['detail_logs']),
            })
        return jsonify({"success": True, "data": records})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@schedule_bp.route('/api/schedule/logs/<int:log_id>', methods=['GET'])
@login_required
def get_schedule_log_detail(log_id):
    """定时任务执行日志详情（含逐条细节日志）"""
    try:
        from database import DatabaseManager
        db = DatabaseManager()
        with db.get_connection() as conn:
            row = conn.execute('SELECT * FROM schedule_logs WHERE id = ?', (log_id,)).fetchone()
        if not row:
            return jsonify({"success": False, "error": "记录不存在"}), 404

        try:
            detail = json.loads(row['detail_logs'] or '[]')
        except (ValueError, TypeError):
            detail = []

        return jsonify({
            "success": True,
            "data": {
                "id": row['id'],
                "task_type": row['task_type'],
                "name": SCHEDULE_TASK_NAMES.get(row['task_type'], row['task_type']),
                "trigger_time": _fmt_time(row['trigger_time']),
                "status": row['status'],
                "message": row['message'] or '',
                "duration_ms": row['duration_ms'],
                "detail": detail,
            }
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500
