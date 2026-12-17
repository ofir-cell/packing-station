"""Cycle-98: a price imported from your own list (CSV bulk import) is tagged msrp_source='manual',
so Scanit treats it as authoritative — the external web/AI lookup can never overwrite your price,
and _value_rank puts it above any web (3) or AI-estimate (2) source."""
import uuid


def _admin(client, A):
    with client.session_transaction() as s:
        s.update(user="admin", role="admin", roles=["admin"], org=A.DEFAULT_ORG, name="Boss")
    client.set_cookie("csrf_token", "tok")
    return {"X-CSRF-Token": "tok"}


def test_imported_msrp_is_manual_and_outranks_web(appmod, client):
    A = appmod; hdr = _admin(client, A); sku = "P" + uuid.uuid4().hex[:6]
    items = [{"sku": sku, "name": "Perfume", "barcode": "", "category": "Fragrance", "qty": 0,
              "cost": 20.0, "target": 45.0, "msrp": 60.0}]   # new product takes all prices
    r = client.post("/api/products/import/apply", json={"mode": "replace", "items": items}, headers=hdr).get_json()
    assert r["ok"]
    c = A.sdb(A.DEFAULT_ORG)
    row = c.execute("SELECT retail_price, target_price, msrp_source FROM products WHERE sku=?", (sku,)).fetchone()
    c.close()
    assert row["retail_price"] == 60.0 and row["target_price"] == 45.0
    assert row["msrp_source"] == "manual"                       # your list = authoritative
    # a manual source outranks a web MSRP, so the Scanit lookup can't replace it
    assert A._value_rank(row["msrp_source"], row["retail_price"]) > A._value_rank("https://brand.com", 55.0)
