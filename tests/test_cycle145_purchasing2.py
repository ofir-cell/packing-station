"""cycle-145: Purchasing (POs) screen redesigned in the inventory catalog style (opt-in
/admin/purchasing2) with the shared table standard. Backend /api/po/list: paginated feed +
chip counts, search, filters, server sort, per-PO rollups. Live /admin/purchasing untouched.
"""
import uuid


def _po(sdb, supplier, status, lines):
    c = sdb()
    cur = c.execute("INSERT INTO purchase_orders(supplier,status,created_at) VALUES(?,?,datetime('now'))",
                    (supplier, status)); poid = cur.lastrowid
    for (sku, qo, qr, cost) in lines:
        c.execute("INSERT INTO po_items(po_id,sku,product_name,qty_ordered,qty_received,unit_cost) "
                  "VALUES(?,?,?,?,?,?)", (poid, sku, sku + " name", qo, qr, cost))
    c.commit(); c.close()
    return poid


def test_list_rollups_and_counts(admin, sdb):
    sup = "Acme-" + uuid.uuid4().hex[:6]
    poid = _po(sdb, sup, "open", [("A", 10, 0, 2.5), ("B", 4, 4, 5.0)])
    r = admin.get("/api/po/list?q=" + sup).get_json()
    row = [x for x in r["items"] if x["id"] == poid][0]
    assert row["lines"] == 2 and row["units"] == 14 and row["recv_units"] == 4
    assert row["value"] == 45.0          # admin sees value
    assert r["counts"]["open"] >= 1


def test_filter_and_sort(admin, sdb):
    tag = uuid.uuid4().hex[:6]
    a = _po(sdb, "AAA-" + tag, "received", [("x", 1, 1, 1.0)])
    z = _po(sdb, "ZZZ-" + tag, "open", [("y", 1, 0, 1.0)])
    recv = {x["id"] for x in admin.get("/api/po/list?q=-" + tag + "&filter=received&per=100").get_json()["items"]}
    assert a in recv and z not in recv
    asc = [x["id"] for x in admin.get("/api/po/list?q=-" + tag + "&sort=supplier&dir=asc&per=100").get_json()["items"]]
    assert asc.index(a) < asc.index(z)


def test_list_requires_role(appmod):
    c = appmod.app.test_client()
    r = c.get("/api/po/list")
    assert r.status_code in (301, 302, 303, 401, 403)


def test_page_renders_and_opt_in(client, admin):
    html = client.get("/admin/purchasing2").data.decode()
    assert client.get("/admin/purchasing2").status_code == 200
    assert "Purchasing" in html
    assert "/api/po/list" in html and 'data-sort="status"' in html
    assert "applySortUI" in html and 'class="sidebar"' in html
    assert client.get("/admin/purchasing").status_code == 200   # live screen untouched
