"""Inline edit, bulk edit, and sheet paste for the product catalog.

Stock changes need a reason and a stock_moves row. Unknown paste keys are
reported and never created. Shelf location and photo stay optional.
"""
import io
import os
import uuid

import pytest


def _login(client, A, role="admin"):
    uname = role + "_u"
    with A.update_json(A.USERS_FILE) as users:
        u = dict(users.get(uname) or {})
        u.update({"password": u.get("password", "x"), "role": role, "name": role.title(), "org": A.DEFAULT_ORG})
        users[uname] = u
    with client.session_transaction() as s:
        s.clear()
        s.update(user=uname, role=role, roles=[role], org=A.DEFAULT_ORG, name=role.title())
    client.set_cookie("csrf_token", "tok")
    return {"X-CSRF-Token": "tok"}


def _sku(prefix):
    return prefix + uuid.uuid4().hex[:8]


def _insert(A, sku, **cols):
    base = {"name": "Lip", "barcode": None, "on_hand": 10, "avg_cost": 2,
            "target_price": 10, "retail_price": 0, "reorder_point": 0, "category": "Lips"}
    base.update(cols)
    c = A.sdb(A.DEFAULT_ORG)
    c.execute("""INSERT INTO products(sku,name,barcode,on_hand,avg_cost,target_price,retail_price,reorder_point,category)
                 VALUES(?,?,?,?,?,?,?,?,?)""",
              (sku, base["name"], base["barcode"], base["on_hand"], base["avg_cost"],
               base["target_price"], base["retail_price"], base["reorder_point"], base["category"]))
    c.commit()
    c.close()


def _row(A, sku, org=None):
    c = A.sdb(org or A.DEFAULT_ORG)
    r = c.execute("SELECT * FROM products WHERE sku=?", (sku,)).fetchone()
    out = dict(r) if r else None
    c.close()
    return out


def test_inline_edit_saves_and_writes_audit(appmod, client):
    A = appmod
    hdr = _login(client, A)
    sku = _sku("IN")
    _insert(A, sku, name="Lip", on_hand=10)
    r = client.post("/api/products/inline", headers=hdr, json={"sku": sku, "field": "name", "value": "Matte Lip"})
    assert r.status_code == 200 and r.get_json()["ok"] is True
    assert _row(A, sku)["name"] == "Matte Lip"
    c = A.sdb(A.DEFAULT_ORG)
    ch = c.execute("""SELECT field, old_value, new_value, changed_by, changed_at, source
                      FROM product_changes WHERE sku=? AND field='name' ORDER BY id DESC""", (sku,)).fetchone()
    c.close()
    assert ch["old_value"] == "Lip" and ch["new_value"] == "Matte Lip"
    assert ch["changed_by"] == "admin_u" and ch["changed_at"] and ch["source"] == "inline"
    bad = client.post("/api/products/inline", headers=hdr, json={"sku": sku, "field": "name", "value": "  "})
    assert bad.status_code == 400 and bad.get_json()["ok"] is False
    assert _row(A, sku)["name"] == "Matte Lip"
    stock = client.post("/api/products/inline", headers=hdr, json={
        "sku": sku, "field": "on_hand", "value": 15, "reason": "count", "reason_note": "shelf count"})
    assert stock.status_code == 200 and stock.get_json()["ok"] is True
    assert _row(A, sku)["on_hand"] == 15
    c = A.sdb(A.DEFAULT_ORG)
    mv = c.execute("SELECT qty, note, moved_by FROM stock_moves WHERE sku=? ORDER BY id DESC", (sku,)).fetchone()
    aud = c.execute("SELECT old_value, new_value FROM product_changes WHERE sku=? AND field='on_hand' ORDER BY id DESC", (sku,)).fetchone()
    c.close()
    assert mv["qty"] == 5 and mv["moved_by"] == "admin_u"
    assert mv["note"].startswith("manual adjustment") and "count" in mv["note"] and "shelf count" in mv["note"]
    assert aud["old_value"] == "10" and aud["new_value"] == "15"


def test_bulk_percent_and_amount_preview_matches_applied(appmod, client):
    A = appmod
    hdr = _login(client, A)
    a, b = _sku("PA"), _sku("PB")
    _insert(A, a, target_price=10, on_hand=40)
    _insert(A, b, target_price=20, on_hand=8)
    body = {"skus": [a, b], "field": "target_price", "op": "percent", "value": 10, "apply": False}
    prev = client.post("/api/products/bulk-edit", headers=hdr, json=body).get_json()
    assert prev["ok"] and prev["preview"] is True
    got = {row["sku"]: row["new"] for row in prev["rows"]}
    assert got[a] == 11 and got[b] == 22
    body["apply"] = True
    applied = client.post("/api/products/bulk-edit", headers=hdr, json=body).get_json()
    assert applied["ok"] and applied["preview"] is False
    assert {row["sku"]: row["new"] for row in applied["rows"]} == got
    assert _row(A, a)["target_price"] == 11
    assert _row(A, b)["target_price"] == 22

    c, d = _sku("PC"), _sku("PD")
    _insert(A, c, target_price=8, on_hand=40)
    _insert(A, d, target_price=4, on_hand=8)
    amt = {"skus": [c, d], "field": "target_price", "op": "amount", "value": 1.5, "apply": False}
    prev = client.post("/api/products/bulk-edit", headers=hdr, json=amt).get_json()
    got = {row["sku"]: row["new"] for row in prev["rows"]}
    assert abs(got[c] - 9.5) < 1e-9 and abs(got[d] - 5.5) < 1e-9
    amt["apply"] = True
    applied = client.post("/api/products/bulk-edit", headers=hdr, json=amt).get_json()
    assert {row["sku"]: row["new"] for row in applied["rows"]} == got
    assert abs(_row(A, c)["target_price"] - 9.5) < 1e-9
    assert abs(_row(A, d)["target_price"] - 5.5) < 1e-9

    stock = {"skus": [a, b], "field": "on_hand", "op": "amount", "value": -3,
             "reason": "correction", "reason_note": "recount", "apply": False}
    prev = client.post("/api/products/bulk-edit", headers=hdr, json=stock).get_json()
    got = {row["sku"]: row["new"] for row in prev["rows"]}
    assert got[a] == 37 and got[b] == 5
    stock["apply"] = True
    applied = client.post("/api/products/bulk-edit", headers=hdr, json=stock).get_json()
    assert {row["sku"]: row["new"] for row in applied["rows"]} == got
    assert _row(A, a)["on_hand"] == 37 and _row(A, b)["on_hand"] == 5
    cdb = A.sdb(A.DEFAULT_ORG)
    moves = {r["sku"]: r["qty"] for r in cdb.execute(
        "SELECT sku, qty FROM stock_moves WHERE sku IN (?,?) AND note LIKE 'manual adjustment%'", (a, b))}
    cdb.close()
    assert moves[a] == -3 and moves[b] == -3


def test_bulk_stock_change_without_reason_is_rejected(appmod, client):
    A = appmod
    hdr = _login(client, A)
    sku = _sku("NR")
    _insert(A, sku, on_hand=12)
    r = client.post("/api/products/bulk-edit", headers=hdr, json={
        "skus": [sku], "field": "on_hand", "op": "amount", "value": 4, "apply": True})
    assert r.status_code == 400 and r.get_json()["ok"] is False
    assert _row(A, sku)["on_hand"] == 12
    c = A.sdb(A.DEFAULT_ORG)
    n = c.execute("SELECT COUNT(*) FROM stock_moves WHERE sku=?", (sku,)).fetchone()[0]
    ch = c.execute("SELECT COUNT(*) FROM product_changes WHERE sku=? AND field='on_hand'", (sku,)).fetchone()[0]
    c.close()
    assert n == 0 and ch == 0


def test_paste_by_sku_and_barcode_reports_unknown_without_creating(appmod, client):
    A = appmod
    hdr = _login(client, A)
    sku = _sku("PS")
    _insert(A, sku, name="Old", barcode="BC" + sku, target_price=3)
    missing = "NO" + uuid.uuid4().hex[:8]
    prev = client.post("/api/products/paste", headers=hdr, json={
        "key": "sku",
        "columns": ["sku", "name", "target_price"],
        "rows": [[sku, "Renamed", "12.50"], [missing, "Ghost", "1"]],
        "apply": False,
    }).get_json()
    assert prev["ok"] and missing in prev["unknown"]
    assert _row(A, missing) is None
    applied = client.post("/api/products/paste", headers=hdr, json={
        "key": "sku",
        "columns": ["sku", "name", "target_price"],
        "rows": [[sku, "Renamed", "12.50"], [missing, "Ghost", "1"]],
        "apply": True,
    }).get_json()
    assert applied["ok"] and missing in applied["unknown"]
    assert _row(A, missing) is None
    got = _row(A, sku)
    assert got["name"] == "Renamed" and abs(got["target_price"] - 12.5) < 1e-9
    c = A.sdb(A.DEFAULT_ORG)
    ch = c.execute("SELECT new_value, changed_by FROM product_changes WHERE sku=? AND field='name' ORDER BY id DESC", (sku,)).fetchone()
    c.close()
    assert ch["new_value"] == "Renamed" and ch["changed_by"] == "admin_u"

    other = "BC" + uuid.uuid4().hex[:8]
    shelf = client.post("/api/products/paste", headers=hdr, json={
        "key": "barcode",
        "columns": ["barcode", "shelf_location"],
        "rows": [["BC" + sku, "A-12"], [other, "Z-9"]],
        "apply": True,
    }).get_json()
    assert shelf["ok"] and other in shelf["unknown"]
    assert _row(A, sku)["shelf_location"] == "A-12"
    c = A.sdb(A.DEFAULT_ORG)
    created = c.execute("SELECT COUNT(*) FROM products WHERE barcode=? OR sku=?", (other, other)).fetchone()[0]
    c.close()
    assert created == 0


def test_paste_failure_rolls_back_the_transaction(appmod, client):
    A = appmod
    hdr = _login(client, A)
    a, b = _sku("TA"), _sku("TB")
    _insert(A, a, name="Keep", barcode=None)
    _insert(A, b, name="Other", barcode="TAKEN" + b)
    r = client.post("/api/products/paste", headers=hdr, json={
        "key": "sku",
        "columns": ["sku", "name", "barcode"],
        "rows": [[a, "Nope", "TAKEN" + b]],
        "apply": True,
    })
    assert r.status_code == 400 and r.get_json()["ok"] is False
    assert _row(A, a)["name"] == "Keep"
    assert not _row(A, a)["barcode"]


def test_org_isolation(appmod, client):
    A = appmod
    hdr = _login(client, A)
    org_b = "iso-" + uuid.uuid4().hex[:8]
    os.makedirs(os.path.dirname(A.shipments_db_path(org_b)), exist_ok=True)
    A.sdb_init(org_b)
    secret = _sku("SEC")
    c = A.sdb(org_b)
    c.execute("INSERT INTO products(sku,name,on_hand) VALUES(?,?,?)", (secret, "Secret", 4))
    c.commit()
    c.close()
    r = client.post("/api/products/inline", headers=hdr, json={"sku": secret, "field": "name", "value": "Stolen"})
    assert r.status_code == 404
    c = A.sdb(org_b)
    left = c.execute("SELECT name, on_hand FROM products WHERE sku=?", (secret,)).fetchone()
    c.close()
    assert left["name"] == "Secret" and left["on_hand"] == 4
    # Same SKU in this org does not leak into the other org.
    _insert(A, secret, name="Local")
    ok = client.post("/api/products/inline", headers=hdr, json={"sku": secret, "field": "name", "value": "Local 2"})
    assert ok.status_code == 200
    c = A.sdb(org_b)
    left = c.execute("SELECT name FROM products WHERE sku=?", (secret,)).fetchone()
    c.close()
    assert left["name"] == "Secret"
    assert _row(A, secret)["name"] == "Local 2"


def test_worker_cannot_edit_and_cs_cannot_change_cost_or_stock(appmod, client):
    A = appmod
    sku = _sku("PERM")
    _insert(A, sku, name="Locked", on_hand=6, avg_cost=3)
    wh = _login(client, A, "worker")
    r = client.post("/api/products/inline", headers=wh, json={"sku": sku, "field": "name", "value": "Hacked"})
    assert r.status_code == 403
    bulk = client.post("/api/products/bulk-edit", headers=wh, json={
        "skus": [sku], "field": "name", "op": "set", "value": "Hacked", "apply": True})
    assert bulk.status_code == 403
    assert _row(A, sku)["name"] == "Locked"
    cs = _login(client, A, "cs")
    ok = client.post("/api/products/inline", headers=cs, json={"sku": sku, "field": "name", "value": "Renamed by CS"})
    assert ok.status_code == 200 and _row(A, sku)["name"] == "Renamed by CS"
    cost = client.post("/api/products/inline", headers=cs, json={"sku": sku, "field": "cost", "value": 9})
    assert cost.status_code == 403
    stock = client.post("/api/products/inline", headers=cs, json={
        "sku": sku, "field": "on_hand", "value": 1, "reason": "count"})
    assert stock.status_code == 403
    assert _row(A, sku)["avg_cost"] == 3 and _row(A, sku)["on_hand"] == 6


def test_shelf_and_photo_are_optional(appmod, client):
    A = appmod
    hdr = _login(client, A)
    r = client.post("/api/products", headers=hdr, json={"name": "Bare " + uuid.uuid4().hex[:6]})
    assert r.status_code == 200 and r.get_json()["ok"]
    sku = r.get_json()["sku"]
    row = _row(A, sku)
    assert not row["shelf_location"]
    assert not row["image_key"] and not row["image_url"]
    old = "SKU,Name,Barcode,Category,Quantity,Unit Cost\n%s,Classic,,Lips,2,1.25\n" % _sku("CV")
    up = client.post("/api/products/import", headers=hdr, data={
        "mode": "add",
        "file": (io.BytesIO(old.encode()), "old.csv"),
    }, content_type="multipart/form-data")
    assert up.status_code == 200 and up.get_json()["ok"]
    classic = old.strip().split("\n")[1].split(",")[0]
    got = _row(A, classic)
    assert got and got["name"] == "Classic" and not got["shelf_location"] and not got["image_url"]
    shelf_sku = _sku("SH")
    new = "SKU,Name,Quantity,Shelf location,Photo\n%s,Binned,0,C-4,\n" % shelf_sku
    up2 = client.post("/api/products/import", headers=hdr, data={
        "mode": "add",
        "file": (io.BytesIO(new.encode()), "new.csv"),
    }, content_type="multipart/form-data")
    assert up2.status_code == 200 and up2.get_json()["ok"]
    binned = _row(A, shelf_sku)
    assert binned["shelf_location"] == "C-4"
    assert not binned["image_key"] and not binned["image_url"]
