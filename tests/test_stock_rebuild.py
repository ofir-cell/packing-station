"""Stock worked out again from invoices and scans (stock_rebuild.py). Every test builds a small
company by hand and checks the numbers by hand: a unit that left is counted once, whatever the
warehouse did with the show, and nothing in the database changes."""
import sqlite3
import pytest
import stock_rebuild as SR
import re

part_of = lambda n: int((re.search(r"Part\s*(\d+)", n or "", re.I) or [0, 0])[1])
SCHEMA = """
CREATE TABLE products(sku TEXT PRIMARY KEY,name,variant_name,barcode,on_hand INT,avg_cost REAL,archived INT DEFAULT 0);
CREATE TABLE stock_moves(id INTEGER PRIMARY KEY,sku,qty INT,unit_cost REAL,po_id,note,moved_at,moved_by);
CREATE TABLE shipments(shipment_id TEXT PRIMARY KEY,import_label,status,packed_at,picked_at,show_date,delivery_status,tt_status);
CREATE TABLE shipment_items(id INTEGER PRIMARY KEY,shipment_id,order_id,sku,product_name,quantity INT DEFAULT 1,picked INT DEFAULT 0,picked_at,
  created_time,cancelled INT DEFAULT 0,depleted_qty INT DEFAULT 0,depleted_sku);
CREATE TABLE show_product_map(import_label,sticker_sku,part INT DEFAULT 0,product_sku,photo_url);
CREATE TABLE show_kit(import_label,sticker_sku,part INT DEFAULT 0,component_sku,qty INT);
CREATE TABLE item_kit_depletions(item_id,sku,qty);
CREATE TABLE live_match_log(id INTEGER PRIMARY KEY,import_label,sticker_sku,part INT,product_sku,action,who,ts);
CREATE TABLE live_sales(id INTEGER PRIMARY KEY,import_label,sticker_sku,part INT,product_sku,qty INT,sold_at,source);
CREATE TABLE pack_scans(id INTEGER PRIMARY KEY,shipment_id,sticker,product_sku,result);
CREATE TABLE order_events(id INTEGER PRIMARY KEY,shipment_id,at,actor,action,detail);
CREATE TABLE audit_log(id INTEGER PRIMARY KEY,action,detail);
"""
upc = lambda n: (lambda s: s + SR._check(s))("361234%05d" % n)          # with a real last digit


class Shop:
    def __init__(self, c=None):
        self.c, self.n, self.t = c or sqlite3.connect(":memory:"), 0, 0
        if not c: self.c.row_factory = sqlite3.Row; self.c.executescript(SCHEMA)

    def q(self, sql, *a): return self.c.execute(sql, a)
    def now(self): self.t += 1; return "2026-12-%02d %02d:%02d:00" % (1 + self.t // 1440, self.t // 60 % 24, self.t % 60)

    def product(self, sku, came=0, on_hand=None, name=None, code=None, cost=2, variant=None, note="PDF PO import", at="2026-11-20 10:00:00"):
        self.n += 1
        self.q("INSERT INTO products(sku,name,variant_name,barcode,on_hand,avg_cost) VALUES(?,?,?,?,?,?)", sku, "Product " + sku if name is None else name, variant,
               upc(self.n) if code is None else code, came if on_hand is None else on_hand, cost)
        if came: self.move(sku, came, note, at)

    def move(self, sku, qty, note, at=None): self.q("INSERT INTO stock_moves(sku,qty,note,moved_at,moved_by) VALUES(?,?,?,?,'Dana')", sku, qty, note, at or self.now())

    def order(self, sid, sticker, sku="", status="packed", show="S", picked=1, off=False, qty=1, name="Beauty Live", order=None, scan=True, **ship):
        """One box with one line. sku = what the picker scanned; off = the stock went down for it."""
        at = self.now()
        self.q("INSERT OR IGNORE INTO shipments(shipment_id,import_label,status,packed_at,delivery_status,tt_status) VALUES(?,?,?,?,?,?)", sid, show, status,
               at if status == "packed" else None, ship.get("dv"), ship.get("tt"))
        i = self.q("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,picked,picked_at,cancelled,depleted_qty,depleted_sku) VALUES(?,?,?,?,?,?,?,?,?,?)",
                   sid, order or "O" + sid, sticker, name, qty, picked, at if picked else None, ship.get("x", 0), qty if off else 0, sku if off else None).lastrowid
        if sku and scan: self.scan(sid, sticker, sku, show, part_of(name), at)
        if off: self.move(sku, -qty, "sale packed (%s)" % show, at); self.q("UPDATE products SET on_hand=on_hand-? WHERE sku=?", qty, sku)
        if status == "packed": self.event(sid, "packed", "packing video saved", at)
        return i

    def scan(self, sid, sticker, sku, show="S", part=0, at=None, who="Pat"):
        at = at or self.now()
        self.q("DELETE FROM show_product_map WHERE import_label=? AND sticker_sku=? AND part=?", show, sticker, part)
        self.q("INSERT INTO show_product_map(import_label,sticker_sku,part,product_sku) VALUES(?,?,?,?)", show, sticker, part, sku)
        self.q("INSERT INTO live_match_log(import_label,sticker_sku,part,product_sku,action,who,ts) VALUES(?,?,?,?,'pick_scan',?,?)", show, sticker, part, sku, who, at)
        self.event(sid, "item_scanned", "#%s %s" % (sticker, self.q("SELECT name FROM products WHERE sku=?", sku).fetchone()[0]), at, who)

    def event(self, sid, action, detail, at=None, who="Pat"): self.q("INSERT INTO order_events(shipment_id,at,actor,action,detail) VALUES(?,?,?,?,?)", sid, at or self.now(), who, action, detail)

    def delete_show(self, show):
        self.q("DELETE FROM shipment_items WHERE shipment_id IN (SELECT shipment_id FROM shipments WHERE import_label=?)", show)
        for t in ("shipments", "show_product_map", "show_kit", "live_sales"): self.q("DELETE FROM %s WHERE import_label=?" % t, show)

    def run(self, once=()):
        before = list(self.c.iterdump()); self.c.commit(); self.q("PRAGMA query_only=ON"); d = SR.rebuild(self.c, part_of, once); self.q("PRAGMA query_only=OFF")
        assert list(self.c.iterdump()) == before                                  # it only reads
        for r in d["rows"]:
            assert r["calc"] == r["start"] + r["in"] - r["out"] - r["est"] and r["gap"] == r["calc"] - r["today"] == sum(v for _, v in r["why"]), r
        self.d = d; self.r = {r["sku"]: r for r in d["rows"]}; self.u = dict(d["unknown"]); return d


@pytest.fixture
def s(): return Shop()


def row(s, k): r = s.r[k]; return r["in"], r["out"], r["est"], r["calc"], r["today"], dict(r["why"])


def test_stock_that_already_agrees(s):
    s.product("A", 10); s.order("1", "1", "A", off=True); s.order("2", "2", "A", off=True, qty=3)
    s.run(); assert row(s, "A") == (10, 4, 0, 6, 6, {}) and s.d["total"]["changed"] == 0 and s.d["total"]["named_pct"] == 100


def test_why_the_stock_is_too_high(s):
    s.product("A", 20)
    s.order("1", "1", "A")                                                        # packed and never deducted
    s.order("2", "2", "A", status="pending", dv="DELIVERED")                       # delivered, no packing video
    s.order("3", "3", "A", status="picked")                                       # picked before the switch, still on the table
    s.order("4", "4", "A", status="pending", picked=0, scan=False)                 # nothing happened to it yet
    s.order("5", "5", "A", status="cancelled"); s.order("6", "6", "A", x=1)
    s.run(); assert row(s, "A") == (20, 3, 0, 17, 20, {"never": -1, "no_pack": -1, "waiting": -1})


def test_scanning_twice_and_uploading_twice_count_once(s):
    s.product("A", 10); s.order("1", "1", "A", off=True)
    for _ in range(3): s.scan("1", "1", "A")
    s.order("X", "1", "A", show="S again", order="O1", status="picked")             # the same order in a second show
    s.run(); assert row(s, "A")[:5] == (10, 1, 0, 9, 9) and s.d["total"]["doubles"] == 1


def test_a_show_deleted_and_uploaded_again(s):
    """The match is gone with the show, the boxes come back as not packed. The scan log remembers."""
    s.product("A", 10); s.product("B", 10)
    s.order("1", "1", "A", off=True); s.order("2", "2", "B"); s.order("3", "3", "B", status="picked")
    s.delete_show("S")
    for i in "123": s.order(i, i, status="pending", picked=0, show="S new")
    s.run()
    assert row(s, "A") == (10, 1, 0, 9, 9, {})
    assert row(s, "B") == (10, 1, 0, 9, 10, {"history": -1})                       # box 3 was never packed: still on the shelf


def test_a_show_deleted_for_good(s):
    s.product("A", 10); s.product("B", 10); s.order("1", "1", "A", off=True); s.order("2", "2", "B"); s.order("3", "3", "B", status="picked"); s.delete_show("S")
    s.run(); assert row(s, "A") == (10, 1, 0, 9, 9, {}) and row(s, "B") == (10, 1, 0, 9, 10, {"history": -1}) and s.d["total"]["deleted_boxes"] == 2


def test_stock_given_back_for_a_deleted_show(s):
    """Deducted, the show deleted, then "Resync stock": the units came back though the boxes left."""
    s.product("A", 10); s.move("A", -3, "sale packed (Old)"); s.move("A", 3, "sale resync reset"); s.move("A", -2, "sale packed (Gone)")
    s.q("UPDATE products SET on_hand=8")
    s.run(); assert row(s, "A") == (10, 0, 5, 5, 8, {"deleted": -3})


def test_a_renamed_show_is_not_a_deleted_one(s):
    s.product("A", 10); s.order("1", "1", "A", off=True); s.q("UPDATE shipments SET import_label='New'"); s.q("UPDATE show_product_map SET import_label='New'")
    s.q("INSERT INTO audit_log(action,detail) VALUES('show.rename','S -> New (1 shipments)')")
    s.run(); assert row(s, "A") == (10, 1, 0, 9, 9, {})


def test_bundles_count_every_product(s):
    for k in "ABC": s.product(k, 10)
    i = s.order("1", "1", "A"); s.q("UPDATE shipment_items SET depleted_qty=1,depleted_sku='**KIT**' WHERE id=?", i)
    s.q("INSERT INTO show_kit VALUES('S','1',0,'B',2)"); s.q("INSERT INTO item_kit_depletions VALUES(?,'B',2)", i); s.move("B", -2, "bundle sale packed (S)"); s.q("UPDATE products SET on_hand=8 WHERE sku='B'")
    s.order("2", "2", "A", show="D"); s.q("INSERT INTO live_match_log(import_label,sticker_sku,part,product_sku,action,who,ts) VALUES('D','2',0,'C','bundle+','Pat','2026-12-01 00:00:00')"); s.delete_show("D")
    s.run(); assert row(s, "A") == (10, 2, 0, 8, 10, {"bundle": -1, "history": -1}) and row(s, "B") == (10, 2, 0, 8, 8, {}) and s.r["C"]["out"] == 1


def test_one_product_under_two_codes(s):
    """The invoice had no UPC, so the picker's scan made a second entry. And one code with its leading zero."""
    s.product("SUP-9", 50, name="Rare Beauty Soft Pinch Blush Joy 110", code="SUP-9"); s.product("840122900110", name="Rare Beauty Blush Soft Pinch Joy 110", code="840122900110")
    s.product("SUP-8", 50, name="Rare Beauty Soft Pinch Blush Bliss 220", code="SUP-8")
    s.product("C", 30, code="0361234999998"); s.product("361234999998", code="361234999998")
    for i in range(4): s.order("b%d" % i, str(i), "840122900110", off=True)
    for i in range(5): s.order("c%d" % i, "9%d" % i, "361234999998", off=True)
    s.run()
    assert row(s, "SUP-9") == (50, 0, 4, 46, 50, {"twin": -4}) and s.r["SUP-9"]["twin"] and s.r["SUP-8"]["calc"] == 50   # a likely match: estimated
    assert row(s, "C") == (30, 5, 0, 25, 30, {"twin": -5}) and len(s.r) == 3                                            # the same barcode: certain


def test_two_products_that_read_alike_are_left_alone(s):
    for k in ("SUP-1", "SUP-2"): s.product(k, 50, name="Tarte Shape Tape Concealer", code=k)
    s.product("840122900111", name="Tarte Shape Tape Concealer", code="840122900111"); s.order("1", "1", "840122900111", off=True)
    s.run(); assert len(s.r) == 3 and s.r["840122900111"]["calc"] == -1 and s.d["total"]["short"] == 1


def test_units_nobody_named_are_counted_and_explained(s):
    s.product("A", 10); s.order("0", "9", "A", off=True)
    s.q("UPDATE order_events SET at='2026-12-01 00:01:00'")
    s.order("1", "1"); s.event("1", "item_skipped_nobarcode", "#1 Beauty Live"); s.order("2", "2", qty=2); s.order("3", "3", picked=0)
    s.order("4", "4"); s.q("UPDATE shipment_items SET picked_at='2026-10-01 10:00:00' WHERE shipment_id='4'")   # before the first invoice
    s.run(); t = s.d["total"]
    assert s.u == {"no_barcode": 1, "ticked": 2, "no_pick": 1} and (t["unknown"], t["old"], t["calc"], t["low"], t["named_pct"]) == (4, 1, 9, 5, 20)


def weeks_without_scans(s, unnamed=6):
    """Goods from Nov 20, `unnamed` units ticked by hand on Nov 25 with no product, scanning from Dec 1."""
    for i in range(unnamed): s.order("t%d" % i, "t%d" % i, qty=5); s.q("UPDATE shipment_items SET picked_at='2026-11-25 10:00:00' WHERE shipment_id=?", "t%d" % i)


def test_goods_hardly_scanned_since_scanning_began_probably_left_before(s):
    s.product("QUIET", 20); s.product("SELLS", 20); s.product("LATER", 20, at="2026-12-20 10:00:00"); s.product("COUNTED", 20); s.move("COUNTED", 0, "stock take (counted 20)", "2026-12-20 09:00:00")
    weeks_without_scans(s); s.order("q", "q", "QUIET", off=True, qty=2)
    for i in range(3): s.order("s%d" % i, "s%d" % i, "SELLS", off=True, qty=3)
    s.run(); t = s.d["total"]
    assert row(s, "QUIET") == (20, 2, 18, 0, 18, {"quiet": -18}) and s.r["QUIET"]["quiet"] == 18
    assert s.r["SELLS"]["calc"] == 11 and s.r["LATER"]["calc"] == 20 and s.r["COUNTED"]["calc"] == 20
    assert (t["quiet"], s.u["before"], t["calc"], t["low"]) == (18, 12, 51, 40)           # 30 left unnamed: 18 here, up to 11 of the other


def test_no_more_goes_to_that_than_left_unnamed(s):
    s.product("A", 50); s.product("B", 30); weeks_without_scans(s, 8); s.order("1", "1", "A", off=True)
    s.run(); assert s.r["A"]["quiet"] == 40 and s.r["B"]["quiet"] == 0 and "before" not in s.u


def test_codes_an_invoice_cut_or_replaced(s):
    """A 13-digit barcode cut to 12, and a supplier's item number that the other entry carries in brackets."""
    s.product("361427264843", 40, name="Libre 10ml edp", code=""); s.product("3614272648432", name="YSL Libre", code="3614272648432"); s.order("1", "1", "3614272648432", off=True, qty=9)
    s.product("136213", 20, name="MINI CAROLINA CH LA BOMBA 10ML EDP L", code=""); s.product("8411061111390", name="MINI CAROLINA CH LA BOMBA 10ML EDP L (136213) - Spain", code="8411061111390"); s.order("2", "2", "8411061111390", off=True, qty=7)
    s.product("999111", 5, name="Hair mask", code=""); s.product("8411061111406", name="Body wash 9 oz (999111)", code="8411061111406"); s.order("3", "3", "8411061111406", off=True)
    s.run(); assert row(s, "361427264843")[:4] == (40, 9, 0, 31) and row(s, "136213")[:4] == (20, 7, 0, 13) and s.r["999111"]["calc"] == 5


def test_names_that_differ_only_in_how_they_are_written(s):
    s.product("9615", 30, name="sol beija flor body wash 3 oz", code=""); s.product("1077", 5, name="Sol de Janeiro Beija Flor Renewing Body Wash 90 ml", code=upc(77)); s.product("1078", name="Sol de Janeiro Beija Flor Renewing Body Wash 385 ml", code=upc(78))
    for k, q in (("1077", 12), ("1078", 2)): s.order(k, k, k, off=True, qty=q)
    s.run(); assert row(s, "9615")[:4] == (35, 5, 7, 23) and s.r["1078"]["calc"] == -2             # the big bottle is another product


def test_the_listing_can_name_it(s):
    s.product("A", 10, name="Glow Recipe Dew Drops"); s.product("B", 10, code="850012345678")
    s.order("1", "77", name="Glow Recipe Dew Drops #77"); s.order("2", "850012345678", name="Anything")
    s.run(); assert row(s, "A") == (10, 0, 1, 9, 10, {"title": -1}) and s.r["B"]["out"] == 1 and not s.u


def test_the_same_number_in_another_part_is_another_item(s):
    s.product("A", 10); s.order("1", "5", "A", name="Live Part 1", off=True); s.order("2", "5", name="Live Part 2")
    s.run(); assert s.r["A"]["out"] == 1 and sum(s.u.values()) == 1


def test_a_count_starts_over(s):
    s.product("A", 10); s.order("1", "1", "A"); s.move("A", -4, "stock take (counted 6)"); s.q("UPDATE products SET on_hand=6"); s.order("2", "2", "A"); s.move("A", 5, "PO receive"); s.q("UPDATE products SET on_hand=11")
    s.run(); assert s.r["A"]["counted"] and (s.r["A"]["start"], *row(s, "A")[:5]) == (6, 5, 1, 0, 10, 11)


def test_stock_with_no_record_is_kept(s):
    s.product("A", on_hand=7); s.order("1", "1", "A"); s.run(); assert s.r["A"]["start"] == 7 and s.r["A"]["calc"] == 6


def test_an_invoice_imported_twice_is_offered_not_decided(s):
    for k in "ABCD": s.product(k, 5)
    for at in ("2026-11-20 10:00:01", "2026-11-21 09:00:00"):
        for k in "ABCD": s.move(k, 5, "PDF PO import", at)
    s.q("UPDATE products SET on_hand=15"); s.q("DELETE FROM stock_moves WHERE id<=4"); s.q("UPDATE products SET on_hand=10")
    s.run(); t = s.d["twice"]; assert len(t) == 1 and t[0]["units"] == 20 and s.r["A"]["calc"] == 10
    s.run(once=[str(t[0]["id"])]); assert s.r["A"]["calc"] == 5 and s.d["twice"][0]["once"]


def test_stock_that_came_off_twice_comes_back(s):
    s.product("A", 10); s.order("1", "1", "A", off=True); s.move("A", -1, "sale packed (S)"); s.q("UPDATE products SET on_hand=8")
    s.run(); assert row(s, "A") == (10, 1, 0, 9, 8, {"twice": 1})


def test_an_old_database_without_the_newer_tables(s):
    for t in ("order_events", "live_match_log", "pack_scans", "item_kit_depletions", "show_kit", "live_sales", "audit_log"): s.q("DROP TABLE " + t)
    s.q("INSERT INTO products(sku,name,on_hand) VALUES('A','A',3)"); assert SR.rebuild(s.c, part_of)["rows"][0]["calc"] == 3
