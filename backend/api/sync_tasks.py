"""同步任务管理路由（库存同步任务）"""

from flask import Blueprint, request, jsonify
from api.auth import login_required
from tasks import task_manager, run_inventory_sync_task, stop_task
from datetime import datetime
from config import CATEGORY_NAME_MAP

sync_tasks_bp = Blueprint('sync_tasks', __name__)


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


@sync_tasks_bp.route('/api/sync-tasks/seller-sync', methods=['POST'])
@login_required
def start_seller_sync():
    """启动卖家抓取（阶段A1，兼容旧接口）：搜索卖家写入 tracking 表"""
    try:
        from tasks import run_seller_fetch_task
        data = request.get_json(silent=True) or {}
        category_ids = data.get("category_ids")
        force = data.get("force", False)
        task_id = run_seller_fetch_task(category_ids, force)
        return jsonify({"success": True, "data": {"task_id": task_id, "message": "卖家抓取已启动"}})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@sync_tasks_bp.route('/api/sync-tasks/product-sync', methods=['POST'])
@login_required
def start_product_sync():
    """启动库存同步（调用产品动销API刷新库存及区间变化）

    仅支持一次同步一个分类：category_id 必传
    """
    try:
        data = request.get_json(silent=True) or {}
        force = data.get("force", False)
        category_id = data.get("category_id")
        if not category_id:
            return jsonify({"success": False, "error": "请选择一个分类后再同步"}), 400
        task_id = run_inventory_sync_task(force=force, category_id=category_id)
        return jsonify({"success": True, "data": {"task_id": task_id, "message": "库存同步已启动"}})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@sync_tasks_bp.route('/api/sync-tasks/<task_id>', methods=['GET'])
@login_required
def get_sync_task(task_id):
    """获取同步任务状态"""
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
            "logs": task["logs"][-100:],
        }
    })


@sync_tasks_bp.route('/api/sync-tasks/<task_id>/stop', methods=['POST'])
@login_required
def stop_sync_task(task_id):
    """停止同步任务"""
    success = stop_task(task_id)
    return jsonify({"success": success, "data": {"message": "已发送停止信号" if success else "无法停止任务"}})


@sync_tasks_bp.route('/api/sync-tasks', methods=['GET'])
@login_required
def list_sync_tasks():
    """获取同步记录（从 extraction_logs 和 seller_sync_tracking 表读取持久化数据）

    支持按分类(category_id)、任务类型(task_type)过滤
    task_type 可逗号分隔多个，如 inventory_sync,seller_sync
    当指定 task_type 时，跳过 seller_sync_tracking 部分（阶段A专用）
    """
    from database import DatabaseManager
    db = DatabaseManager()
    records = []
    filter_category = request.args.get('category_id', type=int)
    filter_task_type = request.args.get('task_type', '')

    # 解析 task_type 过滤列表
    task_type_list = [t.strip() for t in filter_task_type.split(',') if t.strip()] if filter_task_type else []

    with db.get_connection() as conn:
        # ===== extraction_logs =====
        el_clauses = ["1=1"]
        el_params = []
        if filter_category:
            el_clauses.append("e.category_id = ?")
            el_params.append(filter_category)
        if task_type_list:
            placeholders = ",".join("?" * len(task_type_list))
            el_clauses.append(f"e.task_type IN ({placeholders})")
            el_params.extend(task_type_list)

        # 选中分类时只展示最近一次同步记录，未选分类展示最近 100 条
        el_limit = 1 if filter_category else 100
        rows = conn.execute(f'''
            SELECT e.id, e.task_type, e.category_id, e.status, e.product_count,
                   e.start_time, e.end_time, e.data_date,
                   COALESCE(c.category_name, '') as category_name
            FROM extraction_logs e
            LEFT JOIN categories c ON e.category_id = c.category_id
            WHERE {' AND '.join(el_clauses)}
            ORDER BY e.start_time DESC
            LIMIT {el_limit}
        ''', el_params).fetchall()

        # 前端在产品抓取页请求 product_fetch，但历史记录可能为 seller_fetch
        # （产品抓取功能拆分前的历史数据）。当选中分类且无 product_fetch 记录时，
        # 自动回退到 seller_fetch 最近一次记录，保证"已抓取"分类有抓取记录可展示。
        # 同时从 seller_products 表计算真实产品数，替代原日志中的卖家数。
        if filter_category and task_type_list and 'product_fetch' in task_type_list and not rows:
            fallback_task_types = [t for t in task_type_list if t != 'product_fetch'] or ['seller_fetch']
            fb_placeholders = ",".join("?" * len(fallback_task_types))
            fb_params = [filter_category] + fallback_task_types
            rows = conn.execute(f'''
                SELECT e.id, e.task_type, e.category_id, e.status, e.product_count,
                       e.start_time, e.end_time, e.data_date,
                       COALESCE(c.category_name, '') as category_name
                FROM extraction_logs e
                LEFT JOIN categories c ON e.category_id = c.category_id
                WHERE e.category_id = ? AND e.task_type IN ({fb_placeholders})
                ORDER BY e.start_time DESC
                LIMIT 1
            ''', fb_params).fetchall()
            if rows:
                # 查询该分类实际产品数（基于 seller_products 关联表去重）
                product_row = conn.execute('''
                    SELECT COUNT(DISTINCT product_id) AS c
                    FROM seller_products
                    WHERE category_id = ?
                ''', (filter_category,)).fetchone()
                actual_product_count = product_row['c'] if product_row else 0
                # sqlite3.Row 不可变，转为 dict 并覆写产品数与任务类型
                rows = [dict(r) for r in rows]
                rows[0]['product_count'] = actual_product_count
                rows[0]['task_type'] = 'product_fetch'  # 按产品抓取语义展示

        for r in rows:
            status = 'completed' if r['status'] == 'success' else r['status']
            if r['category_id']:
                cat_name = r['category_name'] or CATEGORY_NAME_MAP.get(r['category_id'], str(r['category_id']))
                cat_display = f"{r['category_id']}({cat_name})"
            else:
                cat_display = '全部'
            # 根据任务类型生成不同的消息文案
            task_type = r['task_type'] or 'extraction'
            if task_type == 'inventory_sync':
                msg = (f"库存同步失败，共 {r['product_count']} 个产品" if status == 'failed'
                       else f"库存同步完成，共 {r['product_count']} 个产品")
            elif task_type == 'seller_fetch':
                msg = (f"卖家抓取失败，共 {r['product_count']} 个卖家" if status == 'failed'
                       else f"卖家抓取完成，共 {r['product_count']} 个卖家")
            elif task_type == 'product_fetch':
                if status == 'running':
                    msg = f"产品抓取进行中，已处理 {r['product_count']} 个产品"
                elif status == 'failed':
                    msg = f"产品抓取失败，共 {r['product_count']} 个产品"
                else:
                    msg = f"产品抓取完成，共 {r['product_count']} 个产品"
            else:
                msg = f"分类{cat_display} {r['product_count']}个产品"
            records.append({
                "type": task_type,
                "status": status,
                "message": msg,
                "start_time": _fmt_time(r['start_time']),
                "end_time": _fmt_time(r['end_time']),
            })

        # ===== seller_sync_tracking（仅当未指定 task_type 过滤，或过滤包含 seller_sync 时才查询） =====
        if not task_type_list or 'seller_sync' in task_type_list:
            main_clauses = []
            sub_clauses = []
            params = []
            if filter_category:
                main_clauses.append("sst.category_id = ?")
                sub_clauses.append("category_id = ?")
                params.append(filter_category)

            main_where = " AND ".join(main_clauses) if main_clauses else "1=1"
            sub_where = " AND ".join(sub_clauses) if sub_clauses else "1=1"
            # 每个卖家只取最新一条记录（按 seller_id 去重）
            rows = conn.execute(f'''
                SELECT sst.id, sst.seller_id, sst.category_id, sst.status,
                       sst.product_count, sst.started_at, sst.completed_at,
                       COALESCE(c.category_name, '') as category_name,
                       COALESCE(sl.store_name, '') as seller_name,
                       COALESCE(sl.store_code, '') as seller_code
                FROM seller_sync_tracking sst
                LEFT JOIN categories c ON sst.category_id = c.category_id
                LEFT JOIN sellers sl ON sst.seller_id = sl.seller_id
                WHERE {main_where}
                  AND sst.id IN (
                      SELECT MAX(id) FROM seller_sync_tracking
                      WHERE {sub_where}
                      GROUP BY seller_id
                  )
                ORDER BY sst.created_at DESC
                LIMIT 500
            ''', params * 2).fetchall()
            for r in rows:
                cat_name = r['category_name'] or CATEGORY_NAME_MAP.get(r['category_id'], str(r['category_id']))
                seller_info = f"{r['seller_name']}({r['seller_code']})" if r['seller_name'] else f"卖家{r['seller_id']}"
                records.append({
                    "type": "seller_sync",
                    "status": r['status'],
                    "message": f"分类{r['category_id']}({cat_name}) {seller_info} {r['product_count']}个产品",
                    "start_time": _fmt_time(r['started_at']),
                    "end_time": _fmt_time(r['completed_at']),
                })

    # 按 start_time 降序排列
    records.sort(key=lambda x: x['start_time'] or '', reverse=True)

    return jsonify({
        "success": True,
        "data": records[:200],
        "filter": {
            "category_id": filter_category,
            "task_type": filter_task_type
        }
    })
