"""Connecting the same TikTok seller again: one row per real shop, the new permissions are kept and shown."""
import uuid

import pytest

ORDER, FIN = "seller.order.info", "seller.finance.info"


@pytest.fixture
def seller(appmod):
    t = uuid.uuid4().hex[:8]; s = {"open": "open-" + t, "shop": "74" + str(uuid.uuid4().int)[:16], "name": "Sample seller " + t}
    yield s
    c = appmod.pdb(); c.execute("DELETE FROM tiktok_shops WHERE seller_name=?", (s["name"],)); c.commit(); c.close()


def _connect(A, client, monkeypatch, s, scopes, listed, token="new", org=None):
    monkeypatch.setattr(A, "_tt_token_exchange", lambda code: {"data": {"access_token": token, "refresh_token": "r-" + token, "open_id": s["open"],
                        "seller_name": s["name"], "granted_scopes": scopes, "access_token_expire_in": 4102444800}})
    monkeypatch.setattr(A, "_tt_get_shops", lambda tok: {"data": {"shops": [{"id": s["shop"], "cipher": "CIPH", "name": "Sample shop", "region": "US"}]}}
                        if listed else {"code": 105005, "message": "no permission"})
    return client.get("/api/tiktok/callback?code=x&state=" + A._tt_state(org or A.DEFAULT_ORG))


def _rows(A, s):
    c = A.pdb(); r = {x["shop_id"]: dict(x) for x in c.execute("SELECT * FROM tiktok_shops WHERE seller_name=?", (s["name"],))}; c.close()
    return r


def test_no_shop_list_renews_the_shop_we_have(appmod, client, seller, monkeypatch, capsys):
    _connect(appmod, client, monkeypatch, seller, [ORDER], True, "old")
    assert _connect(appmod, client, monkeypatch, seller, [ORDER, FIN], False).status_code == 200
    r = _rows(appmod, seller); assert list(r) == [seller["shop"]]
    r = r[seller["shop"]]
    assert (r["access_token"], r["shop_cipher"], r["shop_name"], r["active"]) == ("new", "CIPH", "Sample shop", 1) and FIN in r["granted_scopes"]
    assert "105005" in capsys.readouterr().out


def test_the_stand_in_goes_out_of_use_and_nothing_is_purged(appmod, client, seller, monkeypatch):
    _connect(appmod, client, monkeypatch, seller, [ORDER], False, "first")        # nothing known yet: the stand-in is all we have
    assert {k: v["active"] for k, v in _rows(appmod, seller).items()} == {seller["open"]: 1}
    other = "sm" + uuid.uuid4().hex[:6]; _connect(appmod, client, monkeypatch, seller, [ORDER], True, "x", org=other)
    c = appmod.pdb(); get = lambda org, sid: c.execute("SELECT * FROM tiktok_shops WHERE org_id=? AND shop_id=?", (org, sid)).fetchone()
    assert get(appmod.DEFAULT_ORG, seller["open"])["active"] == 1                  # another company's shop changes nothing here
    _connect(appmod, client, monkeypatch, seller, [ORDER, FIN], True)
    old, real = get(appmod.DEFAULT_ORG, seller["open"]), get(appmod.DEFAULT_ORG, seller["shop"])
    assert (old["active"], old["access_token"], real["active"], real["access_token"]) == (0, "first", 1, "new")
    # the retention job deletes a company's buyer details for a row with this date, so it must stay empty
    assert "deauthorized_at" not in old.keys() or not old["deauthorized_at"]
    newest = c.execute("SELECT shop_id FROM tiktok_shops WHERE org_id=? AND seller_name=? AND active=1 ORDER BY updated_at DESC", (appmod.DEFAULT_ORG, seller["name"])).fetchall()
    assert [x["shop_id"] for x in newest] == [seller["shop"]]
    c.execute("UPDATE tiktok_shops SET active=1 WHERE shop_id=?", (seller["open"],))
    assert appmod._tt_retire_standins(c) >= 1 and get(appmod.DEFAULT_ORG, seller["open"])["active"] == 0   # also cleans what is there today
    c.commit(); c.close()


def test_admin_sees_which_permissions_were_granted(appmod, client, admin, seller, monkeypatch):
    _connect(appmod, client, monkeypatch, seller, [ORDER], True)
    mine = lambda: [p for p in appmod._tt_permissions(list(_rows(appmod, seller).values()))][0]
    assert mine()["granted"] == ["Orders"] and any("Finance" in m for m in mine()["missing"])
    _connect(appmod, client, monkeypatch, seller, [ORDER, FIN], True)
    assert any("Finance" in g for g in mine()["granted"])
    assert any(p["shop"] == "Sample shop" for p in admin.get("/api/tiktok/status").get_json()["permissions"])
    assert b'id="perms"' in admin.get("/admin/tiktok").data
    with client.session_transaction() as s: s.update(role="cs", roles=["cs"], user="cs1")
    assert client.get("/api/tiktok/status").status_code in (302, 401, 403)
