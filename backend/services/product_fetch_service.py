"""产品抓取服务（阶段A2）

职责：从 seller_sync_tracking 读取待抓取卖家（默认 status != 'completed'，强制时全部重置），
逐卖家复用「指定卖家同步产品」原子能力（search → 抓详情 → 写库），刷新卖家状态。

产品数核对、详情抓取与写库逻辑均在原子能力内实现，此处仅负责分类级编排与状态刷新。
卖家已有原子能力在执行时，本次抓取请求被忽略并跳过该卖家。
"""

import os
import sys

# 确保能导入上级模块
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(SCRIPT_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from datetime import datetime

from database import DatabaseManager
from config import CATEGORY_IDS, CATEGORY_NAME_MAP, CURL_FILE_PATH
from models.seller_product import SellerProductModel
from models.sync_tracking import SyncTrackingModel
from services.atomic_sync import (
    STATUS_FAILED,
    STATUS_IGNORED,
    STATUS_SKIPPED,
    sync_seller_products,
)
from services.web_api import Gigab2bWebApi


class ProductFetchService:
    def __init__(self, db_manager=None, curl_file_path=None):
        self.db = db_manager or DatabaseManager()
        self.curl_file_path = curl_file_path or CURL_FILE_PATH
        self.seller_product_model = SellerProductModel(self.db)
        self.tracking_model = SyncTrackingModel(self.db)
        self._progress_callback = None
        self.source = None  # 发起来源标识（供卖家信息页「任务状态」展示，定时任务会覆盖为 scheduler）

    def set_progress_callback(self, callback):
        """设置进度回调函数 callback(category_id, seller_id, status, message, progress=None)"""
        self._progress_callback = callback

    def _notify(self, category_id, seller_id, status, message, progress=None):
        if self._progress_callback:
            self._progress_callback(category_id, seller_id, status, message, progress)

    def fetch(self, category_ids=None, force=False):
        """执行产品抓取：从 tracking 表取待抓取卖家并抓取产品写库

        Args:
            category_ids: 要抓取的分类ID列表，None表示全部
            force: 强制模式（忽略已完成，全部重置为 pending 重新抓取）
        Returns:
            (total_products, distinct_products)
        """
        if not os.path.exists(self.curl_file_path):
            raise FileNotFoundError(f"cURL 配置文件不存在: {self.curl_file_path}")

        api = Gigab2bWebApi(curl_file_path=self.curl_file_path)
        effective_ids = category_ids if category_ids else CATEGORY_IDS

        total_products = 0
        failed_sellers = 0
        start_time = datetime.now().isoformat()
        category_total = len(effective_ids)

        self._notify(None, None, "start", f"开始产品抓取，共 {category_total} 个分类")

        for idx, category_id in enumerate(effective_ids, 1):
            cat_name = CATEGORY_NAME_MAP.get(category_id, str(category_id))
            self._notify(category_id, None, "category_start",
                         f"[{idx}/{category_total}] 分类: {cat_name} ({category_id})")

            cat_start_time = datetime.now().isoformat()
            # 任务开始前先写一条 running 状态的日志，确保中断时也有记录
            log_id = self._write_log(cat_start_time, "running", 0, category_id=category_id)

            try:
                count, skip_count, cat_failed = self._fetch_by_category(api, category_id, force,
                                                                       category_idx=idx, category_total=category_total)
            except Exception as e:
                # 致命错误（如 cURL 令牌失效导致搜索失败）：更新日志为失败
                self._update_log(log_id, "failed", 0)
                self._notify(None, None, "error", f"产品抓取已中止：{str(e)}")
                self._write_log(start_time, "failed", 0)
                raise

            # 正常完成：按该分类是否有卖家失败更新日志状态
            self._update_log(log_id, "failed" if cat_failed else "success", count)
            total_products += count
            failed_sellers += cat_failed
            # 多分类时按分类完成情况更新进度，单分类时分类完成即100%
            cat_progress = idx / category_total if category_total > 1 else 1.0
            self._notify(category_id, None, "category_done",
                         f"分类 {cat_name} 产品抓取完成，处理 {count} 个产品"
                         f"（跳过产品数一致 {skip_count} 个）", progress=cat_progress)

        # 查询去重后的实际关联产品数（与页面统计口径一致）
        distinct_products = self.seller_product_model.count_total_products()

        self._write_log(start_time, "failed" if failed_sellers else "success", distinct_products)
        if failed_sellers:
            self._notify(None, None, "done",
                         f"产品抓取未全部成功：{failed_sellers} 个卖家抓取失败，"
                         f"共处理 {total_products} 个产品（去重后 {distinct_products} 个）")
        else:
            self._notify(None, None, "done",
                         f"产品抓取完成，处理 {total_products} 个产品（去重后 {distinct_products} 个）")

        return total_products, distinct_products, failed_sellers

    def _fetch_by_category(self, api, category_id, force=False, category_idx=0, category_total=1):
        """抓取指定分类下的待抓取卖家"""
        if force:
            self.tracking_model.reset_to_pending(category_id)

        # 全量卖家（含已完成）与待抓取卖家（pending/failed/running 残留）
        all_sellers = self.tracking_model.get_sellers_by_category(category_id, exclude_completed=False)
        seller_ids = self.tracking_model.get_sellers_by_category(category_id, exclude_completed=True)
        completed_count = len(all_sellers) - len(seller_ids)
        seller_total = len(seller_ids)
        self._notify(category_id, None, "sellers_found",
                     f"分类 {category_id} 共 {len(all_sellers)} 个卖家，"
                     f"已完成跳过 {completed_count} 个，待抓取 {seller_total} 个")

        total_count = 0
        skip_count = 0
        failed_count = 0
        ignored_count = 0
        cat_name = CATEGORY_NAME_MAP.get(category_id, str(category_id))
        for s_idx, seller_id in enumerate(seller_ids, 1):
            # 进度 = 100*(已处理卖家/该分类卖家数)/分类数，多分类时按分类份额缩放卖家进度
            seller_progress = None
            if seller_total > 0:
                if category_total > 1:
                    seller_progress = (category_idx - 1) / category_total + (s_idx / seller_total) / category_total
                else:
                    seller_progress = s_idx / seller_total

            self._notify(category_id, seller_id, "running",
                         f"正在抓取卖家 {seller_id} ({s_idx}/{seller_total})", progress=seller_progress)

            # 复用「指定卖家同步产品」原子能力；该卖家已有原子能力在执行时本次请求被忽略
            result = sync_seller_products(
                seller_id, category_id=category_id, category_name=cat_name,
                api=api, db=self.db,
                source=self.source or 'product_fetch',
                progress_callback=lambda _sid, status, message, progress=None:
                    self._notify(category_id, _sid, status, message, progress=seller_progress),
            )

            if result['status'] == STATUS_IGNORED:
                ignored_count += 1
                self._notify(category_id, seller_id, "ignored",
                             f"{result['message']}（本次跳过）", progress=seller_progress)
                continue

            if result['status'] == STATUS_FAILED:
                # 该卖家同步失败（如 API 限流），标记失败并继续下一个卖家
                failed_count += 1
                self.tracking_model.update_status(seller_id, category_id, "failed", 0)
                self._notify(category_id, seller_id, "failed",
                             f"{result['message']}，已标记失败", progress=seller_progress)
                continue

            product_count = result['product_count']
            self.tracking_model.update_status(seller_id, category_id, "completed", product_count)
            total_count += product_count
            if result['status'] == STATUS_SKIPPED:
                skip_count += 1
            self._notify(category_id, seller_id,
                         "skip" if result['status'] == STATUS_SKIPPED else "completed",
                         result['message'], progress=seller_progress)

        if ignored_count:
            self._notify(category_id, None, "ignored",
                         f"分类 {category_id} 有 {ignored_count} 个卖家正在执行其它同步，本次已忽略")

        if failed_count:
            self._notify(category_id, None, "failed",
                         f"分类 {category_id} 有 {failed_count} 个卖家抓取失败")

        return total_count, skip_count, failed_count

    def _write_log(self, start_time, status, count, category_id=None):
        """写入提取日志并返回日志ID（task_type=product_fetch）

        category_id=None 时为多分类汇总日志，否则为该分类的抓取日志
        """
        with self.db.get_connection() as conn:
            cursor = conn.execute('''
                INSERT INTO extraction_logs (data_date, status, product_count, start_time, end_time, task_type, category_id)
                VALUES (?, ?, ?, ?, ?, 'product_fetch', ?)
            ''', (datetime.now().date().isoformat(), status, count,
                  start_time, datetime.now().isoformat(), category_id))
            conn.commit()
            return cursor.lastrowid

    def _update_log(self, log_id, status, count):
        """更新已写入的日志状态与产品数"""
        with self.db.get_connection() as conn:
            conn.execute('''
                UPDATE extraction_logs
                SET status = ?, product_count = ?, end_time = ?
                WHERE id = ?
            ''', (status, count, datetime.now().isoformat(), log_id))
            conn.commit()
