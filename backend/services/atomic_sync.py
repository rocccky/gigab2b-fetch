"""指定卖家同步的原子能力

原子能力（同一时刻同一卖家只允许一个在执行，重复请求直接忽略，不排队）：
- sync_seller_products(seller_id, ...)   指定卖家同步产品（搜索产品 → 抓详情 → 写库）
- sync_seller_inventory(seller_id, ...)  指定卖家同步产品库存（刷新库存趋势与区间变化）

复用方：
- 卖家信息页手动「产品同步 / 库存同步」按钮
- 「产品抓取」「库存同步」菜单下的手动抓取（分类级批量任务逐卖家调用）
- 定时任务中产品抓取 / 库存同步的自动执行

原子能力入参 seller 级互斥；批量调用方遇到 status='ignored' 时按“本次请求被忽略”处理。
"""

import os
import sys
import threading
import uuid
from datetime import datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(SCRIPT_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from database import DatabaseManager
from config import CURL_FILE_PATH
from models.product import ProductModel
from models.seller import SellerModel
from models.seller_product import SellerProductModel
from services.web_api import Gigab2bWebApi
from services.product_parser import parse_product_detail

# 原子能力标识
CAPABILITY_PRODUCTS = 'products'
CAPABILITY_INVENTORY = 'inventory'
CAPABILITY_NAMES = {
    CAPABILITY_PRODUCTS: '同步产品',
    CAPABILITY_INVENTORY: '同步库存',
}

# 原子能力执行结果状态
STATUS_COMPLETED = 'completed'
STATUS_SKIPPED = 'skipped'
STATUS_IGNORED = 'ignored'
STATUS_FAILED = 'failed'

# 原子能力发起来源（卖家信息页「任务状态」展示用）
SOURCE_NAMES = {
    'seller_page': '卖家信息页',
    'product_fetch': '产品抓取',
    'inventory_sync': '库存同步',
    'scheduler': '定时任务',
}


class AtomicSyncRegistry:
    """原子能力运行登记表（单例）

    同一卖家同一时刻只允许一个原子能力在执行；占用期间新的执行请求直接忽略。
    """

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    obj = super().__new__(cls)
                    obj._running = {}
                    obj._running_lock = threading.Lock()
                    obj._last = {}
                    obj._last_lock = threading.Lock()
                    cls._instance = obj
        return cls._instance

    def try_acquire(self, seller_id, capability, token=None):
        """尝试占用该卖家的原子能力

        Args:
            token: 发起方预占时使用的令牌。与当前占用者令牌一致时视为
                   同一发起方持有，不判为冲突，并把占用更新为当前执行的能力
                   （保证整个任务期间该卖家始终只占一个名额）。
        Returns:
            None: 占用成功（或已由同一发起方持有）
            dict: 其它发起方正在占用，返回其占用信息（capability / capability_name / started_at）
        """
        with self._running_lock:
            holder = self._running.get(seller_id)
            if holder:
                if token is not None and holder.get('token') == token:
                    holder['capability'] = capability
                    holder['capability_name'] = CAPABILITY_NAMES.get(capability, capability)
                    return None
                return dict(holder)
            self._running[seller_id] = {
                'capability': capability,
                'capability_name': CAPABILITY_NAMES.get(capability, capability),
                'started_at': datetime.now().isoformat(),
                'token': token,
            }
            return None

    def reserve(self, seller_id, capability):
        """发起任务前同步预占该卖家的原子能力，避免请求已受理但锁尚未生效的空窗

        Returns:
            (token, None): 预占成功；token 需透传给原子能力，否则会被自己判为冲突
            (None, holder): 该卖家已有原子能力在执行，返回其占用信息
        """
        token = uuid.uuid4().hex
        holder = self.try_acquire(seller_id, capability, token=token)
        if holder:
            return None, holder
        return token, None

    def release(self, seller_id, capability=None, token=None):
        """释放占用

        capability 指定时仅释放匹配的占用；token 指定时仅释放同一发起方的占用
        （避免误释放他人持有的锁）。
        """
        with self._running_lock:
            holder = self._running.get(seller_id)
            if not holder:
                return
            if capability is not None and holder['capability'] != capability:
                return
            if token is not None and holder.get('token') != token:
                return
            self._running.pop(seller_id, None)

    def get_running(self, seller_id=None):
        """查询运行中的原子能力；seller_id 为空时返回全部（不含内部令牌）"""
        fields = ('capability', 'capability_name', 'started_at')
        with self._running_lock:
            if seller_id is not None:
                holder = self._running.get(seller_id)
                if not holder:
                    return None
                return dict({k: holder[k] for k in fields}, seller_id=seller_id)
            return [dict({k: v[k] for k in fields}, seller_id=k) for k, v in self._running.items()]

    # ========== 最近一次执行记录（卖家信息页「任务状态」查看） ==========

    MAX_LAST_RECORDS = 500

    def start_record(self, seller_id, capability, source=None):
        """开始记录一次原子能力执行（无论由哪个入口发起）"""
        record = {
            'seller_id': seller_id,
            'capability': capability,
            'capability_name': CAPABILITY_NAMES.get(capability, capability),
            'source': source,
            'source_name': SOURCE_NAMES.get(source, source or ''),
            'status': 'running',
            'message': '执行中...',
            'progress': 0,
            'logs': [],
            'started_at': datetime.now().isoformat(),
            'finished_at': None,
        }
        with self._last_lock:
            self._last[(seller_id, capability)] = record
            if len(self._last) > self.MAX_LAST_RECORDS:
                oldest = min(self._last, key=lambda k: self._last[k]['started_at'])
                self._last.pop(oldest, None)
        return record

    def record_log(self, seller_id, capability, message, progress=None):
        """追加执行日志到最近一次执行记录"""
        line = f"[{datetime.now().strftime('%H:%M:%S')}] {message}"
        with self._last_lock:
            record = self._last.get((seller_id, capability))
            if not record:
                return
            record['logs'].append(line)
            if len(record['logs']) > 200:
                record['logs'] = record['logs'][-100:]
            record['message'] = message
            if progress is not None:
                record['progress'] = int(progress * 100)

    def finish_record(self, seller_id, capability, status, message):
        """标记最近一次执行记录结束"""
        with self._last_lock:
            record = self._last.get((seller_id, capability))
            if not record:
                return
            record['status'] = status
            if message:
                record['message'] = message
            record['finished_at'] = datetime.now().isoformat()
            if status == STATUS_COMPLETED:
                record['progress'] = 100

    def get_last(self, seller_id, capability=None):
        """查询该卖家最近一次的原子能力执行记录；capability 为空时返回各能力的最新记录"""
        with self._last_lock:
            if capability is not None:
                record = self._last.get((seller_id, capability))
                return dict(record, logs=list(record['logs'])) if record else None
            result = {}
            for (sid, cap), record in self._last.items():
                if sid == seller_id:
                    result[cap] = dict(record, logs=list(record['logs']))
            return result


atomic_sync_registry = AtomicSyncRegistry()


def _ignored_result(seller_id, capability, holder):
    """构造“请求被忽略”结果"""
    name = CAPABILITY_NAMES.get(capability, capability)
    running_name = holder.get('capability_name', '') if holder else ''
    return {
        'status': STATUS_IGNORED,
        'seller_id': seller_id,
        'capability': capability,
        'message': f"卖家 {seller_id} 正在执行{running_name}，本次{name}请求已忽略",
    }


def _count_products_by_seller(db, seller_id):
    """products 表中该卖家的产品数"""
    with db.get_connection() as conn:
        row = conn.execute(
            'SELECT COUNT(*) AS c FROM products WHERE seller_id = ?', (seller_id,)
        ).fetchone()
        return row['c'] if row else 0


def _get_seller_product_ids(db, seller_id):
    """products 表中该卖家的全部产品ID（库存同步范围）"""
    with db.get_connection() as conn:
        rows = conn.execute(
            'SELECT product_id FROM products WHERE seller_id = ? ORDER BY product_id',
            (seller_id,)
        ).fetchall()
        return [r['product_id'] for r in rows]


def sync_seller_products(seller_id, category_id=None, category_name=None,
                         progress_callback=None, api=None, db=None, should_stop=None,
                         token=None, source=None):
    """原子能力：指定卖家同步产品

    搜索该卖家全部产品ID → 与 products 表已有产品数核对（一致则跳过详情抓取）
    → 抓取产品详情写入 products / sellers → 写入 seller_products 关联表

    Args:
        seller_id: 卖家ID（可为 sellers 表中不存在的ID）
        category_id / category_name: 关联记录的分类归属（批量抓取时传入，手动同步为空）
        progress_callback: callback(seller_id, status, message, progress=None)
        api: 复用的接口实例（批量场景避免重复初始化）
        db: 复用的数据库管理器
        should_stop: 返回 True 时提前中止
        token: 发起方预占令牌（预占场景传入，避免被自己判为冲突）
    Returns:
        dict: status(completed/skipped/ignored/failed)、product_count、detail_count、message
    """
    holder = atomic_sync_registry.try_acquire(seller_id, CAPABILITY_PRODUCTS, token=token)
    if holder:
        return _ignored_result(seller_id, CAPABILITY_PRODUCTS, holder)

    db = db or DatabaseManager()
    product_model = ProductModel(db)
    seller_model = SellerModel(db)
    seller_product_model = SellerProductModel(db)

    result = {
        'status': STATUS_COMPLETED,
        'seller_id': seller_id,
        'capability': CAPABILITY_PRODUCTS,
        'product_count': 0,
        'detail_count': 0,
        'message': '',
    }

    def notify(status, message, progress=None):
        atomic_sync_registry.record_log(seller_id, CAPABILITY_PRODUCTS, message, progress=progress)
        if progress_callback:
            progress_callback(seller_id, status, message, progress)

    atomic_sync_registry.start_record(seller_id, CAPABILITY_PRODUCTS, source=source)

    try:
        api = api or Gigab2bWebApi(curl_file_path=CURL_FILE_PATH)

        # 1. 搜索该卖家的所有产品ID
        product_ids, err = api.search_product_ids_by_seller(seller_id)
        if err:
            result['status'] = STATUS_FAILED
            result['message'] = f"卖家 {seller_id} 搜索产品失败: {err}"
            notify('failed', result['message'])
            return result

        result['product_count'] = len(product_ids)
        db_count = _count_products_by_seller(db, seller_id)

        # 2. 产品数与产品表已有数一致 → 视为已完整，跳过详情抓取
        if product_ids and len(product_ids) == db_count:
            result['status'] = STATUS_SKIPPED
            result['message'] = f"卖家 {seller_id} 产品数一致({db_count})，跳过详情抓取"
            notify('skip', result['message'])
            return result

        notify('found', f"卖家 {seller_id} 找到 {len(product_ids)} 个产品（产品表已有 {db_count} 个）")

        # 3. 抓取产品详情并写库
        if product_ids:
            products_data, detail_err = api.get_product_list(product_ids)
            if detail_err:
                notify('warning',
                       f"卖家 {seller_id} 获取产品详情失败: {detail_err}（仅记录关联，未更新详情）")
                products_data = []

            total_cnt = len(products_data)
            for i, item in enumerate(products_data, 1):
                if should_stop and should_stop():
                    break
                product_data, seller_data = parse_product_detail(
                    item, category_id=category_id, category_name=category_name)
                if product_data:
                    product_model.upsert(product_data)
                    if seller_data:
                        seller_model.upsert(seller_data)
                    result['detail_count'] += 1
                if total_cnt and (i % 10 == 0 or i == total_cnt):
                    notify('detail', f"卖家 {seller_id} 更新详情 {i}/{total_cnt}",
                           progress=i / total_cnt)

        # 4. 写入卖家-产品关联表（产品可能无分类，归为未分类）
        seller_product_model.upsert_batch(seller_id, product_ids, category_id=category_id)

        result['message'] = (f"卖家 {seller_id} 产品同步完成，共 {len(product_ids)} 个产品，"
                            f"更新详情 {result['detail_count']} 个")
        notify('completed', result['message'])
        return result
    except Exception as e:
        result['status'] = STATUS_FAILED
        result['message'] = f"卖家 {seller_id} 产品同步失败: {str(e)}"
        notify('failed', result['message'])
        return result
    finally:
        atomic_sync_registry.finish_record(
            seller_id, CAPABILITY_PRODUCTS, result['status'], result['message'])
        if token is None:
            atomic_sync_registry.release(seller_id, CAPABILITY_PRODUCTS)


def sync_seller_inventory(seller_id, product_ids=None, progress_callback=None,
                          api=None, db=None, should_stop=None, token=None, source=None):
    """原子能力：指定卖家同步产品库存

    product_ids 为空时同步该卖家在 products 表中的全部产品（卖家信息页手动同步）；
    批量任务按待同步集合传入，避免重复同步已是最新的产品。

    Args:
        seller_id: 卖家ID
        product_ids: 待同步产品ID列表，None 表示该卖家全部产品
        progress_callback: callback(seller_id, status, message, progress=None)
        api: 复用的接口实例
        db: 复用的数据库管理器
        should_stop: 返回 True 时提前中止
        token: 发起方预占令牌（预占场景传入，避免被自己判为冲突）
    Returns:
        dict: status(completed/ignored/failed)、total、synced、failed、message
    """
    holder = atomic_sync_registry.try_acquire(seller_id, CAPABILITY_INVENTORY, token=token)
    if holder:
        return _ignored_result(seller_id, CAPABILITY_INVENTORY, holder)

    db = db or DatabaseManager()
    result = {
        'status': STATUS_COMPLETED,
        'seller_id': seller_id,
        'capability': CAPABILITY_INVENTORY,
        'total': 0,
        'synced': 0,
        'failed': 0,
        'message': '',
    }

    def notify(status, message, progress=None):
        atomic_sync_registry.record_log(seller_id, CAPABILITY_INVENTORY, message, progress=progress)
        if progress_callback:
            progress_callback(seller_id, status, message, progress)

    atomic_sync_registry.start_record(seller_id, CAPABILITY_INVENTORY, source=source)

    try:
        # 延迟导入避免与 product_sync_service 形成循环依赖
        from services.product_sync_service import ProductSyncService
        sync_service = ProductSyncService(db_manager=db)
        api = api or Gigab2bWebApi(curl_file_path=CURL_FILE_PATH)

        if product_ids is None:
            product_ids = _get_seller_product_ids(db, seller_id)

        total = len(product_ids)
        result['total'] = total
        notify('inventory_start', f"卖家 {seller_id} 待同步库存产品 {total} 个", progress=0.0)

        for i, pid in enumerate(product_ids, 1):
            if should_stop and should_stop():
                break
            _pid, ok, msg = sync_service._sync_one(api, pid)
            if ok:
                result['synced'] += 1
            else:
                result['failed'] += 1
                notify('inventory_failed', f"产品 {pid} 库存同步失败: {msg}",
                       progress=i / total if total else 1.0)
            if total and (i % 10 == 0 or i == total):
                notify('inventory_progress',
                       f"卖家 {seller_id} 库存同步 {i}/{total}，成功 {result['synced']}，失败 {result['failed']}",
                       progress=i / total)

        result['message'] = (f"卖家 {seller_id} 库存同步完成，共 {total} 个产品，"
                            f"成功 {result['synced']} 个，失败 {result['failed']} 个")
        return result
    except Exception as e:
        result['status'] = STATUS_FAILED
        result['message'] = f"卖家 {seller_id} 库存同步失败: {str(e)}"
        notify('failed', result['message'])
        return result
    finally:
        atomic_sync_registry.finish_record(
            seller_id, CAPABILITY_INVENTORY, result['status'], result['message'])
        # 预占场景（token 非空）整任务共用一把锁，由发起方统一释放
        if token is None:
            atomic_sync_registry.release(seller_id, CAPABILITY_INVENTORY)
