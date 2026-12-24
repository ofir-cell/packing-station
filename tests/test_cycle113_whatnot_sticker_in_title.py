"""cycle-113: Whatnot live auctions carry the physical sticker number inside the item TITLE as
'#NNN' (e.g. 'HERA BEAUTY #850') and send a null sku. Before this fix the whole title was stored as
the sku, so nothing in the warehouse could be found by its sticker number — the picker grouped by
title text and the After-Live lookup by number returned nothing ('doesn't pull any product').

The fix: (1) materialization stores the extracted number as the sku (keeping the full title as the
product name), and (2) the After-Live lookup matches by the '#NNN' in the title too, so lives already
loaded under the old behaviour resolve without a re-pull.
"""
import uuid


def test_sticker_extracted_from_title(appmod):
    f = appmod._wn_sticker_from_title
    assert f("HERA BEAUTY #850") == "850"
    assert f("HERA BEAUTY # 847") == "847"
    assert f("GLOW SERUM") == ""          # no sticker in title
    assert f("") == ""


def test_materialize_stores_number_as_sku(appmod, sdb):
    """A collected Whatnot order (sku null, number in the title) materializes with sku='850'."""
    org = appmod.DEFAULT_ORG
    show_id = "show-" + uuid.uuid4().hex[:6]
    oid = "O-" + uuid.uuid4().hex[:6]
    sid = "WNS-" + uuid.uuid4().hex[:6]
    collected = {"ok": True, "show": {"show_id": show_id, "title": "HERA " + show_id, "start": ""},
                 "ships": {}, "labels_pending": 0,
                 "orders": [{"order_id": oid, "show_id": show_id, "status": "pending",
                             "transaction_type": "auction", "total": 11.0, "cancelled_at": None,
                             "created_at": "2026-12-24T17:00:00Z",
                             "items": [{"title": "HERA BEAUTY #850", "sku": "", "sticker": "850",
                                        "qty": 1, "shipment_id": sid}],
                             "shipment_ids": [sid]}]}
    res = appmod._wn_materialize_show(org, show_id, collected=collected)
    assert res["ok"] and res["loaded"] == 1
    c = sdb()
    try:
        row = c.execute("SELECT sku, product_name FROM shipment_items WHERE order_id=?", (oid,)).fetchone()
    finally:
        c.close()
    assert row["sku"] == "850"                      # pickable by the sticker number
    assert row["product_name"] == "HERA BEAUTY #850"  # full title kept for display


def _seed_whatnot_old(sdb):
    """A live loaded under the OLD behaviour: sku == the whole title."""
    label = "Live " + uuid.uuid4().hex[:5]
    a = "A-" + uuid.uuid4().hex[:4]
    c = sdb()
    c.execute("INSERT INTO shipments(shipment_id,tracking_code,status,import_label,platform,picked_by,picked_at) "
              "VALUES(?,?,?,?,'whatnot','Maria','2026-12-24T01:10:00')", (a, "9400"+a, "picked", label))
    c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,picked) VALUES(?,?,?,?,1,1)",
              (a, "OA", "HERA BEAUTY #41", "HERA BEAUTY #41"))
    c.commit(); c.close()
    return label, a


def test_lookup_finds_whatnot_by_number_on_old_data(appmod, admin, sdb):
    """The reported bug: After-Live by number '41' finds the Whatnot order even though the stored
    sku is still the full title."""
    label, a = _seed_whatnot_old(sdb)
    d = admin.get("/api/after-live/lookup?show=" + label + "&sticker=41").get_json()
    assert d["ok"] and d["count"] == 1
    assert d["matches"][0]["shipment_id"] == a
    # a wrong number must NOT match (no loose substring matching: '4' != '41')
    assert admin.get("/api/after-live/lookup?show=" + label + "&sticker=4").get_json()["count"] == 0


def test_lookup_still_matches_tiktok_numeric_sku(appmod, admin, sdb):
    """The TikTok path (sku is the bare number) keeps working unchanged."""
    label = "Live " + uuid.uuid4().hex[:5]
    a = "T-" + uuid.uuid4().hex[:4]
    c = sdb()
    c.execute("INSERT INTO shipments(shipment_id,status,import_label,platform) VALUES(?,?,?,'tiktok')", (a, "pending", label))
    c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,picked) VALUES(?,?,?,?,1,0)",
              (a, "OT", "53", "HERA PART 1"))
    c.commit(); c.close()
    d = admin.get("/api/after-live/lookup?show=" + label + "&sticker=53").get_json()
    assert d["ok"] and [m["shipment_id"] for m in d["matches"]] == [a]
