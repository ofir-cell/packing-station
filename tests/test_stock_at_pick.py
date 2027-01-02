"""Stock leaves the shelf when the picker scans it, once per unit, whatever happens before or after:
a second scan, the pack, an undo, a cancellation, a bundle, a late name, a second upload, and the
orders that were picked before this rule existed. Plus what an invoice puts in, and at which cost."""
import io, uuid
from types import SimpleNamespace
import pytest
from test_csv_partial_cancel import _as as _login, _imp, _row

BC = "0361234%05d"


@pytest.fixture
def w(appmod, client):
    """A small warehouse: one show, products with barcodes, orders with one sticker each."""
    return Warehouse(appmod, client)


class Warehouse:
    n = 0

    def __init__(self, A, client):
        self.A, self.client, self.t = A, client, uuid.uuid4().hex[:6]
        self.hdr = _login(client, A); self.show = "Show " + self.t

    def q(self, sql, *a):
        c = self.A.sdb(self.A.DEFAULT_ORG)
        try: r = c.execute(sql, a).fetchall(); c.commit(); return r
        finally: c.close()

    def do(self, fn, *a):
        c = self.A.sdb(self.A.DEFAULT_ORG)
        try: r = getattr(self.A, fn)(c, *a); c.commit(); return r
        finally: c.close()

    def product(self, k, on_hand=100, cost=5.0):
        Warehouse.n += 1; bc = BC % Warehouse.n
        self.q("INSERT INTO products(sku,name,barcode,on_hand,avg_cost) VALUES(?,?,?,?,?)", k + self.t, "Product " + k, bc, on_hand, cost)
        return bc

    def order(self, sticker, qty=1, status="pending", show=None, sid=None):
        sid = sid or "B" + uuid.uuid4().hex[:10]
        self.q("INSERT OR IGNORE INTO shipments(shipment_id,status,platform,import_batch,import_label) VALUES(?,?,'tiktok','csv',?)", sid, status, show or self.show)
        self.q("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity) VALUES(?,?,?,'Beauty Live',?)", sid, "O" + sid, sticker, qty)
        return sid

    def line(self, sid, n=0): return self.q("SELECT id FROM shipment_items WHERE shipment_id=? ORDER BY id", sid)[n]["id"]
    def post(self, url, **j): return self.client.post(url, json=j, headers=self.hdr).get_json()
    def scan(self, sid, code, n=0, **j): return self.post("/api/pick/item/%d/scan" % self.line(sid, n), code=code, **j)
    def left(self, k): return self.q("SELECT on_hand FROM products WHERE sku=?", k + self.t)[0]["on_hand"]
    def match(self, sticker, k): self.q("INSERT OR REPLACE INTO show_product_map(import_label,sticker_sku,part,product_sku) VALUES(?,?,0,?)", self.show, sticker, k + self.t)

    def pack(self, sid):
        self.q("UPDATE shipments SET status='packed', packed_by='Pat' WHERE shipment_id=?", sid)
        self.do("_deplete_stock_for", sid)

    def check(self, k, start=100):
        """The stock history tells the same story as the number on the screen."""
        r = self.q("SELECT COALESCE(SUM(qty),0) s FROM stock_moves WHERE sku=?", k + self.t)[0]["s"]
        assert start + r == self.left(k)


def test_one_scan_takes_one_and_nothing_after_it_takes_more(w):
    a = w.product("A"); s = w.order("1")
    assert w.scan(s, a)["ok"] and w.left("A") == 99
    assert w.scan(s, a)["ok"] and w.left("A") == 99                                # the same line again
    assert w.post("/api/pick/complete/" + s)["ok"] and w.left("A") == 99
    w.pack(s); w.pack(s)
    assert w.left("A") == 99; w.check("A")
    m = w.q("SELECT note,moved_by FROM stock_moves WHERE sku=?", "A" + w.t)
    assert [x["note"] for x in m] == ["sale picked (%s)" % w.show] and m[0]["moved_by"] == "admin"


def test_a_line_of_three_takes_three(w):
    a = w.product("A"); s = w.order("1", qty=3)
    w.scan(s, a); assert w.left("A") == 97; w.pack(s); assert w.left("A") == 97


def test_unticking_puts_it_back(w):
    a = w.product("A"); s = w.order("1"); w.scan(s, a)
    assert w.post("/api/pick/item/%d/toggle" % w.line(s))["picked"] == 0 and w.left("A") == 100
    assert w.post("/api/pick/item/%d/toggle" % w.line(s))["picked"] == 1 and w.left("A") == 99      # still matched
    w.check("A")


def test_scanning_another_product_moves_the_unit(w):
    a, b = w.product("A"), w.product("B"); s = w.order("1"); w.scan(s, a)
    assert w.scan(s, b)["mismatch"] and (w.left("A"), w.left("B")) == (99, 100)
    assert w.scan(s, b, override=True)["ok"] and (w.left("A"), w.left("B")) == (100, 99)


def test_orders_picked_before_the_switch_come_off_at_the_pack_once(w):
    """Under the old rule a picked box had taken nothing yet. Nothing jumps when the rule changes."""
    w.product("A"); w.match("1", "A"); s = w.order("1", status="picked")
    w.q("UPDATE shipment_items SET picked=1 WHERE shipment_id=?", s)
    assert w.left("A") == 100
    w.pack(s); w.pack(s); assert w.left("A") == 99
    old = w.order("1", status="packed"); w.q("UPDATE shipment_items SET depleted_qty=1, depleted_sku=? WHERE shipment_id=?", "A" + w.t, old)
    w.pack(old); assert w.left("A") == 99                                         # packed and deducted before: untouched


def test_a_stock_problem_never_stops_the_picker(w, monkeypatch):
    a = w.product("A"); s = w.order("1"); real = w.A._record_stock_move
    monkeypatch.setattr(w.A, "_record_stock_move", lambda *x, **k: (_ for _ in ()).throw(RuntimeError("disk full")))
    assert w.scan(s, a)["ok"] and w.left("A") == 100
    assert w.q("SELECT picked FROM shipment_items WHERE id=?", w.line(s))[0]["picked"] == 1
    monkeypatch.setattr(w.A, "_record_stock_move", real)
    w.pack(s); assert w.left("A") == 99                                           # the pack makes up for it


# ── cancelled and undone ──

def test_cancelled_after_the_pick_goes_back(w):
    t = w.t; a, b = w.product("A"), w.product("B")
    _imp(w.client, w.hdr, [_row(t, "O1", "P1", "1"), _row(t, "O2", "P2", "2")], w.show)
    w.scan("P1" + t, a); w.scan("P2" + t, b); assert (w.left("A"), w.left("B")) == (99, 99)
    for _ in range(2): _imp(w.client, w.hdr, [_row(t, "O1", "P1", "1", status="Cancelled", reason="Changed mind")], w.show, kind="cancellations", force=True)
    assert (w.left("A"), w.left("B")) == (100, 99); w.check("A")


def test_an_issue_that_ends_in_a_cancel_goes_back_and_a_retry_does_not(w):
    a = w.product("A"); s, r = w.order("1"), w.order("2")
    for x in (s, r): w.scan(x, a); w.post("/api/pick/issue/" + x, reason="broken")
    assert w.left("A") == 98
    w.post("/api/pick/resolve/" + s, action="cancel"); w.post("/api/pick/resolve/" + r, action="retry")
    assert w.left("A") == 99; w.pack(r); assert w.left("A") == 99


def test_undoing_the_pack_keeps_it_picked_and_a_full_reset_does_not(w):
    a = w.product("A"); s = w.order("1"); w.scan(s, a); w.pack(s)
    assert w.post("/api/shipment/%s/revert" % s, to="picked")["ok"] and w.left("A") == 99
    assert w.post("/api/shipment/%s/revert" % s, to="pending")["ok"] and w.left("A") == 100
    w.scan(s, a); w.pack(s); assert w.left("A") == 99; w.check("A")


def test_uploading_the_show_again_changes_nothing_and_a_line_that_is_gone_goes_back(w):
    t = w.t; a, b = w.product("A"), w.product("B"); rows = [_row(t, "O1", "P1", "1"), _row(t, "O1", "P1", "2")]
    _imp(w.client, w.hdr, rows, w.show); p = "P1" + t
    w.scan(p, a, 0); w.scan(p, b, 1)
    for _ in range(2): _imp(w.client, w.hdr, rows, w.show, force=True)
    assert (w.left("A"), w.left("B")) == (99, 99)
    _imp(w.client, w.hdr, rows[:1], w.show, force=True)
    assert (w.left("A"), w.left("B")) == (99, 100)
    w.pack(p); assert (w.left("A"), w.left("B")) == (99, 100); w.check("B")


def _tt(t, status="AWAITING_SHIPMENT"):
    return {"id": "TO" + t, "status": status, "packages": [{"id": "TP" + t}], "recipient_address": {"full_address": "1 Main"},
            "line_items": [{"id": "L", "seller_sku": "1", "sku_id": "1", "product_name": "Beauty Live", "sale_price": "5", "package_id": "TP" + t}]}


def test_tiktok_sync_keeps_it_off_and_a_cancel_there_puts_it_back(w):
    a = w.product("A"); w.do("_tt_apply_order", _tt(w.t), w.show); w.scan("TP" + w.t, a)
    w.do("_tt_apply_order", _tt(w.t), w.show); assert w.left("A") == 99
    for _ in range(2): w.do("_tt_apply_order", _tt(w.t, "CANCELLED"), w.show)
    assert w.left("A") == 100
    w.do("_tt_apply_order", _tt(w.t), w.show); w.do("_tt_apply_order", _tt(w.t), w.show)      # the buyer took the cancel back
    assert w.left("A") == 99; w.check("A")


def test_deleting_a_wrong_upload_returns_what_never_left(w, monkeypatch):
    a = w.product("A"); s, p = w.order("1"), w.order("2"); w.scan(s, a); w.scan(p, a); w.pack(p)
    monkeypatch.setattr(w.A, "_manager_pin_set", lambda: True); monkeypatch.setattr(w.A, "_verify_manager_pin", lambda pin: True)
    assert w.post("/api/shows/delete", label=w.show, pin="1")["ok"] and w.left("A") == 99


# ── bundles ──

def test_every_product_of_a_bundle_comes_off_the_first_one_too(w):
    a, b = w.product("A"), w.product("B"); s = w.order("1"); u = "/api/pick/item/%d/kit-add" % w.line(s)
    w.post(u, code=a); assert w.left("A") == 99
    w.post(u, code=b); w.post(u, code=b); w.post(u, code=a)
    w.post("/api/pick/complete/" + s); w.pack(s); assert (w.left("A"), w.left("B")) == (99, 99)
    w.post("/api/live/kit/remove", show=w.show, sticker="1", component_sku="B" + w.t); assert (w.left("A"), w.left("B")) == (99, 100)
    w.post("/api/shipment/%s/revert" % s, to="pending"); assert w.left("A") == 100
    w.check("A"); w.check("B")


def test_a_bundle_survives_a_second_upload_a_rename_and_a_cancel(w):
    t = w.t; a, b = w.product("A"), w.product("B"); rows = [_row(t, "O1", "P1", "1")]; p = "P1" + t
    _imp(w.client, w.hdr, rows, w.show)
    for code in (a, b): w.post("/api/pick/item/%d/kit-add" % w.line(p), code=code)
    _imp(w.client, w.hdr, rows, w.show, force=True); w.do("_deplete_stock_for", p); assert (w.left("A"), w.left("B")) == (99, 99)
    new = "New " + t; assert w.post("/api/shows/rename", label=w.show, name=new)["ok"]
    w.do("_deplete_stock_for", p); assert (w.left("A"), w.left("B")) == (99, 99)
    _imp(w.client, w.hdr, [_row(t, "O1", "P1", "1", status="Cancelled", reason="x")], new, kind="cancellations", force=True)
    assert (w.left("A"), w.left("B")) == (100, 100)


def test_naming_a_photographed_bundle_item_moves_its_unit(w):
    a = w.product("A"); w.product("B"); s = w.order("1"); i = w.line(s)
    w.post("/api/pick/item/%d/kit-add" % i, code=a)
    nb = w.client.post("/api/pick/item/%d/kit-photo" % i, data={"file": (io.BytesIO(b"\xff\xd8\xffjpg"), "p.jpg")}, headers=w.hdr,
                       content_type="multipart/form-data").get_json()["component"]["sku"]
    assert w.q("SELECT on_hand FROM products WHERE sku=?", nb)[0]["on_hand"] == -1
    w.q("UPDATE products SET name=? WHERE sku=?", "Oil " + w.t, "B" + w.t)
    w.post("/api/live/kit-component-assign", component_sku=nb, name="Oil " + w.t)
    assert w.left("B") == 99 and not w.q("SELECT 1 FROM products WHERE sku=?", nb)


# ── no barcode, named later ──

def test_naming_one_item_in_cleanup_does_not_stop_the_rest_of_the_show(w):
    a = w.product("A"); first, nobc, later = w.order("1"), w.order("77"), w.order("2")
    w.scan(first, a); w.post("/api/pick/item/%d/skip" % w.line(nobc)); not_yet = w.order("77")
    r = w.post("/api/live/sticker-assign", show=w.show, sticker="77", part=0, qty=1, name="Mystery " + w.t, cost=3)
    oh = lambda: w.q("SELECT on_hand FROM products WHERE sku=?", r["sku"])[0]["on_hand"]
    assert r["ok"] and oh() == -1                                                 # the one that left; the other is still here
    w.post("/api/pick/item/%d/skip" % w.line(not_yet)); assert oh() == -2
    w.scan(later, a); assert w.left("A") == 98                                    # this used to stay at 99
    for s in (first, nobc, later, not_yet): w.pack(s)
    assert w.do("_reconcile_live_with_csv", w.show) is None and (w.left("A"), oh()) == (98, -2)
    assert w.q("SELECT SUM(qty*unit_cost) c FROM live_sales WHERE import_label=?", w.show)[0]["c"] == 3      # its cost still counts in the show's profit
    w.post("/api/live/undo", show=w.show); assert oh() == -2


def test_a_typed_cost_is_not_a_product(w):
    s = w.order("5"); w.post("/api/pick/item/%d/skip" % w.line(s))
    w.post("/api/live/cost-only", show=w.show, sticker="5", part=0, unit_cost=2); w.pack(s)
    assert not w.q("SELECT 1 FROM stock_moves WHERE sku LIKE 'NOBC-%' AND note LIKE ?", "%" + w.show + "%")


def test_shows_switched_to_live_by_an_old_cleanup_count_again(w):
    a = w.product("A"); w.product("N", 50); w.match("77", "N"); done, s = w.order("77", status="packed"), w.order("1")
    add = lambda show, when, price, sticker: w.q("""INSERT INTO live_sales(import_label,sticker_sku,part,product_sku,qty,unit_cost,unit_price,sold_at)
                                                    VALUES(?,?,0,?,1,3,?,?)""", show, sticker, "N" + w.t, price, when)
    add(w.show, "2026-12-27T10:00:00", 0, "77")
    for other, when, price, st in (("old", "2026-11-01T10:00:00", 0, "1"), ("priced", "2026-12-27T10:00:00", 9, "1"), ("nosticker", "2026-12-27T10:00:00", 0, "")):
        add(other + w.t, when, price, st)
    add("trued" + w.t, "2026-12-27T10:00:00", 0, "1"); w.q("INSERT INTO live_reconcile(import_label,product_sku,applied_extra) VALUES(?,?,0)", "trued" + w.t, "N" + w.t)
    for _ in range(2): w.do("_tag_old_cleanup_rows")
    live = lambda show: w.do("_show_is_live", show)
    assert [live(x + w.t) for x in ("old", "priced", "nosticker", "trued")] == [True] * 4 and not live(w.show)
    assert w.left("N") == 50                                                      # tagging moves nothing
    w.pack(done); assert w.left("N") == 50                                        # its row took that unit already
    w.scan(s, a); assert w.left("A") == 99


def test_a_show_scanned_live_is_left_to_the_live_scans(w):
    a = w.product("A"); early, s = w.order("1"), w.order("2"); w.scan(early, a); assert w.left("A") == 99
    w.post("/api/live/scan", show=w.show, sticker="2", part=0, code=a, qty=1); assert w.left("A") == 98
    w.scan(s, a); w.pack(s); w.pack(early); assert w.left("A") == 98
    for _ in range(2): w.do("_reconcile_live_with_csv", w.show)
    assert w.left("A") == 98                                                      # 2 sold: one by the pick, one by the live scan


def test_a_match_after_the_pick_still_takes_it(w):
    a = w.product("A"); s = w.order("9"); w.post("/api/pick/item/%d/skip" % w.line(s)); assert w.left("A") == 100
    w.post("/api/preshow/map", show=w.show, sticker="9", part=0, code=a); assert w.left("A") == 99
    w.client.delete("/api/preshow/map", json={"show": w.show, "sticker": "9", "part": 0}, headers=w.hdr); assert w.left("A") == 100


def test_recount_from_orders_agrees(w):
    a, b = w.product("A"), w.product("B"); s, p, k, x = (w.order(str(i)) for i in range(1, 5))
    w.scan(s, a); w.scan(p, a); w.pack(p)
    for code in (a, b): w.post("/api/pick/item/%d/kit-add" % w.line(k), code=code)
    w.scan(x, a); w.post("/api/pick/item/%d/toggle" % w.line(x))
    before = (w.left("A"), w.left("B")); assert before == (97, 99)
    for _ in range(2):
        with w.A.app.test_request_context(): w.do("_resync_inventory")
        assert (w.left("A"), w.left("B")) == before


def test_the_check_from_scans_agrees_with_the_pick(w):
    """The real app writes the logs, the stock check reads them: same answer, and it changes nothing."""
    with w.A.app.test_request_context(): w.product("A", 0); w.do("_receive_stock", "A" + w.t, 50, 2); w.product("B", 0); w.do("_receive_stock", "B" + w.t, 50, 2)
    a, b = (w.q("SELECT barcode FROM products WHERE sku=?", k + w.t)[0]["barcode"] for k in "AB")
    s, p, k, gone = (w.order(str(i)) for i in range(1, 4 + 1)); un = w.order("9", status="packed")
    w.scan(s, a); w.scan(s, a); w.scan(p, a); w.pack(p)
    for code in (a, b): w.post("/api/pick/item/%d/kit-add" % w.line(k), code=code)
    def row(x, url="/api/inventory/rebuild"):
        d = w.client.get(url).get_json(); assert d["ok"]; return {r["sku"]: r for r in d["rows"]}.get(x + w.t), d
    for x, n in (("A", 3), ("B", 1)):
        r, d = row(x); assert (r["in"], r["out"], r["calc"], r["today"], r["why"]) == (50, n, 50 - n, 50 - n, []) and w.left(x) == 50 - n
    assert d["total"]["unknown"] >= 1
    w.q("UPDATE shipments SET import_label='Old' || ? WHERE shipment_id=?", w.t, gone); w.q("INSERT INTO order_events(shipment_id,action) VALUES(?,'packed')", p)
    w.q("DELETE FROM shipment_items WHERE shipment_id=?", p); w.q("DELETE FROM shipments WHERE shipment_id=?", p)      # its show was deleted
    w.q("DELETE FROM show_product_map WHERE import_label=? AND sticker_sku='2'", w.show)
    r, d = row("A"); assert r["out"] == 3 and r["calc"] == 47 and d["total"]["deleted_boxes"] >= 1


# ── what comes in ──

def test_cost_of_what_comes_in(w):
    with w.A.app.test_request_context():
        for k, oh, cost, qty, at, want in (("A", 10, 2, 10, 4, (20, 3.0)), ("B", -8, 0, 10, 4, (2, 4.0)), ("C", 20, 0, 10, 4, (30, 4.0)),
                                           ("D", -8, 6, 10, 4, (2, 4.0)), ("E", 10, 5, 10, 0, (20, 5.0)), ("F", 0, 0, 3, 1.5, (3, 1.5))):
            w.product(k, oh, cost); assert w.do("_receive_stock", k + w.t, qty, at) == want, k


def test_a_set_shares_its_cost_between_its_pieces(w):
    for mode, want in (("same", [(12, 2.5)]), ("diff", [(3, 2.5)] * 4)):
        po = w.post("/api/products/import-pdf/to-po", items=[{"name": "Set " + w.t, "store_sku": "S%s%s" % (mode, w.t), "qty": 3, "unit_cost": 10}])["po_id"]
        item = w.q("SELECT id FROM po_items WHERE po_id=?", po)[0]["id"]
        kids = w.post("/api/po/%d/line/%d/set" % (po, item), units=4, mode=mode)["children"]; w.post("/api/po/%d/approve" % po)
        assert [tuple(w.q("SELECT on_hand,avg_cost FROM products WHERE sku=?", k["sku"])[0]) for k in kids] == want


def _confirm(w, *items, **k): return w.post("/api/products/import-pdf/confirm", items=list(items), mode=k.get("mode", "add"))


def test_an_invoice_says_what_went_in_and_what_did_not(w):
    bc = BC % 90001
    d = _confirm(w, {"name": "Oil", "supplier_sku": "S1" + w.t, "qty": 12, "unit_cost": 2}, {"name": "Mask", "barcode": bc, "qty": 5, "unit_cost": 1},
                 {"name": "No number", "supplier_sku": "S3" + w.t, "qty": 0})
    assert d["units"] == 17 and d["no_qty"] == ["No number"] and d["no_barcode"] == ["Oil", "No number"]


def test_goods_go_onto_the_product_a_scan_already_made(w):
    code = BC % 90002; s = w.order("1"); w.scan(s, code)                          # unknown barcode: the scan makes the product
    n = lambda: w.q("SELECT COUNT(*) n, SUM(on_hand) oh, MAX(avg_cost) c FROM products WHERE barcode=?", code)[0]
    assert tuple(n())[:2] == (1, -1)
    _confirm(w, {"name": "Blush", "supplier_sku": "S9" + w.t, "barcode": code, "qty": 10, "unit_cost": 4}); assert tuple(n()) == (1, 9, 4.0)


def test_replacing_the_quantity_leaves_a_trace(w):
    w.product("A", 40); _confirm(w, {"name": "A", "store_sku": "A" + w.t, "qty": 25, "unit_cost": 3}, mode="replace")
    assert w.left("A") == 25; w.check("A", 40)


@pytest.mark.parametrize("stop,ok", [("end_turn", True), ("max_tokens", False)])
def test_a_long_invoice_is_read_whole_or_refused_whole(w, monkeypatch, stop, ok):
    lines = ",".join('{"name":"P%d","supplier_sku":"X%d","upc":"","qty":1,"unit_cost":1}' % (i, i) for i in range(120)); asked = []
    def create(**k): asked.append(k["max_tokens"]); return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text="[" + lines + "]")])
    monkeypatch.setattr(w.A, "anthropic_client", SimpleNamespace(messages=SimpleNamespace(create=create)))
    d = w.client.post("/api/products/import-pdf", data={"file": (io.BytesIO(b"%PDF"), "i.pdf")}, headers=w.hdr, content_type="multipart/form-data").get_json()
    assert d["ok"] is ok and asked == [16000] and (len(d["items"]) == 120 if ok else "two parts" in d["error"])


# ── one product listed twice ──

def test_two_entries_for_one_product_become_one(w):
    _confirm(w, {"name": "Gloss " + w.t, "supplier_sku": "G" + w.t, "qty": 50, "unit_cost": 4})
    keep = w.q("SELECT sku FROM products WHERE name=?", "Gloss " + w.t)[0]["sku"]; code = BC % 90003
    s, k = w.order("1"), w.order("2"); w.scan(s, code); b = w.product("B")
    for x in (b, code): w.post("/api/pick/item/%d/kit-add" % w.line(k), code=x)
    d = w.post("/api/products", sku=keep, barcode=code)
    assert d["ok"] is False and d["can_combine"] and d["same_as"]["sku"] == code and d["same_as"]["on_hand"] == -2
    r = w.post("/api/products/combine", keep=keep, other=code, barcode=code); assert r["ok"] and r["on_hand"] == 48 and r["avg_cost"] == 4
    for x in (s, k): w.pack(x)
    assert w.q("SELECT on_hand FROM products WHERE sku=?", keep)[0]["on_hand"] == 48
    p = w.client.get("/api/products/catalog", query_string={"q": code}).get_json()["items"]
    assert [(i["sku"], i["came_in"], i["went_out"]) for i in p] == [(keep, 50, 2)]
    later = w.order("3"); w.scan(later, code); assert w.q("SELECT on_hand FROM products WHERE sku=?", keep)[0]["on_hand"] == 47
    assert w.post("/api/products/combine", keep=keep, other=code)["ok"] is False


def test_only_an_admin_combines_or_sees_invoice_costs(w):
    with w.A.update_json(w.A.USERS_FILE) as users: users["mgr-p"] = {"password": "x", "role": "manager", "name": "M", "org": w.A.DEFAULT_ORG}
    with w.client.session_transaction() as s: s.update(user="mgr-p", role="manager", roles=["manager"], name="M")
    assert w.client.post("/api/products/combine", json={"keep": "a", "other": "b"}, headers=w.hdr).status_code == 403
    for u in ("invoices", "rebuild"): assert w.client.get("/api/inventory/" + u).status_code == 403
