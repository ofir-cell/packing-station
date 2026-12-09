"""A person confirms stock, money, and order outcomes. An API key may propose; it may not
decide. Staff sessions keep the old paths.

Covers:
- AI key cannot move a ticket new/ai_ready -> done (403)
- AI key can set done only after a human decision, while writing execution_result
- a question ticket has no separate approval field, so it cannot skip that gate
- AI key cannot set a return decision, refund money, or a stock outcome (403)
- AI key can write ai_decision; a manager/CS/admin accept copies it onto decision
- staff can still close a ticket and set a return decision
- the "don't share tracking" warning is absent once the order is packed
"""
import uuid


def _as(client, A, user, role, name=None):
    with client.session_transaction() as s:
        s.update(user=user, role=role, roles=[role], org=A.DEFAULT_ORG, name=name or user)
    client.set_cookie("csrf_token", "tok")
    return {"X-CSRF-Token": "tok"}


def _admin(client, A, role="admin", user=None, name=None):
    user = user or {"admin": "admin", "cs": "cs1", "worker": "worker1"}.get(role, "admin")
    return _as(client, A, user, role, name)


def _mint(client, A, scopes):
    hdr = _admin(client, A)
    r = client.post("/api/apikeys", json={"label": "AI test", "org": A.DEFAULT_ORG, "scopes": scopes},
                    headers=hdr).get_json()
    assert r["ok"] and r["key"].startswith("ghk_")
    return r["key"]


def _ticket(ai, key, **extra):
    body = {"platform": "whatnot", "username": "amy", "inbound_text": "hello", "type": "question"}
    body.update(extra)
    r = ai.post("/api/tickets", json=body, headers={"Authorization": "Bearer " + key})
    assert r.status_code == 200 and r.get_json()["ok"]
    return r.get_json()["id"]


def _return_case(client, A, hdr):
    trk = "9300" + uuid.uuid4().hex[:10]
    c = A.sdb(A.DEFAULT_ORG)
    sid = "S" + uuid.uuid4().hex[:8]
    c.execute("""INSERT INTO shipments(shipment_id,status,platform,import_batch,import_label,tracking_code,
                 buyer_username,buyer_name) VALUES(?,'packed','tiktok','b','TT Live',?,'janed','Jane D')""",
              (sid, trk))
    c.commit(); c.close()
    cid = client.post("/api/returns", json={"tracking_in": trk}, headers=hdr).get_json()["id"]
    return cid


def test_ai_cannot_close_ticket_from_new_or_ai_ready(appmod, client):
    A = appmod
    key = _mint(client, A, ["tickets:read", "tickets:write"])
    ai = A.app.test_client()
    h = {"Authorization": "Bearer " + key}
    tid = _ticket(ai, key, type="where_order", inbound_text="where is it")
    r = ai.patch("/api/tickets/%d" % tid, json={"status": "done"}, headers=h)
    assert r.status_code == 403
    assert "decided_wait_ai" in r.get_json()["error"]
    g = ai.get("/api/tickets/%d" % tid, headers=h).get_json()["ticket"]
    assert g["status"] == "new"
    # Moving to ai_ready is still allowed, and done from there is still refused.
    assert ai.patch("/api/tickets/%d" % tid, json={"status": "ai_ready", "ai_summary_he": "סיכום"},
                    headers=h).get_json()["ok"]
    r2 = ai.patch("/api/tickets/%d" % tid, json={"status": "done", "execution_result": "sent reply"},
                  headers=h)
    assert r2.status_code == 403
    assert ai.get("/api/tickets/%d" % tid, headers=h).get_json()["ticket"]["status"] == "ai_ready"


def test_ai_closes_only_after_human_decision_with_execution_result(appmod, client):
    A = appmod
    key = _mint(client, A, ["tickets:write"])
    ai = A.app.test_client()
    h = {"Authorization": "Bearer " + key}
    tid = _ticket(ai, key, type="refund_return", inbound_text="refund please")
    hdr = _admin(client, A, name="Boss")
    # A human decision without the execution write is not enough.
    assert client.patch("/api/tickets/%d" % tid, json={"decision": "full_refund", "decision_amount": 12},
                        headers=hdr).get_json()["ok"]
    bare = ai.patch("/api/tickets/%d" % tid, json={"status": "done"}, headers=h)
    assert bare.status_code == 403
    empty = ai.patch("/api/tickets/%d" % tid, json={"status": "done", "execution_result": "   "}, headers=h)
    assert empty.status_code == 403
    ok = ai.patch("/api/tickets/%d" % tid,
                  json={"status": "done", "execution_result": "refunded $12 on Whatnot", "executed_at": "2026-12-09T12:00:00"},
                  headers=h)
    assert ok.status_code == 200 and ok.get_json()["ok"]
    g = client.get("/api/tickets/%d" % tid, headers=hdr).get_json()["ticket"]
    assert g["status"] == "done" and g["decision"] == "full_refund" and g["decided_by"] == "Boss"
    assert g["execution_result"] == "refunded $12 on Whatnot"


def test_question_ticket_has_no_shortcut_around_a_human_decision(appmod, client):
    A = appmod
    key = _mint(client, A, ["tickets:write"])
    ai = A.app.test_client()
    h = {"Authorization": "Bearer " + key}
    tid = _ticket(ai, key, type="question", inbound_text="what shade is this")
    # No separate approval column exists, so a non-money question still cannot be closed
    # from new, even with an execution_result.
    r = ai.patch("/api/tickets/%d" % tid,
                 json={"status": "done", "execution_result": "answered in chat"}, headers=h)
    assert r.status_code == 403
    # After a person approves a non-money reply, the same write is allowed.
    cs = A.app.test_client()
    csh = _admin(cs, A, role="cs", name="Casey")
    assert cs.patch("/api/tickets/%d" % tid, json={"decision": "send_reply"}, headers=csh).get_json()["ok"]
    ok = ai.patch("/api/tickets/%d" % tid,
                  json={"status": "done", "execution_result": "reply sent"}, headers=h)
    assert ok.status_code == 200
    g = cs.get("/api/tickets/%d" % tid, headers=csh).get_json()["ticket"]
    assert g["status"] == "done" and g["type"] == "question" and g["decided_by"] == "Casey"


def test_staff_can_still_close_a_ticket_directly(appmod, client):
    A = appmod
    hdr = _admin(client, A)
    tid = client.post("/api/tickets", json={"platform": "tiktok", "username": "bob", "type": "question",
                                            "inbound_text": "hi"}, headers=hdr).get_json()["id"]
    r = client.patch("/api/tickets/%d" % tid, json={"status": "done"}, headers=hdr)
    assert r.status_code == 200 and r.get_json()["ok"]
    assert client.get("/api/tickets/%d" % tid, headers=hdr).get_json()["ticket"]["status"] == "done"


def test_ai_return_proposal_and_human_accept(appmod, client):
    A = appmod
    hdr = _admin(client, A, name="Boss")
    key = _mint(client, A, ["returns:write"])
    ai = A.app.test_client()
    h = {"Authorization": "Bearer " + key}
    cid = _return_case(client, A, hdr)
    denied = ai.patch("/api/returns/%d" % cid, json={"decision": "restock"}, headers=h)
    assert denied.status_code == 403 and "ai_decision" in denied.get_json()["error"]
    money = ai.patch("/api/returns/%d" % cid, json={"refund_amount": 19.5, "refund_status": "refunded"}, headers=h)
    assert money.status_code == 403
    stock = ai.patch("/api/returns/%d" % cid, json={"status": "restocked"}, headers=h)
    assert stock.status_code == 403
    # A non-stock status and the proposal still go through.
    ok = ai.patch("/api/returns/%d" % cid, json={"status": "hold", "ai_decision": "restock",
                                                 "ai_decision_reason": "sealed"}, headers=h)
    assert ok.status_code == 200 and ok.get_json()["ok"]
    g = client.get("/api/returns/%d" % cid, headers=hdr).get_json()["case"]
    assert g["status"] == "hold" and g["ai_decision"] == "restock" and not (g.get("decision") or "")
    assert g.get("refund_amount") in (None, 0, "")
    # The AI key cannot accept its own suggestion. Floor staff cannot either.
    assert ai.post("/api/returns/%d/accept-suggestion" % cid, json={}, headers=h).status_code == 403
    worker = A.app.test_client()
    wh = _admin(worker, A, role="worker", name="Pam")
    assert worker.post("/api/returns/%d/accept-suggestion" % cid, json={}, headers=wh).status_code == 403
    assert worker.patch("/api/returns/%d" % cid, json={"decision": "discard"}, headers=wh).status_code == 403
    # CS accepts: the real decision is stamped with who and when.
    cs = A.app.test_client()
    csh = _admin(cs, A, role="cs", name="Casey")
    acc = cs.post("/api/returns/%d/accept-suggestion" % cid, json={}, headers=csh)
    assert acc.status_code == 200 and acc.get_json()["decision"] == "restock"
    g = cs.get("/api/returns/%d" % cid, headers=csh).get_json()["case"]
    assert g["decision"] == "restock" and g["decision_by"] == "Casey" and g["decision_at"]
    # Accepting again is idempotent and does not move the stamp.
    again = cs.post("/api/returns/%d/accept-suggestion" % cid, json={}, headers=csh).get_json()
    assert again["ok"] and again["decision_by"] == "Casey" and again["decision_at"] == g["decision_at"]


def test_manager_accepts_suggestion_staff_decision_unchanged(appmod, client):
    A = appmod
    uname = "mgr" + uuid.uuid4().hex[:6]
    with A.update_json(A.USERS_FILE) as u:
        u[uname] = {"password": "x", "role": "manager", "name": "Morgan", "org": A.DEFAULT_ORG}
    hdr = _admin(client, A, name="Boss")
    key = _mint(client, A, ["returns:write"])
    ai = A.app.test_client()
    h = {"Authorization": "Bearer " + key}
    cid = _return_case(client, A, hdr)
    ai.patch("/api/returns/%d" % cid, json={"ai_decision": "discard", "ai_decision_reason": "empty box"},
             headers=h)
    mgr = A.app.test_client()
    mh = _as(mgr, A, uname, "manager", "Morgan")
    acc = mgr.post("/api/returns/%d/accept-suggestion" % cid, json={}, headers=mh)
    assert acc.status_code == 200 and acc.get_json()["decision_by"] == "Morgan"
    # A person can still set the decision directly, with no proposal, and can still record money.
    hdr = _admin(client, A, name="Boss")
    cid2 = _return_case(client, A, hdr)
    direct = client.patch("/api/returns/%d" % cid2, json={"decision": "hold", "refund_amount": 8,
                                                          "refund_status": "pending"}, headers=hdr)
    assert direct.status_code == 200 and direct.get_json()["ok"]
    g = client.get("/api/returns/%d" % cid2, headers=hdr).get_json()["case"]
    assert g["decision"] == "hold" and g["decision_by"] == "Boss" and g["decision_at"]
    assert g["refund_amount"] == 8 and g["refund_status"] == "pending"
    # Accept does not overwrite a different decision a person already made.
    ai.patch("/api/returns/%d" % cid2, json={"ai_decision": "restock"}, headers=h)
    clash = mgr.post("/api/returns/%d/accept-suggestion" % cid2, json={}, headers=mh)
    assert clash.status_code == 409
    assert client.get("/api/returns/%d" % cid2, headers=hdr).get_json()["case"]["decision"] == "hold"


def test_packed_order_has_no_tracking_warning(appmod, client):
    A = appmod
    hdr = _admin(client, A)
    old = "No real acceptance scan yet — don't share tracking as proof of shipment."

    def _ship(status, delivery):
        trk = "9400" + uuid.uuid4().hex[:10]
        c = A.sdb(A.DEFAULT_ORG)
        sid = "S" + uuid.uuid4().hex[:8]
        c.execute("""INSERT INTO shipments(shipment_id,status,platform,import_batch,import_label,
                     tracking_code,buyer_username,buyer_name,delivery_status)
                     VALUES(?,?,'whatnot','b','HERA Live',?,'janed','Jane D',?)""",
                  (sid, status, trk, delivery))
        c.commit(); c.close()
        tid = client.post("/api/tickets", json={"tracking": trk, "type": "where_order",
                                                "inbound_text": "where is my order?"},
                          headers=hdr).get_json()["id"]
        w = client.get("/api/tickets/%d" % tid, headers=hdr).get_json()["ticket"]["warnings"]
        return w

    packed = _ship("packed", "PRE_TRANSIT")
    assert old not in packed
    assert not any("don't share tracking" in x for x in packed)
    shipped = _ship("shipped", "")
    assert old not in shipped
    assert not any("don't share tracking" in x for x in shipped)
    waiting = _ship("pending", "PRE_TRANSIT")
    assert old not in waiting
    assert any("isn't packed yet" in x for x in waiting)
    scanned = _ship("pending", "IN_TRANSIT")
    assert not any("don't share tracking" in x or "acceptance scan" in x for x in scanned)
