"""Warehouse holds block picking and packing on every action path.

hold=1, hold_scope 'pack' (the default) blocks packing only.
hold_scope 'both' blocks packing and picking.
A normal order is unchanged.
"""
import io
import uuid

HOLD_MSG = "This order is on hold. Please check with a manager."


def _as(client, A, role, user):
    with client.session_transaction() as s:
        s.update(user=user, role=role, roles=[role], org=A.DEFAULT_ORG, name=user)
    client.set_cookie("csrf_token", "tok")
    return {"X-CSRF-Token": "tok"}


def _ship(A, items=None):
    """One pending order. `items` is a list of (sku, name, cancelled)."""
    c = A.sdb(A.DEFAULT_ORG)
    sid = "H" + uuid.uuid4().hex[:9]
    trk = "92" + uuid.uuid4().hex[:14]
    c.execute("""INSERT INTO shipments(shipment_id,status,platform,import_batch,import_label,tracking_code,buyer_username,buyer_name)
                 VALUES(?,'pending','tiktok','b','Hold Live',?,?,?)""", (sid, trk, "janed", "Jane D"))
    ids = []
    for sku, name, cancelled in (items or [("214", "Serum Part 1", 0)]):
        c.execute("""INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,cancelled)
                     VALUES(?,?,?,?,1,?)""", (sid, "O" + sid, sku, name, cancelled))
        ids.append(c.execute("SELECT id FROM shipment_items WHERE shipment_id=? ORDER BY id DESC LIMIT 1", (sid,)).fetchone()["id"])
    c.commit(); c.close()
    return sid, trk, ids


def _hold(client, hdr, trk, scope):
    r = client.post("/api/control/hold", json={"trk": trk, "scope": scope, "reason": "check"}, headers=hdr)
    assert r.status_code == 200 and r.get_json()["ok"] is True


def _assert_blocked(resp):
    assert resp.status_code == 409, resp.get_data(as_text=True)[:300]
    d = resp.get_json()
    assert d["ok"] is False
    assert d["error"] == "order_on_hold"
    assert d["message"] == HOLD_MSG
    return d


def _status(A, sid):
    c = A.sdb(A.DEFAULT_ORG)
    st = c.execute("SELECT status FROM shipments WHERE shipment_id=?", (sid,)).fetchone()["status"]
    picked = c.execute("SELECT COALESCE(SUM(picked),0) n FROM shipment_items WHERE shipment_id=? AND COALESCE(cancelled,0)=0", (sid,)).fetchone()["n"]
    c.close()
    return st, picked


def test_next_pick_target_skips_cancelled_lines(appmod):
    A = appmod
    # Warehouse order is show date, then part, then sticker — not insertion order.
    # The cancelled line would be "next" if we only skipped already-picked lines.
    items = [
        {"id": 3, "sku": "200", "product_name": "Live 3/1/26 Part 2", "picked": 0, "cancelled": 0},
        {"id": 9, "sku": "10", "product_name": "Live 1/2/26 Part 1", "picked": 0, "cancelled": 1},
        {"id": 1, "sku": "5", "product_name": "Live 1/2/26 Part 1", "picked": 0, "cancelled": 0},
        {"id": 4, "sku": "8", "product_name": "Live 1/2/26 Part 1", "picked": 1, "cancelled": 0},
    ]
    nxt = A._next_pick_target(items)
    assert nxt["id"] == 1                       # earliest show, part 1, lowest sticker, not cancelled
    items[2]["picked"] = 1                      # that real line is now picked
    nxt = A._next_pick_target(items)
    assert nxt["id"] == 3                       # the later real line, never the cancelled one
    items[0]["picked"] = 1
    assert A._next_pick_target(items) is None   # only a cancelled line is left — offer nothing


def test_pick_detail_next_item_is_never_cancelled(appmod, client):
    A = appmod
    wh = _as(client, A, "worker", "worker1")
    sid, trk, ids = _ship(A, items=[
        ("200", "Live 3/1/26 Part 2", 0),
        ("10", "Live 1/2/26 Part 1", 1),     # cancelled — must not be next
        ("5", "Live 1/2/26 Part 1", 0),
    ])
    d = client.get("/api/pick/" + sid, headers=wh)
    assert d.status_code == 200
    body = d.get_json()
    assert body["ok"] is True
    assert body["next_item_id"] == ids[2]       # sticker 5, not the cancelled sticker 10
    # Pick the real next line; the remaining target is sticker 200, still not the cancelled line.
    assert client.post("/api/pick/item/%d/toggle" % ids[2], headers=wh).get_json()["ok"] is True
    body = client.get("/api/pick/" + sid, headers=wh).get_json()
    assert body["next_item_id"] == ids[0]


def test_hold_blocks_every_pack_and_pick_path(appmod, client):
    A = appmod
    mgr = _as(client, A, "admin", "admin")
    wk = A.app.test_client()
    wh = _as(wk, A, "worker", "worker1")

    # ── scope both: picking and packing are refused, the order stays pending ──
    sid, trk, ids = _ship(A)
    _hold(client, mgr, trk, "both")
    iid = ids[0]

    _assert_blocked(wk.get("/api/shipment/" + trk, headers=wh))
    _assert_blocked(wk.get("/api/pick/" + sid, headers=wh))
    _assert_blocked(wk.post("/api/pick/complete/" + sid, headers=wh))
    _assert_blocked(wk.post("/api/pick/item/%d/toggle" % iid, headers=wh))
    _assert_blocked(wk.post("/api/pick/item/%d/scan" % iid, json={"code": "0123456789055"}, headers=wh))
    _assert_blocked(wk.post("/api/pick/item/%d/skip" % iid, json={}, headers=wh))
    _assert_blocked(wk.post("/api/pick/item/%d/kit-add" % iid, json={"code": "0123456789055"}, headers=wh))
    _assert_blocked(wk.post("/api/pick/item/%d/photo" % iid, headers=wh,
                            data={"file": (io.BytesIO(b"\xff\xd8\xff\xd9"), "p.jpg")},
                            content_type="multipart/form-data"))
    _assert_blocked(wk.post("/api/pick/item/%d/kit-photo" % iid, headers=wh,
                            data={"file": (io.BytesIO(b"\xff\xd8\xff\xd9"), "k.jpg")},
                            content_type="multipart/form-data"))
    _assert_blocked(wk.post("/api/pick/issue/" + sid, json={"reason": "missing"}, headers=wh))
    _assert_blocked(wk.post("/api/pack/begin", json={"tracking": trk}, headers=wh))
    _assert_blocked(wk.post("/api/pack/scan", json={"tracking": trk, "code": "0123456789055"}, headers=wh))
    up = wk.post("/api/upload", headers=wh, data={"tracking": trk, "station": "S1", "duration": "3"},
                 content_type="multipart/form-data")
    _assert_blocked(up)
    assert _status(A, sid) == ("pending", 0)

    # ── scope pack: packing is refused, picking still works ──
    sid2, trk2, ids2 = _ship(A)
    _hold(client, mgr, trk2, "pack")
    _assert_blocked(wk.get("/api/shipment/" + trk2, headers=wh))
    _assert_blocked(wk.post("/api/upload", headers=wh, data={"tracking": trk2, "station": "S1", "duration": "2"},
                            content_type="multipart/form-data"))
    _assert_blocked(wk.post("/api/pack/begin", json={"tracking": trk2}, headers=wh))
    pick = wk.get("/api/pick/" + sid2, headers=wh)
    assert pick.status_code == 200 and pick.get_json()["held"] is False and pick.get_json()["ok"] is True
    done = wk.post("/api/pick/complete/" + sid2, headers=wh)
    assert done.status_code == 200 and done.get_json()["ok"] is True
    assert _status(A, sid2)[0] == "picked"


def test_normal_order_is_not_blocked(appmod, client):
    A = appmod
    wh = _as(client, A, "worker", "worker1")
    sid, trk, ids = _ship(A)
    detail = client.get("/api/pick/" + sid, headers=wh)
    assert detail.status_code == 200 and detail.get_json()["ok"] is True
    assert detail.get_json()["next_item_id"] == ids[0]
    tog = client.post("/api/pick/item/%d/toggle" % ids[0], headers=wh)
    assert tog.status_code == 200 and tog.get_json()["picked"] == 1
    done = client.post("/api/pick/complete/" + sid, headers=wh)
    assert done.status_code == 200 and done.get_json()["ok"] is True
    up = client.post("/api/upload", headers=wh, data={"tracking": trk, "station": "S1", "duration": "4"},
                     content_type="multipart/form-data")
    assert up.status_code == 200 and up.get_json()["ok"] is True
    assert _status(A, sid)[0] == "packed"
    # The pick screen itself refuses a cancelled line as the scan target.
    assert "!arr[ci].it.cancelled && !arr[ci].it.picked" in A.PICK_HTML
