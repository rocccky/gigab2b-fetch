"""卖家信息页手动同步编排（复用指定卖家原子能力）

对指定卖家串行调用原子能力：
1. 同步产品（sync_seller_products）
2. 同步库存（sync_seller_inventory）

原子能力自身保证「同一卖家同一时刻只允许一个在执行」：
被其它原子能力占用时该能力返回 ignored，本次请求按忽略处理（不排队）。
"""

import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(SCRIPT_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from config import CURL_FILE_PATH
from database import DatabaseManager
from services.atomic_sync import (
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_IGNORED,
    sync_seller_inventory,
    sync_seller_products,
)
from services.web_api import Gigab2bWebApi


class SellerSyncService:
    """卖家信息页手动同步：串行复用原子能力"""

    def __init__(self, db_manager=None, curl_file_path=None):
        self.db = db_manager or DatabaseManager()
        self.curl_file_path = curl_file_path or CURL_FILE_PATH
        self._progress_callback = None
        self._running = False

    def set_progress_callback(self, callback):
        """设置进度回调 callback(seller_id, status, message, progress=None)"""
        self._progress_callback = callback

    def _notify(self, seller_id, status, message, progress=None):
        if self._progress_callback:
            self._progress_callback(seller_id, status, message, progress)

    def stop(self):
        self._running = False

    def sync_seller(self, seller_id, sync_products=True, sync_inventory=True, token=None):
        """同步单个卖家：串行调用「同步产品」「同步库存」原子能力

        Args:
            seller_id: 卖家ID（产品同步时可为 sellers 表中不存在的ID）
            sync_products: 是否执行产品同步
            sync_inventory: 是否执行库存同步
            token: 发起前预占原子能力的令牌（由受理侧 reserve 得到）
        Returns:
            dict: status(completed/ignored)、message、total、detail_count、synced
        Raises:
            RuntimeError: 原子能力执行失败（任务标记为失败）
        """
        if not os.path.exists(self.curl_file_path):
            raise FileNotFoundError(f"cURL 配置文件不存在: {self.curl_file_path}")

        self._running = True
        api = Gigab2bWebApi(curl_file_path=self.curl_file_path)
        messages = []
        total = 0
        detail_count = 0
        synced = 0

        def progress_cb(_seller_id, status, message, progress=None):
            self._notify(_seller_id, status, message, progress)

        try:
            if sync_products:
                result = sync_seller_products(
                    seller_id, api=api, db=self.db,
                    progress_callback=progress_cb,
                    should_stop=lambda: not self._running,
                    token=token, source='seller_page',
                )
                if result['status'] == STATUS_IGNORED:
                    return {'status': STATUS_IGNORED, 'message': result['message'],
                            'total': 0, 'detail_count': 0, 'synced': 0}
                if result['status'] == STATUS_FAILED:
                    raise RuntimeError(result['message'])
                total = result['product_count']
                detail_count = result['detail_count']
                messages.append(result['message'])

            if sync_inventory:
                result = sync_seller_inventory(
                    seller_id, api=api, db=self.db,
                    progress_callback=progress_cb,
                    should_stop=lambda: not self._running,
                    token=token, source='seller_page',
                )
                if result['status'] == STATUS_IGNORED:
                    return {'status': STATUS_IGNORED, 'message': result['message'],
                            'total': total, 'detail_count': detail_count, 'synced': 0}
                if result['status'] == STATUS_FAILED:
                    raise RuntimeError(result['message'])
                synced = result.get('synced', 0)
                messages.append(result['message'])

            return {
                'status': STATUS_COMPLETED,
                'message': '；'.join(messages),
                'total': total,
                'detail_count': detail_count,
                'synced': synced,
            }
        finally:
            self._running = False
