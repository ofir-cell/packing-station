"""One press on Load: one live, complete and checked, from TikTok alone. No Flask and no network here.

TikTok gives every part of a live a live room of its own, or keeps all parts in one room. group() says
which rooms are one live, pick() which orders belong to it, as_file() puts them in the shape of the live's
CSV so that live_compare can move what is in the system already, and verify() reads back what was written."""
import re
from collections import Counter

NEAR = 45 * 60            # rooms this close to each other are parts of one live
BEFORE, AFTER = 3 * 3600, 14 * 3600       # read this far around it: other parts, and samples ordered after the live
TO_SHIP = ("AWAITING_SHIPMENT", "PARTIALLY_SHIPPING", "AWAITING_COLLECTION")


def part_no(name):
    m = re.search(r"Part\s*(\d+)", name or "", re.I)
    return int(m.group(1)) if m else 0


def when(o):
    try: return int(o.get("create_time") or 0)
    except (TypeError, ValueError): return 0


def status(o): return (o.get("status") or o.get("order_status") or "").upper()


def package(o):
    for p in o.get("packages") or []:
        if p.get("id"): return str(p["id"])
    return next((str(li["package_id"]) for li in o.get("line_items") or [] if li.get("package_id")), "")


def group(rooms):
    """[{room_id, first_ts, last_ts, base, day, ...}] -> [[rooms of one live], ...], oldest first. Parts follow
    each other closely, or carry the same listing name on the same day."""
    out = []
    for r in sorted(rooms, key=lambda r: (r.get("first_ts") or 0, r["room_id"])):
        for g in reversed(out):
            if r["first_ts"] - max(x["last_ts"] for x in g) <= NEAR or (r.get("base") and any(x.get("base") == r["base"] and x["day"] == r["day"] for x in g)):
                g.append(r); break
        else: out.append([r])
    return out


def pick(orders, lives, mine, room_of, passenger):
    """The orders of one live: everything sold in its rooms, and the samples that TikTok gives no room. A sample
    goes with the live that started last before it was ordered. Returns (orders, sold outside any live)."""
    ids = {r["room_id"] for r in mine}; start = min(r["first_ts"] for r in mine)
    after = min((min(r["first_ts"] for r in g) for g in lives if min(r["first_ts"] for r in g) > start), default=0)
    take, loose = [], 0
    for o in orders:
        room = room_of(o)
        if room: take += [o] if room in ids else []
        elif when(o) >= start and not (after and when(o) >= after):
            if passenger(o): take.append(o)
            else: loose += 1
    return take, loose


def as_file(orders, rows_of, buyer_of):
    """The orders in the shape live_compare.read_csv() gives."""
    out = {}
    for o in orders:
        rows = rows_of(o); dead = status(o) == "CANCELLED"; name, address = buyer_of(o)
        left = [r for r in rows if r["cancelled_units"] < r["quantity"]]
        out[str(o["id"])] = {"box": package(o), "tracking": (o.get("tracking_number") or "").strip(), "buyer": name, "address": address,
                             "live": 0 if dead else max(1, len(left)), "dead": rows if dead else [],
                             "units": sum(r["quantity"] for r in rows), "cents": sum(int(round(r["revenue"] * 100)) for r in rows)}
    return out


def parts(orders, rows_of):
    """Every part with its item numbers. All orders count, also cancelled and unpaid ones: an auction numbers its
    items 1, 2, 3, so a number nobody has is an item that did not sell, or an order that is missing."""
    got = {}
    for o in orders:
        for r in rows_of(o):
            if not r["sku"].isdigit() or r["is_gift"]: continue
            p = got.setdefault((re.sub(r"\s*(?:[-·|]+\s*)?part\s*\d+\s*$", "", r["product_name"], flags=re.I), part_no(r["product_name"])), {"all": set(), "sold": Counter(), "dead": 0, "wait": 0})
            n = int(r["sku"]); p["all"].add(n)
            if status(o) == "CANCELLED": p["dead"] += 1
            elif status(o) == "UNPAID": p["wait"] += 1
            else: p["sold"][n] += 1
    out = []
    for (base, no), p in sorted(got.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        top = max(p["all"]); gap = [n for n in range(1, top + 1) if n not in p["all"]] if top <= 20000 else []
        out.append({"part": ("%s PART %d" % (base, no)).strip() if no else base, "no": no, "orders": sum(p["sold"].values()), "cancelled": p["dead"], "unpaid": p["wait"],
                    "top": top, "missing": len(gap), "missing_numbers": gap[:50], "twice": sorted(n for n, k in p["sold"].items() if k > 1)[:50]})
    return out


def home(c, oids):
    """The show this live is in already: the one that holds most of its orders, one from a file before one from
    the API. None when it is new."""
    n = Counter()
    for i in range(0, len(oids), 400):
        ch = oids[i:i + 400]
        for r in c.execute("""SELECT s.import_label l, COALESCE(s.import_batch,'')<>'tiktok-api' OR COALESCE(st.csv_at,'')<>'' f, COUNT(DISTINCT i.order_id) n
                FROM shipment_items i JOIN shipments s ON s.shipment_id=i.shipment_id LEFT JOIN show_state st ON st.import_label=s.import_label
                WHERE COALESCE(s.import_label,'')<>'' AND COALESCE(i.cancelled,0)=0 AND i.order_id IN (%s) GROUP BY 1,2""" % ",".join("?" * len(ch)), ch):
            n[(bool(r["f"]), r["l"])] += r["n"]
    return max(n, key=lambda k: (k[0], n[k], k[1])) if n else None


def verify(c, orders, rows_of):
    """Read back from the system what was just written. Returns (problem or '', figures)."""
    want = {str(o["id"]): o for o in orders}; have = {}; boxes = {}
    ids = list(want)
    for i in range(0, len(ids), 400):
        ch = ids[i:i + 400]
        for r in c.execute("""SELECT i.order_id o, i.shipment_id b, COALESCE(i.cancelled,0) x, COALESCE(i.revenue,0) v, COALESCE(s.import_label,'') l, COALESCE(s.tracking_code,'') t, s.status st
                FROM shipment_items i JOIN shipments s ON s.shipment_id=i.shipment_id WHERE i.order_id IN (%s)""" % ",".join("?" * len(ch)), ch):
            have.setdefault(r["o"], []).append(r); boxes[r["b"]] = r
    lost, double, money = [], [], 0
    sold = [k for k, o in want.items() if status(o) != "CANCELLED"]
    for k in sold:
        live = [r for r in have.get(k, []) if not r["x"]]
        whole = all(r["cancelled_units"] >= r["quantity"] for r in rows_of(want[k]))
        if not live and not whole: lost.append(k)
        if len({r["b"] for r in live}) > 1: double.append(k)
        money += sum(int(round(r["v"] * 100)) for r in live)
    lost += [k for k in want if k not in have and k not in lost]
    bad = ""
    if lost: bad = "%d order(s) of this live did not get in" % len(lost)
    elif double: bad = "%d order(s) would be in two boxes" % len(double)
    used = {r["b"] for k in sold for r in have.get(k, []) if not r["x"]}
    return bad, {"orders": len(sold), "cancelled": len(want) - len(sold), "boxes": len(used), "sales": round(money / 100.0, 2),
                 "combined": sum(1 for n in Counter(r["b"] for k in sold for r in {x["b"]: x for x in have.get(k, []) if not x["x"]}.values()).values() if n > 1),
                 "labels": sum(1 for b in used if boxes[b]["t"]), "numbers": (lost or double)[:20]}
