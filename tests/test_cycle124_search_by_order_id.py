"""cycle-124: every code/search box also accepts the platform ORDER NUMBER (TikTok / Whatnot),
not just the tracking number — resolved via the order id stored on the line items.

- _resolve_shipment_by_code falls back to order_id (tried LAST, so a real tracking never loses).
- Global navbar search (/api/search) surfaces an order matched by its order number.
- Packing Videos (/api/recordings?q=) finds the recording for a typed order id.
"""
import csv
import uuid


def _seed_order(sdb, *, tracking, order_id, with_item=True):
    tag = uuid.uuid4().hex[:4]
    sid = "S-" + tag
    c = sdb()
    c.execute("INSERT INTO shipments(shipment_id,tracking_code,status,import_label,platform,imported_at) "
              "VALUES(?,?,'pending',?,'tiktok',datetime('now'))", (sid, tracking, "Live " + tag))
    if with_item:
        c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity) VALUES(?,?,'1','Item',1)",
                  (sid, order_id))
    c.commit(); c.close()
    return sid


def test_resolver_finds_by_order_id(appmod, sdb):
    oid = "577787860435" + uuid.uuid4().int.__str__()[:6]
    sid = _seed_order(sdb, tracking="9400TRK" + oid[-4:], order_id=oid)
    c = sdb()
    try:
        row = appmod._resolve_shipment_by_code(c, oid)
    finally:
        c.close()
    assert row and row["shipment_id"] == sid


def test_resolver_tracking_still_wins(appmod, sdb):
    """A real tracking scan must never be overridden by an order-id collision."""
    code = "88899977" + uuid.uuid4().int.__str__()[:6]
    tracked = _seed_order(sdb, tracking=code, order_id="other-order")   # tracking == the code
    _seed_order(sdb, tracking="9400OTHER", order_id=code)              # a different order whose id == code
    c = sdb()
    try:
        row = appmod._resolve_shipment_by_code(c, code)
    finally:
        c.close()
    assert row["shipment_id"] == tracked      # exact tracking wins over the order-id fallback


def test_global_search_by_order_id(appmod, admin, sdb):
    oid = "612300" + uuid.uuid4().int.__str__()[:8]
    _seed_order(sdb, tracking="9400G" + oid[-4:], order_id=oid)
    d = admin.get("/api/search?q=" + oid).get_json()
    orders = [g for g in d["groups"] if g["type"] == "orders"]
    assert orders, "no Orders group returned"
    assert any(("#" + oid) in it["sub"] for it in orders[0]["items"])


def test_recordings_by_order_id(appmod, admin, sdb):
    oid = "720011" + uuid.uuid4().int.__str__()[:8]
    trk = "9405RECORD" + oid[-4:]
    _seed_order(sdb, tracking=trk, order_id=oid)
    # write a recording log row for that tracking
    path = appmod.log_file(appmod.DEFAULT_ORG)
    with open(path, "w", newline="") as f:
        w = csv.writer(f); w.writerow(appmod.LOG_FIELDS)
        w.writerow([trk, "S1", "2026-12-27", "10:00:00", "4", "S1_" + trk + ".mp4", "", "Maria"])
    d = admin.get("/api/recordings?q=" + oid).get_json()
    vids = [it for it in d["items"] if it.get("tracking") == trk]
    assert vids and vids[0]["video_url"].endswith(trk + ".mp4")
