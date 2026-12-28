"""cycle-134: supplier invoices that print a separate UPC (e.g. "SKU: 127100 | UPC: 8057971183708")
must match an existing catalog product by the UPC/barcode — not by the supplier SKU, which would
wrongly show the item as "new". The matched UPC is saved on the product.
"""
import uuid


def test_upc_matches_over_supplier_sku(appmod, sdb):
    tag = uuid.uuid4().hex[:5]
    sku = "P-" + tag
    upc = "805797" + str(uuid.uuid4().int)[:7]   # 13-digit UPC that IS the catalog barcode
    ssku = "127" + str(uuid.uuid4().int)[:4]     # supplier SKU — NOT in the catalog
    c = sdb()
    c.execute("INSERT INTO products(sku,name,barcode,target_price,updated_at) "
              "VALUES(?,?,?,22,datetime('now'))", (sku, "YSL mini", upc))
    c.commit()
    try:
        # barcode (UPC) wins even though the supplier SKU matches nothing
        s, m = appmod._po_match(c, ssku, upc)
    finally:
        c.close()
    assert m is True and s == sku


def test_no_upc_falls_back_to_supplier_code(appmod, sdb):
    tag = uuid.uuid4().hex[:5]; sku = "SK-" + tag
    code = "116" + str(uuid.uuid4().int)[:6]
    c = sdb()
    c.execute("INSERT INTO products(sku,name,barcode,updated_at) VALUES(?,?,?,datetime('now'))",
              (sku, "Fallback", code))
    c.commit()
    try:
        s, m = appmod._po_match(c, code, "")   # no UPC on the line -> match supplier code as barcode
    finally:
        c.close()
    assert m is True and s == sku


def test_confirm_saves_upc_as_barcode(appmod, admin, sdb):
    upc = "361427" + str(uuid.uuid4().int)[:7]
    ssku = "137" + str(uuid.uuid4().int)[:4]
    r = admin.post("/api/products/import-pdf/confirm",
                   json={"mode": "add", "items": [{"name": "New EDP", "supplier_sku": ssku,
                                                    "barcode": upc, "store_sku": "",
                                                    "qty": 5, "unit_cost": 9}]},
                   headers=admin.csrf).get_json()
    assert r["ok"]
    c = sdb()
    try:
        # the product is stored with the UPC in the barcode column, and the supplier code is
        # remembered as a mapping (not used as the barcode)
        p = c.execute("SELECT sku FROM products WHERE barcode=?", (upc,)).fetchone()
        mapped = c.execute("SELECT store_sku FROM supplier_sku_map WHERE supplier_sku=? COLLATE NOCASE",
                           (ssku,)).fetchone()
    finally:
        c.close()
    assert p is not None
    assert mapped is not None and mapped["store_sku"] == p["sku"]
