"""cycle-135: when the supplier invoice itself prints a Target and/or MSRP (Retail) for a line,
the review step pulls those values into the row. An existing catalog value still wins; otherwise
the invoice value fills the row (so even a "new" item arrives with Target/MSRP pre-filled).
"""
import io, uuid


def _upload(admin):
    # the endpoint reads a file but we stub the AI extractor, so any bytes are fine
    return {"file": (io.BytesIO(b"%PDF-1.4 stub"), "inv.pdf")}


def test_invoice_target_msrp_prefill_new_item(appmod, admin, monkeypatch):
    upc = "805797" + str(uuid.uuid4().int)[:7]
    def fake_extract(f):
        return True, [{"name": "Invoice Only Item", "supplier_sku": "127100", "barcode": upc,
                       "qty": 50, "unit_cost": 7.0, "target": 14.0, "retail": 30.0}]
    monkeypatch.setattr(appmod, "_ai_extract_line_items", fake_extract)
    r = admin.post("/api/products/import-pdf", data=_upload(admin),
                   content_type="multipart/form-data", headers=admin.csrf).get_json()
    assert r["ok"]
    row = r["items"][0]
    assert row["matched"] is False               # not in catalog yet
    assert row["target_price"] == 14.0
    assert row["retail_price"] == 30.0
    assert row["barcode"] == upc


def test_existing_catalog_value_wins(appmod, admin, sdb, monkeypatch):
    upc = "361427" + str(uuid.uuid4().int)[:7]
    sku = "EX-" + uuid.uuid4().hex[:5]
    c = sdb()
    c.execute("INSERT INTO products(sku,name,barcode,target_price,retail_price,updated_at) "
              "VALUES(?,?,?,22,45,datetime('now'))", (sku, "Already Priced", upc))
    c.commit(); c.close()
    def fake_extract(f):
        return True, [{"name": "x", "supplier_sku": "999", "barcode": upc,
                       "qty": 10, "unit_cost": 5.0, "target": 14.0, "retail": 30.0}]
    monkeypatch.setattr(appmod, "_ai_extract_line_items", fake_extract)
    r = admin.post("/api/products/import-pdf", data=_upload(admin),
                   content_type="multipart/form-data", headers=admin.csrf).get_json()
    row = r["items"][0]
    assert row["matched"] is True
    assert row["target_price"] == 22       # catalog value kept, not the invoice's 14
    assert row["retail_price"] == 45
