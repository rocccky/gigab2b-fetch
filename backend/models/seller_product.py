"""卖家-产品关联模型"""

from datetime import datetime


class SellerProductModel:
    def __init__(self, db_manager):
        self.db = db_manager

    def upsert(self, seller_id, product_id, sku=None, category_id=None):
        """插入或更新关联（存在则跳过，不存在则新增）"""
        with self.db.get_connection() as conn:
            conn.execute('''
                INSERT INTO seller_products (seller_id, product_id, sku, category_id)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(seller_id, product_id) DO UPDATE SET
                    sku=excluded.sku,
                    category_id=excluded.category_id
            ''', (seller_id, product_id, sku, category_id))
            conn.commit()

    def upsert_batch(self, seller_id, product_ids, sku_map=None, category_id=None):
        """批量插入关联"""
        with self.db.get_connection() as conn:
            for pid in product_ids:
                sku = sku_map.get(pid) if sku_map else None
                conn.execute('''
                    INSERT INTO seller_products (seller_id, product_id, sku, category_id)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(seller_id, product_id) DO UPDATE SET
                        sku=excluded.sku,
                        category_id=excluded.category_id
                ''', (seller_id, pid, sku, category_id))
            conn.commit()

    def get_pending_products(self, batch_size=100, interval_hours=1, category_ids=None, force=False):
        """获取待同步的产品（product_last_sync_time 为 NULL 或超过间隔）

        Args:
            category_ids: 仅限指定分类，None 表示不限
            force: 强制重新同步（忽略间隔，所有产品视为待同步）
        """
        with self.db.get_connection() as conn:
            clauses = []
            params = []
            if not force:
                clauses.append(
                    f"(sp.product_last_sync_time IS NULL OR sp.product_last_sync_time < datetime('now', '-{interval_hours} hours'))"
                )
            if category_ids:
                placeholders = ",".join("?" * len(category_ids))
                clauses.append(f"sp.category_id IN ({placeholders})")
                params.extend(category_ids)
            where_sql = " WHERE " + " AND ".join(clauses) if clauses else ""
            rows = conn.execute(f'''
                SELECT DISTINCT sp.product_id, sp.seller_id, sp.sku, sp.category_id
                FROM seller_products sp
                LEFT JOIN products p ON sp.product_id = p.product_id
                {where_sql}
                LIMIT ?
            ''', params + [batch_size]).fetchall()
            return [dict(row) for row in rows]

    def count_pending_products(self, interval_hours=1, category_ids=None, force=False):
        """统计待同步产品数量"""
        with self.db.get_connection() as conn:
            clauses = []
            params = []
            if not force:
                clauses.append(
                    f"(sp.product_last_sync_time IS NULL OR sp.product_last_sync_time < datetime('now', '-{interval_hours} hours'))"
                )
            if category_ids:
                placeholders = ",".join("?" * len(category_ids))
                clauses.append(f"sp.category_id IN ({placeholders})")
                params.extend(category_ids)
            where_sql = " WHERE " + " AND ".join(clauses) if clauses else ""
            row = conn.execute(f'''
                SELECT COUNT(DISTINCT sp.product_id) as total
                FROM seller_products sp
                {where_sql}
            ''', params).fetchone()
            return row["total"] if row else 0

    def count_total_products(self):
        """统计关联产品总数"""
        with self.db.get_connection() as conn:
            row = conn.execute("SELECT COUNT(DISTINCT product_id) as total FROM seller_products").fetchone()
            return row["total"] if row else 0

    def count_total_sellers(self):
        """统计关联卖家总数"""
        with self.db.get_connection() as conn:
            row = conn.execute("SELECT COUNT(DISTINCT seller_id) as total FROM seller_products").fetchone()
            return row["total"] if row else 0

    def get_category_stats(self):
        """按分类统计关联产品数（来自卖家同步，阶段A）"""
        with self.db.get_connection() as conn:
            cursor = conn.execute('''
                SELECT category_id, COUNT(DISTINCT product_id) as count
                FROM seller_products
                WHERE category_id IS NOT NULL
                GROUP BY category_id
            ''')
            return [dict(row) for row in cursor.fetchall()]

    def update_sync_time(self, product_id, sync_type='product'):
        """更新同步时间"""
        now = datetime.now().isoformat()
        col = f"{sync_type}_last_sync_time"
        with self.db.get_connection() as conn:
            conn.execute(
                f"UPDATE seller_products SET {col} = ? WHERE product_id = ?",
                (now, product_id)
            )
            conn.commit()

    def update_sync_time_batch(self, product_ids, sync_type='product'):
        """批量更新同步时间"""
        now = datetime.now().isoformat()
        col = f"{sync_type}_last_sync_time"
        with self.db.get_connection() as conn:
            for pid in product_ids:
                conn.execute(
                    f"UPDATE seller_products SET {col} = ? WHERE product_id = ?",
                    (now, pid)
                )
            conn.commit()
