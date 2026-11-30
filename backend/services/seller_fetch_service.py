"""卖家抓取服务（阶段A1）

职责：按分类搜索卖家，仅将卖家ID写入 seller_sync_tracking（status=pending），
不抓取任何产品数据。产品抓取由 product_fetch_service 负责。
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
from models.sync_tracking import SyncTrackingModel
from services.web_api import Gigab2bWebApi


class SellerFetchService:
    def __init__(self, db_manager=None, curl_file_path=None):
        self.db = db_manager or DatabaseManager()
        self.curl_file_path = curl_file_path or CURL_FILE_PATH
        self.tracking_model = SyncTrackingModel(self.db)
        self._progress_callback = None

    def set_progress_callback(self, callback):
        """设置进度回调函数 callback(category_id, seller_id, status, message, progress=None)"""
        self._progress_callback = callback

    def _notify(self, category_id, seller_id, status, message, progress=None):
        if self._progress_callback:
            self._progress_callback(category_id, seller_id, status, message, progress)

    def fetch(self, category_ids=None, force=False):
        """执行卖家抓取：按分类搜索卖家并 UPSERT 写入 tracking 表

        Args:
            category_ids: 要抓取的分类ID列表，None表示全部
            force: 强制模式（已存在卖家也重置为 pending）
        Returns:
            total_sellers: 本次写入的卖家数
        """
        if not os.path.exists(self.curl_file_path):
            raise FileNotFoundError(f"cURL 配置文件不存在: {self.curl_file_path}")

        api = Gigab2bWebApi(curl_file_path=self.curl_file_path)
        effective_ids = category_ids if category_ids else CATEGORY_IDS

        total_sellers = 0
        start_time = datetime.now().isoformat()
        category_total = len(effective_ids)

        self._notify(None, None, "start", f"开始卖家抓取，共 {category_total} 个分类")

        for idx, category_id in enumerate(effective_ids, 1):
            cat_name = CATEGORY_NAME_MAP.get(category_id, str(category_id))
            self._notify(category_id, None, "category_start",
                         f"[{idx}/{category_total}] 分类: {cat_name} ({category_id})")

            cat_start_time = datetime.now().isoformat()
            try:
                count = self._fetch_by_category(api, category_id)
            except Exception as e:
                # 致命错误（如 cURL 令牌失效导致搜索失败）：提示用户并中止整个任务
                self._notify(None, None, "error", f"卖家抓取已中止：{str(e)}")
                self._write_log(start_time, "failed", 0)
                raise

            # 按分类写入抓取日志（前端按分类展示抓取记录）
            self._write_log(cat_start_time, "success", count, category_id=category_id)
            total_sellers += count
            # 多分类时按分类完成情况更新进度，单分类时分类完成即100%
            cat_progress = idx / category_total if category_total > 1 else 1.0
            self._notify(category_id, None, "category_done",
                         f"分类 {cat_name} 卖家抓取完成，共 {count} 个卖家", progress=cat_progress)

        self._write_log(start_time, "success", total_sellers)
        self._notify(None, None, "done", f"卖家抓取完成，共 {total_sellers} 个卖家")

        return total_sellers

    def _fetch_by_category(self, api, category_id):
        """抓取指定分类下的所有卖家ID并写入 tracking 表"""
        seller_ids, search_err = api.search_sellers_by_category(category_id)
        if search_err:
            # API 调用失败（多为 cURL 配置中的令牌失效），提示用户并中止
            raise RuntimeError(
                f"分类 {category_id} {search_err}。"
                f"可能原因：cURL 配置中的令牌已过期或无效，请更新 {self.curl_file_path} 后重试。"
            )

        for seller_id in seller_ids:
            self.tracking_model.upsert_pending(seller_id, category_id)

        return len(seller_ids)

    def _write_log(self, start_time, status, count, category_id=None):
        """写入提取日志（task_type=seller_fetch）

        category_id=None 时为多分类汇总日志，否则为该分类的抓取日志
        """
        with self.db.get_connection() as conn:
            conn.execute('''
                INSERT INTO extraction_logs (data_date, status, product_count, start_time, end_time, task_type, category_id)
                VALUES (?, ?, ?, ?, ?, 'seller_fetch', ?)
            ''', (datetime.now().date().isoformat(), status, count,
                  start_time, datetime.now().isoformat(), category_id))
            conn.commit()
