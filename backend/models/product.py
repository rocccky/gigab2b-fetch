"""产品模型"""

import json
from datetime import datetime


def _parse_json_list(value):
    """解析 JSON 数组字符串为 list，无效返回空列表"""
    if not value:
        return []
    if isinstance(value, list):
        return value
    try:
        lst = json.loads(value)
        return lst if isinstance(lst, list) else []
    except (ValueError, TypeError):
        return []


def _merge_lists(existing, new_items):
    """合并分类列表（去重，保留原有顺序，追加新增项）"""
    merged = list(existing)
    for item in new_items:
        if item is not None and item not in merged:
            merged.append(item)
    return merged


class ProductModel:
    def __init__(self, db_manager):
        self.db = db_manager

    def upsert(self, product_data):
        """插入或更新产品（存在则合并多分类，不存在则新增）"""
        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with self.db.get_connection() as conn:
            existing = conn.execute(
                "SELECT product_id, category_ids, category_names FROM products WHERE product_id = ?",
                (product_data["product_id"],)
            ).fetchone()

            if existing:
                # 合并多分类：抓取到的分类追加到已有分类（去重）
                merged_ids = _merge_lists(
                    _parse_json_list(existing["category_ids"]),
                    product_data.get("category_ids") or [],
                )
                merged_names = _merge_lists(
                    _parse_json_list(existing["category_names"]),
                    product_data.get("category_names") or [],
                )
                conn.execute('''
                    UPDATE products SET
                        product_name=?, sku=?, brand_name=?, main_image_url=?,
                        is_available=?, price_min=?, price_max=?, qty_str=?,
                        discount_tip=?, tags=?, category_ids=?, category_names=?,
                        is_favorite=?, seller_id=?, store_name=?, store_code=?,
                        last_fetched_at=?,
                        updated_at=CURRENT_TIMESTAMP
                    WHERE product_id=?
                ''', (
                    product_data.get("product_name"), product_data.get("sku"),
                    product_data.get("brand_name"), product_data.get("main_image_url"),
                    product_data.get("is_available", 1),
                    product_data.get("price_min"), product_data.get("price_max"),
                    product_data.get("qty_str"), product_data.get("discount_tip"),
                    product_data.get("tags"), json.dumps(merged_ids),
                    json.dumps(merged_names),
                    product_data.get("is_favorite", 0),
                    product_data.get("seller_id"), product_data.get("store_name"),
                    product_data.get("store_code"),
                    now,
                    product_data["product_id"]
                ))
            else:
                conn.execute('''
                    INSERT INTO products (
                        product_id, product_name, sku, brand_name, main_image_url,
                        is_available, price_min, price_max, qty_str, discount_tip,
                        tags, category_ids, category_names, is_favorite, seller_id,
                        store_name, store_code, first_fetched_at, last_fetched_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    product_data["product_id"],
                    product_data.get("product_name"), product_data.get("sku"),
                    product_data.get("brand_name"), product_data.get("main_image_url"),
                    product_data.get("is_available", 1),
                    product_data.get("price_min"), product_data.get("price_max"),
                    product_data.get("qty_str"), product_data.get("discount_tip"),
                    product_data.get("tags"),
                    json.dumps(product_data.get("category_ids") or []),
                    json.dumps(product_data.get("category_names") or []),
                    product_data.get("is_favorite", 0),
                    product_data.get("seller_id"), product_data.get("store_name"),
                    product_data.get("store_code"),
                    now, now
                ))
            conn.commit()

    def get_by_id(self, product_id):
        with self.db.get_connection() as conn:
            row = conn.execute("SELECT * FROM products WHERE product_id = ?", (product_id,)).fetchone()
            return dict(row) if row else None

    def update_inventory_sync(self, product_id, qty_str, stock_change_3d=None,
                              stock_change_7d=None, stock_change_14d=None,
                              stock_change_30d=None, sync_time=None):
        """更新库存同步结果：当前库存、库存同步时间、各区间库存变化"""
        if sync_time is None:
            sync_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with self.db.get_connection() as conn:
            conn.execute("""
                UPDATE products SET
                    qty_str = ?,
                    inventory_sync_time = ?,
                    stock_change_3d = ?,
                    stock_change_7d = ?,
                    stock_change_14d = ?,
                    stock_change_30d = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE product_id = ?
            """, (qty_str, sync_time, stock_change_3d, stock_change_7d,
                  stock_change_14d, stock_change_30d, product_id))
            conn.commit()

    def touch_inventory_sync(self, product_id, sync_time=None):
        """仅刷新库存同步时间（趋势数据为空时标记已同步），保留现有库存与变化数据"""
        if sync_time is None:
            sync_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with self.db.get_connection() as conn:
            conn.execute("""
                UPDATE products SET
                    inventory_sync_time = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE product_id = ?
            """, (sync_time, product_id))
            conn.commit()

    def get_remark(self, product_id):
        """获取产品最近一次备注信息与备注时间"""
        with self.db.get_connection() as conn:
            row = conn.execute(
                "SELECT remark, remark_time FROM products WHERE product_id = ?", (product_id,)
            ).fetchone()
            if not row:
                return None
            return {"remark": row["remark"] or "", "remark_time": row["remark_time"] or ""}

    def set_remark(self, product_id, remark):
        """保存产品备注并刷新备注时间（备注为空时同时清空备注时间）"""
        with self.db.get_connection() as conn:
            if remark:
                now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                cursor = conn.execute(
                    "UPDATE products SET remark = ?, remark_time = ?, updated_at = CURRENT_TIMESTAMP WHERE product_id = ?",
                    (remark, now, product_id)
                )
            else:
                now = ''
                cursor = conn.execute(
                    "UPDATE products SET remark = NULL, remark_time = NULL, updated_at = CURRENT_TIMESTAMP WHERE product_id = ?",
                    (product_id,)
                )
            conn.commit()
            return cursor.rowcount > 0, now

    def get_products(self, filters=None, page=1, page_size=50, sort_field='', sort_order='desc'):
        """分页查询产品"""
        where_clauses = []
        params = []

        if filters:
            if filters.get('date'):
                pass  # 新表无 data_date，忽略
            if filters.get('category_id'):
                # category_ids 为 JSON 数组，用 json_each 展开匹配
                where_clauses.append("EXISTS (SELECT 1 FROM json_each(p.category_ids) WHERE value = ?)")
                params.append(int(filters['category_id']))
            if filters.get('keyword'):
                where_clauses.append("(p.product_id LIKE ? OR p.product_name LIKE ? OR p.brand_name LIKE ? OR p.sku LIKE ?)")
                kw = f"%{filters['keyword']}%"
                params.extend([kw, kw, kw, kw])
            if filters.get('product_id'):
                where_clauses.append("p.product_id = ?")
                params.append(filters['product_id'])
            if filters.get('sku'):
                where_clauses.append("p.sku = ?")
                params.append(filters['sku'])
            if filters.get('product_name'):
                where_clauses.append("p.product_name LIKE ?")
                params.append(f"%{filters['product_name']}%")
            if filters.get('seller_name'):
                # 卖家匹配：店铺ID / 店铺Code / 店铺名
                where_clauses.append("(p.seller_id LIKE ? OR p.store_code LIKE ? OR p.store_name LIKE ?)")
                kw = f"%{filters['seller_name']}%"
                params.extend([kw, kw, kw])
            if filters.get('is_favorite') in ('0', '1'):
                where_clauses.append("p.is_favorite = ?")
                params.append(int(filters['is_favorite']))
            if filters.get('stock_min') != '':
                try:
                    where_clauses.append("CAST(COALESCE(NULLIF(p.qty_str, ''), '0') AS REAL) >= ?")
                    params.append(float(filters['stock_min']))
                except (ValueError, TypeError):
                    pass
            if filters.get('stock_max') != '':
                try:
                    where_clauses.append("CAST(COALESCE(NULLIF(p.qty_str, ''), '0') AS REAL) <= ?")
                    params.append(float(filters['stock_max']))
                except (ValueError, TypeError):
                    pass

        where_sql = " AND ".join(where_clauses) if where_clauses else "1=1"

        with self.db.get_connection() as conn:
            total = conn.execute(f"SELECT COUNT(*) as total FROM products p WHERE {where_sql}", params).fetchone()["total"]

            allowed_fields = {
                'seller_score': 'CAST(s.seller_score AS REAL)',
                'stock_quantity': 'CAST(COALESCE(NULLIF(p.qty_str, \'\'), \'0\') AS REAL)',
                'product_id': 'p.product_id'
            }
            allowed_orders = {'asc': 'ASC', 'desc': 'DESC'}
            order_sql = "p.product_id"
            if sort_field in allowed_fields and sort_order in allowed_orders:
                order_sql = f"{allowed_fields[sort_field]} {allowed_orders[sort_order]}, p.product_id"

            offset = (page - 1) * page_size
            rows = conn.execute(f'''
                SELECT p.product_id, p.product_name, p.sku, p.brand_name, p.category_ids, p.category_names,
                       p.price_min, p.price_max, p.qty_str as stock_quantity, p.discount_tip, p.tags,
                       p.seller_id, p.store_name as seller_name, p.store_code,
                       p.is_favorite, p.is_available,
                       p.inventory_sync_time, p.stock_change_3d, p.stock_change_7d,
                       p.stock_change_14d, p.stock_change_30d,
                       COALESCE(s.seller_score, '') as seller_score,
                       COALESCE(s.percentile_rank, '') as percentile_rank,
                       COALESCE(s.return_rate, '') as return_rate,
                       COALESCE(s.response_rate, '') as response_rate,
                       COALESCE(s.onsite_bo_rate, '') as onsite_bo_rate,
                       COALESCE(s.is_giga_onsite, '') as is_giga_onsite
                FROM products p
                LEFT JOIN sellers s ON p.seller_id = s.seller_id
                WHERE {where_sql}
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?
            ''', params + [page_size, offset]).fetchall()

            products = [dict(row) for row in rows]
            # category_ids/category_names 解析为数组，前端直接展示
            for prod in products:
                prod["category_ids"] = _parse_json_list(prod.get("category_ids"))
                prod["category_names"] = _parse_json_list(prod.get("category_names"))

            return products, total

    def get_statistics(self, data_date=None):
        with self.db.get_connection() as conn:
            cursor = conn.execute('''
                SELECT j.value AS category_id, COUNT(*) as count
                FROM products p, json_each(p.category_ids) j
                GROUP BY j.value
            ''')
            return [dict(row) for row in cursor.fetchall()]

    def get_total_count(self):
        with self.db.get_connection() as conn:
            return conn.execute("SELECT COUNT(*) as total FROM products").fetchone()["total"]

    def set_favorite(self, product_id, is_favorite):
        with self.db.get_connection() as conn:
            cursor = conn.execute(
                "UPDATE products SET is_favorite = ?, updated_at = CURRENT_TIMESTAMP WHERE product_id = ?",
                (1 if is_favorite else 0, product_id)
            )
            conn.commit()
            return cursor.rowcount > 0

    def get_dates(self):
        """product_inventory 表已废弃，仅返回今天（无历史日期维度）"""
        return [datetime.now().date().isoformat()]
