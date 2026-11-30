"""产品库存同步服务

流程：从 products 表获取待同步产品（按卖家分组）→ 逐卖家复用「指定卖家同步库存」原子能力，
串行调用产品动销（库存趋势）API → 以响应最大日期为基准偏移，计算最近三日/一周/两周/一月
库存变化 → 更新 products 表（当前库存、库存同步时间、各区间库存变化）

强制同步为否时，仅同步 库存同步时间小于当日 的产品。
卖家已有原子能力在执行时，该卖家本次同步请求被忽略（跳过其产品）。
"""

import os
import sys
from datetime import datetime, timedelta

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(SCRIPT_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from database import DatabaseManager
from config import CURL_FILE_PATH
from models.product import ProductModel
from services.atomic_sync import STATUS_IGNORED, sync_seller_inventory
from services.web_api import Gigab2bWebApi


class ProductSyncService:
    def __init__(self, db_manager=None, curl_file_path=None):
        self.db = db_manager or DatabaseManager()
        self.curl_file_path = curl_file_path or CURL_FILE_PATH
        self.product_model = ProductModel(self.db)
        self._progress_callback = None
        self._running = False
        self.source = None  # 发起来源标识（供卖家信息页「任务状态」展示，定时任务会覆盖为 scheduler）

    def set_progress_callback(self, callback):
        """设置进度回调 callback(current, total, message)"""
        self._progress_callback = callback

    def _notify(self, current, total, message):
        if self._progress_callback:
            self._progress_callback(current, total, message)

    def stop(self):
        self._running = False

    # ========== 库存趋势计算 ==========

    @staticmethod
    def _to_int(value):
        """清洗库存值：去掉 + 号和逗号，转为整数；无效返回 None"""
        if value is None:
            return None
        s = str(value).replace('+', '').replace(',', '').strip()
        if not s:
            return None
        try:
            return int(float(s))
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _find_nearest(rows, target_date):
        """在趋势数据中查找日期与 target_date 最接近的一条记录"""
        best, best_diff = None, None
        for r in rows:
            try:
                d = datetime.strptime(r["data_date"], "%Y-%m-%d").date()
            except (ValueError, TypeError):
                continue
            diff = abs((d - target_date).days)
            if best_diff is None or diff < best_diff:
                best_diff, best = diff, r
        return best

    def _compute_changes(self, rows):
        """以响应最大日期为基准，计算最近3/7/14/30天库存变化

        Returns:
            (baseline_stock, {offset: change})，无有效数据返回 (None, {})
        """
        valid = [r for r in rows
                 if r.get("data_date") and self._to_int(r.get("stock_quantity")) is not None]
        if not valid:
            return None, {}

        valid.sort(key=lambda r: r["data_date"])
        baseline = valid[-1]
        baseline_date = datetime.strptime(baseline["data_date"], "%Y-%m-%d").date()
        baseline_stock = self._to_int(baseline["stock_quantity"])

        changes = {}
        for offset in (3, 7, 14, 30):
            target = baseline_date - timedelta(days=offset)
            ref = self._find_nearest(valid, target)
            ref_stock = self._to_int(ref["stock_quantity"]) if ref else baseline_stock
            changes[offset] = baseline_stock - ref_stock
        return baseline_stock, changes

    def _sync_one(self, api, product_id):
        """同步单个产品的库存趋势并更新产品表"""
        rows, err = api.fetch_stock_trend(product_id)
        if err:
            return product_id, False, f"API错误: {err}"

        baseline_stock, changes = self._compute_changes(rows)
        if baseline_stock is None:
            # 无有效库存趋势数据：仅刷新库存同步时间，标记已同步，避免反复重试
            self.product_model.touch_inventory_sync(product_id)
            return product_id, True, "无库存趋势数据，已刷新同步时间"

        self.product_model.update_inventory_sync(
            product_id,
            str(baseline_stock),
            stock_change_3d=changes.get(3),
            stock_change_7d=changes.get(7),
            stock_change_14d=changes.get(14),
            stock_change_30d=changes.get(30),
        )
        return product_id, True, f"库存 {baseline_stock}"

    # ========== 同步入口 ==========

    def _get_sync_products(self, force, category_id=None):
        """从 products 表获取待同步产品（含所属卖家）

        强制同步返回全部；否则仅返回 库存同步时间为空或早于当日 的产品。
        category_id 指定时仅同步属于该分类的产品。
        按 seller_id 聚簇排序，便于按卖家分组调用原子能力。
        """
        today = datetime.now().date().isoformat()
        with self.db.get_connection() as conn:
            if force:
                sql = "SELECT product_id, seller_id FROM products"
                params = []
            else:
                sql = """
                    SELECT product_id, seller_id FROM products
                    WHERE inventory_sync_time IS NULL
                       OR date(inventory_sync_time) < ?
                """
                params = [today]
            if category_id:
                # 前面已有 WHERE 时用 AND，否则以 WHERE 开头（如强制同步全量查询）
                sql += " AND" if params else " WHERE"
                sql += """
                    EXISTS (
                        SELECT 1 FROM json_each(products.category_ids) je WHERE je.value = ?
                    )
                """
                params.append(int(category_id))
            sql += " ORDER BY seller_id, product_id"
            rows = conn.execute(sql, params).fetchall()
            return [(r[0], r[1]) for r in rows]

    def sync_products(self, force=False, category_id=None):
        """串行执行产品库存同步（按卖家分组复用「指定卖家同步库存」原子能力）

        Args:
            force: 强制重新同步（忽略同步时间，全部产品）
            category_id: 仅同步指定分类下的产品（None 表示全部）
        Returns:
            (synced_count, total_count)
        """
        if not os.path.exists(self.curl_file_path):
            raise FileNotFoundError(f"cURL 配置文件不存在: {self.curl_file_path}")

        self._running = True

        products = self._get_sync_products(force, category_id)
        total_count = len(products)
        mode = "强制" if force else "增量"
        scope = f"分类 {category_id}" if category_id else "全部分类"
        self._notify(0, total_count, f"{scope} {mode}同步待处理产品: {total_count} 个")

        if total_count == 0:
            self._running = False
            self._notify(0, 0, "没有待同步的产品")
            return 0, 0, 0

        start_time = datetime.now().isoformat()
        api = Gigab2bWebApi(curl_file_path=self.curl_file_path)
        synced_count = 0
        failed_count = 0
        ignored_count = 0
        completed = 0

        # 按卖家分组：同一卖家的待同步产品交给「指定卖家同步库存」原子能力一次处理
        grouped = {}
        for product_id, seller_id in products:
            grouped.setdefault(seller_id, []).append(product_id)

        for seller_id, product_ids in grouped.items():
            if not self._running:
                break
            group_total = len(product_ids)

            if seller_id is None:
                # 无归属卖家的产品：按产品逐个同步（不在任何卖家的原子能力范围内）
                for pid in product_ids:
                    if not self._running:
                        break
                    completed += 1
                    _pid, ok, msg = self._sync_one(api, pid)
                    if ok:
                        synced_count += 1
                    else:
                        failed_count += 1
                        self._notify(completed, total_count, f"产品 {pid} 同步失败: {msg}")
                continue

            base = completed

            def progress_cb(_sid, status, message, progress=None, _base=base, _group=group_total):
                if progress is not None:
                    self._notify(min(total_count, _base + int(round(progress * _group))),
                                 total_count, message)
                else:
                    self._notify(_base, total_count, message)

            result = sync_seller_inventory(
                seller_id, product_ids=product_ids, api=api, db=self.db,
                progress_callback=progress_cb,
                should_stop=lambda: not self._running,
                source=self.source or 'inventory_sync',
            )
            completed += group_total

            if result['status'] == STATUS_IGNORED:
                # 该卖家已有原子能力在执行：本次请求被忽略，跳过该卖家全部产品
                ignored_count += group_total
                self._notify(completed, total_count, f"{result['message']}（跳过 {group_total} 个产品）")
                continue

            synced_count += result.get('synced', 0)
            failed_count += result.get('failed', 0)
            self._notify(completed, total_count, result['message'])

        self._running = False
        message = f"同步完成，成功 {synced_count} 个，失败 {failed_count} 个"
        if ignored_count:
            message += f"，忽略 {ignored_count} 个"
        self._notify(synced_count, total_count, message)

        # 写入 extraction_logs 持久化日志（带上同步分类，便于按分类查询最近一次记录）
        # 有失败产品时记为 failed，避免"全部失败"被当作成功完成
        end_time = datetime.now().isoformat()
        try:
            with self.db.get_connection() as conn:
                conn.execute('''
                    INSERT INTO extraction_logs (category_id, data_date, status, product_count, start_time, end_time, task_type)
                    VALUES (?, ?, ?, ?, ?, ?, 'inventory_sync')
                ''', (category_id, datetime.now().date().isoformat(),
                      'failed' if failed_count else 'success',
                      synced_count, start_time, end_time))
                conn.commit()
        except Exception as e:
            print(f"[inventory_sync] 写入日志失败: {e}")

        return synced_count, total_count, failed_count
