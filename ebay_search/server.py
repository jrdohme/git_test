"""MCP server exposing an eBay listing search tool.

Uses eBay's Browse API (item_summary/search) with an OAuth2 client-credentials
token, so it can look up real, live eBay listings on behalf of the caller
without requiring a signed-in eBay user.

Required environment variables:
  EBAY_CLIENT_ID      - App ID (Client ID) from the eBay Developer Program
  EBAY_CLIENT_SECRET  - Cert ID (Client Secret) from the eBay Developer Program

Optional:
  EBAY_MARKETPLACE_ID - defaults to EBAY_US (see eBay marketplace ID docs)
"""

import os
import time
from typing import Any

import httpx

try:
    # mcp SDK >= 2.0
    from mcp.server import MCPServer as FastMCP
except ImportError:
    # mcp SDK < 2.0
    from mcp.server.fastmcp import FastMCP

TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
SEARCH_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"
OAUTH_SCOPE = "https://api.ebay.com/oauth/api_scope"

mcp = FastMCP("ebay-search")

_token_cache: dict[str, Any] = {"access_token": None, "expires_at": 0}


def _get_credentials() -> tuple[str, str]:
    client_id = os.environ.get("EBAY_CLIENT_ID")
    client_secret = os.environ.get("EBAY_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise RuntimeError(
            "Missing EBAY_CLIENT_ID / EBAY_CLIENT_SECRET environment variables. "
            "See README.md for how to get eBay Developer API credentials."
        )
    return client_id, client_secret


async def _get_access_token(client: httpx.AsyncClient) -> str:
    now = time.time()
    if _token_cache["access_token"] and now < _token_cache["expires_at"] - 60:
        return _token_cache["access_token"]

    client_id, client_secret = _get_credentials()
    response = await client.post(
        TOKEN_URL,
        auth=(client_id, client_secret),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data={"grant_type": "client_credentials", "scope": OAUTH_SCOPE},
    )
    response.raise_for_status()
    payload = response.json()

    _token_cache["access_token"] = payload["access_token"]
    _token_cache["expires_at"] = now + payload.get("expires_in", 7200)
    return _token_cache["access_token"]


def _build_filters(
    min_price: float | None,
    max_price: float | None,
    condition: str | None,
    free_shipping: bool,
    buying_format: str | None,
) -> list[str]:
    filters = []

    if min_price is not None or max_price is not None:
        lo = "" if min_price is None else str(min_price)
        hi = "" if max_price is None else str(max_price)
        filters.append(f"price:[{lo}..{hi}]")
        filters.append("priceCurrency:USD")

    if condition:
        filters.append(f"conditions:{{{condition.upper()}}}")

    if free_shipping:
        filters.append("maxDeliveryCost:0")

    if buying_format:
        filters.append(f"buyingOptions:{{{buying_format.upper()}}}")

    return filters


def _summarize_item(item: dict[str, Any]) -> dict[str, Any]:
    price = item.get("price", {})
    shipping_options = item.get("shippingOptions", [])
    shipping_cost = None
    if shipping_options:
        shipping_cost = shipping_options[0].get("shippingCost", {}).get("value")

    return {
        "title": item.get("title"),
        "price": price.get("value"),
        "currency": price.get("currency"),
        "condition": item.get("condition"),
        "buying_format": item.get("buyingOptions"),
        "seller": item.get("seller", {}).get("username"),
        "seller_feedback_pct": item.get("seller", {}).get("feedbackPercentage"),
        "shipping_cost": shipping_cost,
        "item_location": item.get("itemLocation", {}).get("country"),
        "image_url": item.get("image", {}).get("imageUrl"),
        "listing_url": item.get("itemWebUrl"),
    }


@mcp.tool()
async def search_ebay(
    query: str,
    limit: int = 20,
    min_price: float | None = None,
    max_price: float | None = None,
    condition: str | None = None,
    sort: str | None = None,
    free_shipping: bool = False,
    buying_format: str | None = None,
    category_id: str | None = None,
) -> dict[str, Any]:
    """Search live eBay listings and return matching items.

    Args:
        query: Search keywords, e.g. "vintage leather jacket".
        limit: Max number of results to return (1-50).
        min_price: Minimum price in USD, inclusive.
        max_price: Maximum price in USD, inclusive.
        condition: One of NEW, USED, UNSPECIFIED, CERTIFIED_REFURBISHED,
            EXCELLENT_REFURBISHED, VERY_GOOD_REFURBISHED, GOOD_REFURBISHED.
        sort: One of "price", "-price" (price descending), "newlyListed",
            "endingSoonest". Omit for eBay's best-match relevance ranking.
        free_shipping: If true, only return listings with free shipping.
        buying_format: One of FIXED_PRICE, AUCTION, BEST_OFFER.
        category_id: Optional eBay category ID to restrict the search to.

    Returns:
        A dict with the original query and a list of matching listings,
        each including title, price, condition, seller, shipping cost,
        image URL, and a direct link to the listing.
    """
    limit = max(1, min(limit, 50))

    params: dict[str, Any] = {"q": query, "limit": str(limit)}

    filters = _build_filters(min_price, max_price, condition, free_shipping, buying_format)
    if filters:
        params["filter"] = ",".join(filters)

    if sort:
        params["sort"] = sort

    if category_id:
        params["category_ids"] = category_id

    marketplace_id = os.environ.get("EBAY_MARKETPLACE_ID", "EBAY_US")

    async with httpx.AsyncClient(timeout=20) as client:
        token = await _get_access_token(client)
        response = await client.get(
            SEARCH_URL,
            params=params,
            headers={
                "Authorization": f"Bearer {token}",
                "X-EBAY-C-MARKETPLACE-ID": marketplace_id,
            },
        )
        response.raise_for_status()
        data = response.json()

    items = [_summarize_item(item) for item in data.get("itemSummaries", [])]

    return {
        "query": query,
        "total_matches": data.get("total", len(items)),
        "returned": len(items),
        "listings": items,
    }


if __name__ == "__main__":
    mcp.run()
