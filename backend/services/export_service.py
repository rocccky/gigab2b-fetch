"""导出服务"""

import os
import re
import sys
import json
from datetime import datetime
from openpyxl import Workbook

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(SCRIPT_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from config import PRODUCTS_DIR, ensure_dir, CATEGORY_NAME_MAP
from database import DatabaseManager


# openpyxl 不允许单元格文本包含 ASCII 控制字符（\x00-\x08、\x0b、\x0c、\x0e-\x1f）。
# 平台返回的数据可能夹带这类不可见字符，写入单元格时会抛出 IllegalCharacterError
# （"... cannot be used in worksheets."），因此在写入前统一清洗。
_ILLEGAL_CHARACTERS_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')


def _clean(value):
    """清洗单元格值中的非法控制字符；非字符串原样返回"""
    if isinstance(value, str):
        return _ILLEGAL_CHARACTERS_RE.sub('', value)
    return value


def _append(ws, values):
    """写入一行，同时清洗各单元格值中的非法控制字符"""
    ws.append([_clean(v) for v in values])


def _fmt_range(start, end):
    """格式化日期范围为 '开始 ~ 结束' 文本，两端可缺省"""
    if start and end:
        return f"{start} ~ {end}"
    if start:
        return f"{start} 起"
    if end:
        return f"截至 {end}"
    return "不限"


class ExportService:
    def __init__(self, db_manager=None):
        self.db = db_manager or DatabaseManager()

    def export_products(self, filters, sort_field='', sort_order='desc', limit=None):
        """按查询条件导出产品数据到 Excel

        limit 为导出数量上限（None 表示全部），按列表排序取前 limit 条。
        Returns:
            (filepath, exported_count)
        """
        from models.product import ProductModel
        product_model = ProductModel(self.db)

        products, matched_total = product_model.get_products(
            filters, page=1, page_size=limit or 999999,
            sort_field=sort_field, sort_order=sort_order
        )
        total = len(products)
        if total == 0:
            return None, 0

        ensure_dir(PRODUCTS_DIR)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"产品数据导出_{timestamp}.xlsx"
        filepath = os.path.join(PRODUCTS_DIR, filename)

        wb = Workbook()
        ws = wb.active
        ws.title = "产品数据"

        headers = [
            "产品编号", "产品名称", "SKU", "是否已收藏",
            "最低价格", "最高价格", "库存数量", "分类ID", "分类名称",
            "折扣信息", "标签",
            "卖家名称", "卖家评分", "评分排名", "退货率", "响应率",
            "站内买断率", "Giga直采"
        ]
        _append(ws, headers)

        def _join_names(val):
            """分类名称数组 → 顿号连接的字符串"""
            if isinstance(val, list):
                return "、".join(str(x) for x in val)
            return val or ""

        def _join_ids(val):
            if isinstance(val, list):
                return ",".join(str(x) for x in val)
            return val or ""

        for p in products:
            _append(ws, [
                p.get("product_id", ""),
                p.get("product_name", ""),
                p.get("sku", ""),
                "是" if p.get("is_favorite") else "否",
                p.get("price_min", ""),
                p.get("price_max", ""),
                p.get("stock_quantity", ""),
                _join_ids(p.get("category_ids")),
                _join_names(p.get("category_names")),
                p.get("discount_tip", ""),
                p.get("tags", ""),
                p.get("seller_name", ""),
                p.get("seller_score", ""),
                p.get("percentile_rank", ""),
                p.get("return_rate", ""),
                p.get("response_rate", ""),
                p.get("onsite_bo_rate", ""),
                p.get("is_giga_onsite", ""),
            ])

        # 查询条件页签
        ws_cond = wb.create_sheet(title="查询条件")
        _append(ws_cond, ["查询项", "值"])
        _append(ws_cond, ["导出时间", datetime.now().strftime("%Y-%m-%d %H:%M:%S")])
        _append(ws_cond, ["数据条数", str(total)])
        if limit:
            _append(ws_cond, ["导出上限", f"前 {limit} 条"])
            _append(ws_cond, ["符合条件总数", str(matched_total)])
        _append(ws_cond, ["排序", sort_field or "默认"])
        _append(ws_cond, ["分类", str(filters.get("category_id")) if filters.get("category_id") else "全部"])
        _append(ws_cond, ["产品编号", filters.get("product_id") or "不限"])
        _append(ws_cond, ["SKU", filters.get("sku") or "不限"])
        _append(ws_cond, ["产品名称", filters.get("product_name") or "不限"])
        _append(ws_cond, ["卖家", filters.get("seller_name") or "不限"])

        wb.save(filepath)

        # 记录导出历史
        with self.db.get_connection() as conn:
            conn.execute('''
                INSERT INTO export_history (data_date, category_id, category_name, filename, file_path)
                VALUES (?, ?, ?, ?, ?)
            ''', (datetime.now().date().isoformat(),
                  filters.get('category_id'), '产品数据导出', filename, filepath))
            conn.commit()

        return filepath, total

    def export_movement(self, range_type='7', category_ids=None, seller_name='',
                        keyword='', is_favorite='', stock_min='', stock_max='', limit=None):
        """导出产品动销数据

        limit 为导出数量上限（None 表示全部），按列表排序取前 limit 条。
        Returns:
            (filepath, exported_count)
        """
        ensure_dir(PRODUCTS_DIR)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"产品动销导出_{timestamp}.xlsx"
        filepath = os.path.join(PRODUCTS_DIR, filename)

        range_columns = {
            '3': 'stock_change_3d',
            '7': 'stock_change_7d',
            '14': 'stock_change_14d',
            '30': 'stock_change_30d',
        }
        col = range_columns.get(str(range_type), 'stock_change_7d')

        # 从 products 表查询动销数据
        with self.db.get_connection() as conn:
            where_clauses = ["1=1"]
            params = []

            if category_ids:
                # category_ids 为 JSON 数组，用 json_each 展开匹配多个分类
                placeholders = ','.join('?' * len(category_ids))
                where_clauses.append(
                    f"EXISTS (SELECT 1 FROM json_each(p.category_ids) WHERE value IN ({placeholders}))"
                )
                params.extend(category_ids)

            if seller_name:
                # 卖家匹配：店铺ID / 店铺Code / 店铺名
                where_clauses.append("(p.seller_id LIKE ? OR p.store_code LIKE ? OR p.store_name LIKE ?)")
                kw = f"%{seller_name}%"
                params.extend([kw, kw, kw])

            if is_favorite in ('0', '1', 0, 1):
                where_clauses.append("p.is_favorite = ?")
                params.append(int(is_favorite))

            if keyword:
                where_clauses.append("(p.product_id LIKE ? OR p.product_name LIKE ? OR p.brand_name LIKE ? OR p.sku LIKE ?)")
                kw = f"%{keyword}%"
                params.extend([kw, kw, kw, kw])

            if stock_min != '':
                try:
                    where_clauses.append("CAST(COALESCE(NULLIF(p.qty_str, ''), '0') AS REAL) >= ?")
                    params.append(float(stock_min))
                except (ValueError, TypeError):
                    pass

            if stock_max != '':
                try:
                    where_clauses.append("CAST(COALESCE(NULLIF(p.qty_str, ''), '0') AS REAL) <= ?")
                    params.append(float(stock_max))
                except (ValueError, TypeError):
                    pass

            where_sql = " AND ".join(where_clauses)

            matched_total = conn.execute(
                f"SELECT COUNT(*) as total FROM products p WHERE {where_sql}", params
            ).fetchone()["total"]

            limit_sql = " LIMIT ?" if limit else ""
            cursor = conn.execute(f'''
                SELECT
                    p.product_id, p.product_name, p.sku,
                    p.category_ids, p.category_names, p.store_name as seller_name,
                    p.price_min, p.price_max, p.qty_str as stock_quantity,
                    p.is_favorite,
                    COALESCE(p.{col}, 0) as stock_change,
                    p.inventory_sync_time
                FROM products p
                WHERE {where_sql}
                ORDER BY ABS(COALESCE(p.{col}, 0)) DESC,
                         CAST(COALESCE(NULLIF(p.qty_str, ''), '0') AS REAL) DESC,
                         p.product_id ASC{limit_sql}
            ''', params + ([limit] if limit else []))

            products = []
            for row in cursor.fetchall():
                item = dict(row)
                # 分类数组解析为列表，导出时拼接展示
                try:
                    item["category_ids"] = json.loads(item["category_ids"]) if item.get("category_ids") else []
                    item["category_names"] = json.loads(item["category_names"]) if item.get("category_names") else []
                except (ValueError, TypeError):
                    item["category_ids"] = []
                    item["category_names"] = []
                products.append(item)

        total = len(products)
        if total == 0:
            return None, 0

        wb = Workbook()
        ws = wb.active
        ws.title = "产品动销"

        headers = [
            "产品编号", "产品名称", "SKU", "收藏状态", "分类", "卖家",
            "价格范围", "当前库存", "库存变化", "库存同步时间"
        ]
        _append(ws, headers)

        range_names = {'3': '最近三日', '7': '最近一周', '14': '最近两周', '30': '最近一月'}
        for p in products:
            price_range = ""
            if p.get("price_min") or p.get("price_max"):
                price_range = f"{p.get('price_min', '')}"
                if p.get("price_max") and p.get("price_max") != p.get("price_min"):
                    price_range += f" ~ {p.get('price_max')}"
            category_names = p.get("category_names") or []
            if isinstance(category_names, list):
                category_names = "、".join(str(x) for x in category_names)
            _append(ws, [
                p.get("product_id", ""),
                p.get("product_name", ""),
                p.get("sku", ""),
                "是" if p.get("is_favorite") else "否",
                category_names,
                p.get("seller_name", ""),
                price_range,
                p.get("stock_quantity", ""),
                p.get("stock_change", 0),
                p.get("inventory_sync_time", "")
            ])

        ws_cond = wb.create_sheet(title="查询条件")
        _append(ws_cond, ["查询项", "值"])
        _append(ws_cond, ["导出时间", datetime.now().strftime("%Y-%m-%d %H:%M:%S")])
        _append(ws_cond, ["数据条数", str(total)])
        if limit:
            _append(ws_cond, ["导出上限", f"前 {limit} 条"])
            _append(ws_cond, ["符合条件总数", str(matched_total)])
        _append(ws_cond, ["时间区间", range_names.get(str(range_type), str(range_type))])

        wb.save(filepath)

        with self.db.get_connection() as conn:
            conn.execute('''
                INSERT INTO export_history (data_date, category_id, category_name, filename, file_path)
                VALUES (?, ?, ?, ?, ?)
            ''', (range_names.get(str(range_type), str(range_type)), None, '产品动销导出', filename, filepath))
            conn.commit()

        return filepath, total

    def export_sellers(self, filters=None, limit=None):
        """按查询条件导出卖家信息到 Excel

        limit 为导出数量上限（None 表示全部），按列表排序取前 limit 条。
        Args:
            filters: keyword（店铺ID/店铺Code/店铺名）、
                     product_sync_start/product_sync_end、
                     inventory_sync_start/inventory_sync_end
        Returns:
            (filepath, exported_count)
        """
        filters = filters or {}
        from models.seller import SellerModel
        seller_model = SellerModel(self.db)

        if limit:
            sellers, matched_total = seller_model.query_sellers(filters, page=1, page_size=limit)
        else:
            sellers, matched_total = seller_model.query_sellers(filters)

        total = len(sellers)
        if total == 0:
            return None, 0

        ensure_dir(PRODUCTS_DIR)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"卖家信息导出_{timestamp}.xlsx"
        filepath = os.path.join(PRODUCTS_DIR, filename)

        wb = Workbook()
        ws = wb.active
        ws.title = "卖家信息"

        headers = [
            "卖家ID", "店铺名", "店铺代码", "卖家评分", "产品数",
            "产品同步时间", "库存同步时间"
        ]
        _append(ws, headers)

        for s in sellers:
            _append(ws, [
                s.get("seller_id", ""),
                s.get("store_name", ""),
                s.get("store_code", ""),
                s.get("seller_score", ""),
                s.get("product_count", 0),
                s.get("last_fetched_at", "") or "",
                s.get("last_inventory_sync_time", "") or "",
            ])

        ws_cond = wb.create_sheet(title="查询条件")
        _append(ws_cond, ["查询项", "值"])
        _append(ws_cond, ["导出时间", datetime.now().strftime("%Y-%m-%d %H:%M:%S")])
        _append(ws_cond, ["数据条数", str(total)])
        if limit:
            _append(ws_cond, ["导出上限", f"前 {limit} 条"])
            _append(ws_cond, ["符合条件总数", str(matched_total)])
        _append(ws_cond, ["卖家", filters.get("keyword") or "不限"])
        product_range = _fmt_range(filters.get("product_sync_start"), filters.get("product_sync_end"))
        inventory_range = _fmt_range(filters.get("inventory_sync_start"), filters.get("inventory_sync_end"))
        _append(ws_cond, ["产品同步时间", product_range])
        _append(ws_cond, ["库存同步时间", inventory_range])

        wb.save(filepath)

        with self.db.get_connection() as conn:
            conn.execute('''
                INSERT INTO export_history (data_date, category_id, category_name, filename, file_path)
                VALUES (?, ?, ?, ?, ?)
            ''', (datetime.now().date().isoformat(), None, '卖家信息导出', filename, filepath))
            conn.commit()

        return filepath, total

    def get_export_history(self):
        with self.db.get_connection() as conn:
            rows = conn.execute('''
                SELECT id, data_date, category_id, category_name, filename, file_path, created_at
                FROM export_history ORDER BY created_at DESC
            ''').fetchall()
            return [dict(row) for row in rows]

    def clear_export_history(self):
        with self.db.get_connection() as conn:
            rows = conn.execute('SELECT file_path FROM export_history').fetchall()
            deleted = 0
            for row in rows:
                fp = row[0]
                if fp and os.path.exists(fp):
                    try:
                        os.remove(fp)
                        deleted += 1
                    except Exception:
                        pass
            conn.execute('DELETE FROM export_history')
            conn.commit()
        return deleted
