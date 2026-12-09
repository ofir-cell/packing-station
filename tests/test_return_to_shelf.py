"""Returned to shelf: approving a return does not change stock. A worker scan
restocks one unit of a matching line, never more than the returned quantity."""
import re
import sqlite3
import threading
import uuid
from datetime import datetime


def _hdr(client, A, user="admin", role="admin", name="Boss", org=None):
    org = org or A.DEFAULT_ORG
    with client.session_transaction() as s:
        s.update(user=user, role=role, roles=[role], org=org, name=name)
    client.set_cookie("csrf_token", "tok")
    return {"X-CSRF-Token": "tok", "Content-Type": "application/json"}


def _seed(A, qty_received=2, on_hand=5, status="received", org=None, barcode=None, sku=None):
    """One return line whose sku is also the catalog sku. Returns (cid, sku, barcode)."""
    org = org or A.DEFAULT_ORG
    tag = uuid.uuid4().hex[:8]
    sku = sku or ("RS" + tag)
    barcode = barcode or ("BC" + tag)
    c = A.sdb(org)
    c.execute(
        "INSERT INTO products(sku,name,barcode,on_hand,avg_cost) VALUES(?,?,?,?,1.25)",
        (sku, "Serum " + tag, barcode, on_hand))
    cur = c.execute(
        """INSERT INTO return_cases(received_by,tracking_in,status,customer_username)
           VALUES(?,?,?,?)""",
        ("recv", "TRK" + tag, status, "buyer" + tag))
    cid = cur.lastrowid
    c.execute(
        """INSERT INTO return_items(case_id,sku,product_name,qty_expected,qty_received)
           VALUES(?,?,?,?,?)""",
        (cid, sku, "Serum " + tag, qty_received, qty_received))
    c.commit(); c.close()
    return cid, sku, barcode


def _on_hand(A, sku, org=None):
    c = A.sdb(org or A.DEFAULT_ORG)
    row = c.execute("SELECT on_hand FROM products WHERE sku=?", (sku,)).fetchone()
    c.close()
    return row["on_hand"] if row else None


def _scan(client, hdr, cid, barcode):
    return client.post("/api/returns/%d/shelf" % cid, json={"barcode": barcode}, headers=hdr)


def test_approving_a_return_does_not_change_stock(appmod, client, monkeypatch):
    A = appmod
    hdr = _hdr(client, A)
    cid, sku, _bc = _seed(A, qty_received=2, on_hand=5)
    before = _on_hand(A, sku)
    # Warehouse "restocked" mark, a manager decision, and the AI decision.
    r = client.post("/api/returns/%d/action" % cid, json={"action": "restocked"}, headers=hdr).get_json()
    assert r["ok"] and r["stock_changed"] is False
    d = client.patch("/api/returns/%d" % cid, json={"decision": "restock"}, headers=hdr).get_json()
    assert d["ok"]
    monkeypatch.setenv("RETURNS_AI_KEY", "secret-ai-key")
    ai = A.app.test_client()
    # The AI key used to set decision itself. That is now refused. The proposal
    # it writes instead must not move stock either — only a shelf scan does.
    denied = ai.patch("/api/returns/%d" % cid, json={"decision": "restock", "status": "decided"},
                      headers={"Authorization": "Bearer secret-ai-key"})
    assert denied.status_code == 403
    ai_r = ai.patch("/api/returns/%d" % cid, json={"ai_decision": "restock",
                                                  "ai_decision_reason": "sealed",
                                                  "status": "decided"},
                    headers={"Authorization": "Bearer secret-ai-key"}).get_json()
    assert ai_r["ok"]
    # Discard and reship marks are not inventory either.
    client.post("/api/returns/%d/action" % cid, json={"action": "discarded"}, headers=hdr)
    assert _on_hand(A, sku) == before == 5
    c = A.sdb(A.DEFAULT_ORG)
    moves = c.execute(
        "SELECT COUNT(*) n FROM stock_moves WHERE sku=? AND note LIKE ?",
        (sku, "%case #" + str(cid) + "%")).fetchone()["n"]
    c.close()
    assert moves == 0


def test_scan_restocks_one_unit_until_returned_qty(appmod, client):
    A = appmod
    hdr = _hdr(client, A, user="worker1", role="worker", name="Dana Display")
    cid, sku, bc = _seed(A, qty_received=2, on_hand=5)
    a = _scan(client, hdr, cid, bc).get_json()
    b = _scan(client, hdr, cid, bc).get_json()
    assert a["ok"] and b["ok"] and a["stock_changed"] and b["stock_changed"]
    assert a["restocked_qty"] == 1 and b["restocked_qty"] == 2
    assert a["returned_qty"] == 2 and b["returned_qty"] == 2
    assert _on_hand(A, sku) == 7
    # the third scan is the over-scan
    c = _scan(client, hdr, cid, bc)
    body = c.get_json()
    assert body["ok"] is False and body["code"] == "nothing_left" and body["stock_changed"] is False
    assert "nothing left" in body["error"].lower()
    assert _on_hand(A, sku) == 7


def test_wrong_barcode_changes_nothing(appmod, client):
    A = appmod
    hdr = _hdr(client, A, user="worker1", role="worker", name="Dana Display")
    cid, sku, bc = _seed(A, qty_received=1, on_hand=4)
    # a different catalog product must not be a match, and must not move either
    other = "OT" + uuid.uuid4().hex[:8]
    c = A.sdb(A.DEFAULT_ORG)
    c.execute("INSERT INTO products(sku,name,barcode,on_hand) VALUES(?,?,?,9)",
              (other, "Other", "NO" + other))
    c.commit(); c.close()
    r = _scan(client, hdr, cid, "NO" + other).get_json()
    assert r["ok"] is False and r["code"] == "wrong_barcode" and r["stock_changed"] is False
    assert "not on this return" in r["error"].lower()
    assert _on_hand(A, sku) == 4
    assert _on_hand(A, other) == 9
    c = A.sdb(A.DEFAULT_ORG)
    ev = c.execute("SELECT COUNT(*) n FROM return_restock_events WHERE case_id=?", (cid,)).fetchone()["n"]
    c.close()
    assert ev == 0
    # scanning the line sku (not only the barcode) is a match
    ok = _scan(client, hdr, cid, sku).get_json()
    assert ok["ok"] and ok["sku"] == sku
    assert _on_hand(A, sku) == 5


def test_double_scan_and_concurrent_workers_restock_once(appmod, client):
    A = appmod
    hdr = _hdr(client, A, user="worker1", role="worker", name="Dana")
    cid, sku, bc = _seed(A, qty_received=1, on_hand=10)
    first = _scan(client, hdr, cid, bc).get_json()
    second = _scan(client, hdr, cid, bc).get_json()
    assert first["ok"] and second["code"] == "nothing_left"
    assert _on_hand(A, sku) == 11

    # eight workers at once, one unit left — exactly one increment
    cid2, sku2, bc2 = _seed(A, qty_received=1, on_hand=20)
    org = A.DEFAULT_ORG
    errors = []

    def worker():
        cc = A.sdb(org)
        try:
            A._return_shelf_scan(cc, cid2, bc2, "worker1")
            cc.commit()
        except Exception as e:
            errors.append(repr(e))
            try: cc.rollback()
            except Exception: pass
        finally:
            cc.close()

    threads = [threading.Thread(target=worker) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors, errors
    c = A.sdb(org)
    on_hand = c.execute("SELECT on_hand FROM products WHERE sku=?", (sku2,)).fetchone()["on_hand"]
    restocked = c.execute("SELECT restocked_qty FROM return_items WHERE case_id=?", (cid2,)).fetchone()["restocked_qty"]
    events = c.execute("SELECT COUNT(*) n FROM return_restock_events WHERE case_id=?", (cid2,)).fetchone()["n"]
    moves = c.execute(
        "SELECT COUNT(*) n FROM stock_moves WHERE sku=? AND note=?",
        (sku2, "returned to shelf (case #%d)" % cid2)).fetchone()["n"]
    c.close()
    assert on_hand == 21
    assert restocked == 1 and events == 1 and moves == 1


def test_records_username_and_time_in_event_and_stock_history(appmod, client):
    A = appmod
    hdr = _hdr(client, A, user="worker1", role="worker", name="Dana Display")
    cid, sku, bc = _seed(A, qty_received=1, on_hand=3)
    before = datetime.now().isoformat(timespec="seconds")
    r = _scan(client, hdr, cid, bc).get_json()
    after = datetime.now().isoformat(timespec="seconds")
    assert r["restocked_by"] == "worker1"
    assert before <= r["restocked_at"] <= after
    c = A.sdb(A.DEFAULT_ORG)
    ev = c.execute(
        "SELECT restocked_by, restocked_at, qty, sku FROM return_restock_events WHERE case_id=?",
        (cid,)).fetchone()
    mv = c.execute(
        "SELECT qty, moved_by, moved_at, note FROM stock_moves WHERE sku=? AND note LIKE 'returned to shelf%'",
        (sku,)).fetchone()
    c.close()
    assert ev["restocked_by"] == "worker1" and ev["qty"] == 1 and ev["sku"] == sku
    assert before <= ev["restocked_at"] <= after
    assert mv["moved_by"] == "worker1" and mv["qty"] == 1 and mv["moved_at"] == ev["restocked_at"]
    assert "case #%d" % cid in mv["note"]
    # the detail payload shows who and when on the line
    g = client.get("/api/returns/%d" % cid).get_json()["case"]
    assert g["shelf"] == {"restocked": 1, "returned": 1}
    assert g["items"][0]["restocked_qty"] == 1
    assert g["restocks"][0]["restocked_by"] == "worker1"
    assert g["restocks"][0]["restocked_at"] == ev["restocked_at"]


def test_hold_and_cancelled_do_not_block_restock(appmod, client):
    A = appmod
    hdr = _hdr(client, A, user="worker1", role="worker", name="Dana")
    held, sku_h, bc_h = _seed(A, qty_received=1, on_hand=2, status="hold")
    assert _scan(client, hdr, held, bc_h).get_json()["ok"] is True
    assert _on_hand(A, sku_h) == 3
    voided, sku_v, bc_v = _seed(A, qty_received=1, on_hand=2, status="void")
    c = A.sdb(A.DEFAULT_ORG)
    c.execute("UPDATE return_cases SET voided=1 WHERE id=?", (voided,))
    c.commit(); c.close()
    r = _scan(client, hdr, voided, bc_v).get_json()
    assert r["ok"] is True and r["status"] == "void"
    assert _on_hand(A, sku_v) == 3


def test_shelf_is_per_org(appmod, client):
    A = appmod
    cid, sku, bc = _seed(A, qty_received=2, on_hand=8)
    org_b = "shelf" + uuid.uuid4().hex[:6]
    pc = A.pdb()
    pc.execute(
        "INSERT INTO organizations(org_id,company_name,brand_mark,sub_status,plan) VALUES(?,?,?,?,?)",
        (org_b, "Shelf Co", "SHELF", "active", "pro"))
    pc.commit(); pc.close()
    A.provision_org(org_b)
    with A.update_json(A.USERS_FILE) as users:
        users["shelf-b"] = {"password": "x", "role": "worker", "name": "Bee", "org": org_b}
    # same sku exists in org B with a different on-hand, and must stay there
    c = A.sdb(org_b)
    c.execute("INSERT INTO products(sku,name,barcode,on_hand) VALUES(?,?,?,1)", (sku, "Serum", bc))
    c.commit(); c.close()
    hdr = _hdr(client, A, user="shelf-b", role="worker", name="Bee", org=org_b)
    r = _scan(client, hdr, cid, bc)
    assert r.status_code == 404
    body = r.get_json()
    assert body["ok"] is False and body["code"] == "not_found"
    assert _on_hand(A, sku) == 8
    assert _on_hand(A, sku, org_b) == 1
    # org B cannot see org A's case
    g = client.get("/api/returns/%d" % cid, headers=hdr)
    assert g.status_code == 404


def test_barcode_matches_show_sticker_to_catalog_product(appmod, client):
    """A live-show return line is the sticker. Scanning the product barcode restocks the product."""
    A = appmod
    hdr = _hdr(client, A, user="worker1", role="worker", name="Dana")
    tag = uuid.uuid4().hex[:8]
    label = "Show " + tag
    real = "REAL" + tag
    bc = "UPC" + tag
    c = A.sdb(A.DEFAULT_ORG)
    c.execute("INSERT INTO products(sku,name,barcode,on_hand,avg_cost) VALUES(?,?,?,6,2)",
              (real, "Lipstick", bc))
    cur = c.execute(
        """INSERT INTO return_cases(received_by,tracking_in,status,import_label)
           VALUES(?,?,?,?)""",
        ("recv", "T" + tag, "matched", label))
    cid = cur.lastrowid
    c.execute(
        """INSERT INTO return_items(case_id,sku,product_name,qty_expected,qty_received)
           VALUES(?,?,?,?,?)""",
        (cid, "7", "Lipstick", 1, 1))
    c.execute(
        """INSERT OR REPLACE INTO show_product_map(import_label,sticker_sku,part,product_sku)
           VALUES(?,?,0,?)""",
        (label, "7", real))
    c.commit(); c.close()
    r = _scan(client, hdr, cid, bc).get_json()
    assert r["ok"] and r["sku"] == real and r["restocked_qty"] == 1
    assert _on_hand(A, real) == 7
    # the sticker number itself is not a second unit of stock
    assert _on_hand(A, "7") is None


def test_replacing_items_keeps_units_already_shelved(appmod, client):
    A = appmod
    hdr = _hdr(client, A, user="worker1", role="worker", name="Dana")
    cid, sku, bc = _seed(A, qty_received=2, on_hand=1)
    assert _scan(client, hdr, cid, bc).get_json()["ok"]
    client.post("/api/returns/%d/items" % cid, json={"items": [
        {"sku": sku, "product_name": "Serum", "qty_expected": 2, "qty_received": 2, "condition": "Sealed — resellable"}
    ]}, headers=hdr)
    c = A.sdb(A.DEFAULT_ORG)
    kept = c.execute("SELECT restocked_qty FROM return_items WHERE case_id=?", (cid,)).fetchone()["restocked_qty"]
    c.close()
    assert kept == 1
    assert _scan(client, hdr, cid, bc).get_json()["ok"]
    assert _scan(client, hdr, cid, bc).get_json()["code"] == "nothing_left"
    assert _on_hand(A, sku) == 3


def test_migration_adds_columns_without_touching_stock(appmod):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE return_items(id INTEGER PRIMARY KEY, case_id INTEGER, sku TEXT, qty_received INTEGER)")
    db.execute("INSERT INTO return_items(case_id,sku,qty_received) VALUES(1,'P',2)")
    db.execute("CREATE TABLE products(sku TEXT PRIMARY KEY, on_hand INTEGER)")
    db.execute("INSERT INTO products(sku,on_hand) VALUES('P',4)")
    appmod._migrate_return_shelf(db)
    appmod._migrate_return_shelf(db)  # second boot must be a no-op
    cols = {r[1] for r in db.execute("PRAGMA table_info(return_items)").fetchall()}
    assert "restocked_qty" in cols
    assert db.execute("SELECT restocked_qty FROM return_items").fetchone()["restocked_qty"] in (0, None)
    assert db.execute("SELECT on_hand FROM products").fetchone()["on_hand"] == 4
    assert db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='return_restock_events'").fetchone()
    db.close()


def test_shelf_screens_are_bilingual_and_linked_from_returns(appmod, client):
    A = appmod
    hdr = _hdr(client, A, user="worker1", role="worker", name="Dana")
    cid, _sku, _bc = _seed(A, qty_received=1, on_hand=1)
    returns_page = client.get("/admin/returns").get_data(as_text=True)
    shelf_list = client.get("/admin/returns/shelf").get_data(as_text=True)
    shelf_case = client.get("/admin/returns/shelf/%d" % cid).get_data(as_text=True)
    assert client.get("/admin/returns").status_code == 200
    assert client.get("/admin/returns/shelf").status_code == 200
    assert client.get("/admin/returns/shelf/%d" % cid).status_code == 200
    for html in (returns_page, shelf_list, shelf_case):
        assert 'dir="ltr"' in html
        assert not re.search(r"[\u0590-\u05FF]", html)
    assert 'href="/admin/returns/shelf"' in returns_page
    assert "Put on shelf" in returns_page and "Poner en el estante" in returns_page
    assert "Devolver al estante" in returns_page
    for html in (shelf_list, shelf_case):
        assert "Put on shelf" in html and "Poner en el estante" in html
        assert "min-height:44px" in html
        assert 'id="goBtn"' in html
        assert "inputmode=\"none\"" in html or "inputmode='none'" in html or 'inputmode="none"' in html
    # the list endpoint only includes this return while a unit is still off the shelf
    q = client.get("/api/returns/to-shelf", headers=hdr).get_json()
    assert any(row["id"] == cid for row in q["returns"])
    _scan(client, hdr, cid, _bc)
    q2 = client.get("/api/returns/to-shelf", headers=hdr).get_json()
    assert all(row["id"] != cid for row in q2["returns"])


def test_host_cannot_restock(appmod, client):
    A = appmod
    with A.update_json(A.USERS_FILE) as users:
        users["host-shelf"] = {"password": "x", "role": "host", "name": "Host", "org": A.DEFAULT_ORG}
    hdr = _hdr(client, A, user="host-shelf", role="host", name="Host")
    cid, sku, bc = _seed(A, qty_received=1, on_hand=3)
    r = _scan(client, hdr, cid, bc)
    assert r.status_code == 403
    assert _on_hand(A, sku) == 3
