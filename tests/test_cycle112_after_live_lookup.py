"""cycle-112: After-Live solution lookup — find the order(s) a leftover sticker belongs to within a
live, with tracking, pick status and the full box, so staff can hold the mismatched order. Admin/
manager/cs only.
"""
import uuid


def _seed(sdb):
    label = "Live " + uuid.uuid4().hex[:5]
    c = sdb()
    a = "A-" + uuid.uuid4().hex[:4]; b = "B-" + uuid.uuid4().hex[:4]
    # Order A: has sticker 53 PART 1 (picked), plus another item
    c.execute("INSERT INTO shipments(shipment_id,tracking_code,status,import_label,platform,picked_by,picked_at) "
              "VALUES(?,?,?,?,'tiktok','Maria','2026-12-24T01:10:00')", (a, "9400"+a, "picked", label))
    c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,picked) VALUES(?,?,?,?,1,1)", (a, "OA", "53", "HERA PART 1"))
    c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,picked) VALUES(?,?,?,?,1,1)", (a, "OA", "99", "HERA PART 1"))
    # Order B: has sticker 53 PART 2 (not picked)
    c.execute("INSERT INTO shipments(shipment_id,tracking_code,status,import_label,platform) VALUES(?,?,?,?,'tiktok')", (b, "9400"+b, "pending", label))
    c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,picked) VALUES(?,?,?,?,1,0)", (b, "OB", "53", "HERA PART 2"))
    c.commit(); c.close()
    return label, a, b


def test_lookup_returns_all_matches(appmod, admin, sdb):
    label, a, b = _seed(sdb)
    d = admin.get("/api/after-live/lookup?show=" + label + "&sticker=53").get_json()
    assert d["ok"] and d["count"] == 2
    byid = {m["shipment_id"]: m for m in d["matches"]}
    assert a in byid and b in byid
    assert byid[a]["status"] == "picked" and byid[a]["picked_by"] == "Maria"
    assert len(byid[a]["items"]) == 2                      # whole box returned
    assert byid[b]["status"] == "pending"


def test_lookup_filters_by_part(appmod, admin, sdb):
    label, a, b = _seed(sdb)
    d1 = admin.get("/api/after-live/lookup?show=" + label + "&sticker=53&part=2").get_json()
    assert [m["shipment_id"] for m in d1["matches"]] == [b]   # only the PART 2 order
    d2 = admin.get("/api/after-live/lookup?show=" + label + "&sticker=53&part=1").get_json()
    assert [m["shipment_id"] for m in d2["matches"]] == [a]


def test_lookup_requires_show_and_sticker(appmod, admin):
    assert admin.get("/api/after-live/lookup?sticker=53").get_json()["ok"] is False
    assert admin.get("/api/after-live/lookup?show=X").get_json()["ok"] is False


def test_after_live_shows_window_and_done(appmod, admin, sdb):
    """Shows list = last 10 days, excluding DONE shows (fairer than the 5-day cleanup list)."""
    tag = uuid.uuid4().hex[:5]
    recent = "Recent " + tag; old = "Old " + tag; done = "Done " + tag
    c = sdb()
    c.execute("INSERT INTO shipments(shipment_id,status,import_label,platform,imported_at) VALUES(?,?,?,'tiktok',datetime('now'))",
              ("r-"+tag, "pending", recent))
    c.execute("INSERT INTO shipments(shipment_id,status,import_label,platform,imported_at) VALUES(?,?,?,'tiktok',datetime('now','-20 days'))",
              ("o-"+tag, "pending", old))                 # older than 10 days → excluded
    c.execute("INSERT INTO shipments(shipment_id,status,import_label,platform,imported_at) VALUES(?,?,?,'tiktok',datetime('now'))",
              ("d-"+tag, "pending", done))
    c.execute("INSERT INTO show_state(import_label,done) VALUES(?,1) ON CONFLICT(import_label) DO UPDATE SET done=1", (done,))
    c.commit(); c.close()
    labels = {s["label"] for s in admin.get("/api/after-live/shows").get_json()["shows"]}
    assert recent in labels
    assert old not in labels          # >10 days
    assert done not in labels         # marked DONE


def test_lookup_admin_only(appmod, client, sdb):
    label, a, b = _seed(sdb)
    with client.session_transaction() as s:
        s.clear(); s.update(user="worker1", role="worker", roles=["worker"], org=appmod.DEFAULT_ORG)
    client.set_cookie("csrf_token", "tok")
    r = client.get("/api/after-live/lookup?show=" + label + "&sticker=53")
    assert r.status_code in (401, 403)
