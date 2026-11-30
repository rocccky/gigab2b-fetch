"""后台任务管理器

管理阶段A（卖家-产品抓取）、产品库存同步任务的生命周期和状态
"""

import threading
from datetime import datetime


class TaskManager:
    """全局任务管理器（单例）"""

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._init()
        return cls._instance

    def _init(self):
        self.tasks = {}
        self.tasks_lock = threading.Lock()
        self.task_registry = {}  # key=(category_id, date), value=task_id
        self.sync_services = {}  # 保存服务实例引用，用于停止

    def create_task(self, task_type, category_ids=None):
        """创建任务"""
        task_id = f"{task_type}_{datetime.now().strftime('%Y%m%d%H%M%S')}"
        with self.tasks_lock:
            self.tasks[task_id] = {
                "id": task_id,
                "type": task_type,
                "status": "running",
                "progress": 0,
                "current": 0,
                "total": 0,
                "message": "任务启动中...",
                "logs": [],
                "start_time": datetime.now().isoformat(),
                "end_time": None,
                "category_ids": category_ids or [],
            }
        return task_id

    def update_task(self, task_id, **kwargs):
        """更新任务状态"""
        with self.tasks_lock:
            if task_id in self.tasks:
                self.tasks[task_id].update(kwargs)

    def add_log(self, task_id, message):
        """添加日志"""
        with self.tasks_lock:
            if task_id in self.tasks:
                timestamp = datetime.now().strftime('%H:%M:%S')
                self.tasks[task_id]["logs"].append(f"[{timestamp}] {message}")
                # 限制日志数量
                if len(self.tasks[task_id]["logs"]) > 500:
                    self.tasks[task_id]["logs"] = self.tasks[task_id]["logs"][-300:]

    def complete_task(self, task_id, success=True, message=""):
        """完成任务"""
        with self.tasks_lock:
            if task_id in self.tasks:
                self.tasks[task_id]["status"] = "completed" if success else "failed"
                self.tasks[task_id]["end_time"] = datetime.now().isoformat()
                self.tasks[task_id]["progress"] = 100 if success else self.tasks[task_id]["progress"]
                if message:
                    self.tasks[task_id]["message"] = message

    def get_task(self, task_id):
        """获取任务状态"""
        with self.tasks_lock:
            task = self.tasks.get(task_id)
            if not task:
                return None
            return dict(task)

    def get_latest_task(self, task_type):
        """获取指定类型的最新任务"""
        with self.tasks_lock:
            latest = None
            for task in self.tasks.values():
                if task["type"] == task_type:
                    if latest is None or task["start_time"] > latest["start_time"]:
                        latest = task
            return dict(latest) if latest else None

    def get_all_tasks(self, task_type=None):
        """获取所有任务"""
        with self.tasks_lock:
            tasks = list(self.tasks.values())
            if task_type:
                tasks = [t for t in tasks if t["type"] == task_type]
            return [dict(t) for t in sorted(tasks, key=lambda x: x["start_time"], reverse=True)]


# 全局实例
task_manager = TaskManager()


def run_seller_fetch_task(category_ids=None, force=False, log_callback=None):
    """在后台线程中执行卖家抓取（阶段A1）：搜索卖家写入 tracking 表

    Args:
        category_ids: 分类ID列表，None/空 表示全部
        force: 强制模式
        log_callback: 可选回调 callback(status, message)，每条执行日志追加时调用（定时任务持久化用）
    """
    import sys
    import os
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    if SCRIPT_DIR not in sys.path:
        sys.path.insert(0, SCRIPT_DIR)

    from services.seller_fetch_service import SellerFetchService

    task_id = task_manager.create_task("seller_fetch", category_ids)

    def progress_callback(category_id, seller_id, status, message, progress=None):
        task_manager.add_log(task_id, message)
        if log_callback:
            log_callback(status, message)
        if category_id:
            task_manager.update_task(task_id, current_category=category_id, message=message)
        if progress is not None:
            task_manager.update_task(task_id, progress=int(progress * 100))

    def worker():
        try:
            service = SellerFetchService()
            service.set_progress_callback(progress_callback)
            task_manager.sync_services[task_id] = service

            total_sellers = service.fetch(category_ids, force)

            task_manager.update_task(task_id, result={'total_sellers': total_sellers})
            task_manager.complete_task(task_id, success=True,
                                       message=f"卖家抓取完成，共 {total_sellers} 个卖家")
        except Exception as e:
            task_manager.complete_task(task_id, success=False, message=f"卖家抓取失败: {str(e)}")
            task_manager.add_log(task_id, f"错误: {str(e)}")
            if log_callback:
                log_callback('error', f"错误: {str(e)}")
        finally:
            task_manager.sync_services.pop(task_id, None)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    return task_id


def run_product_fetch_task(category_ids=None, force=False, log_callback=None, source=None):
    """在后台线程中执行产品抓取（阶段A2）：从 tracking 表取卖家抓产品写库

    Args:
        category_ids: 分类ID列表，None/空 表示全部
        force: 强制模式
        log_callback: 可选回调 callback(status, message)，每条执行日志追加时调用（定时任务持久化用）
    """
    import sys
    import os
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    if SCRIPT_DIR not in sys.path:
        sys.path.insert(0, SCRIPT_DIR)

    from services.product_fetch_service import ProductFetchService

    task_id = task_manager.create_task("product_fetch", category_ids)

    def progress_callback(category_id, seller_id, status, message, progress=None):
        task_manager.add_log(task_id, message)
        if log_callback:
            log_callback(status, message)
        if category_id:
            task_manager.update_task(task_id, current_category=category_id, message=message)
        if progress is not None:
            task_manager.update_task(task_id, progress=int(progress * 100))

    def worker():
        try:
            service = ProductFetchService()
            if source:
                service.source = source
            service.set_progress_callback(progress_callback)
            task_manager.sync_services[task_id] = service

            total_products, distinct_products, failed_sellers = service.fetch(category_ids, force)

            task_manager.update_task(task_id, result={
                'total_products': total_products,
                'distinct_products': distinct_products,
                'failed_sellers': failed_sellers,
            })
            if failed_sellers:
                # 有卖家抓取失败（如令牌失效）：标记为失败并保留失败原因，避免被"完成"冲掉
                task_manager.complete_task(
                    task_id, success=False,
                    message=f"产品抓取未全部成功：{failed_sellers} 个卖家抓取失败，"
                            f"共处理 {total_products} 个产品（去重后 {distinct_products} 个）")
            else:
                task_manager.complete_task(task_id, success=True,
                                           message=f"产品抓取完成，共 {total_products} 个产品（去重后 {distinct_products} 个）")
        except Exception as e:
            task_manager.complete_task(task_id, success=False, message=f"产品抓取失败: {str(e)}")
            task_manager.add_log(task_id, f"错误: {str(e)}")
            if log_callback:
                log_callback('error', f"错误: {str(e)}")
        finally:
            task_manager.sync_services.pop(task_id, None)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    return task_id


def run_inventory_sync_task(force=False, category_id=None, log_callback=None, source=None):
    """在后台线程中执行库存同步（阶段B）：调用动销API刷新库存及区间变化

    Args:
        force: 强制重新同步
        category_id: 仅同步指定分类（None 表示全部待同步产品）
        log_callback: 可选回调 callback(status, message)，每条执行日志追加时调用（定时任务持久化用）
    """
    import sys
    import os
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    if SCRIPT_DIR not in sys.path:
        sys.path.insert(0, SCRIPT_DIR)

    from services.product_sync_service import ProductSyncService

    task_id = task_manager.create_task("inventory_sync", [category_id] if category_id else [])

    def progress_callback(current, total, message):
        task_manager.update_task(task_id, current=current, total=total, message=message)
        task_manager.add_log(task_id, message)
        if log_callback:
            log_callback('info', message)
        if total > 0:
            progress = int(current / total * 100)
            task_manager.update_task(task_id, progress=progress)

    def worker():
        try:
            service = ProductSyncService()
            if source:
                service.source = source
            service.set_progress_callback(progress_callback)
            task_manager.sync_services[task_id] = service

            synced, total, failed = service.sync_products(force=force, category_id=category_id)

            task_manager.update_task(task_id, result={'synced': synced, 'total': total, 'failed': failed})
            if failed:
                # 有产品同步失败（如令牌失效）：标记为失败并保留失败原因，避免被"完成"冲掉
                task_manager.complete_task(
                    task_id, success=False,
                    message=f"库存同步未全部成功：成功 {synced} 个，失败 {failed} 个（共 {total} 个）")
            else:
                task_manager.complete_task(task_id, success=True,
                                           message=f"库存同步完成，成功 {synced} 个，失败 0 个")
        except Exception as e:
            task_manager.complete_task(task_id, success=False, message=f"库存同步失败: {str(e)}")
            task_manager.add_log(task_id, f"错误: {str(e)}")
            if log_callback:
                log_callback('error', f"错误: {str(e)}")
        finally:
            task_manager.sync_services.pop(task_id, None)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    return task_id


def run_seller_sync_task(seller_id, sync_products=True, sync_inventory=True):
    """在后台线程中执行单卖家同步（复用「指定卖家同步产品 / 同步库存」原子能力）

    发起前同步预占该卖家的原子能力：被占用时不创建任务、不排队，直接返回占用信息。

    Args:
        seller_id: 卖家ID（产品同步时可为 sellers 表中不存在的ID）
        sync_products: 是否执行产品同步（抓取卖家产品详情）
        sync_inventory: 是否执行库存同步（刷新产品库存趋势）
    Returns:
        (task_id, None): 任务已启动
        (None, holder): 该卖家已有原子能力在执行，本次请求被忽略
    """
    import sys
    import os
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    if SCRIPT_DIR not in sys.path:
        sys.path.insert(0, SCRIPT_DIR)

    from services.atomic_sync import (
        CAPABILITY_INVENTORY,
        CAPABILITY_PRODUCTS,
        atomic_sync_registry,
    )
    from services.seller_sync_service import SellerSyncService

    capability = CAPABILITY_PRODUCTS if sync_products else CAPABILITY_INVENTORY
    token, holder = atomic_sync_registry.reserve(seller_id, capability)
    if holder:
        return None, holder

    try:
        task_id = task_manager.create_task("seller_sync", [seller_id])
        # 记录同步类型（products / inventory），前端任务状态弹窗按页签分别展示
        task_manager.update_task(task_id, sync_mode=capability)
    except Exception:
        atomic_sync_registry.release(seller_id, capability, token=token)
        raise

    def progress_callback(_seller_id, status, message, progress=None):
        task_manager.add_log(task_id, message)
        task_manager.update_task(task_id, current_category=str(_seller_id), message=message)
        if progress is not None:
            task_manager.update_task(task_id, progress=int(progress * 100))

    def worker():
        try:
            service = SellerSyncService()
            service.set_progress_callback(progress_callback)
            task_manager.sync_services[task_id] = service

            result = service.sync_seller(
                seller_id, sync_products=sync_products, sync_inventory=sync_inventory,
                token=token,
            )

            task_manager.update_task(task_id, result=result)
            task_manager.complete_task(task_id, success=True, message=result['message'])
        except Exception as e:
            task_manager.complete_task(task_id, success=False, message=f"卖家 {seller_id} 同步失败: {str(e)}")
            task_manager.add_log(task_id, f"错误: {str(e)}")
        finally:
            # 兜底释放本次发起预占的名额（token 匹配才释放，不会影响其它发起方）
            atomic_sync_registry.release(seller_id, token=token)
            task_manager.sync_services.pop(task_id, None)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    return task_id, None


def stop_task(task_id):
    """停止指定任务"""
    service = task_manager.sync_services.get(task_id)
    if service and hasattr(service, 'stop'):
        service.stop()
        return True
    return False
