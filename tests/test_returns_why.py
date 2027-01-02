"""Why things come back. Sample data. What must hold: a share is always out of what was packed, a cancelled or rejected
request is not counted, past requests are read once without touching the list, and the floor sees none of it."""
import time
import uuid

import pytest

import returns_why as RW
from test_returns_tiktok import item, product, switch, tt, track, who, wipe  # noqa: F401 (tt is a fixture)

DAY = 86400


@pytest.fixture
def clean(appmod, tt):  # noqa: F811
    c = appmod.sdb(appmod.DEFAULT_ORG); c.execute("UPDATE shipments SET packed_at=NULL WHERE platform='tiktok'"); c.commit(); c.close(); return tt


def boxes(A, n, label, picker="Kim", packer="Pat", sticker="17", name="Serum PART 1", ago=5, sku=""):
    """n packed boxes with one item each. -> their order numbers"""
    c = A.sdb(A.DEFAULT_ORG); out = []; at = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() - ago * DAY))
    for _ in range(n):
        u = uuid.uuid4().hex[:10]; order = "57" + str(uuid.uuid4().int)[:16]; out.append(order)
        c.execute("INSERT INTO shipments(shipment_id,status,platform,import_label,tracking_code,picked_by,packed_by,packed_at) VALUES(?,'shipped','tiktok',?,?,?,?,?)", ("W" + u, label, "9400" + str(uuid.uuid4().int)[:18], picker, packer, at))
        c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,depleted_qty,depleted_sku) VALUES(?,?,?,?,1,?,?)", ("W" + u, order, sticker, name, 1 if sku else 0, sku))
    c.commit(); c.close(); return out


def why(client, **q): return client.get("/api/returns/why", query_string=q).get_json()


def test_shares_are_out_of_what_was_packed(appmod, client, clean):
    A = appmod; tt = clean; who(client, A); switch(A, read=1); sku = product(A, "W-" + uuid.uuid4().hex[:6]); lab = "Live " + uuid.uuid4().hex[:5]
    a = boxes(A, 40, lab, picker="Kim", sku=sku); b = boxes(A, 100, lab, picker="Lee", sticker="18", name="Mask")
    for o in a[:4]: tt.put(order=o, track=track(), return_reason_text="Wrong item was sent")
    for o in b[:5]: tt.put(order=o, track=track(), items=[item("Mask", "18")], return_reason_text="Changed my mind")
    tt.put(order=b[9], status="RETURN_OR_REFUND_REQUEST_CANCEL"); tt.put(order=b[10], status="REFUND_OR_RETURN_REQUEST_REJECT"); tt.put(order=b[11], status="RETURN_OR_REFUND_REQUEST_COMPLETE", return_type="REFUND", items=[item("Mask", "18")], refund="5.00", return_reason_text="Changed my mind")
    A._tt_ret_once(A.DEFAULT_ORG); d = why(client)
    assert d["ready"] and (d["n"], d["left_out"], d["sent_back"], d["refund_only"]) == (10, 2, 9, 1) and (d["refunded"], d["open"]) == (5.0, 112.5)
    assert (d["packed"], d["came"], d["rate"]) == (140, 10, 7.1) and [(r["reason"], r["n"], r["share"]) for r in d["reasons"]] == [("Changed my mind", 6, 60.0), ("Wrong item was sent", 4, 40.0)]
    assert [(p["name"], p["n"], p["of"], p["rate"]) for p in d["pickers"]] == [("Kim", 4, 40, 10.0), ("Lee", 6, 100, 6.0)], "Lee has more returns, and a smaller share"
    assert d["pickers"][0]["why"] == "Wrong item was sent" and d["products"][0]["name"] == "Product " + sku and d["products"][0]["rate"] == 10.0
    assert [(p["name"], p["n"], p["of"]) for p in d["products"]][1] == ("Product not named yet", 6, 100) and [(x["name"], x["n"], x["of"]) for x in d["lives"]] == [(lab, 10, 140)]
    assert sum(w["n"] for w in d["weeks"]) == 10 and d["unmatched"] == 0
    one = why(client, reason="Wrong item was sent"); assert one["n"] == 4 and len(one["reasons"]) == 2 and [p["name"] for p in one["pickers"]] == ["Kim"] and one["rate"] == 2.9


def test_few_boxes_are_not_judged(appmod, client, clean):
    A = appmod; who(client, A); switch(A, read=1); lab = "Live " + uuid.uuid4().hex[:5]
    few = boxes(A, 3, lab, picker="New"); many = boxes(A, 60, lab, picker="Old")
    clean.put(order=few[0], track=track()); clean.put(order=many[0], track=track()); A._tt_ret_once(A.DEFAULT_ORG); d = why(client)
    assert [(p["name"], p["few"]) for p in d["pickers"]] == [("Old", False), ("New", True)]


def test_past_requests_are_read_once_and_stay_off_the_list(appmod, client, clean):
    A = appmod; tt = clean; who(client, A); switch(A, read=1)
    tt.put(status="RETURN_OR_REFUND_REQUEST_COMPLETE", create_time=int(time.time()) - 50 * DAY, update_time=int(time.time()) - 45 * DAY); tt.put(status="RETURN_OR_REFUND_REQUEST_COMPLETE", create_time=int(time.time()) - 200 * DAY)
    A._tt_ret_once(A.DEFAULT_ORG); d = client.get("/api/returns/on-the-way").get_json(); assert d["counts"]["all"] == 0 and d["counts"]["archive"] == 0
    assert why(client)["n"] == 0 and why(client, days=60)["n"] == 1 and why(client, days=90)["n"] == 1
    n = len([c for c in tt.calls if "create_time_ge" in (c[3] or {})]); A._tt_ret_once(A.DEFAULT_ORG); assert n == 9 and len([c for c in tt.calls if "create_time_ge" in (c[3] or {})]) == 9
    rid = tt.put(return_type="REFUND", status="RETURN_OR_REFUND_REQUEST_PENDING"); A._tt_ret_once(A.DEFAULT_ORG); assert why(client)["n"] == 1, "a new request is added as it comes"
    tt.returns[rid].update(return_status="RETURN_OR_REFUND_REQUEST_CANCEL", update_time=int(time.time()) + 5); A._tt_ret_once(A.DEFAULT_ORG); assert why(client)["n"] == 0


def test_past_requests_that_fail_do_not_stop_the_list(appmod, client, clean, monkeypatch):
    A = appmod; tt = clean; who(client, A); switch(A, read=1); tt.put(track=track()); real = tt.request
    monkeypatch.setattr(A, "_tt_request", lambda m, u, params=None, body=None, **k: {"code": 1, "message": "no"} if "create_time_ge" in (body or {}) else real(m, u, params, body))
    A._tt_ret_once(A.DEFAULT_ORG); d = client.get("/api/returns/on-the-way").get_json(); assert len(d["rows"]) == 1 and not d["error"] and not why(client)["ready"]
    monkeypatch.setattr(A, "_tt_request", real); A._tt_ret_once(A.DEFAULT_ORG); assert why(client)["ready"] and why(client)["n"] == 1


@pytest.mark.parametrize("role,code,people", [("admin", 200, True), ("manager", 200, False), ("cs", 200, False), ("worker", 403, False), ("picker", 403, False)])
def test_who_sees_it(appmod, client, clean, role, code, people):
    who(client, appmod, role); r = client.get("/api/returns/why"); assert r.status_code == code
    if code == 200: assert ("pickers" in r.get_json()) is people and ("packers" in r.get_json()) is people
    page = client.get("/admin/returns").get_data(as_text=True); assert ('class="tab hidden" id="tabWhy"' in page) is (code != 200) and "__WHY__" not in page


def test_one_order_with_two_of_the_same_is_not_counted_twice(appmod, client, clean):
    A = appmod; who(client, A); switch(A, read=1); o = boxes(A, 1, "Live x")[0]
    clean.put(order=o, track=track()); clean.put(order=o, track=track()); A._tt_ret_once(A.DEFAULT_ORG); d = why(client)
    assert d["came"] == 1 and d["products"][0]["n"] == 1
