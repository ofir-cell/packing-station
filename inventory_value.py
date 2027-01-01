"""Stock on hand in units and money, and what came in and went out, for the Inventory screen.

Pure SQL over the products table, no Flask, so the arithmetic can be tested on its own.
app.py opens the company's database, checks the role and serves the result.

How the money is counted, so the total never claims more than the data supports:
  * only units physically on hand count. A product below zero adds 0, it never cancels out
    another product's stock; it is reported on its own instead;
  * value at cost = units x average cost, and only for products that HAVE a cost. Units with no
    cost are counted and shown next to the total, never silently valued at $0;
  * the same rule holds for the value at target price and at MSRP;
  * archived products are left out.

Came in / went out are read from the stock history (stock_moves), which every receipt, pick and
correction writes to, so the three numbers can be checked against each other:
      in stock = came in - went out + counts and corrections
"""
from datetime import datetime, timedelta

ACTIVE = "COALESCE(archived,0)=0"
_OH, _COST = "COALESCE(on_hand,0)", "COALESCE(avg_cost,0)"
_NAME = "LOWER(TRIM(COALESCE(name,'')))||'|'||LOWER(TRIM(COALESCE(variant_name,'')))"
NO_CATEGORY = "__none__"

# Same barcode, or same name + variant, on more than one active product.
DUPES = ("(TRIM(COALESCE(barcode,''))<>'' AND barcode IN (SELECT barcode FROM products WHERE " + ACTIVE +
         " AND TRIM(COALESCE(barcode,''))<>'' GROUP BY barcode HAVING COUNT(*)>1))"
         " OR (TRIM(COALESCE(name,''))<>'' AND " + _NAME + " IN (SELECT " + _NAME + " FROM products WHERE " + ACTIVE +
         " AND TRIM(COALESCE(name,''))<>'' GROUP BY 1 HAVING COUNT(*)>1))")

# What a row of the stock history is, by its note. A sale is listed first: nearly every row is one.
_NOTE = "COALESCE(note,'')"
def _any(*starts): return "(" + " OR ".join(_NOTE + " LIKE '" + x + "%'" for x in starts) + ")"
WENT_OUT = _any("sale ", "bundle sale ", "live sale", "live reconcile", "unpacked", "unpicked", "cancelled", "stock-model switch")
CHANGED = _any("manual adjustment", "stock take", "return restock", "set by ", "set to ")
ON_INVOICE = "(po_id IS NOT NULL OR " + _any("PDF PO import", "PO receive") + ")"
KIND = "CASE WHEN " + WENT_OUT + " THEN 'out' WHEN qty<=0 OR " + CHANGED + " THEN 'change' ELSE 'in' END"
_CODE = "TRIM(COALESCE(barcode,''))"
SCANNABLE = "(LENGTH(" + _CODE + ") BETWEEN 8 AND 14 AND " + _CODE + " NOT GLOB '*[^0-9]*')"

# Filters that point at what makes the total wrong. Added to the screen's existing chips.
BUCKETS = {
    # Came in on an invoice that printed no barcode: a picker's scan can't find it, so its sales
    # land on a second product and this one never goes down.
    "noscan":   "NOT " + SCANNABLE + " AND sku IN (SELECT sku FROM stock_moves WHERE qty>0 AND " + ON_INVOICE + ")",
    "nocost":   _OH + ">0 AND " + _COST + "<=0",
    "negative": _OH + "<0",
    "dupes":    DUPES,
}
BANDS = {
    "0-5":   _COST + ">0 AND " + _COST + "<5",
    "5-15":  _COST + ">=5 AND " + _COST + "<15",
    "15-40": _COST + ">=15 AND " + _COST + "<40",
    "40-":   _COST + ">=40",
}
VALUE_SORT = "CASE WHEN " + _OH + ">0 THEN " + _OH + "*" + _COST + " ELSE 0 END"


def narrow(category="", band=""):
    """(sql, args) to AND onto a products query. Unknown values are ignored."""
    sql, args = "", []
    category = (category or "").strip()
    if category == NO_CATEGORY:
        sql += " AND TRIM(COALESCE(category,''))=''"
    elif category:
        sql += " AND LOWER(TRIM(COALESCE(category,'')))=LOWER(?)"
        args.append(category)
    if band in BANDS:
        sql += " AND (" + BANDS[band] + ")"
    return sql, args


def summary(c, where, args, money):
    """Totals for the products matched by `where`. money=False leaves every dollar figure out."""
    def units(col): return "SUM(CASE WHEN " + _OH + ">0 AND COALESCE(" + col + ",0)>0 THEN on_hand ELSE 0 END)"
    def value(col): return "SUM(CASE WHEN " + _OH + ">0 AND COALESCE(" + col + ",0)>0 THEN on_hand*" + col + " ELSE 0 END)"
    r = c.execute("SELECT COUNT(*) products,"
                  " SUM(CASE WHEN " + _OH + ">0 THEN 1 ELSE 0 END) in_stock,"
                  " SUM(CASE WHEN " + _OH + ">0 THEN on_hand ELSE 0 END) units,"
                  " SUM(CASE WHEN " + _OH + "<0 THEN 1 ELSE 0 END) below,"
                  " SUM(CASE WHEN " + _OH + "<0 THEN -on_hand ELSE 0 END) below_units,"
                  " SUM(CASE WHEN " + BUCKETS["nocost"] + " THEN 1 ELSE 0 END) nocost, "
                  + ", ".join("%s %s_units, %s %s_value" % (units(col), k, value(col), k)
                              for k, col in (("cost", "avg_cost"), ("target", "target_price"), ("msrp", "retail_price")))
                  + " FROM products WHERE " + where, args).fetchone()
    n = {k: r[k] or 0 for k in r.keys()}
    out = {k: int(n[k]) for k in ("products", "in_stock", "units", "below", "below_units", "nocost")}
    out["nocost_units"] = out["units"] - int(n["cost_units"])
    if money:
        for k in ("cost", "target", "msrp"):
            out[k] = {"value": round(n[k + "_value"], 2), "units": int(n[k + "_units"])}
    return out


def categories(c):
    """[{name, products, units}] of the active products, biggest first; name '' = no category."""
    rows = c.execute("SELECT MIN(TRIM(COALESCE(category,''))) name, COUNT(*) products,"
                     " SUM(CASE WHEN " + _OH + ">0 THEN on_hand ELSE 0 END) units"
                     " FROM products WHERE " + ACTIVE +
                     " GROUP BY LOWER(TRIM(COALESCE(category,''))) ORDER BY units DESC, products DESC LIMIT 200").fetchall()
    return [{"name": r["name"] or "", "products": r["products"], "units": int(r["units"] or 0)} for r in rows]


def counted_since(c, days=30, now=None):
    """How many products now in stock had a stock take in the last `days` days."""
    since = ((now or datetime.now()) - timedelta(days=days)).strftime("%Y-%m-%d")
    return c.execute("SELECT COUNT(*) n FROM products WHERE " + ACTIVE + " AND " + _OH + ">0 AND sku IN"
                     " (SELECT sku FROM stock_moves WHERE note LIKE 'stock take%' AND moved_at>=?)", (since,)).fetchone()["n"]


def in_out(c, skus):
    """{sku: (came in, went out)} for the products on one page."""
    skus = list(skus)[:500]
    if not skus: return {}
    return {r["sku"]: (int(r["i"] or 0), int(-(r["o"] or 0))) for r in c.execute(
        "SELECT sku, SUM(CASE WHEN k='in' THEN qty ELSE 0 END) i, SUM(CASE WHEN k='out' THEN qty ELSE 0 END) o FROM"
        " (SELECT sku, qty, " + KIND + " k FROM stock_moves WHERE sku IN (" + ",".join("?" * len(skus)) + ")) GROUP BY sku", skus)}


def flow(c, where, args, money):
    """Came in, went out and what is left, for the products matched by `where`. Adds up by design:
    came_in - went_out + never_in + other = units, where never_in is what went out of products that
    have less than nothing left, and other is counts and corrections."""
    r = c.execute("SELECT SUM(CASE WHEN k='in' THEN qty END) i, SUM(CASE WHEN k='in' AND inv THEN qty END) v,"
                  " SUM(CASE WHEN k='in' THEN qty*cost END) m, SUM(CASE WHEN k='out' THEN qty END) o, MIN(at) since FROM"
                  " (SELECT qty, COALESCE(unit_cost,0) cost, " + KIND + " k, " + ON_INVOICE + " inv, moved_at at FROM stock_moves"
                  " WHERE sku IN (SELECT sku FROM products WHERE " + where + "))", args).fetchone()
    s = summary(c, where, args, False)
    out = {"came_in": int(r["i"] or 0), "on_invoices": int(r["v"] or 0), "went_out": int(-(r["o"] or 0)),
           "units": s["units"], "never_in": s["below_units"], "since": (r["since"] or "")[:10]}
    out["other"] = out["units"] - out["came_in"] + out["went_out"] - out["never_in"]
    if money: out["came_in_cost"] = round(r["m"] or 0, 2)
    return out


_OPEN = ("COALESCE(o.status,'') NOT IN ('received','cancelled') AND COALESCE(i.qty_ordered,0)>COALESCE(i.qty_received,0)")


def waiting_units(c):
    """Goods on an invoice that was sent for approval, or a purchase order not received yet."""
    r = c.execute("SELECT COUNT(DISTINCT o.id) n, SUM(i.qty_ordered-COALESCE(i.qty_received,0)) u FROM purchase_orders o"
                  " JOIN po_items i ON i.po_id=o.id WHERE " + _OPEN).fetchone()
    return {"invoices": r["n"] or 0, "units": int(r["u"] or 0)}


def waiting(c, limit=50):
    return [dict(r) for r in c.execute(
        "SELECT o.id, o.status, o.supplier, o.created_at at, o.created_by who, COUNT(*) lines,"
        " SUM(i.qty_ordered-COALESCE(i.qty_received,0)) units FROM purchase_orders o JOIN po_items i ON i.po_id=o.id"
        " WHERE " + _OPEN + " GROUP BY o.id ORDER BY o.id DESC LIMIT ?", (limit,))]


def invoices(c, limit=60):
    """The latest invoices that went into stock, newest first, each with its lines. One import
    writes its lines one after the other, so a pause or another person starts a new invoice."""
    rows = c.execute("SELECT m.id, m.sku, m.qty, COALESCE(m.unit_cost,0) cost, m.po_id, m.moved_at at, m.moved_by who,"
                     " p.name, p.variant_name variant, COALESCE(p.on_hand,0) left_now, COALESCE(p.archived,0) archived"
                     " FROM stock_moves m LEFT JOIN products p ON p.sku=m.sku"
                     " WHERE m.qty>0 AND " + ON_INVOICE.replace("po_id", "m.po_id").replace("note", "m.note") +
                     " ORDER BY m.id DESC LIMIT 6000").fetchall()
    out, last = [], None
    for r in rows:
        try: t = datetime.fromisoformat((r["at"] or "").replace("T", " "))
        except ValueError: t = None
        same = last and last["po"] == r["po_id"] and last["who"] == r["who"] and (
            r["po_id"] is not None or (t and last["t"] and abs((last["t"] - t).total_seconds()) <= 4))
        if not same:
            if len(out) == limit: break
            last = {"po": r["po_id"], "who": r["who"]}
            out.append({"at": r["at"], "who": r["who"], "po": r["po_id"], "units": 0, "cost": 0.0, "lines": []})
        last["t"] = t; d = out[-1]
        d["units"] += r["qty"]; d["cost"] = round(d["cost"] + r["qty"] * r["cost"], 2)
        d["lines"].insert(0, {"sku": r["sku"], "name": r["name"] or r["sku"], "variant": r["variant"] or "", "qty": r["qty"],
                              "left": r["left_now"], "archived": bool(r["archived"])})
    return out


def past_orders(c, part_of):
    """Units in boxes that left and were never taken off stock, by reason. Reads only. Shows that
    were scanned live are counted against their CSV instead, so they are left out."""
    live = {r[0] for r in c.execute("SELECT DISTINCT import_label FROM live_sales WHERE COALESCE(source,'live')='live'")}
    named = {(r[0], (r[1] or "").strip(), r[2] or 0) for r in c.execute("SELECT DISTINCT import_label,sticker_sku,part FROM live_sales WHERE source='cleanup_old'")}
    exact, by = {}, {}
    for r in c.execute("SELECT import_label,sticker_sku,part,product_sku FROM show_product_map WHERE COALESCE(product_sku,'')<>''"):
        k = (r[0], (r[1] or "").strip()); exact[k + (r[2],)] = r[3]; by.setdefault(k, set()).add(r[3])
    kits = {}
    for r in c.execute("SELECT import_label,sticker_sku,part,component_sku FROM show_kit"):
        kits.setdefault((r[0], (r[1] or "").strip(), r[2] or 0), set()).add(r[3])
    out = {k: {"units": 0, "products": set()} for k in ("matched", "bundle_first", "no_product")}
    for r in c.execute("SELECT s.import_label l, i.sku, i.product_name n, COALESCE(i.quantity,1) q, COALESCE(i.depleted_qty,0) dq, i.depleted_sku d"
                       " FROM shipment_items i JOIN shipments s ON s.shipment_id=i.shipment_id"
                       " WHERE COALESCE(i.cancelled,0)=0 AND COALESCE(s.import_label,'')<>'' AND s.status IN ('packed','shipped')"
                       " AND (COALESCE(i.depleted_qty,0)=0 OR i.depleted_sku='**KIT**')"):
        if r["l"] in live: continue
        st = (r["sku"] or "").strip(); part = part_of(r["n"] or "") or 0
        cand = by.get((r["l"], st), ())
        sku = exact.get((r["l"], st, part)) or (next(iter(cand)) if len(cand) == 1 else "")
        if sku.startswith("NOBC-") or (r["l"], st, part) in named: continue
        if r["d"] == "**KIT**" and r["dq"]:
            if not sku or sku in kits.get((r["l"], st, part), ()): continue
            k = "bundle_first"
        else: k = "matched" if sku else "no_product"
        out[k]["units"] += r["q"]
        if sku: out[k]["products"].add(sku)
    return {k: {"units": v["units"], "products": len(v["products"])} for k, v in out.items()}
