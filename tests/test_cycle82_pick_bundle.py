"""Cycle-82: BUNDLE during picking — one sold sticker that is physically several products.
/api/pick/item/<id>/kit-add resolves (show,sticker,part) from the item; the FIRST scan becomes the
sticker's primary product (show_product_map) and marks it picked like a normal scan; EXTRA scans are
stored in show_kit so stock comes off every component at pack time. Re-scanning a known one is a no-op."""
import uuid


def _picker(client, A):
    with client.session_transaction() as s:
        s.update(user="worker1", role="worker", roles=["worker"], org=A.DEFAULT_ORG, name="Pam")
    client.set_cookie("csrf_token", "tok")
    return {"X-CSRF-Token": "tok"}


def _order(A, label, sticker, name):
    c = A.sdb(A.DEFAULT_ORG)
    sid = "S" + uuid.uuid4().hex[:10]
    c.execute("INSERT INTO shipments(shipment_id,status,platform,import_batch,import_label) "
              "VALUES(?,'pending','tiktok','b',?)", (sid, label))
    iid = c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity) "
                    "VALUES(?,?,?,?,1)", (sid, "O" + sid, sticker, name)).lastrowid
    # two real products with barcodes so no online lookup is needed
    c.execute("INSERT OR IGNORE INTO products(sku,name,barcode,on_hand,avg_cost) VALUES('K-A','Serum A','1110001',5,3.0)")
    c.execute("INSERT OR IGNORE INTO products(sku,name,barcode,on_hand,avg_cost) VALUES('K-B','Lip B','2220002',5,2.0)")
    c.commit(); c.close()
    return sid, iid


def test_first_scan_is_primary_and_picks_extra_goes_to_kit(appmod, client):
    A = appmod; hdr = _picker(client, A)
    label = "SUNDAY " + uuid.uuid4().hex[:5]
    sid, iid = _order(A, label, "638", "BEAUTY Mix Pull Part 1")

    # first component → primary, marks the sticker picked
    r1 = client.post("/api/pick/item/%d/kit-add" % iid, json={"code": "1110001"}, headers=hdr).get_json()
    assert r1["ok"] is True and r1["primary"] is True and r1["picked"] == 1

    # second component → kit line (not primary)
    r2 = client.post("/api/pick/item/%d/kit-add" % iid, json={"code": "2220002"}, headers=hdr).get_json()
    assert r2["ok"] is True and r2["primary"] is False and len(r2["components"]) == 1

    c = A.sdb(A.DEFAULT_ORG)
    it = c.execute("SELECT picked FROM shipment_items WHERE id=?", (iid,)).fetchone()
    assert it["picked"] == 1
    prim = c.execute("SELECT product_sku FROM show_product_map WHERE import_label=? AND sticker_sku='638' AND part=1",
                     (label,)).fetchone()
    assert prim["product_sku"] == "K-A"                         # first scan is the primary
    kit = c.execute("SELECT component_sku FROM show_kit WHERE import_label=? AND sticker_sku='638' AND part=1",
                    (label,)).fetchall()
    assert [k["component_sku"] for k in kit] == ["K-B"]          # extra is a kit component
    # picking never moves stock (that happens at pack)
    assert c.execute("SELECT COUNT(*) n FROM item_kit_depletions").fetchone()["n"] == 0
    c.close()


def test_rescanning_a_known_component_is_a_noop(appmod, client):
    A = appmod; hdr = _picker(client, A)
    label = "SUNDAY " + uuid.uuid4().hex[:5]
    sid, iid = _order(A, label, "12", "Mix Part 1")
    client.post("/api/pick/item/%d/kit-add" % iid, json={"code": "1110001"}, headers=hdr)   # primary K-A
    client.post("/api/pick/item/%d/kit-add" % iid, json={"code": "2220002"}, headers=hdr)   # kit K-B
    # re-scan the primary → duplicate, no kit row added
    dup1 = client.post("/api/pick/item/%d/kit-add" % iid, json={"code": "1110001"}, headers=hdr).get_json()
    assert dup1["duplicate"] is True
    # re-scan the existing component → duplicate too
    dup2 = client.post("/api/pick/item/%d/kit-add" % iid, json={"code": "2220002"}, headers=hdr).get_json()
    assert dup2["duplicate"] is True
    c = A.sdb(A.DEFAULT_ORG)
    n = c.execute("SELECT COUNT(*) n FROM show_kit WHERE import_label=? AND sticker_sku='12' AND part=1",
                  (label,)).fetchone()["n"]
    assert n == 1                                               # still just the one component
    c.close()


def test_kit_add_needs_a_code(appmod, client):
    A = appmod; hdr = _picker(client, A)
    sid, iid = _order(A, "L" + uuid.uuid4().hex[:4], "1", "X Part 1")
    r = client.post("/api/pick/item/%d/kit-add" % iid, json={"code": ""}, headers=hdr).get_json()
    assert r["ok"] is False
