"""设置路由"""

import os
from flask import Blueprint, request, jsonify
from api.auth import login_required
from config import CURL_FILE_PATH

settings_bp = Blueprint('settings', __name__)


@settings_bp.route('/api/settings/curl', methods=['GET'])
@login_required
def get_curl_config():
    try:
        if os.path.exists(CURL_FILE_PATH):
            with open(CURL_FILE_PATH, 'r', encoding='utf-8') as f:
                content = f.read()
        else:
            content = ''
        return jsonify({"success": True, "data": {"content": content, "path": CURL_FILE_PATH}})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@settings_bp.route('/api/settings/curl', methods=['POST'])
@login_required
def save_curl_config():
    try:
        data = request.get_json()
        content = data.get('content', '')
        with open(CURL_FILE_PATH, 'w', encoding='utf-8') as f:
            f.write(content)
        return jsonify({"success": True, "data": {"message": "保存成功"}})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500
