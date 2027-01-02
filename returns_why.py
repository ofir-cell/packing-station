"""Why things come back: every TikTok return and refund request, counted by reason, product, live, picker and packer.

Two different questions, kept apart because they have different bases:
  what was asked in the period   reasons, weeks and money, by the day the buyer opened the request
  how often things come back     of the boxes PACKED in the period, how many came back until now. A count alone would only
                                 show who worked most. Boxes packed lately can still come back, so their share still grows.
A request that was cancelled or rejected is not counted, and the screen says how many there were.
No Flask and no network here. Nothing about the buyer is kept."""
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta

MIN = 30                                                        # fewer boxes than this say nothing about a share
REFUNDED = ("RETURN_OR_REFUND_REQUEST_SUCCESS", "RETURN_OR_REFUND_REQUEST_COMPLETE")
NO_REASON = "No reason given"


def ensure(c):
    c.execute("""CREATE TABLE IF NOT EXISTS tt_return_all(return_id TEXT PRIMARY KEY, shop_id TEXT, order_id TEXT, type TEXT, status TEXT, reason TEXT,
                 refund REAL, currency TEXT, created INTEGER, updated INTEGER, items TEXT)""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_tt_return_all_created ON tt_return_all(created)")


def keep(c, shop, n):
    """n: one request as returns_tiktok.parse gives it. The newest answer stays; what TikTok leaves out later is kept."""
    if not n: return
    c.execute("""INSERT INTO tt_return_all VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(return_id) DO UPDATE SET status=excluded.status,type=excluded.type,
                 reason=COALESCE(NULLIF(excluded.reason,''),reason),refund=COALESCE(excluded.refund,refund),currency=COALESCE(NULLIF(excluded.currency,''),currency),
                 updated=excluded.updated,items=CASE WHEN excluded.items='[]' THEN items ELSE excluded.items END WHERE excluded.updated>=tt_return_all.updated""",
              (n["return_id"], str(shop), n["order_id"], n["type"], n["status"], n["reason"], n["refund"], n["currency"], n["created"], n["updated"],
               json.dumps([{"name": i["name"], "sku": i["sku"]} for i in n["items"]])))


def _counted(r): return "CANCEL" not in (r["status"] or "") and "REJECT" not in (r["status"] or "")


def _same(a, b): return " ".join((a or "").split()).lower() == " ".join((b or "").split()).lower()


def _part(name):
    m = re.search(r"Part\s*(\d+)", name or "", re.I); return int(m.group(1)) if m else 0


def _products(c, labels, kit_mark):
    """-> a function that says which products one order line was. Everything is read once, not line by line."""
    exact = {}; single = defaultdict(set); kits = defaultdict(set)
    for m in c.execute("SELECT import_label l,TRIM(COALESCE(sticker_sku,'')) s,part p,product_sku k FROM show_product_map WHERE COALESCE(product_sku,'')<>''"):
        if m["l"] in labels and not m["k"].startswith("NOBC-"): exact[(m["l"], m["s"], m["p"])] = m["k"]; single[(m["l"], m["s"])].add(m["k"])
    for m in c.execute("SELECT import_label l,sticker_sku s,part p,component_sku k FROM show_kit"):
        if m["l"] in labels: kits[(m["l"], str(m["s"]).strip(), m["p"])].add(m["k"])

    def of(ln):
        if ln["dq"] and ln["depleted_sku"] and ln["depleted_sku"] != kit_mark: return {ln["depleted_sku"]}
        k = (ln["label"], ln["sku"], _part(ln["product_name"])); one = single.get(k[:2]) or set()
        got = exact.get(k) or (next(iter(one)) if len(one) == 1 else "")
        return ({got} if got else set()) | kits.get(k, set())
    return of


def _share(groups, base, why, names=None, least=MIN):
    """[{name, n, of, rate, why, why_n}]: the highest share first, and those with too few to judge after them."""
    out = []
    for k, n in groups.items():
        of = base.get(k, 0); top = why[k].most_common(1)[0]
        out.append({"key": k, "name": (names or {}).get(k) or k, "n": n, "of": of, "rate": round(100.0 * n / of, 1) if of else None, "few": of < least, "why": top[0], "why_n": top[1]})
    return sorted(out, key=lambda r: (r["few"], -(r["rate"] or 0) if not r["few"] else -r["n"], -r["n"], str(r["name"])))


def report(c, since, until, kit_mark, reason="", people=False):
    """since, until: seconds. reason: only requests with this reason."""
    rows = [dict(r) for r in c.execute("SELECT * FROM tt_return_all WHERE created>=? ORDER BY created", (since,))]
    good = [r for r in rows if _counted(r)]
    for r in good: r["reason"] = (r["reason"] or "").strip() or NO_REASON
    now_ = [r for r in good if r["created"] < until]; mine = [r for r in now_ if not reason or r["reason"] == reason]
    money = lambda rs: round(sum(r["refund"] or 0 for r in rs), 2)
    by = defaultdict(list)
    for r in now_: by[r["reason"]].append(r)
    out = {"n": len(mine), "left_out": sum(1 for r in rows if r["created"] < until and not _counted(r)), "sent_back": sum(r["type"] != "REFUND" for r in mine), "refund_only": sum(r["type"] == "REFUND" for r in mine),
           "refunded": money([r for r in mine if r["status"] in REFUNDED]), "open": money([r for r in mine if r["status"] not in REFUNDED]), "currency": next((r["currency"] for r in mine if r["currency"]), ""),
           "reasons": sorted(({"reason": k, "n": len(v), "share": round(100.0 * len(v) / len(now_), 1), "money": money(v)} for k, v in by.items()), key=lambda x: (-x["n"], x["reason"])), "min": MIN}
    # weeks, Monday to Sunday, by this business's own clock
    day = lambda t: datetime.fromtimestamp(t).date(); monday = lambda d: d - timedelta(days=d.weekday())
    first, last = day(since), day(until - 1); w = monday(first); weeks = []; count = Counter(monday(day(r["created"])) for r in mine)
    while w <= last: weeks.append({"week": w.isoformat(), "n": count[w], "part": w < first or w + timedelta(days=6) > last or until % 86400 and w + timedelta(days=6) >= last}); w += timedelta(days=7)
    out["weeks"] = [dict(x, part=bool(x["part"])) for x in weeks]

    # of the boxes packed in the period, which came back
    utc = lambda t: datetime.utcfromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S")
    boxes = {r["shipment_id"]: dict(r) for r in c.execute("""SELECT shipment_id,COALESCE(import_label,'') label,TRIM(COALESCE(picked_by,'')) picker,TRIM(COALESCE(packed_by,'')) packer FROM shipments
                                                             WHERE platform='tiktok' AND packed_at>=? AND packed_at<? AND COALESCE(status,'')<>'cancelled'""", (utc(since), utc(until)))}
    of = _products(c, {b["label"] for b in boxes.values()}, kit_mark); lines = defaultdict(list); sold = Counter(); names = {"": "Product not named yet"}
    for r in c.execute("""SELECT i.id,i.shipment_id,i.order_id,TRIM(COALESCE(i.sku,'')) sku,i.product_name,COALESCE(i.quantity,1) q,COALESCE(i.depleted_qty,0) dq,i.depleted_sku,COALESCE(s.import_label,'') label
                          FROM shipment_items i JOIN shipments s ON s.shipment_id=i.shipment_id WHERE s.platform='tiktok' AND s.packed_at>=? AND s.packed_at<? AND COALESCE(s.status,'')<>'cancelled' AND COALESCE(i.cancelled,0)=0""", (utc(since), utc(until))):
        ln = dict(r); ln["products"] = of(ln) or {""}; lines[ln["order_id"]].append(ln)
        for p in ln["products"]: sold[p] += ln["q"]
    came = {}; units = Counter(); why = {k: defaultdict(Counter) for k in ("product", "label", "picker", "packer")}; lost = 0; left = {}
    for r in good:
        if reason and r["reason"] != reason: continue
        mine_ = lines.get(r["order_id"])
        if not mine_: continue                                  # packed in another period, or an order that was never loaded here
        sid = None
        for it in json.loads(r["items"] or "[]"):
            fit = [x for x in mine_ if x["sku"] == it["sku"]]; fit = [x for x in fit if _same(x["product_name"], it["name"])] or fit
            ln = next((x for x in fit if left.setdefault(x["id"], x["q"]) > 0), None)
            if not ln: lost += not fit; continue
            left[ln["id"]] -= 1; sid = sid or ln["shipment_id"]
            for p in ln["products"]: units[p] += 1; why["product"][p][r["reason"]] += 1
        came.setdefault(sid or mine_[0]["shipment_id"], r["reason"])
    for sid, w_ in came.items():
        for k in ("label", "picker", "packer"): why[k][boxes[sid][k]][w_] += 1
    n_of = lambda k: (Counter(boxes[s][k] for s in came), Counter(b[k] for b in boxes.values()))
    skus = [p for p in units if p]
    for i in range(0, len(skus), 400):
        part = skus[i:i + 400]
        for p in c.execute("SELECT sku,name,variant_name FROM products WHERE sku IN (%s)" % ",".join("?" * len(part)), part): names[p["sku"]] = " ".join(x for x in (p["name"], p["variant_name"]) if x)
    out.update(packed=len(boxes), came=len(came), rate=round(100.0 * len(came) / len(boxes), 1) if boxes else None, unmatched=lost,
               products=_share(units, sold, why["product"], names), lives=_share(*n_of("label"), why["label"], {"": "Live not known"}))
    if people: out.update(pickers=_share(*n_of("picker"), why["picker"], {"": "Nobody is written down"}), packers=_share(*n_of("packer"), why["packer"], {"": "Nobody is written down"}))
    return out
