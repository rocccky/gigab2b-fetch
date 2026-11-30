"""业务表数据清除工具

清除除 categories 外的所有业务表数据（products / sellers / seller_products /
seller_sync_tracking / extraction_logs / export_history），保留表结构。

安全机制：
- 清除前自动备份到 <表名>_backup（旧的同名备份会被覆盖）
- 可加 --drop-backup 参数在清除后同时删除备份表
- VACUUM 收缩数据库文件

用法：
    python clear_business_data.py              # 备份并清空
    python clear_business_data.py --drop-backup # 清空后同时删除备份表
"""

import os
import sys
import sqlite3
import argparse

# 确保能导入上级模块
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(SCRIPT_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from config import DB_PATH

# 需要清空的业务表（categories 表保留）
BUSINESS_TABLES = [
    "products",
    "sellers",
    "seller_products",
    "seller_sync_tracking",
    "extraction_logs",
    "export_history",
]


def main():
    parser = argparse.ArgumentParser(description="清除业务表数据（保留 categories 表）")
    parser.add_argument("--drop-backup", action="store_true",
                        help="清除后同时删除备份表")
    args = parser.parse_args()

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = OFF")  # 避免外键约束影响删除顺序

    try:
        existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}

        for table in BUSINESS_TABLES:
            if table not in existing:
                print(f"[跳过] 表 {table} 不存在")
                continue

            before = conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]

            # 备份到 <表名>_backup（旧备份先删除再重建）
            backup = f"{table}_backup"
            conn.execute(f'DROP TABLE IF EXISTS "{backup}"')
            if before > 0:
                conn.execute(f'CREATE TABLE "{backup}" AS SELECT * FROM "{table}"')
                backed = conn.execute(f'SELECT COUNT(*) FROM "{backup}"').fetchone()[0]
            else:
                backed = 0

            # 清空原表
            conn.execute(f'DELETE FROM "{table}"')
            conn.commit()

            action = f"备份并清空 (备份 {backed} 条)" if backed > 0 else "已清空 (无数据)"
            print(f"{table}: {before} 条 -> {action}")

        if args.drop_backup:
            for table in BUSINESS_TABLES:
                conn.execute(f'DROP TABLE IF EXISTS "{table}_backup"')
            print("备份表已删除")

        conn.execute("VACUUM")
        print("VACUUM 完成")
    finally:
        conn.close()

    print("清除完成")


if __name__ == "__main__":
    main()
