"""cycle-144: Returns screen redesigned in the inventory catalog style (opt-in /admin/returns2),
with the shared table standard. Backend /api/returns/list: paginated feed + chip counts, search,
filters, server-side sort. Live /admin/returns untouched.
"""
import uuid


def _seed(sdb, order_id, name, status, platform="tiktok", refund=0.0):
    c = sdb()
    c.execute("INSERT INTO return_cases(order_id,customer_name,customer_username,platform,status,"
              "refund_amount,return_type,created_at,updated_at) VALUES(?,?,?,?,?,?,?,datetime('now'),datetime('now'))",
              (order_id, name, name.lower().replace(" ", ""), platform, status, refund, "return"))
    c.commit(); c.close()


def test_list_counts_and_filter(admin, sdb):
    tag = uuid.uuid4().hex[:6]
    _seed(sdb, "O1-" + tag, "Maria", "received", refund=10.0)
    _seed(sdb, "O2-" + tag, "Dana", "restocked")
    _seed(sdb, "O3-" + tag, "Alex", "closed")
    r = admin.get("/api/returns/list?q=-" + tag).get_json()
    assert r["ok"] and r["counts"]["all"] >= 3
    assert r["counts"]["received"] >= 1 and r["counts"]["restocked"] >= 1 and r["counts"]["closed"] >= 1
    got = admin.get("/api/returns/list?q=-" + tag + "&filter=received").get_json()
    assert all(x["status"] == "received" for x in got["items"])


def test_sort_by_refund(admin, sdb):
    tag = uuid.uuid4().hex[:6]
    _seed(sdb, "LOW-" + tag, "Low", "received", refund=1.0)
    _seed(sdb, "HIGH-" + tag, "High", "received", refund=500.0)
    desc = [x["order_id"] for x in admin.get("/api/returns/list?q=-" + tag + "&sort=refund&dir=desc&per=100").get_json()["items"]]
    assert desc.index("HIGH-" + tag) < desc.index("LOW-" + tag)


def test_list_requires_auth(appmod):
    c = appmod.app.test_client()
    r = c.get("/api/returns/list")
    assert r.status_code in (301, 302, 303, 401, 403)


def test_page_renders_and_opt_in(client, admin):
    html = client.get("/admin/returns2").data.decode()
    assert client.get("/admin/returns2").status_code == 200
    assert "Returns" in html
    assert "/api/returns/list" in html and 'data-sort="status"' in html
    assert "applySortUI" in html and 'class="sidebar"' in html
    assert client.get("/admin/returns").status_code == 200   # live screen untouched
