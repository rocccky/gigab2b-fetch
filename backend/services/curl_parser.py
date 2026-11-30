"""cURL 解析工具"""

import re
import json


def parse_curl_command(curl_content):
    """解析 cURL 命令，返回 (url, headers, cookies, payload)"""
    headers = {}
    cookies = {}
    url = ""
    payload = {}

    # 兼容 `curl '<url>'` 与 `curl --url '<url>'`（新版 Chrome 导出的格式）
    url_match = re.search(
        r"curl(?:\s+--url)?\s+'([^']+)'|curl(?:\s+--url)?\s+\"([^\"]+)\"",
        curl_content,
    )
    if url_match:
        url = url_match.group(1) or url_match.group(2)

    header_matches = re.findall(r"-H\s+'([^:]+):\s*([^']*)'", curl_content)
    for match in header_matches:
        key = match[0].strip()
        value = match[1].strip()
        headers[key] = value

    # Cookie 可来自 -b 参数 或 -H 'Cookie: ...' 头（Chrome 导出格式）
    cookie_match = re.search(r"-b\s+'([^']+)'", curl_content)
    if not cookie_match:
        cookie_match = re.search(r"-H\s+'Cookie:\s*([^']+)'", curl_content, re.IGNORECASE)
    if cookie_match:
        cookie_str = cookie_match.group(1)
        for item in cookie_str.split(";"):
            if "=" in item:
                key, value = item.strip().split("=", 1)
                cookies[key] = value
        cookie_header = "; ".join([f"{k}={v}" for k, v in cookies.items()])
        headers["Cookie"] = cookie_header

    payload_match = re.search(r"--data-raw\s+'([^']+)'", curl_content)
    if payload_match:
        payload = json.loads(payload_match.group(1))
        if "search" in payload:
            del payload["search"]

    return url, headers, cookies, payload
