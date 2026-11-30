import sys
sys.path.insert(0, '.')
from database import DatabaseManager
db = DatabaseManager()
seller_id = 102575
with db.get_connection() as conn:
    print("=== products 表中卖家 102575 的产品 ===")
    rows = conn.execute('SELECT product_id, product_name, sku FROM products WHERE seller_id = ?', (seller_id,)).fetchall()
    for r in rows:
        print(f"  {r['product_id']} | {r['product_name']} | sku={r['sku']}")
    print(f"products 表数量: {len(rows)}")

    print("\n=== seller_products 表中卖家 102575 的产品 ===")
    rows = conn.execute('SELECT product_id, category_id FROM seller_products WHERE seller_id = ?', (seller_id,)).fetchall()
    for r in rows:
        print(f"  {r['product_id']} | category={r['category_id']}")
    print(f"seller_products 表数量: {len(rows)}")

    print("\n=== seller_sync_tracking 中卖家 102575 ===")
    rows = conn.execute('SELECT id, seller_id, category_id, status, product_count, started_at, completed_at FROM seller_sync_tracking WHERE seller_id = ?', (seller_id,)).fetchall()
    for r in rows:
        print(f"  id={r['id']} cat={r['category_id']} status={r['status']} count={r['product_count']}")
    print(f"tracking 表数量: {len(rows)}")

    print("\n=== 102575 的卖家抓取/产品抓取日志 ===")
    rows = conn.execute("""
        SELECT id, task_type, category_id, status, product_count, start_time, end_time
        FROM extraction_logs
        WHERE task_type IN ('seller_fetch','product_fetch')
        ORDER BY id DESC LIMIT 10
    """).fetchall()
    for r in rows:
        print(f"  id={r['id']} {r['task_type']} cat={r['category_id']} status={r['status']} count={r['product_count']}")
