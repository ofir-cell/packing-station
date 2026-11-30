"""Cycle-88: a sold sticker is one physical item. An export that lists the SAME sticker twice
(same sku AND same product name) must collapse to ONE pick line — but different parts of a sticker
(same sku, different product name) stay as separate lines."""
import io, uuid

HDR = ["Order ID", "Order Status", "Cancel Reason", "Package ID", "Tracking ID", "Seller SKU",
       "Product Name", "Quantity", "Buyer Username", "Recipient", "Address Line 1", "City",
       "State", "Zipcode", "Created Time"]


def _csv(rows):
    out = io.StringIO(); out.write(",".join(HDR) + "\n")
    for r in rows: out.write(",".join('"%s"' % r.get(h, "") for h in HDR) + "\n")
    return out.getvalue().encode()


def _row(oid, pkg, sku, name, qty="1"):
    return {"Order ID": oid, "Order Status": "To ship", "Package ID": pkg, "Tracking ID": "9400" + pkg,
            "Seller SKU": sku, "Product Name": name, "Quantity": qty, "Buyer Username": "kali",
            "Recipient": "Kali", "Address Line 1": "1 Main", "City": "Miami", "State": "FL",
            "Zipcode": "33101", "Created Time": "11/22/2026 19:00:00"}


def _as(client, A):
    with client.session_transaction() as s:
        s.clear(); s.update(user="admin", role="admin", roles=["admin"], name="admin", org=A.DEFAULT_ORG)
    client.set_cookie("csrf_token", "tok")
    return {"X-CSRF-Token": "tok"}


def _imp(client, hdr, rows, label):
    data = {"file": (io.BytesIO(_csv(rows)), "show.csv"), "label": label}
    return client.post("/api/shipments/import", headers=hdr, content_type="multipart/form-data", data=data).get_json()


def _items(A, pkg):
    c = A.sdb(A.DEFAULT_ORG)
    rows = [dict(r) for r in c.execute(
        "SELECT sku, product_name, quantity FROM shipment_items WHERE shipment_id=? ORDER BY id", (pkg,))]
    c.close(); return rows


def test_exact_duplicate_sticker_collapses_to_one_line(appmod, client):
    A = appmod; hdr = _as(client, A); t = uuid.uuid4().hex[:6]
    pkg = "PK" + t; label = "WN Live " + t
    # same sticker #955 listed twice, identical name — a duplicate in the export
    _imp(client, hdr, [_row("O" + t, pkg, "955", "BEAUTY Mix Pull #955"),
                       _row("O" + t, pkg, "955", "BEAUTY Mix Pull #955")], label)
    items = _items(A, pkg)
    n955 = [i for i in items if (i["sku"] or "") == "955"]
    assert len(n955) == 1                                   # collapsed to a single line


def test_same_sku_different_part_stays_separate(appmod, client):
    A = appmod; hdr = _as(client, A); t = uuid.uuid4().hex[:6]
    pkg = "PK" + t; label = "TT Live " + t
    # same sticker number but two different parts (different product name) — NOT a duplicate
    _imp(client, hdr, [_row("O" + t, pkg, "955", "Peach 11/22 Part 1"),
                       _row("O" + t, pkg, "955", "Peach 11/22 Part 2")], label)
    items = _items(A, pkg)
    n955 = [i for i in items if (i["sku"] or "") == "955"]
    assert len(n955) == 2                                   # both parts kept
