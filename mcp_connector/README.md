# Claude connector (read only)

Lets a workspace's admin ask Claude about lives, orders and packing. A remote MCP server inside
the app, because the data is SQLite on this service's volume. It only reads.

| Tool | Answers |
|---|---|
| `get_overview` | shops and businesses here, how fresh the data is, what waits on the floor |
| `list_lives` / `get_live` | sales, orders, units, cancellations, packing progress; by hour and product |
| `get_daily_results` | per day, business, platform and shop |
| `list_orders_to_ship` | packages not packed yet |
| `find_order` | one order: status, items, who packed it, links to its packing videos |
| `get_tiktok_activity` | order counts from TikTok's status updates in the last hours |

**Never returned:** buyer names, usernames, addresses, notes, product cost and profit.

## Switching it on (Railway variables)

| Variable | Meaning |
|---|---|
| `MCP_ORGS` | workspaces that may be connected, comma separated. Empty = every route is 404 |
| `MCP_BUSINESSES` | JSON: `{"<org>": [{"name": "...", "shops": ["TikTok shop name or id"], "lives": ["word in the live's name"]}]}`. A live that matches nothing, or two businesses, reads as `unassigned`; it is never added to somebody's numbers |
| `MCP_PUBLIC_URL` | the site's address (default `https://www.getwhatnot.com`) |

In Claude: Settings > Connectors > Add custom connector, address `<MCP_PUBLIC_URL>/mcp/<org>`, then
sign in as that workspace's admin (2FA must be on) and press Allow. One address per workspace.

**Off again:** `/admin/claude-connector` disconnects one connection; emptying `MCP_ORGS` stops all.

## Safety, and where it lives

- `core.py` opens databases with `mode=ro` + `query_only`, for one org, and stops any query after 20 s.
- `oauth.py`: codes go only to Claude's callback; PKCE; hashed tokens (1 h access, rotating 60-day refresh).
- `__init__.py`: every call re-checks that the person is still that workspace's admin with the same
  password and 2FA, and that the workspace is active. 600 calls an hour per connection. Calls are in `platform_audit`.
- New tables, in platform.db only: `mcp_grants`, `mcp_secrets`. Rollback needs no data change.

## Good to know

- With TikTok auto-sync off, a live's sales appear only after its file is imported or the live is pulled.
- `sales` = item totals after discounts, before platform fees, shipping and cost. An order TikTok cancels
  after import stays in `sales` until the cancellation is imported; `get_live` lists those orders.
- Orders imported from a file have no ship-by date.
