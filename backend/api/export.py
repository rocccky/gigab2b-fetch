"""导出路由"""

import os
from flask import Blueprint, request, jsonify, send_file
from api.auth import login_required
from services.export_service import ExportService
from config import PRODUCTS_DIR, CATEGORY_NAME_MAP, get_today_date

export_bp = Blueprint('export', __name__)


def _parse_limit(data):
    """解析导出数量上限；缺省/非法/非正数均视为不限制（None）"""
    try:
        limit = int(data.get('limit'))
    except (TypeError, ValueError):
        return None
    return limit if limit > 0 else None


@export_bp.route('/api/products/export', methods=['POST'])
@login_required
def export_products():
    """按查询条件导出产品数据"""
    try:
        data = request.get_json()
        sort_field = data.get('sort_field', '')
        sort_order = data.get('sort_order', 'desc')

        filters = {
            'category_id': data.get('category_id'),
            'date': data.get('date', ''),
            'keyword': data.get('keyword', ''),
            'product_id': data.get('product_id', ''),
            'sku': data.get('sku', ''),
            'product_name': data.get('product_name', ''),
            'seller_name': data.get('seller_name', ''),
            'is_favorite': data.get('is_favorite', ''),
            'stock_min': data.get('stock_min', ''),
            'stock_max': data.get('stock_max', ''),
        }

        service = ExportService()
        filepath, total = service.export_products(
            filters, sort_field, sort_order, limit=_parse_limit(data))

        if not filepath:
            return jsonify({"success": False, "error": "没有符合条件的数据"}), 400

        filename = os.path.basename(filepath)
        return jsonify({"success": True, "data": {"filename": filename, "total": total}})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@export_bp.route('/api/products/movement/export', methods=['POST'])
@login_required
def export_movement():
    """导出产品动销数据"""
    try:
        data = request.get_json()
        range_type = data.get('range_type', '7')
        category_ids = data.get('category_ids', [])
        seller_name = data.get('seller_name', '')

        service = ExportService()
        filepath, total = service.export_movement(
            str(range_type),
            [int(x) for x in category_ids if str(x).isdigit()],
            seller_name,
            keyword=data.get('keyword', ''),
            is_favorite=data.get('is_favorite', ''),
            stock_min=data.get('stock_min', ''),
            stock_max=data.get('stock_max', ''),
            limit=_parse_limit(data))

        if not filepath:
            return jsonify({"success": False, "error": "没有符合条件的数据"}), 400

        filename = os.path.basename(filepath)
        return jsonify({"success": True, "data": {"filename": filename, "total": total}})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@export_bp.route('/api/export/history', methods=['GET'])
@login_required
def get_export_history():
    try:
        service = ExportService()
        rows = service.get_export_history()
        return jsonify({"success": True, "data": rows})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@export_bp.route('/api/export/history', methods=['DELETE'])
@login_required
def clear_export_history():
    try:
        service = ExportService()
        deleted = service.clear_export_history()
        return jsonify({"success": True, "data": {"message": f"历史记录已清空，共删除 {deleted} 个文件"}})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@export_bp.route('/api/download/<filename>', methods=['GET'])
@login_required
def download_file(filename):
    try:
        filepath = os.path.join(PRODUCTS_DIR, filename)
        if not os.path.exists(filepath):
            return jsonify({"success": False, "error": "文件不存在"}), 404
        return send_file(filepath, as_attachment=True)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500
