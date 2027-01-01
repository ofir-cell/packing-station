"""Read-only questions about stock: products, supplier invoices, movements, pick scans, packed lines.

Runs on a core.Reader, so the same guarantees hold: databases opened read only, one workspace's
files, a time limit on every question. Costs and stock value ARE returned here, because the
connector only ever serves a workspace ADMIN (re-checked on every call), the role that sees them
in the app. Buyers are still never selected, and free-text notes on purchase orders are left out.

Stock value, came in and went out come from ``inventory_value``, the same module the Inventory
screen uses, so Claude and the screen can't give two different totals.

Large tables: totals are computed by SQLite, rows come in pages (``next_cursor``), and the log
tables are entered by date through their id, so "last week" never reads the whole history.
Plain Python + sqlite3: testable without booting the app.
"""
import re
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta

import inventory_value as iv

from .core import _D, ToolError, _day, _tool, check_args, clean

PAGE, MAX_PAGE = 100, 500
_IMPORT_GAP = 4             # seconds between two lines of one invoice import (as in inventory_value)

# These tables mix 'YYYY-MM-DD HH:MM:SS' (SQLite's clock, UTC) with 'YYYY-MM-DDTHH:MM:SS' (local).
def _local(col):
    return "CASE WHEN %s LIKE '%%T%%' THEN REPLACE(%s,'T',' ') ELSE datetime(%s,'localtime') END" % (col, col, col)


_N = "COALESCE(note,'')"
REASON = ("CASE WHEN {n} LIKE 'sale resync reset%' OR {n} LIKE 'stock-model switch%' THEN 'recalculation'"
          " WHEN {n} LIKE 'sale re-map restore%' OR {n} LIKE 'unpicked%' OR {n} LIKE 'unpacked%' OR {n} LIKE 'cancelled%'"
          " OR {n} LIKE 'live sale undo%' THEN 'back_on_shelf'"
          " WHEN {n} LIKE 'bundle sale%' THEN 'bundle_product_sold'"
          " WHEN {n} LIKE 'sale picked%' THEN 'sold_at_pick' WHEN {n} LIKE 'sale %' THEN 'sold_at_pack'"
          " WHEN {n} LIKE 'live sale%' THEN 'sold_in_live_scan' WHEN {n} LIKE 'live reconcile%' THEN 'live_file_true_up'"
          " WHEN po_id IS NOT NULL OR {n} LIKE 'PDF PO import%' OR {n} LIKE 'PO receive%' THEN 'supplier_invoice'"
          " WHEN {n} LIKE 'set to the invoice%' THEN 'set_to_invoice'"
          " WHEN {n} LIKE 'CSV import%' OR {n} LIKE 'set by CSV%' THEN 'catalog_file'"
          " WHEN {n} LIKE 'manual adjustment%' THEN 'manual' WHEN {n} LIKE 'stock take%' THEN 'stock_take'"
          " WHEN {n} LIKE 'return restock%' THEN 'customer_return' ELSE 'other' END").format(n=_N)
REASONS = ["supplier_invoice", "set_to_invoice", "catalog_file", "sold_at_pick", "sold_at_pack", "bundle_product_sold",
           "sold_in_live_scan", "live_file_true_up", "back_on_shelf", "recalculation", "manual", "stock_take",
           "customer_return", "other"]
_NOTE_LIVE = re.compile(r"^[^(]*\((.*)\)$", re.S)      # every sale note ends with "(<live name>)"

# What a picker did with one order line, from the order history.
PICK = ("CASE WHEN action='item_scanned' AND detail LIKE '%(bundle)' THEN 'bundle_first_scan'"
        " WHEN action='item_scanned' THEN 'scanned' WHEN action='item_skipped_nobarcode' THEN 'no_barcode_skip'"
        " WHEN action='item_photo' AND detail LIKE '%bundle%(no barcode%' THEN 'bundle_photo'"
        " WHEN action='item_photo' AND detail LIKE '%(no barcode, bundle)' THEN 'bundle_photo'"
        " WHEN action='item_photo' THEN 'photo' WHEN action='item_picked' THEN 'ticked_by_hand'"
        " WHEN action='item_unpicked' THEN 'unpicked' END")
PICKS = ["scanned", "bundle_first_scan", "no_barcode_skip", "photo", "bundle_photo", "ticked_by_hand", "unpicked"]
_PICK_ACTIONS = "('item_scanned','item_skipped_nobarcode','item_photo','item_picked','item_unpicked')"

LINK = ("CASE action WHEN 'pick_scan' THEN 'scanned' WHEN 'bundle+' THEN 'bundle_product' WHEN 'bundle+photo' THEN 'bundle_photo'"
        " WHEN 'bundle-' THEN 'bundle_product_removed' WHEN 'cost_only' THEN 'cost_typed_no_product' ELSE 'matched_by_hand' END")
LINKS = ["scanned", "bundle_product", "bundle_photo", "bundle_product_removed", "cost_typed_no_product", "matched_by_hand"]

# Staff actions that explain a change in stock or a live that is gone. Nothing else from the log is shown.
_AUDIT = ("show.delete", "show.rename", "shipments.import", "shipments.fix_giveaway", "shipment.revert", "products.combine",
          "inventory.purge_tracking_junk", "po.approve", "stock.receive", "scanit.cost")

_LIMIT = {"type": "integer", "minimum": 1, "maximum": MAX_PAGE, "description": "Rows per page, default %d." % PAGE}
_CUR = {"type": "string", "description": "next_cursor from the previous page, with the same other arguments."}
_LIVE = {"type": "string", "description": "Only lives whose name contains this."}
_ANY_D = {"type": "string", "description": "Date, YYYY-MM-DD. Any length of period."}


def _by(*names):
    return {"type": "string", "enum": list(names), "description": "Totals per this instead of single rows."}


TOOLS = [
    _tool("get_inventory_summary", "Inventory: totals",
          "Start here for stock. Units and value now, what came in and went out and why, products below zero, without cost or "
          "without a scannable barcode, invoices still waiting, and since when each history exists."),
    _tool("list_inventory_products", "Inventory: products",
          "Products with SKU, barcode, units now, cost, prices, came in, went out and how many order stickers were scanned to "
          "them. Search, filter and sort; paged.",
          {"search": {"type": "string", "description": "Words from the name, a SKU or a barcode."},
           "show": {"type": "string", "enum": ["all", "in_stock", "below_zero", "no_cost", "invoice_without_barcode", "duplicates", "archived"]},
           "sort": {"type": "string", "enum": ["value", "units", "lowest", "name", "sku"], "description": "Default value."},
           "limit": _LIMIT, "cursor": _CUR}),
    _tool("list_stock_moves", "Inventory: movements",
          "Every change in stock with its reason, time, person, live and unit cost. Totals or single rows. Default: last 7 days, "
          "or the whole history when a product is given.",
          {"product": {"type": "string", "description": "Exact SKU or barcode."},
           "reason": {"type": "string", "enum": REASONS}, "from_date": _ANY_D, "to_date": _ANY_D,
           "group_by": _by("product", "reason", "day", "month", "live", "person"), "limit": _LIMIT, "cursor": _CUR}),
    _tool("list_supplier_invoices", "Inventory: supplier invoices",
          "Supplier invoices: when, who, lines, units, cost and whether they are in stock or still waiting. Give one reference "
          "to get its lines.",
          {"invoice": {"type": "string", "description": "A reference from this list, to see its lines."},
           "state": {"type": "string", "enum": ["all", "in_stock", "waiting"]},
           "from_date": _ANY_D, "to_date": _ANY_D, "limit": _LIMIT, "cursor": _CUR}),
    _tool("list_picks", "Picking: how items were picked",
          "What pickers did, line by line or in totals: barcode scans, no-barcode skips, photos, bundles, ticks by hand, undone "
          "picks. Includes picks of lives deleted since. Default: last 7 days.",
          {"kind": {"type": "string", "enum": PICKS}, "live": _LIVE, "from_date": _ANY_D, "to_date": _ANY_D,
           "group_by": _by("kind", "day", "month", "live", "person"), "limit": _LIMIT, "cursor": _CUR}),
    _tool("list_scanned_products", "Picking: which product was scanned",
          "Which catalog product each order sticker was scanned or matched to, every product of a bundle included. Kept even when "
          "the live is deleted. Default: last 7 days, or the whole history when a product is given.",
          {"product": {"type": "string", "description": "Exact SKU or barcode."}, "kind": {"type": "string", "enum": LINKS},
           "live": _LIVE, "from_date": _ANY_D, "to_date": _ANY_D,
           "group_by": _by("product", "kind", "day", "month", "live", "person"), "limit": _LIMIT, "cursor": _CUR}),
    _tool("list_packed_lines", "Packed order lines and their stock",
          "Lines of packed or shipped orders: item, product it is linked to, and whether it came off stock. Totals or single "
          "rows. No buyer details. Default: last 7 days by packing day.",
          {"stock": {"type": "string", "enum": ["all", "taken_off", "linked_not_taken", "no_product"]}, "live": _LIVE,
           "from_date": _ANY_D, "to_date": _ANY_D, "group_by": _by("product", "live", "day", "month", "person", "item_name"),
           "limit": _LIMIT, "cursor": _CUR}),
    _tool("list_inventory_changes", "Deleted lives and other staff actions",
          "Staff actions that explain stock: lives deleted (with the stock they had taken and given back), renamed or loaded, "
          "products combined, invoices approved, costs changed. Default: last 90 days.",
          {"action": {"type": "string", "enum": list(_AUDIT)}, "from_date": _ANY_D, "to_date": _ANY_D, "limit": _LIMIT, "cursor": _CUR}),
]
_METHODS = {"get_inventory_summary": "summary", "list_inventory_products": "products", "list_stock_moves": "moves",
            "list_supplier_invoices": "invoices", "list_picks": "picks", "list_scanned_products": "links",
            "list_packed_lines": "packed", "list_inventory_changes": "changes"}
NAMES = frozenset(_METHODS)
INSTRUCTIONS = (" Stock: call get_inventory_summary first. The catalog and its stock belong to the whole workspace and are not "
                "split by business. Ask for totals (group_by) before rows, and send one question at a time. Tables come as columns "
                "plus rows. History can be partial: each summary says since when it exists.")


def part_num(name):
    """The Part number in an order line's name, 0 when there is none (same rule as the app's)."""
    m = re.search(r"Part\s*(\d+)", name or "", re.I)
    return int(m.group(1)) if m else 0


def _money(x):
    return round(float(x or 0), 2)


def _table(columns, rows):
    return {"columns": columns, "rows": rows}


class Inventory:
    def __init__(self, reader):
        self.rd = reader
        self.c = reader._db(reader._ship_path)
        self.c.create_function("part_num", 1, part_num, deterministic=True)

    # ── plumbing ─────────────────────────────────────────────────────────────────
    def run(self, fn, missing=None):
        """Time limit as a sentence the caller can act on; a table this workspace never used reads as empty."""
        try:
            return fn()
        except sqlite3.OperationalError as e:
            if "interrupted" in str(e):
                raise ToolError("That question took too long. Ask for a shorter period or for totals.")
            if "no such table" in str(e) and missing is not None:
                return missing
            raise

    def q(self, sql, args=()):
        return self.run(lambda: self.c.execute(sql, args).fetchall(), [])

    def _period(self, args, default_days):
        """(first day, last day) or (None, None) for everything."""
        to = _day(args["to_date"], "to_date") if args.get("to_date") else None
        frm = _day(args["from_date"], "from_date") if args.get("from_date") else None
        if not frm and default_days:
            frm = (to or date.today()) - timedelta(days=default_days - 1)
        if frm and to and frm > to:
            raise ToolError("from_date is after to_date.")
        return frm, to

    def _id_at(self, table, col, day):
        """First id written on or after a day, by halving: these logs only ever grow, so ids follow time."""
        r = self.q("SELECT MIN(id) a, MAX(id) b FROM %s" % table)
        if not r or r[0]["a"] is None:
            return 0
        lo, hi, want = r[0]["a"], r[0]["b"] + 1, day.isoformat()
        while lo < hi:
            mid = (lo + hi) // 2
            row = self.q("SELECT id, COALESCE(%s,'') t FROM %s WHERE id>=? ORDER BY id LIMIT 1" % (col, table), (mid,))
            if not row or row[0]["t"] >= want:
                hi = mid
            else:
                lo = row[0]["id"] + 1
        return lo

    def _log_where(self, table, col, frm, to, alias=""):
        """Date filter for a log table: a wide id range first (fast), then the exact local day."""
        sql, args = [], []
        if frm:
            sql += [alias + "id>=?", "(%s)>=?" % _local(alias + col)]
            args += [self._id_at(table, col, frm - timedelta(days=1)), frm.isoformat()]
        if to:
            sql += [alias + "id<?", "(%s)<?" % _local(alias + col)]
            args += [self._id_at(table, col, to + timedelta(days=2)), (to + timedelta(days=1)).isoformat()]
        return sql, args

    @staticmethod
    def _limit(args):
        n = args.get("limit", PAGE)
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= MAX_PAGE:
            raise ToolError("limit must be 1 to %d." % MAX_PAGE)
        return n

    @staticmethod
    def _cursor(args):
        s = str(args.get("cursor") or "0")
        if not s.isdigit() or len(s) > 15:
            raise ToolError("Unknown cursor.")
        return int(s)

    @staticmethod
    def _choice(args, key, allowed, default=None):
        v = args.get(key) or default
        if v is not None and v not in allowed:
            raise ToolError("%s must be one of: %s." % (key, ", ".join(allowed)))
        return v

    def _product(self, args):
        """SKUs for an exact SKU or barcode. More than one when a barcode is on two products."""
        code = str(args.get("product") or "").strip()
        if not code:
            return None
        skus = [r["sku"] for r in self.q("SELECT sku FROM products WHERE sku=? OR barcode=? LIMIT 20", (code, code))]
        if not skus and not self.q("SELECT 1 FROM stock_moves WHERE sku=? LIMIT 1", (code,)):
            raise ToolError("No product with that SKU or barcode.")
        return skus or [code]

    @staticmethod
    def _in(col, values):
        return "%s IN (%s)" % (col, ",".join("?" * len(values))), list(values)

    def _names(self, skus):
        out, skus = {}, sorted({s for s in skus if s})
        for i in range(0, len(skus), 400):
            w, a = self._in("sku", skus[i:i + 400])
            for r in self.q("SELECT sku, name, variant_name v FROM products WHERE " + w, a):
                out[r["sku"]] = clean(" ".join(x for x in (r["name"], r["v"]) if x))
        return out

    def _pages(self, out, rows, limit, cursor):
        """Group tables are cut from the full list, so the cursor is simply how many were shown."""
        out["groups"] = len(rows)
        if cursor + limit < len(rows):
            out["next_cursor"] = str(cursor + limit)
        return rows[cursor:cursor + limit]

    def _said(self, frm, to):
        return {"from_date": frm.isoformat() if frm else "start of history", "to_date": (to or date.today()).isoformat()}

    # ── totals ───────────────────────────────────────────────────────────────────
    def summary(self, args):
        s = self.run(lambda: iv.summary(self.c, iv.ACTIVE, [], True))
        f = self.run(lambda: iv.flow(self.c, iv.ACTIVE, [], True))
        wait = self.run(lambda: iv.waiting_units(self.c), {"invoices": 0, "units": 0})
        n = {k: self.q("SELECT COUNT(*) n, SUM(CASE WHEN COALESCE(on_hand,0)>0 THEN on_hand ELSE 0 END) u FROM products WHERE %s AND (%s)"
                       % (iv.ACTIVE, iv.BUCKETS[k]))[0] for k in ("noscan", "dupes")}
        since = lambda t, col: ((self.q("SELECT %s t FROM %s ORDER BY id LIMIT 1" % (_local(col), t)) or [{"t": None}])[0]["t"])
        why = self.q("SELECT %s r, COUNT(*) n, SUM(qty) u FROM stock_moves GROUP BY 1 ORDER BY 2 DESC" % REASON)
        return {
            "stock_now": {"products": s["products"], "products_in_stock": s["in_stock"], "units": s["units"],
                          "value_at_cost": s["cost"]["value"], "units_with_cost": s["cost"]["units"],
                          "value_at_target_price": s["target"]["value"], "value_at_msrp": s["msrp"]["value"]},
            "what_makes_it_wrong": {
                "products_below_zero": s["below"], "units_below_zero": s["below_units"],
                "products_in_stock_without_cost": s["nocost"], "units_without_cost": s["nocost_units"],
                "came_on_invoice_without_scannable_barcode": {"products": n["noscan"]["n"], "units_in_stock": int(n["noscan"]["u"] or 0)},
                "listed_twice": {"products": n["dupes"]["n"], "units_in_stock": int(n["dupes"]["u"] or 0)},
                "products_counted_in_last_30_days": self.run(lambda: iv.counted_since(self.c))},
            "came_in": f["came_in"], "of_which_on_supplier_invoices": f["on_invoices"], "came_in_cost": f["came_in_cost"],
            "went_out": f["went_out"], "counts_and_corrections": f["other"], "went_out_but_never_came_in": f["never_in"],
            "moves_by_reason": _table(["reason", "moves", "units"], [[r["r"], r["n"], int(r["u"] or 0)] for r in why]),
            "waiting_to_enter_stock": wait,
            "history_since": {"stock_moves": since("stock_moves", "moved_at"), "picks": since("order_events", "at"),
                              "scanned_products": since("live_match_log", "ts"), "staff_actions": since("audit_log", "at")},
            "how_it_adds_up": "units = came_in - went_out + went_out_but_never_came_in + counts_and_corrections. Value counts only "
                              "units above zero that have a cost. Archived products are left out of everything but moves_by_reason."}

    # ── products ─────────────────────────────────────────────────────────────────
    def products(self, args):
        limit, off = self._limit(args), self._cursor(args)
        show = self._choice(args, "show", TOOLS[1]["inputSchema"]["properties"]["show"]["enum"], "all")
        sort = self._choice(args, "sort", ("value", "units", "lowest", "name", "sku"), "value")
        where = {"all": iv.ACTIVE, "in_stock": iv.ACTIVE + " AND COALESCE(on_hand,0)>0", "archived": "COALESCE(archived,0)<>0"}.get(show)
        where = where or "%s AND (%s)" % (iv.ACTIVE, iv.BUCKETS[{"below_zero": "negative", "no_cost": "nocost",
                                                                 "invoice_without_barcode": "noscan", "duplicates": "dupes"}[show]])
        a = []
        for w in str(args.get("search") or "").split()[:6]:
            like = "%" + re.sub(r"([\\%_])", r"\\\1", w) + "%"
            where += " AND (name LIKE ? ESCAPE '\\' OR variant_name LIKE ? ESCAPE '\\' OR sku LIKE ? ESCAPE '\\' OR barcode LIKE ? ESCAPE '\\')"
            a += [like] * 4
        order = {"value": iv.VALUE_SORT + " DESC", "units": "COALESCE(on_hand,0) DESC", "lowest": "COALESCE(on_hand,0)",
                 "name": "LOWER(COALESCE(name,''))", "sku": "sku"}[sort] + ", sku"
        t = self.q("SELECT COUNT(*) n, SUM(CASE WHEN COALESCE(on_hand,0)>0 THEN on_hand ELSE 0 END) u, SUM(%s) v FROM products WHERE %s"
                   % (iv.VALUE_SORT, where), a)[0]
        rows = self.q("SELECT sku, name, variant_name v, barcode, category, supplier, COALESCE(on_hand,0) oh, avg_cost, target_price,"
                      " retail_price FROM products WHERE %s ORDER BY %s LIMIT ? OFFSET ?" % (where, order), a + [limit, off])
        skus = [r["sku"] for r in rows]
        moved = self.run(lambda: iv.in_out(self.c, skus)) if skus else {}
        scans = {}
        if skus:
            w, b = self._in("product_sku", skus)
            scans = {r["s"]: r["n"] for r in self.q(
                "SELECT product_sku s, COUNT(DISTINCT import_label||'|'||sticker_sku||'|'||part) n FROM live_match_log"
                " WHERE action IN ('pick_scan','bundle+') AND %s GROUP BY 1" % w, b)}
        out = {"products": t["n"], "units": int(t["u"] or 0), "value_at_cost": _money(t["v"])}
        if off + len(rows) < t["n"] and rows:
            out["next_cursor"] = str(off + len(rows))
        return dict(out, **_table(
            ["sku", "name", "barcode", "category", "supplier", "units", "avg_cost", "target_price", "msrp", "came_in", "went_out", "stickers_scanned"],
            [[r["sku"], clean(" ".join(x for x in (r["name"], r["v"]) if x)), r["barcode"], clean(r["category"], 40) or None,
              clean(r["supplier"], 60) or None, r["oh"], _money(r["avg_cost"]), _money(r["target_price"]), _money(r["retail_price"])]
             + list(moved.get(r["sku"], (0, 0))) + [scans.get(r["sku"], 0)] for r in rows]))

    # ── movements ────────────────────────────────────────────────────────────────
    @staticmethod
    def _note_live(note):
        m = _NOTE_LIVE.match(note or "")
        return m.group(1) if m and not (note or "").startswith(("return restock", "stock take", "PO receive")) else None

    def moves(self, args):
        limit, cur = self._limit(args), self._cursor(args)
        skus, reason = self._product(args), self._choice(args, "reason", REASONS)
        frm, to = self._period(args, None if skus else 7)
        where, a = self._log_where("stock_moves", "moved_at", frm, to)
        if skus:
            w, b = self._in("sku", skus); where.append(w); a += b
        if reason:
            where.append("(%s)=?" % REASON); a.append(reason)
        base = " FROM stock_moves WHERE " + (" AND ".join(where) or "1")
        t = self.q("SELECT COUNT(*) n, SUM(CASE WHEN qty>0 THEN qty END) i, -SUM(CASE WHEN qty<0 THEN qty END) o, SUM(qty) u" + base, a)[0]
        out = dict(self._said(frm, to), moves=t["n"], units_added=int(t["i"] or 0), units_taken=int(t["o"] or 0), net_units=int(t["u"] or 0))
        by = self._choice(args, "group_by", TOOLS[2]["inputSchema"]["properties"]["group_by"]["enum"])
        if by:
            key = {"product": "sku", "reason": REASON, "day": "substr(%s,1,10)" % _local("moved_at"), "month": "substr(%s,1,7)" % _local("moved_at"),
                   "person": "COALESCE(moved_by,'')", "live": _N}[by]
            g = defaultdict(lambda: [0, 0, 0, 0.0])
            for r in self.q("SELECT %s k, COUNT(*) n, SUM(CASE WHEN qty>0 THEN qty ELSE 0 END) i, -SUM(CASE WHEN qty<0 THEN qty ELSE 0 END) o,"
                            " SUM(qty*COALESCE(unit_cost,0)) m%s GROUP BY 1" % (key, base), a):
                k = r["k"] if by != "live" else (self._note_live(r["k"]) or "(not a live)")
                for j, x in enumerate((r["n"], r["i"], r["o"], r["m"])):
                    g[k][j] += x or 0
            rows = sorted(g.items(), key=(lambda x: x[0]) if by in ("day", "month") else (lambda x: (-(x[1][1] + x[1][2]), str(x[0]))))
            rows = self._pages(out, rows, limit, cur)
            names = self._names(k for k, _ in rows) if by == "product" else {}
            return dict(out, **_table([by] + (["name"] if by == "product" else []) + ["moves", "units_added", "units_taken", "net_cost"],
                                      [[clean(k)] + ([names.get(k)] if by == "product" else []) + [v[0], v[1], v[2], _money(v[3])] for k, v in rows]))
        rows = self.q("SELECT id, %s t, sku, qty, unit_cost, po_id, %s r, note, moved_by%s%s ORDER BY id DESC LIMIT ?"
                      % (_local("moved_at"), REASON, base, " AND id<?" if cur else ""), a + ([cur] if cur else []) + [limit])
        if len(rows) == limit:
            out["next_cursor"] = str(rows[-1]["id"])
        names = self._names(r["sku"] for r in rows)
        return dict(out, **_table(["time", "sku", "name", "units", "reason", "live", "unit_cost", "po", "by"],
                                  [[r["t"], r["sku"], names.get(r["sku"]), r["qty"], r["r"], clean(self._note_live(r["note"])) or None,
                                    _money(r["unit_cost"]), r["po_id"], clean(r["moved_by"], 60) or None] for r in rows]))

    # ── supplier invoices ────────────────────────────────────────────────────────
    def _imports(self):
        """Invoices put straight into stock leave only their lines; a pause or another person starts a new one."""
        out = []
        for r in self.q("SELECT id, sku, qty, COALESCE(unit_cost,0) cost, moved_at raw, %s t, moved_by FROM stock_moves"
                        " WHERE po_id IS NULL AND qty>0 AND note LIKE 'PDF PO import%%' ORDER BY id" % _local("moved_at")):
            t = datetime.fromisoformat((r["t"] or "1970-01-01 00:00:00")[:19])
            last = out[-1] if out else None
            if not last or last["who"] != r["moved_by"] or abs((t - last["end"]).total_seconds()) > _IMPORT_GAP:
                last = {"ref": "import-%d" % r["id"], "at": r["t"], "who": r["moved_by"], "units": 0, "cost": 0.0, "lines": []}
                out.append(last)
            last["end"] = t; last["units"] += r["qty"]; last["cost"] += r["qty"] * r["cost"]
            last["lines"].append((r["sku"], r["qty"], r["cost"]))
        return out

    def invoices(self, args):
        ref = str(args.get("invoice") or "").strip()
        if ref:
            return self._invoice(ref)
        limit, off = self._limit(args), self._cursor(args)
        state = self._choice(args, "state", ("all", "in_stock", "waiting"), "all")
        frm, to = self._period(args, None)
        rows = [[i["ref"], i["at"], "in_stock", None, None, clean(i["who"], 60) or None, len(i["lines"]), i["units"], i["units"], _money(i["cost"])]
                for i in self._imports()]
        for r in self.q("SELECT o.id, %s t, o.status, o.supplier, o.invoice_name f, o.created_by, COUNT(i.id) n, SUM(i.qty_ordered) q,"
                        " SUM(i.qty_received) g, SUM(i.qty_ordered*i.unit_cost) m FROM purchase_orders o LEFT JOIN po_items i ON i.po_id=o.id"
                        " GROUP BY o.id" % _local("o.created_at")):
            done = r["status"] == "received" or (r["q"] and (r["g"] or 0) >= r["q"])
            st = "in_stock" if done else "cancelled" if r["status"] == "cancelled" else "waiting: " + clean(r["status"], 30)
            rows.append(["po-%d" % r["id"], r["t"], st, clean(r["supplier"], 60) or None, clean(r["f"], 80) or None, clean(r["created_by"], 60) or None,
                         r["n"], int(r["q"] or 0), int(r["g"] or 0), _money(r["m"])])
        rows = [r for r in rows if (state == "all" or r[2].startswith(state)) and (not frm or (r[1] or "") >= frm.isoformat())
                and (not to or (r[1] or "") < (to + timedelta(days=1)).isoformat())]
        rows.sort(key=lambda r: r[1] or "", reverse=True)
        out = {"invoices": len(rows), "units": sum(r[7] for r in rows), "units_in_stock": sum(r[8] for r in rows), "cost": _money(sum(r[9] for r in rows))}
        if off + limit < len(rows):
            out["next_cursor"] = str(off + limit)
        return dict(out, **_table(["invoice", "time", "state", "supplier", "file", "by", "lines", "units", "units_in_stock", "cost"], rows[off:off + limit]),
                    note="An invoice that was read but never confirmed, or whose reading failed, leaves no record, so it can't show here. "
                         "import-... went straight into stock; the app keeps no supplier name for it. A set counts as one unit in a po.")

    def _invoice(self, ref):
        m = re.match(r"^(import|po)-(\d{1,15})$", ref)
        if not m:
            raise ToolError("Unknown invoice reference.")
        if m.group(1) == "import":
            i = next((x for x in self._imports() if x["ref"] == ref), None)
            if not i:
                raise ToolError("Unknown invoice reference.")
            head, lines = {"invoice": ref, "time": i["at"], "state": "in_stock", "by": clean(i["who"], 60)}, [(s, q, q, c, None) for s, q, c in i["lines"]]
        else:
            o = self.q("SELECT id, %s t, status, supplier, created_by, approved_by FROM purchase_orders WHERE id=?" % _local("created_at"), (int(m.group(2)),))
            if not o:
                raise ToolError("Unknown invoice reference.")
            o = o[0]
            head = {"invoice": ref, "time": o["t"], "state": clean(o["status"], 30), "supplier": clean(o["supplier"], 60) or None,
                    "by": clean(o["created_by"], 60), "approved_by": clean(o["approved_by"], 60) or None}
            lines = [(r["sku"], r["qty_ordered"], r["qty_received"], r["unit_cost"], r["set_units"] or None)
                     for r in self.q("SELECT sku, qty_ordered, qty_received, unit_cost, set_units FROM po_items WHERE po_id=? ORDER BY id", (o["id"],))]
        skus, info = sorted({x[0] for x in lines if x[0]}), {}
        for i in range(0, len(skus), 400):
            w, a = self._in("sku", skus[i:i + 400])
            info.update({r["sku"]: r for r in self.q("SELECT sku, name, barcode, on_hand FROM products WHERE " + w, a)})
        get = lambda s, k: info[s][k] if s in info else None
        cut = lines[:MAX_PAGE]
        return dict(head, units=sum(x[1] or 0 for x in lines), cost=_money(sum((x[1] or 0) * (x[3] or 0) for x in lines)), lines=len(lines),
                    **_table(["sku", "name", "barcode", "units", "units_in_stock_from_it", "unit_cost", "pieces_per_set", "units_now"],
                             [[s, clean(get(s, "name")) or None, get(s, "barcode"), q, g or 0, _money(c), n, get(s, "on_hand")] for s, q, g, c, n in cut]))

    # ── picking ──────────────────────────────────────────────────────────────────
    def picks(self, args):
        limit, cur = self._limit(args), self._cursor(args)
        kind, (frm, to) = self._choice(args, "kind", PICKS), self._period(args, 7)
        where, a = self._log_where("order_events", "at", frm, to, "e.")
        where.append("e.action IN " + _PICK_ACTIONS)
        if kind:
            where.append("(%s)=?" % PICK); a.append(kind)
        if args.get("live"):
            where.append("INSTR(LOWER(COALESCE(s.import_label,'')),?)>0"); a.append(str(args["live"]).lower())
        base = " FROM order_events e LEFT JOIN shipments s ON s.shipment_id=e.shipment_id WHERE " + " AND ".join(where)
        live = "CASE WHEN s.shipment_id IS NULL THEN '(order no longer in the system)' ELSE COALESCE(s.import_label,'') END"
        t = {r["k"]: r["n"] for r in self.q("SELECT %s k, COUNT(*) n%s GROUP BY 1" % (PICK, base), a)}
        out = dict(self._said(frm, to), totals={k: t.get(k, 0) for k in PICKS})
        by = self._choice(args, "group_by", TOOLS[4]["inputSchema"]["properties"]["group_by"]["enum"])
        if by and by != "kind":
            key = {"day": "substr(%s,1,10)" % _local("e.at"), "month": "substr(%s,1,7)" % _local("e.at"), "live": live,
                   "person": "COALESCE(e.actor,'')"}[by]
            g = defaultdict(dict)
            for r in self.q("SELECT %s g, %s k, COUNT(*) n%s GROUP BY 1,2" % (key, PICK, base), a):
                g[r["g"]][r["k"]] = r["n"]
            rows = sorted(g.items(), key=(lambda x: x[0]) if by in ("day", "month") else (lambda x: (-sum(x[1].values()), x[0])))
            return dict(out, **_table([by] + PICKS, [[clean(k)] + [v.get(p, 0) for p in PICKS] for k, v in self._pages(out, rows, limit, cur)]))
        if by == "kind":
            return out
        rows = self.q("SELECT e.id, %s t, %s k, e.actor, e.detail, e.shipment_id p, %s l%s%s ORDER BY e.id DESC LIMIT ?"
                      % (_local("e.at"), PICK, live, base, " AND e.id<?" if cur else ""), a + ([cur] if cur else []) + [limit])
        if len(rows) == limit:
            out["next_cursor"] = str(rows[-1]["id"])
        return dict(out, **_table(["time", "kind", "sticker_and_item", "live", "package", "by"],
                                  [[r["t"], r["k"], clean(r["detail"]), clean(r["l"]), r["p"], clean(r["actor"], 60)] for r in rows]))

    def links(self, args):
        limit, cur = self._limit(args), self._cursor(args)
        skus, kind = self._product(args), self._choice(args, "kind", LINKS)
        frm, to = self._period(args, None if skus else 7)
        where, a = self._log_where("live_match_log", "ts", frm, to)
        if skus:
            w, b = self._in("product_sku", skus); where.append(w); a += b
        if kind:
            where.append("(%s)=?" % LINK); a.append(kind)
        if args.get("live"):
            where.append("INSTR(LOWER(COALESCE(import_label,'')),?)>0"); a.append(str(args["live"]).lower())
        base = " FROM live_match_log WHERE " + (" AND ".join(where) or "1")
        st = "COUNT(DISTINCT import_label||'|'||sticker_sku||'|'||part)"
        t = self.q("SELECT %s k, COUNT(*) n, %s s%s GROUP BY 1" % (LINK, st, base), a)
        out = dict(self._said(frm, to), totals={r["k"]: {"records": r["n"], "stickers": r["s"]} for r in t},
                   meaning="A sticker scanned twice is two records and one sticker.")
        by = self._choice(args, "group_by", TOOLS[5]["inputSchema"]["properties"]["group_by"]["enum"])
        if by:
            key = {"product": "product_sku", "kind": LINK, "day": "substr(%s,1,10)" % _local("ts"), "month": "substr(%s,1,7)" % _local("ts"),
                   "live": "import_label", "person": "COALESCE(who,'')"}[by]
            rows = self.q("SELECT %s k, COUNT(*) n, %s s%s GROUP BY 1 ORDER BY %s" % (key, st, base, "1" if by in ("day", "month") else "3 DESC, 1"), a)
            rows = self._pages(out, rows, limit, cur)
            names = self._names(r["k"] for r in rows) if by == "product" else {}
            return dict(out, **_table([by] + (["name"] if by == "product" else []) + ["records", "stickers"],
                                      [[clean(r["k"])] + ([names.get(r["k"])] if by == "product" else []) + [r["n"], r["s"]] for r in rows]))
        rows = self.q("SELECT id, %s t, %s k, import_label l, sticker_sku st, part, product_sku, who%s%s ORDER BY id DESC LIMIT ?"
                      % (_local("ts"), LINK, base, " AND id<?" if cur else ""), a + ([cur] if cur else []) + [limit])
        if len(rows) == limit:
            out["next_cursor"] = str(rows[-1]["id"])
        names = self._names(r["product_sku"] for r in rows)
        return dict(out, **_table(["time", "kind", "live", "sticker", "part", "sku", "name", "by"],
                                  [[r["t"], r["k"], clean(r["l"]), clean(r["st"], 40), r["part"], r["product_sku"], names.get(r["product_sku"]),
                                    clean(r["who"], 60)] for r in rows]))

    # ── packed lines ─────────────────────────────────────────────────────────────
    def packed(self, args):
        limit, cur = self._limit(args), self._cursor(args)
        want = self._choice(args, "stock", ("all", "taken_off", "linked_not_taken", "no_product"), "all")
        frm, to = self._period(args, 7)
        pt = _local("s.packed_at")
        where, a = ["s.status IN ('packed','shipped')", "COALESCE(i.cancelled,0)=0"], []
        if frm:
            where.append("(%s)>=?" % pt); a.append(frm.isoformat())
        if to:
            where.append("(%s)<?" % pt); a.append((to + timedelta(days=1)).isoformat())
        if args.get("live"):
            where.append("INSTR(LOWER(COALESCE(s.import_label,'')),?)>0"); a.append(str(args["live"]).lower())
        # the app's own rule: the product linked to this sticker and Part, else the sticker's only product
        linked = ("COALESCE((SELECT m.product_sku FROM show_product_map m WHERE m.import_label=s.import_label AND m.sticker_sku=TRIM(i.sku)"
                  " AND m.part=part_num(i.product_name) AND COALESCE(m.product_sku,'')<>''),"
                  "(SELECT CASE WHEN COUNT(DISTINCT x.product_sku)=1 THEN MIN(x.product_sku) END FROM show_product_map x"
                  " WHERE x.import_label=s.import_label AND x.sticker_sku=TRIM(i.sku) AND COALESCE(x.product_sku,'')<>''),'')")
        base = ("SELECT i.id, %s t, s.packed_by w, COALESCE(s.import_label,'') l, i.order_id o, s.shipment_id p, i.sku st, i.product_name n,"
                " COALESCE(i.quantity,1) q, CASE WHEN COALESCE(i.depleted_qty,0)>0 AND COALESCE(i.depleted_sku,'') NOT IN ('','**KIT**')"
                " THEN i.depleted_sku ELSE %s END k, COALESCE(i.depleted_qty,0) d FROM shipments s JOIN shipment_items i ON i.shipment_id=s.shipment_id"
                " WHERE %s" % (pt, linked, " AND ".join(where)))
        # a cost typed for a sticker (NOBC-...) is not a product
        state = "CASE WHEN d>0 THEN 'taken_off' WHEN k<>'' AND k NOT LIKE 'NOBC-%' THEN 'linked_not_taken' ELSE 'no_product' END"
        src = " FROM (SELECT *, %s z FROM (%s))" % (state, base)
        cond = " WHERE z='%s'" % want if want != "all" else ""
        t = {r["z"]: r for r in self.q("SELECT z, COUNT(*) n, SUM(q) u%s GROUP BY 1" % src, a)}
        states = ("taken_off", "linked_not_taken", "no_product")
        out = dict(self._said(frm, to), totals={k: {"lines": t[k]["n"] if k in t else 0, "units": int(t[k]["u"] or 0) if k in t else 0} for k in states},
                   meaning="taken_off = came off stock; linked_not_taken = we know the product but its stock did not go down; "
                           "no_product = nobody linked the line to a product. Extra products of a bundle are in list_scanned_products.")
        by = self._choice(args, "group_by", TOOLS[6]["inputSchema"]["properties"]["group_by"]["enum"])
        if by:
            key = {"product": "k", "live": "l", "day": "substr(t,1,10)", "month": "substr(t,1,7)", "person": "COALESCE(w,'')",
                   "item_name": "TRIM(COALESCE(n,''))"}[by]
            g = defaultdict(lambda: dict.fromkeys(states, 0))
            for r in self.q("SELECT %s g, z, SUM(q) u%s%s GROUP BY 1,2" % (key, src, cond), a):
                g[r["g"] or ""][r["z"]] += int(r["u"] or 0)
            rows = sorted(g.items(), key=(lambda x: x[0]) if by in ("day", "month") else (lambda x: (-sum(x[1].values()), x[0])))
            rows = self._pages(out, rows, limit, cur)
            names = self._names(k for k, _ in rows) if by == "product" else {}
            return dict(out, **_table([by] + (["name"] if by == "product" else []) + ["units_" + s for s in states],
                                      [[clean(k) or "(none)"] + ([names.get(k)] if by == "product" else []) + [v[s] for s in states] for k, v in rows]))
        cond += ((" AND" if cond else " WHERE") + " id<?") if cur else ""
        rows = self.q("SELECT *%s%s ORDER BY id DESC LIMIT ?" % (src, cond), a + ([cur] if cur else []) + [limit])
        if len(rows) == limit:
            out["next_cursor"] = str(rows[-1]["id"])
        names = self._names(r["k"] for r in rows)
        return dict(out, **_table(["packed", "by", "live", "order", "package", "sticker", "item", "units", "sku", "product", "stock", "units_taken"],
                                  [[r["t"], clean(r["w"], 60), clean(r["l"]), r["o"], r["p"], clean(r["st"], 40), clean(r["n"]), r["q"], r["k"] or None,
                                    names.get(r["k"]), r["z"], r["d"]] for r in rows]))

    # ── what staff changed ───────────────────────────────────────────────────────
    def changes(self, args):
        limit, cur = self._limit(args), self._cursor(args)
        act, (frm, to) = self._choice(args, "action", _AUDIT), self._period(args, 90)
        where, a = self._log_where("audit_log", "at", frm, to)
        w, b = self._in("action", [act] if act else _AUDIT); where.append(w); a += b
        base = " FROM audit_log WHERE " + " AND ".join(where)
        out = dict(self._said(frm, to), totals={r["action"]: r["n"] for r in self.q("SELECT action, COUNT(*) n%s GROUP BY 1" % base, a)})
        rows = self.q("SELECT id, %s t, actor, action, detail%s%s ORDER BY id DESC LIMIT ?" % (_local("at"), base, " AND id<?" if cur else ""),
                      a + ([cur] if cur else []) + [limit])
        if len(rows) == limit:
            out["next_cursor"] = str(rows[-1]["id"])
        gone = {}
        for r in rows:
            m = re.match(r"^(.*) \((\d+) shipments\)$", r["detail"] or "", re.S) if r["action"] == "show.delete" else None
            if m:
                gone[r["id"]] = (m.group(1), int(m.group(2)))
        if gone:
            stock, want = defaultdict(lambda: [0, 0]), {l for l, _ in gone.values()}
            for r in self.q("SELECT note, -SUM(CASE WHEN qty<0 THEN qty ELSE 0 END) o, SUM(CASE WHEN qty>0 THEN qty ELSE 0 END) i FROM stock_moves"
                            " WHERE note LIKE '%(%)' AND po_id IS NULL GROUP BY note"):
                l = self._note_live(r["note"])
                if l in want:
                    stock[l][0] += r["o"] or 0; stock[l][1] += r["i"] or 0
            here = {l for l in want if self.q("SELECT 1 FROM shipments WHERE import_label=? LIMIT 1", (l,))}
            seen, lines = set(), []
            for i, (l, n) in gone.items():
                lines.append([next(r["t"] for r in rows if r["id"] == i), clean(l), n, stock[l][0], stock[l][1], l in here or l in seen])
                seen.add(l)
            out["deleted_lives"] = dict(_table(["time", "live", "packages", "units_taken_from_stock", "units_given_back", "loaded_again_since"], lines),
                                        meaning="Stock totals are for everything ever recorded under that live's name, before and after the deletion.")
        return dict(out, **_table(["time", "action", "detail", "by"], [[r["t"], r["action"], clean(r["detail"], 200), clean(r["actor"], 60)] for r in rows]))


def call_tool(reader, name, args):
    spec = next(t for t in TOOLS if t["name"] == name)
    return getattr(Inventory(reader), _METHODS[name])(check_args(spec, args))
