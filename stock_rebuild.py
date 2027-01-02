"""Stock worked out again from everything the system remembers: invoices in, units that left out.

Read only. Nothing here writes to the database; the screen compares the result with today's stock.

  calculated = last stock take (if there was one) + what came in since - what left since

What came in: every receipt in the stock history (invoices, purchase orders, CSV, returns).
What left: one entry per sold line, never per scan, so a second scan, a second upload of the same
show, a re-pull from TikTok or a box packed twice can't count a unit twice. A line left when it was
picked, packed or shipped. An order that sits in two shows is counted once, by its order number.

Which product a line was, in this order. The first answer wins:
  1. the match the system holds for that sticker (a picker's scan, Live Match, Cleanup);
  2. the scan log and the match log, which survive when a show is deleted and uploaded again;
  3. the packing table's scan; 4. a Cleanup or live sale row; 5. the listing's own SKU.
These are certain. Estimated, and always shown apart: the listing's title reads like one product, a
second entry of the same product that sold more than it received, stock that came off for a show that
was deleted before the scan log existed, and goods that came in before pickers scanned products and
have hardly been scanned since (`quiet`: units left unnamed in those weeks, and these are the
products that could have been them; a look at the shelf settles it). What is left has no product at
all; it is counted and explained, and never spread over products.
"""
import math
import re
from collections import namedtuple
from datetime import datetime, timedelta, timezone

import inventory_value as IV

GONE = ("packed", "shipped")
CARRIER_HAS_IT = {"IN_TRANSIT", "OUT_FOR_DELIVERY", "DELIVERED", "RETURNED", "EXCEPTION", "COMPLETED"}
KIT = "**KIT**"
# Why today's stock and the calculation differ. Worded on the screen (templates_stock_rebuild.py).
WHY = ("never", "bundle", "no_pack", "waiting", "history", "title", "twin", "quiet", "deleted", "twice", "other")
UNKNOWN = ("before", "no_barcode", "ticked", "no_pick", "gone_product")
QUIET_DAYS, QUIET_UNITS = 21, 8                                 # sold this little in this long = hardly scanned
_STOP = set("the and for with new of in a an to by oz ml fl g gr kg pack pcs pc ct size full set each w m l eau de du edp edt parfum perfume"
            " toilette spray spr vial mini travel half box boxed unboxed women woman womens men man mens femme homme pour none color shade".split())
# One brand, several spellings: an invoice writes YSL, the barcode database writes it out.
_SAME = [(re.compile(r"(?<![a-z])(?:" + a + r")(?![a-z])"), " " + b + " ") for a, b in (
    ("yves saint laurent", "ysl"), ("dolce (?:&|and)? ?gabbana|d ?& ?g", "dg"), ("jean paul gaultier", "jpg"), ("carolina ch", "carolina herrera"),
    ("paco rabanne|paco", "rabanne"), ("giorgio armani", "armani"), ("moroccan oil", "moroccanoil"), ("(?:perfume|fragrance) mist", "mist"))]
_UNIT = re.compile(r"(\d*\.?\d+)\s*(fl\.?\s*oz|oz|ounces?|ml|g|gr)\b")


def _utc(s):
    """One clock for two habits: 'YYYY-MM-DD HH:MM:SS' is written in UTC, '...T...' in local time."""
    s = str(s or "").strip()
    if len(s) < 10: return ""
    us = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)             # a date as TikTok's export writes it
    if us: return "%s-%02d-%02d" % (us[3], int(us[1]), int(us[2]))
    if "T" not in s: return s[:19]
    try: return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    except ValueError: return s[:19].replace("T", " ")


def _secs(s):
    try: return int(datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp())
    except ValueError: return None


def _q(c, sql, args=()):
    """A table an older company database does not have yet reads as empty."""
    try: return c.execute(sql, args)
    except Exception as e:
        if "no such table" in str(e) or "no such column" in str(e): return ()
        raise


def _check(s):
    """The last digit a barcode must have, from the digits before it."""
    return str(-sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(s))) % 10)


def _code(s):
    """A UPC and the same number with the leading zero of an EAN are one code. So is a 13-digit
    barcode that an invoice cut to 12: the last digit follows from the others."""
    s = str(s or "").strip()
    if not (s.isdigit() and 8 <= len(s) <= 14 and len(s.lstrip("0")) >= 7): return ""
    while len(s) > 12 and s[0] == "0": s = s[1:]
    if len(s) == 12 and _check(s[:-1]) != s[-1]: s += _check(s)
    return s.lstrip("0")


def _plain(name):
    s = str(name or "").lower().replace("'", "").replace("\u2019", "")
    for a, b in _SAME: s = a.sub(b, s)
    return s


def _words(name): return [w for w in re.findall(r"[a-z0-9]+", _UNIT.sub(" ", _plain(name))) if w not in _STOP]


def _sizes(name):
    """Sizes in ml (or grams): 0.33 oz and 10 ml are the same bottle."""
    return [float(n) * (29.57 if u[0] in "fo" else 1) for n, u in _UNIT.findall(_plain(name))]


def _kind(name):
    """(for men, a sample vial): his is not hers, and a vial is not the bottle."""
    has = lambda words: bool(re.search(r"(?<![a-z])(?:" + words + r")(?![a-z])", _plain(name)))
    return has("homme|uomo|men|mens|him|m"), has("vial|sample")


def _other_size(a, b): return bool(a and b) and not any(abs(x - y) <= .14 * max(x, y) for x in a for y in b)


_Move = namedtuple("_Move", "id sku qty note po_id moved_at moved_by kind")


class _Names:
    """Finds the one product a name reads like, or none when two are about as close."""
    def __init__(self, names):
        self.words, self.size = {k: set(_words(n)) for k, n in names.items()}, {k: _sizes(n) for k, n in names.items()}
        self.kind = {k: _kind(n) for k, n in names.items()}
        df = {}
        for ws in self.words.values():
            for w in ws: df[w] = df.get(w, 0) + 1
        n = max(1, len(self.words))
        self.w = {w: math.log(1 + n / d) for w, d in df.items()}
        self.rare = math.log(1 + n)
        self.by = {}
        for k, ws in self.words.items():
            for w in ws:
                if df[w] <= 400: self.by.setdefault(w, []).append(k)

    def best(self, name, least, lead=.08, skip=None):
        ws, size, kind = set(_words(name)), _sizes(name), _kind(name)
        if len(ws) < 2: return None
        mine = sum(self.w.get(w, self.rare) for w in ws); hits = {}
        for w in ws:
            for k in self.by.get(w, ()): hits[k] = hits.get(k, 0) + self.w[w]
        top = []
        for k, common in hits.items():
            if k == skip: continue
            other = self.words[k]; a = {w for w in ws if w.isdigit()}; b = {w for w in other if w.isdigit()}
            if a and b and not a & b: continue                  # shade 110 is not shade 220
            if _other_size(size, self.size[k]) or kind != self.kind[k]: continue      # the mini is not the full size
            top.append((2 * common / (mine + sum(self.w[w] for w in other)), k))
        top.sort(key=lambda x: (-x[0], str(x[1])))
        if not top or top[0][0] < least or (len(top) > 1 and top[0][0] - top[1][0] < lead): return None
        return top[0][1]


def _group(products):
    """{sku: group}. Products that carry the same barcode are one product. So are a supplier's item
    number and the entry whose name carries that number in brackets, when the names agree."""
    g, by, products = {}, {}, list(products)
    for p in products:
        sku = p["sku"]; root = sku
        for code in {_code(p["barcode"]), _code(sku)} - {""}:
            if code in by: root = g[by[code]]
        g[sku] = root
        for code in {_code(p["barcode"]), _code(sku)} - {""}:
            if code in by and g[by[code]] != root:
                old = g[by[code]]
                for k, v in g.items():
                    if v == old: g[k] = root
            by.setdefault(code, sku)
    name = {p["sku"]: p["name"] or "" for p in products}
    for sku, n in name.items():
        for no in re.findall(r"\((\d{5,6})\)", n):
            a, b = set(_words(n)), set(_words(name.get(no, "")))
            if b and no != sku and g[no] != g[sku] and len(a & b) >= .7 * len(b):
                old = g[no]
                for k, v in g.items():
                    if v == old: g[k] = g[sku]
    return g


def _invoices(rows):
    """Receipts cut into invoices, and the ones that look like the same invoice imported twice."""
    out = []
    for m in rows:
        t = _secs(_utc(m.moved_at)); last = out[-1] if out else None
        if not (last and last["po"] == m.po_id and last["who"] == m.moved_by and
                (m.po_id is not None or (t and last["t"] and abs(t - last["t"]) <= 4))):
            last = {"id": m.id, "po": m.po_id, "who": m.moved_by, "at": m.moved_at, "lines": [], "ids": []}
            out.append(last)
        last["t"] = t; last["lines"].append((m.sku, m.qty)); last["ids"].append(m.id)
    twice, seen = [], {}
    for i, v in enumerate(out):
        mine = set(v["lines"])
        if len(mine) >= 3:
            n = {}
            for x in mine:
                for k in seen.get(x, ()): n[k] = n.get(k, 0) + 1
            for k, same in sorted(n.items(), key=lambda x: -x[1]):
                first = out[k]
                if same / len(mine | set(first["lines"])) >= .8:
                    twice.append({"id": v["id"], "at": v["at"], "who": v["who"] or "", "lines": len(v["lines"]), "ids": v["ids"],
                                  "units": sum(q for _, q in v["lines"]), "first_at": first["at"]}); break
        for x in mine: seen.setdefault(x, []).append(i)
    return twice


def _first_invoice(receipts):
    """The day stock really started to be recorded: a few units of a trial months earlier don't count."""
    every, n = sum(m.qty for m in receipts), 0
    for m in receipts:
        n += m.qty
        if n * 50 >= every and m.moved_at: return _utc(m.moved_at)
    return ""


def rebuild(c, part_of, once=()):
    """The whole comparison. once = ids of invoices from `twice` to leave out (imported twice)."""
    once = {int(x) for x in once if str(x).isdigit()}
    prods = {p["sku"]: p for p in (dict(r) for r in c.execute(
        "SELECT sku,name,variant_name,barcode,COALESCE(on_hand,0) oh,COALESCE(avg_cost,0) cost,COALESCE(archived,0) archived FROM products"))}
    group = _group(prods.values())

    # ── what came in, per product ──
    moves, one = {}, {}                                         # one: each text is kept in memory once
    for m in c.execute("SELECT id,sku,qty,note,po_id,moved_at,moved_by,(" + IV.KIND + ") kind FROM stock_moves ORDER BY id"):
        moves.setdefault(m["sku"], []).append(_Move(m["id"], m["sku"], m["qty"], one.setdefault(m["note"], m["note"]), m["po_id"],
                                                    m["moved_at"], one.setdefault(m["moved_by"], m["moved_by"]), one.setdefault(m["kind"], m["kind"])))
    receipts = sorted((m for ms in moves.values() for m in ms if m.kind == "in"), key=lambda m: m.id)
    twice = _invoices(receipts)
    left_out = {i for v in twice if v["id"] in once for i in v["ids"]}
    came, since, first_in = {}, {}, _first_invoice(receipts)
    last = max([_utc(m.moved_at) for ms in moves.values() for m in ms[-1:]] or [""])      # the latest thing that happened to stock
    lately = (datetime.fromisoformat(last) - timedelta(days=QUIET_DAYS)).strftime("%Y-%m-%d %H:%M:%S") if len(last) == 19 else ""
    for sku, p in prods.items():
        ms = moves.get(sku, []); cut = -1
        for i, m in enumerate(ms):
            n = m.note or ""
            if n.startswith(("stock take", "set by ", "set to ")) or (n.startswith("manual adjustment") and (m.qty or 0) < 0): cut = i
        after = ms[cut + 1:]
        # Someone stated the number here: start from it. Otherwise start from what has no record at all.
        start = p["oh"] - sum(m.qty or 0 for m in after)
        since[sku] = _utc(ms[cut].moved_at) if cut >= 0 else ""
        came[sku] = {"start": start, "in": sum(m.qty for m in after if m.kind != "out" and m.id not in left_out),
                     "counted": cut >= 0, "got": [(_utc(m.moved_at), m.qty) for m in after if m.kind == "in" and m.id not in left_out]}

    # ── what the system knows about each sticker ──
    exact, loose, photo = {}, {}, set()
    for r in _q(c, "SELECT import_label l,sticker_sku s,part,product_sku p,photo_url u FROM show_product_map"):
        k = (r["l"], (r["s"] or "").strip()); sku = (r["p"] or "").strip()
        if sku.startswith("NOBC-"): sku = ""
        if sku: exact[k + (r["part"] or 0,)] = sku; loose.setdefault(k, {})[r["part"] or 0] = sku
        elif r["u"]: photo.add(k + (r["part"] or 0,))
    kits = {}
    for r in _q(c, "SELECT import_label l,sticker_sku s,part,component_sku p,qty FROM show_kit"):
        kits.setdefault((r["l"], (r["s"] or "").strip(), r["part"] or 0), {})[r["p"]] = int(r["qty"] or 1)
    log, more, at = {}, {}, {}                                            # the match log survives a deleted show
    for r in _q(c, "SELECT import_label l,sticker_sku s,part,product_sku p,action,who,ts FROM live_match_log ORDER BY id"):
        act, sku = r["action"] or "", (r["p"] or "").strip()
        k = (r["l"], (r["s"] or "").strip(), r["part"] or 0)
        if act.startswith("bundle-"): more.get(k, {}).pop(sku, None)
        elif act.startswith("bundle"): more.setdefault(k, {})[sku] = 1
        elif act != "cost_only" and sku and not sku.startswith("NOBC-"):
            log[k] = sku
            t = _secs(_utc(r["ts"])) if act == "pick_scan" else None
            if t: at[(k[1], r["who"] or "", t)] = (k, sku)
    sold = {}
    for r in _q(c, "SELECT import_label l,sticker_sku s,part,product_sku p,qty,sold_at,COALESCE(source,'live') src FROM live_sales ORDER BY id"):
        if (r["p"] or "") and not r["p"].startswith("NOBC-"): sold.setdefault((r["l"], (r["s"] or "").strip(), r["part"] or 0), []).append(r)
    packed_scan = {(r["shipment_id"], (r["sticker"] or "").strip()): r["product_sku"] for r in _q(
        c, "SELECT shipment_id,sticker,product_sku FROM pack_scans WHERE result='ok' AND COALESCE(product_sku,'')<>'' ORDER BY id")}
    # The order history is long, so its entries are kept only for boxes whose lines have no match,
    # and for boxes that are not in the system any more.
    ids, ask, labels = {r[0] for r in c.execute("SELECT shipment_id FROM shipments")}, set(), set()
    for r in c.execute("SELECT s.shipment_id sid,COALESCE(s.import_label,'') l,i.sku,i.product_name n FROM shipments s LEFT JOIN shipment_items i ON i.shipment_id=s.shipment_id"):
        labels.add(r["l"])
        if (r["l"], (r["sku"] or "").strip(), part_of(r["n"] or "") or 0) not in exact: ask.add(r["sid"])
    events, filmed, scans_from = {}, set(), None
    for r in _q(c, "SELECT shipment_id sid,at,actor,action,detail FROM order_events WHERE action IN"
                   " ('item_scanned','item_unpicked','item_photo','item_skipped_nobarcode','packed','undo') ORDER BY id"):
        act = r["action"]
        if act == "packed": filmed.add(r["sid"]); continue
        if act == "undo": filmed.discard(r["sid"]); continue        # a re-uploaded show forgets the video, this doesn't
        if act == "item_scanned" and not scans_from: scans_from = (r["at"] or "")[:19]
        if r["sid"] in ask or r["sid"] not in ids: events.setdefault(r["sid"], []).append(r)
    by_name = {}
    for p in prods.values():
        n = " ".join(str(p["name"] or "").lower().split())
        if n: by_name.setdefault(n, set()).add(p["sku"])

    def scanned(e):
        """(match log key, product) behind one 'item scanned' entry of the order history."""
        d = e["detail"] or ""
        if not d.startswith("#"): return None, ""
        st, _, name = d[1:].partition(" "); t = _secs(e["at"] or "")
        for off in (0, -1, 1, -2, 2, -3, 3):
            hit = at.get((st, e["actor"] or "", (t or 0) + off))
            if hit: return hit
        name = name[:-9] if name.endswith(" (bundle)") else name
        if name.startswith("New product") and name.split()[-1] in prods: return None, name.split()[-1]
        same = by_name.get(" ".join(name.lower().split()), ())
        return None, (next(iter(same)) if len(same) == 1 else "")

    def last_scan(sid, st):
        found = ""
        for e in events.get(sid, ()):
            if not (e["detail"] or "").startswith("#" + st + " "): continue
            if e["action"] == "item_scanned": found = scanned(e)[1] or found
            elif e["action"] == "item_unpicked": found = ""
        return found

    names = _Names({k: "%s %s" % (p["name"] or "", p["variant_name"] or "") for k, p in prods.items()
                    if not p["archived"] and (p["name"] or "").strip() and not (p["name"] or "").startswith("New product")})
    titles = {}

    def by_title(t):
        t = re.sub(r"#\s*\d+|\bpart\s*\d+|\blot\s*\d+", " ", str(t or ""), flags=re.I).strip()
        if t not in titles:
            same = by_name.get(" ".join(t.lower().split()), ())
            titles[t] = next(iter(same)) if len(same) == 1 else names.best(t, .85)
        return titles[t] or ""

    def product_of(l, st, part, r):
        """({sku: units per line}, how, certain)"""
        k = (l, st, part); kit = dict(kits.get(k, {})); sku, how, sure = exact.get(k, ""), "match", True
        if not sku:
            cand = loose.get((l, st), {})
            if len(set(cand.values())) == 1:
                sku = next(iter(cand.values()))
                if part and 0 not in cand: sku = ""             # the same number in another part is another item
        if not sku and not kit:
            sku, kit, how = log.get(k, ""), dict(more.get(k, {})), "history"
        if not sku and not kit: sku, how = last_scan(r["sid"], st), "history"
        if not sku and not kit: sku, how = packed_scan.get((r["sid"], st), ""), "history"
        if not sku and not kit and k in sold: sku, how = sold[k][-1]["p"], "match"
        if not sku and not kit:
            code = _code(st)
            sku = st if (st in prods and len(st) >= 5) else next((s for s in codes.get(code, ())), "") if code else ""
        if not sku and not kit:
            sku, how, sure = by_title(r["n"]), "title", False
        out = {s: q for s, q in kit.items()}
        if sku and sku not in out: out[sku] = 1
        return out, how, sure, (sku if kit else "")

    codes = {}
    for p in prods.values():
        for code in {_code(p["barcode"]), _code(p["sku"])} - {""}: codes.setdefault(code, []).append(p["sku"])
    taken = {}
    for r in _q(c, "SELECT item_id,sku,qty FROM item_kit_depletions"): taken.setdefault(r["item_id"], {})[r["sku"]] = r["qty"] or 0

    # ── every sold line that left, once ──
    shared = {r[0] for r in c.execute("SELECT order_id FROM shipment_items WHERE COALESCE(order_id,'')<>'' GROUP BY order_id HAVING COUNT(DISTINCT shipment_id)>1")}

    def lines():
        for r in c.execute("""SELECT s.shipment_id sid,COALESCE(s.import_label,'') l,LOWER(COALESCE(s.status,'')) st,s.packed_at,s.picked_at spk,s.show_date,
                                     UPPER(COALESCE(s.delivery_status,'')) dv,UPPER(COALESCE(s.tt_status,'')) tt,
                                     i.id,i.order_id o,i.sku,i.product_name n,COALESCE(i.quantity,1) q,COALESCE(i.picked,0) picked,i.picked_at,
                                     i.created_time,COALESCE(i.depleted_qty,0) dq,i.depleted_sku d
                              FROM shipment_items i JOIN shipments s ON s.shipment_id=i.shipment_id WHERE COALESCE(i.cancelled,0)=0"""):
            if r["st"] == "cancelled": continue
            gone = r["st"] in GONE or r["sid"] in filmed; moved = r["dv"] in CARRIER_HAS_IT or r["tt"] in CARRIER_HAS_IT
            if gone or moved or r["picked"]: yield r, gone, moved

    owner = {}                                                  # the box that counts, for an order that sits in two
    for r, gone, moved in lines() if shared else ():
        if r["o"] not in shared: continue
        k = (r["o"], (r["sku"] or "").strip(), (r["n"] or "").strip()); rank = (gone, bool(r["picked"]), moved)
        if k not in owner or owner[k][0] < rank: owner[k] = (rank, r["sid"])

    left, unknown, used, doubles, again, old = {}, dict.fromkeys(UNKNOWN, 0), set(), 0, {}, 0

    def out(sku, q, came_off, why, sure, when):
        """One product of one line. came_off = units the stock already went down by."""
        if since.get(sku) and when and when <= since[sku]: return   # before the count: already in it
        e = left.setdefault(sku, {"sure": 0, "est": 0, "why": {}, "lately": 0})
        if when and when >= lately: e["lately"] += q
        e["sure" if sure else "est"] += q
        if q > came_off: e["why"][why] = e["why"].get(why, 0) + q - came_off

    for r, gone, moved in lines():
        st = (r["sku"] or "").strip(); part = part_of(r["n"] or "") or 0
        if r["o"] in shared and owner[(r["o"], st, (r["n"] or "").strip())][1] != r["sid"]: doubles += r["q"]; continue
        used.add((r["l"], st, part))
        when = _utc(r["picked_at"] or r["spk"] or r["packed_at"] or r["created_time"] or r["show_date"])
        got, how, sure, first = product_of(r["l"], st, part, r)
        off = dict(taken.get(r["id"], {}))
        if r["d"] and r["d"] != KIT and r["dq"]: off[r["d"]] = off.get(r["d"], 0) + r["dq"]
        named = 0
        for sku, n in got.items():
            p = prods.get(sku)
            if p is None: unknown["gone_product"] += r["q"] * n; named = 1; continue
            if not (p["name"] or "").strip() and sku.startswith("NB-"): unknown["no_barcode"] += r["q"] * n; named = 1; continue
            named = 1
            why = ("bundle" if sku == first and r["d"] == KIT else how if how != "match" else
                   "waiting" if not gone and not moved else "no_pack" if not gone else "never")
            out(sku, r["q"] * n, off.get(sku, 0), why, sure, when)
            # A show deleted and uploaded again: its first deduction belongs to this same line.
            if not off.get(sku) and (gone or moved): again[sku] = again.get(sku, 0) + r["q"] * n
        if named: continue
        if when and when < first_in: old += r["q"]; continue    # sold before any stock was recorded: not part of it
        ev = [e for e in events.get(r["sid"], ()) if (e["detail"] or "").startswith("#" + st + " ")]
        unknown["no_barcode" if (r["l"], st, part) in photo or any(e["action"] in ("item_photo", "item_skipped_nobarcode") for e in ev)
                else "before" if when and (not scans_from or when < scans_from) else "ticked" if r["picked"] else "no_pick"] += r["q"]

    # ── boxes whose show was deleted: the order history still has the scans ──
    lost_boxes, redone, ghosts = set(), 0, {}
    for sid, es in events.items():
        if sid in ids or sid.startswith("TT-"): continue
        live = {}
        for e in es:
            d = e["detail"] or ""; st = d[1:].partition(" ")[0] if d.startswith("#") else ""
            if e["action"] == "item_scanned" and st:
                k, sku = scanned(e)
                if sku: live[k or (None, st, 0)] = (sku, e["at"])
            elif e["action"] == "item_unpicked" and st:
                for k in [k for k in live if k[1] == st]: live.pop(k)
        if sid not in filmed: redone += len(live); continue
        for k, (sku, when) in live.items():
            if k in used or sku not in prods: redone += 1; continue
            used.add(k); lost_boxes.add(sid)
            for s in {sku} | set(more.get(k, ())): ghosts.setdefault(s, []).append((when or "")[:19])
    for k, rows in sold.items():                                # scanned live, and its orders never arrived
        for r in rows:
            if r["src"] == "live" and k not in used and r["p"] in prods: out(r["p"], r["qty"] or 1, r["qty"] or 1, "other", True, _utc(r["sold_at"]))

    # ── stock that came off for shows that are not here any more ──
    renamed = {}
    for r in _q(c, "SELECT detail FROM audit_log WHERE action='show.rename' ORDER BY id"):
        m = re.match(r"(.*) -> (.*) \(\d+ shipments\)$", str(r["detail"] or ""))
        if m: renamed[m[1]] = m[2]
    for sku, ms in moves.items():
        if sku not in prods: continue
        # Since the last "Resync stock" the stock knows only the shows that were still there then.
        reset = max([m.id for m in ms if (m.note or "") == "sale resync reset"] or [0]); net = {}
        for m in ms:
            n = m.note or ""
            if not n.startswith(("sale packed (", "sale picked (", "bundle sale ", "unpacked", "unpicked", "cancelled")): continue
            if since[sku] and _utc(m.moved_at) <= since[sku]: continue
            l = n[n.find("(") + 1:-1] if n.endswith(")") else ""
            for _ in range(5): l = renamed.get(l, l)
            if l and l not in labels: k = (l, m.id > reset); net[k] = net.get(k, 0) - (m.qty or 0)
        still_off = sum(max(0, v) for (l, new), v in net.items() if new)
        lost = still_off + sum(max(0, v) for (l, new), v in net.items() if not new)
        seen = len([w for w in ghosts.pop(sku, []) if not since[sku] or w > since[sku]])
        if seen: out(sku, seen, min(seen, still_off), "history", True, "")
        extra = lost - seen - again.get(sku, 0)
        spare = min(max(0, still_off - seen), again.get(sku, 0))   # the stock did go down for these, under the old name
        for k in ("history", "no_pack", "never"):
            w = left[sku]["why"] if sku in left else {}; n = min(spare, w.get(k, 0)); spare -= n
            if n: w[k] -= n
        if extra > 0: out(sku, extra, min(extra, max(0, still_off - seen)), "deleted", False, "")
    for sku, ws in ghosts.items(): out(sku, len([w for w in ws if not since[sku] or w > since[sku]]), 0, "history", True, "")

    # ── one row per physical product ──
    rows, active = {}, {group[k] for k, p in prods.items() if not p["archived"]}
    for sku, p in prods.items():
        if group[sku] not in active: continue
        g = rows.setdefault(group[sku], {"skus": [], "in": 0, "start": 0, "sure": 0, "est": 0, "pos": 0, "neg": 0, "counted": False, "why": {}, "lately": 0, "got": []})
        x, e = came[sku], left.get(sku, {"sure": 0, "est": 0, "why": {}, "lately": 0})
        g["skus"].append(sku); g["in"] += x["in"]; g["start"] += x["start"]; g["counted"] |= x["counted"]; g["lately"] += e["lately"]; g["got"] += x["got"]
        for k in ("sure", "est"): g[k] += e[k]
        for k, v in e["why"].items(): g["why"][k] = g["why"].get(k, 0) + v
        if not p["archived"]: g["pos"] += max(0, p["oh"])       # the screen leaves archived stock out
        g["neg"] += min(0, p["oh"])
    for g in rows.values():
        g["main"] = max(g["skus"], key=lambda s: (not prods[s]["archived"], came[s]["in"], prods[s]["oh"], s))
    _twins(rows, prods)
    maybe = _quiet(rows, scans_from, unknown)

    out_rows = []
    for key, g in rows.items():
        p = prods[g["main"]]; calc = g["start"] + g["in"] - g["sure"] - g["est"]
        today = g["pos"] if g["pos"] else g["neg"]
        if not (g["in"] or g["sure"] or g["est"] or today or g["start"]): continue
        why = {k: -v for k, v in g["why"].items() if v}
        if g["pos"] and g["neg"]: why["twin"] = why.get("twin", 0) + g["neg"]
        rest = calc - today - sum(why.values())
        if rest: why["twice" if rest > 0 else "other"] = rest
        out_rows.append({"sku": g["main"], "name": p["name"] or g["main"], "variant": p["variant_name"] or "", "code": p["barcode"] or "",
                         "in": g["in"], "start": g["start"], "out": g["sure"], "est": g["est"], "calc": calc, "today": today, "gap": calc - today,
                         "counted": g["counted"], "cost": round(p["cost"] or max([prods[s]["cost"] for s in g["skus"]] + [0]), 2), "twin": g.get("twin", ""), "quiet": g["quiet"],
                         "more": len(g["skus"]) - 1, "why": sorted(([k, v] for k, v in why.items() if v), key=lambda x: -abs(x[1]))})
    out_rows.sort(key=lambda r: (-abs(r["gap"]), r["name"].lower()))
    pos = lambda k: sum(max(0, r[k]) for r in out_rows)
    val = lambda k: round(sum(max(0, r[k]) * r["cost"] for r in out_rows))
    lost = sum(unknown.values()); sure, est = sum(r["out"] for r in out_rows), sum(r["est"] for r in out_rows)
    total = {"products": len(out_rows), "in": sum(r["in"] for r in out_rows), "start": sum(r["start"] for r in out_rows), "out": sure, "est": est,
             "unknown": lost, "calc": pos("calc"), "calc_value": val("calc"), "today": pos("today"), "today_value": val("today"),
             "low": max(0, pos("calc") - (lost - unknown["before"]) - maybe), "old": old, "quiet": sum(r["quiet"] for r in out_rows),
             "quiet_products": sum(1 for r in out_rows if r["quiet"]), "short": -sum(min(0, r["calc"]) for r in out_rows), "short_products": sum(r["calc"] < 0 for r in out_rows),
             "named_pct": round(100 * (sure + est) / (sure + est + lost)) if sure + est + lost else 100, "changed": sum(1 for r in out_rows if r["gap"]),
             "doubles": doubles, "deleted_boxes": len(lost_boxes), "redone": redone, "scans_from": (scans_from or "")[:10],
             "since": first_in[:10],
             "no_name": sum(1 for r in out_rows if r["name"].startswith("New product"))}
    return {"rows": out_rows, "total": total, "unknown": [[k, unknown[k]] for k in UNKNOWN if unknown[k]],
            "twice": [{k: v[k] for k in ("id", "at", "who", "lines", "units", "first_at")} | {"once": v["id"] in once} for v in twice][:50]}


def _twins(rows, prods):
    """An entry that came in and can't be scanned, and an entry that sold more than it ever received,
    with names that read the same and no other candidate close to either: one product under two codes."""
    name = lambda g: "%s %s" % (prods[g["main"]]["name"] or "", prods[g["main"]]["variant_name"] or "")
    had = lambda g: g["in"] + g["start"]
    ins = {k: name(g) for k, g in rows.items() if had(g) > 0 and not any(_code(prods[s]["barcode"]) or _code(s) for s in g["skus"])}
    outs = {k: name(g) for k, g in rows.items() if k not in ins and g["sure"] > max(0, had(g)) and not (prods[g["main"]]["name"] or "").startswith("New product")}
    a, b = _Names(ins), _Names(outs)
    for k in list(outs):
        m = a.best(outs[k], .6)
        if m is None or b.best(ins[m], .6) != k: continue
        g, d = rows[m], rows.pop(k); own = min(d["sure"], max(0, had(d)))    # what it received itself, it sold itself
        g["sure"] += own; g["est"] += d["sure"] - own + d["est"]; g["start"] += d["start"]; g["in"] += d["in"]; g["skus"] += d["skus"]; g["twin"] = prods[d["main"]]["name"]
        for f in ("pos", "neg", "lately", "got"): g[f] += d[f]
        for w, v in d["why"].items(): g["why"][w] = g["why"].get(w, 0) + v


def _quiet(rows, scans_from, unknown):
    """Goods that came in before pickers scanned products, and that are still on the books though
    hardly any were scanned lately. Units left unnamed in those weeks, so these most likely left then.
    Never more than the units that did leave unnamed. Returns what could still be wrong the same way."""
    start, early, other = _utc(scans_from), [], 0
    for g in rows.values():
        g["quiet"] = 0
        if not start or g["counted"]: continue
        was = sum(q for t, q in g["got"] if t and t < start)
        stay = min(was, g["start"] + g["in"] - g["sure"] - g["est"] - sum(q for t, q in g["got"] if not t or t >= start))
        if stay <= 0: continue
        if g["lately"] <= QUIET_UNITS: early.append((stay, g))
        else: other += stay
    for stay, g in sorted(early, key=lambda x: -x[0]):
        n = min(stay, unknown["before"])
        if n: g["quiet"] = n; g["est"] += n; g["why"]["quiet"] = n; unknown["before"] -= n
    return min(other, unknown["before"])
