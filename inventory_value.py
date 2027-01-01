"""Stock on hand in units and money, for the Inventory screen.

Pure SQL over the products table, no Flask, so the arithmetic can be tested on its own.
app.py opens the company's database, checks the role and serves the result.

How the money is counted, so the total never claims more than the data supports:
  * only units physically on hand count. A product below zero adds 0, it never cancels out
    another product's stock; it is reported on its own instead;
  * value at cost = units x average cost, and only for products that HAVE a cost. Units with no
    cost are counted and shown next to the total, never silently valued at $0;
  * the same rule holds for the value at target price and at MSRP;
  * archived products are left out.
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

# Filters that point at what makes the total wrong. Added to the screen's existing chips.
BUCKETS = {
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
