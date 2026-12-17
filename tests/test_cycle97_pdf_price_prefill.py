"""Cycle-97: the PDF PO review table prefills a matched product's EXISTING Target / MSRP (and cost)
instead of a blank — so the admin sees what's on file and can update it on import."""
import io
import uuid


def _admin(client, A):
    with client.session_transaction() as s:
        s.update(user="admin", role="admin", roles=["admin"], org=A.DEFAULT_ORG, name="Boss")
    client.set_cookie("csrf_token", "tok")
    return {"X-CSRF-Token": "tok"}


def test_import_pdf_prefills_existing_target_and_msrp(appmod, client, monkeypatch):
    A = appmod; hdr = _admin(client, A)
    sku = "P" + uuid.uuid4().hex[:6]
    c = A.sdb(A.DEFAULT_ORG)
    c.execute("INSERT INTO products(sku,name,avg_cost,target_price,retail_price,on_hand) VALUES(?,?,?,?,?,0)",
              (sku, "Existing Perfume", 20.0, 45.0, 60.0))
    c.commit(); c.close()

    # Stub the AI PDF reader: one line item whose supplier SKU equals our store SKU → it pre-maps.
    monkeypatch.setattr(A, "_ai_extract_line_items",
                        lambda f: (True, [{"name": "Existing Perfume", "supplier_sku": sku, "qty": 1, "unit_cost": 22.0}]))

    data = {"file": (io.BytesIO(b"%PDF-1.4 dummy"), "po.pdf")}
    r = client.post("/api/products/import-pdf", data=data, headers=hdr, content_type="multipart/form-data").get_json()
    assert r["ok"] is True
    it = r["items"][0]
    assert it["store_sku"] == sku
    assert it["target_price"] == 45.0 and it["retail_price"] == 60.0 and it["cur_cost"] == 20.0


def test_unmatched_line_has_no_prices(appmod, client, monkeypatch):
    A = appmod; hdr = _admin(client, A)
    monkeypatch.setattr(A, "_ai_extract_line_items",
                        lambda f: (True, [{"name": "Brand New Thing", "supplier_sku": "NOPE" + uuid.uuid4().hex[:5], "qty": 1, "unit_cost": 5.0}]))
    data = {"file": (io.BytesIO(b"%PDF-1.4 dummy"), "po.pdf")}
    r = client.post("/api/products/import-pdf", data=data, headers=hdr, content_type="multipart/form-data").get_json()
    it = r["items"][0]
    assert it["matched"] is False and it["target_price"] is None and it["retail_price"] is None
