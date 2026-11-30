"""卖家模型"""


class SellerModel:
    def __init__(self, db_manager):
        self.db = db_manager

    def upsert(self, seller_data):
        """插入或更新卖家（存在则覆盖，不存在则新增）"""
        with self.db.get_connection() as conn:
            existing = conn.execute(
                "SELECT seller_id FROM sellers WHERE seller_id = ?",
                (seller_data["seller_id"],)
            ).fetchone()

            if existing:
                conn.execute('''
                    UPDATE sellers SET
                        store_name=?, store_code=?, store_logo=?,
                        seller_score=?, percentile_rank=?, return_rate=?,
                        response_rate=?, onsite_bo_rate=?, is_giga_onsite=?,
                        is_new_seller=?, country_id=?,
                        updated_at=CURRENT_TIMESTAMP
                    WHERE seller_id=?
                ''', (
                    seller_data.get("store_name"), seller_data.get("store_code"),
                    seller_data.get("store_logo"),
                    seller_data.get("seller_score"), seller_data.get("percentile_rank"),
                    seller_data.get("return_rate"), seller_data.get("response_rate"),
                    seller_data.get("onsite_bo_rate"), seller_data.get("is_giga_onsite"),
                    seller_data.get("is_new_seller", 0), seller_data.get("country_id"),
                    seller_data["seller_id"]
                ))
            else:
                conn.execute('''
                    INSERT INTO sellers (
                        seller_id, store_name, store_code, store_logo,
                        seller_score, percentile_rank, return_rate, response_rate,
                        onsite_bo_rate, is_giga_onsite, is_new_seller, country_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    seller_data["seller_id"],
                    seller_data.get("store_name"), seller_data.get("store_code"),
                    seller_data.get("store_logo"),
                    seller_data.get("seller_score"), seller_data.get("percentile_rank"),
                    seller_data.get("return_rate"), seller_data.get("response_rate"),
                    seller_data.get("onsite_bo_rate"), seller_data.get("is_giga_onsite"),
                    seller_data.get("is_new_seller", 0), seller_data.get("country_id")
                ))
            conn.commit()

    def query_sellers(self, filters=None, page=None, page_size=None):
        """按条件分页查询卖家列表（含产品数、产品同步时间、库存同步时间）

        Args:
            filters: keyword（店铺ID/店铺Code/店铺名模糊）、
                     product_sync_start/product_sync_end（产品同步时间范围，yyyy-mm-dd）、
                     inventory_sync_start/inventory_sync_end（库存同步时间范围，yyyy-mm-dd）
            page/page_size: 同时提供时分页；均为 None 时返回全部
        Returns:
            (sellers, total)
        """
        filters = filters or {}
        where_clauses = ["1=1"]
        params = []

        keyword = (filters.get("keyword") or "").strip()
        if keyword:
            where_clauses.append("(s.seller_id LIKE ? OR s.store_code LIKE ? OR s.store_name LIKE ?)")
            kw = f"%{keyword}%"
            params.extend([kw, kw, kw])

        if filters.get("product_sync_start"):
            where_clauses.append("date(ps.last_fetched_at) >= ?")
            params.append(filters["product_sync_start"])
        if filters.get("product_sync_end"):
            where_clauses.append("date(ps.last_fetched_at) <= ?")
            params.append(filters["product_sync_end"])
        if filters.get("inventory_sync_start"):
            where_clauses.append("date(ps.last_inventory_sync_time) >= ?")
            params.append(filters["inventory_sync_start"])
        if filters.get("inventory_sync_end"):
            where_clauses.append("date(ps.last_inventory_sync_time) <= ?")
            params.append(filters["inventory_sync_end"])

        where_sql = " AND ".join(where_clauses)
        from_sql = '''
            FROM sellers s
            LEFT JOIN (
                SELECT seller_id, COUNT(DISTINCT product_id) AS product_count
                FROM seller_products GROUP BY seller_id
            ) pc ON pc.seller_id = s.seller_id
            LEFT JOIN (
                SELECT seller_id,
                       MAX(last_fetched_at) AS last_fetched_at,
                       MAX(inventory_sync_time) AS last_inventory_sync_time
                FROM products GROUP BY seller_id
            ) ps ON ps.seller_id = s.seller_id
        '''

        with self.db.get_connection() as conn:
            total = conn.execute(
                f"SELECT COUNT(*) AS c {from_sql} WHERE {where_sql}", params
            ).fetchone()["c"]

            sql = f'''
                SELECT s.seller_id, s.store_name, s.store_code, s.store_logo,
                       s.seller_score, s.percentile_rank, s.return_rate,
                       s.response_rate, s.onsite_bo_rate, s.is_giga_onsite,
                       s.is_new_seller, s.country_id, s.created_at, s.updated_at,
                       COALESCE(pc.product_count, 0) AS product_count,
                       ps.last_fetched_at AS last_fetched_at,
                       ps.last_inventory_sync_time AS last_inventory_sync_time
                {from_sql}
                WHERE {where_sql}
                ORDER BY s.created_at DESC, s.seller_id DESC
            '''
            query_params = list(params)
            if page is not None and page_size is not None:
                sql += " LIMIT ? OFFSET ?"
                query_params += [page_size, (page - 1) * page_size]

            rows = conn.execute(sql, query_params).fetchall()
            return [dict(row) for row in rows], total

    def get_all(self):
        with self.db.get_connection() as conn:
            rows = conn.execute("SELECT * FROM sellers ORDER BY seller_id").fetchall()
            return [dict(row) for row in rows]

    def get_by_id(self, seller_id):
        with self.db.get_connection() as conn:
            row = conn.execute("SELECT * FROM sellers WHERE seller_id = ?", (seller_id,)).fetchone()
            return dict(row) if row else None
