"""cycle-138: Customers screen redesigned in the inventory "Focused Catalog" style.
Backend: /api/customers/list gives paginated per-buyer rollups + chip counts, search and filters.
The live /customers screen is untouched; /customers2 is the new opt-in route.
"""
import uuid


def _seed(sdb, username, name, shipments, items_each=1, revenue_each=10.0, flag=None, show="2026-12-01"):
    c = sdb()
    for k in range(shipments):
        sid = "SH" + uuid.uuid4().hex[:10]
        c.execute("INSERT INTO shipments(shipment_id,buyer_username,buyer_name,total_items,show_date) VALUES(?,?,?,?,?)",
                  (sid, username, name, items_each, show))
        c.execute("INSERT INTO shipment_items(shipment_id,product_name,quantity,revenue) VALUES(?,?,?,?)",
                  (sid, "Item", items_each, revenue_each))
    if flag:
        c.execute("INSERT INTO customer_flags(username,flag,tags,updated_by,updated_at) "
                  "VALUES(?,?,?,?,datetime('now')) ON CONFLICT(username) DO UPDATE SET flag=excluded.flag",
                  (username, flag, "[]", "t"))
    c.commit(); c.close()


def test_list_rollups_and_counts(admin, sdb):
    u = "cust_" + uuid.uuid4().hex[:6]
    _seed(sdb, u, "Jane Buyer", shipments=3, items_each=2, revenue_each=5.0, flag="vip")
    r = admin.get("/api/customers/list?q=" + u).get_json()
    assert r["ok"]
    row = [x for x in r["items"] if x["username"] == u][0]
    assert row["shipments"] == 3
    assert row["total_items"] == 6
    assert row["revenue"] == 15.0        # 3 shipment-item rows × $5 revenue each
    assert row["flag"] == "vip"
    assert r["counts"]["vip"] >= 1


def test_filter_repeat_and_blocked(admin, sdb):
    rep = "rep_" + uuid.uuid4().hex[:6]
    once = "once_" + uuid.uuid4().hex[:6]
    blk = "blk_" + uuid.uuid4().hex[:6]
    _seed(sdb, rep, "Repeat", shipments=2)
    _seed(sdb, once, "Once", shipments=1)
    _seed(sdb, blk, "Blocked", shipments=1, flag="blocked")
    rep_rows = {x["username"] for x in admin.get("/api/customers/list?filter=repeat&per=100").get_json()["items"]}
    assert rep in rep_rows and once not in rep_rows
    blk_rows = {x["username"] for x in admin.get("/api/customers/list?filter=blocked&per=100").get_json()["items"]}
    assert blk in blk_rows and rep not in blk_rows


def test_pagination(admin, sdb):
    r = admin.get("/api/customers/list?per=10&page=1").get_json()
    assert r["ok"] and r["per"] == 10 and r["page"] == 1 and "pages" in r


def test_list_requires_auth(appmod):
    c = appmod.app.test_client()
    r = c.get("/api/customers/list")
    assert r.status_code == 401


def test_sort_by_column(admin, sdb):
    tag = uuid.uuid4().hex[:5]
    a = "aaa_" + tag; z = "zzz_" + tag
    _seed(sdb, a, "Aaron First", shipments=1, revenue_each=100.0)
    _seed(sdb, z, "Zoe Last", shipments=9, revenue_each=1.0)
    # name ascending -> Aaron before Zoe
    names = [x["username"] for x in admin.get("/api/customers/list?sort=name&dir=asc&per=100").get_json()["items"]]
    assert names.index(a) < names.index(z)
    # shipments descending -> Zoe (9) before Aaron (1)
    ships = [x["username"] for x in admin.get("/api/customers/list?sort=shipments&dir=desc&per=100").get_json()["items"]]
    assert ships.index(z) < ships.index(a)
    # revenue ascending -> Zoe ($9) before Aaron ($100)
    rev = [x["username"] for x in admin.get("/api/customers/list?sort=revenue&dir=asc&per=100").get_json()["items"]]
    assert rev.index(z) < rev.index(a)


def test_sort_headers_present(client, admin):
    html = client.get("/customers2").data.decode()
    assert 'data-sort="name"' in html and 'data-sort="revenue"' in html
    assert "applySortUI" in html


def test_page_renders_and_opt_in(client, admin):
    html = client.get("/customers2").data.decode()
    assert client.get("/customers2").status_code == 200
    assert "Customers" in html
    assert "/api/customers/list" in html
    assert "/api/customers/" in html           # profile + notes + flag wiring
    assert 'class="sidebar"' in html           # navbar rendered
    # the live screen still exists untouched
    assert client.get("/customers").status_code == 200
