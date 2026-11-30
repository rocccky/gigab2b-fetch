"""Gigab2B Web API 调用封装"""

import threading
import time
import requests
from services.curl_parser import parse_curl_command
from config import SELLER_SEARCH_LIMIT, PRODUCT_LIST_BATCH_SIZE, RATE_LIMIT_DELAY_MS


class RateLimiter:
    """线程安全的全局限流器：保证任意两次 API 请求间隔 >= min_interval

    所有同步环节（卖家抓取/产品抓取/库存同步/卖家手动同步）共享同一实例，
    跨任务线程也遵守最小请求间隔，避免触发 gigab2b API 限流。
    """

    def __init__(self, min_interval):
        self._lock = threading.Lock()
        self._last_request_time = 0.0
        self._min_interval = min_interval

    def wait(self):
        """请求前调用：若距上次请求不足最小间隔则等待补齐"""
        with self._lock:
            now = time.time()
            wait = self._min_interval - (now - self._last_request_time)
            if wait > 0:
                time.sleep(wait)
            self._last_request_time = time.time()


# 模块级共享限流器：所有 Gigab2bWebApi 实例共用，跨同步任务线程生效
_GLOBAL_RATE_LIMITER = RateLimiter(RATE_LIMIT_DELAY_MS / 1000.0)


class Gigab2bWebApi:
    """封装 gigab2b Web API 的搜索和列表调用"""

    def __init__(self, curl_content=None, curl_file_path=None):
        if curl_file_path:
            with open(curl_file_path, 'r', encoding='utf-8') as f:
                curl_content = f.read()
        self.curl_content = curl_content
        self.url, self.headers, self.cookies, self.base_payload = parse_curl_command(curl_content)
        self.search_url = self.url
        self.list_url = self.url.replace("/product/list/search", "/product/list/list") if "/product/list/search" in self.url else self.url
        # 禁用系统代理（Windows 系统代理若未运行会导致连接被拒），gigab2b 支持直连
        self.session = requests.Session()
        self.session.trust_env = False
        # 全局限流器（模块级共享，跨任务线程生效）
        self._rate_limiter = _GLOBAL_RATE_LIMITER

    def _request(self, method, url, **kwargs):
        """统一的限流请求入口：所有 API 调用必须先经此节流"""
        self._rate_limiter.wait()
        return self.session.request(method, url, **kwargs)

    def search_sellers_by_category(self, category_id, limit=SELLER_SEARCH_LIMIT):
        """通过分类搜索卖家（dimension_type=2），返回 (卖家ID列表, 错误信息)

        错误信息非空表示 API 调用失败（常见为 cURL 配置中的令牌失效），
        调用方应据此提示用户检查配置。
        """
        seller_ids = []
        page = 1

        while True:
            payload = self.base_payload.copy()
            payload["page"] = page
            payload["limit"] = limit
            payload["dimension_type"] = 2
            payload["product_category_id"] = [category_id]

            try:
                response = self._request("POST", self.search_url, headers=self.headers, cookies=self.cookies, json=payload)
                result = response.json()
            except Exception as e:
                return [], f"请求搜索卖家 API 失败: {e}"

            if result.get("code") != 200:
                msg = result.get("msg") or result.get("message") or result.get("error") or f"code={result.get('code')}"
                return [], f"搜索卖家失败（code={result.get('code')}）: {msg}"

            data = result.get("data", {})
            store_list = data.get("store_list", []) or []

            if not store_list:
                break

            for store in store_list:
                seller_id = store.get("seller_id")
                if seller_id:
                    seller_ids.append(seller_id)

            total = data.get("pagination", {}).get("total", 0) if data.get("pagination") else 0
            if not total or page * limit >= total:
                break

            page += 1

        return list(dict.fromkeys(seller_ids)), None  # 去重保序

    def search_product_ids_by_seller(self, seller_id, limit=SELLER_SEARCH_LIMIT):
        """通过卖家搜索产品ID（dimension_type=1），返回 (产品ID列表, 错误信息)"""
        product_ids = []
        page = 1

        while True:
            payload = self.base_payload.copy()
            payload["page"] = page
            payload["limit"] = limit
            payload["dimension_type"] = 1
            payload["seller_id"] = seller_id

            try:
                response = self._request("POST", self.search_url, headers=self.headers, cookies=self.cookies, json=payload)
                result = response.json()
            except Exception as e:
                return [], f"请求卖家产品搜索 API 失败: {e}"

            if result.get("code") != 200:
                msg = result.get("msg") or result.get("message") or result.get("error") or f"code={result.get('code')}"
                return [], f"搜索卖家产品失败（code={result.get('code')}）: {msg}"

            data = result.get("data", {})
            page_ids = data.get("product_list", []) or []

            if not page_ids:
                break

            product_ids.extend(page_ids)

            total = data.get("pagination", {}).get("total", 0) if data.get("pagination") else 0
            if not total or page * limit >= total:
                break

            page += 1

        return list(dict.fromkeys(product_ids)), None  # 去重保序

    def get_product_list(self, product_ids):
        """批量获取产品详情（/product/list/list），返回 (产品详情列表, 错误信息)"""
        all_products = []
        batch_size = PRODUCT_LIST_BATCH_SIZE

        for i in range(0, len(product_ids), batch_size):
            batch = product_ids[i:i + batch_size]
            payload = {
                "product_ids": batch,
                "with_seller": True,
                "with_wishlist": True,
                "type": "grid"
            }

            try:
                response = self._request("POST", self.list_url, headers=self.headers, cookies=self.cookies, json=payload)
                result = response.json()
            except Exception as e:
                return all_products, f"请求产品详情 API 失败: {e}"

            if result.get("code") != 200:
                msg = result.get("msg") or result.get("message") or result.get("error") or f"code={result.get('code')}"
                return all_products, f"获取产品详情失败（code={result.get('code')}）: {msg}"

            products = result.get("data", []) or []
            all_products.extend(products)

        return all_products, None

    def fetch_stock_trend(self, product_id):
        """调用库存趋势API获取产品历史库存数据"""
        try:
            req_headers = {k: v for k, v in self.headers.items() if k.lower() not in ('cookie', 'content-type')}
            url = f"https://www.gigab2b.com/index.php?route=/account/wishlist/getShowStockChangeList&product_id={product_id}"
            resp = self._request("GET", url, headers=req_headers, cookies=self.cookies, timeout=30)
            result = resp.json()

            if result.get("code") != 200:
                return [], f"API返回错误: {result.get('msg') or result.get('message') or 'unknown'}"

            raw_data = result.get("data", {})
            data_list = []
            if isinstance(raw_data, list):
                data_list = raw_data
            elif isinstance(raw_data, dict):
                data_list = raw_data.get("list", []) or raw_data.get("data", []) or []

            rows = []
            for item in data_list:
                date_val = item.get("date") or item.get("data_date") or item.get("create_time") or ""
                if not date_val:
                    continue
                date_val = date_val[:10]
                stock_val = item.get("stock") or item.get("stock_quantity") or item.get("qty") or item.get("qty_str") or item.get("quantity") or ""
                rows.append({"data_date": date_val, "stock_quantity": stock_val})
            return rows, None
        except Exception as e:
            return [], str(e)

    def fetch_price_trend(self, product_id):
        """调用价格趋势API获取产品历史价格数据"""
        try:
            req_headers = {k: v for k, v in self.headers.items() if k.lower() not in ('cookie', 'content-type')}
            url = f"https://www.gigab2b.com/index.php?route=/account/wishlist/getPriceHistory&product_id={product_id}"
            resp = self._request("GET", url, headers=req_headers, cookies=self.cookies, timeout=30)
            result = resp.json()

            if result.get("code") != 200:
                return [], f"API返回错误: {result.get('msg') or result.get('message') or 'unknown'}"

            raw_data = result.get("data", {})
            data_list = []
            if isinstance(raw_data, list):
                data_list = raw_data
            elif isinstance(raw_data, dict):
                data_list = raw_data.get("list", []) or raw_data.get("data", []) or []

            rows = []
            for item in data_list:
                date_val = item.get("date") or item.get("data_date") or item.get("create_time") or ""
                if not date_val:
                    continue
                date_val = date_val[:10]
                price_val = item.get("price") or item.get("price_min") or item.get("price_max") or ""
                rows.append({"data_date": date_val, "price": price_val})
            return rows, None
        except Exception as e:
            return [], str(e)
