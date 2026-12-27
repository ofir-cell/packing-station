"""cycle-126: a shipping tracking number must never become a catalog product.

Workers sometimes scan a shipping label (tracking number) into a product-barcode box, which used to
auto-create a junk "product" and inflate the catalog. A real product barcode is a UPC/EAN/GTIN
(8–14 digits); a tracking is 20+ digits / 1Z… / 92-95… (_looks_like_tracking). The guard blocks the
create at every scan entry point.
"""
import uuid

TRACK20 = "99887766554433221100"       # 20 digits  -> tracking
UPS     = "1Z999AA10123456784"         # 1Z + 16    -> tracking
USPS    = "9400111899223817206124"     # 22 digits  -> tracking


def _real_barcode():
    return "4" + uuid.uuid4().int.__str__()[:12]   # 13-digit EAN-like, never a tracking


def test_resolver_blocks_tracking(appmod, sdb):
    c = sdb()
    try:
        prod, created, src = appmod._resolve_or_create_product_by_barcode(c, TRACK20)
    finally:
        c.close()
    assert prod is None and created is False and src == "tracking"
    c = sdb()
    try:
        n = c.execute("SELECT COUNT(*) n FROM products WHERE barcode=? OR sku=?", (TRACK20, TRACK20)).fetchone()["n"]
    finally:
        c.close()
    assert n == 0            # nothing was created


def test_resolver_allows_real_barcode(appmod, sdb):
    code = _real_barcode()
    c = sdb()
    try:
        prod, created, src = appmod._resolve_or_create_product_by_barcode(c, code)
    finally:
        c.close()
    assert prod is not None and created is True      # a real GTIN still creates a stub


def test_receive_rejects_tracking(appmod, admin):
    r = admin.post("/api/receive", json={"sku": UPS, "qty": 1}, headers=admin.csrf).get_json()
    assert r["ok"] is False and "tracking" in r["error"].lower()


def test_receive_rejects_tracking_in_barcode_field(appmod, admin):
    r = admin.post("/api/receive", json={"sku": "ABC123", "qty": 1, "barcode": USPS},
                   headers=admin.csrf).get_json()
    assert r["ok"] is False


def test_product_save_rejects_tracking_barcode(appmod, admin):
    r = admin.post("/api/products", json={"name": "Thing", "barcode": TRACK20},
                   headers=admin.csrf).get_json()
    assert r["ok"] is False and "tracking" in r["error"].lower()


def test_product_save_allows_real_barcode(appmod, admin):
    r = admin.post("/api/products", json={"name": "Real", "barcode": _real_barcode()},
                   headers=admin.csrf).get_json()
    assert r["ok"] is True


def test_scanit_flags_tracking(appmod, admin):
    d = admin.get("/api/scanit/scan?code=" + USPS).get_json()
    assert d["found"] is False and d.get("is_tracking") is True
