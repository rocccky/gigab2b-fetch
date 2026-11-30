"""分类路由"""

from flask import Blueprint, jsonify
from api.auth import login_required
from config import get_today_date
from database import DatabaseManager

categories_bp = Blueprint('categories', __name__)


def get_first_level_categories():
    """从 categories 表读取一级分类（预制数据在建表时插入）

    返回 [(category_id, category_name), ...]
    """
    db = DatabaseManager()
    with db.get_connection() as conn:
        rows = conn.execute('''
            SELECT category_id, category_name
            FROM categories
            WHERE level = 1
            ORDER BY category_id
        ''').fetchall()
    return [(row['category_id'], row['category_name']) for row in rows]


def get_fetched_categories_from_db(cat_map):
    db = DatabaseManager()
    with db.get_connection() as conn:
        # 产品详情统计（阶段B：products 表，category_ids 为 JSON 数组，用 json_each 展开）
        product_rows = conn.execute('''
            SELECT j.value AS category_id, COUNT(*) as count
            FROM products p, json_each(p.category_ids) j
            GROUP BY j.value
        ''').fetchall()
        # 关联统计（阶段A：seller_products 表）
        assoc_rows = conn.execute('''
            SELECT category_id, COUNT(DISTINCT product_id) as count
            FROM seller_products
            WHERE category_id IS NOT NULL
            GROUP BY category_id
        ''').fetchall()
        # 当日库存同步统计（阶段B同步状态：products 表今天 inventory_sync_time 是否有该分类产品）
        today = get_today_date()
        synced_rows = conn.execute('''
            SELECT j.value AS category_id, COUNT(*) as count
            FROM products p, json_each(p.category_ids) j
            WHERE date(p.inventory_sync_time) = ?
            GROUP BY j.value
        ''', (today,)).fetchall()
        # 卖家同步统计（阶段A1：tracking 表按分类统计去重卖家数）
        seller_rows = conn.execute('''
            SELECT category_id, COUNT(DISTINCT seller_id) as count
            FROM seller_sync_tracking
            WHERE category_id IS NOT NULL
            GROUP BY category_id
        ''').fetchall()

    synced_map = {row[0]: row[1] for row in synced_rows}
    seller_map = {row[0]: row[1] for row in seller_rows}

    fetched = {}
    # 先填充关联数据（阶段A）
    for row in assoc_rows:
        cat_id = row[0]
        count = row[1]
        fetched[cat_id] = {
            "name": cat_map.get(cat_id, str(cat_id)),
            "count": count,
            "source": "association"
        }
    # 产品数据覆盖（阶段B优先）
    for row in product_rows:
        cat_id = row[0]
        count = row[1]
        fetched[cat_id] = {
            "name": cat_map.get(cat_id, str(cat_id)),
            "count": count,
            "source": "product"
        }
    # 注入当日同步状态（对所有一级分类都检查，不依赖 fetched 是否有数据）
    for cat_id in cat_map:
        synced_count = synced_map.get(cat_id, 0)
        if cat_id not in fetched:
            fetched[cat_id] = {
                "name": cat_map.get(cat_id, str(cat_id)),
                "count": 0,
                "source": ""
            }
        fetched[cat_id]["synced_today"] = synced_count > 0
        fetched[cat_id]["synced_count"] = synced_count
    return fetched, seller_map


@categories_bp.route('/api/categories', methods=['GET'])
@login_required
def get_categories():
    try:
        cat_rows = get_first_level_categories()
        cat_map = dict(cat_rows)
        fetched, seller_map = get_fetched_categories_from_db(cat_map)

        categories = []
        for cat_id, cat_name in cat_rows:
            fetched_info = fetched.get(cat_id)
            categories.append({
                "id": cat_id,
                "name": cat_name,
                "fetched_today": fetched_info is not None and fetched_info.get("count", 0) > 0,
                "product_count": fetched_info.get("count", 0) if fetched_info else 0,
                "data_source": fetched_info.get("source", "") if fetched_info else "",
                "synced_today": fetched_info.get("synced_today", False) if fetched_info else False,
                "synced_count": fetched_info.get("synced_count", 0) if fetched_info else 0,
                # 该分类已同步的卖家数（卖家抓取页展示用）
                "seller_count": seller_map.get(cat_id, 0)
            })

        return jsonify({
            "success": True,
            "data": categories,
            "date": get_today_date()
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500
