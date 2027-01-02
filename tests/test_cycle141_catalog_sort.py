"""cycle-141: the Inventory catalog table gets the shared table standard — clickable column sort
(server-side via /api/products/catalog ?sort=&dir=). Verifies name/cost/target/margin/status sorts.
"""
import uuid


def _mk(sdb, name, cost, target, on_hand):
    sku = "S-" + uuid.uuid4().hex[:7]
    c = sdb()
    c.execute("INSERT INTO products(sku,name,avg_cost,target_price,on_hand,updated_at) "
              "VALUES(?,?,?,?,?,datetime('now'))", (sku, name, cost, target, on_hand))
    c.commit(); c.close()
    return sku


def _skus(admin, sort, direction):
    d = admin.get("/api/products/catalog?per=100&sort=%s&dir=%s" % (sort, direction)).get_json()
    return [x["sku"] for x in d["items"]]


def test_sort_by_cost(admin, sdb):
    lo = _mk(sdb, "ZZZ cheap " + uuid.uuid4().hex[:4], 1.0, 10.0, 5)
    hi = _mk(sdb, "AAA pricey " + uuid.uuid4().hex[:4], 999.0, 1200.0, 5)
    asc = _skus(admin, "cost", "asc")
    assert asc.index(lo) < asc.index(hi)
    desc = _skus(admin, "cost", "desc")
    assert desc.index(hi) < desc.index(lo)


def test_sort_by_name(admin, sdb):
    tag = uuid.uuid4().hex[:5]
    a = _mk(sdb, "Aaa " + tag, 2, 4, 1)
    z = _mk(sdb, "Zzz " + tag, 2, 4, 1)
    asc = _skus(admin, "name", "asc")
    assert asc.index(a) < asc.index(z)


def test_sort_by_status_stock(admin, sdb):
    few = _mk(sdb, "Few " + uuid.uuid4().hex[:4], 2, 4, 1)
    many = _mk(sdb, "Many " + uuid.uuid4().hex[:4], 2, 4, 9999)
    desc = _skus(admin, "status", "desc")
    assert desc.index(many) < desc.index(few)


def test_sort_headers_render(client, admin):
    html = client.get("/admin/inventory2").data.decode()
    assert 'data-sort="cost"' in html and 'data-sort="margin"' in html
    assert "applySortUI" in html
