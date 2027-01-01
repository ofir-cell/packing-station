# Claude connector (read only)

Lets a workspace's admin ask Claude about lives, orders, packing and stock. A remote MCP server inside
the app, because the data is SQLite on this service's volume. It only reads.

| Tool | Answers |
|---|---|
| `get_overview` | shops and businesses here, how fresh the data is, what waits on the floor |
| `list_lives` / `get_live` | sales, orders, units, cancellations, packing progress; by hour and product |
| `get_daily_results` | per day, business, platform and shop |
| `list_orders_to_ship` | packages not packed yet |
| `find_order` | one order: status, items, who packed it, links to its packing videos |
| `get_tiktok_activity` | order counts from TikTok's status updates in the last hours |

Stock (`inventory.py`), same arithmetic as the Inventory screen (`inventory_value.py`):

| Tool | Answers |
|---|---|
| `get_inventory_summary` | units and value, came in / went out by reason, what makes the total wrong, since when each history exists |
| `list_inventory_products` | SKU, barcode, units, cost, prices, came in, went out, stickers scanned; search, filters |
| `list_stock_moves` | every movement with reason, time, person, live; or totals per product, reason, day, month, live, person |
| `list_supplier_invoices` | invoices in stock and waiting, then the lines of one |
| `list_picks` | barcode scans, no-barcode skips, photos, bundles, hand ticks, undone picks |
| `list_scanned_products` | which product each sticker was scanned to, bundle products included; survives a deleted live |
| `list_packed_lines` | packed lines: taken off stock, linked but not taken, or no product |
| `list_inventory_changes` | lives deleted (with the stock they took and gave back), renamed, loaded; products combined; costs changed |

Costs are returned because only a workspace admin can connect, and that is re-checked on every call.
**Never returned:** buyer names, usernames, addresses, and free-text notes on orders or purchase orders.

## Switching it on (Railway variables)

| Variable | Meaning |
|---|---|
| `MCP_ORGS` | workspaces that may be connected, comma separated. Empty = every route is 404 |
| `MCP_BUSINESSES` | JSON: `{"<org>": [{"name": "...", "shops": ["TikTok shop name or id"], "lives": ["word in the live's name"]}]}`. A live that matches nothing, or two businesses, reads as `unassigned`; it is never added to somebody's numbers |
| `MCP_PUBLIC_URL` | the site's address (default `https://www.getwhatnot.com`) |

In Claude: Settings > Connectors > Add custom connector, address `<MCP_PUBLIC_URL>/mcp/<org>`, then
sign in as that workspace's admin (2FA must be on) and press Allow. One address per workspace.

## Optional: one Shopify store, read only (`shopify.py`)

Adds `get_shopify_sales`, `list_shopify_orders_to_ship`, `find_shopify_order` and `get_shopify_stock`. Off, and not
even listed to Claude, until all four are set:

| Variable | Meaning |
|---|---|
| `MCP_SHOPIFY_ORG` | the one workspace the store belongs to. No other workspace sees it |
| `MCP_SHOPIFY_STORE` | `<name>.myshopify.com` |
| `MCP_SHOPIFY_CLIENT_ID`, `MCP_SHOPIFY_CLIENT_SECRET` | from the app below. Set in Railway only |

The store's owner makes the app once, at dev.shopify.com/dashboard, in the store's own organization:

1. Create app > Start from Dev Dashboard. In Versions pick the scopes `read_orders`, `read_all_orders`,
   `read_products`, `read_inventory` (nothing with `write_`: such an app is refused), then Release.
2. Settings > Access requests > Protected customer data access > Manage: customer data only, without
   name, email, phone or address. Needed since Dec 10, 2026 to read orders at all; granted at once.
3. Install the app on the store, then copy Client ID and Client secret from Settings into Railway.

Only fixed queries are sent, only to that store's address, never following a redirect. They never ask for the customer,
address, note or tags. 8 s per request, 20 s per question, up to 1,000 orders per sales answer (it says when cut).

**Off again:** `/admin/claude-connector` disconnects one connection; emptying `MCP_ORGS` stops all.

## Safety, and where it lives

- `core.py` opens databases with `mode=ro` + `query_only`, for one org, and stops any query after 10 s.
- At most 2 questions run at once across the 4 workers, so the packing stations always have workers left.
- `oauth.py`: codes go only to Claude's callback; PKCE; hashed tokens (1 h access, rotating 60-day refresh).
- `__init__.py`: every call re-checks that the person is still that workspace's admin with the same
  password and 2FA, and that the workspace is active. 600 calls an hour per connection. Calls are in `platform_audit`.
- New tables, in platform.db only: `mcp_grants`, `mcp_secrets`. Rollback needs no data change.

## Good to know

- With TikTok auto-sync off, a live's sales appear only after its file is imported or the live is pulled.
- `sales` = item totals after discounts, before platform fees, shipping and cost. An order TikTok cancels
  after import stays in `sales` until the cancellation is imported; `get_live` lists those orders.
- Orders imported from a file have no ship-by date.
