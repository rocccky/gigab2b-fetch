"""日志路由"""

from flask import Blueprint, request, jsonify
from api.auth import login_required
from database import DatabaseManager
from config import get_today_date, CATEGORY_NAME_MAP

logs_bp = Blueprint('logs', __name__)


def _fmt_time(ts):
    """统一格式化时间戳为 yyyy-mm-dd hh:mm:ss（本地时间）"""
    if not ts:
        return ''
    try:
        ts = str(ts).strip()
        # ISO 格式带 T（如 2026-08-05T22:32:35.460521）→ 已是本地时间
        if 'T' in ts:
            ts = ts.replace('T', ' ')
        # 去掉微秒
        if '.' in ts:
            ts = ts.split('.')[0]
        # 标准化到 19 字符
        return ts[:19]
    except (ValueError, TypeError):
        return str(ts)[:19] if ts else ''


def _fmt_category(category_id):
    """格式化分类显示，处理 NULL 的情况"""
    if category_id is None:
        return '全部'
    cat_name = CATEGORY_NAME_MAP.get(category_id, str(category_id))
    return f"{cat_name}({category_id})"


def _fmt_log_line(task_type, category_id, status, product_count, ts):
    """根据任务类型生成不同的日志文案"""
    ts_str = _fmt_time(ts)
    if category_id is None:
        # 多分类汇总日志
        if task_type == 'seller_sync':
            return f"[{ts_str}] [{task_type}] 同步汇总: {status} (产品数: {product_count})"
        if task_type == 'seller_fetch':
            return f"[{ts_str}] [{task_type}] 卖家抓取汇总: {status} (卖家数: {product_count})"
        if task_type == 'product_fetch':
            return f"[{ts_str}] [{task_type}] 产品抓取汇总: {status} (产品数: {product_count})"
        return f"[{ts_str}] [{task_type}] 全部: {status} (产品数: {product_count})"
    cat_label = _fmt_category(category_id)
    return f"[{ts_str}] [{task_type}] 分类{cat_label}: {status} (产品数: {product_count})"


@logs_bp.route('/api/logs', methods=['GET'])
@login_required
def get_logs():
    try:
        date = request.args.get('date', '')
        if not date:
            date = get_today_date()

        db = DatabaseManager()
        lines = []

        with db.get_connection() as conn:
            # 提取日志（start_time 是本地时间 ISO 格式）
            rows = conn.execute("""
                SELECT start_time, status, product_count, category_id, task_type
                FROM extraction_logs
                WHERE data_date = ?
                ORDER BY start_time
            """, (date,))
            for row in rows:
                task_type = row["task_type"] or "extraction"
                lines.append(
                    _fmt_log_line(task_type, row['category_id'], row['status'], row['product_count'], row['start_time'])
                )

            # 卖家同步追踪（started_at 是本地时间 ISO 格式，比 created_at 更准确）
            rows = conn.execute("""
                SELECT started_at, status, product_count, seller_id, category_id
                FROM seller_sync_tracking
                WHERE date(started_at) = ?
                ORDER BY started_at
            """, (date,))
            for row in rows:
                cat_label = _fmt_category(row['category_id'])
                lines.append(
                    f"[{_fmt_time(row['started_at'])}] [seller_sync] "
                    f"卖家{row['seller_id']}(分类{cat_label}): {row['status']} "
                    f"(产品数: {row['product_count']})"
                )

        return jsonify({"success": True, "data": lines})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500
