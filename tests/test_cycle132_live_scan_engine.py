"""cycle-132: Live Scan numbering engine + endpoints.

The assistant stickers each product and scans it, building show_product_map (sticker→product) with
NO stock move (pre-pick). A per-show engine assigns the next number; TikTok caps a part at 1000 and
resets to 1 on the next part; Whatnot is one continuous part. Multi-scan assigns the same product to
a run of numbers.
"""
import uuid


def _show():
    return "LiveScan " + uuid.uuid4().hex[:6]


def _seed_product(sdb, barcode, on_hand=50):
    sku = "P-" + uuid.uuid4().hex[:5]
    c = sdb()
    c.execute("INSERT INTO products(sku,name,barcode,on_hand,updated_at) VALUES(?,?,?,?,datetime('now'))",
              (sku, "Perfume " + barcode[-4:], barcode, on_hand))
    c.commit(); c.close()
    return sku


def _bc():
    return "500" + str(uuid.uuid4().int)[:10]      # 13-digit barcode


def test_start_defaults(appmod, admin):
    d = admin.post("/api/live-scan/start", json={"show": _show(), "platform": "tiktok"}, headers=admin.csrf).get_json()
    assert d["ok"] and d["platform"] == "tiktok" and d["part"] == 1 and d["next_num"] == 1 and d["cap"] == 1000


def test_scan_assigns_sequential_numbers_no_stock_move(appmod, admin, sdb):
    show = _show(); bc = _bc(); sku = _seed_product(sdb, bc, on_hand=50)
    admin.post("/api/live-scan/start", json={"show": show, "platform": "tiktok"}, headers=admin.csrf)
    d1 = admin.post("/api/live-scan/scan", json={"show": show, "code": bc}, headers=admin.csrf).get_json()
    assert d1["ok"] and d1["number"] == 1 and d1["next_num"] == 2 and d1["product"]["sku"] == sku
    d2 = admin.post("/api/live-scan/scan", json={"show": show, "code": bc}, headers=admin.csrf).get_json()
    assert d2["number"] == 2 and d2["next_num"] == 3
    c = sdb()
    try:
        m = c.execute("SELECT product_sku FROM show_product_map WHERE import_label=? AND sticker_sku='1' AND part=1", (show,)).fetchone()
        oh = c.execute("SELECT on_hand FROM products WHERE sku=?", (sku,)).fetchone()["on_hand"]
    finally:
        c.close()
    assert m["product_sku"] == sku
    assert oh == 50                         # pre-pick: NO stock deducted


def test_multi_scan_range(appmod, admin, sdb):
    show = _show(); bc = _bc(); _seed_product(sdb, bc)
    admin.post("/api/live-scan/start", json={"show": show, "platform": "tiktok"}, headers=admin.csrf)
    admin.post("/api/live-scan/scan", json={"show": show, "code": bc}, headers=admin.csrf)  # #1, next=2
    d = admin.post("/api/live-scan/multi", json={"show": show, "code": bc, "to": 10}, headers=admin.csrf).get_json()
    assert d["ok"] and d["from"] == 2 and d["to"] == 10 and d["count"] == 9 and d["next_num"] == 11
    c = sdb()
    try:
        n = c.execute("SELECT COUNT(*) n FROM show_product_map WHERE import_label=? AND part=1", (show,)).fetchone()["n"]
    finally:
        c.close()
    assert n == 10                          # #1 + #2..#10


def test_multi_count_mode(appmod, admin, sdb):
    show = _show(); bc = _bc(); _seed_product(sdb, bc)
    admin.post("/api/live-scan/start", json={"show": show, "platform": "tiktok"}, headers=admin.csrf)
    d = admin.post("/api/live-scan/multi", json={"show": show, "code": bc, "count": 20}, headers=admin.csrf).get_json()
    assert d["from"] == 1 and d["to"] == 20 and d["next_num"] == 21


def test_finish_part_tiktok_resets(appmod, admin, sdb):
    show = _show(); bc = _bc(); _seed_product(sdb, bc)
    admin.post("/api/live-scan/start", json={"show": show, "platform": "tiktok"}, headers=admin.csrf)
    admin.post("/api/live-scan/scan", json={"show": show, "code": bc}, headers=admin.csrf)   # part1 #1
    d = admin.post("/api/live-scan/finish-part", json={"show": show}, headers=admin.csrf).get_json()
    assert d["ok"] and d["finished_part"] == 1 and d["part"] == 2 and d["next_num"] == 1
    # the same number can exist in part 2 (reset) as a different product
    d2 = admin.post("/api/live-scan/scan", json={"show": show, "code": bc}, headers=admin.csrf).get_json()
    assert d2["number"] == 1 and d2["part"] == 2


def test_finish_part_whatnot_continuous(appmod, admin, sdb):
    show = _show(); bc = _bc(); _seed_product(sdb, bc)
    admin.post("/api/live-scan/start", json={"show": show, "platform": "whatnot"}, headers=admin.csrf)
    admin.post("/api/live-scan/scan", json={"show": show, "code": bc}, headers=admin.csrf)   # #1, next=2
    d = admin.post("/api/live-scan/finish-part", json={"show": show}, headers=admin.csrf).get_json()
    assert d["part"] == 1 and d["next_num"] == 2 and d["cap"] is None       # no reset, no cap


def test_tiktok_multi_blocks_past_1000(appmod, admin, sdb):
    show = _show(); bc = _bc(); _seed_product(sdb, bc)
    admin.post("/api/live-scan/start", json={"show": show, "platform": "tiktok"}, headers=admin.csrf)
    d = admin.post("/api/live-scan/multi", json={"show": show, "code": bc, "to": 1001}, headers=admin.csrf).get_json()
    assert d["ok"] is False and "1000" in d["error"]


def test_undo_removes_last(appmod, admin, sdb):
    show = _show(); bc = _bc(); _seed_product(sdb, bc)
    admin.post("/api/live-scan/start", json={"show": show, "platform": "tiktok"}, headers=admin.csrf)
    admin.post("/api/live-scan/scan", json={"show": show, "code": bc}, headers=admin.csrf)   # #1, next=2
    d = admin.post("/api/live-scan/undo", json={"show": show}, headers=admin.csrf).get_json()
    assert d["ok"] and d["removed"] == 1 and d["next_num"] == 1
    c = sdb()
    try:
        n = c.execute("SELECT COUNT(*) n FROM show_product_map WHERE import_label=? AND sticker_sku='1' AND part=1", (show,)).fetchone()["n"]
    finally:
        c.close()
    assert n == 0


def test_scan_rejects_tracking(appmod, admin):
    show = _show()
    admin.post("/api/live-scan/start", json={"show": show, "platform": "tiktok"}, headers=admin.csrf)
    d = admin.post("/api/live-scan/scan", json={"show": show, "code": "9400111899223817206124"}, headers=admin.csrf).get_json()
    assert d["ok"] is False and d.get("is_tracking") is True
