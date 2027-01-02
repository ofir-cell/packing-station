"""One live, from two sources: the CSV that is uploaded, and the orders TikTok sent before it.

The CSV says which orders are one live (TikTok itself counts every part as a live of its own), in which
box each order goes, who bought it and for how much. TikTok says what was cancelled or delivered since.
Orders are matched by order number only, never by name or time.

  known()    has TikTok sent any order of this file? If not, the import works as it always did.
  compare()  where the orders of the file are now, and what has to move. Reads only.
  check()    what differs between the file and TikTok. Reads only. Differences are for a person.
  apply()    does what compare() found; the state before every change stays in live_fix_log.
  bind()     remembers that these parts are this live.

A box that was packed, shipped, or is being picked right now is never opened, merged or emptied here: at
most its show name is corrected, and the rest is listed for a person. No Flask in this file."""
import hashlib, json, re
from datetime import datetime

TO_SHIP = ("AWAITING_SHIPMENT", "PARTIALLY_SHIPPING", "AWAITING_COLLECTION")
NEXT_PART = 45 * 60        # a part that starts or ends this close to the file's orders may be of the same live
MONEY_TOLERANCE = 0.02
MAX_ROWS = 300             # shown per difference; the count is always the full one
CLOSED = ("packed", "shipped")
RANK = {"cancelled": 0, "giveaway": 1, "pending": 1, "issue": 2, "picked": 3, "packed": 4, "shipped": 5}


def read_csv(rows):
    """Normalized CSV rows -> {order_id: {...}}. A failed payment is not an order."""
    out = {}
    for n in rows:
        oid = (n.get("order_id") or "").strip()
        st = (n.get("status") or "").lower()
        if not oid or st == "failed":
            continue
        o = out.setdefault(oid, {"box": "", "tracking": "", "buyer": n.get("buyer_username") or n.get("buyer_name") or "",
                                 "address": n.get("address") or "", "live": 0, "dead": [], "units": 0, "cents": 0})
        if st.startswith("cancel"):
            o["dead"].append(n)
            continue
        o["live"] += 1
        o["units"] += n.get("quantity") or 1
        o["cents"] += int(round((n.get("revenue") or 0) * 100))
        o["box"] = o["box"] or (n.get("package_id") or "")
        o["tracking"] = o["tracking"] or (n.get("tracking") or "")
    return out


def _chunks(xs, n=400):
    xs = list(xs)
    return [xs[i:i + n] for i in range(0, len(xs), n)]


_COLS = """s.shipment_id box, COALESCE(s.import_label,'') show, COALESCE(s.status,'pending') status, COALESCE(s.tracking_code,'') tracking,
  COALESCE(s.buyer_username,s.buyer_name,'') buyer, COALESCE(s.import_batch,'') batch, COALESCE(s.hold,0) hold, COALESCE(s.packed_at,'') packed_at,
  CASE WHEN COALESCE(s.status,'pending')='pending' AND COALESCE(s.pick_started_by,'')<>'' AND s.pick_started_at>=datetime('now','-30 minutes') THEN 1 ELSE 0 END busy,
  CASE WHEN COALESCE(s.pick_started_by,'')<>'' THEN 1 ELSE 0 END started,
  i.order_id oid, COUNT(*) lines, SUM(COALESCE(i.cancelled,0)) dead, SUM(COALESCE(i.picked,0)) picked, SUM(COALESCE(i.depleted_qty,0)) taken"""


def _system(c, oids=None, show=None):
    """{order_id: [one row per box that holds lines of it]}"""
    out = {}
    def add(where, args):
        for r in c.execute("SELECT %s FROM shipment_items i JOIN shipments s ON s.shipment_id=i.shipment_id WHERE %s "
                           "GROUP BY s.shipment_id, i.order_id ORDER BY s.shipment_id" % (_COLS, where), args):
            d = dict(r)
            if d["oid"]: out.setdefault(str(d["oid"]), []).append(d)
    if show is not None: add("s.import_label=?", (show,))
    for ch in _chunks(oids or []): add("i.order_id IN (%s)" % ",".join("?" * len(ch)), ch)
    return out


def _untouched(b):
    return (b["status"] in ("pending", "giveaway", "cancelled") and not b["picked"] and not b["taken"]
            and not b["started"] and not b["hold"] and not b["packed_at"])


def compare(c, csv, show):
    """The difference and the corrections it leads to. Reads only."""
    have = _system(c, csv)
    boxes, holds = {}, {}                       # box -> its row, box -> every order in it
    for bs in have.values():
        for b in bs: boxes[b["box"]] = b
    for ch in _chunks(boxes):
        for r in c.execute("SELECT DISTINCT shipment_id, order_id FROM shipment_items WHERE COALESCE(order_id,'')<>'' AND shipment_id IN (%s)" % ",".join("?" * len(ch)), ch):
            holds.setdefault(r["shipment_id"], set()).add(str(r["order_id"]))
    act = {"copies": [], "rebox": [], "moves": [], "cancels": []}
    hand, missing, waiting, ok, moved = [], [], [], 0, {}
    def by_hand(oid, b, why): hand.append({"order": oid, "box": b["box"] if b else "", "show": b["show"] if b else "", "status": b["status"] if b else "", "why": why})
    for oid, o in sorted(csv.items()):
        bs = have.get(oid, [])
        if not o["live"]:                       # cancelled at the marketplace
            for b in bs:
                if b["show"] != show and not [x for x in holds.get(b["box"], ()) if x not in csv]:
                    moved.setdefault(b["box"], {"box": b["box"], "show": b["show"], "status": b["status"], "orders": []})["orders"].append(oid)
                if b["dead"] >= b["lines"]: continue
                if b["status"] in CLOSED: by_hand(oid, b, "Cancelled in the file, but the box is already %s" % b["status"])
                else: act["cancels"].append({"order": oid, "box": b["box"], "show": b["show"], "status": b["status"]})
            continue
        if not bs:
            (missing if o["box"] else waiting).append(oid)
            continue
        keep = max(bs, key=lambda b: (RANK.get(b["status"], 1), b["picked"], b["box"] == o["box"], b["batch"] != "tiktok-api", b["show"] == show, b["box"]))
        good = True
        for b in bs:
            if b is keep: continue
            good = False
            if _untouched(b): act["copies"].append({"order": oid, "box": b["box"], "show": b["show"], "kept": keep["box"]})
            else: by_hand(oid, b, "The order is in two boxes and both were worked on (the other one is %s)" % keep["box"])
        if keep["busy"]:
            if keep["show"] != show or (o["box"] and keep["box"] != o["box"]):
                good = False; by_hand(oid, keep, "Being picked right now: compare again in a few minutes")
            ok += good
            continue
        if o["box"] and keep["box"] != o["box"]:
            to = boxes.get(o["box"]) or (dict(r) if (r := c.execute("SELECT shipment_id box, COALESCE(status,'pending') status, COALESCE(import_label,'') show FROM shipments WHERE shipment_id=?", (o["box"],)).fetchone()) else None)
            shared = sum(1 for x in csv.values() if x["live"] and x["box"] == o["box"]) > 1
            why = ""
            if keep["status"] in CLOSED: why = "Already %s in its own box, while the file puts it in one box with other orders" % keep["status"] if shared else None
            elif to and to["status"] in CLOSED: why = "The file puts it in a box that is already %s" % to["status"]
            elif to and to["show"] not in ("", show) and c.execute("""SELECT 1 FROM show_state st JOIN shipments s ON s.import_label=st.import_label WHERE s.shipment_id=? AND COALESCE(st.csv_at,'')<>''
                                                                       UNION SELECT 1 FROM shipments WHERE shipment_id=? AND COALESCE(import_batch,'')<>'tiktok-api'""", (o["box"], o["box"])).fetchone() \
                    and [1 for r in c.execute("SELECT DISTINCT order_id FROM shipment_items WHERE shipment_id=?", (o["box"],)) if r["order_id"] not in csv]:
                why = "TikTok put it in one box with an order of another live (%s)" % to["show"]
            elif keep["hold"]: why = "On hold, and the file puts it in another box"
            elif keep["tracking"] and o["tracking"] and keep["tracking"] != o["tracking"]: why = "Has a label already, and the file shows a different one"
            if why: good = False; by_hand(oid, keep, why)
            elif why == "":
                good = False
                act["rebox"].append({"order": oid, "box": keep["box"], "show": keep["show"], "status": keep["status"], "to": o["box"], "tracking": o["tracking"]})
                continue                        # the new box gets this show's name with it
        if keep["show"] != show:
            good = False
            extra = [x for x in holds.get(keep["box"], ()) if x not in csv]
            if extra: by_hand(oid, keep, "Its box also holds %d order(s) that are not in the file" % len(extra))
            else: moved.setdefault(keep["box"], {"box": keep["box"], "show": keep["show"], "status": keep["status"], "orders": []})["orders"].append(oid)
        ok += good
    act["moves"] = [moved[k] for k in sorted(moved)]
    # Orders to add, together with every order that shares their box (the import rebuilds whole boxes).
    add = []
    for oid in missing:
        b = c.execute("SELECT COALESCE(status,'pending') status, COALESCE(import_label,'') show FROM shipments WHERE shipment_id=?", (csv[oid]["box"],)).fetchone()
        inbox = {str(r["order_id"]) for r in c.execute("SELECT DISTINCT order_id FROM shipment_items WHERE shipment_id=? AND COALESCE(order_id,'')<>''", (csv[oid]["box"],))} if b else set()
        row = {"box": csv[oid]["box"], "show": b["show"], "status": b["status"]} if b else None
        if b and b["status"] in CLOSED: by_hand(oid, row, "Missing, and its box is already %s: check what is inside" % b["status"])
        elif inbox - set(csv): by_hand(oid, row, "Missing, and its box also holds orders that are not in the file")
        else: add.append(oid)
    shared = {csv[x]["box"] for x in add}
    act["add"] = add
    imp = sorted(x for x, o in csv.items() if o["live"] and o["box"] in shared)
    # In the show, not in the file. Nothing is proposed for these: a file made later leaves out what already shipped.
    here = _system(c, show=show)
    surplus = [{"order": oid, "box": bs[0]["box"], "status": bs[0]["status"], "buyer": bs[0]["buyer"]}
               for oid, bs in sorted(here.items()) if oid not in csv and any(b["dead"] < b["lines"] for b in bs)]
    froms = {}
    for m in act["moves"]: froms.setdefault(m["show"], set()).add(m["box"])
    for k in ("copies", "rebox"):
        for m in act[k]:
            if m["show"] != show: froms.setdefault(m["show"], set()).add(m["box"])
    shows = []
    for name, bx in sorted(froms.items()):
        n = c.execute("SELECT COUNT(*) n FROM shipments WHERE import_label=?", (name,)).fetchone()["n"] if name else 0
        shows.append({"show": name or "(no show)", "boxes": len(bx), "total": n, "left": max(0, n - len(bx))})
    # Combining: one buyer, one address, more than one box in this live.
    groups = {}
    for oid, o in csv.items():
        if o["live"] and o["box"] and o["buyer"]: groups.setdefault((o["buyer"], o["address"]), set()).add(o["box"])
    many = [{"buyer": k[0], "boxes": sorted(v), "labels": sum(1 for b in v if any(x["box"] == b and x["tracking"] for x in csv.values()))}
            for k, v in sorted(groups.items()) if len(v) > 1]
    live = sum(1 for o in csv.values() if o["live"])
    plan = {"show": show, "orders": live, "cancelled": len(csv) - live, "ok": ok, "actions": act, "import_orders": imp, "hand": hand,
            "waiting": waiting, "surplus": surplus, "shows": shows, "split_buyers": many,
            "changes": sum(len(v) for v in act.values())}
    plan["key"] = hashlib.sha1(json.dumps([show, act, imp], sort_keys=True).encode()).hexdigest()[:16]
    return plan


def _seen(c, oids):
    out = {}
    for ch in _chunks(oids):
        for r in c.execute("SELECT * FROM tiktok_seen WHERE order_id IN (%s)" % ",".join("?" * len(ch)), ch): out[r["order_id"]] = dict(r)
    return out


def _homes(c, oids):
    """{order_id: {show, api, csv_show}} for the orders that are in a box. csv_show: a CSV decided that show."""
    out = {}
    for ch in _chunks(oids):
        for r in c.execute("""SELECT i.order_id oid, COALESCE(s.import_label,'') show, COALESCE(s.import_batch,'')='tiktok-api' api,
                                     COALESCE(st.csv_at,'')<>'' confirmed
                              FROM shipment_items i JOIN shipments s ON s.shipment_id=i.shipment_id
                              LEFT JOIN show_state st ON st.import_label=s.import_label
                              WHERE i.order_id IN (%s) GROUP BY i.order_id, s.shipment_id""" % ",".join("?" * len(ch)), ch):
            out.setdefault(r["oid"], {"show": r["show"], "api": bool(r["api"]), "csv_show": bool(r["confirmed"] or not r["api"])})
    return out


def known(c, csv):
    return bool(_seen(c, csv)) or any(h["api"] for h in _homes(c, csv).values())


def asked(c, csv, after):
    """Did a person ask TikTok for the whole time span of this live since then?"""
    seen = [s for s in _seen(c, csv).values() if s["create_time"] and s["room_id"]]; t = [s["create_time"] for s in seen]
    return bool(t) and bool(c.execute("SELECT 1 FROM tiktok_asked WHERE at>=? AND since<=? AND until>? AND shop_id=? LIMIT 1", (after, min(t) - NEXT_PART, max(t) + NEXT_PART, seen[0]["shop_id"])).fetchone())


def sold_at(c, csv):
    """{order_id: when it was sold, in the system's time}"""
    return {o: datetime.fromtimestamp(s["create_time"]).isoformat(timespec="seconds") for o, s in _seen(c, csv).items() if s["create_time"]}


def _when(ts):
    return datetime.fromtimestamp(ts).strftime("%b %d, %-I:%M %p") if ts else ""


def check(c, csv, plan, fresh=True):
    """Is this file the same live TikTok saw? issues stop the import until a person decides; notes only inform.
    fresh=False: TikTok's orders are not up to date (updates are off, paused or failing), so an order that is
    missing on one side proves nothing. Then only what the system itself knows is checked."""
    show = plan["show"]
    seen, homes = _seen(c, csv), _homes(c, csv)
    issues, notes, parts = [], [], []
    def issue(kind, title, rows):
        if not fresh and kind in ("not_in_file", "part_left_out", "not_on_tiktok", "cancelled_in_file", "no_package"): return
        issues.append({"kind": kind, "title": title, "count": len(rows), "rows": rows[:MAX_ROWS]})
    def note(kind, title, rows): notes.append({"kind": kind, "title": title, "count": len(rows), "rows": rows[:MAX_ROWS]})
    live = {oid for oid, o in csv.items() if o["live"]}
    sent = [s for s in seen.values() if s["create_time"] and s["room_id"]]     # a sample can be ordered hours after the live
    first, last = (min(s["create_time"] for s in sent), max(s["create_time"] for s in sent)) if sent else (0, 0)
    shops = {s["shop_id"] for s in seen.values() if s["shop_id"]}

    # 1. Every part of this live: orders in the file against orders TikTok sent for it.
    rooms = {}
    for s in seen.values():
        if s["room_id"]: rooms.setdefault(s["room_id"], []).append(s)
    held = []
    def outside(rows):
        """Orders that still have to ship, are not in this file, and that no other CSV has claimed."""
        rows = [dict(r) for r in rows if r["order_id"] not in csv]
        h = _homes(c, [r["order_id"] for r in rows])
        return [r for r in rows if not (r["order_id"] in h and (h[r["order_id"]]["csv_show"] or h[r["order_id"]]["show"] == show))]
    absent, unpaid = [], []
    for room, mine in sorted(rooms.items(), key=lambda kv: min(s["create_time"] or 0 for s in kv[1])):
        every = c.execute("SELECT order_id, status, part, create_time FROM tiktok_seen WHERE room_id=? ORDER BY create_time", (room,)).fetchall()
        out = outside(every); shelf = {}
        for r in every: shelf.setdefault(_part(r["part"]), []).append(r)
        # TikTok may keep several parts in one live room, or give each part a room of its own.
        for no, rs in sorted(shelf.items(), key=lambda kv: kv[1][0]["create_time"] or 0):
            name = rs[0]["part"] or "Part"
            gone = [r for r in out if r["status"] in TO_SHIP and _part(r["part"]) == no]
            held += [{"order": r["order_id"], "part": name} for r in out if r["status"] == "ON_HOLD" and _part(r["part"]) == no]
            absent += [{"order": r["order_id"], "part": name, "sold": _when(r["create_time"])} for r in gone]
            n = sum(1 for r in rs if r["order_id"] in live)
            parts.append({"part": name, "start": _when(rs[0]["create_time"]), "file": n, "tiktok": n + len(gone), "missing": len(gone),
                          "cancelled": sum(1 for r in rs if r["status"] == "CANCELLED")})
        unpaid += [{"order": r["order_id"]} for r in every if r["status"] == "CANCELLED" and r["order_id"] not in csv and r["order_id"] not in _homes(c, [r["order_id"]])]
    if absent: issue("not_in_file", "On TikTok and still to ship, but not in the file", absent)

    # 2. A whole part that is not in the file, although it ran during this live or right next to it.
    if sent and shops:
        ph = ",".join("?" * len(shops))
        near = {}
        for r in c.execute("""SELECT order_id, status, part, create_time, room_id FROM tiktok_seen WHERE COALESCE(room_id,'')<>'' AND shop_id IN (%s)
                              AND create_time BETWEEN ? AND ? ORDER BY create_time""" % ph, [*shops, first - NEXT_PART, last + NEXT_PART]):
            if r["room_id"] not in rooms: near.setdefault(r["room_id"], []).append(r)
        for room, rs in near.items():
            full = c.execute("SELECT order_id, status, part, create_time FROM tiktok_seen WHERE room_id=? ORDER BY create_time", (room,)).fetchall()
            gone = [r for r in outside(full) if r["status"] in TO_SHIP]
            if gone:
                name = next((r["part"] for r in full if _part(r["part"])), full[0]["part"]) or "Part"
                issue("part_left_out", "A whole part is not in the file: %s, started %s" % (name, _when(full[0]["create_time"])),
                      [{"order": r["order_id"], "sold": _when(r["create_time"])} for r in gone])
        loose = [r for r in outside(c.execute("""SELECT order_id, status, create_time FROM tiktok_seen WHERE COALESCE(room_id,'')='' AND shop_id IN (%s)
                                                 AND create_time BETWEEN ? AND ? ORDER BY create_time""" % ph, [*shops, first, last]).fetchall()) if r["status"] in TO_SHIP]
        if loose: note("no_live", "Sold during the live but not in it (TikTok gives no live for them)", [{"order": r["order_id"], "sold": _when(r["create_time"])} for r in loose])

    # 3. The other direction.
    lost = [{"order": o, "buyer": csv[o]["buyer"]} for o in sorted(live) if o not in seen and not homes.get(o, {}).get("api")]
    if lost: issue("not_on_tiktok", "In the file, but TikTok has not sent them", lost)
    other = {}
    for o in sorted(csv):
        h = homes.get(o)
        if h and h["csv_show"] and h["show"] != show: other.setdefault(h["show"], []).append({"order": o})
    for name, rows in sorted(other.items()): issue("other_show", "Already in another show that came from a file: %s" % (name or "(no name)"), rows)
    nobox = [{"order": o, "buyer": csv[o]["buyer"]} for o in plan["waiting"] if seen.get(o, {}).get("status") in TO_SHIP]
    if nobox: issue("no_package", "No package number in the file, so they can't be packed yet", nobox)

    # 4. The same order, different content.
    units, back = [], []
    cancelled = [{"order": o, "buyer": csv[o]["buyer"]} for o in sorted(live) if seen.get(o, {}).get("status") == "CANCELLED"]
    csv_cents = api_cents = 0
    for o in sorted(set(csv) & set(seen)):
        f, t = csv[o], seen[o]
        if t["status"] == "CANCELLED": continue
        if not f["live"]:
            if t["status"] in TO_SHIP: back.append({"order": o, "buyer": f["buyer"]})
            continue
        if f["units"] not in (t["units"] or 0, (t["units"] or 0) + (t["dead_units"] or 0)):
            units.append({"order": o, "file": f["units"], "tiktok": t["units"] or 0})
        elif f["units"] == (t["units"] or 0): csv_cents += f["cents"]; api_cents += t["cents"] or 0
    if back: issue("cancelled_in_file", "Cancelled in the file, but active on TikTok", back)
    if units: issue("items", "A different number of items", units)
    if csv_cents and api_cents and abs(csv_cents - api_cents) > MONEY_TOLERANCE * api_cents:
        issue("total", "The total is different: $%s in the file, $%s on TikTok" % tuple("{:,.2f}".format(x / 100.0) for x in (csv_cents, api_cents)), [])
    byhand = [h for h in plan["hand"] if csv[h["order"]]["live"]]
    if byhand: issue("boxes", "The box was already worked on, so it stays as it is", [{"order": h["order"], "box": h["box"], "why": h["why"]} for h in byhand])

    if not fresh: note("not_fresh", "TikTok's orders are not up to date right now, so missing orders were not checked", [])
    if cancelled: note("cancelled", "Cancelled on TikTok after the file was made: they will not be packed", cancelled)
    if unpaid: note("cancelled_missing", "Cancelled on TikTok, but in neither file. Add the Canceled file to see their items in cleanup", unpaid)
    if held: note("on_hold", "Still on hold at TikTok, so not in the file yet", held)
    apis = [s for s in plan["shows"] if s["show"] not in other and s["show"] != show]
    if apis: note("joined", "Separate shows that are joined into this one", [{"show": s["show"], "boxes": s["boxes"], "left": s["left"]} for s in apis])
    if plan["surplus"]: note("surplus", "In this show, but not in this file: they stay", [{"order": x["order"], "status": x["status"]} for x in plan["surplus"]])
    if plan["split_buyers"]: note("split_buyers", "Buyers with more than one box in this live", [{"buyer": b["buyer"], "boxes": len(b["boxes"])} for b in plan["split_buyers"]])
    key = hashlib.sha1(json.dumps([plan["key"], issues], sort_keys=True).encode()).hexdigest()[:16]
    return {"orders": len(live), "matched": len(live) - len(lost), "parts": parts, "issues": issues, "notes": notes, "fresh": fresh, "key": key,
            "cancelled": len(csv) - len(live)}


def bind(c, csv, show, now, emptied=(), by_file=True):
    """From now on these parts are this live, also for an order that arrives later. A part goes with the
    file that holds most of its orders, so a stray order in a file doesn't take a whole part along."""
    if by_file: c.execute("INSERT INTO show_state(import_label,csv_at) VALUES(?,?) ON CONFLICT(import_label) DO UPDATE SET csv_at=excluded.csv_at", (show, now))
    mine = {}
    for s in _seen(c, csv).values():
        if s["room_id"]: mine[s["room_id"]] = mine.get(s["room_id"], 0) + 1
    for room, n in mine.items():
        r = c.execute("SELECT COUNT(*) n, MIN(NULLIF(create_time,0)) t FROM tiktok_seen WHERE room_id=?", (room,)).fetchone()
        if n * 2 >= r["n"]:
            c.execute("""INSERT INTO tiktok_rooms(room_id,label,custom_name,start_ts,named) VALUES(?,?,?,?,1)
                         ON CONFLICT(room_id) DO UPDATE SET label=excluded.label, custom_name=excluded.custom_name, named=1""", (room, show, show, r["t"] or 0))
    for old in emptied:            # cancelled orders are all that is left of a show the API made: they come along
        if not c.execute("SELECT 1 FROM shipments WHERE import_label=? AND (status<>'cancelled' OR COALESCE(import_batch,'')<>'tiktok-api')", (old,)).fetchone():
            c.execute("UPDATE shipments SET import_label=? WHERE import_label=?", (show, old))
    for old in emptied:            # a part's own show that has no box left
        if not c.execute("SELECT 1 FROM shipments WHERE import_label=?", (old,)).fetchone():
            c.execute("UPDATE tiktok_rooms SET label=?, custom_name=? WHERE label=?", (show, show, old))
            # Its stock book-keeping goes along, or the same product would be taken off stock twice.
            c.execute("UPDATE live_sales SET import_label=? WHERE import_label=?", (show, old))
            c.execute("""INSERT INTO live_reconcile(import_label,product_sku,applied_extra,items_out)
                         SELECT ?,product_sku,applied_extra,items_out FROM live_reconcile WHERE import_label=?
                         ON CONFLICT(import_label,product_sku) DO UPDATE SET applied_extra=COALESCE(applied_extra,0)+COALESCE(excluded.applied_extra,0),
                           items_out=items_out+excluded.items_out""", (show, old))
            c.execute("DELETE FROM live_reconcile WHERE import_label=?", (old,))
            c.execute("UPDATE OR IGNORE cleanup_state SET import_label=? WHERE import_label=?", (show, old))


def elsewhere(c, csv):
    """Orders of the file that stayed in another box than the file says (packed, on hold, being picked)."""
    out = {}
    for ch in _chunks(csv):
        for r in c.execute("SELECT DISTINCT order_id, shipment_id FROM shipment_items WHERE order_id IN (%s)" % ",".join("?" * len(ch)), ch):
            o = csv[r["order_id"]]
            if o["live"] and r["shipment_id"] != o["box"] and not r["shipment_id"].startswith("TT-"): out[r["order_id"]] = r["shipment_id"]
    return out


def news(c, csv):
    """What TikTok last said about each order of the file, in the shape of a TikTok order."""
    for s in _seen(c, csv).values():
        try: yield json.loads(s["news"])
        except Exception: yield {"id": s["order_id"], "status": s["status"]}


def _row(c, table, where, args):
    return [dict(r) for r in c.execute("SELECT * FROM %s WHERE %s" % (table, where), args)]


def _drop_if_empty(c, box):
    if not c.execute("SELECT 1 FROM shipment_items WHERE shipment_id=? LIMIT 1", (box,)).fetchone():
        c.execute("DELETE FROM shipments WHERE shipment_id=?", (box,))


def _carry_stickers(c, box, old, new):
    """A sticker matched to a product belongs to one show. Take the match along when its item moves:
    moved (with what was already taken off stock) once no other line of the old show needs it, never
    written over a match the new show has. Returns how many stickers are matched differently there."""
    clash = 0
    for it in c.execute("SELECT DISTINCT sku, product_name FROM shipment_items WHERE shipment_id=? AND COALESCE(sku,'')<>''", (box,)).fetchall():
        part = _part(it["product_name"])
        used = any(_part(r["product_name"]) == part for r in c.execute(
            "SELECT i.product_name FROM shipment_items i JOIN shipments s ON s.shipment_id=i.shipment_id WHERE s.import_label=? AND i.sku=? AND i.shipment_id<>?", (old, it["sku"], box)))
        if not used:       # what the live scans already took off stock for this sticker goes with it
            c.execute("UPDATE live_sales SET import_label=? WHERE import_label=? AND sticker_sku=? AND COALESCE(part,0)=?", (new, old, it["sku"], part))
        m = c.execute("SELECT * FROM show_product_map WHERE import_label=? AND sticker_sku=? AND part=?", (old, it["sku"], part)).fetchone()
        if not m: continue
        t = c.execute("SELECT product_sku FROM show_product_map WHERE import_label=? AND sticker_sku=? AND part=?", (new, it["sku"], part)).fetchone()
        if t:
            clash += (t["product_sku"] or "") != (m["product_sku"] or "")
            continue
        if used:
            c.execute("INSERT INTO show_product_map(import_label,sticker_sku,part,product_sku,depleted_qty,mapped_by,photo_url) VALUES(?,?,?,?,0,?,?)",
                      (new, it["sku"], part, m["product_sku"], m["mapped_by"], m["photo_url"]))
        else:
            c.execute("UPDATE show_product_map SET import_label=? WHERE import_label=? AND sticker_sku=? AND part=?", (new, old, it["sku"], part))
        if c.execute("SELECT 1 FROM sqlite_master WHERE name='show_kit'").fetchone():
            c.execute(("INSERT OR IGNORE INTO show_kit(import_label,sticker_sku,part,component_sku,qty,added_by) SELECT ?,sticker_sku,part,component_sku,qty,added_by FROM show_kit WHERE import_label=? AND sticker_sku=? AND part=?" if used
                       else "UPDATE OR IGNORE show_kit SET import_label=? WHERE import_label=? AND sticker_sku=? AND part=?"), (new, old, it["sku"], part))
    return clash


def _part(name):
    m = re.search(r"Part\s*(\d+)", name or "", re.I)
    return int(m.group(1)) if m else 0


def _rebox(c, a, show):
    """Put one order into the box the file says. Lines are moved, not rebuilt, so what was picked stays picked."""
    old, new = a["box"], a["to"]
    o = c.execute("SELECT * FROM shipments WHERE shipment_id=?", (old,)).fetchone()
    n = c.execute("SELECT * FROM shipments WHERE shipment_id=?", (new,)).fetchone()
    clash = _carry_stickers(c, old, o["import_label"] or "", show) if (o["import_label"] or "") != show else 0
    if not n:
        cols = [r[1] for r in c.execute("PRAGMA table_info(shipments)") if r[1] not in ("shipment_id", "tracking_code")]
        c.execute("INSERT INTO shipments(shipment_id,tracking_code,%s) SELECT ?,NULL,%s FROM shipments WHERE shipment_id=?" % (",".join(cols), ",".join(cols)), (new, old))
    elif RANK.get(o["status"], 1) < RANK.get(n["status"], 1):      # one box is only as far along as its least advanced part
        c.execute("UPDATE shipments SET status=?, picked_at=NULL, picked_by=NULL WHERE shipment_id=?", (o["status"], new))
    c.execute("UPDATE shipment_items SET shipment_id=? WHERE shipment_id=? AND order_id=?", (new, old, a["order"]))
    _drop_if_empty(c, old)
    c.execute("UPDATE shipments SET import_label=? WHERE shipment_id=?", (show, new))
    if a["tracking"] and not c.execute("SELECT 1 FROM shipments WHERE tracking_code=? AND shipment_id<>?", (a["tracking"], new)).fetchone():
        c.execute("UPDATE shipments SET tracking_code=? WHERE shipment_id=?", (a["tracking"], new))
    return clash


def apply(c, plan, who, now, cancel=None, weigh=None, event=None):
    """Carry out the corrections of a plan that compare() has just made on this same connection.
    Everything except adding the missing orders (the normal import does that)."""
    show, act = plan["show"], plan["actions"]
    c.execute("""CREATE TABLE IF NOT EXISTS live_fix_log(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, by TEXT, show TEXT,
                 action TEXT, box TEXT, detail TEXT, before TEXT)""")
    def log(action, box, detail, orders=None):
        before = {"box": _row(c, "shipments", "shipment_id=?", (box,)), "lines": _row(c, "shipment_items", "shipment_id=?", (box,))}
        c.execute("INSERT INTO live_fix_log(at,by,show,action,box,detail,before) VALUES(?,?,?,?,?,?,?)", (now, who, show, action, box, detail, json.dumps(before)))
    clash, touched, olds = 0, set(), set()
    for a in act["copies"]:
        log("remove copy", a["box"], "order %s is kept in box %s" % (a["order"], a["kept"])); olds.add(a["show"])
        c.execute("DELETE FROM shipment_items WHERE shipment_id=? AND order_id=?", (a["box"], a["order"]))
        _drop_if_empty(c, a["box"]); touched.add(a["box"])
    for a in act["rebox"]:
        log("other box", a["box"], "order %s goes to box %s" % (a["order"], a["to"])); olds.add(a["show"])
        clash += _rebox(c, a, show); touched.update((a["box"], a["to"]))
    for a in act["moves"]:
        log("other show", a["box"], "from %s" % a["show"]); olds.add(a["show"])
        if a["show"]: clash += _carry_stickers(c, a["box"], a["show"], show)
        c.execute("UPDATE shipments SET import_label=? WHERE shipment_id=?", (show, a["box"]))
        if event: event(c, a["box"], "show_corrected", "%s -> %s (compared with the CSV)" % (a["show"], show))
    if act["cancels"] and cancel:
        for a in act["cancels"]: log("cancel", a["box"], "order %s is cancelled in the file" % a["order"])
        cancel(c, {a["order"] for a in act["cancels"]})
    for b in touched:
        if weigh and c.execute("SELECT 1 FROM shipments WHERE shipment_id=?", (b,)).fetchone(): weigh(c, b)
    return {"copies": len(act["copies"]), "rebox": len(act["rebox"]), "moves": len(act["moves"]), "cancels": len(act["cancels"]),
            "sticker_clash": clash, "from_shows": sorted(x for x in olds if x and x != show)}
