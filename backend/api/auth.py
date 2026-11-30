"""认证路由"""

import secrets
from functools import wraps
from flask import Blueprint, request, jsonify, session
from config import DEFAULT_USERNAME, DEFAULT_PASSWORD

auth_bp = Blueprint('auth', __name__)


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('logged_in'):
            return jsonify({"success": False, "error": "未登录", "code": 401}), 401
        return f(*args, **kwargs)
    return decorated


@auth_bp.route('/api/auth/login', methods=['POST'])
def login():
    try:
        data = request.get_json()
        username = data.get('username', '')
        password = data.get('password', '')
        if username == DEFAULT_USERNAME and password == DEFAULT_PASSWORD:
            session['logged_in'] = True
            session['username'] = username
            return jsonify({"success": True, "data": {"username": username}})
        return jsonify({"success": False, "error": "账号或密码错误"}), 401
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@auth_bp.route('/api/auth/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({"success": True})


@auth_bp.route('/api/auth/me', methods=['GET'])
def get_me():
    if session.get('logged_in'):
        return jsonify({"success": True, "data": {"username": session.get('username'), "logged_in": True}})
    return jsonify({"success": True, "data": {"logged_in": False}})
