"""One live, from sale to bank: what was sold, what it cost, where the money is now, and how long the work
took (the admin section on top of a show's shipment list).

No Flask and no network here: app.py passes a database connection and a `get(path, params)` callable
that returns TikTok's JSON, so all of this can be tested on its own.

Where the figures come from
  * TikTok Shop Finance API, per order: daily statements (final figures) and the unsettled list
    (TikTok's own estimates until an order settles). Needs the seller.finance.info permission.
    An order belongs to a show through shipment_items.order_id, so renaming a show changes nothing.
  * Whatnot: the one estimate it gives per show. It has no breakdown per order.
  * Product cost: the Inventory average cost of the product each sticker was matched to.

Money is kept in whole cents. Costs are negative, as TikTok sends them, so a show's figures add up.
"""
import re
import time
from datetime import datetime, timedelta

import pack_pace

SCOPE = "seller.finance.info"
STATEMENTS = "/finance/202309/statements"
STATEMENT_TX = "/finance/202501/statements/%s/statement_transactions"
UNSETTLED = "/finance/202507/orders/unsettled"
DAY = 86400
FIRST_DAYS = 90          # how far back the first load goes
RECHECK_DAYS = 45        # a payout can still change state this long after its statement
PARSE = "2"              # raise it when parse() changes: every statement is then read again, newest first
KEEP_DAYS = 220          # the Shows board never goes back further than 180 days
PARTS = ("commission", "creators", "promos", "ads", "other")
MONEY = ("sales", "refunds", "shipping", "cust_ship") + PARTS + ("adjust", "net", "reserve")


def cents(v):
    if isinstance(v, dict):
        v = v.get("amount") or v.get("value")
    try:
        return int(round(float(str(v if v is not None else 0).replace(",", "") or 0) * 100))
    except ValueError:
        return 0


def _int(v):
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def ensure(c):
    c.execute("""CREATE TABLE IF NOT EXISTS money_tx(
        id INTEGER PRIMARY KEY, shop TEXT, statement_id TEXT DEFAULT '', order_id TEXT DEFAULT '', kind TEXT,
        est INTEGER DEFAULT 0, ts INTEGER DEFAULT 0, reserve_id TEXT DEFAULT '', release_ts INTEGER DEFAULT 0,
        %s)""" % ",".join(m + " INTEGER DEFAULT 0" for m in MONEY))
    c.execute("CREATE INDEX IF NOT EXISTS idx_money_tx_order ON money_tx(order_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_money_tx_stmt ON money_tx(statement_id)")
    c.execute("""CREATE TABLE IF NOT EXISTS money_statements(
        statement_id TEXT PRIMARY KEY, shop TEXT, ts INTEGER DEFAULT 0, settlement INTEGER DEFAULT 0,
        status TEXT DEFAULT '', paid_ts INTEGER DEFAULT 0, loaded INTEGER DEFAULT 0, off INTEGER DEFAULT 0)""")
    c.execute("CREATE TABLE IF NOT EXISTS money_state(k TEXT PRIMARY KEY, v TEXT)")
    c.execute("""CREATE TABLE IF NOT EXISTS whatnot_show_stats(
        show_id TEXT PRIMARY KEY, sales INTEGER DEFAULT 0, earnings INTEGER, minutes INTEGER DEFAULT 0,
        viewers INTEGER DEFAULT 0, peak INTEGER DEFAULT 0, fetched_ts INTEGER DEFAULT 0)""")
    # What a cancelled order was worth and whether the buyer had paid. Kept here and not on shipment_items,
    # because several other screens add up every line's revenue without looking at `cancelled`.
    c.execute("CREATE TABLE IF NOT EXISTS cancelled_orders(order_id TEXT PRIMARY KEY, cents INTEGER DEFAULT 0, paid INTEGER)")


def state(c, **put):
    for k, v in put.items():
        c.execute("INSERT INTO money_state(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))
    return {r[0]: r[1] for r in c.execute("SELECT k,v FROM money_state").fetchall()}


# ── reading one TikTok transaction ──

def _part(name):
    """Which line of the screen a TikTok fee belongs to."""
    if "gmv_max" in name or "ads" in name.split("_"):
        return "ads"
    if "affiliate" in name:
        return "creators"
    if any(w in name for w in ("promotion", "campaign", "cofund", "seller_growth", "specials")):
        return "promos"
    if any(w in name for w in ("commission", "referral", "transaction_fee", "administration")):
        return "commission"
    return "other"


def parse(tx, est=False):
    """One transaction -> a money_tx row. Whatever a fee is called, the parts always add up to
    TikTok's own total: a fee this code doesn't know lands in `other`."""
    pre = "est_" if est else ""
    kind = str(tx.get("type") or "ORDER").upper()
    row = dict.fromkeys(MONEY, 0)
    row.update(kind=kind, est=int(est), reserve_id="", release_ts=0, ts=_int(tx.get("order_create_time")),
               order_id=str(tx.get("order_id") or tx.get("adjustment_order_id") or tx.get("associated_order_id") or ""))
    if kind == "RESERVE":
        row.update(reserve=cents(tx.get("reserve_amount")), reserve_id=str(tx.get("reserve_id") or ""),
                   release_ts=_int(tx.get("estimated_release_time")))
        return row
    rev = cents(tx.get(pre + "revenue_amount"))
    b = tx.get("revenue_breakdown") or {}
    row["refunds"] = cents(b.get("refund_subtotal_before_discount_amount")) + cents(b.get("seller_discount_refund_amount"))
    row["sales"] = rev - row["refunds"]
    # TikTok's shipping total already holds what the buyer paid, as a plus. Until the parcel is delivered that plus is all
    # there is: the label comes later, in a row of its own. So the label's cost is cust_ship - shipping, and 0 means "not known yet".
    row["shipping"] = cents(tx.get(pre + "shipping_cost_amount"))
    row["cust_ship"] = cents((tx.get("shipping_cost_breakdown") or {}).get("customer_paid_shipping_fee_amount"))
    fees, f = cents(tx.get(pre + "fee_tax_amount")), tx.get("fee_tax_breakdown") or {}
    for group in (f.get("fee"), f.get("tax")):
        for name, v in (group or {}).items():
            if name.endswith(("_amount", "_fee")) and not isinstance(v, (dict, list)):
                row[_part(name)] += cents(v)
    row["other"] += fees - sum(row[p] for p in PARTS)
    row["net"] = cents(tx.get(pre + "settlement_amount"))
    row["adjust"] = row["net"] - rev - row["shipping"] - fees
    return row


# ── loading ──

class Refused(Exception):
    pass


AGAIN = (2, 5, 15)        # seconds before asking TikTok again


def _pages(get, path, params, key, cap):
    token, out = "", []
    for _ in range(cap):
        for pause in AGAIN + (None,):
            res = get(path, dict(params, **({"page_token": token} if token else {})))
            # TikTok now and then answers one of the thousands of calls of a full load with an error of its own.
            # Asked again it usually works; a missing permission (105...) doesn't.
            if not res.get("code") or str(res["code"]).startswith("105") or pause is None:
                break
            time.sleep(pause)
        if res.get("code"):
            raise Refused("%s %s" % (res.get("code"), str(res.get("message") or "")[:160]))
        d = res.get("data") or {}
        out.append(d)
        token = d.get("next_page_token") or ""
        if not token:
            return [x for p in out for x in (p.get(key) or [])], out[0]
    raise Refused("too many pages from " + path)      # half a list must never replace a whole one


def _insert(c, shop, statement_id, rows):
    cols = ("shop", "statement_id", "order_id", "kind", "est", "ts", "reserve_id", "release_ts") + MONEY
    c.executemany("INSERT INTO money_tx(%s) VALUES(%s)" % (",".join(cols), ",".join("?" * len(cols))),
                  [tuple({"shop": shop, "statement_id": statement_id, **r}[k] for k in cols) for r in rows])


def _statements(c, get, shop, since, now):
    """Load TikTok's daily statements from `since` on. One that is already here and unchanged is not downloaded again."""
    sts, _ = _pages(get, STATEMENTS, {"page_size": 100, "sort_field": "statement_time", "sort_order": "DESC",
                                      "statement_time_ge": since, "statement_time_lt": now + DAY}, "statements", 20)
    for s in sts:
        sid = str(s.get("id") or "")
        if not sid:
            continue
        old = c.execute("SELECT settlement,loaded FROM money_statements WHERE statement_id=?", (sid,)).fetchone()
        amount = cents(s.get("settlement_amount"))
        vals = (_int(s.get("statement_time")), amount, str(s.get("payment_status") or "").upper(), _int(s.get("payment_time")))
        if old and old[1] and old[0] == amount:
            c.execute("UPDATE money_statements SET ts=?,settlement=?,status=?,paid_ts=? WHERE statement_id=?", vals + (sid,))
            c.commit()
            continue
        txs, head = _pages(get, STATEMENT_TX % sid, {"page_size": 100, "sort_field": "order_create_time", "sort_order": "ASC"},
                           "transactions", 400)
        rows = [parse(t) for t in txs]
        total = head.get("total_settlement_amount")
        off = 0 if total is None else cents(total) - sum(r["net"] for r in rows)
        c.execute("DELETE FROM money_tx WHERE statement_id=?", (sid,))
        _insert(c, shop, sid, rows)
        c.execute("""INSERT INTO money_statements(statement_id,shop,ts,settlement,status,paid_ts,loaded,off) VALUES(?,?,?,?,?,?,1,?)
                     ON CONFLICT(statement_id) DO UPDATE SET ts=excluded.ts,settlement=excluded.settlement,status=excluded.status,
                       paid_ts=excluded.paid_ts,loaded=1,off=excluded.off""", (sid, shop) + vals + (off,))
        c.commit()


def _estimates(c, get, shop, since, until, everything=False):
    """Replace TikTok's estimates of the orders placed in this window (or all of the shop's), in one write. The list is
    read first, so the database is never locked while TikTok answers."""
    uns, _ = _pages(get, UNSETTLED, {"page_size": 100, "sort_field": "order_create_time", "sort_order": "DESC",
                                     "search_time_ge": since, "search_time_lt": until}, "transactions", 1000)
    rows = [parse(t, est=True) for t in uns]
    if everything:
        c.execute("DELETE FROM money_tx WHERE shop=? AND est=1", (shop,))
    c.execute("DELETE FROM money_tx WHERE shop=? AND est=1 AND ts>=? AND ts<?", (shop, since, until))
    c.executemany("DELETE FROM money_tx WHERE shop=? AND est=1 AND order_id=?", [(shop, r["order_id"]) for r in rows if r["order_id"]])
    _insert(c, shop, "", rows)
    c.commit()


def sync(c, get, shop, now):
    """Bring one shop's figures up to date. Every write is a whole statement or a whole list of estimates,
    committed at once, so the screen never adds up half of one."""
    ensure(c)
    if state(c).get("parse:" + shop) != PARSE:
        c.execute("UPDATE money_statements SET loaded=0 WHERE shop=?", (shop,))
        c.execute("DELETE FROM money_state WHERE k=?", ("full:" + shop,))
        state(c, **{"parse:" + shop: PARSE})
        c.commit()
    days = RECHECK_DAYS if state(c).get("full:" + shop) else FIRST_DAYS      # loading one live is not the first full load
    _estimates(c, get, shop, now - FIRST_DAYS * DAY, now + DAY, everything=True)      # first: minutes, where 90 days of statements take an hour
    _statements(c, get, shop, now - days * DAY, now)
    c.execute("DELETE FROM money_tx WHERE statement_id IN (SELECT statement_id FROM money_statements WHERE ts<?)", (now - KEEP_DAYS * DAY,))
    state(c, **{"full:" + shop: now})
    c.commit()


def live_span(c, label, parse_time):
    """First and last paid order of a show as epoch seconds, a day wider on both sides, or None."""
    ls = sale_lines(c, label, parse_time)
    at = [l["at"] for l in ls if l["at"] and l["cents"] > 0] or [l["at"] for l in ls if l["at"]]
    return (int(min(at).timestamp()) - DAY, int(max(at).timestamp()) + DAY) if at else None


def sync_live(c, get, shop, span, now):
    """The same for one live only: the estimates of its days first (a new live has nothing else), then the statements
    since it started. Can run again at any time; what it can't finish, the regular sync does."""
    ensure(c)
    _estimates(c, get, shop, span[0], min(span[1], now + DAY))
    _statements(c, get, shop, max(span[0], now - FIRST_DAYS * DAY), now)


def store_whatnot(c, show_id, d, now):
    """Keep Whatnot's per-show figures. earnings stays NULL while Whatnot is still working them out."""
    ready = str(d.get("calculation_status") or "GENERATED").upper() == "GENERATED" and d.get("estimated_earnings")
    c.execute("INSERT OR REPLACE INTO whatnot_show_stats(show_id,sales,earnings,minutes,viewers,peak,fetched_ts) VALUES(?,?,?,?,?,?,?)",
              (show_id, cents(d.get("sales")), cents(d.get("estimated_earnings")) if ready else None, _int(d.get("stream_minutes")),
               _int(d.get("distinct_viewers_count")), _int(d.get("max_concurrent_viewers")), now))


# ── one show ──

_ORDERS = "SELECT DISTINCT i.order_id FROM shipment_items i JOIN shipments s ON s.shipment_id=i.shipment_id WHERE s.import_label=? AND COALESCE(i.order_id,'')<>''"
# TikTok can list an order as unsettled for a moment after it settled: the final figure wins. But a final row without a sale
# (a charge for the label, or a refund) is not the order settling, so it never hides the estimate of a sale.
_LIVE_TX = "NOT (m.est=1 AND m.kind='ORDER' AND EXISTS(SELECT 1 FROM money_tx f WHERE f.order_id=m.order_id AND f.est=0 AND f.kind='ORDER' AND (f.sales<>0 OR m.sales=0)))"


def _few(n, of):
    """Up to 1 in 20: too few to change what the screen says."""
    return n * 20 <= of


def tiktok_money(c, label):
    """The show's money from TikTok, or None when TikTok has nothing for its orders yet."""
    rows = c.execute("SELECT m.*, COALESCE(st.status,'') pay FROM money_tx m LEFT JOIN money_statements st ON st.statement_id=m.statement_id "
                     "WHERE m.order_id IN (" + _ORDERS + ") AND " + _LIVE_TX, (label,)).fetchall()
    if not rows:
        return None
    lines = {k: sum(r[k] for r in rows) for k in MONEY if k not in ("net", "reserve")}
    est = {k: sum(r[k] for r in rows if r["est"]) for k in MONEY if k not in ("net", "reserve")}
    final = [r for r in rows if not r["est"]]
    paid = sum(r["net"] + r["reserve"] for r in final if r["pay"] == "PAID")
    onway = sum(r["net"] + r["reserve"] for r in final if r["pay"] != "PAID")
    holds = {}
    for r in final:
        if r["kind"] == "RESERVE":
            h = holds.setdefault(r["reserve_id"] or r["order_id"], [0, 0])
            h[0] -= r["reserve"]
            h[1] = max(h[1], r["release_ts"])
    back = [h[1] for h in holds.values() if h[0] > 0 and h[1]]
    sold = {r[0] for r in c.execute(_ORDERS + " AND COALESCE(i.cancelled,0)=0 AND COALESCE(i.revenue,0)>0", (label,)).fetchall()}
    done = {r["order_id"] for r in final if r["kind"] == "ORDER" and r["sales"]} & sold
    waiting = ({r["order_id"] for r in rows if r["est"] and r["kind"] == "ORDER"} & sold) - done
    missing = len(sold) - len(done) - len(waiting)
    labels = {}
    for r in rows:
        labels[r["order_id"]] = labels.get(r["order_id"], 0) + r["cust_ship"] - r["shipping"]
    # TikTok charges the label in a row of its own, often days after the sale settled, so a settled order can wait for it too
    no_label = sum(1 for o in done | waiting if labels[o] <= 0)
    label = lines["cust_ship"] - lines["shipping"]
    have = state(c)
    return {"source": "tiktok", "lines": lines, "est_lines": est, "left": sum(r["net"] for r in rows),
            "paid": paid, "onway": onway, "reserve": -sum(r["reserve"] for r in final),
            "reserve_from": min(back) if back else 0, "reserve_to": max(back) if back else 0,
            "estimate": sum(r["net"] for r in rows if r["est"]),
            "label": {"cents": label, "waiting": no_label,
                      "known": "all" if _few(no_label, len(done) + len(waiting)) else "some" if label > 0 and no_label < len(done) + len(waiting) else "none"},
            "partial": not _few(missing, len(sold)),
            "loading": not _few(missing, len(sold)) and any(not have.get("full:" + str(x)) for x in {r["shop"] for r in rows}),
            "orders": {"settled": len(done), "estimated": len(waiting), "missing": missing}}


def whatnot_money(c, label):
    r = c.execute("SELECT SUM(w.sales) s, SUM(w.earnings) e, SUM(w.minutes) m, SUM(w.viewers) v, MAX(w.peak) p, "
                  "SUM(w.earnings IS NULL) waiting, COUNT(*) n FROM whatnot_show_stats w "
                  "JOIN whatnot_shows x ON x.show_id=w.show_id WHERE x.label=?", (label,)).fetchone()
    if not r or not r["n"]:
        return None
    out = {"source": "whatnot", "minutes": r["m"] or 0, "viewers": r["v"] or 0, "peak": r["p"] or 0, "left": None}
    if not r["waiting"]:
        out.update(left=r["e"], lines={"sales": r["s"], "other": r["e"] - r["s"]}, estimate=r["e"])
    return out


def _unit_costs(c, label):
    """What one unit of each product of this show costs us: {sku: dollars, 0 = no cost yet, None = it can't be right}.
    The product's own cost is the average over its supplier invoices. One above the retail price comes from an old
    fault in that average, so then the invoices themselves are asked."""
    mine = ("SELECT product_sku FROM show_product_map WHERE import_label=? UNION SELECT component_sku FROM show_kit WHERE import_label=?")
    paid = {r["sku"]: r["paid"] for r in c.execute(
        "SELECT m.sku, SUM(m.qty*m.unit_cost)/SUM(m.qty) paid FROM stock_moves m JOIN products p ON p.sku=m.sku "
        "WHERE m.qty>0 AND m.unit_cost>0 AND m.unit_cost<=p.retail_price AND m.sku IN (" + mine + ") GROUP BY m.sku", (label, label))}
    out = {}
    for p in c.execute("SELECT sku, COALESCE(avg_cost,0) cost, COALESCE(retail_price,0) retail FROM products WHERE sku IN (" + mine + ")", (label, label)):
        wrong = p["retail"] > 0 and p["cost"] > p["retail"]
        out[p["sku"]] = paid.get(p["sku"]) if wrong else p["cost"]
    return out


def product_cost(c, label, part_num):
    """Cost of what was sold in the show (not cancelled; giveaways count, they cost money too), from the product each
    sticker was scanned to. Every unit is either in `cents` and `known`, or counted in `missing` under the reason it isn't."""
    c.execute("CREATE TABLE IF NOT EXISTS show_kit(import_label TEXT, sticker_sku TEXT, part INTEGER DEFAULT 0, component_sku TEXT, qty INTEGER DEFAULT 1, "
              "added_by TEXT, added_at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(import_label, sticker_sku, part, component_sku))")
    maps, kits = {}, {}
    for m in c.execute("SELECT sticker_sku,part,product_sku,photo_url FROM show_product_map WHERE import_label=?", (label,)):
        maps.setdefault((m["sticker_sku"] or "").strip(), {})[int(m["part"] or 0)] = ((m["product_sku"] or "").strip(), bool(m["photo_url"]))
    for k in c.execute("SELECT sticker_sku,part,component_sku,qty FROM show_kit WHERE import_label=?", (label,)):
        kits.setdefault(((k["sticker_sku"] or "").strip(), int(k["part"] or 0)), {})[k["component_sku"]] = int(k["qty"] or 1)
    typed = {((r["sticker_sku"] or "").strip(), int(r["part"] or 0)): r["unit_cost"] or 0 for r in c.execute(
        "SELECT sticker_sku,part,unit_cost FROM live_sales WHERE import_label=? AND product_sku LIKE 'NOBC-%'", (label,))}
    costs = _unit_costs(c, label)
    out = {"cents": 0, "units": 0, "known": 0, "sold_cents": 0, "missing": dict.fromkeys(("unpicked", "unscanned", "photo", "no_cost", "wrong"), 0)}
    for r in c.execute("SELECT i.sku,i.product_name,i.quantity,i.revenue,COALESCE(s.status,'') status FROM shipment_items i JOIN shipments s "
                       "ON s.shipment_id=i.shipment_id WHERE s.import_label=? AND COALESCE(i.cancelled,0)=0 AND COALESCE(s.status,'')<>'cancelled'", (label,)).fetchall():
        st, q, part = (r["sku"] or "").strip(), r["quantity"] or 0, int(part_num(r["product_name"] or "") or 0)
        here = maps.get(st) or {}
        # Sticker numbers start over in every part, so another part's product is another product. Only when the line
        # or the scan doesn't say which part it is may the one product of that number stand in.
        if part not in here:
            named = {p for p, v in here.items() if v[0]}
            part = next(iter(named)) if len(named) == 1 and (part == 0 or 0 in named) else part
        sku, photo = here.get(part) or ("", False)
        out["units"] += q
        if sku.startswith("NOBC-"):
            each = [typed.get((st, part), 0)]
        elif sku:
            each = [None if costs.get(k, 0) is None else costs.get(k, 0) * n for k, n in {sku: 1, **(kits.get((st, part)) or {})}.items()]
        else:
            why = "photo" if photo else "unscanned" if r["status"] in ("picked", "packed", "shipped") else "unpicked"
            out["missing"][why] += q
            continue
        if None in each or min(each) <= 0:
            out["missing"]["wrong" if None in each else "no_cost"] += q
            continue
        out["known"] += q
        out["cents"] += q * sum(each) * 100
        out["sold_cents"] += cents(r["revenue"])
    out["cents"] = int(round(out["cents"]))
    return out


def counts(c, label):
    """Boxes of the show. Cancelled boxes and giveaway-only orders still marked as such are not work to do, so
    they are left out of the percentages. Rounded down: 100% means every box."""
    n = {r[0]: r[1] for r in c.execute("SELECT COALESCE(status,''),COUNT(*) FROM shipments WHERE import_label=? GROUP BY 1", (label,))}
    todo = sum(n.values()) - n.get("cancelled", 0) - n.get("giveaway", 0)
    packed = n.get("packed", 0) + n.get("shipped", 0)
    picked = packed + n.get("picked", 0)
    return {"boxes": todo, "picked": picked, "packed": packed,
            "pct_picked": 100 * picked // todo if todo else None, "pct_packed": 100 * packed // todo if todo else None}


NEVER_PAID = re.compile(r"overdue.*pay|pay.*overdue|atrasado.*pago|payment failed|unpaid|not paid", re.I)   # TikTok sends the reason in the buyer's language


def note_cancelled(c, rows):
    """Called with the cancelled rows of an uploaded file: keep each order's amount, and whether it was paid."""
    ensure(c)
    got = {}
    for n in rows:
        if n.get("order_id") and n.get("revenue") is not None:
            o = got.setdefault(n["order_id"], [0, None])
            o[0] += cents(n["revenue"])
            if n.get("paid_time") is not None:      # a file without that column (Whatnot): the reason decides
                o[1] = int(bool(n["paid_time"]))
    c.executemany("INSERT OR REPLACE INTO cancelled_orders(order_id,cents,paid) VALUES(?,?,?)", [(k, v[0], v[1]) for k, v in got.items()])


def sale_lines(c, label, parse_time=lambda s: None):
    """Every line sold in the show, each once: order, amount, when, and if it was cancelled, whether it had been paid."""
    out, active = [], set()
    for r in c.execute("""SELECT COALESCE(NULLIF(i.order_id,''),i.shipment_id) oid, COALESCE(i.revenue,0) rev, i.product_name name, i.created_time at,
                                 COALESCE(i.cancelled,0)=1 OR COALESCE(s.status,'')='cancelled' gone, i.cancel_reason why, x.cents was, x.paid paid
                          FROM shipment_items i JOIN shipments s ON s.shipment_id=i.shipment_id LEFT JOIN cancelled_orders x ON x.order_id=i.order_id
                          WHERE s.import_label=?""", (label,)):
        at = parse_time(r["at"])
        if at and re.match(r"\d+/\d+/\d{4} .*[AP]M", r["at"].strip()):
            at += timedelta(hours=3)        # TikTok's own file is on Pacific time, everything else here is Eastern
        out.append({"oid": r["oid"], "cents": cents(r["rev"]), "name": (r["name"] or "").strip(), "at": at, "gone": bool(r["gone"]),
                    "was": r["was"], "paid": r["paid"] if r["paid"] is not None else int(not NEVER_PAID.search(r["why"] or ""))})
        if not r["gone"]:
            active.add(r["oid"])
    for l in out:
        l["paid"] = 1 if not l["gone"] or l["oid"] in active else l["paid"]      # part of a paid order was cancelled
    return out


def totals(lines):
    """Sales, real cancellations, and orders the buyer never paid for: those were never sales."""
    t = {"cents": sum(l["cents"] for l in lines if not l["gone"]), "orders": len({l["oid"] for l in lines if not l["gone"] and l["cents"] > 0})}
    for key, paid in (("cancelled", 1), ("unpaid", 0)):
        worth = {}
        for l in lines:
            if l["gone"] and bool(l["paid"]) == bool(paid):
                worth[l["oid"]] = l["was"] if l["was"] is not None else worth.get(l["oid"], 0) + l["cents"]
        t.update({key + "_orders": len(worth), key + "_cents": sum(worth.values()), key + "_no_amount": sum(1 for v in worth.values() if not v)})
    return t


def sold(c, label, lines=None):
    """What the system itself knows at once, before TikTok settles anything."""
    ship = c.execute("SELECT SUM(COALESCE(shipping_fee,0)) FROM shipments WHERE import_label=? AND COALESCE(status,'')<>'cancelled'", (label,)).fetchone()[0]
    return dict(totals(sale_lines(c, label) if lines is None else lines), cust_ship=cents(ship))


def parts(lines, part_num):
    """A TikTok live goes on air in parts, each selling under its own product name. Empty when there is only one,
    or when the names are real products and not parts."""
    by = {}
    for l in lines:
        by.setdefault(l["name"], []).append(l)
    by = {n: ls for n, ls in by.items() if any(l["cents"] > 0 and not l["gone"] for l in ls)}
    if not 2 <= len(by) <= 10:
        return []
    nums = [part_num(n) for n in by]
    plain = all(nums) and len(set(nums)) == len(nums)
    out = []
    for n, ls in by.items():
        at = [l["at"] for l in ls if l["at"] and l["cents"] > 0 and not l["gone"]]
        t = totals(ls)
        out.append({"name": "Part %d" % part_num(n) if plain else n or "No name", "num": part_num(n), "start": min(at) if at else None, "end": max(at) if at else None,
                    "sec": on_air(at), **{k: t[k] for k in ("cents", "orders", "cancelled_orders", "unpaid_orders")}})
    return sorted(out, key=lambda p: (p["num"], p["name"]) if plain else (p["start"] is None, str(p["start"])))


PICK_ACTS = ("item_picked", "item_scanned", "item_photo", "item_skipped_nobarcode", "picked")


def pick_time(c, label):
    """Net picking time, all pickers added up: for each step of a pick, the time since the same person's
    previous step, unless that gap is a break (same limit as packing). Steps on other shows and packing
    are read too, so time spent on them is never counted here. An order somebody only looked at doesn't count."""
    span = c.execute("""SELECT MIN(e.at),MAX(e.at) FROM order_events e JOIN shipments s ON s.shipment_id=e.shipment_id
                        WHERE s.import_label=? AND e.action IN (%s)""" % ",".join("?" * len(PICK_ACTS)), (label,) + PICK_ACTS).fetchone()
    if not span[0]:
        return None
    mine = {r[0] for r in c.execute("SELECT shipment_id FROM shipments WHERE import_label=?", (label,))}
    lo = (datetime.fromisoformat(span[0]) - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
    ev = c.execute("SELECT shipment_id sid,at,COALESCE(actor,'') who,action FROM order_events WHERE at BETWEEN ? AND ? AND action IN (%s) "
                   "ORDER BY who,at,id" % ",".join("?" * (len(PICK_ACTS) + 3)),
                   (lo, span[1]) + PICK_ACTS + ("opened", "pack_started", "packed")).fetchall()
    worked = {(e["who"], e["sid"]) for e in ev if e["action"] in PICK_ACTS}
    sec, people, boxes, prev = 0, set(), set(), None
    for e in ev:
        if e["action"] == "opened" and (e["who"], e["sid"]) not in worked:
            continue
        at = datetime.fromisoformat(e["at"])
        if e["sid"] in mine and e["action"] not in ("pack_started", "packed"):
            gap = (at - prev[1]).total_seconds() if prev and prev[0] == e["who"] else 0
            sec += gap if gap <= pack_pace.BREAK_SEC else 0
            people.add(e["who"])
            if e["action"] in PICK_ACTS:
                boxes.add(e["sid"])
        prev = (e["who"], at)
    return {"sec": round(sec), "boxes": len(boxes), "sec_per_box": round(sec / len(boxes)) if boxes else None, "pickers": len(people)}


def pack_time(events, codes):
    """Net packing time: the hours packers really spent on this show's boxes, all packers added up,
    breaks left out. Same rule as the Packing Pace screen (see pack_pace.boxes)."""
    ev = [e for e in events if e["trk"] in codes]
    if not ev:
        return None
    n, sec = sum(e["box"] for e in ev), sum(e["sec"] for e in ev)
    return {"sec": round(sec), "boxes": n, "sec_per_box": round(sec / n) if n else None,
            "packers": len({e["worker"] for e in ev}), "days": len({e["at"].date() for e in ev}),
            "first": min(e["at"] for e in ev), "last": max(e["at"] for e in ev)}


def log_rows(rows, since):
    lo = since.strftime("%Y-%m-%d")
    return pack_pace.boxes(r for r in rows if (r.get("date") or "") >= lo and (r.get("date") or "")[:2] == "20")


OFF_AIR = 45 * 60         # no sale for this long means the live was off


def on_air(times):
    """First to last sale, without the stretches nothing was sold."""
    t = sorted(times)
    gaps = [(b - a).total_seconds() for a, b in zip(t, t[1:])]
    return int(sum(g for g in gaps if g <= OFF_AIR) or sum(gaps))


def live_window(times, sessions, rooms, whatnot_min=0):
    """When the show was on air. Exact from TikTok's session list (same room id, or a session that covers
    most of the sales); Whatnot gives the minutes; otherwise first to last sale, which is a little short."""
    first, last = (min(times), max(times)) if times else (None, None)
    hit = [s for s in sessions if s["id"] in rooms and s["end"] > s["start"]]
    if not hit and times:
        a, b = first.timestamp(), last.timestamp()
        over = lambda s: min(b, s["end"]) - max(a, s["start"])
        best = max((s for s in sessions if s["end"] > s["start"]), key=over, default=None)
        if best and b > a and over(best) >= .6 * (b - a):
            hit = [best]
    if hit:
        s, e = min(h["start"] for h in hit), max(h["end"] for h in hit)
        return {"sec": sum(h["end"] - h["start"] for h in hit), "source": "tiktok", "ids": [h["id"] for h in hit],
                "start": datetime.fromtimestamp(s), "end": datetime.fromtimestamp(e)}
    if whatnot_min:
        return {"sec": whatnot_min * 60, "source": "whatnot", "ids": [], "start": first, "end": last}
    if times and last > first:
        return {"sec": on_air(times), "source": "sales", "ids": [], "start": first, "end": last}
    return None


def profit(money, cost):
    """Left after the platform, less product cost. `exact` only when every unit has a cost and every
    order has figures; while a cost is missing the real profit can only be lower (`at_most`)."""
    if not money or money.get("left") is None or not cost["units"] or money.get("partial"):
        return None             # the cost of every unit against the money of some orders is no profit
    gap = cost["units"] - cost["known"]
    return {"cents": money["left"] - cost["cents"], "missing_units": gap,
            "at_most": gap > 0 or (money.get("label") or {"known": "all"})["known"] != "all",
            "final": gap == 0 and not money.get("estimate") and not (money.get("orders") or {}).get("missing")}


def build(c, label, log=(), sessions=(), part_num=lambda n: 0, parse_time=lambda s: None):
    """Everything the admin section shows for one live, or None when there is no such show."""
    ensure(c)
    s = c.execute("SELECT MIN(imported_at) at, MAX(platform) platform, COUNT(*) n FROM shipments WHERE import_label=?", (label,)).fetchone()
    if not s["n"]:
        return None
    lines = sale_lines(c, label, parse_time)
    # free samples are ordered around the clock, so they say nothing about when the live was on
    times = [l["at"] for l in lines if l["at"] and l["cents"] > 0] or [l["at"] for l in lines if l["at"]]
    def ask(q):
        try:
            return c.execute(q, (label,)).fetchall()
        except Exception:       # a company that never used that platform has no such table
            return []
    wn = whatnot_money(c, label) if ask("SELECT 1 FROM whatnot_shows WHERE label=? LIMIT 1") else None
    money = tiktok_money(c, label) or (wn if wn and wn["left"] is not None else None)
    live = live_window(times, sessions, {str(r[0]) for r in ask("SELECT room_id FROM tiktok_rooms WHERE label=?")}, (wn or {}).get("minutes", 0))
    codes = {x for r in c.execute("SELECT tracking_code,shipment_id FROM shipments WHERE import_label=?", (label,)) for x in r if x}
    since = min(times) if times else datetime.fromisoformat(str(s["at"])[:19])
    pack = pack_time(log_rows(log, since - timedelta(days=1)), codes)
    cost = product_cost(c, label, part_num)
    boxes, sale = counts(c, label), sold(c, label, lines)
    split = parts(lines, part_num) if s["platform"] == "tiktok" else []
    after = None
    if live and live["end"] and pack and boxes["boxes"] and boxes["packed"] == boxes["boxes"] and pack["last"] > live["end"]:
        after = int((pack["last"] - live["end"]).total_seconds())
    back = ask("SELECT COUNT(*) FROM return_cases WHERE import_label=? AND COALESCE(voided,0)=0")
    d = {"show": label, "platform": s["platform"], "sold": sale, "parts": split, "boxes": boxes, "live": live, "pick": pick_time(c, label), "pack": pack,
         "money": money, "cost": cost, "profit": profit(money, cost), "last_box_after": after, "returns": back[0][0] if back else 0}
    for part, keys in [(live, ("start", "end")), (pack, ("first", "last"))] + [(p, ("start", "end")) for p in split]:
        for k in keys if part else ():
            part[k] = part[k].isoformat(timespec="minutes") if part[k] else None
    return d
