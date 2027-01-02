"""cycle-136: barcodes can be added inline (catalog list + PDF review) without opening each product.
Backend: /api/products accepts a partial {sku,barcode} save and must NOT wipe the other identity
fields — the old upsert clobbered name/category/barcode on every partial save.
"""
import uuid


def _mk(sdb, **kw):
    sku = "P-" + uuid.uuid4().hex[:6]
    cols = {"name": "Seed Name", "barcode": None, "category": None}
    cols.update(kw)
    c = sdb()
    c.execute("INSERT INTO products(sku,name,barcode,category,target_price,updated_at) "
              "VALUES(?,?,?,?,?,datetime('now'))",
              (sku, cols["name"], cols["barcode"], cols["category"], 20))
    c.commit(); c.close()
    return sku


def test_inline_barcode_save_sets_barcode(admin, sdb):
    sku = _mk(sdb)
    bc = "361427" + str(uuid.uuid4().int)[:7]
    r = admin.post("/api/products", json={"sku": sku, "barcode": bc}, headers=admin.csrf).get_json()
    assert r["ok"]
    c = sdb(); p = c.execute("SELECT name,barcode FROM products WHERE sku=?", (sku,)).fetchone(); c.close()
    assert p["barcode"] == bc
    assert p["name"] == "Seed Name"          # name preserved


def test_partial_cost_save_keeps_name_and_barcode(admin, sdb):
    bc = "805797" + str(uuid.uuid4().int)[:7]
    sku = _mk(sdb, name="Keep Me", barcode=bc, category="Perfume")
    admin.post("/api/products", json={"sku": sku, "cost": 5}, headers=admin.csrf)
    c = sdb(); p = c.execute("SELECT name,barcode,category,avg_cost FROM products WHERE sku=?", (sku,)).fetchone(); c.close()
    assert p["name"] == "Keep Me"
    assert p["barcode"] == bc
    assert p["category"] == "Perfume"
    assert round(p["avg_cost"], 2) == 5.0


def test_partial_target_save_keeps_name(admin, sdb):
    sku = _mk(sdb, name="Target Only")
    admin.post("/api/products", json={"sku": sku, "target_price": 33}, headers=admin.csrf)
    c = sdb(); p = c.execute("SELECT name,target_price FROM products WHERE sku=?", (sku,)).fetchone(); c.close()
    assert p["name"] == "Target Only" and p["target_price"] == 33


def test_inline_barcode_rejects_tracking(admin, sdb):
    sku = _mk(sdb)
    r = admin.post("/api/products", json={"sku": sku, "barcode": "1Z999AA10123456784"},
                   headers=admin.csrf).get_json()
    assert r["ok"] is False
    c = sdb(); p = c.execute("SELECT barcode,name FROM products WHERE sku=?", (sku,)).fetchone(); c.close()
    assert not p["barcode"] and p["name"] == "Seed Name"


def test_catalog_list_renders_inline_barcode_field(client, admin):
    html = client.get("/admin/inventory2").data.decode()
    assert "bcedit" in html and "icodein" in html
