"""Cycle-82: BUNDLE during picking — one sold sticker that is physically several products.
/api/pick/item/<id>/kit-add resolves (show,sticker,part) from the item; the FIRST scan becomes the
sticker's primary product (show_product_map) and marks it picked like a normal scan; EXTRA scans are
stored in show_kit, and each comes off stock as it is scanned. Re-scanning a known one is a no-op."""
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
    # both products left the shelf with the scans: the first on the line, the extra one beside it
    assert c.execute("SELECT depleted_sku FROM shipment_items WHERE id=?", (iid,)).fetchone()["depleted_sku"] == "K-A"
    assert [r["sku"] for r in c.execute("SELECT sku FROM item_kit_depletions WHERE item_id=?", (iid,))] == ["K-B"]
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


def test_bundle_mixes_scan_and_no_barcode_photo(appmod, client):
    """Cycle-83: the real scenario — scan one, photograph a no-barcode one, scan a third, then Done."""
    import io
    A = appmod; hdr = _picker(client, A)
    label = "SUNDAY " + uuid.uuid4().hex[:5]
    sid, iid = _order(A, label, "638", "BEAUTY Mix Pull Part 1")

    # 1) scan a product → primary
    r1 = client.post("/api/pick/item/%d/kit-add" % iid, json={"code": "1110001"}, headers=hdr).get_json()
    assert r1["ok"] and r1["primary"] is True

    # 2) a no-barcode product → photograph it into the SAME sticker (extra component)
    data = {"file": (io.BytesIO(b"\xff\xd8\xffjpg"), "p.jpg")}
    r2 = client.post("/api/pick/item/%d/kit-photo" % iid, data=data, headers=hdr,
                     content_type="multipart/form-data").get_json()
    assert r2["ok"] and r2["primary"] is False and (r2["component"]["sku"] or "").startswith("NB-")

    # 3) scan a third product → another kit component
    r3 = client.post("/api/pick/item/%d/kit-add" % iid, json={"code": "2220002"}, headers=hdr).get_json()
    assert r3["ok"] and r3["primary"] is False

    c = A.sdb(A.DEFAULT_ORG)
    assert c.execute("SELECT picked FROM shipment_items WHERE id=?", (iid,)).fetchone()["picked"] == 1
    kit = c.execute("SELECT component_sku FROM show_kit WHERE import_label=? AND sticker_sku='638' AND part=1",
                    (label,)).fetchall()
    skus = [k["component_sku"] for k in kit]
    assert "K-B" in skus and any(s.startswith("NB-") for s in skus) and len(skus) == 2   # photo + third scan
    prim = c.execute("SELECT product_sku FROM show_product_map WHERE import_label=? AND sticker_sku='638' AND part=1",
                     (label,)).fetchone()
    assert prim["product_sku"] == "K-A"               # first scan stays the primary
    c.close()


def test_reopen_bundle_shows_existing_and_adds_more(appmod, client):
    """Cycle-84: finish a bundle, then re-open it and add a product you missed."""
    A = appmod; hdr = _picker(client, A)
    label = "SUNDAY " + uuid.uuid4().hex[:5]
    sid, iid = _order(A, label, "700", "Mix Part 1")
    client.post("/api/pick/item/%d/kit-add" % iid, json={"code": "1110001"}, headers=hdr)   # primary K-A
    # GET the kit to re-open — sees the primary already there
    g = client.get("/api/pick/item/%d/kit" % iid, headers=hdr).get_json()
    assert g["ok"] and g["primary"]["sku"] == "K-A" and len(g["items"]) == 1
    # add the missed product
    r = client.post("/api/pick/item/%d/kit-add" % iid, json={"code": "2220002"}, headers=hdr).get_json()
    assert r["ok"] and r["primary"] is False
    g2 = client.get("/api/pick/item/%d/kit" % iid, headers=hdr).get_json()
    assert len(g2["items"]) == 2 and g2["components"][0]["sku"] == "K-B"


def test_nb_bundle_component_surfaces_in_gaps_and_can_be_named(appmod, client):
    """Cycle-84: a no-barcode bundle component appears in After-Live Cleanup and gets a name + cost."""
    import io
    A = appmod; hdr = _picker(client, A)
    label = "SUNDAY " + uuid.uuid4().hex[:5]
    sid, iid = _order(A, label, "800", "Mix Part 1")
    client.post("/api/pick/item/%d/kit-add" % iid, json={"code": "1110001"}, headers=hdr)     # primary
    data = {"file": (io.BytesIO(b"\xff\xd8\xffjpg"), "p.jpg")}
    r = client.post("/api/pick/item/%d/kit-photo" % iid, data=data, headers=hdr,
                    content_type="multipart/form-data").get_json()
    nb = r["component"]["sku"]
    # it shows up as a bundle_component gap with a photo
    g = client.get("/api/live/gaps?show=" + label).get_json()
    comp = [x for x in g["gaps"] if x.get("kind") == "bundle_component" and x["component_sku"] == nb]
    assert comp and comp[0]["has_photo"] is True and "/bundle-photo/" in comp[0]["photo_view_url"]
    # name + cost it
    a = client.post("/api/live/kit-component-assign",
                    json={"component_sku": nb, "name": "Loose Lip Oil", "cost": "2.50"}, headers=hdr).get_json()
    assert a["ok"]
    c = A.sdb(A.DEFAULT_ORG)
    p = c.execute("SELECT name, avg_cost FROM products WHERE sku=?", (nb,)).fetchone()
    assert p["name"] == "Loose Lip Oil" and abs(p["avg_cost"] - 2.5) < 0.001
    c.close()


def test_bundle_first_item_is_no_barcode_photo(appmod, client):
    """If the FIRST thing in the bundle has no barcode, its photo becomes the sticker's primary and picks it."""
    import io
    A = appmod; hdr = _picker(client, A)
    label = "SUNDAY " + uuid.uuid4().hex[:5]
    sid, iid = _order(A, label, "40", "Mystery Part 1")
    data = {"file": (io.BytesIO(b"\xff\xd8\xffjpg"), "p.jpg")}
    r = client.post("/api/pick/item/%d/kit-photo" % iid, data=data, headers=hdr,
                    content_type="multipart/form-data").get_json()
    assert r["ok"] and r["primary"] is True and r["picked"] == 1 and "/live-photo" in (r["photo_view_url"] or "")
    c = A.sdb(A.DEFAULT_ORG)
    m = c.execute("SELECT product_sku, photo_url FROM show_product_map WHERE import_label=? AND sticker_sku='40' AND part=1",
                  (label,)).fetchone()
    assert m and m["photo_url"] and (m["product_sku"] or "") == ""   # primary no-barcode photo, no product bound
    c.close()
