"""cycle-129: when importing a supplier invoice, the supplier code is matched to an existing
product by BARCODE (as well as the remembered map and our own SKU), so the review step finds what
already exists and shows its data. The confirm step stores a numeric supplier code as the barcode.
"""
import uuid


def test_match_by_barcode(appmod, sdb):
    tag = uuid.uuid4().hex[:5]
    sku = "P-" + tag
    bc = "361427" + str(uuid.uuid4().int)[:7]      # 13-digit barcode
    c = sdb()
    c.execute("INSERT INTO products(sku,name,barcode,target_price,retail_price,avg_cost,updated_at) "
              "VALUES(?,?,?,22,40,10,datetime('now'))", (sku, "Existing Perfume", bc))
    c.commit()
    try:
        store_sku, matched = appmod._po_match(c, bc)   # supplier code == our barcode
    finally:
        c.close()
    assert matched is True and store_sku == sku


def test_match_by_sku(appmod, sdb):
    tag = uuid.uuid4().hex[:5]; sku = "SK-" + tag
    c = sdb()
    c.execute("INSERT INTO products(sku,name,updated_at) VALUES(?,?,datetime('now'))", (sku, "By SKU"))
    c.commit()
    try:
        s, m = appmod._po_match(c, sku)
    finally:
        c.close()
    assert m is True and s == sku


def test_no_match_returns_blank(appmod, sdb):
    c = sdb()
    try:
        s, m = appmod._po_match(c, "NOPE-" + uuid.uuid4().hex[:8])
    finally:
        c.close()
    assert s == "" and m is False


def test_confirm_stores_supplier_code_as_barcode(appmod, admin, sdb):
    bc = "978020" + str(uuid.uuid4().int)[:7]       # 13-digit numeric supplier code
    r = admin.post("/api/products/import-pdf/confirm",
                   json={"mode": "add", "items": [{"name": "New Item", "supplier_sku": bc,
                                                    "store_sku": bc, "qty": 3, "unit_cost": 5,
                                                    "target_price": 12, "retail_price": 20}]},
                   headers=admin.csrf).get_json()
    assert r["ok"]
    c = sdb()
    try:
        p = c.execute("SELECT barcode,target_price,retail_price FROM products WHERE sku=?", (bc,)).fetchone()
    finally:
        c.close()
    assert p["barcode"] == bc and p["target_price"] == 12 and p["retail_price"] == 20
