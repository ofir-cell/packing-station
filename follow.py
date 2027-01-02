"""After a live is loaded: stop an order that TikTok cancelled, and nothing else.

What may stop an order: TikTok's own answer for that exact order number says CANCELLED, twice in a row. A missing
order, an empty answer, a failed read, a status we don't know and a buyer's request all mean "do nothing".
What limits it: LIVE_LIMIT orders per live and RUN_LIMIT in all within a day. Above that nothing is written, and an
admin has to approve. What one run did is in follow_log, and can be put back, order by order or the whole run.
No Flask and no network here; the app hands in the functions that touch stock, holds and history."""
import json
from collections import Counter, defaultdict

LIVE_LIMIT, RUN_LIMIT = 10, 30
ACTIVE = ("AWAITING_SHIPMENT", "AWAITING_COLLECTION", "PARTIALLY_SHIPPING", "ON_HOLD")
LEFT = ("IN_TRANSIT", "DELIVERED", "COMPLETED")
STAGE = {"pending": "not picked", "giveaway": "not picked", "issue": "problem", "picked": "picked", "packed": "packed", "shipped": "shipped"}


def ensure(c):
    c.execute("""CREATE TABLE IF NOT EXISTS follow_log(id INTEGER PRIMARY KEY AUTOINCREMENT, run TEXT, at INTEGER, order_id TEXT, box TEXT, show TEXT,
                 kind TEXT, why TEXT, units INTEGER DEFAULT 0, before TEXT, undone_at INTEGER, undone_by TEXT, note TEXT)""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_follow_log_order ON follow_log(order_id)")
    c.execute("CREATE TABLE IF NOT EXISTS follow_wait(order_id TEXT PRIMARY KEY, show TEXT, box TEXT, stage TEXT, at INTEGER, ok_by TEXT)")


def open_orders(c, only=None):
    """Orders that still wait here for picking or packing, and boxes packed in the last two days."""
    q = """SELECT DISTINCT i.order_id o FROM shipment_items i JOIN shipments s ON s.shipment_id=i.shipment_id
           WHERE s.platform='tiktok' AND COALESCE(i.cancelled,0)=0 AND COALESCE(i.order_id,'')<>'' AND COALESCE(s.tt_status,'') NOT IN ('IN_TRANSIT','DELIVERED','COMPLETED')
             AND ((s.status IN ('pending','giveaway','picked','issue') AND s.imported_at>=datetime('now','-45 days')) OR (s.status='packed' AND s.packed_at>=datetime('now','-2 days')))"""
    args = []
    if only and only.get("orders"): return [x for x in only["orders"] if c.execute("SELECT 1 FROM shipment_items WHERE order_id=? LIMIT 1", (x,)).fetchone()]
    if only and only.get("shows"): q += " AND s.import_label IN (%s)" % ",".join("?" * len(only["shows"])); args = list(only["shows"])
    ids = {r["o"] for r in c.execute(q, args)}
    back = "SELECT order_id o FROM follow_log WHERE kind IN ('cancel','packed') AND undone_at IS NULL AND at>CAST(strftime('%s','now') AS INTEGER)-1209600"      # TikTok may take a cancellation back
    return sorted(ids | {r["o"] for r in c.execute(back + (" AND show IN (%s)" % ",".join("?" * len(args)) if args else ""), args)})


def says(order):
    """What TikTok says about one order: 'cancelled', 'left', 'active', or None when we can't tell."""
    st = str(order.get("status") or "").upper()
    return "cancelled" if st == "CANCELLED" else "left" if st in LEFT else "active" if st in ACTIVE else None


def _key(sku, name): return ((sku or "").strip(), " ".join((name or "").split()).lower())


def _dead_products(order):
    """Products of an active order whose every unit TikTok marks CANCELLED."""
    got = defaultdict(list)
    for li in order.get("line_items") or []: got[_key(li.get("seller_sku"), li.get("product_name"))].append(str(li.get("display_status") or "").upper() == "CANCELLED")
    return {k for k, v in got.items() if all(v)}


def plan(c, orders, only=None):
    """What these answers from TikTok would do here. Reads only."""
    out = []; seen = set()
    for o in orders:
        oid = str(o.get("id") or ""); word = says(o)
        if not oid or oid in seen or word is None: continue
        seen.add(oid)
        rows = [dict(r) for r in c.execute("""SELECT i.id, i.shipment_id box, i.sku, i.product_name name, COALESCE(i.cancelled,0) x, COALESCE(i.picked,0) picked, COALESCE(i.depleted_qty,0) dq,
                    s.status, COALESCE(s.import_label,'') show FROM shipment_items i JOIN shipments s ON s.shipment_id=i.shipment_id WHERE i.order_id=? AND s.platform='tiktok' ORDER BY i.id""", (oid,))]
        if only and only.get("orders") and oid not in only["orders"]: continue
        if only and only.get("shows"): rows = [r for r in rows if r["show"] in only["shows"]]
        if not rows: continue
        log = c.execute("SELECT * FROM follow_log WHERE order_id=? AND kind IN ('cancel','packed') ORDER BY id DESC LIMIT 1", (oid,)).fetchone()
        if log and log["undone_at"] and log["undone_by"] != "TikTok": continue        # a person put it back: theirs to decide from now on
        if word == "active" and log and not log["undone_at"] and not _dead_products(o):
            out.append({"order": oid, "kind": "back", "log": log["id"], "show": rows[0]["show"], "box": rows[0]["box"], "stage": "", "lines": [], "picked": 0, "units": 0}); continue
        dead = None if word == "cancelled" else _dead_products(o) if word == "active" else set()
        for box in dict.fromkeys(r["box"] for r in rows):
            hit = [r for r in rows if r["box"] == box and not r["x"] and (dead is None or _key(r["sku"], r["name"]) in dead)]
            if not hit or hit[0]["status"] == "cancelled": continue
            gone = hit[0]["status"] == "shipped"
            if gone and c.execute("SELECT 1 FROM follow_log WHERE order_id=? AND kind='gone'", (oid,)).fetchone(): continue
            out.append({"order": oid, "kind": "gone" if gone else "packed" if hit[0]["status"] == "packed" else "cancel", "show": hit[0]["show"], "box": box, "stage": STAGE.get(hit[0]["status"], hit[0]["status"]),
                        "why": str(o.get("cancel_reason") or "cancelled at TikTok")[:120], "lines": [r["id"] for r in hit], "picked": sum(r["picked"] for r in hit), "units": 0 if gone else sum(r["dq"] for r in hit)})
    off = defaultdict(set)
    for p in out:
        if p["kind"] in ("cancel", "packed"): off[p["box"]] |= set(p["lines"])
    for p in out:
        p["closes"] = p["box"] in off and not [1 for r in c.execute("SELECT id FROM shipment_items WHERE shipment_id=? AND COALESCE(cancelled,0)=0", (p["box"],)) if r["id"] not in off[p["box"]]]
    return out


def stops(p): return p["kind"] in ("cancel", "packed")


def brake(c, todo, now):
    """(what may be done now, what waits for an admin). Counts what was stopped in the last day too."""
    used = Counter(r["show"] for r in c.execute("SELECT show, order_id FROM follow_log WHERE kind IN ('cancel','packed') AND undone_at IS NULL AND COALESCE(note,'')<>'approved' AND at>? GROUP BY show, order_id", (now - 86400,)))
    ok = {r["order_id"] for r in c.execute("SELECT order_id FROM follow_wait WHERE COALESCE(ok_by,'')<>''")}
    new = defaultdict(set)
    for p in todo:
        if stops(p) and p["order"] not in ok: new[p["show"]].add(p["order"])
    full = {k for k, v in new.items() if used[k] + len(v) > LIVE_LIMIT}
    if sum(used.values()) + sum(len(v) for k, v in new.items() if k not in full) > RUN_LIMIT: full = set(new)
    wait = [p for p in todo if stops(p) and p["order"] not in ok and p["show"] in full]
    return [p for p in todo if p not in wait], wait, ok


def apply(c, todo, run, now, do, whole=False):
    """Carry out a plan, all or nothing (the caller commits). do: cancel, hold, event, and undo's helpers.
    whole: the plan covers every order, so what is not in it any more needs no approval either."""
    done = []
    now_, wait, ok = brake(c, todo, now)
    if whole:
        for r in c.execute("SELECT order_id FROM follow_wait").fetchall():
            if r["order_id"] not in {p["order"] for p in todo}: c.execute("DELETE FROM follow_wait WHERE order_id=?", (r["order_id"],))
    for p in wait: c.execute("INSERT OR IGNORE INTO follow_wait(order_id,show,box,stage,at) VALUES(?,?,?,?,?)", (p["order"], p["show"], p["box"], p["stage"], now))
    for p in now_:
        if p["kind"] == "back":
            if undo(c, p["log"], "TikTok", now, do)["ok"]: done.append(p)
            continue
        box = dict(c.execute("SELECT shipment_id,status,hold,hold_scope,hold_reason,held_by,held_at FROM shipments WHERE shipment_id=?", (p["box"],)).fetchone())
        lines = [dict(r) for r in c.execute("SELECT id,sku,product_name,cancel_reason,COALESCE(picked,0) picked,COALESCE(depleted_qty,0) depleted_qty,depleted_sku FROM shipment_items WHERE id IN (%s)" % ",".join("?" * len(p["lines"])), p["lines"])]
        c.execute("INSERT INTO follow_log(run,at,order_id,box,show,kind,why,units,before,note) VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (run, now, p["order"], p["box"], p["show"], p["kind"], p["why"], p["units"], json.dumps({"box": box, "lines": lines}), "approved" if p["order"] in ok else None))
        if p["kind"] == "gone":
            do.event(c, p["box"], "cancelled_after_ship", "Order %s was cancelled at TikTok after the box left. Nothing was changed here" % p["order"])
        else:
            do.cancel(c, p["order"], lines, p["why"], p["show"])
            do.event(c, p["box"], "cancelled", "Order %s was cancelled at TikTok" % p["order"])
            if p["kind"] == "packed": do.hold(c, p["box"], p["order"], p["closes"])
        c.execute("DELETE FROM follow_wait WHERE order_id=?", (p["order"],)); done.append(p)
    return done, wait


def undo(c, log_id, who, now, do):
    """Put one stopped order back as it was: its items, its box, its place in the queue and its stock."""
    g = c.execute("SELECT * FROM follow_log WHERE id=?", (log_id,)).fetchone()
    if not g or g["kind"] not in ("cancel", "packed"): return {"ok": False, "error": "Nothing to put back"}
    if g["undone_at"]: return {"ok": False, "error": "Already put back"}
    was = json.loads(g["before"]); box = c.execute("SELECT * FROM shipments WHERE shipment_id=?", (g["box"],)).fetchone()
    if not box or box["status"] == "shipped": return {"ok": False, "error": "The box already left, so there is nothing to put back"}
    ids = [l["id"] for l in was["lines"]]
    here = {r["id"] for r in c.execute("SELECT id FROM shipment_items WHERE COALESCE(cancelled,0)=1 AND shipment_id=? AND id IN (%s)" % ",".join("?" * len(ids)), [g["box"]] + ids)}
    if here != set(ids): return {"ok": False, "error": "The order was changed since. Look at it in Shipments"}
    for l in was["lines"]: c.execute("UPDATE shipment_items SET cancelled=0, cancel_reason=? WHERE id=?", (l["cancel_reason"], l["id"]))
    if box["status"] == "cancelled": do.reopen(c, g["box"])
    now_st = c.execute("SELECT status FROM shipments WHERE shipment_id=?", (g["box"],)).fetchone()["status"]
    if box["status"] == "cancelled" and now_st == "pending" and was["box"]["status"] in ("giveaway", "issue"): c.execute("UPDATE shipments SET status=? WHERE shipment_id=?", (was["box"]["status"], g["box"]))
    if box["hold"] and box["held_by"] == do.held_by and not was["box"]["hold"]:
        if not c.execute("SELECT 1 FROM follow_log WHERE box=? AND kind='packed' AND undone_at IS NULL AND id<>?", (g["box"], log_id)).fetchone(): c.execute("UPDATE shipments SET hold=0 WHERE shipment_id=?", (g["box"],))
    do.stock(c, g["box"]); do.weigh(c, g["box"])
    off = [l for l in was["lines"] if l["depleted_qty"] != c.execute("SELECT COALESCE(depleted_qty,0) q FROM shipment_items WHERE id=?", (l["id"],)).fetchone()["q"]]
    c.execute("UPDATE follow_log SET undone_at=?, undone_by=? WHERE id=?", (now, who, log_id))
    do.event(c, g["box"], "uncancelled", "Order %s was put back by %s" % (g["order_id"], who))
    return {"ok": True, "order": g["order_id"], "stock_differs": len(off)}


def count(plans):
    """Figures per live, for a person to read before anything is switched on."""
    live = {}
    for p in plans:
        n = live.setdefault(p["show"], {"show": p["show"], "orders": 0, "items": 0, "picked": 0, "units": 0, "held": set(), "closed": set(), "gone": 0, "back": 0, "examples": []})
        if p["kind"] == "gone": n["gone"] += 1
        elif p["kind"] == "back": n["back"] += 1
        else:
            n["orders"] += 1; n["items"] += len(p["lines"]); n["picked"] += p["picked"]; n["units"] += p["units"]
            (n["held"] if p["kind"] == "packed" else n["closed"] if p["closes"] else set()).add(p["box"]); n["examples"].append({"order": p["order"], "stage": p["stage"]})
    for n in live.values(): n["held"] = len(n["held"]); n["closed"] = len(n["closed"]); n["over"] = n["orders"] > LIVE_LIMIT; n["examples"] = n["examples"][:300]
    return sorted(live.values(), key=lambda n: -n["orders"])
