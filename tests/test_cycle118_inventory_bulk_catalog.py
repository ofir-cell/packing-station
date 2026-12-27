"""cycle-118: backend for the new inventory screen.

- /api/products/bulk gains set cost / target / reorder (and delete = soft archive), so prices can be
  set across many selected products without opening each one.
- /api/products/catalog returns active products filtered by a health bucket, plus per-bucket counts
  for the filter chips (needs cost / needs target / low / out / in stock). The existing /api/products
  list contract is left untouched.
"""
import uuid


def _seed(A, sdb):
    tag = uuid.uuid4().hex[:6].upper()
    c = sdb()
    def add(sku, name, cost, target, onhand, reorder):
        c.execute("""INSERT INTO products(sku,name,barcode,avg_cost,target_price,on_hand,reorder_point,updated_at)
                     VALUES(?,?,?,?,?,?,?,datetime('now'))""",
                  (sku, name, "B"+sku, cost, target, onhand, reorder))
    add(tag+"A", "Full product",   10.0, 20.0, 50,  5)   # in stock, priced
    add(tag+"B", "Needs cost",      0.0, 18.0, 30,  0)   # needs cost
    add(tag+"C", "Needs target",    5.0,  0.0, 40,  0)   # needs target
    add(tag+"D", "Out of stock",    4.0,  8.0, -3,  0)   # out
    add(tag+"E", "Low stock",       4.0,  8.0,  2, 10)   # low (on_hand<=reorder)
    c.commit(); c.close()
    return tag


def _cat(admin, tag, filt=None):
    url = "/api/products/catalog?q=" + tag
    if filt: url += "&filter=" + filt
    return admin.get(url).get_json()


def test_catalog_counts(appmod, admin, sdb):
    tag = _seed(appmod, sdb)
    d = _cat(admin, tag)
    assert d["ok"]
    cn = d["counts"]
    assert cn["all"] == 5
    assert cn["needscost"] == 1
    assert cn["needstarget"] == 1
    assert cn["out"] == 1
    assert cn["low"] == 1
    assert cn["instock"] == 4          # A,B,C,E have on_hand>0 (D is out)


def test_catalog_filter_needscost(appmod, admin, sdb):
    tag = _seed(appmod, sdb)
    d = _cat(admin, tag, "needscost")
    skus = [it["sku"] for it in d["items"]]
    assert skus == [tag + "B"]


def test_catalog_filter_needstarget(appmod, admin, sdb):
    tag = _seed(appmod, sdb)
    d = _cat(admin, tag, "needstarget")
    assert [it["sku"] for it in d["items"]] == [tag + "C"]


def test_bulk_set_target(appmod, admin, sdb):
    tag = _seed(appmod, sdb)
    r = admin.post("/api/products/bulk", json={"action": "target", "value": "25",
                                               "skus": [tag+"B", tag+"C"]}, headers=admin.csrf)
    assert r.get_json()["changed"] == 2
    c = sdb()
    try:
        vals = {row["sku"]: row["target_price"] for row in
                c.execute("SELECT sku,target_price FROM products WHERE sku IN (?,?)", (tag+"B", tag+"C")).fetchall()}
    finally:
        c.close()
    assert vals[tag+"B"] == 25.0 and vals[tag+"C"] == 25.0


def test_bulk_set_cost_backfills(appmod, admin, sdb):
    tag = _seed(appmod, sdb)
    r = admin.post("/api/products/bulk", json={"action": "cost", "value": "7.5",
                                               "skus": [tag+"B"]}, headers=admin.csrf)
    assert r.get_json()["changed"] == 1
    c = sdb()
    try:
        row = c.execute("SELECT avg_cost FROM products WHERE sku=?", (tag+"B",)).fetchone()
    finally:
        c.close()
    assert row["avg_cost"] == 7.5


def test_bulk_set_reorder(appmod, admin, sdb):
    tag = _seed(appmod, sdb)
    admin.post("/api/products/bulk", json={"action": "reorder", "value": "12",
                                           "skus": [tag+"A"]}, headers=admin.csrf)
    c = sdb()
    try:
        row = c.execute("SELECT reorder_point FROM products WHERE sku=?", (tag+"A",)).fetchone()
    finally:
        c.close()
    assert row["reorder_point"] == 12


def test_bulk_delete_is_soft_archive(appmod, admin, sdb):
    tag = _seed(appmod, sdb)
    admin.post("/api/products/bulk", json={"action": "delete", "skus": [tag+"D"]}, headers=admin.csrf)
    # archived rows drop out of the catalog feed but still exist (recoverable)
    assert tag+"D" not in [it["sku"] for it in _cat(admin, tag)["items"]]
    c = sdb()
    try:
        row = c.execute("SELECT archived FROM products WHERE sku=?", (tag+"D",)).fetchone()
    finally:
        c.close()
    assert row["archived"] == 1


def test_bulk_set_cost_admin_only(appmod, client, sdb):
    tag = _seed(appmod, sdb)
    with client.session_transaction() as s:
        s.clear(); s.update(user="cs1", role="cs", roles=["cs"], name="cs1", org=appmod.DEFAULT_ORG)
    client.set_cookie("csrf_token", "tok")
    r = client.post("/api/products/bulk", json={"action": "cost", "value": "5", "skus": [tag+"A"]},
                    headers={"X-CSRF-Token": "tok"})
    assert r.status_code == 403
