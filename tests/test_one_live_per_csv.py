"""One live = one show, however many parts TikTok makes of it.

TikTok opens a new live room for every part, so the API used to put up a show per part. Now:
  - what the API sends stays hidden (tiktok_seen) until the CSV of the live is uploaded;
  - the CSV says which orders are one live; orders are matched by order number;
  - when the two agree the live opens by itself, with all its parts; when they don't, nothing is
    written and the admin sees exactly what differs, and decides;
  - what TikTok says afterwards (cancelled, delivered) reaches the live, and never opens another one.

TikTok is a fake. Nothing leaves the machine.
"""
import csv, io, time, uuid

import pytest

HEAD = ["Order ID", "Order Status", "Cancel Reason", "Package ID", "Tracking ID", "Seller SKU", "Product Name", "Quantity",
        "SKU Subtotal After Discount", "Buyer Username", "Recipient", "Address Line 1", "City", "State", "Zipcode", "Created Time"]


class Shop:
    """A seller's TikTok: orders by id, served by the order search and the order detail calls."""
    def __init__(self, A, monkeypatch):
        self.A, self.t, self.orders, self.since, self.asked, self.fail = A, uuid.uuid4().hex[:6], {}, [], [], False
        self.id = "SHOP-" + self.t
        self.start = int(time.time()) - 3 * 3600
        c = A.pdb(); self.others = [r["shop_id"] for r in c.execute("SELECT shop_id FROM tiktok_shops WHERE active=1")]
        c.execute("UPDATE tiktok_shops SET active=0")
        c.execute("INSERT INTO tiktok_shops(org_id,shop_id,active) VALUES(?,?,1)", (A.DEFAULT_ORG, self.id)); c.commit(); c.close()
        monkeypatch.setattr(A, "_tiktok_ready", lambda: True)
        monkeypatch.setattr(A, "_tt_autosync_on", lambda: True)
        monkeypatch.setattr(A, "_tt_is_paused", lambda org: False)
        monkeypatch.setattr(A, "_tt_cutover", lambda org: 0)
        monkeypatch.setattr(A, "_tt_valid_token", lambda org, s: {"access_token": "t", "shop_cipher": "c"} if s == self.id else None)
        monkeypatch.setattr(A, "_tt_ensure_cipher", lambda org, s, tok: tok)
        monkeypatch.setattr(A, "_tt_request", self.request)

    def request(self, method, url, params=None, body=None, **kw):
        if url.endswith("/orders/search"):
            b = body or {}; self.since.append(b.get("update_time_ge")); self.asked.append(b)
            if self.fail: return {"code": 1, "message": "down"}
            rows = [o for o in self.orders.values() if b.get("create_time_ge", 0) <= o["create_time"] < b.get("create_time_lt", 9e12)]; i = int((params or {}).get("page_token") or 0)
            return {"code": 0, "data": {"orders": rows[i:i + 3], "next_page_token": str(i + 3) if i + 3 < len(rows) else "", "total_count": len(rows)}}
        if "/orders" in url and (params or {}).get("ids"):
            return {"code": 1, "message": "down"} if self.fail else {"code": 0, "data": {"orders": [self.orders[x] for x in params["ids"].split(",") if x in self.orders]}}
        return {"code": 0, "data": {}}

    def sell(self, oid, part, pkg=None, sku=None, price=10, buyer=None, at=None, status="AWAITING_SHIPMENT", room=None, qty=1):
        oid += self.t
        self.orders[oid] = {
            "id": oid, "status": status, "buyer_nickname": buyer or ("b" + oid), "create_time": at or self.start + part * 1800 + len(self.orders),
            "packages": [{"id": (pkg or "P" + oid[:-6]) + self.t}], "recipient_address": {"full_address": "1 Main", "name": "N"},
            "line_items": [{"id": "L%d" % n, "seller_sku": sku or oid[:-6], "sku_id": "1", "product_name": "Lip Show %s PART %d" % (self.t, part),
                            "sale_price": str(price), "room_id": room if room is not None else "R%d%s" % (part, self.t)} for n in range(qty)]}
        return oid

    def live(self, parts=3, each=2):
        return [self.sell("o%d%d" % (p, n), p) for p in range(1, parts + 1) for n in range(each)]

    def sweep(self): self.A._tt_sweep_once(7200)

    def csv(self, oids=None, **change):
        """The seller's export of these orders. change: {order: {column: value}}"""
        out = io.StringIO(); w = csv.DictWriter(out, HEAD); w.writeheader()
        for oid in (oids if oids is not None else list(self.orders)):
            o = self.orders[oid]; li = o["line_items"][0]; pkg = (o["packages"] or [{"id": ""}])[0]["id"]
            row = {"Order ID": oid + "\t", "Order Status": "To ship", "Package ID": pkg + "\t", "Tracking ID": "94" + pkg,
                   "Seller SKU": li["seller_sku"], "Product Name": li["product_name"], "Quantity": len(o["line_items"]),
                   "SKU Subtotal After Discount": float(li["sale_price"]) * len(o["line_items"]), "Buyer Username": o["buyer_nickname"], "Recipient": "N",
                   "Address Line 1": o["buyer_nickname"] + " street", "City": "Davie", "State": "FL", "Zipcode": "33314", "Created Time": "01/01/2027 01:00:00 AM"}
            row.update(change.get(oid, {})); w.writerow(row)
        return out.getvalue().encode()


@pytest.fixture
def shop(appmod, monkeypatch):
    s = Shop(appmod, monkeypatch); yield s
    c = appmod.pdb(); c.execute("DELETE FROM tiktok_shops WHERE shop_id=?", (s.id,))
    for o in s.others: c.execute("UPDATE tiktok_shops SET active=1 WHERE shop_id=?", (o,))
    c.commit(); c.close()


def _as(A, client, role):
    """Signed in as a user that exists (an unknown one is signed out before any screen is reached)."""
    users = A.ldj(A.USERS_FILE) if A.os.path.exists(A.USERS_FILE) else {}
    users["t-" + role] = {"role": role, "name": role, "org": A.DEFAULT_ORG, "password": "x"}
    A.svj(A.USERS_FILE, users)
    with client.session_transaction() as s:
        s.clear(); s.update(user="t-" + role, name=role, role=role, roles=[role], org=A.DEFAULT_ORG)


@pytest.fixture
def up(admin, shop):
    def go(data, label=None, **form):
        files = [(io.BytesIO(d), "x%d.csv" % i) for i, d in enumerate(data if isinstance(data, list) else [data])]
        r = admin.post("/api/shipments/import", data=dict({"label": label or "Live " + shop.t, "force": "1", "file": files}, **form),
                       headers=admin.csrf, content_type="multipart/form-data")
        assert r.status_code == 200, r.status_code
        return r.get_json()
    return go


def _q(A, sql, *a):
    c = A.sdb(A.DEFAULT_ORG)
    try: return [dict(r) for r in c.execute(sql, a).fetchall()]
    finally: c.close()


def _where(A, shop):
    """{order: [(box, show, box status, cancelled)]} of this shop's orders, without the test's suffix."""
    out = {}
    for r in _q(A, """SELECT i.order_id o, s.shipment_id b, s.import_label l, s.status st, COALESCE(i.cancelled,0) x FROM shipment_items i
                      JOIN shipments s ON s.shipment_id=i.shipment_id WHERE i.order_id LIKE ? ORDER BY i.id""", "%" + shop.t):
        out.setdefault(r["o"][:-6], []).append((r["b"].replace(shop.t, ""), r["l"], r["st"], r["x"]))
    return out


def _kinds(d): return {i["kind"]: i["count"] for i in d["check"]["issues"]}


# ── hidden until the CSV ──────────────────────────────────────────────────────
def test_nothing_the_api_sends_opens_a_show(appmod, shop, admin):
    A = appmod; ids = shop.live(parts=4)
    before = _q(A, "SELECT COUNT(*) n FROM shipments")[0]["n"]
    for _ in range(3): shop.sweep()                                   # again and again, as the loop does
    for oid in ids: A._tt_ingest_order(A.DEFAULT_ORG, shop.id, oid)    # and every push
    assert _where(A, shop) == {} and _q(A, "SELECT COUNT(*) n FROM shipments")[0]["n"] == before
    d = admin.post("/api/tiktok/pull", json={"days": 3}, headers=admin.csrf).get_json()
    assert d["ok"] and d["shows"] == [] and _where(A, shop) == {}
    w = A._tt_waiting(A.DEFAULT_ORG)
    assert w["orders"] >= 8 and w["parts"] >= 4 and w["since_text"]


def test_a_reprint_that_finds_nothing_opens_no_show(appmod, shop, admin, monkeypatch):
    monkeypatch.setattr(appmod, "_tt_autosync_on", lambda: False)      # as it is today: reprint still asks TikTok
    shop.live()
    d = admin.post("/api/reprint", json={"show": "Some show", "sticker": "999"}, headers=admin.csrf).get_json()
    assert d.get("not_found") and d.get("pulled") and _where(appmod, shop) == {}


def test_two_sweeps_at_once_and_midnight_change_nothing(appmod, shop):
    import threading
    day = int(time.time()) // 86400 * 86400
    for n in range(6): shop.sell("m%d" % n, 1, at=day - 300 + n * 100)   # one part across midnight
    ts = [threading.Thread(target=shop.sweep) for _ in range(3)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert _where(appmod, shop) == {}
    assert len(_q(appmod, "SELECT 1 FROM tiktok_seen WHERE shop_id=?", shop.id)) == 6


def test_waiting_orders_are_kept_without_buyer_details(appmod, shop):
    shop.sell("p", 1, buyer="secretname"); shop.sweep()
    row = _q(appmod, "SELECT * FROM tiktok_seen WHERE shop_id=?", shop.id)[0]
    assert "secretname" not in str(row) and "1 Main" not in str(row)


def test_hidden_orders_are_for_the_admin_only(appmod, shop, client):
    shop.live(); shop.sweep()
    for role in ("cs", "worker", "manager"):
        _as(appmod, client, role)
        for path in ("waiting", "status", "rooms", "delivery-overview", "export-orders", "routing", "live-detail", "part-shows"):
            assert client.get("/api/tiktok/" + path).status_code in (302, 401, 403), (role, path)
        for path in ("/api/shows", "/api/shipments", "/api/shows/recent", "/api/pick/shows", "/api/search/o10" + shop.t):
            r = client.get(path); print(role, path, r.status_code)
            assert shop.t not in r.get_data(as_text=True).replace("o10" + shop.t, ""), (role, path)
        assert role == "worker" or client.get("/api/shows").status_code == 200


def test_sweep_goes_back_to_where_the_last_whole_one_began(appmod, shop):
    shop.live(); now = time.time()
    shop.sweep(); assert shop.since[0] < now - 13 * 86400               # first time: two weeks
    n = len(shop.since); shop.sweep(); assert now - 7300 < shop.since[n] <= now - 7100
    appmod._tt_swept_at(appmod.DEFAULT_ORG, shop.id, int(now - 3 * 86400))   # it was paused for three days
    shop.fail = True; n = len(shop.since); shop.sweep()
    shop.fail = False; m = len(shop.since); shop.sweep()
    for i in (n, m): assert abs(shop.since[i] - (now - 3 * 86400 - 120)) < 5   # a failed sweep doesn't count


# ── the CSV opens one live ────────────────────────────────────────────────────
def test_all_parts_become_one_live_by_themselves(appmod, shop, up):
    A = appmod; ids = shop.live(parts=5); shop.sweep()
    d = up(shop.csv())
    assert d["ok"] and d["joined"]["matched"] == 10 and len(d["joined"]["parts"]) == 5 and not d["joined"]["accepted"]
    w = _where(A, shop)
    assert len(w) == 10 and all(len(v) == 1 and v[0][1] == "Live " + shop.t for v in w.values())
    n = len(_q(A, "SELECT 1 FROM shipments WHERE import_label=?", "Live " + shop.t))
    for _ in range(2): shop.sweep()                                   # and it stays one
    for oid in ids: A._tt_ingest_order(A.DEFAULT_ORG, shop.id, oid)
    assert _where(A, shop) == w and len(_q(A, "SELECT 1 FROM shipments WHERE import_label=?", "Live " + shop.t)) == n


def test_a_buyer_in_two_parts_gets_the_one_box_of_the_file(appmod, shop, up):
    shop.sell("x1", 1, pkg="BOX", buyer="amy"); shop.sell("x2", 3, pkg="BOX", buyer="amy"); shop.sell("y", 2)
    shop.sweep(); assert up(shop.csv())["ok"]
    w = _where(appmod, shop)
    assert w["x1"][0][0] == w["x2"][0][0] == "BOX"


def test_uploading_again_changes_nothing(appmod, shop, up):
    shop.live(); shop.sweep(); up(shop.csv()); w = _where(appmod, shop)
    _q(appmod, "SELECT 1")
    c = appmod.sdb(appmod.DEFAULT_ORG)
    c.execute("UPDATE shipments SET status='packed', packed_at='2027-01-01T01:00:00' WHERE shipment_id=?", ("Po10" + shop.t,))
    c.execute("UPDATE shipment_items SET picked=1, picked_at='x', depleted_qty=1, depleted_sku='S' WHERE shipment_id=?", ("Po10" + shop.t,)); c.commit(); c.close()
    d = up(shop.csv()); assert d["ok"], d
    w2 = _where(appmod, shop)
    assert {k: [x[:2] for x in v] for k, v in w2.items()} == {k: [x[:2] for x in v] for k, v in w.items()} and w2["o10"][0][2] == "packed"
    r = _q(appmod, "SELECT picked, depleted_qty, depleted_sku FROM shipment_items WHERE order_id=?", "o10" + shop.t)
    assert r == [{"picked": 1, "depleted_qty": 1, "depleted_sku": "S"}]


def test_a_picked_line_keeps_its_id_and_its_stock(appmod, shop, up):
    """Stock goes down at the pick scan, once per order line: joining must never write the line anew."""
    A = appmod; shop.sell("a", 1, pkg="A1"); shop.sell("b", 2, pkg="B1"); shop.sell("c", 1, pkg="A1", sku="a"); _old_part_shows(A, shop)
    sku = "PR" + shop.t; show = _where(A, shop)["a"][0][1]; lines = "SELECT id, order_id, picked, depleted_qty FROM shipment_items WHERE order_id LIKE ? ORDER BY id"
    c = A.sdb(A.DEFAULT_ORG)
    c.execute("INSERT INTO products(sku,name,on_hand) VALUES(?,?,10)", (sku, sku))
    c.execute("INSERT INTO show_product_map(import_label,sticker_sku,part,product_sku) VALUES(?,?,1,?)", (show, "a", sku))
    c.execute("UPDATE shipment_items SET picked=1, picked_at='x' WHERE order_id=?", ("a" + shop.t,)); A._deplete_stock_for(c, "A1" + shop.t); c.commit(); c.close()
    was = _q(A, lines, "%" + shop.t); assert [r["depleted_qty"] for r in was if r["picked"]] == [1]
    for _ in range(2): assert up(shop.csv())["ok"]
    shop.sweep(); assert up(shop.csv())["ok"]
    c = A.sdb(A.DEFAULT_ORG); A._deplete_stock_for(c, "A1" + shop.t); c.commit(); c.close()
    assert _q(A, lines, "%" + shop.t) == was
    assert _q(A, "SELECT on_hand FROM products WHERE sku=?", sku) == [{"on_hand": 9}]
    shop.orders["a" + shop.t].update(status="CANCELLED"); shop.sweep(); up(shop.csv())
    assert _q(A, "SELECT on_hand FROM products WHERE sku=?", sku) == [{"on_hand": 10}]        # back on the shelf, once


def test_a_file_tiktok_sent_nothing_for_works_as_before(appmod, shop, up):
    shop.live(); d = up(shop.csv())                                   # never swept
    assert d["ok"] and d["joined"] is None and len(_where(appmod, shop)) == 6


# ── differences: nothing is written, and they are named ───────────────────────
def test_every_difference_is_found_and_nothing_is_written(appmod, shop, up):
    ids = shop.live(); shop.sell("z1", 2, room="RX" + shop.t); shop.sell("z2", 2, room="RX" + shop.t)
    shop.sweep()
    shop.sell("csvonly", 1)
    gone, more, back = ids[0], ids[1], ids[2]
    data = shop.csv([i for i in shop.orders if i != gone and not i.startswith("z")],
                    **{more: {"Quantity": 3}, back: {"Order Status": "Canceled"}, ids[3]: {"SKU Subtotal After Discount": 99}})
    d = up(data)
    assert d["ok"] is False and d["can_accept"]
    k = _kinds(d)
    assert k["not_in_file"] == 1 and k["not_on_tiktok"] == 1 and k["part_left_out"] == 2 and k["items"] == 1 and k["cancelled_in_file"] == 1 and "total" in k
    rows = {i["kind"]: i["rows"] for i in d["check"]["issues"]}
    assert rows["not_in_file"][0]["order"] == gone and rows["not_on_tiktok"][0]["order"].startswith("csvonly")
    assert rows["items"][0] == {"order": more, "file": 3, "tiktok": 1}
    assert _where(appmod, shop) == {} and not _q(appmod, "SELECT 1 FROM show_state WHERE import_label=?", "Live " + shop.t)


def test_admin_can_open_it_anyway_and_the_rest_keeps_waiting(appmod, shop, up):
    ids = shop.live(); shop.sweep(); data = shop.csv(ids[1:])
    d = up(data); assert not d["ok"]
    assert not up(data, accept="wrong")["ok"]
    d2 = up(data, accept=d["check"]["key"])
    assert d2["ok"] and d2["joined"]["accepted"]
    assert len(_where(appmod, shop)) == 5 and "o10" not in _where(appmod, shop)
    shop.sweep(); assert "o10" not in _where(appmod, shop)
    assert appmod._tt_waiting(appmod.DEFAULT_ORG)["late"] >= 1


def test_only_the_admin_may_accept_differences(appmod, shop, up, client):
    ids = shop.live(); shop.sweep(); data = shop.csv(ids[1:]); key = up(data)["check"]["key"]
    _as(appmod, client, "cs")
    d = up(data, accept=key)
    assert d["ok"] is False and d["can_accept"] is False and ids[0] not in str(d)
    assert _where(appmod, shop) == {}


def test_an_order_that_comes_after_the_file_waits_and_joins_with_the_next_file(appmod, shop, up):
    shop.live(); shop.sweep(); up(shop.csv())
    shop.sell("late", 2); shop.sweep()
    assert "late" not in _where(appmod, shop)
    d = up(shop.csv()); assert d["ok"], d
    assert _where(appmod, shop)["late"][0][1] == "Live " + shop.t


def test_file_of_another_live_under_a_new_name_is_stopped(appmod, shop, up):
    shop.live(); shop.sweep(); up(shop.csv())
    d = up(shop.csv(), label="Other " + shop.t)
    assert not d["ok"] and _kinds(d)["other_show"] == 6
    assert {v[0][1] for v in _where(appmod, shop).values()} == {"Live " + shop.t}


def test_while_updates_are_off_a_missing_order_proves_nothing(appmod, shop, up, monkeypatch):
    ids = shop.live(); shop.sweep(); shop.sell("new", 1)                # sold after the updates were switched off
    monkeypatch.setattr(appmod, "_tt_autosync_on", lambda: False)
    d = up(shop.csv(ids[1:] + ["new" + shop.t]))
    assert d["ok"] and [n["kind"] for n in d["joined"]["notes"]] == ["not_fresh"] and len(_where(appmod, shop)) == 6


def test_a_different_live_hours_later_is_no_difference(appmod, shop, up):
    ids = shop.live(); shop.sell("n1", 1, room="RN" + shop.t, at=shop.start + 2 * 86400); shop.sweep()
    assert up(shop.csv(ids))["ok"]


# ── after it opened: who decides what ─────────────────────────────────────────
def test_a_cancellation_on_tiktok_reaches_the_live_and_survives_an_old_file(appmod, shop, up):
    ids = shop.live(); shop.sweep(); data = shop.csv(); up(data)
    shop.orders[ids[0]].update(status="CANCELLED", cancel_reason="changed mind"); shop.sweep()
    assert _where(appmod, shop)["o10"][0][2:] == ("cancelled", 1)
    d = up(data); assert d["ok"] and [n["kind"] for n in d["joined"]["notes"]] == ["cancelled"]
    assert _where(appmod, shop)["o10"][0][2:] == ("cancelled", 1)
    shop.orders[ids[0]].update(status="AWAITING_SHIPMENT"); shop.sweep()
    assert _where(appmod, shop)["o10"][0][2:] == ("pending", 0)


def test_tiktok_never_changes_the_files_show_buyer_price_or_packing(appmod, shop, up):
    ids = shop.live(); shop.sweep(); up(shop.csv(**{ids[0]: {"Buyer Username": "fromfile"}}))
    c = appmod.sdb(appmod.DEFAULT_ORG); c.execute("UPDATE shipments SET status='packed', packed_at='x' WHERE shipment_id=?", ("Po10" + shop.t,)); c.commit(); c.close()
    shop.orders[ids[0]].update(status="DELIVERED", buyer_nickname="other", packages=[{"id": "NEW" + shop.t}]); shop.orders[ids[0]]["line_items"][0]["sale_price"] = "1"
    shop.sweep()
    r = _q(appmod, """SELECT s.shipment_id, s.status, s.buyer_username, s.delivery_status, i.revenue FROM shipments s JOIN shipment_items i ON i.shipment_id=s.shipment_id WHERE i.order_id=?""", ids[0])
    assert r == [{"shipment_id": "Po10" + shop.t, "status": "packed", "buyer_username": "fromfile", "delivery_status": "DELIVERED", "revenue": 10.0}]


# ── the shows the API already made ────────────────────────────────────────────
def _old_part_shows(A, shop):
    """As it was: every part loaded as a show of its own."""
    A._tt_materialize_orders(A.DEFAULT_ORG, list(shop.orders.values()))
    return {v[0][1] for v in _where(A, shop).values()}


def test_part_shows_of_the_past_are_joined_by_the_file(appmod, shop, up, admin):
    mine = lambda: [s for s in admin.get("/api/tiktok/part-shows").get_json()["shows"] if shop.t in s["show"]]
    shop.live(parts=4); assert len(_old_part_shows(appmod, shop)) == 4
    assert [s["boxes"] for s in mine()] == [2, 2, 2, 2]
    c = appmod.sdb(appmod.DEFAULT_ORG); c.execute("UPDATE shipments SET status='packed', packed_at='x' WHERE shipment_id=?", ("Po10" + shop.t,))
    c.execute("UPDATE shipment_items SET depleted_qty=1, depleted_sku='S' WHERE shipment_id=?", ("Po10" + shop.t,)); c.commit(); c.close()
    assert sorted(s["worked"] for s in mine()) == [0, 0, 0, 1]
    d = up(shop.csv()); assert d["ok"], d
    assert [n["kind"] for n in d["joined"]["notes"]] == ["not_fresh", "joined"] and mine() == []
    w = _where(appmod, shop)
    assert {v[0][1] for v in w.values()} == {"Live " + shop.t} and all(len(v) == 1 for v in w.values()) and w["o10"][0][2] == "packed"
    assert _q(appmod, "SELECT depleted_qty FROM shipment_items WHERE order_id=?", "o10" + shop.t) == [{"depleted_qty": 1}]
    assert {r["label"] for r in _q(appmod, "SELECT label FROM tiktok_rooms WHERE room_id LIKE ?", "%" + shop.t)} == {"Live " + shop.t}
    assert len(_q(appmod, "SELECT 1 FROM live_fix_log WHERE show=?", "Live " + shop.t)) == 8       # what it was before is kept
    shop.orders["o11" + shop.t].update(status="IN_TRANSIT"); shop.sweep()
    assert _where(appmod, shop)["o11"][0][1] == "Live " + shop.t


def test_order_in_two_boxes_ends_up_in_one_and_a_packed_box_is_never_opened(appmod, shop, up):
    shop.sell("a", 1, pkg="A1"); shop.sell("b", 2, pkg="B1"); shop.sell("k", 3, pkg="K1"); _old_part_shows(appmod, shop)
    c = appmod.sdb(appmod.DEFAULT_ORG); c.execute("UPDATE shipments SET status='packed', packed_at='x' WHERE shipment_id=?", ("K1" + shop.t,)); c.commit(); c.close()
    new = {"Package ID": "NEW" + shop.t, "Tracking ID": ""}
    data = shop.csv(**{o + shop.t: new for o in ("a", "b", "k")})      # combined into one package, one was packed before
    d = up(data); assert not d["ok"] and _kinds(d) == {"boxes": 1}
    d = up(data, accept=d["check"]["key"]); assert d["ok"]
    w = _where(appmod, shop)
    assert w["a"] == [("NEW", "Live " + shop.t, "pending", 0)] and w["b"] == [("NEW", "Live " + shop.t, "pending", 0)]
    assert w["k"] == [("K1", "Live " + shop.t, "packed", 0)]


def test_stock_the_live_scans_took_is_not_taken_again_after_the_join(appmod, shop, up):
    A = appmod; shop.live(parts=2); _old_part_shows(A, shop)
    sku = "PR" + shop.t; old = _where(A, shop)["o10"][0][1]
    c = A.sdb(A.DEFAULT_ORG)
    c.execute("INSERT INTO products(sku,name,on_hand) VALUES(?,?,9)", (sku, sku))      # 10, one scanned on air
    c.execute("INSERT INTO show_product_map(import_label,sticker_sku,part,product_sku) VALUES(?,?,1,?)", (old, "o10", sku))
    c.execute("INSERT INTO live_sales(import_label,sticker_sku,part,product_sku,qty,source) VALUES(?,?,1,?,1,'live')", (old, "o10", sku)); c.commit(); c.close()
    assert up(shop.csv())["ok"]
    c = A.sdb(A.DEFAULT_ORG); box = "Po10" + shop.t
    c.execute("UPDATE shipments SET status='packed' WHERE shipment_id=?", (box,)); A._deplete_stock_for(c, box); c.commit(); c.close()
    up(shop.csv())
    assert _q(A, "SELECT on_hand FROM products WHERE sku=?", sku) == [{"on_hand": 9}]
    assert _q(A, "SELECT import_label l FROM live_sales WHERE product_sku=?", sku) == [{"l": "Live " + shop.t}]


def test_regroup_leaves_waiting_orders_and_confirmed_lives_alone(appmod, shop, up, admin):
    ids = shop.live(); _old_part_shows(appmod, shop); up(shop.csv())
    shop.sell("w", 1, room="RW" + shop.t); shop.sweep()
    assert admin.post("/api/tiktok/regroup", json={"days": 3}, headers=admin.csrf).get_json()["ok"]
    w = _where(appmod, shop)
    assert "w" not in w and {v[0][1] for v in w.values()} == {"Live " + shop.t}


def test_package_changed_by_tiktok_moves_the_order_instead_of_copying_it(appmod, shop):
    oid = shop.sell("c", 1, pkg="C1"); _old_part_shows(appmod, shop)
    shop.orders[oid]["packages"] = [{"id": "C2" + shop.t}]; shop.sweep()
    assert [x[0] for x in _where(appmod, shop)["c"]] == ["C2"]


# ── one live as TikTok really gives it: two files, labels bought since, half of it here already ───
def _real_live(A, shop):
    """Half a live is here from the API, one box per order. Since then TikTok put orders of one buyer in one
    package, more was sold, and winners who never paid were cancelled. The file's clock is hours behind."""
    _real_live.day += 1; shop.start -= _real_live.day * 86400             # no other test's live on this day
    for n in range(4): shop.sell("a%d" % n, 1 + n % 2, room="R" + shop.t, buyer="amy")
    shop.sell("b", 1, room="R" + shop.t); shop.sell("dead", 1, room="R" + shop.t, status="CANCELLED")
    gift = shop.sell("gift", 1, room="", price=0, buyer="amy"); shop.orders[gift]["line_items"][0].update(is_gift=True, product_name="Free sample")
    A._tt_materialize_orders(A.DEFAULT_ORG, list(shop.orders.values()))
    for o in ("a0", "a1", "a2", "gift"): shop.orders[o + shop.t]["packages"] = [{"id": "ALL" + shop.t}]
    shop.sell("new", 2, room="R" + shop.t); shop.sell("dead2", 2, room="R" + shop.t, status="CANCELLED")
    shop.orders["dead2" + shop.t]["packages"] = []
    for o in shop.orders.values():
        if o["status"] != "CANCELLED": o["status"] = "AWAITING_COLLECTION"; o["tracking_number"] = "94" + o["packages"][0]["id"]
    dead = [o for o in shop.orders if o.startswith("dead")]
    gone = {o: {"Order Status": "Canceled", "Package ID": "", "Tracking ID": ""} for o in dead}
    return shop.csv([o for o in shop.orders if o not in dead]), shop.csv(dead, **gone)


_real_live.day = 2


def _one_live(A, shop, label=None):
    w = _where(A, shop)
    assert {v[0][1] for v in w.values()} == {label or "Live " + shop.t} and all(len(v) == 1 for v in w.values()) and len(w) == 9
    assert w["a0"][0][0] == w["a1"][0][0] == w["a2"][0][0] == w["gift"][0][0] == "ALL" and w["dead2"][0][3] == w["dead"][0][3] == 1
    return w


def test_checking_one_live_works_while_the_api_is_off_and_opens_nothing(appmod, shop, up, monkeypatch):
    A = appmod; files = _real_live(A, shop); other = shop.sell("other", 1, room="RO" + shop.t, at=shop.start - 86400)
    monkeypatch.setattr(A, "_tt_autosync_on", lambda: False); monkeypatch.setattr(A, "_tt_is_paused", lambda org: True)
    d = up(list(files), check_only="1", ask="1", force="")
    assert d["check_only"] and d["check"]["fresh"] and d["check"]["issues"] == [] and d["check"]["matched"] == 7 and d["check"]["cancelled"] == 2
    assert [(p["file"], p["tiktok"]) for p in d["check"]["parts"]] == [(3, 3), (3, 3)]        # two parts in one live room
    w = _where(A, shop); assert "new" not in w and "Live " + shop.t not in {v[0][1] for v in w.values()}
    assert all("create_time_lt" in b for b in shop.asked) and not _q(A, "SELECT 1 FROM tiktok_seen WHERE order_id=?", other)   # only this live
    d = up(list(files)); assert d["ok"] and not d["joined"]["accepted"]
    w = _one_live(A, shop); assert w["gift"][0][2] == w["new"][0][2] == "pending"
    r = _q(A, "SELECT s.show_start st, i.created_time ct, x.tracking_code t FROM show_state s, shipment_items i JOIN shipments x ON x.shipment_id=i.shipment_id WHERE s.import_label=? AND i.order_id=?", "Live " + shop.t, "a0" + shop.t)
    first = A.datetime.fromtimestamp(shop.orders["a0" + shop.t]["create_time"]).isoformat(timespec="seconds")
    assert r == [{"st": first, "ct": first, "t": "94ALL" + shop.t}]                               # the system's clock, not the file's


def test_the_same_through_the_running_sync(appmod, shop, up):
    files = _real_live(appmod, shop); shop.sweep(); assert "new" not in _where(appmod, shop)
    for _ in range(2): assert up(list(files))["ok"]
    shop.sweep(); _one_live(appmod, shop)


def test_if_tiktok_does_not_answer_nothing_is_imported(appmod, shop, up):
    files = _real_live(appmod, shop); before = _where(appmod, shop); shop.fail = True
    d = up(list(files), check_only="1", ask="1")
    assert d["ok"] is False and "check" not in d and "TikTok" in d["error"] and _where(appmod, shop) == before


def test_boxes_worked_on_before_the_files_stay_as_they_are(appmod, shop, up):
    A = appmod; files = _real_live(A, shop)
    c = A.sdb(A.DEFAULT_ORG)
    c.execute("UPDATE shipments SET status='packed', packed_at='x' WHERE shipment_id=?", ("Pa0" + shop.t,))
    c.execute("UPDATE shipments SET status='picked' WHERE shipment_id=?", ("Pa1" + shop.t,))
    c.execute("UPDATE shipment_items SET picked=1, picked_at='x', depleted_qty=1, depleted_sku='S' WHERE order_id IN (?,?)", ("a0" + shop.t, "a1" + shop.t)); c.commit(); c.close()
    lines = "SELECT id, picked, depleted_qty FROM shipment_items WHERE order_id IN (?,?) ORDER BY id"; was = _q(A, lines, "a0" + shop.t, "a1" + shop.t)
    d = up(list(files), check_only="1", ask="1"); assert _kinds(d) == {"boxes": 1}
    d = up(list(files), accept=d["check"]["key"]); assert d["ok"]
    w = _where(A, shop)
    assert w["a0"] == [("Pa0", "Live " + shop.t, "packed", 0)] and w["a1"][0][:3] == ("ALL", "Live " + shop.t, "pending") and w["a1"][0][0] == w["a2"][0][0]
    assert _q(A, lines, "a0" + shop.t, "a1" + shop.t) == was
    assert _q(A, "SELECT shipment_id s FROM shipments WHERE tracking_code=?", "94ALL" + shop.t) == [{"s": "ALL" + shop.t}]   # the label goes with the box still to pack


def test_the_canceled_file_finds_its_live_by_itself(appmod, shop, up):
    orders, dead = _real_live(appmod, shop); shop.sweep(); assert up(orders)["ok"]
    d = up(dead, label="Live %s cancellations" % shop.t, kind="tiktok_cancel")
    assert d["ok"] and d["label"] == "Live " + shop.t; _one_live(appmod, shop)


def test_a_cancellations_show_from_before_joins_its_live(appmod, shop, up):
    orders, dead = _real_live(appmod, shop); c = appmod.sdb(appmod.DEFAULT_ORG)
    for t, k in (("shipments", "shipment_id"), ("shipment_items", "shipment_id"), ("tiktok_seen", "order_id"), ("tiktok_rooms", "room_id")):
        c.execute("DELETE FROM %s WHERE %s LIKE ?" % (t, k), ("%" + shop.t,))
    c.commit(); c.close()                                                                # no API at all
    assert up(dead, label="Old cancellations " + shop.t, kind="tiktok_cancel")["label"] == "Old cancellations " + shop.t
    assert up([orders, dead])["ok"]; _one_live(appmod, shop)


def test_moving_the_start_point_does_not_end_a_pause(appmod, admin, monkeypatch):
    monkeypatch.setattr(appmod, "_tt_set_cutover", lambda org, ts: ts)
    appmod._tt_set_paused(appmod.DEFAULT_ORG, True)
    try:
        assert admin.post("/api/tiktok/cutover", json={"now": True}, headers=admin.csrf).get_json()["paused"] is True
        assert appmod._tt_is_paused(appmod.DEFAULT_ORG)
    finally: appmod._tt_set_paused(appmod.DEFAULT_ORG, False)


def test_loading_a_live_again_after_tiktok_combined_its_packages_makes_no_copies(appmod, shop, admin):
    """The Load button on "Choose a live": it used to add the new packages and keep the old boxes too."""
    _real_live(appmod, shop); show = _where(appmod, shop)["a0"][0][1]
    d = admin.post("/api/tiktok/pull-live", json={"room_id": "R" + shop.t, "days": 45}, headers=admin.csrf).get_json()
    assert d["ok"]; w = _where(appmod, shop)
    assert all(len(v) == 1 for v in w.values()) and {v[0][1] for v in w.values()} == {show} and "new" in w
    assert w["a0"][0][0] == w["a1"][0][0] == w["a2"][0][0] == "ALL"


def test_loading_a_live_reaches_it_however_many_orders_came_after(appmod, shop, admin, monkeypatch):
    shop.live(parts=1, each=3); [shop.sell("z%d" % n, 1, room="RZ" + shop.t, at=shop.start + 90000 + n) for n in range(170)]
    real = shop.request
    def newest_first(method, url, params=None, body=None, **kw):
        if not url.endswith("/orders/search"): return real(method, url, params, body, **kw)
        rows = sorted(shop.orders.values(), key=lambda o: -o["create_time"]); i = int((params or {}).get("page_token") or 0)
        return {"code": 0, "data": {"orders": rows[i:i + 2], "next_page_token": str(i + 2) if i + 2 < len(rows) else ""}}
    monkeypatch.setattr(appmod, "_tt_request", newest_first)
    d = admin.post("/api/tiktok/pull-live", json={"room_id": "R1" + shop.t, "days": 45}, headers=admin.csrf).get_json()
    assert d["ok"] and d["fetched"] == 3 and len(_where(appmod, shop)) == 3
