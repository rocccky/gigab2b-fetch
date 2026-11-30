"""全局配置常量"""

import os

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, '..'))

CATEGORY_DIR = os.path.join(PROJECT_ROOT, "categories")
PRODUCTS_DIR = os.path.join(PROJECT_ROOT, "products")
LOGS_DIR = os.path.join(PROJECT_ROOT, "logs")
EXTRACTION_HISTORY_DIR = os.path.join(LOGS_DIR, "extraction_history")
DATABASE_DIR = os.path.join(PROJECT_ROOT, "database")

DB_PATH = os.path.join(DATABASE_DIR, "gigab2b_products.db")
CURL_FILE_PATH = os.path.join(PROJECT_ROOT, "product-list-search.txt")

FRONTEND_DIR = os.path.join(SCRIPT_DIR, '..', 'frontend')

CATEGORY_IDS = [
    10013, 10155, 10073, 10137, 10120, 10000, 10005,
    10064, 10206, 10101, 10185, 10176, 10192, 10203,
    10150, 10190, 10946
]

CATEGORY_NAME_MAP = {
    10013: "家具",
    10155: "花园与户外",
    10073: "健身与运动",
    10137: "卫浴与水龙头",
    10120: "厨房用品",
    10000: "宠物用品",
    10005: "玩具",
    10064: "汽车配件与运输",
    10206: "照明",
    10101: "家居用品与装饰",
    10185: "旅行用品",
    10176: "家用电器",
    10192: "工具与工具收纳",
    10203: "家装建材",
    10150: "商用设备",
    10190: "其他",
    10946: "配件"
}

# 分类所属国家/站点 ID（预制分类数据使用）
DEFAULT_COUNTRY_ID = 223

# 同步配置
SELLER_SEARCH_LIMIT = 36
PRODUCT_LIST_BATCH_SIZE = 100
# API 调用间隔（毫秒），可通过环境变量覆盖，默认 10ms
RATE_LIMIT_DELAY_MS = int(os.environ.get('RATE_LIMIT_DELAY_MS', 10))
SYNC_COMPLETED_DAYS = 7

# 定时任务默认配置（未在数据库配置时使用）
# schedule_type: daily=每天固定时间 / interval=间隔小时执行
SCHEDULE_DEFAULT = {
    'seller_fetch':   {'enabled': False, 'schedule_type': 'daily', 'run_time': '02:00', 'interval_hours': 24, 'category_ids': []},
    'product_fetch':  {'enabled': False, 'schedule_type': 'daily', 'run_time': '02:30', 'interval_hours': 24, 'category_ids': []},
    'inventory_sync': {'enabled': False, 'schedule_type': 'daily', 'run_time': '03:00', 'interval_hours': 24, 'category_ids': []},
}
# 定时任务类型顺序与显示名
SCHEDULE_TASK_TYPES = ['seller_fetch', 'product_fetch', 'inventory_sync']
SCHEDULE_TASK_NAMES = {
    'seller_fetch':   '卖家抓取',
    'product_fetch':  '产品抓取',
    'inventory_sync': '库存同步',
}

# Flask 配置
DEFAULT_USERNAME = os.environ.get('ADMIN_USER', 'admin')
DEFAULT_PASSWORD = os.environ.get('ADMIN_PASS', 'admin')


def ensure_dir(dir_path):
    os.makedirs(dir_path, exist_ok=True)
    return dir_path


def get_today_date():
    from datetime import datetime
    return datetime.now().date().isoformat()


def get_date_dir():
    from datetime import datetime
    return datetime.now().strftime("%Y%m%d")
