"""One press on Load: the whole live from TikTok, checked, as one show. And after that: the live follows TikTok
until it is packed. TikTok is played by the Shop of test_one_live_per_csv."""
import json, time
import pytest
from test_one_live_per_csv import shop, up, _q, _where, _real_live, _as      # noqa: F401 (fixtures)

SHOW = "SELECT s.shipment_id b, s.status st, COALESCE(s.hold,0) hold, s.hold_reason why, s.held_by who, s.tracking_code t FROM shipments s JOIN shipment_items i ON i.shipment_id=s.shipment_id WHERE i.order_id=? GROUP BY 1"


@pytest.fixture
def load(appmod, shop, admin, monkeypatch):
    monkeypatch.setattr(appmod, "_tt_autosync_on", lambda: False)          # as it is in the real system
    def go(room=None, **more):
        d = admin.post("/api/tiktok/rooms", json={"days": 60}, headers=admin.csrf).get_json(); lives = d["lives"]
        while d["page"]: d = admin.post("/api/tiktok/rooms", json={"days": 60, "page": d["page"], "since": d["since"], "rooms": d["rooms"]}, headers=admin.csrf).get_json(); lives = d["lives"]
        go.lives = lives; room = room or "R" + shop.t
        row = next(x for x in lives if x["room_id"].startswith(room))
        return admin.post("/api/tiktok/pull-live", json=dict({"room_id": row["room_id"], "first": row["first"], "last": row["last"]}, **more), headers=admin.csrf).get_json()
    return go


@pytest.fixture
def follow(appmod, admin):
    c = appmod.sdb(appmod.DEFAULT_ORG); appmod.follow.ensure(c); c.execute("DELETE FROM follow_log"); c.execute("DELETE FROM follow_wait"); c.commit(); c.close()      # the limits count a whole day
    admin.post("/api/tiktok/follow", json={"on": True}, headers=admin.csrf)
    yield lambda: appmod._tt_follow_once(appmod.DEFAULT_ORG)
    admin.post("/api/tiktok/follow", json={"on": False}, headers=admin.csrf)


def _box(A, shop, o):
    r = _q(A, SHOW, o + shop.t); assert len(r) == 1, r; return r[0]


def _one(A, shop, show, n=9):
    w = _where(A, shop); assert len(w) == n and all(len(v) == 1 for v in w.values()) and {v[0][1] for v in w.values()} == {show}; return w


def test_one_press_brings_a_half_opened_live_up_to_date(appmod, shop, load):
    A = appmod; _real_live(A, shop); other = shop.sell("other", 1, room="RO" + shop.t, at=shop.start - 86400)
    before = _where(A, shop)["a0"][0][1]; d = load()
    assert d["ok"] and d["show"] == before and d["orders"] == 7 and d["cancelled"] == 2 and d["boxes"] == 4 and d["combined"] == 1 and d["labels"] == 4
    assert [(p["orders"], p["cancelled"]) for p in d["parts"]] == [] and d["new"] == 2 and d["updated"] == 7      # stickers here are no numbers
    w = _one(A, shop, before)
    assert w["a0"][0][0] == w["a1"][0][0] == w["a2"][0][0] == w["gift"][0][0] == "ALL" and w["dead"][0][3] == w["dead2"][0][3] == 1
    assert w["new"][0][2] == w["gift"][0][2] == "pending" and _box(A, shop, "a0")["t"] == "94ALL" + shop.t
    assert not _q(A, "SELECT 1 FROM tiktok_seen WHERE order_id=?", other)                                     # only this live
    for _ in range(2): d = load(); assert d["ok"] and d["new"] == 0; assert _where(A, shop) == w


def test_the_files_afterwards_change_nothing(appmod, shop, load, up):
    files = _real_live(appmod, shop); d = load(); w = _where(appmod, shop)
    assert up(list(files), label="Another name " + shop.t)["ok"]
    after = _one(appmod, shop, "Another name " + shop.t); assert {k: (v[0][0], v[0][2:]) for k, v in after.items()} == {k: (v[0][0], v[0][2:]) for k, v in w.items()}


def test_parts_with_rooms_of_their_own_are_one_live_and_the_numbers_are_checked(appmod, shop, load):
    shop.start -= 30 * 86400
    for p in (1, 2, 3):
        for n in range(1, 5):
            if (p, n) != (2, 3): shop.sell("p%dn%d" % (p, n), p, sku=str(n), status="CANCELLED" if (p, n) == (1, 2) else "AWAITING_COLLECTION")
    shop.sell("unpaid", 3, sku="5", status="UNPAID"); shop.sell("day2", 1, sku="1", room="RNEXT" + shop.t, at=shop.start + 86400)
    d = load("R1"); assert [x["parts"] for x in load.lives if x["room_id"].startswith("R1")] == [3]
    assert d["ok"] and d["rooms"] == 3 and [(p["no"], p["orders"], p["cancelled"], p["unpaid"], p["missing_numbers"]) for p in d["parts"]] == [(1, 3, 1, 0, []), (2, 3, 0, 0, [3]), (3, 4, 0, 1, [])]
    assert len({v[0][1] for v in _where(appmod, shop).values()}) == 1 and "unpaid" not in _where(appmod, shop) and "day2" not in _where(appmod, shop)
    assert any("not paid" in n["text"] for n in d["notes"]) and any("no label" in n["text"] for n in d["notes"])


def test_shows_of_single_parts_are_joined_and_work_is_kept(appmod, shop, load):
    A = appmod; shop.start -= 31 * 86400; shop.live(parts=3, each=2)
    for o in shop.orders.values(): A._tt_materialize_orders(A.DEFAULT_ORG, [o])
    assert len({v[0][1] for v in _where(A, shop).values()}) == 3
    c = A.sdb(A.DEFAULT_ORG); c.execute("UPDATE shipments SET status='packed', packed_at='x' WHERE shipment_id=?", ("Po10" + shop.t,))
    c.execute("UPDATE shipment_items SET picked=1, depleted_qty=1, depleted_sku='S' WHERE order_id IN (?,?)", ("o10" + shop.t, "o20" + shop.t)); c.commit(); c.close()
    for o in ("o10", "o11", "o20", "o21"): shop.orders[o + shop.t]["packages"] = [{"id": "J" + o[1] + shop.t}]
    lines = "SELECT id, picked, depleted_qty FROM shipment_items WHERE order_id LIKE ? ORDER BY id"; was = _q(A, lines, "%" + shop.t)
    d = load("R1", custom_name="Joined " + shop.t); assert d["ok"] and d["show"] == "Joined " + shop.t
    w = _one(A, shop, "Joined " + shop.t, 6); assert w["o10"][0][:3] == ("Po10", "Joined " + shop.t, "packed") and w["o20"][0][0] == w["o21"][0][0] == "J2"
    assert _q(A, lines, "%" + shop.t) == was and any("stay in their own box" in n["text"] for n in d["notes"])


def test_a_live_that_came_from_a_file_keeps_it(appmod, shop, load, up):
    shop.start -= 32 * 86400; ids = shop.live(parts=2, each=2); assert up(shop.csv(ids))["ok"]
    shop.sell("late", 2, room="R2" + shop.t); shop.orders[ids[0]]["status"] = "CANCELLED"
    d = load("R1", custom_name="No"); assert d["ok"] and d["show"] == "Live " + shop.t and d["new"] == 1
    w = _one(appmod, shop, "Live " + shop.t, 5); assert w["o10"][0][2:] == ("cancelled", 1)


@pytest.mark.parametrize("trouble", ["down", "short", "broken"])
def test_not_all_there_means_nothing_is_written(appmod, shop, load, admin, monkeypatch, trouble):
    A = appmod; _real_live(A, shop)
    before = _q(A, "SELECT shipment_id, status, import_label FROM shipments ORDER BY 1"), _where(A, shop); real = shop.request
    if trouble == "down": shop.fail = True
    if trouble == "short": monkeypatch.setattr(A, "_tt_request", lambda *a, **k: (lambda r: r["data"].update(total_count=99) or r if "orders" in r["data"] and a[1].endswith("search") else r)(real(*a, **k)))
    if trouble == "broken":
        orig = A._tt_apply_order; monkeypatch.setattr(A, "_tt_apply_order", lambda c, o, *a, **k: None if o["id"].startswith("new") else orig(c, o, *a, **k))
    first = min(o["create_time"] for o in shop.orders.values()); last = max(o["create_time"] for o in shop.orders.values())
    d = admin.post("/api/tiktok/pull-live", json={"room_id": "R" + shop.t, "first": first, "last": last}, headers=admin.csrf).get_json()
    assert d["ok"] is False and "Nothing was loaded" in d["error"]
    assert (_q(A, "SELECT shipment_id, status, import_label FROM shipments ORDER BY 1"), _where(A, shop)) == before


# ── after loading ─────────────────────────────────────────────────────────────
def _loaded(A, shop, load):
    _real_live(A, shop); assert load()["ok"]


def test_a_cancelled_order_stops_and_the_rest_of_the_box_goes_on(appmod, shop, load, follow):
    A = appmod; _loaded(A, shop, load); n = _q(A, "SELECT COUNT(*) n FROM shipments")[0]["n"]
    shop.orders["a1" + shop.t]["status"] = shop.orders["b" + shop.t]["status"] = "CANCELLED"; stray = shop.sell("stray", 1, room="RS" + shop.t); follow()
    w = _where(A, shop); assert w["a1"][0][3] == 1 and w["a0"][0][2:] == ("pending", 0) and w["b"][0][2:] == ("cancelled", 1)
    assert "stray" not in w and _q(A, "SELECT COUNT(*) n FROM shipments")[0]["n"] == n and not _q(A, "SELECT 1 FROM tiktok_seen WHERE order_id=?", stray)


def test_a_request_to_cancel_stops_nothing_until_tiktok_cancels(appmod, shop, load, follow, client):
    A = appmod; _real_live(A, shop); shop.orders["b" + shop.t]["is_buyer_request_cancel"] = True      # asked before Load
    d = load(); assert d["ok"] and any("asked to cancel" in n["text"] for n in d["notes"]) and _box(A, shop, "b")["hold"] == 0
    o = shop.orders["a1" + shop.t]; o["is_buyer_request_cancel"] = True                               # asked after it
    shop.returns.append({"return_id": "RQ" + shop.t, "order_id": "a1" + shop.t, "return_type": "REFUND", "return_status": "RETURN_OR_REFUND_REQUEST_PENDING", "update_time": 5}); follow()
    b = _box(A, shop, "a1"); assert b["hold"] == 0 and b["st"] == "pending"
    item = _q(A, "SELECT id FROM shipment_items WHERE order_id=?", "a1" + shop.t)[0]["id"]; _as(A, client, "picker"); h = {"X-CSRF-Token": "tok"}
    assert not client.get("/api/shipment/" + b["t"]).get_json().get("held")
    assert client.post("/api/pick/item/%d/toggle" % item, headers=h, json={}).get_json()["ok"] is True
    assert {r["action"] for r in _q(A, "SELECT action FROM order_events WHERE shipment_id=?", b["b"])} >= {"cancel_asked", "return_request"}
    o["is_buyer_request_cancel"] = False; follow(); assert _where(A, shop)["a1"][0][3] == 0           # refused
    o["status"] = "CANCELLED"; follow(); assert _where(A, shop)["a1"][0][3] == 1                      # cancelled for real
    assert client.post("/api/pick/item/%d/toggle" % _q(A, "SELECT id FROM shipment_items WHERE order_id=?", "a2" + shop.t)[0]["id"], headers=h, json={}).get_json()["ok"] is True


def test_a_hold_that_a_person_set_still_stops_the_box(appmod, shop, load, follow, client, admin):
    A = appmod; _loaded(A, shop, load); b = _box(A, shop, "a0")
    admin.post("/api/control/hold", json={"shipment_id": b["b"], "scope": "both", "reason": "mine"}, headers=admin.csrf)
    shop.orders["a1" + shop.t]["status"] = "CANCELLED"; follow(); assert _box(A, shop, "a0")["why"] == "mine"
    item = _q(A, "SELECT id FROM shipment_items WHERE order_id=?", "a0" + shop.t)[0]["id"]; _as(A, client, "picker"); h = {"X-CSRF-Token": "tok"}
    assert client.get("/api/shipment/" + b["t"]).get_json()["held"] is True
    assert client.post("/api/pick/item/%d/toggle" % item, headers=h, json={}).get_json()["held"] is True
    assert client.post("/api/pick/complete/" + b["b"], headers=h, json={}).get_json()["held"] is True


@pytest.mark.parametrize("o,text", [("b", "Don't ship"), ("a1", "other orders too")])
def test_cancelled_after_packing_warns_a_manager_once(appmod, shop, load, follow, admin, o, text):
    A = appmod; _loaded(A, shop, load); b = _box(A, shop, o)
    c = A.sdb(A.DEFAULT_ORG); c.execute("UPDATE shipments SET status='packed', packed_at='x' WHERE shipment_id=?", (b["b"],)); c.commit(); c.close()
    shop.orders[o + shop.t]["status"] = "CANCELLED"; follow()
    assert text in next(h["hold_reason"] for h in admin.get("/api/control/holds").get_json()["holds"] if h["shipment_id"] == b["b"])
    admin.post("/api/control/release", json={"shipment_id": b["b"]}, headers=admin.csrf); follow(); assert _box(A, shop, o)["hold"] == 0


def test_on_its_way_is_only_noted(appmod, shop, load, follow):
    A = appmod; _loaded(A, shop, load); shop.orders["b" + shop.t].update(status="IN_TRANSIT", is_buyer_request_cancel=True)
    shop.returns.append({"return_id": "RT" + shop.t, "order_id": "b" + shop.t, "return_type": "REFUND", "return_status": "RETURN_OR_REFUND_REQUEST_PENDING", "update_time": 5}); follow(); follow()
    b = _box(A, shop, "b"); assert b["hold"] == 0
    assert sorted(r["action"] for r in _q(A, "SELECT action FROM order_events WHERE shipment_id=? AND action IN ('cancel_asked','return_request')", b["b"])) == ["cancel_asked", "return_request"]


def test_a_push_reaches_only_orders_that_are_here(appmod, shop, load, follow, monkeypatch):
    A = appmod; _loaded(A, shop, load); q = []; monkeypatch.setattr(A, "_tt_enqueue_ingest", lambda org, s, o: q.append(o))
    for kind, status in ((1, "CANCELLED"), (1, "IN_TRANSIT"), (11, "x"), (12, "x")): A._tt_follow_push(A.DEFAULT_ORG, shop.id, kind, "b" + shop.t, status)
    assert q == ["b" + shop.t, "b" + shop.t, "R:b" + shop.t]
    assert A._tt_here(A.DEFAULT_ORG, ["b" + shop.t, "nope"]) == {"b" + shop.t}


def test_paused_or_off_asks_nothing(appmod, shop, load, follow, monkeypatch):
    A = appmod; _loaded(A, shop, load); shop.orders["b" + shop.t]["status"] = "CANCELLED"
    monkeypatch.setattr(A, "_tt_is_paused", lambda org: True); A._tt_follow_all(); assert _where(A, shop)["b"][0][3] == 0
    monkeypatch.setattr(A, "_tt_is_paused", lambda org: False); A._tt_follow_switch(A.DEFAULT_ORG, False); A._tt_follow_all(); assert _where(A, shop)["b"][0][3] == 0


# ── what keeps a mistake from stopping half a live ────────────────────────────
def _floor(A, shop):
    """Everything about this shop's boxes that a worker meets, and the shelf."""
    return (_q(A, "SELECT i.id, i.order_id, i.cancelled, i.cancel_reason, i.picked, i.depleted_qty, s.shipment_id, s.status, COALESCE(s.hold,0) hold FROM shipment_items i JOIN shipments s ON s.shipment_id=i.shipment_id WHERE i.order_id LIKE ? ORDER BY i.id", "%" + shop.t),
            _q(A, "SELECT sku, on_hand FROM products ORDER BY sku"))


def _row(shop, n, status="AWAITING_COLLECTION"): return [shop.sell("z%02d" % i, 1, room="R" + shop.t, status=status) for i in range(n)]


def _picked(A, shop, o, status="picked"):
    """This box is picked (and packed), and its item came off the shelf."""
    b = _box(A, shop, o)["b"]; c = A.sdb(A.DEFAULT_ORG); it = c.execute("SELECT id,sku FROM shipment_items WHERE order_id=?", (o + shop.t,)).fetchone(); show = c.execute("SELECT import_label l FROM shipments WHERE shipment_id=?", (b,)).fetchone()["l"]
    c.execute("INSERT INTO products(sku,name,on_hand) VALUES(?,?,10)", ("K" + shop.t, "K")); c.execute("INSERT INTO show_product_map(import_label,sticker_sku,part,product_sku) VALUES(?,?,1,?)", (show, it["sku"], "K" + shop.t))
    c.execute("UPDATE shipment_items SET picked=1 WHERE id=?", (it["id"],)); c.execute("UPDATE shipments SET status=?, packed_at=CASE WHEN ?='packed' THEN CURRENT_TIMESTAMP END WHERE shipment_id=?", (status, status, b)); A._deplete_stock_for(c, b); c.commit(); c.close()
    return lambda: _q(A, "SELECT on_hand n FROM products WHERE sku=?", "K" + shop.t)[0]["n"]


def _state(admin): return admin.get("/api/tiktok/follow").get_json()


@pytest.mark.parametrize("trouble", ["error", "empty", "only once", "unknown status", "webhook word"])
def test_only_a_clear_answer_given_twice_stops_an_order(appmod, shop, load, follow, monkeypatch, trouble):
    A = appmod; _loaded(A, shop, load); before = _floor(A, shop); o = shop.orders["b" + shop.t]; real = shop.request; n = []; monkeypatch.setattr(A.time, "sleep", lambda s: None)
    o["status"] = {"unknown status": "SOMETHING_NEW", "webhook word": "CANCEL"}.get(trouble, "CANCELLED")
    def odd(method, url, params=None, body=None, **kw):
        if (params or {}).get("ids"):
            n.append(1)
            if trouble == "error" and len(n) > 1: return {"code": 1, "message": "down"}
            if trouble == "empty": return {"code": 0, "data": {}}
            if trouble == "only once" and len(n) > 1: o["status"] = "AWAITING_COLLECTION"
        return real(method, url, params=params, body=body, **kw)
    monkeypatch.setattr(A, "_tt_request", odd); A._tt_follow_all()
    assert _floor(A, shop) == before and not _q(A, "SELECT 1 FROM follow_log") and bool(A._tt_follow_switch(A.DEFAULT_ORG)["error"]) == (trouble == "error")


def test_half_a_live_waits_for_an_admin_and_can_be_put_back(appmod, shop, load, follow, admin):
    A = appmod; _row(shop, 20); _loaded(A, shop, load); before = _floor(A, shop); show = _where(A, shop)["z00"][0][1]
    for i in range(12): shop.orders["z%02d" % i + shop.t]["status"] = "CANCELLED"
    follow(); follow(); w = _state(admin)["wait"]
    assert _floor(A, shop) == before and [(x["show"], x["n"], x["ok"]) for x in w] == [(show, 12, 0)]
    shop.orders["z11" + shop.t]["status"] = "AWAITING_COLLECTION"                                     # meanwhile TikTok took one back
    assert admin.post("/api/tiktok/follow-approve", json={"show": show}, headers=admin.csrf).get_json()["n"] == 12; follow()
    assert sum(v[0][3] for k, v in _where(A, shop).items() if k[0] == "z") == 11 and not _state(admin)["wait"]
    run = _q(A, "SELECT DISTINCT run FROM follow_log"); assert len(run) == 1
    d = admin.post("/api/tiktok/follow-undo", json={"run": run[0]["run"]}, headers=admin.csrf).get_json()
    assert d["ok"] and d["back"] == 11 and _floor(A, shop) == before; follow(); assert _floor(A, shop) == before      # and it stays so


def test_many_small_ones_wait_too(appmod, shop, load, follow, monkeypatch):
    A = appmod; monkeypatch.setattr(A.follow, "RUN_LIMIT", 3); _row(shop, 6); _loaded(A, shop, load)
    for i in range(6):
        shop.orders["z%02d" % i + shop.t]["status"] = "CANCELLED"; follow()
    assert sum(v[0][3] for k, v in _where(A, shop).items() if k[0] == "z") == 3                       # a day's limit, also one at a time


@pytest.mark.parametrize("stage,after", [("picked", "cancelled"), ("packed", "cancelled")])
def test_stock_comes_back_once_and_put_back_takes_it_again(appmod, shop, load, follow, admin, stage, after):
    A = appmod; _loaded(A, shop, load); shelf = _picked(A, shop, "b", stage); assert shelf() == 9; before = _floor(A, shop); shop.orders["b" + shop.t]["status"] = "CANCELLED"
    for _ in range(3): follow(); assert shelf() == 10 and _box(A, shop, "b")["st"] == after
    assert _box(A, shop, "b")["hold"] == (stage == "packed")
    g = _state(admin)["log"][0]; assert admin.post("/api/tiktok/follow-undo", json={"id": g["id"]}, headers=admin.csrf).get_json()["ok"]
    assert shelf() == 9 and _floor(A, shop) == before
    assert not admin.post("/api/tiktok/follow-undo", json={"id": g["id"]}, headers=admin.csrf).get_json()["ok"] and shelf() == 9; follow(); assert shelf() == 9


def test_tiktok_takes_a_cancellation_back(appmod, shop, load, follow):
    A = appmod; _loaded(A, shop, load); before = _floor(A, shop); o = shop.orders["b" + shop.t]; o["status"] = "CANCELLED"; follow(); assert _where(A, shop)["b"][0][3] == 1
    o["status"] = "AWAITING_COLLECTION"; follow(); assert _floor(A, shop) == before; o["status"] = "CANCELLED"; follow(); assert _where(A, shop)["b"][0][3] == 1


def test_a_shipped_box_is_only_noted(appmod, shop, load, follow):
    A = appmod; _loaded(A, shop, load); shelf = _picked(A, shop, "b", "shipped"); shop.orders["b" + shop.t]["status"] = "CANCELLED"; A._tt_follow_one(A.DEFAULT_ORG, shop.id, "b" + shop.t); A._tt_follow_one(A.DEFAULT_ORG, shop.id, "b" + shop.t)
    assert shelf() == 9 and _where(A, shop)["b"][0][2:] == ("shipped", 0) and [r["kind"] for r in _q(A, "SELECT kind FROM follow_log")] == ["gone"]


def test_a_trial_on_chosen_orders_touches_no_other(appmod, shop, load, follow, admin):
    A = appmod; _loaded(A, shop, load); show = _where(A, shop)["b"][0][1]
    for o in ("a1", "b"): shop.orders[o + shop.t]["status"] = "CANCELLED"
    assert admin.post("/api/tiktok/follow", json={"on": True, "orders": "b" + shop.t}, headers=admin.csrf).get_json()["only"] == {"orders": ["b" + shop.t]}
    A._tt_follow_one(A.DEFAULT_ORG, shop.id, "a1" + shop.t); follow(); w = _where(A, shop); assert w["b"][0][3] == 1 and w["a1"][0][3] == 0
    admin.post("/api/tiktok/follow", json={"on": True, "shows": ["Another live"]}, headers=admin.csrf); follow(); A._tt_follow_one(A.DEFAULT_ORG, shop.id, "a1" + shop.t); assert _where(A, shop)["a1"][0][3] == 0
    admin.post("/api/tiktok/follow", json={"on": True, "shows": [show]}, headers=admin.csrf); follow(); assert _where(A, shop)["a1"][0][3] == 1
    assert admin.post("/api/tiktok/follow", json={"on": True, "orders": "b' OR 1"}, headers=admin.csrf).status_code == 400


def test_the_count_changes_nothing_and_is_what_then_happens(appmod, shop, load, follow, admin, client):
    A = appmod; _loaded(A, shop, load); admin.post("/api/tiktok/follow", json={"on": False}, headers=admin.csrf); _picked(A, shop, "b")
    for o in ("a1", "b"): shop.orders[o + shop.t]["status"] = "CANCELLED"
    before = _everything(A); assert admin.post("/api/tiktok/follow-count", json={}, headers=admin.csrf).get_json()["ok"]; A._tt_follow_counts(); assert _everything(A) == before
    d = _state(admin)["count"]; assert d["orders"] == 2 and not d["over"] and [(x["orders"], x["items"], x["picked"], x["units"], x["closed"]) for x in d["lives"]] == [(2, 2, 1, 1, 1)]
    assert {e["order"] for e in d["lives"][0]["examples"]} == {"a1" + shop.t, "b" + shop.t}
    admin.post("/api/tiktok/follow", json={"on": True}, headers=admin.csrf); follow(); assert {r["order_id"] for r in _q(A, "SELECT order_id FROM follow_log")} == {"a1" + shop.t, "b" + shop.t}
    shop.fail = True; admin.post("/api/tiktok/follow-count", json={}, headers=admin.csrf); A.time.sleep, keep = (lambda s: None), A.time.sleep
    try: A._tt_follow_counts()
    finally: A.time.sleep = keep
    assert _state(admin)["count"]["error"]; _as(A, client, "manager")
    for u in ("follow-count", "follow-undo", "follow-approve", "follow"): assert client.post("/api/tiktok/" + u, json={}, headers={"X-CSRF-Token": "tok"}).status_code in (302, 403)


def _everything(A):
    """Every row of every table of the company. tiktok_asked and audit_log only note that somebody pressed Load."""
    c = A.sdb(A.DEFAULT_ORG)
    try:
        names = [r["name"] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT IN ('tiktok_asked','audit_log')")]
        return {t: sorted(repr(tuple(r)) for r in c.execute("SELECT * FROM " + t)) for t in names}
    finally: c.close()


def test_load_again_fills_in_nothing_that_is_there_already(appmod, shop, load, admin):
    """A neighbouring live, a live half picked and half packed, stock that was taken, a box a manager cancelled:
    pressing Load again leaves every single row of the company as it was."""
    A = appmod; _real_live(A, shop); sku = "ST" + shop.t; near = shop.sell("near", 1, room="RN" + shop.t, at=shop.start - 86400)
    shop.orders[near].update(status="AWAITING_COLLECTION", tracking_number="94near" + shop.t)
    c = A.sdb(A.DEFAULT_ORG); c.execute("INSERT INTO products(sku,name,on_hand) VALUES(?,?,10)", (sku, sku)); c.commit(); c.close()
    assert load("RN")["ok"]; beside = _q(A, "SELECT * FROM shipments WHERE shipment_id LIKE ?", "Pnear%"); show = load()["show"]
    assert _q(A, "SELECT * FROM shipments WHERE shipment_id LIKE ?", "Pnear%") == beside
    c = A.sdb(A.DEFAULT_ORG)
    for st in ("a0", "b"): c.execute("INSERT INTO show_product_map(import_label,sticker_sku,part,product_sku) VALUES(?,?,1,?)", (show, st, sku))
    line = lambda o, **k: c.execute("UPDATE shipment_items SET %s WHERE order_id=?" % ",".join(x + "=?" for x in k), (*k.values(), o + shop.t))
    line("a0", picked=1, picked_at="2026-12-31 20:00:00")                                                   # a box half picked
    line("b", picked=1, picked_at="2026-12-31 20:00:00", pack_scanned_qty=1, pack_method="scan", pack_scanned_at="2026-12-31 21:00:00", item_weight_g=55)
    c.execute("UPDATE shipments SET status='packed', packed_by='pat', packed_at='2026-12-31 21:00:00' WHERE shipment_id=?", ("Pb" + shop.t,))
    c.execute("UPDATE shipments SET status='issue', flag_reason='missing' WHERE shipment_id=?", ("Pnew" + shop.t,)); c.commit()
    for b in ("ALL", "Pb"): A._deplete_stock_for(c, b + shop.t); A._recompute_shipment_weight(c, b + shop.t, overhead=30)
    c.commit(); c.close(); stock = lambda: _q(A, "SELECT on_hand FROM products WHERE sku=?", sku)[0]["on_hand"]; assert stock() == 8
    assert admin.post("/api/pick/resolve/Pnew" + shop.t, json={"action": "cancel"}, headers=admin.csrf).get_json()["ok"]
    was = _everything(A); assert was["shipments"] and was["cancelled_orders"]
    for room in (None, "RN", None):
        d = load(room); assert d["ok"] and d["new"] == 0; now = _everything(A)
        assert {t: (set(now[t]) - set(was.get(t, [])), set(was.get(t, [])) - set(now[t])) for t in now if now[t] != was.get(t)} == {}
    assert stock() == 8 and _box(A, shop, "new")["st"] == "cancelled"


def test_an_order_tiktok_really_took_back_comes_back_after_a_manager_cancelled(appmod, shop, load):
    A = appmod; _loaded(A, shop, load); o = shop.orders["b" + shop.t]; o["status"] = "CANCELLED"; load(); assert _box(A, shop, "b")["st"] == "cancelled"
    o["status"] = "AWAITING_COLLECTION"; assert load()["ok"] and _box(A, shop, "b")["st"] == "pending"
