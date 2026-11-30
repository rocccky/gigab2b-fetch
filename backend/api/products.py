"""产品路由"""

import json
import os
from flask import Blueprint, request, jsonify
from api.auth import login_required
from database import DatabaseManager
from models.product import ProductModel
from config import get_today_date, PRODUCTS_DIR, ensure_dir

products_bp = Blueprint('products', __name__)


@products_bp.route('/api/products', methods=['GET'])
@login_required
def get_products():
    try:
        category_id = request.args.get('category_id', type=int)
        data_date = request.args.get('date', '')
        page = request.args.get('page', 1, type=int)
        page_size = request.args.get('page_size', 50, type=int)
        keyword = request.args.get('keyword', '')
        product_id = request.args.get('product_id', '')
        sku = request.args.get('sku', '')
        product_name = request.args.get('product_name', '')
        seller_name = request.args.get('seller_name', '')
        is_favorite = request.args.get('is_favorite', '')
        stock_min = request.args.get('stock_min', '')
        stock_max = request.args.get('stock_max', '')
        sort_field = request.args.get('sort_field', '')
        sort_order = request.args.get('sort_order', 'desc')

        db = DatabaseManager()
        product_model = ProductModel(db)

        filters = {
            'category_id': category_id,
            'date': data_date,
            'keyword': keyword,
            'product_id': product_id,
            'sku': sku,
            'product_name': product_name,
            'seller_name': seller_name,
            'is_favorite': is_favorite,
            'stock_min': stock_min,
            'stock_max': stock_max,
        }

        products, total = product_model.get_products(filters, page, page_size, sort_field, sort_order)

        return jsonify({
            "success": True,
            "data": products,
            "total": total,
            "page": page,
            "page_size": page_size
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@products_bp.route('/api/products/favorite', methods=['POST'])
@login_required
def set_favorite():
    try:
        data = request.get_json()
        product_id = data.get('product_id', '')
        is_favorite = data.get('is_favorite', 0)

        if not product_id:
            return jsonify({"success": False, "error": "缺少产品编号"}), 400

        db = DatabaseManager()
        product_model = ProductModel(db)
        success = product_model.set_favorite(product_id, is_favorite)

        if not success:
            return jsonify({"success": False, "error": "产品不存在"}), 404

        return jsonify({"success": True, "data": {"is_favorite": 1 if is_favorite else 0}})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@products_bp.route('/api/dates', methods=['GET'])
@login_required
def get_dates():
    try:
        db = DatabaseManager()
        product_model = ProductModel(db)
        dates = product_model.get_dates()
        return jsonify({"success": True, "data": dates if dates else [get_today_date()]})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


# 动销时间区间 → products 表字段映射
MOVEMENT_RANGE_COLUMNS = {
    '3': 'stock_change_3d',
    '7': 'stock_change_7d',
    '14': 'stock_change_14d',
    '30': 'stock_change_30d',
}


@products_bp.route('/api/products/movement', methods=['GET'])
@login_required
def get_product_movement():
    try:
        range_type = str(request.args.get('range_type', '7'))
        col = MOVEMENT_RANGE_COLUMNS.get(range_type, 'stock_change_7d')
        category_ids_str = request.args.get('category_ids', '')
        seller_name = request.args.get('seller_name', '')
        is_favorite = request.args.get('is_favorite', '')
        keyword = request.args.get('keyword', '')
        stock_min = request.args.get('stock_min', '')
        stock_max = request.args.get('stock_max', '')
        page = request.args.get('page', 1, type=int)
        page_size = request.args.get('page_size', 50, type=int)

        category_ids = []
        if category_ids_str:
            category_ids = [int(x.strip()) for x in category_ids_str.split(',') if x.strip().isdigit()]

        db = DatabaseManager()
        with db.get_connection() as conn:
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

            if is_favorite in ('0', '1'):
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

            total = conn.execute(
                f"SELECT COUNT(*) as total FROM products p WHERE {where_sql}", params
            ).fetchone()["total"]

            offset = (page - 1) * page_size
            cursor = conn.execute(f'''
                SELECT
                    p.product_id, p.product_name, p.sku, p.brand_name,
                    p.category_ids, p.category_names, p.seller_id,
                    p.store_name as seller_name,
                    p.price_min, p.price_max,
                    p.qty_str as stock_quantity,
                    COALESCE(p.{col}, 0) as stock_change,
                    p.inventory_sync_time,
                    p.stock_change_3d, p.stock_change_7d,
                    p.stock_change_14d, p.stock_change_30d,
                    p.is_favorite, p.remark, p.remark_time
                FROM products p
                WHERE {where_sql}
                ORDER BY
                    ABS(COALESCE(p.{col}, 0)) DESC,
                    CAST(COALESCE(NULLIF(p.qty_str, ''), '0') AS REAL) DESC,
                    p.product_id ASC
                LIMIT ? OFFSET ?
            ''', params + [page_size, offset])

            products = []
            for row in cursor.fetchall():
                item = dict(row)
                # category_ids/category_names 解析为数组，前端直接展示
                try:
                    item["category_ids"] = json.loads(item["category_ids"]) if item.get("category_ids") else []
                    item["category_names"] = json.loads(item["category_names"]) if item.get("category_names") else []
                except (ValueError, TypeError):
                    item["category_ids"] = []
                    item["category_names"] = []
                products.append(item)

            return jsonify({
                "success": True,
                "data": products,
                "total": total,
                "page": page,
                "page_size": page_size
            })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@products_bp.route('/api/products/remark', methods=['GET'])
@login_required
def get_product_remark():
    """获取产品最近一次备注信息与备注时间"""
    try:
        product_id = request.args.get('product_id', '')
        if not product_id:
            return jsonify({"success": False, "error": "缺少产品编号"}), 400

        db = DatabaseManager()
        product_model = ProductModel(db)
        remark = product_model.get_remark(product_id)

        if remark is None:
            return jsonify({"success": False, "error": "产品不存在"}), 404

        return jsonify({"success": True, "data": remark})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@products_bp.route('/api/products/remark', methods=['POST'])
@login_required
def save_product_remark():
    """保存产品备注并刷新备注时间"""
    try:
        data = request.get_json()
        product_id = data.get('product_id', '')
        remark = (data.get('remark') or '').strip()

        if not product_id:
            return jsonify({"success": False, "error": "缺少产品编号"}), 400

        db = DatabaseManager()
        product_model = ProductModel(db)
        success, remark_time = product_model.set_remark(product_id, remark)

        if not success:
            return jsonify({"success": False, "error": "产品不存在"}), 404

        return jsonify({"success": True, "data": {"remark": remark, "remark_time": remark_time}})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@products_bp.route('/api/products/movement/trend', methods=['GET'])
@login_required
def get_product_movement_trend():
    try:
        product_id = request.args.get('product_id', '')
        trend_type = request.args.get('type', 'stock')

        if not product_id:
            return jsonify({"success": False, "error": "缺少产品ID"}), 400

        from services.web_api import Gigab2bWebApi
        from config import CURL_FILE_PATH
        api = Gigab2bWebApi(curl_file_path=CURL_FILE_PATH)

        if trend_type == 'price':
            rows, err = api.fetch_price_trend(product_id)
        else:
            rows, err = api.fetch_stock_trend(product_id)

        if err:
            return jsonify({"success": False, "error": err}), 500

        # 按日期升序排序，展示接口返回的全部数据
        rows.sort(key=lambda r: r.get('data_date', ''))

        return jsonify({"success": True, "data": rows})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500
