"""产品详情解析工具

将 gigab2b 产品详情 API 返回的数据解析为 products / sellers 表所需字段，
供卖家产品抓取（阶段A）和产品详情同步共用。
"""


def parse_product_detail(item, category_id=None, category_name=''):
    """解析单条产品详情

    Args:
        item: /product/list/list 返回的单个产品对象
        category_id: 产品分类ID（从卖家-产品关联表取得，不依赖API返回）
        category_name: 产品分类名称

    Returns:
        (product_data, seller_data)：产品数据与卖家数据，解析失败返回 (None, None)
    """
    product_info = item.get("product", {})
    seller_info = item.get("seller", {})
    other_info = item.get("other", {})

    if not product_info or not product_info.get("id"):
        return None, None

    product_id = product_info["id"]

    price_info = product_info.get("price_info", {}) or {}
    quantity_info = product_info.get("quantity_info", {}) or {}

    wishlist_val = other_info.get("is_in_my_wishlist", False) if other_info else False
    is_favorite = 1 if str(wishlist_val).lower() in ('true', '1', 'yes') else 0

    product_data = {
        "product_id": product_id,
        "product_name": product_info.get("name", ""),
        "sku": product_info.get("sku", ""),
        "brand_name": product_info.get("brand_name", ""),
        "main_image_url": product_info.get("image", ""),
        "is_available": 1 if product_info.get("is_available", True) else 0,
        "price_min": float(price_info.get("min", 0)) if price_info.get("min") else None,
        "price_max": float(price_info.get("max", 0)) if price_info.get("max") else None,
        "qty_str": quantity_info.get("qty_str", ""),
        "discount_tip": product_info.get("discount_tip", ""),
        "tags": ",".join(product_info.get("tags", []) or []),
        "category_ids": [category_id] if category_id is not None else [],
        "category_names": [category_name] if category_name else [],
        "is_favorite": is_favorite,
        "seller_id": seller_info.get("seller_id") if seller_info else None,
        "store_name": seller_info.get("store_name", "") if seller_info else "",
        "store_code": seller_info.get("store_code", "") if seller_info else "",
    }

    seller_data = None
    if seller_info and seller_info.get("seller_id"):
        giga_index = seller_info.get("giga_index_info", {}) or {}
        performance = seller_info.get("performance", []) or []
        perf_dict = {p.get("type"): p.get("value") for p in performance}
        seller_data = {
            "seller_id": seller_info["seller_id"],
            "store_name": seller_info.get("store_name", ""),
            "store_code": seller_info.get("store_code", ""),
            "store_logo": seller_info.get("store_logo", ""),
            "seller_score": str(giga_index.get("score", "")),
            "percentile_rank": str(giga_index.get("percentile_rank", "")),
            "return_rate": str(perf_dict.get("return_rate", "")),
            "response_rate": str(perf_dict.get("response_rate", "")),
            "onsite_bo_rate": str(perf_dict.get("onsite_bo_rate", "")),
            "is_giga_onsite": str(seller_info.get("is_giga_onsite", "")),
            "is_new_seller": 1 if seller_info.get("is_new_seller") else 0,
            "country_id": seller_info.get("country_id")
        }

    return product_data, seller_data
