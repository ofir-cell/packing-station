"""Approved TikTok returns on the Returns screen, and our answer to TikTok. Sample data, and a TikTok that is played
here: nothing leaves the machine. What must hold: both switches start off, a box is matched by its return label, the
real product goes back to stock once, and one return is answered once, by an admin or a manager, for the refund they saw."""
import io
import json
import time
import uuid

import pytest

import returns_tiktok as RT

SHOP = "7400000000000000077"
ON = "BUYER_SHIPPED_ITEM"
DONE = {"approve": RT.REFUNDED[0], "reject": RT.REJECTED}


class TikTok:
    """Keeps returns and answers like the documented API. break_: what the next answer call does."""
    def __init__(self): self.returns = {}; self.calls = []; self.break_ = ""; self.keys = {}; self.down = False; self.eligible = True

    def put(self, rid=None, order="", track="", status=ON, refund="12.50", items=None, **more):
        rid = rid or "40" + uuid.uuid4().int.__str__()[:16]
        self.returns[rid] = {"return_id": rid, "order_id": order, "return_type": "RETURN_AND_REFUND", "return_status": status, "return_reason_text": "Item arrived damaged",
                             "return_tracking_number": track, "return_provider_name": "USPS", "create_time": int(time.time()) - 9000, "update_time": int(time.time()) - 100,
                             "refund_amount": {"currency": "USD", "refund_total": refund}, "return_line_items": items or [item()], **more}
        return rid

    def request(self, method, url, params=None, body=None, **_):
        path = url.split(".com")[-1]; p = dict(params or {}); self.calls.append((method, path, p, body))
        if self.down: return {"code": 36009003, "message": "internal error"}
        if path.endswith("/returns/search"):
            rows = list(self.returns.values()); b = body or {}
            if b.get("return_ids"): rows = [r for r in rows if r["return_id"] in b["return_ids"]]
            if b.get("return_status"): rows = [r for r in rows if r["return_status"] in b["return_status"]]
            if b.get("create_time_ge"): rows = [r for r in rows if b["create_time_ge"] <= r["create_time"] < b["create_time_lt"]]
            if b.get("update_time_ge"): rows = [r for r in rows if r["update_time"] >= b["update_time_ge"]]
            at = int(p.get("page_token") or 0); more = at + 2 < len(rows)
            return {"code": 0, "data": {"return_orders": json.loads(json.dumps(rows[at:at + 2])), "next_page_token": str(at + 2) if more else ""} if rows else {}}
        if path.endswith("/decision_eligibility"):
            return {"code": 0, "data": {"decisions": [{"decision": p["check_decisions"], "eligible": self.eligible, "ineligible_reason": "" if self.eligible else "The time is over",
                                                       "available_reject_reasons": [{"name": "item_not_as_sent", "text": "Not the item we sent"}]}]}}
        if path.endswith("/records"):
            return {"code": 0, "data": {"records": [{"role": "BUYER", "note": "It leaked", "images": [{"url": "https://img.example/1.jpg"}, {"url": "javascript:alert(1)"}]}, {"role": "SELLER", "note": "not shown"}]}}
        rid, word = path.split("/")[-2:]
        how, self.break_ = self.break_, ""
        if how == "refused": return {"code": 25020010, "message": "has been approved and cannot be rejected"}
        if how != "lost before":
            self.keys.setdefault(p["idempotency_key"], body); self.returns[rid].update(return_status=DONE[word], update_time=int(time.time()))
        if how: raise OSError("timed out")
        return {"code": 0, "data": {}}

    def answers(self): return [c for c in self.calls if c[0] == "POST" and not c[1].endswith("/search")]


def item(name="Serum PART 1", sku="17"):
    return {"product_name": name, "sku_name": "Rose", "seller_sku": sku, "product_image": {"url": "https://img.example/p.jpg"}, "refund_amount": {"currency": "USD", "refund_total": "12.50"}}


@pytest.fixture
def tt(appmod, monkeypatch):
    A = appmod; fake = TikTok(); org = A.DEFAULT_ORG
    monkeypatch.setattr(A, "_tt_request", fake.request)
    monkeypatch.setattr(A, "_tt_valid_token", lambda o, s: {"access_token": "t", "shop_cipher": "c"} if s == SHOP else None)
    monkeypatch.setattr(A, "_tt_ensure_cipher", lambda o, s, tok: tok)
    monkeypatch.setattr(A, "_tt_follow_shops", lambda o: [SHOP])
    monkeypatch.setattr(A, "_tt_is_paused", lambda o: False)
    monkeypatch.setattr(A, "_tt_upload_image", lambda o, s, data, mime: fake.calls.append(("PHOTO", mime, len(data), None)) or {"image_id": "img1", "mime_type": mime, "width": 600, "height": 600})
    c = A.pdb(); c.execute("INSERT OR REPLACE INTO tiktok_shops(org_id,shop_id,shop_name,active,granted_scopes) VALUES(?,?,'Sample',1,'seller.return_refund.basic,seller.product.basic')", (org, SHOP)); c.commit(); c.close()
    wipe(A); yield fake; wipe(A)
    c = A.pdb(); c.execute("DELETE FROM tiktok_shops WHERE shop_id=?", (SHOP,)); c.commit(); c.close()


def wipe(A):
    A._tt_ret_ctl(A.DEFAULT_ORG); p = A.pdb(); p.execute("DELETE FROM tiktok_returns_ctl"); p.commit(); p.close()
    c = A.sdb(A.DEFAULT_ORG); c.execute("DELETE FROM tt_return"); c.execute("DELETE FROM tt_return_send"); c.execute("DELETE FROM tt_return_note"); c.execute("DELETE FROM tt_return_all"); c.commit(); c.close()


def who(client, A, role="admin", name="Dana Sample"):
    with A.update_json(A.USERS_FILE) as users: users["rt-" + role] = {"password": "x", "role": role, "name": name, "org": A.DEFAULT_ORG}
    with client.session_transaction() as s: s.clear(); s.update(user="rt-" + role, role=role, roles=[role], name=name, org=A.DEFAULT_ORG)
    client.set_cookie("csrf_token", "tok"); return {"X-CSRF-Token": "tok"}


def switch(A, **on): A._tt_ret_ctl(A.DEFAULT_ORG, **{k + "_": int(v) for k, v in on.items()})


def sold(A, lines, label=None):
    """One order in a box. lines: (sticker, name, qty, extra columns)."""
    u = uuid.uuid4().hex[:8]; order = "57" + str(uuid.uuid4().int)[:16]; label = label or "Sample LIVE " + u; c = A.sdb(A.DEFAULT_ORG); A._kit_ensure(c)
    c.execute("INSERT INTO shipments(shipment_id,status,platform,import_label,tracking_code,buyer_username,buyer_name) VALUES(?,'shipped','tiktok',?,?,'sample_buyer','Sample Buyer')", ("S" + u, label, "9400" + str(uuid.uuid4().int)[:18]))
    for st, name, n, *more in lines:
        m = {"cancelled": 0, "depleted_qty": 0, "depleted_sku": "", **(more[0] if more else {})}
        c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,cancelled,depleted_qty,depleted_sku) VALUES(?,?,?,?,?,?,?,?)", ("S" + u, order, st, name, n, m["cancelled"], m["depleted_qty"], m["depleted_sku"]))
    c.commit(); c.close(); return order, label


def product(A, sku, n=5, barcode=""):
    c = A.sdb(A.DEFAULT_ORG); c.execute("INSERT OR REPLACE INTO products(sku,name,on_hand,avg_cost,barcode) VALUES(?,?,?,3,?)", (sku, "Product " + sku, n, barcode)); c.commit(); c.close(); return sku


def stock(A, sku):
    c = A.sdb(A.DEFAULT_ORG); n = c.execute("SELECT on_hand FROM products WHERE sku=?", (sku,)).fetchone()[0]; c.close(); return n


def track(): return "9202" + str(uuid.uuid4().int)[:18]


def box(client, A, tt, h, save=True, **more):
    """A return that came, was scanned and saved. -> (return id, case id)"""
    trk = track(); order, _ = sold(A, [("17", "Serum PART 1", 1)]); rid = tt.put(order=order, track=trk, **more); A._tt_ret_once(A.DEFAULT_ORG)
    d = client.post("/api/returns", json={"tracking_in": trk}, headers=h).get_json(); assert d["ok"] and d["tiktok"], d
    if save: saved(client, h, d["id"])
    return rid, d["id"]


def saved(client, h, cid, photo=True):
    case = client.get("/api/returns/%d" % cid).get_json()["case"]
    if photo: client.post("/api/returns/%d/photo" % cid, data={"label": "damage", "file": (io.BytesIO(b"\xff\xd8\xffsample"), "p.jpg")}, headers=h, content_type="multipart/form-data")
    client.post("/api/returns/%d/items" % cid, json={"items": [dict(i, qty_received=i["qty_expected"]) for i in case["items"]], "finalize": True}, headers=h)
    c = A_(client); c.execute("UPDATE return_cases SET status='in_review' WHERE id=? AND status IN ('matched','unmatched')", (cid,)); c.commit(); c.close()


def A_(client):
    import app
    return app.sdb(app.DEFAULT_ORG)


def press(client, h, cid, decision="approve", refund=12.5, **more): return client.post("/api/returns/%d/answer-tiktok" % cid, json={"decision": decision, "refund": refund, **more}, headers=h).get_json()


# ── reading ──────────────────────────────────────────────────────────────────

def test_both_switches_start_off_and_nothing_is_asked(appmod, client, tt):
    h = who(client, appmod); tt.put(track=track()); appmod._tt_ret_all()
    d = client.get("/api/returns/on-the-way").get_json()
    assert d["ok"] and not d["read_on"] and not d["send_on"] and d["rows"] == [] and tt.calls == []
    assert client.post("/api/returns/tiktok-refresh", json={}, headers=h).get_json()["ok"] is False


def test_only_an_admin_switches(appmod, client, tt):
    for role in ("manager", "cs", "worker", "picker"):
        h = who(client, appmod, role); assert client.post("/api/returns/tiktok-switch", json={"send": True}, headers=h).status_code == 403
    h = who(client, appmod); assert client.post("/api/returns/tiktok-switch", json={"read": True}, headers=h).get_json()["ok"]
    st = appmod._tt_ret_ctl(appmod.DEFAULT_ORG); assert st["read_"] == 1 and st["send_"] == 0


def test_the_list_its_groups_and_paging(appmod, client, tt):
    now = int(time.time())
    tt.put(status="AWAITING_BUYER_SHIP"); tt.put(track=track(), update_time=now - 20 * 86400)
    tt.put(track=track(), seller_next_action_response=[{"action": RT.CHECK, "deadline": now + 3600}])
    tt.put(track=track(), seller_next_action_response=[{"action": RT.CHECK, "deadline": now + 20 * 86400}])      # mailed, and weeks to answer: still on its way
    tt.put(status="RETURN_OR_REFUND_REQUEST_PENDING"); tt.put(return_type="REFUND"); tt.put(track=track())
    who(client, appmod); switch(appmod, read=1); appmod._tt_ret_all()
    d = client.get("/api/returns/on-the-way").get_json()
    assert d["counts"] == {"answer": 0, "check": 1, "transit": 3, "label": 1, "refunded": 0, "late": 1, "all": 5, "archive": 0}
    assert d["rows"][0]["group"] == "check" and d["rows"][-1]["group"] == "label" and d["rows"][0]["refund"] == 12.5
    assert len(client.get("/api/returns/on-the-way?filter=late").get_json()["rows"]) == 1
    assert tt.answers() == []                                   # reading sends nothing


def test_a_return_that_moved_on_leaves_the_list_and_a_failed_look_is_shown(appmod, client, tt):
    rid = tt.put(track=track()); who(client, appmod); switch(appmod, read=1); appmod._tt_ret_all()
    tt.returns[rid].update(return_status="RETURN_OR_REFUND_REQUEST_CANCEL", update_time=int(time.time()) + 5); appmod._tt_ret_all()
    assert client.get("/api/returns/on-the-way").get_json()["rows"] == []
    tt.down = True; appmod._tt_ret_all(); d = client.get("/api/returns/on-the-way").get_json()
    assert "internal error" in d["error"]
    tt.down = False; appmod._tt_ret_all(); assert client.get("/api/returns/on-the-way").get_json()["error"] == ""


def test_an_open_return_that_closed_long_ago_is_read_again(appmod, tt):
    rid = tt.put(track=track()); appmod._tt_ret_once(appmod.DEFAULT_ORG)
    tt.returns[rid].update(return_status=RT.REFUNDED[1], update_time=tt.returns[rid]["update_time"] + 1)
    appmod._tt_ret_ctl(appmod.DEFAULT_ORG, asked=1); appmod._tt_ret_once(appmod.DEFAULT_ORG)
    c = appmod.sdb(appmod.DEFAULT_ORG); assert RT.get(c, rid)["status"] == RT.REFUNDED[1]; c.close()


def test_paused_reads_nothing(appmod, tt, monkeypatch):
    switch(appmod, read=1); monkeypatch.setattr(appmod, "_tt_is_paused", lambda o: True); appmod._tt_ret_all(); assert tt.calls == []


def test_the_floor_sees_the_list_without_the_refund(appmod, client, tt):
    h = who(client, appmod); _, cid = box(client, appmod, tt, h); tt.put(track=track()); appmod._tt_ret_once(appmod.DEFAULT_ORG)
    for role, sees in (("worker", False), ("picker", False), ("cs", True), ("manager", True)):
        who(client, appmod, role); d = client.get("/api/returns/on-the-way").get_json(); t = client.get("/api/returns/%d" % cid).get_json()["case"]["tiktok"]
        assert all((r["refund"] is not None) == sees for r in d["rows"]) and (t["refund"] is not None) == sees and t["may_answer"] == (role == "manager")


def test_another_company_sees_nothing(appmod, tt):
    tt.put(track=track()); appmod._tt_ret_once(appmod.DEFAULT_ORG); other = "orgr" + uuid.uuid4().hex[:6]; appmod.provision_org(other)
    c = appmod.sdb(other); assert RT.on_the_way(c, int(time.time()))["rows"] == []; c.close()


# ── the box is here ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("how", ["plain", "with the zip in front", "spaces"])
def test_the_return_label_finds_its_order(appmod, client, tt, how):
    h = who(client, appmod, "worker"); trk = track(); order, label = sold(appmod, [("17", "Serum PART 1", 1), ("18", "Cream PART 1", 2)])
    rid = tt.put(order=order, track=trk); appmod._tt_ret_once(appmod.DEFAULT_ORG)
    code = {"plain": trk, "with the zip in front": "42033314" + trk, "spaces": " ".join(trk[i:i + 4] for i in range(0, 22, 4))}[how]
    d = client.post("/api/returns", json={"tracking_in": code}, headers=h).get_json(); assert d["ok"] and d["matched"]
    case = client.get("/api/returns/%d" % d["id"]).get_json()["case"]
    assert case["order_id"] == order and case["import_label"] == label and case["platform_request_id"] == rid
    assert [(i["sku"], i["qty_expected"]) for i in case["items"]] == [("17", 1)]      # only what is coming back
    again = client.post("/api/returns", json={"tracking_in": trk}, headers=h).get_json(); assert again["duplicate"] and again["existing_id"] == d["id"]
    assert tt.answers() == []


def test_two_returns_in_one_box_are_two_cases(appmod, client, tt):
    h = who(client, appmod); trk = track(); order, _ = sold(appmod, [("17", "Serum PART 1", 1), ("18", "Cream PART 1", 1)])
    tt.put(order=order, track=trk); tt.put(order=order, track=trk, items=[item("Cream PART 1", "18"), item("Cream PART 1", "18")]); appmod._tt_ret_once(appmod.DEFAULT_ORG)
    d = client.post("/api/returns", json={"tracking_in": trk}, headers=h).get_json(); assert d["ok"] and len(d["more"]) == 1
    got = {i["sku"]: i["qty_expected"] for cid in [d["id"]] + d["more"] for i in client.get("/api/returns/%d" % cid).get_json()["case"]["items"]}
    assert got == {"17": 1, "18": 2}


def test_a_box_that_came_before_tiktok_told_us(appmod, client, tt):
    h = who(client, appmod); trk = track(); d = client.post("/api/returns", json={"tracking_in": trk}, headers=h).get_json(); assert not d["matched"]
    order, _ = sold(appmod, [("17", "Serum PART 1", 1)]); rid = tt.put(order=order, track=trk); appmod._tt_ret_once(appmod.DEFAULT_ORG)
    case = client.get("/api/returns/%d" % d["id"]).get_json()["case"]; assert case["tiktok"]["return_id"] == rid and case["items"]


def test_linking_by_hand_once(appmod, client, tt):
    h = who(client, appmod, "picker"); order, _ = sold(appmod, [("17", "Serum PART 1", 1)]); rid = tt.put(order=order, track=track()); appmod._tt_ret_once(appmod.DEFAULT_ORG)
    a, b = (client.post("/api/returns", json={"tracking_in": "TORN" + uuid.uuid4().hex[:6]}, headers=h).get_json()["id"] for _ in "ab")
    assert client.post("/api/returns/%d/link" % a, json={"return_id": rid}, headers=h).get_json()["ok"]
    case = client.get("/api/returns/%d" % a).get_json()["case"]; assert case["status"] == "matched" and case["order_id"] == order
    assert "already received" in client.post("/api/returns/%d/link" % b, json={"return_id": rid}, headers=h).get_json()["error"]


# ── back to stock ────────────────────────────────────────────────────────────

def _restock(client, h, cid, **more): return client.post("/api/returns/%d/action" % cid, json={"action": "restocked", **more}, headers=h).get_json()


def _case(client, A, h, lines, label=None, received=1, condition="New"):
    order, label = sold(A, lines, label); c = A.sdb(A.DEFAULT_ORG); sid = c.execute("SELECT shipment_id FROM shipments WHERE import_label=?", (label,)).fetchone()[0]
    cid = c.execute("INSERT INTO return_cases(outbound_shipment_id,order_id,import_label,status) VALUES(?,?,?,'in_review')", (sid, order, label)).lastrowid
    c.execute("INSERT INTO return_items(case_id,sku,product_name,qty_expected,qty_received,condition) VALUES(?,?,?,?,?,?)", (cid, lines[0][0], lines[0][1], received, received, condition)); c.commit(); c.close(); return cid


def test_the_product_that_left_goes_back_once(appmod, client, tt):
    h = who(client, appmod, "worker"); p = product(appmod, "P" + uuid.uuid4().hex[:6]); cid = _case(client, appmod, h, [("17", "Serum PART 1", 2, {"depleted_qty": 2, "depleted_sku": p})], received=2)
    d = _restock(client, h, cid); assert d["ok"] and d["units"] == 2 and stock(appmod, p) == 7
    assert _restock(client, h, cid)["units"] == 0 and stock(appmod, p) == 7


def test_the_match_of_the_sticker_is_used(appmod, client, tt):
    h = who(client, appmod); p = product(appmod, "P" + uuid.uuid4().hex[:6]); label = "Sample LIVE " + uuid.uuid4().hex[:6]
    c = appmod.sdb(appmod.DEFAULT_ORG); c.execute("INSERT INTO show_product_map(import_label,sticker_sku,part,product_sku) VALUES(?,'17',1,?)", (label, p)); c.commit(); c.close()
    cid = _case(client, appmod, h, [("17", "Serum PART 1", 1)], label); assert client.get("/api/returns/%d" % cid).get_json()["case"]["items"][0]["products"][0]["sku"] == p
    assert _restock(client, h, cid)["ok"] and stock(appmod, p) == 6


def test_a_bundle_puts_back_all_its_parts(appmod, client, tt):
    h = who(client, appmod); a, b = product(appmod, "P" + uuid.uuid4().hex[:6]), product(appmod, "P" + uuid.uuid4().hex[:6])
    cid = _case(client, appmod, h, [("17", "Serum PART 1", 2, {"depleted_qty": 2, "depleted_sku": a})], received=1); c = appmod.sdb(appmod.DEFAULT_ORG)
    iid = c.execute("SELECT i.id FROM shipment_items i JOIN return_cases r ON r.outbound_shipment_id=i.shipment_id WHERE r.id=?", (cid,)).fetchone()[0]
    c.execute("INSERT INTO item_kit_depletions(item_id,sku,qty) VALUES(?,?,4)", (iid, b)); c.commit(); c.close()
    assert _restock(client, h, cid)["units"] == 3 and stock(appmod, a) == 6 and stock(appmod, b) == 7


def test_an_unknown_product_is_asked_for_and_never_guessed(appmod, client, tt):
    h = who(client, appmod); product(appmod, "17"); p = product(appmod, "P" + uuid.uuid4().hex[:6], barcode="0850" + str(uuid.uuid4().int)[:8]); before = stock(appmod, "17")
    cid = _case(client, appmod, h, [("17", "Serum PART 1", 1)]); d = _restock(client, h, cid); assert not d["ok"] and d["need_product"]
    c = appmod.sdb(appmod.DEFAULT_ORG); iid = c.execute("SELECT id FROM return_items WHERE case_id=?", (cid,)).fetchone()[0]; code = c.execute("SELECT barcode FROM products WHERE sku=?", (p,)).fetchone()[0]; c.close()
    assert not client.post("/api/returns/%d/items/%d/product" % (cid, iid), json={"code": "nothing"}, headers=h).get_json()["ok"]
    assert client.post("/api/returns/%d/items/%d/product" % (cid, iid), json={"code": code}, headers=h).get_json()["sku"] == p
    assert _restock(client, h, cid)["ok"] and stock(appmod, p) == 6 and stock(appmod, "17") == before
    other = _case(client, appmod, h, [("17", "Serum PART 1", 1)]); assert _restock(client, h, other, without_stock=True)["units"] == 0


@pytest.mark.parametrize("condition", ["Damaged", "Empty box", "Wrong item"])
def test_what_cannot_be_sold_stays_off_the_shelf(appmod, client, tt, condition):
    h = who(client, appmod); p = product(appmod, "P" + uuid.uuid4().hex[:6]); cid = _case(client, appmod, h, [("17", "Serum PART 1", 1, {"depleted_qty": 1, "depleted_sku": p})], condition=condition)
    assert _restock(client, h, cid)["units"] == 0 and stock(appmod, p) == 5


def test_a_cancelled_line_was_already_put_back(appmod, client, tt):
    h = who(client, appmod); p = product(appmod, "P" + uuid.uuid4().hex[:6]); label = "Sample LIVE " + uuid.uuid4().hex[:6]
    c = appmod.sdb(appmod.DEFAULT_ORG); c.execute("INSERT INTO show_product_map(import_label,sticker_sku,part,product_sku) VALUES(?,'17',1,?)", (label, p)); c.commit(); c.close()
    cid = _case(client, appmod, h, [("17", "Serum PART 1", 1, {"cancelled": 1})], label); d = _restock(client, h, cid); assert d["ok"] and d["units"] == 0 and stock(appmod, p) == 5


# ── our answer to TikTok ─────────────────────────────────────────────────────

def test_switched_off_sends_nothing(appmod, client, tt):
    h = who(client, appmod); _, cid = box(client, appmod, tt, h); n = len(tt.calls)
    assert "switched off" in press(client, h, cid)["error"] and len(tt.calls) == n
    assert client.get("/api/returns/%d/reject-reasons" % cid).get_json()["ok"] is False and len(tt.calls) == n


@pytest.mark.parametrize("role", ["cs", "worker", "picker"])
def test_only_admin_and_manager_answer(appmod, client, tt, role):
    h = who(client, appmod); _, cid = box(client, appmod, tt, h); switch(appmod, send=1); h = who(client, appmod, role)
    assert client.post("/api/returns/%d/answer-tiktok" % cid, json={"decision": "approve", "refund": 12.5}, headers=h).status_code == 403 and tt.answers() == []


def test_an_api_key_cannot_answer(appmod, client, tt, monkeypatch):
    h = who(client, appmod); _, cid = box(client, appmod, tt, h); switch(appmod, send=1); monkeypatch.setenv("RETURNS_AI_KEY", "secret-ai-key")
    r = appmod.app.test_client().post("/api/returns/%d/answer-tiktok" % cid, json={"decision": "approve", "refund": 12.5}, headers={"Authorization": "Bearer secret-ai-key"})
    assert r.status_code != 200 and tt.answers() == []


@pytest.mark.parametrize("role", ["admin", "manager"])
def test_an_approval_goes_once_and_is_written_down(appmod, client, tt, role):
    h = who(client, appmod, role); rid, cid = box(client, appmod, tt, h); switch(appmod, send=1)
    d = press(client, h, cid); assert d["ok"] and "refund" in d["says"]
    sent = tt.answers(); assert len(sent) == 1 and sent[0][1] == "/return_refund/202309/returns/%s/approve" % rid and sent[0][3] == {"decision": "APPROVE_RECEIVED_PACKAGE"} and sent[0][2]["idempotency_key"]
    assert not press(client, h, cid)["ok"] and len(tt.answers()) == 1
    case = client.get("/api/returns/%d" % cid).get_json()["case"]; assert case["tiktok"]["answer"]["state"] == "sent" and not case["tiktok"]["open"]
    assert any(l["action"] == "TikTok: approved" and "12.50" in l["new_value"] for l in case["log"])


def test_receiving_photos_and_warehouse_steps_send_nothing(appmod, client, tt):
    h = who(client, appmod); _, cid = box(client, appmod, tt, h); switch(appmod, read=1, send=1)
    client.patch("/api/returns/%d" % cid, json={"decision": "approve_refund"}, headers=h)
    for act in ("restocked", "discarded"): client.post("/api/returns/%d/action" % cid, json={"action": act, "without_stock": True}, headers=h)
    appmod._tt_ret_all(); assert tt.answers() == []


def test_the_box_has_to_be_saved_first(appmod, client, tt):
    h = who(client, appmod); _, cid = box(client, appmod, tt, h, save=False); switch(appmod, send=1); assert "Save the box" in press(client, h, cid)["error"] and tt.answers() == []


def test_another_refund_or_status_than_the_one_on_the_screen_stops_it(appmod, client, tt):
    h = who(client, appmod); rid, cid = box(client, appmod, tt, h); switch(appmod, send=1)
    tt.returns[rid].update(refund_amount={"currency": "USD", "refund_total": "30.00"}, update_time=int(time.time())); assert "now 30.00" in press(client, h, cid)["error"]
    tt.returns[rid].update(return_status="RETURN_OR_REFUND_REQUEST_CANCEL", update_time=int(time.time()) + 1); assert "not waiting" in press(client, h, cid, refund=30)["error"]
    assert tt.answers() == []


def test_tiktok_says_it_is_not_allowed(appmod, client, tt):
    h = who(client, appmod); _, cid = box(client, appmod, tt, h); switch(appmod, send=1); tt.eligible = False; assert "time is over" in press(client, h, cid)["error"] and tt.answers() == []


def test_paused_sends_nothing(appmod, client, tt, monkeypatch):
    h = who(client, appmod); _, cid = box(client, appmod, tt, h); switch(appmod, send=1); monkeypatch.setattr(appmod, "_tt_is_paused", lambda o: True); assert "paused" in press(client, h, cid)["error"] and tt.answers() == []


def test_a_lost_answer_that_arrived_is_recognised(appmod, client, tt):
    h = who(client, appmod); _, cid = box(client, appmod, tt, h); switch(appmod, send=1); tt.break_ = "lost after"
    assert press(client, h, cid)["ok"] and len(tt.answers()) == 1      # reading back showed that it arrived


def test_a_lost_answer_is_sent_again_under_the_same_key_only(appmod, client, tt):
    h = who(client, appmod); _, cid = box(client, appmod, tt, h); switch(appmod, send=1); tt.break_ = "lost before"
    assert "did not confirm" in press(client, h, cid)["error"]
    assert "We don't know yet" in press(client, h, cid, "reject", reason="item_not_as_sent")["error"]      # never the opposite answer on top
    assert press(client, h, cid)["ok"]; a, b = tt.answers(); assert a[2]["idempotency_key"] == b[2]["idempotency_key"] and a[3] == b[3]


def test_a_refused_answer_can_be_tried_again_as_a_new_one(appmod, client, tt):
    h = who(client, appmod); _, cid = box(client, appmod, tt, h); switch(appmod, send=1); tt.break_ = "refused"
    assert "did not take it" in press(client, h, cid)["error"]; assert press(client, h, cid)["ok"]
    a, b = tt.answers(); assert a[2]["idempotency_key"] != b[2]["idempotency_key"]


def test_an_answer_that_is_on_its_way_blocks_a_second_press(appmod, tt):
    c = appmod.sdb(appmod.DEFAULT_ORG); now = int(time.time())
    assert RT.claim(c, "R1", 1, "approve", {"a": 1}, 5, "Dana", now)[0]
    assert "right now" in RT.claim(c, "R1", 1, "approve", {"a": 1}, 5, "Omer", now + 5)[2]
    assert RT.claim(c, "R1", 1, "approve", {"a": 2}, 5, "Omer", now + 400)[1] == {"a": 1}; c.close()


def test_a_rejection_needs_tiktoks_reason_and_a_photo(appmod, client, tt):
    h = who(client, appmod); rid, cid = box(client, appmod, tt, h); switch(appmod, send=1)
    assert client.get("/api/returns/%d/reject-reasons" % cid).get_json()["reasons"] == [{"name": "item_not_as_sent", "text": "Not the item we sent"}]
    assert "Choose a reason" in press(client, h, cid, "reject")["error"]; assert "does not accept" in press(client, h, cid, "reject", reason="made_up")["error"]
    assert press(client, h, cid, "reject", reason="item_not_as_sent", comment="Another bottle")["ok"]
    (_, path, _, body), = tt.answers(); assert path == "/return_refund/202606/returns/%s/reject" % rid
    assert body == {"decision": "REJECT_RECEIVED_PACKAGE", "reject_reason": "item_not_as_sent", "comment": "Another bottle", "images": [{"image_id": "img1", "mime_type": "image/jpeg", "width": 600, "height": 600}]}


def test_a_rejection_without_a_photo_or_without_the_photo_permission(appmod, client, tt):
    h = who(client, appmod); _, cid = box(client, appmod, tt, h, save=False); saved(client, h, cid, photo=False); switch(appmod, send=1)
    assert "photo" in press(client, h, cid, "reject", reason="item_not_as_sent")["error"]
    _, cid = box(client, appmod, tt, h); p = appmod.pdb(); p.execute("UPDATE tiktok_shops SET granted_scopes='seller.return_refund.basic' WHERE shop_id=?", (SHOP,)); p.commit(); p.close()
    assert "Seller Center" in press(client, h, cid, "reject", reason="item_not_as_sent")["error"] and tt.answers() == [] and press(client, h, cid)["ok"]


def test_a_quick_refund_cannot_be_rejected(appmod, client, tt):
    h = who(client, appmod); _, cid = box(client, appmod, tt, h, is_quick_refund=True); switch(appmod, send=1); assert "already refunded" in press(client, h, cid, "reject", reason="item_not_as_sent")["error"]


def test_the_buyers_photos_are_asked_for_and_only_safe_links_shown(appmod, client, tt):
    h = who(client, appmod); _, cid = box(client, appmod, tt, h); assert not client.get("/api/returns/%d/buyer-photos" % cid).get_json()["ok"]
    switch(appmod, read=1); d = client.get("/api/returns/%d/buyer-photos" % cid).get_json(); assert d["notes"] == ["It leaked"] and d["photos"] == ["https://img.example/1.jpg"]


def test_a_photo_is_signed_and_sent_as_a_file(appmod, monkeypatch):
    import urllib.request
    seen = {}
    class R:
        def __enter__(s): return s
        def __exit__(s, *a): pass
        def read(s): return json.dumps({"code": 0, "data": {"uri": "tos/1", "width": 600, "height": 400}}).encode()
    monkeypatch.setattr(appmod, "STAGING_SAFE", False); monkeypatch.setattr(appmod, "_tt_valid_token", lambda o, s: {"access_token": "tok"})
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: seen.update(url=req.full_url, body=req.data, h=req.headers, t=timeout) or R())
    assert appmod._tt_upload_image(appmod.DEFAULT_ORG, SHOP, b"\xff\xd8pic", "image/jpeg") == {"image_id": "tos/1", "mime_type": "image/jpeg", "width": 600, "height": 400}
    assert "sign=" in seen["url"] and b"\xff\xd8pic" in seen["body"] and b"DESCRIPTION_IMAGE" in seen["body"] and seen["t"] == 60
    monkeypatch.setattr(appmod, "STAGING_SAFE", True)
    with pytest.raises(appmod.TTError): appmod._tt_upload_image(appmod.DEFAULT_ORG, SHOP, b"x", "image/jpeg")


# ── one return in its window, notes and the archive ──────────────────────────

def one(client, rid): return client.get("/api/returns/tiktok/" + rid).get_json()


def log_video(A, trk, fn, real=True):
    import csv, os
    path = A.log_file(A.DEFAULT_ORG); old = open(path).read() if os.path.exists(path) else ""; head = ",".join(A.LOG_FIELDS)
    with open(path, "w", newline="") as f:                      # like the real file: the names of the columns come first
        f.write(old if old.startswith(head) else head + "\r\n" + old)
        csv.DictWriter(f, A.LOG_FIELDS).writerow({"tracking_number": trk, "station": "Station 2", "date": "2026-12-20", "time": "10:15:00", "duration_seconds": "41", "video_file": fn, "photo_file": "", "worker": "Pat Packer"})
    if real: open(os.path.join(A.video_dir(A.DEFAULT_ORG), fn), "wb").write(b"sample")


def packed(A, lines, label=None):
    order, label = sold(A, lines, label); c = A.sdb(A.DEFAULT_ORG); sid = c.execute("SELECT shipment_id FROM shipment_items WHERE order_id=?", (order,)).fetchone()[0]
    c.execute("UPDATE shipments SET picked_by='Kim Picker',picked_at='2026-12-20 14:00:00',packed_by='Pat Packer',packed_at='2026-12-20 15:15:00' WHERE shipment_id=?", (sid,))
    for st, act in (("17", "item_scanned"), ("18", "item_photo"), ("19", "item_skipped_nobarcode"), ("20", "item_picked")):
        c.execute("INSERT INTO order_events(shipment_id,actor,action,detail) VALUES(?,?,?,?)", (sid, "Kim Picker", act, "#%s sample" % st))
    trk = c.execute("SELECT tracking_code FROM shipments WHERE shipment_id=?", (sid,)).fetchone()[0]; c.commit(); c.close(); return order, label, sid, trk


def test_the_window_shows_the_box_the_people_and_the_video(appmod, client, tt):
    A = appmod; h = who(client, A); sku = product(A, "SKU-" + uuid.uuid4().hex[:6])
    order, _, sid, trk = packed(A, [("17", "Serum PART 1", 1, {"depleted_qty": 1, "depleted_sku": sku}), ("18", "Mask", 1), ("19", "Cream", 1), ("20", "Oil", 1), ("21", "Brush", 1), ("22", "Gone", 1, {"cancelled": 1})])
    fn = "v" + uuid.uuid4().hex[:8] + ".webm"; log_video(A, trk, fn); rid = tt.put(order=order, track=track()); A._tt_ret_once(A.DEFAULT_ORG)
    d = one(client, rid); b = d["box"]; by = {i["sticker"]: i for i in b["items"]}
    assert (b["picked_by"], b["packed_by"], b["tracking"]) == ("Kim Picker", "Pat Packer", trk) and b["not_in_box"] == 0
    assert b["items"][0]["sticker"] == "17" and by["17"]["back"] == 1 and by["17"]["products"] == [{"sku": sku, "qty": 1, "name": "Product " + sku}]
    assert [by[k]["how"] and by[k]["how"]["how"] for k in ("17", "18", "19", "20", "21")] == ["scan", "photo", "skip", "tick", None]
    assert by["22"]["cancelled"] and not any(by[k]["back"] for k in ("18", "19", "20", "21", "22")) and by["18"]["products"] == []
    assert d["videos"][0]["url"] == "/media/video/" + fn and d["videos"][0]["worker"] == "Pat Packer" and not d["videos"][0]["gone"]
    assert "sample_buyer" not in json.dumps(d) and "Sample Buyer" not in json.dumps(d)


def test_what_is_missing_is_said(appmod, client, tt):
    A = appmod; who(client, A); gone = tt.put(order="570000000000000001", track=track())
    order, _, _, trk = packed(A, [("18", "Mask", 1)]); log_video(A, trk, "gone%s.webm" % uuid.uuid4().hex[:6], real=False); rid = tt.put(order=order, track=track()); A._tt_ret_once(A.DEFAULT_ORG); A._tt_ret_once(A.DEFAULT_ORG)
    assert one(client, gone)["box"] is None and one(client, gone)["videos"] == []
    d = one(client, rid); assert d["box"]["not_in_box"] == 1 and d["videos"][0]["url"] == "" and d["videos"][0]["gone"]
    assert client.get("/api/returns/tiktok/nope").status_code == 404


def test_the_floor_sees_the_box_without_video_and_money(appmod, client, tt):
    A = appmod; order, _, _, trk = packed(A, [("17", "Serum PART 1", 1)]); fn = "v" + uuid.uuid4().hex[:8] + ".webm"; log_video(A, trk, fn); rid = tt.put(order=order, track=track()); A._tt_ret_once(A.DEFAULT_ORG)
    h = who(client, A, "picker"); d = one(client, rid)
    assert d["ok"] and d["ret"]["refund"] is None and not d["may_video"] and d["videos"][0]["url"] == "" and fn not in json.dumps(d)
    assert client.post("/api/returns/tiktok/%s/archive" % rid, json={"on": True}, headers=h).status_code == 403


def test_a_note_says_who_and_when(appmod, client, tt):
    A = appmod; rid = tt.put(track=track()); A._tt_ret_once(A.DEFAULT_ORG); h = who(client, A, "worker", "Lee Floor"); url = "/api/returns/tiktok/%s/note" % rid
    assert not client.post(url, json={"note": "  "}, headers=h).get_json()["ok"]
    assert client.post(url, json={"note": "Box is <b>open</b>"}, headers=h).get_json()["ok"]
    n = one(client, rid)["notes"]; assert n[0]["who"] == "Lee Floor" and n[0]["note"] == "Box is <b>open</b>" and abs(n[0]["at"] - time.time()) < 60
    r = client.get("/api/returns/on-the-way").get_json()["rows"][0]; assert (r["notes"], r["note"]) == (1, "Box is <b>open</b>")
    assert client.post("/api/returns/tiktok/nope/note", json={"note": "x"}, headers=h).status_code == 404


def test_an_answered_return_goes_to_the_archive_and_can_come_back(appmod, client, tt):
    A = appmod; h = who(client, A); switch(A, read=True, send=True); rid, cid = box(client, A, tt, h); other = tt.put(track=track()); A._tt_ret_once(A.DEFAULT_ORG); A._tt_ret_once(A.DEFAULT_ORG)
    ids = lambda w="", q="": [r["return_id"] for r in client.get("/api/returns/on-the-way?filter=%s&q=%s" % (w, q)).get_json()["rows"]]
    assert set(ids()) == {rid, other} and ids("archive") == []
    assert press(client, h, cid)["ok"]
    assert ids() == [other] and ids("archive") == [rid] and one(client, rid)["archived"]
    assert ids("archive", "serum") == [rid] and ids("archive", tt.returns[rid]["return_tracking_number"][-8:]) == [rid] and ids("archive", "se%rm") == [] and ids("archive", "nothing_like_it") == []
    assert client.get("/api/returns/on-the-way").get_json()["counts"]["archive"] == 1
    calls = len(tt.calls); move = lambda r, on: client.post("/api/returns/tiktok/%s/archive" % r, json={"on": on}, headers=h)
    assert move(rid, False).get_json()["ok"] and set(ids()) == {rid, other} and ids("archive") == []
    assert move(other, True).get_json()["ok"] and ids() == [rid] and ids("archive") == [other] and one(client, other)["shelf_who"] == "Dana Sample"
    assert move(other, "yes").status_code == 400 and len(tt.calls) == calls
    A._tt_ret_once(A.DEFAULT_ORG); assert ids("archive") == [other], "a new look at TikTok keeps what a person decided"


def test_rejected_and_cancelled_ones_are_archived_and_a_refund_without_a_box_is_not(appmod, client, tt):
    A = appmod; h = who(client, A); a = tt.put(track=track()); b = tt.put(track=track()); A._tt_ret_once(A.DEFAULT_ORG)
    tt.returns[a].update(return_status=RT.REJECTED, update_time=int(time.time())); tt.returns[b].update(return_status=RT.REFUNDED[0], update_time=int(time.time())); A._tt_ret_once(A.DEFAULT_ORG)
    d = client.get("/api/returns/on-the-way").get_json(); assert [(r["return_id"], r["group"]) for r in d["rows"]] == [(b, "refunded")] and d["counts"]["archive"] == 1


def test_another_company_has_no_window(appmod, tt):
    rid = tt.put(track=track()); appmod._tt_ret_once(appmod.DEFAULT_ORG); other = "orgr" + uuid.uuid4().hex[:6]; appmod.provision_org(other)
    c = appmod.sdb(other); assert RT.get(c, rid) is None; c.close()


def test_the_screen_has_the_tab(appmod, client):
    who(client, appmod); html = client.get("/admin/returns").data.decode()
    assert 'id="tabWay"' in html and "/api/returns/on-the-way" in html and "WAY_JS" not in html and "WAY_VIEW" not in html
