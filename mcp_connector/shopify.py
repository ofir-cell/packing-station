"""Read-only questions about the one Shopify store that belongs to a workspace.

Optional. With no settings nothing here runs and Claude is not even told these tools exist:
  MCP_SHOPIFY_ORG            the ONE workspace the store belongs to (must also be in MCP_ORGS)
  MCP_SHOPIFY_STORE          the store's own address, <name>.myshopify.com
  MCP_SHOPIFY_CLIENT_ID      from the store owner's app in Shopify's Dev Dashboard
  MCP_SHOPIFY_CLIENT_SECRET  same page. Lives only in the hosting settings.

Guarantees, in the same spirit as core.py:
  * READ ONLY - the only operations are the fixed queries in QUERIES, and an app that was given
    any write permission is refused outright.
  * ONE STORE - the address is checked to be a *.myshopify.com host and redirects are refused, so
    the key can't travel anywhere else. The tools exist only for MCP_SHOPIFY_ORG.
  * NO BUYER DETAILS - customer, name, email, phone, address, note and tags are never asked for.

Plain Python (urllib) on purpose: no new dependency, testable without booting the app.
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from .core import _D, MAX_ROWS, ToolError, _tool, clean, date_range

API_VERSION = "2026-10"
CALL_SECONDS = 8            # one request to Shopify
TOTAL_SECONDS = 20          # one question; a gunicorn worker the floor needs must not wait longer
PAGE = 50
RECENT_DAYS = 60            # what Shopify shows an app without read_all_orders
_HANDLE = re.compile(r"^[a-z0-9][a-z0-9\-]{0,99}$")

_MONEY = "{shopMoney{amount}}"
QUERIES = {
    "shop": "query{shop{name ianaTimezone currencyCode}}",
    "sales": "query($q:String,$first:Int!,$after:String){orders(first:$first,after:$after,query:$q,sortKey:PROCESSED_AT){"
             "nodes{processedAt cancelledAt test displayFulfillmentStatus currentSubtotalPriceSet%(m)s "
             "currentTotalPriceSet%(m)s totalRefundedSet%(m)s lineItems(first:10){nodes{title currentQuantity} "
             "pageInfo{hasNextPage}}} pageInfo{hasNextPage endCursor}}}" % {"m": _MONEY},
    "orders": "query($q:String,$first:Int!,$after:String){orders(first:$first,after:$after,query:$q,sortKey:PROCESSED_AT){"
              "nodes{name processedAt cancelledAt test displayFinancialStatus displayFulfillmentStatus "
              "currentTotalPriceSet%(m)s totalRefundedSet%(m)s lineItems(first:10){nodes{title variantTitle sku "
              "currentQuantity unfulfilledQuantity} pageInfo{hasNextPage}} fulfillments(first:5){createdAt displayStatus "
              "trackingInfo(first:3){company number}}} pageInfo{hasNextPage endCursor}}}" % {"m": _MONEY},
    "stock": "query($q:String,$first:Int!,$after:String){productVariants(first:$first,after:$after,query:$q,"
             "sortKey:INVENTORY_QUANTITY){nodes{title sku price inventoryQuantity inventoryItem{tracked} "
             "product{title status}} pageInfo{hasNextPage endCursor}}}",
}

TOOLS = [
    _tool("get_shopify_sales", "Shopify store: sales",
          "The Shopify store's orders and sales in a date range (default: last 7 days), per day, with its top products. "
          "This is the online store only, separate from the lives.", {"from_date": _D, "to_date": _D}),
    _tool("list_shopify_orders_to_ship", "Shopify store: orders waiting to ship",
          "Open Shopify orders that are not fully shipped, oldest first, with what is still to be sent."),
    _tool("find_shopify_order", "Shopify store: find an order",
          "One Shopify order by its number: payment and shipping status, items, tracking. Buyer details are not included.",
          {"order": {"type": "string", "description": "Order number, for example 1001 or #1001."}}, ["order"]),
    _tool("get_shopify_stock", "Shopify store: products and stock",
          "Products with price and units in stock, lowest stock first. Search by words from the product name or a SKU.",
          {"search": {"type": "string", "description": "Words from the product name, or a SKU. Leave out for all."},
           "at_most": {"type": "integer", "description": "Only items with this many units or fewer."}}),
]
_METHODS = {"get_shopify_sales": "sales", "list_shopify_orders_to_ship": "to_ship",
            "find_shopify_order": "find_order", "get_shopify_stock": "stock"}
INSTRUCTIONS = (" This workspace also has a Shopify store (the *_shopify_* tools). Its sales are a separate channel: report "
                "them next to the lives' sales, not inside them, unless asked for a combined figure.")


def store_host(value):
    """'my-store', 'my-store.myshopify.com' or its https address -> 'my-store.myshopify.com', else None."""
    s = re.sub(r"^https://", "", str(value or "").strip().lower()).rstrip("/")
    s = s[:-len(".myshopify.com")] if s.endswith(".myshopify.com") else s
    return s + ".myshopify.com" if _HANDLE.match(s) else None


def configured(org, env=None):
    """This workspace's store settings, or None. Anything missing or malformed means off."""
    env = os.environ if env is None else env
    got = {k: (env.get("MCP_SHOPIFY_" + k) or "").strip() for k in ("ORG", "STORE", "CLIENT_ID", "CLIENT_SECRET")}
    host = store_host(got["STORE"])
    if not org or got["ORG"] != org or not host or not got["CLIENT_ID"] or not got["CLIENT_SECRET"]:
        return None
    return {"host": host, "id": got["CLIENT_ID"], "secret": got["CLIENT_SECRET"]}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None                               # surfaces as an HTTPError: the key never follows a redirect


def _send(url, body, headers, timeout):
    """POST. Returns (status, parsed json or {}). The only function that touches the network."""
    req = urllib.request.Request(url, data=body, headers=dict(headers, Accept="application/json"), method="POST")
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as r:
            status, raw = r.status, r.read(8_000_000)
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read(20_000)
    except OSError:                               # refused, unreachable, timed out
        raise ToolError("Shopify did not answer. Try again in a minute.")
    try:
        data = json.loads(raw)
    except ValueError:
        data = {}
    return status, data if isinstance(data, dict) else {}


_tokens = {}                                      # per process, in memory only: {(host, id, secret): {...}}
_lock = threading.Lock()


def _amount(bag):
    try:
        return float(bag["shopMoney"]["amount"])
    except (KeyError, TypeError, ValueError):
        return 0.0


class Store:
    def __init__(self, cfg, send=None, now=time.time):
        self.cfg, self.send, self.now = cfg, send or _send, now
        self.deadline = now() + TOTAL_SECONDS

    # ── talking to Shopify ───────────────────────────────────────────────────────
    def _left(self):
        left = self.deadline - self.now()
        if left <= 0.5:
            raise ToolError("Shopify is answering slowly. Ask for a shorter period.")
        return min(CALL_SECONDS, left)

    def _token(self, fresh=False):
        key = (self.cfg["host"], self.cfg["id"], self.cfg["secret"])
        with _lock:
            t = _tokens.get(key)
        if t and not fresh and t["until"] > self.now():
            return t
        status, d = self.send("https://%s/admin/oauth/access_token" % self.cfg["host"],
                              urlencode({"grant_type": "client_credentials", "client_id": self.cfg["id"],
                                         "client_secret": self.cfg["secret"]}).encode(),
                              {"Content-Type": "application/x-www-form-urlencoded"}, self._left())
        if status != 200 or not d.get("access_token"):
            why = str(d.get("error") or "")
            raise ToolError({
                "shop_not_permitted": "Shopify refused: the app and the store are not in the same Shopify organization.",
                "app_not_installed": "Shopify refused: the app is not installed on the store yet.",
                "application_cannot_be_found": "Shopify does not know this app. Check the client ID in the settings.",
                "invalid_client": "Shopify refused the app's key. Check the client secret in the settings.",
            }.get(why, "Shopify refused the sign-in (%s). Check the store address and the app's key in the settings."
                  % clean(why or status, 40)))
        scopes = {s.strip() for s in str(d.get("scope") or "").split(",") if s.strip()}
        if any(re.match(r"(unauthenticated_)?write_", s) for s in scopes):
            raise ToolError("The app in Shopify was given permission to change the store. This connection only accepts a "
                            "read-only app: remove every write permission from it.")
        t = {"token": d["access_token"], "scopes": scopes, "shop": None,
             "until": self.now() + max(60, min(int(d.get("expires_in") or 3600), 86400) - 300)}
        with _lock:
            _tokens.clear()                       # one store per deployment; an old key is of no use
            _tokens[key] = t
        return t

    def _ask(self, name, variables=None):
        for attempt in (0, 1, 2):
            t = self._token(fresh=attempt > 0 and self._stale)
            self._stale = False
            status, d = self.send("https://%s/admin/api/%s/graphql.json" % (self.cfg["host"], API_VERSION),
                                  json.dumps({"query": QUERIES[name], "variables": variables or {}}).encode(),
                                  {"Content-Type": "application/json", "X-Shopify-Access-Token": t["token"]}, self._left())
            errors = d.get("errors")
            errors = errors if isinstance(errors, list) else ([{"message": str(errors)}] if errors else [])
            codes = {str((e.get("extensions") or {}).get("code") or "") for e in errors if isinstance(e, dict)}
            if status == 401 and attempt == 0:
                self._stale = True                # the key was renewed or the app reinstalled
                continue
            if (status == 429 or "THROTTLED" in codes) and attempt < 2:
                time.sleep(min(2, self._left()))
                continue
            said = " ".join(str(e.get("message") or "") for e in errors if isinstance(e, dict)).lower()
            if status in (401, 403) or "ACCESS_DENIED" in codes or "not approved to access" in said:
                raise ToolError("Shopify did not let the app read this. In the app's settings: check that it has read_orders, "
                                "read_products and read_inventory, and that Protected customer data access is switched on "
                                "(customer data only, without name, email, phone or address).")
            if status == 429 or "THROTTLED" in codes:
                raise ToolError("Shopify is busy. Try again in a minute.")
            if status != 200 or errors or not isinstance(d.get("data"), dict):
                print("shopify %s failed: http %s %s" % (name, status, sorted(codes)), flush=True)
                raise ToolError("Shopify could not answer that right now.")
            return d["data"]

    _stale = False

    def shop(self):
        t = self._token()
        if not t["shop"]:
            s = self._ask("shop")["shop"]
            try:
                tz = ZoneInfo(s.get("ianaTimezone") or "UTC")
            except Exception:                     # no time zone database on this machine
                tz = datetime.now().astimezone().tzinfo
            t = self._token()
            t["shop"] = {"name": clean(s.get("name"), 60), "currency": s.get("currencyCode"), "tz": tz}
        return t["shop"]

    def _pages(self, name, field, q, limit):
        """(rows, complete). Stops at the limit or when the time is nearly up, and says so."""
        rows, after = [], None
        while True:
            data = self._ask(name, {"q": q, "first": min(PAGE, limit - len(rows)), "after": after})[field]
            rows += data["nodes"]
            if not data["pageInfo"]["hasNextPage"]:
                return rows, True
            if len(rows) >= limit or self.deadline - self.now() < CALL_SECONDS:
                return rows, False
            after = data["pageInfo"]["endCursor"]

    # ── answers ──────────────────────────────────────────────────────────────────
    def _local(self, iso):
        try:
            return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(self.shop()["tz"])
        except ValueError:
            return None

    def _head(self):
        s = self.shop()
        return {"store": s["name"], "channel": "shopify", "currency": s["currency"]}

    def _when(self, iso):
        d = self._local(iso)
        return d.strftime("%Y-%m-%d %H:%M") if d else None

    def sales(self, args):
        tz = self.shop()["tz"]
        today = datetime.fromtimestamp(self.now(), tz).date()
        frm, to = date_range(args, 7, today)
        utc = lambda d: datetime(d.year, d.month, d.day, tzinfo=tz).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows, complete = self._pages("sales", "orders", "processed_at:>='%s' processed_at:<'%s'"
                                     % (utc(frm), utc(to + timedelta(days=1))), 1000)
        zero = lambda: {"orders": 0, "item_sales": 0.0, "total": 0.0, "refunded": 0.0, "cancelled_orders": 0}
        days, all_, units, not_shipped, cut = defaultdict(zero), zero(), defaultdict(int), 0, False
        for o in rows:
            when = self._local(o["processedAt"])
            if o.get("test") or not when:
                continue
            for box in (days[when.date().isoformat()], all_):
                box["refunded"] += _amount(o.get("totalRefundedSet"))
                if o.get("cancelledAt"):
                    box["cancelled_orders"] += 1
                    continue
                box["orders"] += 1
                box["item_sales"] += _amount(o.get("currentSubtotalPriceSet"))
                box["total"] += _amount(o.get("currentTotalPriceSet"))
            if o.get("cancelledAt"):
                continue
            not_shipped += o.get("displayFulfillmentStatus") != "FULFILLED"
            cut = cut or o["lineItems"]["pageInfo"]["hasNextPage"]
            for li in o["lineItems"]["nodes"]:
                units[clean(li["title"])] += li["currentQuantity"] or 0
        tidy = lambda b: {k: round(v, 2) if isinstance(v, float) else v for k, v in b.items()}
        out = dict(self._head(), from_date=frm.isoformat(), to_date=to.isoformat(), totals=tidy(all_),
                   average_order=round(all_["total"] / all_["orders"], 2) if all_["orders"] else None,
                   not_fully_shipped=not_shipped, per_day=[dict(day=d, **tidy(days[d])) for d in sorted(days)],
                   top_products=[{"product": p, "units": n} for p, n in
                                 sorted(units.items(), key=lambda x: (-x[1], x[0]))[:15] if n],
                   meaning="item_sales = items after discounts and returns; total also has shipping and tax. A refund counts "
                           "on the day of its order, so a day can differ a little from Shopify's own reports.")
        notes = []
        if not complete:
            notes.append("Too many orders for one answer: these figures cover only the first %d. Ask for fewer days." % len(rows))
        if cut:
            notes.append("Some orders have more than 10 different items; top_products counts the first 10 of each.")
        if "read_all_orders" not in self._token()["scopes"] and (today - frm).days >= RECENT_DAYS:
            notes.append("The app may only see orders from the last %d days, so older days are missing here." % RECENT_DAYS)
        return dict(out, notes=notes) if notes else out

    def _order(self, o):
        items = [{"product": clean(li["title"]), "option": clean(li.get("variantTitle"), 60) or None,
                  "sku": clean(li.get("sku"), 60) or None, "quantity": li["currentQuantity"],
                  "still_to_ship": li["unfulfilledQuantity"]} for li in o["lineItems"]["nodes"]]
        out = {"order": clean(o["name"], 30), "ordered_at": self._when(o["processedAt"]),
               "payment": o.get("displayFinancialStatus"), "shipping": o.get("displayFulfillmentStatus"),
               "total": round(_amount(o.get("currentTotalPriceSet")), 2),
               "refunded": round(_amount(o.get("totalRefundedSet")), 2), "items": items}
        if o["lineItems"]["pageInfo"]["hasNextPage"]:
            out["more_items"] = True
        if o.get("cancelledAt"):
            out["cancelled_at"] = self._when(o["cancelledAt"])
        if o.get("test"):
            out["test_order"] = True
        sent = [{"sent_at": self._when(f["createdAt"]), "status": f.get("displayStatus"),
                 "tracking": [{"carrier": clean(t.get("company"), 40), "number": clean(t.get("number"), 60)}
                              for t in f.get("trackingInfo") or []]} for f in o.get("fulfillments") or []]
        return dict(out, shipments=sent) if sent else out

    def to_ship(self, args):
        rows, complete = self._pages("orders", "orders", "status:open fulfillment_status:unshipped,partial", MAX_ROWS)
        rows = [self._order(o) for o in rows if not o.get("test") and not o.get("cancelledAt")]
        for r in rows:
            r["items"] = [i for i in r["items"] if i["still_to_ship"]]
        return dict(self._head(), waiting=len(rows), complete=complete, orders=rows)

    def find_order(self, args):
        num = str(args.get("order") or "").strip().lstrip("#")
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9\-]{0,29}$", num):
            raise ToolError("Give a Shopify order number, for example 1001.")
        rows, _ = self._pages("orders", "orders", 'name:"%s"' % num, 5)
        if not rows:
            old = "" if "read_all_orders" in self._token()["scopes"] else \
                " The app sees only the last %d days." % RECENT_DAYS
            raise ToolError("No Shopify order with that number." + old)
        return dict(self._head(), orders=[self._order(o) for o in rows])

    def stock(self, args):
        # letters, digits and inner hyphens only: a search can't turn into a filter or an operator
        words = re.findall(r"[^\W_]+(?:-[^\W_]+)*", str(args.get("search") or ""))[:8]
        q = [w.lower() + "*" for w in words] + ["product_status:ACTIVE,DRAFT"]
        most = args.get("at_most")
        if most is not None:
            if isinstance(most, bool) or not isinstance(most, int) or abs(most) > 10 ** 6:
                raise ToolError("at_most must be a whole number.")
            q.append("inventory_quantity:<=%d" % most)
        rows, complete = self._pages("stock", "productVariants", " ".join(q), MAX_ROWS)
        return dict(self._head(), complete=complete, items=[
            {"product": clean(v["product"]["title"]), "option": None if v["title"] == "Default Title" else clean(v["title"], 60),
             "sku": clean(v.get("sku"), 60) or None, "price": float(v["price"]), "for_sale": v["product"]["status"] == "ACTIVE",
             "in_stock": v["inventoryQuantity"] if v["inventoryItem"]["tracked"] else "not tracked"} for v in rows])


def call_tool(store, name, args):
    """Run one Shopify tool, with the same strictness about arguments as core.call_tool."""
    spec = next(t for t in TOOLS if t["name"] == name)
    args = args or {}
    if not isinstance(args, dict):
        raise ToolError("Arguments must be an object.")
    unknown = set(args) - set(spec["inputSchema"]["properties"])
    if unknown:
        raise ToolError("Unknown argument: %s." % ", ".join(sorted(clean(u, 40) for u in unknown)))
    return getattr(store, _METHODS[name])(args)


NAMES = frozenset(_METHODS)
