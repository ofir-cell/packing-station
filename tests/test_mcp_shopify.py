"""Claude connector, the optional Shopify store: off until set, one workspace, read only, no buyer
details, and the key never leaves the store's own address. No network and no app boot here."""
import importlib
import json
import os
import sys
import types
from urllib.parse import parse_qs

import pytest

_PKG = types.ModuleType("mcp_alone")          # the package without its __init__ (which needs Flask)
_PKG.__path__ = [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mcp_connector")]
sys.modules["mcp_alone"] = _PKG
core = importlib.import_module("mcp_alone.core")
shopify = importlib.import_module("mcp_alone.shopify")

ENV = {"MCP_SHOPIFY_ORG": "alpha", "MCP_SHOPIFY_STORE": "demo-store", "MCP_SHOPIFY_CLIENT_ID": "cid",
       "MCP_SHOPIFY_CLIENT_SECRET": "s3cret"}
NOW = 1_781_000_000                           # 2026-06-09 10:13 UTC, 06:13 in New York
READ = "read_all_orders,read_orders,read_products,read_inventory"


def money(x):
    return {"shopMoney": {"amount": str(x)}}


def order(name="#1001", at="2026-06-08T15:00:00Z", total=30, items=(("Lip kit", 2),), **over):
    o = {"name": name, "processedAt": at, "cancelledAt": None, "test": False, "displayFinancialStatus": "PAID",
         "displayFulfillmentStatus": "UNFULFILLED", "currentSubtotalPriceSet": money(total - 5), "currentTotalPriceSet": money(total),
         "totalRefundedSet": money(0), "fulfillments": [],
         "lineItems": {"nodes": [{"title": t, "variantTitle": None, "sku": "K1", "currentQuantity": n, "unfulfilledQuantity": n}
                                 for t, n in items], "pageInfo": {"hasNextPage": False}}}
    o.update(over)
    return o


class Fake:
    """Shopify, as far as this connector can tell."""

    def __init__(self, pages=(), scope=READ, token=(200, None), field="orders"):
        self.pages, self.scope, self.token, self.field = list(pages), scope, token, field
        self.calls, self.signins, self.replies = [], 0, []

    def __call__(self, url, body, headers, timeout):
        assert url.startswith("https://demo-store.myshopify.com/admin/") and 0 < timeout <= shopify.CALL_SECONDS
        if url.endswith("/oauth/access_token"):
            self.signins += 1
            assert parse_qs(body.decode()) == {"grant_type": ["client_credentials"], "client_id": ["cid"], "client_secret": ["s3cret"]}
            return self.token[0], self.token[1] or {"access_token": "tok%d" % self.signins, "scope": self.scope, "expires_in": 86399}
        assert headers["X-Shopify-Access-Token"] == "tok%d" % self.signins and b"s3cret" not in body
        d = json.loads(body)
        assert d["query"] in shopify.QUERIES.values()
        if d["query"] == shopify.QUERIES["shop"]:
            return 200, {"data": {"shop": {"name": "Demo", "ianaTimezone": "America/New_York", "currencyCode": "USD"}}}
        self.calls.append(d["variables"])
        if self.replies:
            return self.replies.pop(0)
        nodes = self.pages.pop(0) if self.pages else []
        return 200, {"data": {self.field: {"nodes": nodes, "pageInfo": {"hasNextPage": bool(self.pages), "endCursor": "c"}}}}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    shopify._tokens.clear()
    monkeypatch.setattr(shopify.time, "sleep", lambda s: None)


def ask(fake, tool, now=lambda: NOW, **args):
    return shopify.call_tool(shopify.Store(shopify.configured("alpha", ENV), send=fake, now=now), tool, args)


# ── off until set, and for one workspace only ────────────────────────────────────
def test_off_unless_every_setting_is_there_and_only_for_its_workspace():
    assert shopify.configured("alpha", ENV)["host"] == "demo-store.myshopify.com"
    assert shopify.configured("alpha", {}) is None and shopify.configured("", {}) is None
    for k in ENV:
        assert shopify.configured("alpha", dict(ENV, **{k: ""})) is None, k
    assert shopify.configured("beta", ENV) is None


@pytest.mark.parametrize("good", ["demo-store", "Demo-Store.myshopify.com", "https://demo-store.myshopify.com/"])
def test_store_address(good):
    assert shopify.store_host(good) == "demo-store.myshopify.com"


@pytest.mark.parametrize("bad", ["", None, "www.example.com", "evil.test/x", "a.b.myshopify.com", "demo@evil.test",
                                 "demo.myshopify.com.evil.test", "http://demo.myshopify.com", "demo store", "demo\n.x"])
def test_the_key_only_goes_to_a_shopify_address(bad):
    assert shopify.store_host(bad) is None


def test_redirects_are_refused():
    assert shopify._NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil.test") is None


# ── read only, no buyers ─────────────────────────────────────────────────────────
def test_the_fixed_queries_change_nothing_and_never_ask_about_buyers():
    text = " ".join(shopify.QUERIES.values())
    assert "mutation" not in text
    for word in ("customer", "email", "phone", "ddress", "note", "tags", "clientIp", "customAttributes", "Journey", "url"):
        assert word not in text, word
    assert all(t["annotations"]["readOnlyHint"] for t in shopify.TOOLS)
    assert shopify.NAMES == {t["name"] for t in shopify.TOOLS} and not shopify.NAMES & {t["name"] for t in core.TOOLS}


def test_an_app_that_can_write_is_refused():
    f = Fake(scope="read_orders,write_products")
    with pytest.raises(core.ToolError, match="read-only"):
        ask(f, "get_shopify_sales")
    assert not f.calls and not shopify._tokens


# ── answers ──────────────────────────────────────────────────────────────────────
def test_sales_by_the_stores_own_day():
    f = Fake([[order(), order("#1002", "2026-06-09T03:30:00Z", 50, (("Lip kit", 1), ("Mask @winner", 4)))],     # 23:30 on the 8th there
              [order("#1003", "2026-06-09T05:00:00Z", 20, displayFulfillmentStatus="FULFILLED", totalRefundedSet=money(7)),
               order("#1004", cancelledAt="2026-06-08T16:00:00Z"), order("#1005", test=True)]])
    r = ask(f, "get_shopify_sales", from_date="2026-06-08", to_date="2026-06-09")
    assert f.calls[0]["q"] == "processed_at:>='2026-06-08T04:00:00Z' processed_at:<'2026-06-10T04:00:00Z'"
    assert f.calls[0]["after"] is None and f.calls[1]["after"] == "c"
    assert [(d["day"], d["orders"], d["total"]) for d in r["per_day"]] == [("2026-06-08", 2, 80.0), ("2026-06-09", 1, 20.0)]
    assert r["totals"] == {"orders": 3, "item_sales": 85.0, "total": 100.0, "refunded": 7.0, "cancelled_orders": 1}
    assert r["average_order"] == 33.33 and r["not_fully_shipped"] == 2 and r["store"] == "Demo" and "notes" not in r
    assert r["top_products"] == [{"product": "Mask @(hidden)", "units": 4}, {"product": "Lip kit", "units": 5}][::-1]


def test_today_is_the_stores_today():
    assert ask(Fake(), "get_shopify_sales")["to_date"] == "2026-06-09"
    shopify._tokens.clear()
    late = lambda: NOW - 8 * 3600                # 02:13 UTC on the 9th is still the 8th in New York
    assert ask(Fake(), "get_shopify_sales", now=late)["to_date"] == "2026-06-08"


def test_missing_history_and_cut_answers_are_said_out_loud():
    r = ask(Fake(scope="read_orders,read_products"), "get_shopify_sales", from_date="2026-04-01", to_date="2026-06-09")
    assert "last 60 days" in r["notes"][0]
    shopify._tokens.clear()
    r = ask(Fake([[order()] * 50 for _ in range(21)]), "get_shopify_sales")
    assert r["totals"]["orders"] == 1000 and "only the first 1000" in r["notes"][0]


def test_a_slow_store_stops_in_time():
    clock = [NOW]
    f = Fake([[order()]] * 9)
    def slow(*a):
        clock[0] += 5
        return f(*a)
    r = shopify.call_tool(shopify.Store(shopify.configured("alpha", ENV), send=slow, now=lambda: clock[0]), "get_shopify_sales", {})
    assert "cover only" in r["notes"][0] and clock[0] - NOW <= shopify.TOTAL_SECONDS


def test_orders_to_ship():
    part = order("#7", items=(("Lip kit", 2), ("Mask", 1)), displayFulfillmentStatus="PARTIALLY_FULFILLED",
                 fulfillments=[{"createdAt": "2026-06-08T18:00:00Z", "displayStatus": "IN_TRANSIT",
                                "trackingInfo": [{"company": "USPS", "number": "9400"}]}])
    part["lineItems"]["nodes"][0]["unfulfilledQuantity"] = 0
    f = Fake([[part, order("#8", test=True)]])
    r = ask(f, "list_shopify_orders_to_ship")
    assert "status:open" in f.calls[0]["q"] and r["waiting"] == 1 and r["complete"]
    assert [i["product"] for i in r["orders"][0]["items"]] == ["Mask"]
    assert r["orders"][0]["shipments"] == [{"sent_at": "2026-06-08 14:00", "status": "IN_TRANSIT",
                                            "tracking": [{"carrier": "USPS", "number": "9400"}]}]


def test_find_order():
    f = Fake([[order()]])
    assert ask(f, "find_shopify_order", order="#1001")["orders"][0]["order"] == "#1001" and f.calls[0]["q"] == 'name:"1001"'
    with pytest.raises(core.ToolError, match="No Shopify order"):
        ask(f, "find_shopify_order", order="9")
    for bad in ("", None, '1" OR email:x', "a b", "1" * 40):
        with pytest.raises(core.ToolError, match="order number"):
            ask(f, "find_shopify_order", order=bad)


def test_stock_search_cannot_smuggle_a_filter():
    v = {"title": "Default Title", "sku": "K1", "price": "12.50", "inventoryQuantity": -3, "inventoryItem": {"tracked": True},
         "product": {"title": "Lip kit", "status": "ACTIVE"}}
    f = Fake([[v, dict(v, title="Red", inventoryItem={"tracked": False})]], field="productVariants")
    r = ask(f, "get_shopify_stock", search='lip-kit" OR vendor:(x)', at_most=5)
    assert f.calls[0]["q"] == 'lip-kit* or* vendor* x* product_status:ACTIVE,DRAFT inventory_quantity:<=5'
    assert r["items"][0] == {"product": "Lip kit", "option": None, "sku": "K1", "price": 12.5, "for_sale": True, "in_stock": -3}
    assert r["items"][1]["option"] == "Red" and r["items"][1]["in_stock"] == "not tracked"
    with pytest.raises(core.ToolError):
        ask(f, "get_shopify_stock", at_most="5")
    with pytest.raises(core.ToolError, match="Unknown argument"):
        ask(f, "get_shopify_stock", store="other")


# ── signing in, and what goes wrong ──────────────────────────────────────────────
def test_one_sign_in_serves_many_questions_until_it_expires():
    f = Fake()
    for _ in range(3):
        ask(f, "get_shopify_stock") if f.field == "productVariants" else ask(f, "list_shopify_orders_to_ship")
    assert f.signins == 1
    ask(f, "list_shopify_orders_to_ship", now=lambda: NOW + 86400)
    assert f.signins == 2


def test_a_dead_token_is_renewed_once():
    f = Fake([[order()]])
    f.replies = [(401, {"errors": "Invalid API key or access token"})]
    assert ask(f, "find_shopify_order", order="1001")["orders"] and f.signins == 2
    f.replies = [(401, {}), (401, {})]
    with pytest.raises(core.ToolError, match="did not let the app"):
        ask(f, "find_shopify_order", order="1001")


@pytest.mark.parametrize("error,says", [("shop_not_permitted", "same Shopify organization"), ("app_not_installed", "not installed"),
                                        ("invalid_client", "client secret"), ("weird", "weird"), (None, "400")])
def test_sign_in_problems_say_what_to_fix_and_never_the_key(error, says):
    with pytest.raises(core.ToolError) as e:
        ask(Fake(token=(400, {"error": error, "error_description": "s3cret"})), "get_shopify_sales")
    assert says in str(e.value) and "s3cret" not in str(e.value)


def test_missing_permission_and_a_busy_store():
    f = Fake()
    f.replies = [(200, {"data": None, "errors": [{"message": "This app is not approved to access the Order object."}]})]
    with pytest.raises(core.ToolError, match="Protected customer data"):
        ask(f, "list_shopify_orders_to_ship")
    f.replies = [(200, {"errors": [{"message": "Throttled", "extensions": {"code": "THROTTLED"}}]})]
    assert ask(f, "list_shopify_orders_to_ship")["waiting"] == 0
    f.replies = [(500, {})]
    with pytest.raises(core.ToolError, match="right now"):
        ask(f, "list_shopify_orders_to_ship")
