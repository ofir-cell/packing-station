"""Returns that TikTok approved and that are on their way back, and our answer to TikTok when the box is here.

Two things, each with its own switch, both off until an admin turns them on:
  read  what TikTok says about approved returns is kept in tt_return. It sends TikTok nothing.
  send  an admin or a manager answers TikTok about ONE box that was received: approve (TikTok refunds the
        buyer, and that can't be taken back) or reject. tt_return_send makes sure one return is answered once:
        the row is claimed before TikTok is called, and an answer whose outcome is unknown can only be sent
        again as the very same answer, under the same key.
Receiving a box, its photos and the warehouse decision never send anything.
No Flask and no network here; the app hands in connections and TikTok's answers."""
import json
import re

ON_WAY = ("AWAITING_BUYER_SHIP", "BUYER_SHIPPED_ITEM")
MAILED = "BUYER_SHIPPED_ITEM"                                   # the only status in which a received box can be answered
REFUNDED = ("RETURN_OR_REFUND_REQUEST_SUCCESS", "RETURN_OR_REFUND_REQUEST_COMPLETE")
REJECTED = "REJECT_RECEIVE_PACKAGE"
CHECK = "SELLER_RESPOND_RECEIVE_PACKAGE"                        # TikTok waits for us to look at the box
SAYS = {"AWAITING_BUYER_SHIP": "Approved, not mailed yet", MAILED: "Mailed back", REFUNDED[0]: "Approved, TikTok is refunding the buyer",
        REFUNDED[1]: "Refunded", REJECTED: "Rejected after the check", "RETURN_OR_REFUND_REQUEST_CANCEL": "Cancelled"}
LATE_DAYS, KEEP_DAYS, SEND_WAIT = 14, 45, 300
SOON = 48 * 3600                                                # TikTok sets a deadline weeks ahead as soon as a box is mailed
GROUPS = ("answer", "check", "transit", "label", "refunded")
NOT_FOR_SALE = ("damaged", "empty", "wrong item")               # conditions that don't go back on the shelf


def ensure(c):
    c.execute("""CREATE TABLE IF NOT EXISTS tt_return(return_id TEXT PRIMARY KEY, shop_id TEXT, order_id TEXT, type TEXT, status TEXT, reason TEXT,
                 tracking TEXT, tracking_key TEXT, carrier TEXT, created INTEGER, updated INTEGER, mailed_at INTEGER, waits INTEGER DEFAULT 0,
                 deadline INTEGER, refund REAL, currency TEXT, quick INTEGER DEFAULT 0, items TEXT, case_id INTEGER, seen INTEGER)""")
    for col in ("tracking_key", "order_id", "case_id"): c.execute("CREATE INDEX IF NOT EXISTS idx_tt_return_%s ON tt_return(%s)" % (col, col))
    c.execute("""CREATE TABLE IF NOT EXISTS tt_return_send(return_id TEXT PRIMARY KEY, case_id INTEGER, decision TEXT, body TEXT, amount REAL, who TEXT,
                 at INTEGER, tries INTEGER DEFAULT 0, state TEXT, answer TEXT)""")
    c.execute("CREATE TABLE IF NOT EXISTS tt_return_note(id INTEGER PRIMARY KEY AUTOINCREMENT, return_id TEXT, at INTEGER, who TEXT, note TEXT)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_tt_return_note ON tt_return_note(return_id)")
    # shelf: NULL = by itself (see LIVE), 1 = a person archived it, 0 = a person brought it back
    for table, cols in (("return_items", (("product_sku", "TEXT"), ("restocked_qty", "INTEGER DEFAULT 0"))), ("tt_return", (("shelf", "INTEGER"), ("shelf_who", "TEXT"), ("shelf_at", "INTEGER")))):
        have = {r[1] for r in c.execute("PRAGMA table_info(%s)" % table)}
        for col, kind in cols:
            if have and col not in have:
                try: c.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, col, kind))
                except Exception as e:
                    if "duplicate" not in str(e).lower(): raise  # another worker added it just now


def key(code): return re.sub(r"[^0-9A-Z]", "", str(code or "").upper())


def _num(v):
    try: return round(float(v), 2)
    except (TypeError, ValueError): return None


def _int(v):
    try: return int(v)
    except (TypeError, ValueError): return 0


def says(status): return SAYS.get(status) or (status or "").replace("_", " ").capitalize()


# ── what TikTok tells us ──────────────────────────────────────────────────────

def parse(r):
    """One return as TikTok sends it, in our words. None when it has no number."""
    rid = str(r.get("return_id") or "")
    if not rid: return None
    act = next((a for a in r.get("seller_next_action_response") or [] if a.get("action") == CHECK), None)
    money = r.get("refund_amount") or {}
    items = [{"name": li.get("product_name") or "", "variant": li.get("sku_name") or "", "sku": (li.get("seller_sku") or "").strip(),
              "image": (li.get("product_image") or {}).get("url") or ""} for li in r.get("return_line_items") or []]
    return {"return_id": rid, "order_id": str(r.get("order_id") or ""), "type": (r.get("return_type") or "").upper(), "status": (r.get("return_status") or "").upper(),
            "reason": (r.get("return_reason_text") or r.get("return_reason") or "")[:200], "tracking": (r.get("return_tracking_number") or "").strip(),
            "carrier": (r.get("return_provider_name") or "")[:60], "created": _int(r.get("create_time")), "updated": _int(r.get("update_time")),
            "waits": 1 if act else 0, "deadline": _int((act or {}).get("deadline")) or None, "refund": _num(money.get("refund_total")),
            "currency": money.get("currency") or "", "quick": 1 if r.get("is_quick_refund") else 0, "items": items}


def save(c, shop, r, now):
    """Keep one answer from TikTok. A request that was not approved, and a refund with nothing to send back, are left out.
    Returns the row, or None when there is nothing to keep."""
    n = parse(r)
    if not n or n["type"] == "REFUND": return None
    old = get(c, n["return_id"])
    if not old and n["status"] not in ON_WAY: return None
    if old and (old["updated"] or 0) > n["updated"]: return old                      # an older answer that arrived late
    if old:
        n["tracking"] = n["tracking"] or old["tracking"] or ""; n["carrier"] = n["carrier"] or old["carrier"] or ""
        n["items"] = n["items"] or old["items"]; n["refund"] = old["refund"] if n["refund"] is None else n["refund"]
    mailed = (old or {}).get("mailed_at") or (n["updated"] or now if n["status"] == MAILED else None)
    c.execute("""INSERT INTO tt_return(return_id,shop_id,order_id,type,status,reason,tracking,tracking_key,carrier,created,updated,mailed_at,waits,deadline,refund,currency,quick,items,seen)
                 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(return_id) DO UPDATE SET shop_id=excluded.shop_id,status=excluded.status,type=excluded.type,reason=excluded.reason,
                 tracking=excluded.tracking,tracking_key=excluded.tracking_key,carrier=excluded.carrier,updated=excluded.updated,mailed_at=excluded.mailed_at,waits=excluded.waits,
                 deadline=excluded.deadline,refund=excluded.refund,currency=excluded.currency,quick=excluded.quick,items=excluded.items,seen=excluded.seen""",
              (n["return_id"], str(shop), n["order_id"], n["type"], n["status"], n["reason"], n["tracking"], key(n["tracking"]), n["carrier"], n["created"], n["updated"],
               mailed, n["waits"], n["deadline"], n["refund"], n["currency"], n["quick"], json.dumps(n["items"]), now))
    # An answer of ours whose outcome was unknown: TikTok now shows that it arrived.
    done = "approve" if n["status"] in REFUNDED else "reject" if n["status"] == REJECTED else ""
    if done: c.execute("UPDATE tt_return_send SET state='sent', answer=? WHERE return_id=? AND decision=? AND state IN ('unknown','sending')", (says(n["status"]), n["return_id"], done))
    row = get(c, n["return_id"])
    if not row["case_id"] and row["tracking_key"] and len(row["tracking_key"]) >= 8:  # the box came before TikTok told us its tracking
        for k in c.execute("SELECT id,tracking_in FROM return_cases WHERE COALESCE(voided,0)=0 AND COALESCE(platform_request_id,'')='' AND COALESCE(tracking_in,'')<>'' ORDER BY id DESC LIMIT 500").fetchall():
            if row["tracking_key"] in codes(k["tracking_in"]):
                attach(c, row, k["id"]); row["case_id"] = k["id"]
                c.execute("INSERT INTO return_log(case_id,actor,action,old_value,new_value) VALUES(?,'TikTok','linked','',?)", (k["id"], "TikTok return " + row["return_id"])); break
    return row


def get(c, rid):
    r = c.execute("SELECT * FROM tt_return WHERE return_id=?", (str(rid),)).fetchone()
    return _row(r) if r else None


def of_case(c, cid): return [_row(r) for r in c.execute("SELECT * FROM tt_return WHERE case_id=? ORDER BY return_id", (cid,))]


def _row(r):
    d = dict(r); d["items"] = json.loads(d["items"] or "[]"); return d


def open_ids(c, shop): return [r["return_id"] for r in c.execute("SELECT return_id FROM tt_return WHERE shop_id=? AND status IN (?,?)", (str(shop),) + ON_WAY)]


# ── a box is scanned ──────────────────────────────────────────────────────────

def codes(scan):
    """What a scanned label can stand for. A USPS barcode carries the ZIP before its 22 digits."""
    k = key(scan)
    return [k] + ([k[-22:]] if k.isdigit() and 23 <= len(k) <= 40 else [])


def find(c, scan):
    """Every TikTok return in the box with this label: by return tracking, then by return or order number."""
    ks = codes(scan)
    if len(ks[0]) < 8: return []
    rows = c.execute("SELECT * FROM tt_return WHERE tracking_key IN (%s)" % ",".join("?" * len(ks)), ks).fetchall()
    if not rows and len(ks[0]) > 12: rows = c.execute("SELECT * FROM tt_return WHERE length(tracking_key)>=12 AND instr(?,tracking_key)>0", (ks[0],)).fetchall()
    if not rows: rows = c.execute("SELECT * FROM tt_return WHERE return_id=? OR (order_id=? AND status IN (?,?))", (str(scan).strip(), str(scan).strip()) + ON_WAY).fetchall()
    return sorted((_row(r) for r in rows), key=lambda r: r["return_id"])


def _same(a, b): return " ".join((a or "").split()).lower() == " ".join((b or "").split()).lower()


def lines(c, row):
    """The returned items only, as our order lists them (sticker and listing name). TikTok sends one line per unit."""
    box = [dict(r) for r in c.execute("SELECT sku,product_name FROM shipment_items WHERE order_id=? ORDER BY id", (row["order_id"],))] if row["order_id"] else []
    out = {}
    for it in row["items"]:
        hit = [b for b in box if (b["sku"] or "").strip() == it["sku"] and _same(b["product_name"], it["name"])]
        hit = hit or [b for b in box if it["sku"] and (b["sku"] or "").strip() == it["sku"]] or [b for b in box if _same(b["product_name"], it["name"])]
        if not hit and len(box) == 1: hit = box
        names = {((b["sku"] or "").strip(), b["product_name"] or "") for b in hit}
        k = names.pop() if len(names) == 1 else (it["sku"], it["name"])              # two lines fit: say what TikTok said, not a guess
        out[k] = out.get(k, 0) + 1
    return [{"sku": s, "product_name": n, "qty_expected": q} for (s, n), q in out.items()]


def attach(c, row, cid):
    """This case is this return. Fills in what the scan could not know, and the returned items when none are listed."""
    c.execute("UPDATE tt_return SET case_id=? WHERE return_id=?", (cid, row["return_id"]))
    box = c.execute("""SELECT s.shipment_id,s.import_label,s.buyer_username,s.buyer_name FROM shipments s JOIN shipment_items i ON i.shipment_id=s.shipment_id
                       WHERE i.order_id=? ORDER BY s.imported_at DESC LIMIT 1""", (row["order_id"],)).fetchone() if row["order_id"] else None
    c.execute("""UPDATE return_cases SET platform='tiktok', platform_request_id=?, platform_order_no=?, order_id=?, return_type='customer_return',
                 outbound_shipment_id=COALESCE(?,outbound_shipment_id), import_label=COALESCE(?,import_label), customer_username=COALESCE(?,customer_username),
                 customer_name=COALESCE(?,customer_name), updated_at=CURRENT_TIMESTAMP WHERE id=?""",
              (row["return_id"], row["order_id"], row["order_id"]) + ((box["shipment_id"], box["import_label"], box["buyer_username"], box["buyer_name"]) if box else (None,) * 4) + (cid,))
    if not c.execute("SELECT 1 FROM return_items WHERE case_id=?", (cid,)).fetchone():
        for it in lines(c, row): c.execute("INSERT INTO return_items(case_id,sku,product_name,qty_expected) VALUES(?,?,?,?)", (cid, it["sku"] or None, it["product_name"] or None, it["qty_expected"]))


# ── the screen ────────────────────────────────────────────────────────────────

# On the list, and not in the archive: still open at TikTok and not answered by us, or refunded while the box was never
# received here. A person's own choice goes first. s = our answer. Takes ON_WAY, REFUNDED and the oldest mailing day.
LIVE = """(CASE WHEN r.shelf IS NOT NULL THEN r.shelf=0 WHEN COALESCE(s.state,'')='sent' THEN 0 WHEN r.status IN (?,?) THEN 1
           ELSE r.status IN (?,?) AND r.case_id IS NULL AND COALESCE(r.mailed_at,0)>? END)"""
FROM = "FROM tt_return r LEFT JOIN tt_return_send s ON s.return_id=r.return_id WHERE "


def is_archived(c, rid, now): return not c.execute("SELECT 1 " + FROM + "r.return_id=? AND " + LIVE, (rid,) + ON_WAY + REFUNDED + (now - KEEP_DAYS * 86400,)).fetchone()


def shelve(c, rid, on, who, now): c.execute("UPDATE tt_return SET shelf=?, shelf_who=?, shelf_at=? WHERE return_id=?", (1 if on else 0, who, now, rid))


def notes(c, rid): return [dict(r) for r in c.execute("SELECT at,who,note FROM tt_return_note WHERE return_id=? ORDER BY id DESC", (rid,))]


def group(r, now):
    if r["case_id"]: return "answer" if r["status"] == MAILED else ""
    if r["status"] in REFUNDED: return "refunded"
    return "label" if r["status"] == ON_WAY[0] else ("check" if r["waits"] and (r["deadline"] or now) <= now + SOON else "transit") if r["status"] == MAILED else ""


def on_the_way(c, now, which="", q="", money=False, limit=300):
    """The list of the tab and how many are in each group. answer = received here, TikTok still waits for an answer."""
    args = ON_WAY + REFUNDED + (now - KEEP_DAYS * 86400,); q = (q or "").strip().lower()
    counts = dict.fromkeys(GROUPS + ("late", "all"), 0); counts["archive"] = c.execute("SELECT COUNT(*) " + FROM + "NOT " + LIVE, args).fetchone()[0]; out = []
    if which == "archive":
        like = "%" + q.replace("\\", "").replace("%", "").replace("_", "\\_") + "%"
        found = FROM + "NOT " + LIVE + " AND LOWER(r.order_id||' '||COALESCE(r.tracking,'')||' '||r.return_id||' '||COALESCE(r.reason,'')||' '||COALESCE(r.items,'')) LIKE ? ESCAPE '\\'"
        total = c.execute("SELECT COUNT(*) " + found, args + (like,)).fetchone()[0]
        for r in c.execute("SELECT r.* " + found + " ORDER BY COALESCE(r.shelf_at,s.at,r.updated) DESC LIMIT ?", args + (like, limit)).fetchall(): out.append(_shown(_row(r), "done", False, money))
    rows = [_row(r) for r in c.execute("SELECT r.* " + FROM + LIVE, args)]
    for r in rows:
        g = group(r, now) or "done"                                # done = a closed one that a person brought back
        late = g in ("transit", "check") and (r["mailed_at"] or now) < now - LATE_DAYS * 86400
        if g in counts: counts[g] += 1
        counts["all"] += 1; counts["late"] += late
        if which == "archive" or which and which != "all" and not (which == g or (which == "late" and late)): continue
        if q and q not in " ".join([r["order_id"], r["tracking"] or "", r["return_id"], r["reason"] or ""] + [i["name"] + " " + i["variant"] + " " + i["sku"] for i in r["items"]]).lower(): continue
        out.append(_shown(r, g, late, money))
    said = {r["return_id"]: (r["n"], r["note"]) for r in c.execute("SELECT return_id,COUNT(*) n,note,MAX(id) FROM tt_return_note GROUP BY return_id")}
    for x in out: x["notes"], x["note"] = said.get(x["return_id"], (0, ""))
    if which == "archive": return {"rows": out, "counts": counts, "more": max(0, total - limit)}
    out.sort(key=lambda x: ({"label": 1, "refunded": 2, "done": 3}.get(x["group"], 0), x["deadline"] or 1 << 40, x["mailed_at"] or 0, x["return_id"]))
    return {"rows": out[:limit], "counts": counts, "more": max(0, len(out) - limit)}


def _shown(r, g, late, money):
    """One return as the screens get it. The refund only for those who may see it."""
    return {"return_id": r["return_id"], "order_id": r["order_id"], "group": g, "late": late, "says": says(r["status"]), "reason": r["reason"], "tracking": r["tracking"], "carrier": r["carrier"],
            "mailed_at": r["mailed_at"], "deadline": r["deadline"] if r["status"] == MAILED else None, "items": r["items"], "case_id": r["case_id"], "refund": r["refund"] if money else None, "currency": r["currency"]}


# ── our answer ────────────────────────────────────────────────────────────────

def answer_of(c, rid):
    r = c.execute("SELECT return_id,case_id,decision,body,amount,who,at,tries,state,answer FROM tt_return_send WHERE return_id=?", (rid,)).fetchone()
    return dict(r) if r else None


def claim(c, rid, cid, decision, body, amount, who, now):
    """Take this return before TikTok is called, so that it is answered once. -> (key, body to send, "") or (None, None, why not)."""
    c.execute("BEGIN IMMEDIATE")
    try:
        s = answer_of(c, rid); tries = 0; why = ""
        if s:
            tries = s["tries"]
            word = "approval" if s["decision"] == "approve" else "rejection"
            if s["state"] == "sent": why = "%s already sent the %s to TikTok" % (s["who"], word)
            elif s["state"] == "sending" and now - s["at"] < SEND_WAIT: why = "%s is sending an answer right now" % s["who"]
            elif s["state"] in ("sending", "unknown"):
                if s["decision"] != decision: why = "We don't know yet if the %s from before reached TikTok, so another answer can't be sent. Look at it in Seller Center" % word
                body = json.loads(s["body"])                     # the very same answer again, never a new one
            else: tries += 1                                     # TikTok refused the last one: this is a new answer
        if why: c.rollback(); return None, None, why
        c.execute("INSERT OR REPLACE INTO tt_return_send(return_id,case_id,decision,body,amount,who,at,tries,state,answer) VALUES(?,?,?,?,?,?,?,?,'sending','')",
                  (rid, cid, decision, json.dumps(body), amount, who, now, tries))
        c.commit()
    except Exception: c.rollback(); raise
    return "return-%s-%s-%d" % (rid, decision, tries), body, ""


def finish(c, rid, state, answer):
    c.execute("UPDATE tt_return_send SET state=?, answer=? WHERE return_id=? AND state<>'sent'", (state, str(answer)[:300], rid)); c.commit()


def why_not(row, case_status, decision, shown, photos, reason):
    """What stops this answer, in plain words, before TikTok is asked anything. "" = go on."""
    if case_status in ("matched", "unmatched"): return "Save the box on the Receive screen first"
    if row["status"] != MAILED: return "TikTok is not waiting for an answer: " + says(row["status"])
    if row["refund"] is None: return "TikTok did not say how much the refund is. Answer this one in Seller Center"
    if _num(shown) != row["refund"]: return "The refund is now %.2f %s. Look at it again before you answer" % (row["refund"], row["currency"])
    if decision == "reject":
        if row["quick"]: return "TikTok already refunded this one quickly, and it can't be rejected"
        if not reason: return "Choose a reason"
        if not photos: return "Take at least one photo of what came back. TikTok asks for proof"
    return ""
