"""数据库管理器 + 建表逻辑"""

import os
import sqlite3
from config import DB_PATH, ensure_dir, DATABASE_DIR, CATEGORY_IDS, CATEGORY_NAME_MAP, DEFAULT_COUNTRY_ID


class DatabaseManager:
    def __init__(self, db_path=None):
        if db_path is None:
            ensure_dir(DATABASE_DIR)
            db_path = DB_PATH
        self.db_path = db_path
        self._init_database()

    def get_connection(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_database(self):
        with sqlite3.connect(self.db_path) as conn:
            # ==================== products 表重构：检查旧表结构，不符合则重建 ====================
            existing_cols = conn.execute("PRAGMA table_info(products)").fetchall()
            if existing_cols:
                col_names = [c[1] for c in existing_cols]
                # 旧表有 data_date 字段，需要重建
                if 'data_date' in col_names:
                    conn.execute("ALTER TABLE products RENAME TO products_old_backup")
                    print("[DB] 旧 products 表已备份为 products_old_backup，正在创建新表...")

            # ==================== products 表（重构：product_id 做主键，去掉 data_date，新增库存同步字段） ====================
            conn.execute('''
                CREATE TABLE IF NOT EXISTS products (
                    product_id         INTEGER PRIMARY KEY,
                    product_name       TEXT,
                    sku                TEXT,
                    brand_name         TEXT,
                    main_image_url     TEXT,
                    is_available       INTEGER DEFAULT 1,
                    price_min          REAL,
                    price_max          REAL,
                    qty_str            TEXT,
                    discount_tip       TEXT,
                    tags               TEXT,
                    category_ids       TEXT,
                    category_names     TEXT,
                    is_favorite        INTEGER DEFAULT 0,
                    seller_id          INTEGER,
                    store_name         TEXT,
                    store_code         TEXT,
                    inventory_sync_time TEXT,
                    first_fetched_at   TEXT,
                    last_fetched_at    TEXT,
                    stock_change_3d    INTEGER,
                    stock_change_7d    INTEGER,
                    stock_change_14d   INTEGER,
                    stock_change_30d   INTEGER,
                    remark             TEXT,
                    remark_time        TEXT,
                    created_at         TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at         TEXT DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            # 兼容：删除已废弃的 raw_data 列（原始详情 JSON，纯备份存储，无业务用途）
            try:
                conn.execute("ALTER TABLE products DROP COLUMN raw_data")
            except sqlite3.OperationalError:
                pass  # 列不存在则忽略

            # 兼容迁移：category_id/category_name 单值列 → category_ids/category_names（JSON 数组，支持一个产品多个分类）
            existing_cols = conn.execute("PRAGMA table_info(products)").fetchall()
            col_names = [c[1] for c in existing_cols]
            if 'category_id' in col_names:
                # 确保新列存在（可能因上次迁移中断已添加但未回填）
                if 'category_ids' not in col_names:
                    conn.execute("ALTER TABLE products ADD COLUMN category_ids TEXT")
                if 'category_names' not in col_names:
                    conn.execute("ALTER TABLE products ADD COLUMN category_names TEXT")
                # 回填数据（仅填充为空的，不覆盖已有的合并值）
                conn.execute('''
                    UPDATE products SET
                        category_ids = CASE WHEN category_id IS NOT NULL AND category_ids IS NULL
                            THEN json_array(category_id) ELSE category_ids END,
                        category_names = CASE WHEN category_name IS NOT NULL AND category_names IS NULL
                            THEN json_array(category_name) ELSE category_names END
                ''')
                conn.commit()  # 提交回填，使后续 DDL 不处于活动事务中
                # 先删除引用 category_id 的旧索引，否则 DROP COLUMN 会失败
                conn.execute("DROP INDEX IF EXISTS idx_products_category")
                conn.execute("ALTER TABLE products DROP COLUMN category_id")
                conn.execute("ALTER TABLE products DROP COLUMN category_name")
                print("[DB] products.category_id/category_name 已迁移为 category_ids/category_names")

            # 兼容：为已有 products 表补充库存同步字段（须在建索引前执行）
            for col, coltype in (
                ("inventory_sync_time", "TEXT"),
                ("first_fetched_at", "TEXT"),
                ("last_fetched_at", "TEXT"),
                ("stock_change_3d", "INTEGER"),
                ("stock_change_7d", "INTEGER"),
                ("stock_change_14d", "INTEGER"),
                ("stock_change_30d", "INTEGER"),
                ("remark", "TEXT"),
                ("remark_time", "TEXT"),
            ):
                try:
                    conn.execute(f"ALTER TABLE products ADD COLUMN {col} {coltype}")
                except sqlite3.OperationalError:
                    pass

            conn.execute('CREATE INDEX IF NOT EXISTS idx_products_sku ON products(sku)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_products_seller ON products(seller_id)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_products_inventory_sync ON products(inventory_sync_time)')

            # ==================== product_inventory 表已废弃（库存数据由 products 表直接保存），删除 ====================
            conn.execute('DROP TABLE IF EXISTS product_inventory')

            # ==================== sellers 表（新增：卖家详细信息） ====================
            conn.execute('''
                CREATE TABLE IF NOT EXISTS sellers (
                    seller_id      INTEGER PRIMARY KEY,
                    store_name     TEXT,
                    store_code     TEXT,
                    store_logo     TEXT,
                    seller_score   TEXT,
                    percentile_rank TEXT,
                    return_rate    TEXT,
                    response_rate  TEXT,
                    onsite_bo_rate TEXT,
                    is_giga_onsite TEXT,
                    is_new_seller  INTEGER DEFAULT 0,
                    country_id     INTEGER,
                    created_at     TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at     TEXT DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            # ==================== seller_products 表（新增：卖家-产品关联） ====================
            conn.execute('''
                CREATE TABLE IF NOT EXISTS seller_products (
                    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
                    seller_id                INTEGER NOT NULL,
                    product_id               INTEGER NOT NULL,
                    sku                      TEXT,
                    category_id              INTEGER,
                    created_at               TEXT DEFAULT CURRENT_TIMESTAMP,
                    product_last_sync_time   TEXT,
                    inventory_last_sync_time TEXT,
                    UNIQUE(seller_id, product_id)
                )
            ''')
            # 兼容添加 category_id 字段
            try:
                conn.execute("ALTER TABLE seller_products ADD COLUMN category_id INTEGER")
            except sqlite3.OperationalError:
                pass
            conn.execute('CREATE INDEX IF NOT EXISTS idx_sp_product ON seller_products(product_id)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_sp_seller ON seller_products(seller_id)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_sp_inventory_sync ON seller_products(inventory_last_sync_time)')

            # ==================== seller_sync_tracking 表（新增：断点续传） ====================
            conn.execute('''
                CREATE TABLE IF NOT EXISTS seller_sync_tracking (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    seller_id     INTEGER NOT NULL,
                    category_id   INTEGER NOT NULL,
                    status        TEXT NOT NULL DEFAULT 'pending',
                    product_count INTEGER DEFAULT 0,
                    started_at    TEXT,
                    completed_at  TEXT,
                    created_at    TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at    TEXT DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_sst_status ON seller_sync_tracking(status)')
            # 兼容迁移：旧库移除已废弃的 batch_no 字段及索引
            try:
                conn.execute('DROP INDEX IF EXISTS idx_sst_batch')
                conn.execute('ALTER TABLE seller_sync_tracking DROP COLUMN batch_no')
            except sqlite3.OperationalError:
                pass
            # 唯一约束：同一 (seller_id, category_id) 只保留一条记录（卖家抓取 UPSERT 依赖此约束）
            # 先清理历史重复数据（保留每组最新一条），再重建为唯一索引
            conn.execute('''
                DELETE FROM seller_sync_tracking
                WHERE id NOT IN (SELECT MAX(id) FROM seller_sync_tracking GROUP BY seller_id, category_id)
            ''')
            try:
                conn.execute('DROP INDEX IF EXISTS idx_sst_seller_category')
                conn.execute('CREATE UNIQUE INDEX IF NOT EXISTS idx_sst_seller_category ON seller_sync_tracking(seller_id, category_id)')
            except sqlite3.OperationalError:
                pass

            # ==================== categories 表（不变） ====================
            conn.execute('''
                CREATE TABLE IF NOT EXISTS categories (
                    category_id INTEGER PRIMARY KEY,
                    parent_id INTEGER,
                    category_name TEXT,
                    country_id INTEGER,
                    level INTEGER,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            # ==================== 一级分类预制数据 ====================
            # INSERT OR IGNORE：仅在记录不存在时插入，不覆盖已抓取的分类树数据
            for cat_id in CATEGORY_IDS:
                conn.execute('''
                    INSERT OR IGNORE INTO categories (category_id, parent_id, category_name, country_id, level)
                    VALUES (?, 0, ?, ?, 1)
                ''', (cat_id, CATEGORY_NAME_MAP.get(cat_id, str(cat_id)), DEFAULT_COUNTRY_ID))

            # ==================== extraction_logs 表（增加 task_type 字段） ====================
            conn.execute('''
                CREATE TABLE IF NOT EXISTS extraction_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category_id INTEGER,
                    data_date TEXT,
                    status TEXT,
                    product_count INTEGER,
                    start_time TEXT,
                    end_time TEXT,
                    task_type TEXT DEFAULT 'extraction',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            # 兼容添加 task_type 字段
            try:
                conn.execute("ALTER TABLE extraction_logs ADD COLUMN task_type TEXT DEFAULT 'extraction'")
            except sqlite3.OperationalError:
                pass
            conn.execute('CREATE INDEX IF NOT EXISTS idx_extraction_logs_date ON extraction_logs(data_date)')

            # ==================== task_type 迁移：product_sync → inventory_sync（库存同步语义统一） ====================
            migrated = conn.execute(
                "UPDATE extraction_logs SET task_type = 'inventory_sync' WHERE task_type = 'product_sync'"
            ).rowcount
            if migrated:
                print(f"[DB] extraction_logs 已有 {migrated} 条 product_sync 记录迁移为 inventory_sync")

            # ==================== schedule_configs 表（定时任务配置） ====================
            conn.execute('''
                CREATE TABLE IF NOT EXISTS schedule_configs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_type TEXT NOT NULL UNIQUE,
                    enabled INTEGER DEFAULT 0,
                    schedule_type TEXT DEFAULT 'daily',
                    run_time TEXT DEFAULT '02:00',
                    interval_hours INTEGER DEFAULT 24,
                    category_ids TEXT DEFAULT '[]',
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            # 兼容旧表结构：补充周期相关字段
            sched_cols = {r[1] for r in conn.execute('PRAGMA table_info(schedule_configs)').fetchall()}
            if 'schedule_type' not in sched_cols:
                conn.execute("ALTER TABLE schedule_configs ADD COLUMN schedule_type TEXT DEFAULT 'daily'")
            if 'interval_hours' not in sched_cols:
                conn.execute("ALTER TABLE schedule_configs ADD COLUMN interval_hours INTEGER DEFAULT 24")

            # ==================== schedule_logs 表（定时任务执行日志，含细节） ====================
            conn.execute('''
                CREATE TABLE IF NOT EXISTS schedule_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_type TEXT NOT NULL,
                    trigger_time TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'running',
                    task_id TEXT,
                    category_ids TEXT,
                    duration_ms INTEGER,
                    message TEXT,
                    detail_logs TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_schedule_logs_time ON schedule_logs(trigger_time DESC)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_schedule_logs_type ON schedule_logs(task_type)')

            # ==================== export_history 表（不变） ====================
            conn.execute('''
                CREATE TABLE IF NOT EXISTS export_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    data_date TEXT NOT NULL,
                    category_id INTEGER,
                    category_name TEXT,
                    filename TEXT,
                    file_path TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_export_history_date ON export_history(data_date)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_export_history_cat ON export_history(category_id)')

            conn.commit()
