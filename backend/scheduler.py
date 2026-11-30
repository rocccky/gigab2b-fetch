"""定时任务调度模块

基于 APScheduler 实现三个独立定时任务（卖家抓取 / 产品抓取 / 库存同步）：
- 每个任务独立配置（启用、执行时间 HH:MM、同步分类），持久化于 schedule_configs 表
- 每次触发写入 schedule_logs 执行日志：status（running/success/failed/skipped）、
  耗时、message（对 detail_logs 的统计摘要）与 detail_logs（执行过程逐条细节日志）
- 与手动任务互斥：同类型已有运行中任务时本次触发跳过并记录
  （产品抓取除外：照常执行，正在被其它任务抓取的卖家由原子能力忽略并继续下一个卖家）
"""

import json
import threading
import time
from collections import Counter
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from database import DatabaseManager
from config import SCHEDULE_TASK_TYPES, SCHEDULE_TASK_NAMES, SCHEDULE_DEFAULT


class ScheduleManager:
    """定时任务管理器（单例）"""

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
        self.db = DatabaseManager()
        self.scheduler = BackgroundScheduler(timezone='Asia/Shanghai')
        self._jobs = {}

    # ========== 配置读写 ==========

    def get_configs(self):
        """读取全部定时任务配置（未配置项返回默认值）"""
        with self.db.get_connection() as conn:
            rows = conn.execute('SELECT * FROM schedule_configs').fetchall()
        config_map = {r['task_type']: dict(r) for r in rows}
        result = []
        for t in SCHEDULE_TASK_TYPES:
            cfg = config_map.get(t)
            if cfg:
                try:
                    category_ids = json.loads(cfg['category_ids'] or '[]')
                except (ValueError, TypeError):
                    category_ids = []
                result.append({
                    'task_type': t,
                    'name': SCHEDULE_TASK_NAMES.get(t, t),
                    'enabled': bool(cfg['enabled']),
                    'schedule_type': cfg.get('schedule_type') or 'daily',
                    'run_time': cfg['run_time'] or '02:00',
                    'interval_hours': cfg.get('interval_hours') or 24,
                    'category_ids': [int(c) for c in category_ids],
                })
            else:
                d = SCHEDULE_DEFAULT.get(t, {})
                result.append({
                    'task_type': t,
                    'name': SCHEDULE_TASK_NAMES.get(t, t),
                    'enabled': bool(d.get('enabled', False)),
                    'schedule_type': d.get('schedule_type', 'daily'),
                    'run_time': d.get('run_time', '02:00'),
                    'interval_hours': d.get('interval_hours', 24),
                    'category_ids': list(d.get('category_ids', [])),
                })
        return result

    def save_configs(self, configs):
        """保存定时配置并重载调度（配置保存即时生效）"""
        with self.db.get_connection() as conn:
            for cfg in configs or []:
                t = cfg.get('task_type')
                if t not in SCHEDULE_TASK_TYPES:
                    continue
                try:
                    cat_ids = [int(c) for c in (cfg.get('category_ids') or [])]
                except (ValueError, TypeError):
                    cat_ids = []
                schedule_type = cfg.get('schedule_type') if cfg.get('schedule_type') in ('daily', 'interval') else 'daily'
                try:
                    interval_hours = max(1, min(168, int(cfg.get('interval_hours') or 24)))
                except (ValueError, TypeError):
                    interval_hours = 24
                conn.execute('''
                    INSERT INTO schedule_configs (task_type, enabled, schedule_type, run_time, interval_hours, category_ids, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(task_type) DO UPDATE SET
                        enabled = excluded.enabled,
                        schedule_type = excluded.schedule_type,
                        run_time = excluded.run_time,
                        interval_hours = excluded.interval_hours,
                        category_ids = excluded.category_ids,
                        updated_at = excluded.updated_at
                ''', (
                    t,
                    1 if cfg.get('enabled') else 0,
                    schedule_type,
                    cfg.get('run_time') or '02:00',
                    interval_hours,
                    json.dumps(cat_ids),
                    datetime.now().isoformat(),
                ))
            conn.commit()
        self.reload_jobs()
        return self.get_configs()

    # ========== 调度管理 ==========

    def reload_jobs(self):
        """按数据库配置重建定时任务（保存配置后调用）"""
        for job in list(self._jobs.values()):
            try:
                job.remove()
            except Exception:
                pass
        self._jobs.clear()

        for cfg in self.get_configs():
            if not cfg['enabled']:
                continue
            try:
                if cfg['schedule_type'] == 'interval':
                    # 间隔执行：每 N 小时触发一次
                    trigger = IntervalTrigger(hours=max(1, int(cfg['interval_hours'] or 24)), timezone='Asia/Shanghai')
                else:
                    # 每天固定时间执行
                    hour, minute = map(int, str(cfg['run_time']).split(':'))
                    trigger = CronTrigger(hour=hour, minute=minute, timezone='Asia/Shanghai')
            except (ValueError, TypeError):
                hour, minute = 2, 0
                trigger = CronTrigger(hour=hour, minute=minute, timezone='Asia/Shanghai')
            try:
                job = self.scheduler.add_job(
                    self._run_scheduled,
                    trigger,
                    args=[cfg['task_type']],
                    id=f'schedule_{cfg["task_type"]}',
                    replace_existing=True,
                    max_instances=1,
                    coalesce=True,
                )
                self._jobs[cfg['task_type']] = job
            except Exception as e:
                print(f"[scheduler] 注册任务 {cfg['task_type']} 失败: {e}")

    def start(self):
        """启动调度器（幂等）"""
        if self.scheduler.running:
            return
        self.reload_jobs()
        self.scheduler.start()
        enabled = [t for t, j in self._jobs.items()]
        print(f"[scheduler] 定时任务已启动，当前启用: {enabled or '无'}")

    # ========== 执行 ==========

    def _run_scheduled(self, task_type):
        """定时任务触发入口（APScheduler job）"""
        from tasks import task_manager
        # 互斥检查：同类型已有运行中任务则跳过
        # 产品抓取例外：不整单跳过，照常按分类执行；正在被其它任务抓取的卖家由
        # 卖家级原子能力返回 ignored，本次忽略该卖家并继续抓取同分类下的其他卖家。
        # 定时任务自身不会重入（APScheduler max_instances=1），无需整单互斥。
        if task_type != 'product_fetch':
            latest = task_manager.get_latest_task(task_type)
            if latest and latest['status'] == 'running':
                self._write_skipped(task_type, '已有同类型任务运行中，本次触发跳过')
                return

        cfg = next((c for c in self.get_configs() if c['task_type'] == task_type), None)
        if not cfg:
            return
        category_ids = cfg.get('category_ids') or []

        log_id = self._create_log(task_type, category_ids)
        detail = []  # [(timestamp, status, message)]
        start = time.time()
        status, message = 'failed', '执行失败'
        try:
            result = self._dispatch(task_type, category_ids, detail)
            message = self._summarize(task_type, detail, result)
            status = 'success'
        except Exception as e:
            message = f"执行失败: {str(e)}"
            detail.append((datetime.now().strftime('%H:%M:%S'), 'error', f"错误: {str(e)}"))
        finally:
            duration_ms = int((time.time() - start) * 1000)
            self._finish_log(log_id, status, message, duration_ms, detail)

    def _dispatch(self, task_type, category_ids, detail):
        """启动对应阶段任务并等待完成，返回服务层结果

        返回:
            seller_fetch: {'total_sellers': int}
            product_fetch: {'total_products': int, 'distinct_products': int}
            inventory_sync: {'synced': int, 'total': int}
        """
        from tasks import run_seller_fetch_task, run_product_fetch_task, run_inventory_sync_task

        def log_cb(status, message):
            detail.append((datetime.now().strftime('%H:%M:%S'), status, message))

        task_ids = []
        if task_type == 'seller_fetch':
            task_ids.append(run_seller_fetch_task(category_ids or None, log_callback=log_cb))
        elif task_type == 'product_fetch':
            task_ids.append(run_product_fetch_task(category_ids or None, log_callback=log_cb,
                                                   source='scheduler'))
        elif task_type == 'inventory_sync':
            # 库存同步一次仅支持单分类，指定了多个分类时逐个同步；未指定则同步全部分类
            if category_ids:
                for cid in category_ids:
                    task_ids.append(run_inventory_sync_task(category_id=cid, log_callback=log_cb,
                                                           source='scheduler'))
            else:
                task_ids.append(run_inventory_sync_task(category_id=None, log_callback=log_cb,
                                                        source='scheduler'))

        return self._collect_results(task_ids)

    def _collect_results(self, task_ids, poll_interval=2.0, timeout=24 * 3600):
        """轮询等待所有任务完成并收集 result"""
        from tasks import task_manager
        start = time.time()
        while time.time() - start < timeout:
            if all(
                (t := task_manager.get_task(tid)) is not None and t['status'] != 'running'
                for tid in task_ids
            ):
                break
            time.sleep(poll_interval)

        # 合并各任务结果（seller_fetch 多个分类各返回一份则累加）
        merged = {}
        for tid in task_ids:
            t = task_manager.get_task(tid)
            if not t:
                continue
            res = t.get('result') or {}
            for k, v in res.items():
                merged[k] = merged.get(k, 0) + v
        return merged

    # ========== message 统计（对 detail_logs 的聚合摘要） ==========

    @staticmethod
    def _summarize(task_type, detail, result):
        counts = Counter(s for _, s, _ in detail)
        if task_type == 'seller_fetch':
            total = result.get('total_sellers', 0)
            cat_done = counts.get('category_done', 0)
            err = counts.get('error', 0)
            return f"搜索 {cat_done} 个分类，共 {total} 个卖家" + (f"，失败 {err}" if err else "")
        if task_type == 'product_fetch':
            completed = counts.get('completed', 0)
            skipped = counts.get('skip', 0)
            failed = counts.get('failed', 0)
            total = result.get('total_products', 0)
            msg = f"处理卖家 {completed + skipped + failed}：完成 {completed} · 跳过 {skipped} · 失败 {failed}"
            msg += f"，产品写库 {total} 个"
            return msg
        if task_type == 'inventory_sync':
            synced = result.get('synced', 0)
            total = result.get('total', 0)
            return f"同步产品 {total}：成功 {synced} · 失败 {total - synced}"
        return f"完成（{len(detail)} 条日志）"

    # ========== schedule_logs 写入 ==========

    def _create_log(self, task_type, category_ids):
        """创建 running 状态的执行记录，返回 log_id"""
        with self.db.get_connection() as conn:
            cur = conn.execute('''
                INSERT INTO schedule_logs (task_type, trigger_time, status, category_ids)
                VALUES (?, ?, 'running', ?)
            ''', (task_type, datetime.now().isoformat(), json.dumps(category_ids)))
            conn.commit()
            return cur.lastrowid

    def _finish_log(self, log_id, status, message, duration_ms, detail):
        """更新执行记录为最终状态，写入统计摘要与细节日志"""
        with self.db.get_connection() as conn:
            conn.execute('''
                UPDATE schedule_logs
                SET status = ?, message = ?, duration_ms = ?, detail_logs = ?
                WHERE id = ?
            ''', (status, message, duration_ms, json.dumps(detail, ensure_ascii=False), log_id))
            conn.commit()

    def _write_skipped(self, task_type, message):
        """写入 skipped 记录（互斥跳过，无细节日志）"""
        with self.db.get_connection() as conn:
            conn.execute('''
                INSERT INTO schedule_logs (task_type, trigger_time, status, message, duration_ms)
                VALUES (?, ?, 'skipped', ?, 0)
            ''', (task_type, datetime.now().isoformat(), message))
            conn.commit()


# 全局实例
schedule_manager = ScheduleManager()
