"""Cycle-93: a scanner sometimes injects one stray digit into a USPS/HAZMAT barcode, so the scan
doesn't match the stored 22-digit tracking. The shipment resolver recovers it by trying each
single-digit deletion as an EXACT tracking match — but only when it's unambiguous, so a garbled
scan can never open the wrong order. Also keeps the normal IMpb last-22 normalization working."""
import uuid


def _ship(c, tracking, label="HZ Live"):
    sid = "S" + uuid.uuid4().hex[:9]
    c.execute("""INSERT INTO shipments(shipment_id,status,platform,import_batch,import_label,tracking_code,buyer_name)
                 VALUES(?,'pending','tiktok','b',?,?,?)""", (sid, label, tracking, "Sara Lopez"))
    c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity) VALUES(?,?,?,?,1)",
              (sid, "O" + sid, "33", "$1 BEAUTY & PERFUMES 11/24 Part 1"))
    c.commit()
    return sid


def test_stray_digit_scan_still_finds_the_order(appmod, admin, sdb):
    c = sdb()
    trk = "9236290390475001511977"                 # the real 22-digit tracking
    sid = _ship(c, trk)
    c.close()
    scanned = "92362903904750015119977"             # HAZMAT scan with one extra '9' in the middle
    r = admin.get("/api/shipment/" + scanned).get_json()
    assert r["ok"] is True and r["shipment"]["shipment_id"] == sid


def test_impb_prefix_last22_still_works(appmod, admin, sdb):
    c = sdb()
    trk = "9400111202555842861981"
    sid = _ship(c, trk, label="TT Live")
    c.close()
    # USPS IMpb barcode = 420 + ZIP + the 22-digit tracking at the end
    r = admin.get("/api/shipment/" + "420" + "95476" + trk).get_json()
    assert r["ok"] is True and r["shipment"]["shipment_id"] == sid


def test_ambiguous_stray_digit_does_not_open_a_wrong_order(appmod, admin, sdb):
    """If deleting a digit from the scan could match TWO different stored trackings, resolve to
    NEITHER — never silently open one of two possible orders."""
    c = sdb()
    # Two stored trackings that are each a single-digit deletion of the SAME scan, and neither is
    # a contiguous substring of it — so only the deletion fallback could match, and it sees two.
    a = _ship(c, "9232903904750015119877")
    b = _ship(c, "9236203904750015119877")
    c.close()
    scanned = "92362903904750015119877"               # one deletion → a, another deletion → b
    r = admin.get("/api/shipment/" + scanned).get_json()
    assert r.get("ok") is False                       # ambiguous → not resolved (safe)
