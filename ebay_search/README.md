# eBay Search MCP Server

An MCP (Model Context Protocol) server that gives Claude a `search_ebay` tool
for looking up **real, live eBay listings** — not just web search summaries.
Claude can call it with a query and filters (price range, condition, buying
format, free shipping, sort order) and gets back structured results: title,
price, condition, seller, shipping cost, image, and a direct link for each
matching listing.

It uses eBay's official [Browse API](https://developer.ebay.com/api-docs/buy/browse/overview.html),
authenticated via an app-level OAuth token (no eBay user login required).

## 1. Get eBay API credentials (free)

1. Go to https://developer.ebay.com and sign up for a free Developer account.
2. Once logged in, go to **My Account > Application Keys**.
3. Create a **Production** keyset for an application (any name works, e.g.
   "claude-ebay-search").
4. Copy the **App ID (Client ID)** and **Cert ID (Client Secret)** — you'll
   need both.

No further scopes or approval are needed for the Browse API's public search —
the client-credentials token this server requests only needs the default
`https://api.ebay.com/oauth/api_scope`.

## 2. Install dependencies

```bash
cd ebay_search
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 3. Configure credentials

Copy `.env.example` to `.env` and fill in your keys, or export them directly:

```bash
export EBAY_CLIENT_ID="your-app-client-id"
export EBAY_CLIENT_SECRET="your-app-client-secret"
```

(`EBAY_MARKETPLACE_ID` is optional and defaults to `EBAY_US`; see eBay's
[marketplace ID docs](https://developer.ebay.com/api-docs/static/rest-request-components.html#marketpl)
for other regions, e.g. `EBAY_GB`, `EBAY_DE`.)

## 4. Connect it to Claude

**Claude Code:**

```bash
claude mcp add ebay-search \
  --env EBAY_CLIENT_ID=your-app-client-id \
  --env EBAY_CLIENT_SECRET=your-app-client-secret \
  -- python3 /absolute/path/to/ebay_search/server.py
```

**Claude Desktop:** add this to your `claude_desktop_config.json`
(**Settings > Developer > Edit Config**):

```json
{
  "mcpServers": {
    "ebay-search": {
      "command": "python3",
      "args": ["/absolute/path/to/ebay_search/server.py"],
      "env": {
        "EBAY_CLIENT_ID": "your-app-client-id",
        "EBAY_CLIENT_SECRET": "your-app-client-secret"
      }
    }
  }
}
```

Restart Claude Desktop / Claude Code afterward. You should then be able to
ask things like *"search eBay for a used iPhone 13 under $400 with free
shipping"* and get back actual listings instead of a generic web summary.

## Tool reference: `search_ebay`

| Parameter        | Type   | Description                                                                 |
|-------------------|--------|-------------------------------------------------------------------------------|
| `query`           | string | Search keywords (required).                                                  |
| `limit`           | int    | Max results, 1-50 (default 20).                                              |
| `min_price`       | float  | Minimum price in USD.                                                        |
| `max_price`       | float  | Maximum price in USD.                                                        |
| `condition`       | string | `NEW`, `USED`, `CERTIFIED_REFURBISHED`, etc.                                 |
| `sort`            | string | `price`, `-price`, `newlyListed`, `endingSoonest` (default: best match).     |
| `free_shipping`   | bool   | Only return listings with free shipping.                                     |
| `buying_format`   | string | `FIXED_PRICE`, `AUCTION`, or `BEST_OFFER`.                                   |
| `category_id`     | string | Restrict results to an eBay category ID.                                     |

Each returned listing includes: `title`, `price`, `currency`, `condition`,
`buying_format`, `seller`, `seller_feedback_pct`, `shipping_cost`,
`item_location`, `image_url`, and `listing_url`.

## Notes

- The Browse API only returns **active** listings, so results reflect what's
  actually for sale on eBay right now.
- The access token is cached in memory and refreshed automatically before it
  expires — no need to re-authenticate between calls.
- eBay's free developer tier has generous but non-unlimited daily call limits;
  see your account's **Application Keys** page for your current quota.
