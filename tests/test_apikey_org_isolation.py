"""API keys are per-org. Create, list, revoke and use all take the org from the
authenticated caller (session or the key row), never from the request. A key whose
stored org is missing or not a known tenant does not authenticate and does not open
a filesystem path. Keys already bound to a real org keep working for that org only.
"""
import os
import uuid

import pytest


def _login(A, org):
    uname = "adm" + uuid.uuid4().hex[:8]
    with A.update_json(A.USERS_FILE) as users:
        users[uname] = {"password": "x", "role": "admin", "name": "Admin", "org": org}
    c = A.app.test_client()
    with c.session_transaction() as s:
        s.update(user=uname, role="admin", roles=["admin"], org=org, name="Admin")
    c.set_cookie("csrf_token", "tok")
    return c, {"X-CSRF-Token": "tok"}


def _mk_org(A, prefix):
    org = prefix + uuid.uuid4().hex[:8]
    c = A.pdb()
    c.execute("""INSERT INTO organizations(org_id,company_name,brand_mark,sub_status,plan,active)
                 VALUES(?,?,?,'active','pro',1)""",
              (org, org, org[:10].upper()))
    c.commit(); c.close()
    A.provision_org(org)
    return org


def _insert_key(A, org, scopes="tickets:read,tickets:write,customers:read,returns:read"):
    """A row already in api_keys, as an integration created before this fix. No rewrite."""
    raw = "ghk_" + uuid.uuid4().hex + uuid.uuid4().hex[:8]
    c = A.pdb()
    c.execute("""INSERT INTO api_keys(key_hash,prefix,label,org,scopes,created_by)
                 VALUES(?,?,?,?,?,?)""",
              (A._apikey_hash(raw), raw[:12], "preexisting", org, scopes, "seed"))
    c.commit(); c.close()
    return raw


def _ship(A, org, username):
    c = A.sdb(org)
    sid = "S" + uuid.uuid4().hex[:10]
    c.execute("""INSERT INTO shipments(shipment_id,status,platform,buyer_username,buyer_name)
                 VALUES(?,'packed','tiktok',?,?)""",
              (sid, username, "Secret " + username))
    c.commit(); c.close()
    return sid


def test_org_path_rejects_traversal(appmod):
    A = appmod
    root_db = os.path.join(A.DATA_DIR, "shipments.db")
    before = os.path.exists(root_db)
    escape = os.path.join(A.DATA_DIR, "escape-apikey")
    for bad in ("", None, "..", "../escape-apikey", "a/b", "a\\b", "foo/../../etc", "5sec/../x"):
        with pytest.raises(RuntimeError):
            A.org_path(bad, "shipments.db")
    with pytest.raises(RuntimeError):
        A.sdb("..")
    with pytest.raises(RuntimeError):
        A.sdb("../escape-apikey")
    assert os.path.exists(root_db) is before
    assert not os.path.exists(escape)
    # A normal tenant id, including the mixed-case ids older tests use, still resolves inside ORGS_DIR.
    p = A.org_path("tenantC", "shipments.db")
    assert os.path.abspath(p).startswith(os.path.abspath(A.ORGS_DIR) + os.sep)


def test_create_ignores_foreign_org_and_traversal(appmod):
    A = appmod
    orgb = _mk_org(A, "az")
    ca, hdr = _login(A, A.DEFAULT_ORG)
    label = "x" + uuid.uuid4().hex[:8]
    for bad in (orgb, "../" + orgb, "..", "../../etc", A.DEFAULT_ORG + "/../" + orgb,
                "/etc", "5sec/../../x", {"org_id": orgb}, ["../x"]):
        r = ca.post("/api/apikeys", json={"label": label, "org": bad}, headers=hdr)
        assert r.status_code == 403, bad
        assert r.get_json()["ok"] is False
    c = A.pdb()
    n = c.execute("SELECT COUNT(*) n FROM api_keys WHERE label=? OR org=?", (label, orgb)).fetchone()["n"]
    c.close()
    assert n == 0
    assert not os.path.exists(os.path.join(A.DATA_DIR, "escape-apikey"))


def test_same_org_create_list_use_revoke(appmod):
    A = appmod
    ca, hdr = _login(A, A.DEFAULT_ORG)
    # The screen no longer sends an org. Omitting it binds the key to the session org.
    r = ca.post("/api/apikeys", json={"label": "own", "scopes": [
        "tickets:read", "tickets:write", "customers:read", "returns:read"]}, headers=hdr)
    assert r.status_code == 200
    body = r.get_json()
    assert body["ok"] and body["org"] == A.DEFAULT_ORG and body["key"].startswith("ghk_")
    key = body["key"]
    # Sending the caller's own org still works (older clients did this).
    r2 = ca.post("/api/apikeys", json={"label": "own2", "org": A.DEFAULT_ORG}, headers=hdr)
    assert r2.status_code == 200 and r2.get_json()["org"] == A.DEFAULT_ORG
    listed = ca.get("/api/apikeys").get_json()
    assert listed["ok"]
    mine = [k for k in listed["keys"] if k["prefix"] == key[:12]]
    assert len(mine) == 1 and mine[0]["org"] == A.DEFAULT_ORG
    page = ca.get("/admin/api-keys").get_data(as_text=True)
    assert 'id="org"' not in page and "Account (org)" not in page
    buyer = "ownbuyer" + uuid.uuid4().hex[:8]
    _ship(A, A.DEFAULT_ORG, buyer)
    ai = A.app.test_client()
    h = {"Authorization": "Bearer " + key}
    found = ai.get("/api/customers/search?q=" + buyer, headers=h)
    assert found.status_code == 200 and buyer in found.get_data(as_text=True)
    marker = "mark" + uuid.uuid4().hex[:8]
    t = ai.post("/api/tickets", json={"username": marker, "inbound_text": "hi", "org": "someone-else"}, headers=h)
    assert t.status_code == 200 and t.get_json()["ok"]
    c = A.sdb(A.DEFAULT_ORG)
    row = c.execute("SELECT account,username FROM tickets WHERE username=?", (marker,)).fetchone()
    c.close()
    assert row is not None and row["account"] == A.DEFAULT_ORG
    kid = mine[0]["id"]
    rv = ca.post("/api/apikeys/%d/revoke" % kid, json={}, headers=hdr)
    assert rv.status_code == 200 and rv.get_json()["ok"] is True
    again = ca.get("/api/apikeys").get_json()["keys"]
    assert any(k["id"] == kid and k["revoked"] for k in again)
    assert ai.get("/api/tickets", headers=h).status_code == 401


def test_list_revoke_and_use_cannot_cross_orgs(appmod):
    A = appmod
    orgb = _mk_org(A, "az")
    ca, ha = _login(A, A.DEFAULT_ORG)
    cb, hb = _login(A, orgb)
    ka = ca.post("/api/apikeys", json={"label": "keyA"}, headers=ha).get_json()["key"]
    kb = cb.post("/api/apikeys", json={"label": "keyB"}, headers=hb).get_json()["key"]
    la = ca.get("/api/apikeys").get_json()["keys"]
    lb = cb.get("/api/apikeys").get_json()["keys"]
    assert all(k["org"] == A.DEFAULT_ORG for k in la)
    assert all(k["org"] == orgb for k in lb)
    assert not any(k["prefix"] == kb[:12] for k in la)
    assert not any(k["prefix"] == ka[:12] for k in lb)
    idb = next(k["id"] for k in lb if k["prefix"] == kb[:12])
    denied = ca.post("/api/apikeys/%d/revoke" % idb, json={}, headers=ha)
    assert denied.status_code == 404
    c = A.pdb()
    assert c.execute("SELECT revoked FROM api_keys WHERE id=?", (idb,)).fetchone()["revoked"] in (0, None)
    c.close()
    secret_b = "onlyb" + uuid.uuid4().hex[:8]
    secret_a = "onlya" + uuid.uuid4().hex[:8]
    _ship(A, orgb, secret_b)
    _ship(A, A.DEFAULT_ORG, secret_a)
    c = A.sdb(orgb)
    c.execute("INSERT INTO return_cases(customer_username,customer_name,status) VALUES(?,?,'received')",
              (secret_b, "Secret B"))
    c.commit(); c.close()
    ai = A.app.test_client()
    ha_key = {"Authorization": "Bearer " + ka}
    hb_key = {"Authorization": "Bearer " + kb}
    # A's key, even when the request names B, only sees A's data.
    search = ai.get("/api/customers/search?q=" + secret_b + "&org=" + orgb, headers=ha_key)
    assert search.status_code == 200 and secret_b not in search.get_data(as_text=True)
    detail = ai.get("/api/customers/" + secret_b + "?org=" + orgb, headers=ha_key)
    assert detail.get_json().get("ok") is False
    own = ai.get("/api/customers/search?q=" + secret_a, headers=ha_key)
    assert secret_a in own.get_data(as_text=True)
    rets = ai.get("/api/returns?org=" + orgb, headers=ha_key)
    assert rets.status_code == 200 and secret_b not in rets.get_data(as_text=True)
    seen = ai.get("/api/returns", headers=hb_key)
    assert secret_b in seen.get_data(as_text=True)
    # A session for A plus B's key still acts as B, not as the cookie's org.
    mixed = ca.get("/api/customers/search?q=" + secret_b, headers={**ha, "Authorization": "Bearer " + kb})
    assert secret_b in mixed.get_data(as_text=True)
    assert secret_a not in mixed.get_data(as_text=True)
    marker = "mark" + uuid.uuid4().hex[:8]
    cr = ai.post("/api/tickets", json={"username": marker, "inbound_text": "hi", "org": orgb}, headers=ha_key)
    assert cr.status_code == 200
    cbdb = A.sdb(orgb)
    assert cbdb.execute("SELECT COUNT(*) n FROM tickets WHERE username=?", (marker,)).fetchone()["n"] == 0
    cbdb.close()
    cadb = A.sdb(A.DEFAULT_ORG)
    row = cadb.execute("SELECT account FROM tickets WHERE username=?", (marker,)).fetchone()
    cadb.close()
    assert row is not None and row["account"] == A.DEFAULT_ORG
    # B's own admin can still revoke B's key.
    ok = cb.post("/api/apikeys/%d/revoke" % idb, json={}, headers=hb)
    assert ok.status_code == 200 and ok.get_json()["ok"] is True
    assert ai.get("/api/tickets", headers=hb_key).status_code == 401


def test_return_photo_stays_in_the_key_org(appmod):
    A = appmod
    orgb = _mk_org(A, "az")
    ca, ha = _login(A, A.DEFAULT_ORG)
    cb, hb = _login(A, orgb)
    ka = ca.post("/api/apikeys", json={"label": "photoA"}, headers=ha).get_json()["key"]
    kb = cb.post("/api/apikeys", json={"label": "photoB"}, headers=hb).get_json()["key"]
    fname = "retsec-" + uuid.uuid4().hex[:8] + ".jpg"
    folder = A.org_path(orgb, "returns")
    os.makedirs(folder, exist_ok=True)
    payload = b"ORG-B-SECRET-PHOTO-" + uuid.uuid4().hex.encode()
    with open(os.path.join(folder, fname), "wb") as f:
        f.write(payload)
    c = A.sdb(orgb)
    c.execute("INSERT INTO return_photos(case_id,photo_key,label) VALUES(1,?,'outside')", (fname,))
    pid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
    c.commit(); c.close()
    ai = A.app.test_client()
    foreign = ai.get("/return-photo/%d" % pid, headers={"Authorization": "Bearer " + ka})
    assert payload not in foreign.get_data()
    own = ai.get("/return-photo/%d" % pid, headers={"Authorization": "Bearer " + kb})
    assert own.status_code == 200 and own.get_data() == payload
    # A cookie for A must not redirect the key onto A's files.
    mixed = ca.get("/return-photo/%d" % pid, headers={**ha, "Authorization": "Bearer " + kb})
    assert mixed.get_data() == payload


def test_existing_bound_key_keeps_working_for_its_org(appmod):
    A = appmod
    orgb = _mk_org(A, "leg")
    raw = _insert_key(A, A.DEFAULT_ORG)
    secret_b = "legb" + uuid.uuid4().hex[:8]
    _ship(A, orgb, secret_b)
    ai = A.app.test_client()
    h = {"Authorization": "Bearer " + raw}
    assert ai.get("/api/tickets", headers=h).status_code == 200
    search = ai.get("/api/customers/search?q=" + secret_b + "&org=" + orgb, headers=h)
    assert search.status_code == 200 and secret_b not in search.get_data(as_text=True)
    # The row was not rewritten.
    c = A.pdb()
    row = c.execute("SELECT org,revoked FROM api_keys WHERE prefix=?", (raw[:12],)).fetchone()
    c.close()
    assert row["org"] == A.DEFAULT_ORG and not row["revoked"]


def test_unbound_or_unknown_org_key_does_not_authenticate_or_touch_disk(appmod):
    A = appmod
    root_db = os.path.join(A.DATA_DIR, "shipments.db")
    before_root = os.path.exists(root_db)
    escape = os.path.join(A.DATA_DIR, "escape-apikey")
    ghost = os.path.join(A.ORGS_DIR, "notarealorg")
    # A traversal string that somehow also exists as an organizations row still must not be used.
    evil = "../escape-apikey"
    c = A.pdb()
    c.execute("""INSERT INTO organizations(org_id,company_name,brand_mark,sub_status,plan,active)
                 VALUES(?,?,?,'active','pro',1)""", (evil, "Evil", "EVIL"))
    c.commit(); c.close()
    client, hdr = _login(A, evil)
    blocked = client.post("/api/apikeys", json={"label": "nope" + uuid.uuid4().hex[:6]}, headers=hdr)
    assert blocked.status_code == 403
    assert client.get("/api/apikeys").status_code == 403
    ai = A.app.test_client()
    try:
        for org in ("", "..", "../escape-apikey", "notarealorg", "5sec/../x", "__platform__"):
            raw = _insert_key(A, org)
            r = ai.get("/api/tickets", headers={"Authorization": "Bearer " + raw})
            assert r.status_code == 401, org
            r2 = ai.get("/api/customers/search?q=ab&org=" + A.DEFAULT_ORG, headers={"Authorization": "Bearer " + raw})
            assert r2.status_code == 401, org
        assert os.path.exists(root_db) is before_root
        assert not os.path.exists(escape)
        assert not os.path.exists(ghost)
        assert not os.path.exists(os.path.abspath(os.path.join(A.ORGS_DIR, evil)))
    finally:
        # Don't leave a traversal id in the tenant directory for later tests.
        c = A.pdb()
        c.execute("DELETE FROM organizations WHERE org_id=?", (evil,))
        c.commit(); c.close()
