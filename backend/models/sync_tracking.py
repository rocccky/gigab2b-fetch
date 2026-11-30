"""卖家同步追踪模型（断点续传）"""

from datetime import datetime, timedelta


class SyncTrackingModel:
    def __init__(self, db_manager):
        self.db = db_manager

    def upsert_pending(self, seller_id, category_id):
        """卖家抓取：UPSERT 写入待抓取记录（同一 seller_id+category_id 去重）

        已存在则重置为 pending（覆盖原 completed/failed），不存在则新增。
        依赖 (seller_id, category_id) 唯一索引。
        """
        with self.db.get_connection() as conn:
            conn.execute('''
                INSERT INTO seller_sync_tracking (seller_id, category_id, status)
                VALUES (?, ?, 'pending')
                ON CONFLICT(seller_id, category_id) DO UPDATE SET
                    status = 'pending',
                    product_count = 0,
                    started_at = NULL,
                    completed_at = NULL,
                    updated_at = CURRENT_TIMESTAMP
            ''', (seller_id, category_id))
            conn.commit()

    def reset_to_pending(self, category_id):
        """强制模式：将该分类下所有卖家重置为 pending（准备重新抓取）"""
        with self.db.get_connection() as conn:
            conn.execute('''
                UPDATE seller_sync_tracking
                SET status = 'pending', product_count = 0,
                    started_at = NULL, completed_at = NULL,
                    updated_at = CURRENT_TIMESTAMP
                WHERE category_id = ?
            ''', (category_id,))
            conn.commit()

    def get_sellers_by_category(self, category_id, exclude_completed=True):
        """获取指定分类下待抓取卖家ID列表

        exclude_completed=True 时排除已完成的（pending/failed/running 残留均返回）
        """
        with self.db.get_connection() as conn:
            sql = "SELECT seller_id FROM seller_sync_tracking WHERE category_id = ?"
            params = [category_id]
            if exclude_completed:
                sql += " AND status != 'completed'"
            rows = conn.execute(sql, params).fetchall()
            return [r[0] for r in rows]

    def update_status(self, seller_id, category_id, status, product_count=0, completed_at=None):
        """更新卖家同步状态（同 seller_id 的所有记录一并更新）

        按卖家查产品返回的是该卖家全站产品数，与分类无关，
        因此同一卖家在所有分类、所有批次下的记录同步刷新为本次结果。
        """
        if completed_at is None:
            completed_at = datetime.now().isoformat()
        with self.db.get_connection() as conn:
            conn.execute('''
                UPDATE seller_sync_tracking
                SET status = ?, product_count = ?, completed_at = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE seller_id = ?
            ''', (status, product_count, completed_at, seller_id))
            conn.commit()

    def find_recently_synced(self, category_id, days=7):
        """查找最近 N 天已完成的卖家ID列表"""
        threshold = (datetime.now() - timedelta(days=days)).isoformat()
        with self.db.get_connection() as conn:
            rows = conn.execute('''
                SELECT DISTINCT seller_id FROM seller_sync_tracking
                WHERE category_id = ? AND status = 'completed'
                  AND completed_at IS NOT NULL
                  AND completed_at > ?
            ''', (category_id, threshold)).fetchall()
            return [row[0] for row in rows]

    def find_latest_by_seller_and_category(self, seller_id, category_id):
        """查找卖家在指定分类下的最新同步记录"""
        with self.db.get_connection() as conn:
            row = conn.execute('''
                SELECT * FROM seller_sync_tracking
                WHERE seller_id = ? AND category_id = ?
                ORDER BY id DESC LIMIT 1
            ''', (seller_id, category_id)).fetchone()
            return dict(row) if row else None

    def find_latest_by_seller(self, seller_id):
        """查找卖家在任意分类下的最新完成记录"""
        with self.db.get_connection() as conn:
            row = conn.execute('''
                SELECT * FROM seller_sync_tracking
                WHERE seller_id = ? AND status = 'completed'
                ORDER BY id DESC LIMIT 1
            ''', (seller_id,)).fetchone()
            return dict(row) if row else None

    def get_category_progress(self, category_id):
        """获取指定分类的同步进度"""
        with self.db.get_connection() as conn:
            total = conn.execute(
                "SELECT COUNT(DISTINCT seller_id) as total FROM seller_sync_tracking WHERE category_id = ?",
                (category_id,)
            ).fetchone()["total"]
            completed = conn.execute(
                "SELECT COUNT(DISTINCT seller_id) as total FROM seller_sync_tracking WHERE category_id = ? AND status = 'completed'",
                (category_id,)
            ).fetchone()["total"]
            return {"total": total, "completed": completed}
