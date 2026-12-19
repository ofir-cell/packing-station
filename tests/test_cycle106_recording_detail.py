"""cycle-106: Packing Videos — scanning a tracking shows the video PLUS every product picked for
that shipment (who picked / when) and a photo of any item that was photographed during picking.
"""
import uuid


def test_recording_detail_lists_items_pickers_and_photo(appmod, admin, sdb):
    tag = uuid.uuid4().hex[:5]
    sid = "pk-" + tag
    trk = "9400100000000000" + tag.rjust(6, "0")
    c = sdb()
    c.execute("""INSERT INTO shipments(shipment_id,tracking_code,status,import_label,picked_by,picked_at,packed_by,buyer_name)
                 VALUES(?,?,?,?,?,?,?,?)""",
              (sid, trk, "packed", "HERA Live", "Maria", "2026-12-18T04:10:00", "Sam", "A Buyer"))
    # a normal picked item, and a no-barcode item that was photographed
    c.execute("""INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,picked,picked_at)
                 VALUES(?,?,?,?,1,1,?)""", (sid, "O1", "SKU-A", "HERA BEAUTY #12 Part 1", "2026-12-18T04:11:00"))
    c.execute("""INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,picked,picked_at)
                 VALUES(?,?,?,?,1,1,?)""", (sid, "O1", "NB-" + tag, "Mystery item", "2026-12-18T04:12:00"))
    # the NB item has a saved photo in products.image_key
    c.execute("INSERT INTO products(sku,name,avg_cost,on_hand,image_key) VALUES(?,?,0,0,?)",
              ("NB-" + tag, "Mystery item", "stickers/" + tag + ".jpg"))
    c.commit(); c.close()

    r = admin.get("/api/recording-detail?tracking=" + trk)
    assert r.status_code == 200
    d = r.get_json()
    assert d["found"] is True and d["picked_by"] == "Maria" and d["packed_by"] == "Sam"
    its = {i["sku"]: i for i in d["items"]}
    assert len(its) == 2
    a = its["SKU-A"]
    assert a["picked"] is True and a["picked_at"].startswith("2026-12-18") and a["part"] == 1
    nb = its["NB-" + tag]
    assert nb["photo_url"] and "/bundle-photo/" in nb["photo_url"]   # photographed item shows its picture


def test_recording_detail_finds_nobarcode_pick_photo(appmod, admin, sdb):
    """A no-barcode item photographed during picking stores its photo in show_product_map
    (keyed by show+sticker+part), NOT on the product — recording-detail must still surface it."""
    tag = uuid.uuid4().hex[:5]
    sid = "pp-" + tag
    trk = "9400122222222222" + tag.rjust(6, "0")[:6]
    show = "HERA Live " + tag
    c = sdb()
    c.execute("INSERT INTO shipments(shipment_id,tracking_code,status,import_label) VALUES(?,?,?,?)",
              (sid, trk, "packed", show))
    c.execute("""INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,picked,picked_at)
                 VALUES(?,?,?,?,1,1,?)""", (sid, "O1", "36", "$1 BEAUTY & PERFUMES 12/13 PART 3", "2026-12-17T01:34:00"))
    c.execute("""INSERT INTO show_product_map(import_label,sticker_sku,part,product_sku,depleted_qty,photo_url)
                 VALUES(?,?,?,?,0,?)""", (show, "36", 3, "", "stickers/" + tag + ".jpg"))
    c.commit(); c.close()
    d = admin.get("/api/recording-detail?tracking=" + trk).get_json()
    it = d["items"][0]
    assert it["photographed"] is True
    assert "/live-photo" in it["photo_url"] and "part=3" in it["photo_url"]


def test_recording_detail_resolves_by_impb_and_missing(appmod, admin, sdb):
    tag = uuid.uuid4().hex[:5]
    sid = "pk2-" + tag
    trk = "9400111111111111" + tag.rjust(6, "0")[:6]
    c = sdb()
    c.execute("INSERT INTO shipments(shipment_id,tracking_code,status) VALUES(?,?,?)", (sid, trk, "packed"))
    c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,picked) VALUES(?,?,?,?,1,1)",
              (sid, "O1", "S1", "Thing"))
    c.commit(); c.close()
    # IMpb: a longer barcode whose last 22 digits are the tracking still resolves.
    assert len(trk) >= 22
    r = admin.get("/api/recording-detail?tracking=420900" + trk)   # service+zip prefix + tracking
    assert r.get_json()["found"] is True
    # Unknown code → found False, no error.
    r2 = admin.get("/api/recording-detail?tracking=NOPE" + tag)
    assert r2.status_code == 200 and r2.get_json()["found"] is False
