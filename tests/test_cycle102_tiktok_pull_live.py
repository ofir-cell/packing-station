"""cycle-102: selection-only per-live pull for TikTok.

CS picks ONE live from the list and we pull just that live's orders — the API never
auto-fills the warehouse. See _tt_load_live, called by POST /api/tiktok/pull-live, which can also rename the live in the same call.
"""
import uuid


def _shop(A, shop_id):
    c = A.pdb()
    c.execute("INSERT OR REPLACE INTO tiktok_shops(org_id,shop_id,active) VALUES(?,?,1)", (A.DEFAULT_ORG, shop_id))
    c.commit(); c.close()


def _order(oid, room, pkg):
    """A real-shaped order whose line items carry the live room_id (ground truth for 'same live')."""
    return {"id": oid, "order_status": "AWAITING_SHIPMENT", "create_time": 1_700_000_000,
            "packages": [{"id": pkg}],
            "line_items": [{"id": "L" + oid, "seller_sku": "SKU1", "sku_id": "SKU1",
                            "product_name": "Lip Gloss", "sale_price": "5",
                            "package_id": pkg, "room_id": room}],
            "recipient_address": {"full_address": "1 Main St"}}


def _patch_net(appmod, monkeypatch, orders):
    monkeypatch.setattr(appmod, "_tt_valid_token", lambda *a, **k: {"access_token": "x"})
    monkeypatch.setattr(appmod, "_tt_ensure_cipher", lambda org, sid, tok: tok)

    def fake_request(method, url, **k):
        return {"data": {"orders": orders, "total_count": len(orders), "next_page_token": ""}}
    monkeypatch.setattr(appmod, "_tt_request", fake_request)


def _labels(appmod):
    c = appmod.sdb(appmod.DEFAULT_ORG)
    rows = {x["shipment_id"]: x["import_label"] for x in
            c.execute("SELECT shipment_id, import_label FROM shipments WHERE import_batch='tiktok-api'").fetchall()}
    c.close(); return rows


def test_pull_live_only_materializes_chosen_room(appmod, admin, monkeypatch):
    sid = "S-" + uuid.uuid4().hex[:6]; _shop(appmod, sid)
    r1, r2 = "ROOM-A-" + uuid.uuid4().hex[:4], "ROOM-B-" + uuid.uuid4().hex[:4]
    pa, pb = "pkgA-" + uuid.uuid4().hex[:5], "pkgB-" + uuid.uuid4().hex[:5]
    oa, ob = "OA-" + uuid.uuid4().hex[:5], "OB-" + uuid.uuid4().hex[:5]
    _patch_net(appmod, monkeypatch, [_order(oa, r1, pa), dict(_order(ob, r2, pb), create_time=1_700_000_000 - 5 * 86400)])

    res = admin.post("/api/tiktok/pull-live", json={"room_id": r1, "days": 45}, headers=admin.csrf)
    assert res.status_code == 200
    body = res.get_json()
    assert body["ok"] is True
    # Only the chosen live's one order was fetched/stored/materialized.
    assert body["fetched"] == 1
    labels = _labels(appmod)
    assert pa in labels            # chosen room's package became a shipment
    assert pb not in labels        # the other live was NOT pulled in


def test_pull_live_can_rename_the_live(appmod, admin, monkeypatch):
    sid = "S-" + uuid.uuid4().hex[:6]; _shop(appmod, sid)
    room = "ROOM-" + uuid.uuid4().hex[:5]
    pkg = "pkg-" + uuid.uuid4().hex[:5]; oid = "O-" + uuid.uuid4().hex[:5]
    _patch_net(appmod, monkeypatch, [_order(oid, room, pkg)])

    name = "Friday Night Beauty Drop"
    res = admin.post("/api/tiktok/pull-live",
                     json={"room_id": room, "days": 45, "custom_name": name}, headers=admin.csrf)
    assert res.status_code == 200 and res.get_json()["ok"] is True
    # The hand-chosen name wins and is used as the show label for that live's orders.
    assert _labels(appmod).get(pkg) == name
    c = appmod.sdb(appmod.DEFAULT_ORG)
    cust = c.execute("SELECT custom_name FROM tiktok_rooms WHERE room_id=?", (room,)).fetchone()
    c.close()
    assert cust and cust["custom_name"] == name


def test_pull_live_requires_room_id(appmod, admin):
    res = admin.post("/api/tiktok/pull-live", json={"days": 45}, headers=admin.csrf)
    assert res.status_code == 200
    assert res.get_json()["ok"] is False
