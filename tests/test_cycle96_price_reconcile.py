"""Cycle-96: bulk catalog import cross-references Cost / Target / MSRP against stored products and
only applies the price updates the admin keeps. Preview reports the diffs; apply writes selectively."""
import io
import uuid


def _admin(client, A):
    with client.session_transaction() as s:
        s.update(user="admin", role="admin", roles=["admin"], org=A.DEFAULT_ORG, name="Boss")
    client.set_cookie("csrf_token", "tok")
    return {"X-CSRF-Token": "tok"}


def _seed(A, sku, cost, target, msrp):
    c = A.sdb(A.DEFAULT_ORG)
    c.execute("INSERT INTO products(sku,name,avg_cost,target_price,retail_price,on_hand) VALUES(?,?,?,?,?,0)",
              (sku, "Old " + sku, cost, target, msrp))
    c.commit(); c.close()


def _csv(rows):
    out = io.StringIO(); out.write("SKU,Name,Barcode,Category,Quantity,Unit Cost,Target Price,MSRP\n")
    for r in rows: out.write(",".join(str(x) for x in r) + "\n")
    return out.getvalue().encode()


def _row_prices(A, sku):
    c = A.sdb(A.DEFAULT_ORG)
    r = c.execute("SELECT avg_cost,target_price,retail_price FROM products WHERE sku=?", (sku,)).fetchone()
    c.close(); return (round(r["avg_cost"], 2), round(r["target_price"], 2), round(r["retail_price"], 2))


def test_preview_flags_changes(appmod, client):
    A = appmod; hdr = _admin(client, A); sku = "P" + uuid.uuid4().hex[:6]
    _seed(A, sku, 3.00, 9.00, 12.00)
    data = {"file": (io.BytesIO(_csv([[sku, "New Name", "", "Lips", 0, "3.50", "9.00", "15.00"]])), "c.csv")}
    r = client.post("/api/products/import/preview", data=data, headers=hdr, content_type="multipart/form-data").get_json()
    assert r["ok"] and r["matched_count"] == 1 and r["change_count"] == 1
    ch = r["changes"][0]
    assert ch["chg_cost"] is True and ch["chg_target"] is False and ch["chg_msrp"] is True   # cost + MSRP differ, target same


def test_apply_only_keeps_approved_price_fields(appmod, client):
    A = appmod; hdr = _admin(client, A); sku = "P" + uuid.uuid4().hex[:6]
    _seed(A, sku, 3.00, 9.00, 12.00)
    # admin keeps MSRP (15) but unticks the cost change → cost stays 3.00, MSRP becomes 15, target untouched
    items = [{"sku": sku, "name": "New Name", "barcode": "", "category": "Lips", "qty": 0,
              "cost": 3.50, "target": 9.00, "msrp": 15.00,
              "set_cost": False, "set_target": False, "set_msrp": True}]
    r = client.post("/api/products/import/apply", json={"mode": "add", "items": items}, headers=hdr).get_json()
    assert r["ok"]
    assert _row_prices(A, sku) == (3.00, 9.00, 15.00)        # cost unchanged, MSRP applied


def test_new_product_takes_all_its_prices(appmod, client):
    A = appmod; hdr = _admin(client, A); sku = "NEW" + uuid.uuid4().hex[:5]
    items = [{"sku": sku, "name": "Brand New", "barcode": "", "category": "Tools", "qty": 0,
              "cost": 1.25, "target": 4.00, "msrp": 6.00}]   # no set_* flags → new product takes them anyway
    r = client.post("/api/products/import/apply", json={"mode": "replace", "items": items}, headers=hdr).get_json()
    assert r["ok"] and r["created"] == 1
    assert _row_prices(A, sku) == (1.25, 4.00, 6.00)
