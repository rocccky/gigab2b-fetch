"""统计路由"""

from flask import Blueprint, request, jsonify
from api.auth import login_required
from database import DatabaseManager
from models.product import ProductModel
from models.seller_product import SellerProductModel
from config import get_today_date

stats_bp = Blueprint('stats', __name__)


@stats_bp.route('/api/stats', methods=['GET'])
@login_required
def get_stats():
    try:
        db = DatabaseManager()
        product_model = ProductModel(db)
        sp_model = SellerProductModel(db)
        today = get_today_date()

        with db.get_connection() as conn:
            # ===== 顶部指标 =====
            total_products = product_model.get_total_count()
            # 卖家数（从产品表按卖家ID去重统计）
            seller_cnt_row = conn.execute('''
                SELECT COUNT(DISTINCT seller_id) FROM products WHERE seller_id IS NOT NULL
            ''').fetchone()
            total_sellers = seller_cnt_row[0] if seller_cnt_row else 0
            # 卖家产品最后抓取时间（extraction_logs 中 seller_fetch/product_fetch 最新完成时间，兼容旧 seller_sync）
            last_seller_sync = None
            last_row = conn.execute('''
                SELECT end_time FROM extraction_logs
                WHERE task_type IN ('seller_sync', 'seller_fetch', 'product_fetch') AND status IN ('completed', 'success')
                ORDER BY end_time DESC LIMIT 1
            ''').fetchone()
            if last_row and last_row[0]:
                last_seller_sync = last_row[0]
            if not last_seller_sync:
                last_row = conn.execute('''
                    SELECT MAX(created_at) FROM seller_sync_tracking
                ''').fetchone()
                if last_row and last_row[0]:
                    last_seller_sync = last_row[0]
            # 产品库存最后同步时间（products 表最近一次库存同步时间）
            last_inv_row = conn.execute('''
                SELECT MAX(inventory_sync_time) FROM products WHERE inventory_sync_time IS NOT NULL
            ''').fetchone()
            last_inventory_sync = last_inv_row[0] if last_inv_row and last_inv_row[0] else None

            # ===== 卖家产品抓取：按分类统计（基于 seller_products 关联表） =====
            # 关联产品数、最早/最后抓取时间（基于 products.first_fetched_at / last_fetched_at，
            # 不用 updated_at——该字段会被库存同步/收藏等操作刷新，不代表抓取时间）
            # 待抓取卖家数 = 该分类下搜索到的卖家总数（seller_sync_tracking 按卖家去重）
            # 已抓取卖家数 = 已成功抓取所有产品的卖家数（status=completed，卖家产品为0的也算）
            # 分类名：产品可能属多分类（category_ids 为 JSON 数组），取与关联分类匹配的名称
            seller_sync_rows = conn.execute('''
                SELECT
                    sp.category_id,
                    MAX(CASE WHEN j.value = sp.category_id
                        THEN json_extract(p.category_names, '$[' || j.key || ']') END) AS category_name,
                    COUNT(DISTINCT sp.seller_id) AS seller_count,
                    COUNT(*) AS association_count,
                    MIN(p.first_fetched_at) AS first_fetch_time,
                    MAX(p.last_fetched_at) AS last_fetch_time,
                    COALESCE(st.found_sellers, 0) AS found_sellers,
                    COALESCE(st.completed_sellers, 0) AS completed_sellers
                FROM seller_products sp
                LEFT JOIN products p ON sp.product_id = p.product_id
                LEFT JOIN json_each(p.category_ids) j
                LEFT JOIN (
                    SELECT category_id,
                           COUNT(DISTINCT seller_id) AS found_sellers,
                           COUNT(DISTINCT CASE WHEN status = 'completed' THEN seller_id END) AS completed_sellers
                    FROM seller_sync_tracking
                    GROUP BY category_id
                ) st ON st.category_id = sp.category_id
                WHERE sp.category_id IS NOT NULL
                GROUP BY sp.category_id
                ORDER BY last_fetch_time DESC
            ''').fetchall()
            seller_sync_categories = []
            for r in seller_sync_rows:
                seller_sync_categories.append({
                    "category_id": r["category_id"],
                    "category_name": r["category_name"] or str(r["category_id"]),
                    "seller_count": r["seller_count"] or 0,
                    "found_sellers": r["found_sellers"] or 0,
                    "completed_sellers": r["completed_sellers"] or 0,
                    "association_count": r["association_count"] or 0,
                    "first_fetch_time": r["first_fetch_time"],
                    "last_fetch_time": r["last_fetch_time"],
                })

            # ===== 产品库存同步：按分类统计（待同步/已同步产品数、去重卖家数、最早/最后同步时间） =====
            # category_ids 为 JSON 数组（一个产品可属多个分类），用 json_each 展开按分类统计
            # 库存同步时间每次同步都会刷新，因此不能以"同步时间为空"判断。
            # 已同步 = 同步时间精确到日，大于等于该分类最后同步日期；待同步 = 为空或早于最后同步日期
            inv_sync_rows = conn.execute('''
                SELECT
                    j.value AS category_id,
                    MAX(json_extract(p.category_names, '$[' || j.key || ']')) AS category_name,
                    COUNT(CASE WHEN p.inventory_sync_time IS NULL
                                OR m.max_sync_date IS NULL
                                OR date(p.inventory_sync_time) < m.max_sync_date
                          THEN 1 END) AS pending_count,
                    COUNT(CASE WHEN p.inventory_sync_time IS NOT NULL
                                AND m.max_sync_date IS NOT NULL
                                AND date(p.inventory_sync_time) >= m.max_sync_date
                          THEN 1 END) AS synced_count,
                    COUNT(DISTINCT p.seller_id) AS seller_count,
                    MIN(p.inventory_sync_time) AS earliest_sync_time,
                    MAX(p.inventory_sync_time) AS latest_sync_time
                FROM products p, json_each(p.category_ids) j
                LEFT JOIN (
                    SELECT j2.value AS category_id, MAX(date(p2.inventory_sync_time)) AS max_sync_date
                    FROM products p2, json_each(p2.category_ids) j2
                    WHERE p2.inventory_sync_time IS NOT NULL
                    GROUP BY j2.value
                ) m ON j.value = m.category_id
                GROUP BY j.value
                ORDER BY latest_sync_time DESC
            ''').fetchall()
            inventory_sync_categories = []
            for r in inv_sync_rows:
                inventory_sync_categories.append({
                    "category_id": r["category_id"],
                    "category_name": r["category_name"] or str(r["category_id"]),
                    "pending_count": r["pending_count"] or 0,
                    "synced_count": r["synced_count"] or 0,
                    "seller_count": r["seller_count"] or 0,
                    "earliest_sync_time": r["earliest_sync_time"],
                    "latest_sync_time": r["latest_sync_time"],
                })

        return jsonify({
            "success": True,
            "data": {
                "query_date": today,
                "overview": {
                    "total_products": total_products,
                    "total_sellers": total_sellers,
                    "last_seller_sync_time": last_seller_sync,
                    "last_inventory_sync_time": last_inventory_sync
                },
                "seller_sync_categories": seller_sync_categories,
                "inventory_sync_categories": inventory_sync_categories
            }
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500
