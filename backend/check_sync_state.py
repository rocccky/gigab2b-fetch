"""检查同步状态"""
from database import DatabaseManager
import sqlite3
db = DatabaseManager()
conn = sqlite3.connect(db.db_path)

print("=== seller_sync_tracking 当前状态 ===")
rows = conn.execute("SELECT seller_id, category_id, status, product_count FROM seller_sync_tracking ORDER BY id").fetchall()
print(f"总记录数: {len(rows)}")
statuses = {}
for row in rows:
    s = row[2]
    statuses[s] = statuses.get(s, 0) + 1
    print(f"  seller_id={row[0]}, category_id={row[1]}, status={row[2]}, count={row[3]}")
print(f"状态分布: {statuses}")

print(f"\nseller_products 记录数: {conn.execute('SELECT COUNT(*) FROM seller_products').fetchone()[0]}")

print(f"\nsellers 记录数: {conn.execute('SELECT COUNT(*) FROM sellers').fetchone()[0]}")

print(f"\nextraction_logs:")
rows = conn.execute("SELECT * FROM extraction_logs ORDER BY id DESC LIMIT 5").fetchall()
for row in rows:
    start = row[5][:19] if row[5] else "N/A"
    end = row[6][:19] if row[6] else "N/A"
    print(f"  id={row[0]}, task_type={row[8]}, status={row[3]}, count={row[4]}, start={start}, end={end}")

conn.close()
print("\n=== 检查完成 ===")
