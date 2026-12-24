"""cycle-111: on Scanit, ADMIN ONLY can set a product's cost while scanning, updating the catalog
(products.avg_cost) that inventory/Live/P&L read. cs/host/manager cannot, and never see cost.
"""
import uuid


def _seed(sdb, cost=0):
    sku = "SK-" + uuid.uuid4().hex[:6]
    c = sdb()
    c.execute("INSERT INTO products(sku,name,avg_cost,on_hand) VALUES(?,?,?,0)", (sku, "Test Serum", cost))
    c.commit(); c.close()
    return sku


def test_admin_sets_cost_updates_catalog(appmod, admin, sdb):
    sku = _seed(sdb)
    r = admin.post("/api/scanit/cost", json={"sku": sku, "cost": "4.75"}, headers=admin.csrf)
    assert r.status_code == 200 and r.get_json()["ok"] is True
    assert r.get_json()["product"]["cost"] == 4.75          # admin sees the new cost back
    c = sdb()
    val = c.execute("SELECT avg_cost FROM products WHERE sku=?", (sku,)).fetchone()["avg_cost"]
    c.close()
    assert round(val, 2) == 4.75                             # catalog (inventory) updated


def test_non_admin_cannot_set_cost(appmod, client, sdb):
    sku = _seed(sdb, cost=2)
    for role in ("cs", "manager", "host", "worker"):
        with client.session_transaction() as s:
            s.clear(); s.update(user=role + "1", role=role, roles=[role], org=appmod.DEFAULT_ORG)
        client.set_cookie("csrf_token", "tok")
        r = client.post("/api/scanit/cost", json={"sku": sku, "cost": "9.99"},
                        headers={"X-CSRF-Token": "tok"})
        assert r.status_code in (401, 403), role
    c = sdb()
    val = c.execute("SELECT avg_cost FROM products WHERE sku=?", (sku,)).fetchone()["avg_cost"]
    c.close()
    assert round(val, 2) == 2.0                              # unchanged by non-admins


def test_cost_bad_value_rejected(appmod, admin, sdb):
    sku = _seed(sdb)
    assert admin.post("/api/scanit/cost", json={"sku": sku, "cost": "abc"}, headers=admin.csrf).get_json()["ok"] is False
    assert admin.post("/api/scanit/cost", json={"sku": sku, "cost": "-3"}, headers=admin.csrf).get_json()["ok"] is False


def test_scan_view_hides_cost_from_non_admin(appmod, client, sdb):
    sku = _seed(sdb, cost=5)
    with client.session_transaction() as s:
        s.clear(); s.update(user="cs1", role="cs", roles=["cs"], org=appmod.DEFAULT_ORG)
    client.set_cookie("csrf_token", "tok")
    d = client.get("/api/scanit/item?sku=" + sku).get_json()
    assert d["ok"] is True and d["product"]["cost"] is None   # cs never sees cost
