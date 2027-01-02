"""cycle-142: Shipments screen redesigned in the inventory catalog style (opt-in /admin/shipments2),
with the shared table standard (sortable headers, dividers, sticky header). Backend:
/api/shipments/list gives paginated feed + chip counts, search, filters, server-side sort.
"""
import uuid


def _seed(sdb, username, name, status, items=2, show="2026-12-01", platform="tiktok", delivery=None):
    sid = "SH" + uuid.uuid4().hex[:10]
    c = sdb()
    c.execute("INSERT INTO shipments(shipment_id,tracking_code,buyer_username,buyer_name,total_items,"
              "status,show_date,imported_at,platform,delivery_status) VALUES(?,?,?,?,?,?,?,?,?,?)",
              (sid, "TRK" + uuid.uuid4().hex[:8], username, name, items, status, show,
               show + "T00:00:00", platform, delivery))
    c.commit(); c.close()
    return sid


def test_list_counts_and_filter(admin, sdb):
    u = "ship_" + uuid.uuid4().hex[:6]
    _seed(sdb, u, "Buyer One", "pending")
    _seed(sdb, u, "Buyer One", "packed")
    _seed(sdb, u, "Buyer One", "shipped")
    r = admin.get("/api/shipments/list?q=" + u).get_json()
    assert r["ok"] and r["counts"]["all"] >= 3
    assert r["counts"]["pending"] >= 1 and r["counts"]["packed"] >= 1 and r["counts"]["shipped"] >= 1
    packed = admin.get("/api/shipments/list?q=" + u + "&filter=packed").get_json()
    assert all(x["status"] == "packed" for x in packed["items"])


def test_sort_by_items(admin, sdb):
    u = "srt_" + uuid.uuid4().hex[:6]
    few = _seed(sdb, u, "Few", "pending", items=1)
    many = _seed(sdb, u, "Many", "pending", items=99)
    desc = [x["shipment_id"] for x in admin.get("/api/shipments/list?q=" + u + "&sort=items&dir=desc&per=100").get_json()["items"]]
    assert desc.index(many) < desc.index(few)
    asc = [x["shipment_id"] for x in admin.get("/api/shipments/list?q=" + u + "&sort=items&dir=asc&per=100").get_json()["items"]]
    assert asc.index(few) < asc.index(many)


def test_search_by_tracking(admin, sdb):
    u = "trk_" + uuid.uuid4().hex[:6]
    sid = _seed(sdb, u, "Track Me", "pending")
    c = sdb(); trk = c.execute("SELECT tracking_code FROM shipments WHERE shipment_id=?", (sid,)).fetchone()["tracking_code"]; c.close()
    r = admin.get("/api/shipments/list?q=" + trk).get_json()
    assert any(x["shipment_id"] == sid for x in r["items"])


def test_filter_by_show(admin, sdb):
    label = "SHOW-" + uuid.uuid4().hex[:6]
    other = "SHOW-" + uuid.uuid4().hex[:6]
    sid = "SH" + uuid.uuid4().hex[:10]
    c = sdb()
    c.execute("INSERT INTO shipments(shipment_id,buyer_username,buyer_name,total_items,status,import_label,imported_at) "
              "VALUES(?,?,?,?,?,?,datetime('now'))", (sid, "u1", "B", 2, "pending", label))
    c.execute("INSERT INTO shipments(shipment_id,buyer_username,buyer_name,total_items,status,import_label,imported_at) "
              "VALUES(?,?,?,?,?,?,datetime('now'))", ("SH" + uuid.uuid4().hex[:10], "u2", "B2", 1, "pending", other))
    c.commit(); c.close()
    r = admin.get("/api/shipments/list?show=" + label + "&per=100").get_json()
    ids = [x["shipment_id"] for x in r["items"]]
    assert sid in ids and r["matched"] == 1          # only the one shipment in this show
    # a different show's shipment must not leak in
    other_ids = [x["shipment_id"] for x in admin.get("/api/shipments/list?show=" + other + "&per=100").get_json()["items"]]
    assert sid not in other_ids
    # the shows list exposes the label
    shows = admin.get("/api/shipments/shows").get_json()
    assert shows["ok"] and any(s["label"] == label for s in shows["shows"])


def test_list_requires_role(appmod):
    c = appmod.app.test_client()
    r = c.get("/api/shipments/list")
    assert r.status_code in (301, 302, 303, 401, 403)


def test_page_renders_and_opt_in(client, admin):
    html = client.get("/admin/shipments2").data.decode()
    assert client.get("/admin/shipments2").status_code == 200
    assert "Shipments" in html
    assert "/api/shipments/list" in html and 'data-sort="status"' in html
    assert "applySortUI" in html and 'class="sidebar"' in html
    assert client.get("/admin/shipments").status_code == 200   # live screen untouched
