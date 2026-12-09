"""Now queue, compact menu, global search, and the four retired screens."""
import re
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _login(client, appmod, user, role, name=None):
    with client.session_transaction() as s:
        s.update(user=user, role=role, roles=[role], org=appmod.DEFAULT_ORG,
                 name=name or user)
    client.set_cookie("csrf_token", "tok")
    client.csrf = {"X-CSRF-Token": "tok"}
    return client


def _ensure_user(appmod, username, role, name, org=None):
    with appmod.update_json(appmod.USERS_FILE) as users:
        users[username] = {
            "password": "x", "role": role, "name": name,
            "org": org or appmod.DEFAULT_ORG,
        }


def _z(text, name):
    m = re.search(r"%s:(\d+)" % re.escape(name), text)
    assert m, name
    return int(m.group(1))


def test_menu_stacks_above_sticky_bars_and_the_header():
    """Desktop dropdowns must paint above the sticky header and action bar.
    The link row must not clip them (overflow-x:auto also clips the Y axis)."""
    text = (ROOT / "templates.py").read_text(encoding="utf-8")
    content, sticky, header, dropdown = (
        _z(text, "--z-content"), _z(text, "--z-sticky"),
        _z(text, "--z-header"), _z(text, "--z-dropdown"))
    assert content < sticky < header < dropdown
    assert "z-index:var(--z-header)" in text
    assert "z-index:var(--z-sticky)" in text
    assert "z-index:var(--z-dropdown)" in text
    assert "z-index:var(--z-overlay)" in text
    links = re.search(r"\.nv-links\{[^}]+\}", text)
    assert links and "overflow-x:auto" not in links.group(0)
    assert "overflow:visible" in links.group(0)
    assert 'id="nvBackdrop"' in text
    assert "nv-floating" in text
    # The layer ignores clicks so the backdrop can close the menu. The menu
    # itself must accept them, or the link never receives the click.
    floating = re.search(r"\.nv-menu\.nv-floating,\.gsearch-panel\.nv-floating\{[^}]+\}", text)
    assert floating and "pointer-events:auto" in floating.group(0)
    # The active group is highlighted, not pre-opened. An open <details> on
    # load floats the menu and the backdrop covers the page that was just opened.
    assert ' " open" if on' not in text


def test_retired_screens_redirect_permanently(client):
    checks = {
        "/operations": "/now",
        "/dashboard": "/admin/videos",
        "/admin/picker-analytics": "/admin/packer-analytics",
        "/admin/match-live": "/admin/live",
    }
    for old, new in checks.items():
        r = client.get(old)
        assert r.status_code == 301, old
        loc = r.headers.get("Location") or ""
        assert loc.endswith(new), (old, loc)


def test_now_renders_for_each_role(client, appmod):
    _ensure_user(appmod, "mgr-now", "manager", "Mina Manager")
    pages = {
        "admin": ("admin", "admin", "Admin"),
        "manager": ("mgr-now", "manager", "Mina Manager"),
        "cs": ("cs1", "cs", "Customer Service"),
        "worker": ("worker1", "worker", "Worker 1"),
    }
    for role, (user, key, name) in pages.items():
        _login(client, appmod, user, key, name)
        r = client.get("/now")
        assert r.status_code == 200, role
        html = r.get_data(as_text=True)
        assert 'id="now"' in html, role
        assert "Waiting to pick" in html, role
        assert "Waiting to pack" in html, role
        # No end-of-shift gate is introduced for workers.
        assert "end of shift" not in html.lower()
        assert "End shift" not in html


def test_nav_visibility_follows_route_roles(client, appmod):
    _ensure_user(appmod, "mgr-nav", "manager", "Mina Manager")

    _login(client, appmod, "admin", "admin", "Admin")
    admin = client.get("/now").get_data(as_text=True)
    assert 'data-nav="v2"' in admin
    for label in ("Now", "Orders", "Products", "Returns", "Customer Service", "More"):
        assert label in admin
    assert "Pick &amp; Pack" in admin or "Pick & Pack" in admin
    assert admin.count('data-nav-item="') <= 7
    assert 'class="tabbar"' in admin
    for gone in ("/operations", "/dashboard", "/admin/match-live", "/admin/picker-analytics"):
        assert 'href="%s"' % gone not in admin

    _login(client, appmod, "mgr-nav", "manager", "Mina Manager")
    mgr = client.get("/now").get_data(as_text=True)
    assert 'data-nav="v2"' in mgr
    assert 'href="/admin/shipments"' in mgr
    assert 'href="/admin/inventory"' in mgr
    assert 'href="/admin/returns"' in mgr
    assert 'href="/admin/cs"' in mgr
    # req_role blocks these for a manager; the menu must not offer them.
    assert 'href="/admin/settings"' not in mgr
    assert 'href="/admin/profit"' not in mgr
    assert 'href="/admin/audit"' not in mgr
    # These pages 403 or crash for a manager (admin-only APIs). Don't offer them.
    for hidden in ("/users", "/users/badges", "/admin/permissions",
                   "/admin/equipment", "/admin/access", "/admin/api-keys"):
        assert 'href="%s"' % hidden not in mgr
    assert client.get("/users").status_code == 403
    assert mgr.count('data-nav-item="') <= 7

    _login(client, appmod, "cs1", "cs", "Customer Service")
    cs = client.get("/now").get_data(as_text=True)
    assert 'data-nav="classic"' in cs
    assert 'href="/admin/cs"' in cs
    assert 'href="/admin/returns"' in cs
    assert 'href="/admin/settings"' not in cs
    # Inventory's route is admin-only. The classic menu must not offer it to CS.
    assert 'href="/admin/inventory"' not in cs

    _login(client, appmod, "worker1", "worker", "Worker 1")
    worker = client.get("/now").get_data(as_text=True)
    assert 'data-nav="classic"' in worker
    assert 'href="/pick"' in worker
    assert 'href="/admin/returns"' in worker
    assert 'href="/admin/shipments"' not in worker
    assert 'href="/admin/cs"' not in worker
    # Floor screens stay focused: the pack shell is not this sidebar page.
    pack = client.get("/")
    assert pack.status_code == 200
    assert 'data-nav="v2"' not in pack.get_data(as_text=True)


def test_classic_menu_toggle_is_per_user(admin, appmod):
    r = admin.post("/api/me/menu", json={"classic": True}, headers=admin.csrf)
    assert r.status_code == 200 and r.get_json()["classic"] is True
    html = admin.get("/now").get_data(as_text=True)
    assert 'data-nav="classic"' in html
    r = admin.post("/api/me/menu", json={"classic": False}, headers=admin.csrf)
    assert r.get_json()["classic"] is False
    html = admin.get("/now").get_data(as_text=True)
    assert 'data-nav="v2"' in html
    # Leave the shared admin record on the default (new menu).
    with appmod.update_json(appmod.USERS_FILE) as users:
        users.get("admin", {}).pop("classic_menu", None)


def test_global_search_stays_inside_the_org(client, appmod):
    A = appmod
    org = "iso" + uuid.uuid4().hex[:8]
    c = A.pdb()
    c.execute(
        "INSERT INTO organizations(org_id,company_name,brand_mark,sub_status,plan) VALUES(?,?,?,?,?)",
        (org, "Isolated Co", "ISO", "active", "pro"))
    c.commit(); c.close()
    A.provision_org(org)
    _ensure_user(A, "iso-admin", "admin", "Iso Admin", org)
    db = A.sdb(org)
    db.execute(
        """INSERT INTO shipments(shipment_id,tracking_code,buyer_name,buyer_username,status,import_label)
           VALUES(?,?,?,?,?,?)""",
        ("SH-ISO", "TRK-ISOLATED-99", "Zelda Isolated", "zelda", "pending", "Iso Live"))
    db.execute(
        """INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity)
           VALUES(?,?,?,?,1)""",
        ("SH-ISO", "ORD-ISOLATED-99", "SKU-ISO", "Isolated Cream"))
    db.execute(
        "INSERT INTO products(sku,name,barcode,on_hand) VALUES(?,?,?,?)",
        ("SKU-ISO", "Isolated Cream", "999888777666", 2))
    db.execute(
        """INSERT INTO return_cases(tracking_in,customer_name,order_id,status)
           VALUES(?,?,?,?)""",
        ("RET-ISOLATED-99", "Zelda Isolated", "ORD-ISOLATED-99", "received"))
    db.commit(); db.close()

    _login(client, A, "admin", "admin", "Admin")
    mine = client.get("/api/search?q=Zelda+Isolated").get_json()
    blob = str(mine)
    assert "Zelda Isolated" not in blob
    assert "ORD-ISOLATED-99" not in blob
    assert "999888777666" not in blob

    with client.session_transaction() as s:
        s.update(user="iso-admin", role="admin", roles=["admin"], org=org, name="Iso Admin")
    theirs = client.get("/api/search?q=ORD-ISOLATED-99").get_json()
    types = [g["type"] for g in theirs["groups"]]
    assert "orders" in types
    assert "returns" in types
    prod = client.get("/api/search?q=999888777666").get_json()
    assert any(g["type"] == "products" for g in prod["groups"])

    _login(client, A, "worker1", "worker", "Worker 1")
    denied = client.get("/api/search?q=serum")
    assert denied.status_code == 401


def test_cs_search_does_not_link_to_inventory(client, appmod):
    """Customer service can search, but product hits open Inventory, which 403s for them."""
    db = appmod.sdb(appmod.DEFAULT_ORG)
    db.execute(
        "INSERT INTO products(sku,name,barcode,on_hand) VALUES(?,?,?,?)",
        ("SKU-CS-SEARCH", "Citrine Serum", "111222333444", 3))
    db.commit(); db.close()
    _login(client, appmod, "cs1", "cs", "Customer Service")
    res = client.get("/api/search?q=Citrine").get_json()
    urls = [it.get("url") for g in res.get("groups") or [] for it in g.get("items") or []]
    assert "/admin/inventory" not in urls


def test_inbound_does_not_call_admin_warp_settings_for_every_role():
    text = (ROOT / "templates.py").read_text(encoding="utf-8")
    assert "if(WADMIN)warpStatus();" in text
    assert "JSON.parse(t)" in text
