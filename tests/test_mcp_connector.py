"""Claude connector, the way in: who can connect, what a token opens, and what stays shut."""
import base64
import hashlib
import importlib.util
import json
import os
import re
import sqlite3
import sys
import uuid
from urllib.parse import parse_qs, urlparse

import pytest

CB = "https://claude.ai/api/mcp/auth_callback"
VERIFIER = "v" * 50
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")
BASE = "http://localhost"


@pytest.fixture
def on(appmod, monkeypatch):
    monkeypatch.setenv("MCP_ORGS", appmod.DEFAULT_ORG + ",other-co")
    monkeypatch.setenv("MCP_PUBLIC_URL", BASE)
    monkeypatch.setattr(appmod, "_rate_ok", appmod._rate_ok)
    return appmod


def _admin(appmod, org=None, role="admin", twofa=True, **extra):
    """A signed-in browser for a real account."""
    u = "mcp-" + uuid.uuid4().hex[:8]
    with appmod.update_json(appmod.USERS_FILE) as users:
        users[u] = dict({"password": "h1", "role": role, "name": u, "org": org or appmod.DEFAULT_ORG,
                         "twofa_enabled": twofa, "twofa_secret": "S"}, **extra)
    c = appmod.app.test_client()
    with c.session_transaction() as s:
        s.update(user=u, role=role, roles=[role], name=u, org=org or appmod.DEFAULT_ORG)
    c.set_cookie("csrf_token", "tok")
    c.uname = u
    return c


def _params(client, org, **over):
    cid = client.post("/oauth/mcp/register", json={"redirect_uris": [CB], "client_name": "Claude"}).get_json()["client_id"]
    p = {"client_id": cid, "redirect_uri": CB, "response_type": "code", "code_challenge": CHALLENGE,
         "code_challenge_method": "S256", "resource": BASE + "/mcp/" + org, "state": "st"}
    p.update(over)
    return p


def _approve(browser, p):
    r = browser.post("/oauth/mcp/authorize", data=dict(p, _csrf="tok", decision="allow"))
    assert r.status_code == 302, r.get_data(as_text=True)
    q = parse_qs(urlparse(r.headers["Location"]).query)
    assert r.headers["Location"].startswith(CB + "?") and q["state"] == ["st"] and q["iss"] == [BASE]
    return q["code"][0]


def _exchange(client, p, code, **over):
    return client.post("/oauth/mcp/token", data=dict({"grant_type": "authorization_code", "code": code, "redirect_uri": CB,
                                                     "client_id": p["client_id"], "code_verifier": VERIFIER}, **over))


def _connect(appmod, org=None, **k):
    org = org or appmod.DEFAULT_ORG
    b = _admin(appmod, org, **k)
    anon = appmod.app.test_client()
    p = _params(anon, org)
    t = _exchange(anon, p, _approve(b, p)).get_json()
    return b, anon, p, t


def _rpc(client, org, token, method, params=None, **headers):
    h = {"Authorization": "Bearer " + token} if token else {}
    h.update({k.replace("_", "-"): v for k, v in headers.items()})
    return client.post("/mcp/" + org, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}, headers=h)


# ── off by default ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("path", ["/mcp/5sec", "/.well-known/oauth-authorization-server", "/oauth/mcp/authorize",
                                  "/.well-known/oauth-protected-resource/mcp/5sec", "/admin/claude-connector"])
def test_everything_is_404_until_switched_on(client, monkeypatch, path):
    monkeypatch.delenv("MCP_ORGS", raising=False)
    assert client.get(path).status_code == 404


def test_only_on_its_own_address(on, client, monkeypatch):
    monkeypatch.setenv("MCP_PUBLIC_URL", "https://www.example.test")
    assert client.get("/.well-known/oauth-authorization-server").status_code == 404


# ── signing in ─────────────────────────────────────────────────────────────────
def test_discovery_matches_what_claude_needs(on, client):
    org = on.DEFAULT_ORG
    r = _rpc(client, org, None, "initialize")
    assert r.status_code == 401
    meta = re.search(r'resource_metadata="([^"]+)"', r.headers["WWW-Authenticate"]).group(1)
    pr = client.get(urlparse(meta).path).get_json()
    assert pr["resource"] == BASE + "/mcp/" + org and pr["authorization_servers"] == [BASE]
    a = client.get("/.well-known/oauth-authorization-server").get_json()
    assert a["issuer"] == BASE and a["code_challenge_methods_supported"] == ["S256"]
    assert "none" in a["token_endpoint_auth_methods_supported"] and a["registration_endpoint"]


def test_registration_accepts_only_claudes_callback(on, client):
    for uris in ([], ["https://evil.test/cb"], [CB, "https://evil.test/cb"], [CB + "/x"], CB, None):
        assert client.post("/oauth/mcp/register", json={"redirect_uris": uris}).status_code == 400
    r = client.post("/oauth/mcp/register", json={"redirect_uris": [CB], "client_name": "<b>Claude</b>"})
    assert r.status_code == 201 and "<" not in r.get_json()["client_name"]


def test_connect_and_ask(on):
    b, anon, p, t = _connect(on)
    assert t["token_type"] == "Bearer" and t["expires_in"] == 3600
    org = on.DEFAULT_ORG
    init = _rpc(anon, org, t["access_token"], "initialize", {"protocolVersion": "2025-06-18"}).get_json()["result"]
    assert init["protocolVersion"] == "2025-06-18" and "tools" in init["capabilities"]
    r = anon.post("/mcp/" + org, json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                  headers={"Authorization": "Bearer " + t["access_token"]})
    assert r.status_code == 202 and not r.data
    tools = _rpc(anon, org, t["access_token"], "tools/list").get_json()["result"]["tools"]
    assert len(tools) == 15 and all(x["annotations"]["readOnlyHint"] for x in tools)
    label = "MCP live " + uuid.uuid4().hex[:6]
    c = on.sdb(org)
    sid = "mcp-" + uuid.uuid4().hex[:8]
    c.execute("INSERT INTO shipments(shipment_id,status,platform,import_label,buyer_name,address_full,show_date) "
              "VALUES(?,'pending','tiktok',?,'Zelda Buyerson','12 Secret Lane',date('now'))", (sid, label))
    c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,revenue,created_time) "
              "VALUES(?,?, '1','Lip',1,12.5,datetime('now'))", (sid, "O" + sid))
    c.commit(); c.close()
    # every tool runs against the app's real tables, and none shows the buyer
    for tool, args in (("get_overview", {}), ("list_lives", {}), ("get_live", {"live": label}), ("get_daily_results", {}),
                       ("list_orders_to_ship", {}), ("find_order", {"code": sid}), ("get_tiktok_activity", {}),
                       # the stock questions, rows and totals, against the real tables
                       ("get_inventory_summary", {}), ("list_inventory_products", {}), ("list_stock_moves", {}),
                       ("list_stock_moves", {"group_by": "live"}), ("list_supplier_invoices", {}), ("list_picks", {}),
                       ("list_picks", {"group_by": "live"}), ("list_scanned_products", {}), ("list_scanned_products", {"group_by": "product"}),
                       ("list_packed_lines", {}), ("list_packed_lines", {"group_by": "product"}), ("list_inventory_changes", {})):
        res = _rpc(anon, org, t["access_token"], "tools/call", {"name": tool, "arguments": args}).get_json()["result"]
        assert res["isError"] is False, (tool, res)
        assert "Zelda" not in res["content"][0]["text"] and "Secret Lane" not in res["content"][0]["text"], tool
    live = json.loads(_rpc(anon, org, t["access_token"], "tools/call",
                           {"name": "get_live", "arguments": {"live": label}}).get_json()["result"]["content"][0]["text"])
    assert live["sales"] == 12.5 and live["orders"] == 1
    bad = _rpc(anon, org, t["access_token"], "tools/call", {"name": "get_live", "arguments": {}}).get_json()["result"]
    assert bad["isError"] is True
    assert _rpc(anon, org, t["access_token"], "tools/call", {"name": "nope"}).get_json()["error"]["code"] == -32602
    assert _rpc(anon, org, t["access_token"], "resources/list").get_json()["error"]["code"] == -32601


def test_approval_needs_this_workspaces_admin_with_2fa(on):
    org = on.DEFAULT_ORG
    anon = on.app.test_client()
    p = _params(anon, org)
    r = anon.get("/oauth/mcp/authorize", query_string=p)
    assert r.status_code == 200 and "Sign in first" in r.get_data(as_text=True)
    for b in (_admin(on, role="cs"), _admin(on, role="manager"), _admin(on, twofa=False), _admin(on, "other-co")):
        for r in (b.get("/oauth/mcp/authorize", query_string=p),
                  b.post("/oauth/mcp/authorize", data=dict(p, _csrf="tok", decision="allow"))):
            # refused here, or held earlier by the app's own gates (set up 2FA, billing); never sent on to Claude
            assert r.status_code == 403 or r.headers["Location"] in ("/me?setup2fa=1", "/billing")
    b = _admin(on)
    page = b.get("/oauth/mcp/authorize", query_string=dict(p, state='"><script>x</script>')).get_data(as_text=True)
    assert "claude.ai" in page and "<script>x</script>" not in page
    assert b.post("/oauth/mcp/authorize", data=dict(p, decision="allow")).status_code == 403          # no CSRF token
    r = b.post("/oauth/mcp/authorize", data=dict(p, _csrf="tok", decision="deny"))
    assert "error=access_denied" in r.headers["Location"]


def test_a_bad_request_is_never_sent_to_a_strange_address(on):
    org = on.DEFAULT_ORG
    b = _admin(on)
    p = _params(b, org)
    for over in ({"redirect_uri": "https://evil.test/cb"}, {"client_id": "mcpc_e30." + "A" * 43}, {"client_id": ""}):
        r = b.post("/oauth/mcp/authorize", data=dict(p, _csrf="tok", decision="allow", **over))
        assert r.status_code == 400 and "Location" not in r.headers
    for over in ({"code_challenge_method": "plain"}, {"code_challenge": ""}, {"resource": BASE + "/mcp/unknown"}, {"response_type": "token"}):
        r = b.post("/oauth/mcp/authorize", data=dict(p, _csrf="tok", decision="allow", **over))
        assert r.status_code == 302 and r.headers["Location"].startswith(CB) and "error=" in r.headers["Location"]


def test_a_code_works_once_with_its_verifier(on):
    b = _admin(on); anon = on.app.test_client()
    p = _params(anon, on.DEFAULT_ORG)
    code = _approve(b, p)
    assert _exchange(anon, p, code, code_verifier="w" * 50).get_json()["error"] == "invalid_grant"
    assert _exchange(anon, p, code, client_id=_params(anon, on.DEFAULT_ORG)["client_id"]).status_code == 400
    t = _exchange(anon, p, code).get_json()
    assert _rpc(anon, on.DEFAULT_ORG, t["access_token"], "ping").status_code == 200
    assert _exchange(anon, p, code).get_json()["error"] == "invalid_grant"                  # replay...
    assert _rpc(anon, on.DEFAULT_ORG, t["access_token"], "ping").status_code == 401         # ...kills what it gave


def test_refresh_rotates_and_a_stolen_one_ends_the_connection(on, monkeypatch):
    _, anon, p, t = _connect(on)
    def refresh(tok):
        return anon.post("/oauth/mcp/token", data={"grant_type": "refresh_token", "refresh_token": tok, "client_id": p["client_id"]})
    t2 = refresh(t["refresh_token"]).get_json()
    assert t2["refresh_token"] != t["refresh_token"]
    assert refresh(t["refresh_token"]).status_code == 200                                   # a lost answer, retried
    c = on.pdb(); c.execute("UPDATE mcp_secrets SET used_at=used_at-600 WHERE used_at>0"); c.commit(); c.close()
    assert refresh(t["refresh_token"]).get_json()["error"] == "invalid_grant"
    assert refresh(t2["refresh_token"]).status_code == 400
    assert _rpc(anon, on.DEFAULT_ORG, t2["access_token"], "ping").status_code == 401


# ── what a token opens ─────────────────────────────────────────────────────────
def test_a_token_opens_one_company_only(on):
    _, anon, p, t = _connect(on)
    for other in ("other-co", "unknown", "..", "__platform__"):
        assert _rpc(anon, other, t["access_token"], "tools/list").status_code in (401, 404)
    assert _rpc(anon, on.DEFAULT_ORG, t["refresh_token"], "ping").status_code == 401


def test_a_browser_session_does_not_open_it(on, admin):
    assert admin.post("/mcp/" + on.DEFAULT_ORG, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code == 401


@pytest.mark.parametrize("change", [{"role": "worker"}, {"password": "h2"}, {"twofa_enabled": False}, {"org": "other-co"}, None])
def test_the_connection_ends_with_the_person(on, change):
    b, anon, p, t = _connect(on)
    with on.update_json(on.USERS_FILE) as users:
        if change is None: del users[b.uname]
        else: users[b.uname].update(change)
    assert _rpc(anon, on.DEFAULT_ORG, t["access_token"], "ping").status_code == 401
    assert anon.post("/oauth/mcp/token", data={"grant_type": "refresh_token", "refresh_token": t["refresh_token"],
                                               "client_id": p["client_id"]}).status_code == 400


def test_switching_a_company_off_cuts_it(on, monkeypatch):
    _, anon, p, t = _connect(on)
    monkeypatch.setenv("MCP_ORGS", "other-co")
    assert _rpc(anon, on.DEFAULT_ORG, t["access_token"], "ping").status_code == 401


def test_admin_can_see_and_disconnect(on):
    b, anon, p, t = _connect(on)
    page = b.get("/admin/claude-connector").get_data(as_text=True)
    gid = re.search(r"name=id value=(\d+)", page).group(1)
    other = _admin(on, "other-co")
    other.post("/admin/claude-connector", data={"_csrf": "tok", "id": gid})
    assert _rpc(anon, on.DEFAULT_ORG, t["access_token"], "ping").status_code == 200          # not theirs to cut
    assert b.post("/admin/claude-connector", data={"id": gid}).status_code == 403
    assert b.post("/admin/claude-connector", data={"_csrf": "tok", "id": gid}).status_code == 302
    assert _rpc(anon, on.DEFAULT_ORG, t["access_token"], "ping").status_code == 401
    assert _admin(on, role="cs").get("/admin/claude-connector").status_code == 302


def test_nothing_usable_is_stored(on):
    _, anon, p, t = _connect(on)
    c = on.pdb()
    rows = json.dumps([list(r) for tb in ("mcp_grants", "mcp_secrets") for r in c.execute("SELECT * FROM " + tb)])
    c.close()
    assert t["access_token"] not in rows and t["refresh_token"] not in rows and t["access_token"][5:] not in rows


# ── the endpoint itself ────────────────────────────────────────────────────────
def test_transport_rules(on):
    _, anon, p, t = _connect(on)
    org, h = on.DEFAULT_ORG, {"Authorization": "Bearer " + t["access_token"]}
    assert anon.get("/mcp/" + org, headers=h).status_code == 405
    assert _rpc(anon, org, t["access_token"], "ping", Origin="https://evil.test").status_code == 403
    r = _rpc(anon, org, t["access_token"], "initialize", MCP_Protocol_Version="2099-01-01")
    assert r.status_code == 400 and not r.data
    for body in ("[]", "nope", '{"id":1}'):
        assert anon.post("/mcp/" + org, data=body, content_type="application/json", headers=h).status_code == 400


def test_errors_do_not_leak(on, monkeypatch, capsys):
    from mcp_connector import core
    def boom(*a, **k): raise sqlite3.OperationalError("no such column: secret_thing /data/x.db")
    monkeypatch.setattr(core, "call_tool", boom)
    _, anon, p, t = _connect(on)
    res = _rpc(anon, on.DEFAULT_ORG, t["access_token"], "tools/call", {"name": "get_overview"}).get_json()["result"]
    assert res["isError"] and "secret_thing" not in res["content"][0]["text"]
    assert "secret_thing" in capsys.readouterr().out


def test_other_post_routes_still_need_csrf(on):
    b = _admin(on)
    assert b.post("/api/tiktok/pause", json={}).status_code == 403
    assert b.post("/oauth/mcp/authorize", data={}).status_code == 403


# ── the optional Shopify store ───────────────────────────────────────────────────
def test_shopify_tools_show_only_in_the_workspace_they_were_set_for(on, monkeypatch):
    org = on.DEFAULT_ORG
    c = on.pdb()
    c.execute("INSERT OR IGNORE INTO organizations(org_id,company_name,sub_status) VALUES('other-co','Other Co','active')")
    c.commit(); c.close()
    _, anon, p, t = _connect(on)
    _, anon2, _, t2 = _connect(on, "other-co")
    names = lambda c, o, tok: {x["name"] for x in _rpc(c, o, tok, "tools/list").get_json()["result"]["tools"]}
    assert not any("shopify" in n for n in names(anon, org, t["access_token"]))
    assert "error" in _rpc(anon, org, t["access_token"], "tools/call", {"name": "get_shopify_sales"}).get_json()
    for k, v in (("ORG", org), ("STORE", "demo-store"), ("CLIENT_ID", "cid"), ("CLIENT_SECRET", "s3cret")):
        monkeypatch.setenv("MCP_SHOPIFY_" + k, v)
    assert "get_shopify_sales" in names(anon, org, t["access_token"])
    assert not any("shopify" in n for n in names(anon2, "other-co", t2["access_token"]))
    assert "error" in _rpc(anon2, "other-co", t2["access_token"], "tools/call", {"name": "get_shopify_sales"}).get_json()
    monkeypatch.setattr(sys.modules["mcp_connector.shopify"], "_send", lambda *a: (400, {"error": "app_not_installed"}))
    res = _rpc(anon, org, t["access_token"], "tools/call", {"name": "get_shopify_sales", "arguments": {}}).get_json()["result"]
    assert res["isError"] and "not installed" in res["content"][0]["text"]
    assert "Shopify" in _admin(on).get("/oauth/mcp/authorize", query_string=p).get_data(as_text=True)


# ── stock: what the app itself wrote ─────────────────────────────────────────────
def test_stock_answers_follow_what_the_app_recorded(on, admin):
    org = on.DEFAULT_ORG
    from mcp_connector import inventory
    for name in ("", None, "Lip", "Lip part 3", "Mask Part12", "PART  7 x"):
        assert inventory.part_num(name) == on._part_num(name)
    tag = uuid.uuid4().hex[:8]
    label, code = "Stock live " + tag, str(10 ** 11 + int(tag, 16) % 10 ** 11)
    r = admin.post("/api/products/import-pdf/confirm", headers=admin.csrf, json={"mode": "add", "items": [
        {"name": "Cream " + tag, "barcode": code, "qty": 5, "unit_cost": 3}]}).get_json()
    assert r["ok"] and r["units"] == 5
    c = on.sdb(org)
    c.execute("INSERT INTO shipments(shipment_id,status,platform,import_label) VALUES(?,'pending','tiktok',?)", ("st-" + tag, label))
    ids = [c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity) VALUES(?,?,?,?,1)",
                     ("st-" + tag, "O" + tag, str(n), "Item")).lastrowid for n in (1, 2)]
    c.commit(); c.close()
    assert admin.post("/api/pick/item/%d/scan" % ids[0], headers=admin.csrf, json={"code": code}).get_json()["ok"]
    assert admin.post("/api/pick/item/%d/skip" % ids[1], headers=admin.csrf, json={}).get_json()["ok"]
    _, anon, _, t = _connect(on)

    def ask(tool, **args):
        res = _rpc(anon, org, t["access_token"], "tools/call", {"name": tool, "arguments": args}).get_json()["result"]
        assert res["isError"] is False, res
        out = json.loads(res["content"][0]["text"])
        return out, [dict(zip(out["columns"], x)) for x in out.get("rows", [])]
    _, p = ask("list_inventory_products", search=code)
    assert [(x["units"], x["avg_cost"], x["came_in"], x["went_out"], x["stickers_scanned"]) for x in p] == [(4, 3.0, 5, 1, 1)]
    _, m = ask("list_stock_moves", product=code)
    assert [(x["reason"], x["units"], x["live"]) for x in m] == [("sold_at_pick", -1, label), ("supplier_invoice", 5, None)]
    _, inv = ask("list_supplier_invoices")
    assert any(x["state"] == "in_stock" and x["units"] >= 5 for x in inv)
    _, k = ask("list_picks", live=label)
    assert [x["kind"] for x in k] == ["no_barcode_skip", "scanned"]
    _, s = ask("list_scanned_products", live=label)
    assert [(x["kind"], x["sku"]) for x in s] == [("scanned", p[0]["sku"])]
    c = on.sdb(org); c.execute("UPDATE shipments SET status='packed', packed_at=datetime('now') WHERE shipment_id=?", ("st-" + tag,)); c.commit(); c.close()
    packed, _ = ask("list_packed_lines", live=label)
    assert packed["totals"]["taken_off"]["units"] == 1 and packed["totals"]["no_product"]["units"] == 1


def test_only_two_questions_run_at_once(on):
    import mcp_connector as m
    _, anon, _, t = _connect(on)
    held = [m._slot(), m._slot()]
    try:
        assert all(held) and m._slot() is None
        res = _rpc(anon, on.DEFAULT_ORG, t["access_token"], "tools/call", {"name": "get_overview"}).get_json()["result"]
        assert res["isError"] and "already running" in res["content"][0]["text"]
    finally:
        for f in held:
            f.close()
    res = _rpc(anon, on.DEFAULT_ORG, t["access_token"], "tools/call", {"name": "get_overview"}).get_json()["result"]
    assert not res["isError"]
