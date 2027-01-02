"""cycle-126: a shipping tracking number must never become a catalog product.

A real product barcode is a UPC/EAN/GTIN (8-14 digits); a tracking is 20+ digits / 1Z… / 92-95…
(_looks_like_tracking). The guard blocks the create at every scan entry point.
"""
import uuid


def _trk():
    """A unique, tracking-shaped code (>= 20 digits) so tests never collide on a shared DB."""
    return "99" + str(uuid.uuid4().int)[:22]


def _real_barcode():
    return "4" + str(uuid.uuid4().int)[:12]        # 13-digit EAN-like, never a tracking


def test_detector_patterns(appmod):
    f = appmod._looks_like_tracking
    assert f("99887766554433221100")               # 20 digits
    assert f("1Z999AA10123456784")                 # UPS
    assert f("9400111899223817206124")             # USPS IMpb
    assert not f("3614270561634")                  # 13-digit EAN = a real barcode
    assert not f("0194")                           # short internal SKU


def test_resolver_blocks_tracking(appmod, sdb):
    code = _trk()
    c = sdb()
    try:
        prod, created, src = appmod._resolve_or_create_product_by_barcode(c, code)
        n = c.execute("SELECT COUNT(*) n FROM products WHERE barcode=? OR sku=?", (code, code)).fetchone()["n"]
    finally:
        c.close()
    assert prod is None and created is False and src == "tracking"
    assert n == 0                                   # nothing was created for this tracking code


def test_resolver_allows_real_barcode(appmod, sdb):
    c = sdb()
    try:
        prod, created, src = appmod._resolve_or_create_product_by_barcode(c, _real_barcode())
    finally:
        c.close()
    assert prod is not None and created is True      # a real GTIN still creates a stub


def test_receive_rejects_tracking(appmod, admin):
    r = admin.post("/api/receive", json={"sku": _trk(), "qty": 1}, headers=admin.csrf).get_json()
    assert r["ok"] is False and "tracking" in r["error"].lower()


def test_receive_rejects_tracking_in_barcode_field(appmod, admin):
    r = admin.post("/api/receive", json={"sku": "ABC123", "qty": 1, "barcode": _trk()},
                   headers=admin.csrf).get_json()
    assert r["ok"] is False


def test_product_save_rejects_tracking_barcode(appmod, admin):
    r = admin.post("/api/products", json={"name": "Thing", "barcode": _trk()},
                   headers=admin.csrf).get_json()
    assert r["ok"] is False and "tracking" in r["error"].lower()


def test_product_save_allows_real_barcode(appmod, admin):
    r = admin.post("/api/products", json={"name": "Real", "barcode": _real_barcode()},
                   headers=admin.csrf).get_json()
    assert r["ok"] is True


def test_scanit_flags_tracking(appmod, admin):
    d = admin.get("/api/scanit/scan?code=" + _trk()).get_json()
    assert d["found"] is False and d.get("is_tracking") is True
