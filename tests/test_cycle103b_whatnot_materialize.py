"""cycle-103b: materialize a Whatnot live into shipments (the money-pipeline write path).

Mirrors the TikTok materializer's invariants: isolated as import_batch='whatnot-api', dedupe
vs CSV, stock deducted once (depleted_* preserved), never move warehouse progress backwards,
giveaways by transaction_type, and a live pulled before the label exists still builds (pickable).
All tests feed a pre-collected dict, so no network.
"""
import uuid

SHOW = {"show_id": "11111111-b6a3-4d01-bae6-ba7c8541a72d",   # distinct from other test files (shared DB)
        "title": "FREE SHIPPING THURSDAY", "status": "ended",
        "start": "2026-12-17T11:29:44.820Z", "end": "2026-12-18T05:12:10.850Z"}


def _item(order_id, ship, title, qty=1, sku=""):
    return {"item_id": "it-" + uuid.uuid4().hex[:5], "order_id": order_id, "product_id": "p1",
            "variant_id": "v1", "title": title, "sku": sku, "qty": qty, "shipment_id": ship}


def _order(oid, ship, title, status="pending_fulfillment", ttype="auction", cancelled_at=None):
    return {"order_id": oid, "show_id": SHOW["show_id"], "status": status,
            "transaction_type": ttype, "total": 4.0, "cancelled_at": cancelled_at,
            "failure_reason": None, "created_at": "2026-12-18T05:00:00.000Z",
            "items": [_item(oid, ship, title)], "shipment_ids": [ship], "label_ready": True}


def _collected(orders, ships=None, labels_pending=0):
    return {"ok": True, "show": SHOW, "orders": orders, "ships": ships or {},
            "count": len(orders), "labels_pending": labels_pending}


def _ship_row(appmod, ship_id):
    c = appmod.sdb(appmod.DEFAULT_ORG)
    r = c.execute("SELECT status, platform, import_batch, import_label, tracking_code, ship_by "
                  "FROM shipments WHERE shipment_id=?", (ship_id,)).fetchone()
    c.close()
    return dict(r) if r else None


def test_materialize_builds_shipments_and_giveaway(appmod):
    tag = uuid.uuid4().hex[:5]
    a, b = "pk-a-" + tag, "pk-b-" + tag
    ships = {a: {"shipment_id": a, "status": "created", "tracking_code": None, "dropoff_due": "2026-12-22T05:00:00.000Z"}}
    col = _collected([
        _order("WOa-" + tag, a, "HERA BEAUTY #2235"),
        _order("WOb-" + tag, b, "GIVEAWAY ITEM", ttype="giveaway"),
    ], ships=ships)
    res = appmod._wn_materialize_show(appmod.DEFAULT_ORG, SHOW["show_id"], collected=col)
    assert res["ok"] and res["loaded"] == 2
    ra = _ship_row(appmod, a)
    assert ra["import_batch"] == "whatnot-api" and ra["platform"] == "whatnot"
    assert ra["status"] == "pending" and ra["import_label"].startswith("FREE SHIPPING THURSDAY")
    assert ra["ship_by"] and ra["ship_by"] > 0          # dropoff_due → ship_by
    assert _ship_row(appmod, b)["status"] == "giveaway"


def test_label_pending_still_builds_without_tracking(appmod):
    tag = uuid.uuid4().hex[:5]; s = "pk-np-" + tag
    # No entry in ships → label not made yet; must still build, tracking null.
    col = _collected([_order("WOnp-" + tag, s, "HERA BEAUTY #9")], ships={}, labels_pending=1)
    res = appmod._wn_materialize_show(appmod.DEFAULT_ORG, SHOW["show_id"], collected=col)
    assert res["ok"] and res["loaded"] == 1
    row = _ship_row(appmod, s)
    assert row is not None and row["tracking_code"] is None   # pickable, label pending


def test_repull_keeps_progress_and_fills_tracking(appmod):
    tag = uuid.uuid4().hex[:5]; s = "pk-rp-" + tag; oid = "WOrp-" + tag
    appmod._wn_materialize_show(appmod.DEFAULT_ORG, SHOW["show_id"],
                                collected=_collected([_order(oid, s, "HERA #1")], ships={}))
    c = appmod.sdb(appmod.DEFAULT_ORG)
    c.execute("UPDATE shipments SET status='packed' WHERE shipment_id=?", (s,))
    c.execute("UPDATE shipment_items SET picked=1, depleted_qty=1, depleted_sku='HERA #1' WHERE shipment_id=?", (s,))
    c.commit(); c.close()
    # Re-pull, now the label exists (tracking present).
    ships = {s: {"shipment_id": s, "status": "label_created", "tracking_code": "9400111899223", "dropoff_due": ""}}
    appmod._wn_materialize_show(appmod.DEFAULT_ORG, SHOW["show_id"],
                                collected=_collected([_order(oid, s, "HERA #1")], ships=ships))
    row = _ship_row(appmod, s)
    assert row["status"] == "packed"                 # progress NOT moved backwards
    assert row["tracking_code"] == "9400111899223"   # tracking filled on re-pull
    c = appmod.sdb(appmod.DEFAULT_ORG)
    it = c.execute("SELECT picked, depleted_qty FROM shipment_items WHERE shipment_id=?", (s,)).fetchone()
    c.close()
    assert it["picked"] == 1 and it["depleted_qty"] == 1   # stock deducted once, markers kept


def test_cancelled_order_marks_cancelled(appmod):
    tag = uuid.uuid4().hex[:5]; s = "pk-cx-" + tag
    col = _collected([_order("WOcx-" + tag, s, "HERA #2", status="cancelled",
                             cancelled_at="2026-12-18T06:00:00.000Z")])
    res = appmod._wn_materialize_show(appmod.DEFAULT_ORG, SHOW["show_id"], collected=col)
    assert res["ok"]
    assert _ship_row(appmod, s)["status"] == "cancelled"


def test_dedupe_against_csv_shipment(appmod):
    tag = uuid.uuid4().hex[:5]; s = "pk-csv-" + tag; oid = "WOcsv-" + tag
    c = appmod.sdb(appmod.DEFAULT_ORG)
    c.execute("INSERT INTO shipments(shipment_id,status,import_batch,import_label,platform) "
              "VALUES(?,?,?,?,'whatnot')", (s, "pending", "csv", "Old CSV Show"))
    c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity) "
              "VALUES(?,?,?,?,1)", (s, oid, "HERA #3", "HERA #3"))
    c.commit(); c.close()
    # API pull of the same order (different shipment id) must skip it — no duplicate.
    col = _collected([_order(oid, "pk-api-" + tag, "HERA #3")])
    res = appmod._wn_materialize_show(appmod.DEFAULT_ORG, SHOW["show_id"], collected=col)
    assert res["skipped"] >= 1 and res["loaded"] == 0
    assert _ship_row(appmod, "pk-api-" + tag) is None     # API did not create a duplicate
