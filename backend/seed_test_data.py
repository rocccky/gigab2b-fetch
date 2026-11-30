#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""构造测试数据，用于验证日期多选和分类多选功能"""

import os
import sqlite3

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "database", "gigab2b_products.db")
DB_PATH = os.path.abspath(DB_PATH)
print(f"数据库路径: {DB_PATH}")

def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('''
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id TEXT,
                data_date TEXT,
                product_name TEXT,
                sku TEXT,
                brand_name TEXT,
                category_id INTEGER,
                category_name TEXT,
                min_price REAL,
                max_price REAL,
                stock_quantity INTEGER,
                seller_name TEXT,
                seller_score REAL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        conn.execute('''
            CREATE TABLE IF NOT EXISTS extraction_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER,
                data_date TEXT,
                status TEXT,
                product_count INTEGER,
                start_time TEXT,
                end_time TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        conn.commit()

def seed_data():
    dates = ["2025-06-01", "2025-06-02", "2025-06-03"]
    categories = [
        (1, "手机数码"),
        (2, "家用电器"),
        (3, "办公用品"),
    ]

    # 为每个分类每个日期生成 5 个产品
    rows = []
    task_logs = []
    import random
    random.seed(42)

    product_counter = 1000
    for cat_id, cat_name in categories:
        for date in dates:
            task_logs.append((cat_id, date, "completed", 5, f"{date} 08:00:00", f"{date} 08:05:00"))
            for i in range(5):
                product_counter += 1
                pid = f"P{product_counter}"
                stock = random.randint(10, 500)
                # 让同一产品在不同日期库存不同，测试动销
                if i == 0:
                    # 第一个产品跨3个日期，库存递减
                    stock_map = {dates[0]: 300, dates[1]: 200, dates[2]: 150}
                    stock = stock_map.get(date, stock)
                elif i == 1:
                    # 第二个产品跨3个日期，库存递增
                    stock_map = {dates[0]: 50, dates[1]: 120, dates[2]: 300}
                    stock = stock_map.get(date, stock)
                elif i == 2:
                    # 第三个产品只在两个日期出现
                    if date == dates[2]:
                        continue
                    stock = random.randint(20, 100)

                rows.append((
                    pid, date, f"{cat_name}产品{i+1}", f"SKU-{pid}", f"品牌{cat_id}",
                    cat_id, cat_name, round(random.uniform(10, 1000), 2),
                    round(random.uniform(10, 1000), 2), stock,
                    f"卖家{random.randint(1,5)}", round(random.uniform(3.5, 5.0), 1)
                ))

    with sqlite3.connect(DB_PATH) as conn:
        # 先清空旧测试数据（只清空这3个日期的）
        conn.execute("DELETE FROM products WHERE data_date IN ('2025-06-01','2025-06-02','2025-06-03')")
        conn.execute("DELETE FROM extraction_logs WHERE data_date IN ('2025-06-01','2025-06-02','2025-06-03')")

        conn.executemany('''
            INSERT INTO products
            (product_id, data_date, product_name, sku, brand_name, category_id, category_name,
             min_price, max_price, stock_quantity, seller_name, seller_score)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        ''', rows)

        conn.executemany('''
            INSERT INTO extraction_logs
            (category_id, data_date, status, product_count, start_time, end_time)
            VALUES (?,?,?,?,?,?)
        ''', task_logs)

        conn.commit()

        # 统计
        cur = conn.execute("SELECT data_date, category_name, COUNT(*) FROM products GROUP BY data_date, category_name")
        print("\n插入的数据统计:")
        for row in cur.fetchall():
            print(f"  日期 {row[0]} | {row[1]}: {row[2]} 条")

        cur = conn.execute("SELECT COUNT(DISTINCT product_id) FROM products")
        total_products = cur.fetchone()[0]
        print(f"\n总产品数: {total_products}")

if __name__ == "__main__":
    init_db()
    seed_data()
    print("\n测试数据构造完成！")
