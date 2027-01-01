"""Claude connector, the stock questions: totals that match the Inventory screen's own arithmetic,
pages that miss nothing, one company, no buyers, no writes. Runs without booting the app."""
import importlib
import json
import os
import sqlite3
import sys
import types
from datetime import datetime, timedelta, timezone

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)                     # inventory_value, shared with the Inventory screen
_PKG = types.ModuleType("mcp_alone_inv")      # the package without its __init__ (which needs Flask)
_PKG.__path__ = [os.path.join(_ROOT, "mcp_connector")]
sys.modules["mcp_alone_inv"] = _PKG
core = importlib.import_module("mcp_alone_inv.core")
inventory = importlib.import_module("mcp_alone_inv.inventory")

NOW = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
PII = ("Zelda Buyerson", "zelda_wins", "12 Secret Lane")
TABLES = """
CREATE TABLE shipments(shipment_id TEXT PRIMARY KEY, buyer_username TEXT, buyer_name TEXT, address_full TEXT, status TEXT,
  platform TEXT, import_label TEXT, imported_at TEXT, packed_at TEXT, packed_by TEXT);
CREATE TABLE shipment_items(id INTEGER PRIMARY KEY, shipment_id TEXT, order_id TEXT, sku TEXT, product_name TEXT, quantity INTEGER,
  revenue REAL, cancelled INTEGER DEFAULT 0, picked INTEGER DEFAULT 0, depleted_qty INTEGER DEFAULT 0, depleted_sku TEXT);
CREATE TABLE products(sku TEXT PRIMARY KEY, name TEXT, variant_name TEXT, barcode TEXT, category TEXT, supplier TEXT, avg_cost REAL,
  target_price REAL, retail_price REAL, on_hand INTEGER, archived INTEGER DEFAULT 0);
CREATE TABLE stock_moves(id INTEGER PRIMARY KEY, sku TEXT, qty INTEGER, unit_cost REAL, po_id INTEGER, note TEXT,
  moved_at TEXT DEFAULT CURRENT_TIMESTAMP, moved_by TEXT);
CREATE TABLE purchase_orders(id INTEGER PRIMARY KEY, supplier TEXT, status TEXT, notes TEXT, invoice_name TEXT, created_at TEXT, created_by TEXT, approved_by TEXT);
CREATE TABLE po_items(id INTEGER PRIMARY KEY, po_id INTEGER, sku TEXT, product_name TEXT, qty_ordered INTEGER, qty_received INTEGER, unit_cost REAL, set_units INTEGER);
CREATE TABLE show_product_map(import_label TEXT, sticker_sku TEXT, part INTEGER, product_sku TEXT, PRIMARY KEY(import_label,sticker_sku,part));
CREATE TABLE order_events(id INTEGER PRIMARY KEY, shipment_id TEXT, at TEXT, actor TEXT, action TEXT, detail TEXT);
CREATE TABLE live_match_log(id INTEGER PRIMARY KEY, import_label TEXT, sticker_sku TEXT, part INTEGER, product_sku TEXT, action TEXT, who TEXT, ts TEXT);
CREATE TABLE audit_log(id INTEGER PRIMARY KEY, at TEXT, actor TEXT, role TEXT, action TEXT, detail TEXT, ip TEXT);
"""


def loc(days=0, **k):
    return (NOW - timedelta(days=days) + timedelta(**k)).isoformat(timespec="seconds")


def utc(days=0, **k):
    """SQLite's own clock, as CURRENT_TIMESTAMP writes it."""
    return (NOW - timedelta(days=days) + timedelta(**k)).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "s.db"
    c = sqlite3.connect(p)
    c.executescript(TABLES)
    c.executemany("INSERT INTO products(sku,name,barcode,avg_cost,target_price,retail_price,on_hand,archived) VALUES(?,?,?,?,?,?,?,?)", [
        ("A", "Lip kit", "111111111111", 4, 10, 20, 7, 0), ("B", "Face mask", "SUP-9", 2, 5, 9, 10, 0),
        ("C", "Serum", "222222222222", 0, 0, 0, -3, 0), ("D", "Old cream", None, 5, 0, 0, 9, 1)])
    mv = "INSERT INTO stock_moves(sku,qty,unit_cost,po_id,note,moved_at,moved_by) VALUES(?,?,?,?,?,?,?)"
    c.executemany(mv, [
        ("A", 10, 4, None, "PDF PO import", utc(40), "Boss"), ("B", 10, 2, None, "PDF PO import", utc(40, seconds=1), "Boss"),
        ("A", 1, 4, None, "PDF PO import", utc(40, minutes=5), "Boss"),
        ("A", -2, 4, None, "sale packed (Live One (late))", loc(20), "Pat"), ("C", -3, 0, None, "sale picked (Live Two)", loc(1), "Pat"),
        ("A", -1, 4, None, "bundle sale picked (Live Two)", loc(1), "Pat"), ("A", -1, 4, None, "manual adjustment", utc(0), "boss")])
    c.execute("INSERT INTO purchase_orders VALUES(5,'Acme','awaiting_approval','call Zelda Buyerson','inv.pdf',?,'Boss',NULL)", (loc(3),))
    c.execute("INSERT INTO po_items VALUES(1,5,'B','Face mask',30,0,2,0)")
    for sid, live, st, days in (("S1", "Live Two", "packed", 1), ("S2", "Live Two", "shipped", 1), ("S3", "Live Two", "pending", 0)):
        c.execute("INSERT INTO shipments VALUES(?,?,?,?,?,'tiktok',?,?,?,'Pat')", (sid, "zelda_wins", "Zelda Buyerson", "12 Secret Lane", st, live, utc(2), utc(days)))
    c.executemany("INSERT INTO shipment_items(id,shipment_id,order_id,sku,product_name,quantity,picked,depleted_qty,depleted_sku) VALUES(?,?,?,?,?,?,1,?,?)", [
        (1, "S1", "O1", "12", "Lip kit @zelda_wins Part 2", 1, 1, "C"), (2, "S1", "O1", "13", "Mask", 1, 0, None),
        (3, "S2", "O2", "14", "Mystery", 2, 0, None), (4, "S3", "O3", "15", "Not packed", 1, 0, None), (5, "S2", "O2", "16", "Typed", 1, 0, None)])
    c.executemany("INSERT INTO show_product_map VALUES(?,?,?,?)", [("Live Two", "12", 2, "C"), ("Live Two", "13", 4, "B"), ("Live Two", "16", 0, "NOBC-16-P0")])
    c.executemany("INSERT INTO order_events(shipment_id,at,actor,action,detail) VALUES(?,?,?,?,?)", [
        ("GONE", utc(30), "Pat", "item_scanned", "#1 Lip kit"), ("S1", utc(1), "Pat", "item_scanned", "#12 Lip kit @zelda_wins"),
        ("S1", utc(1), "Pat", "item_scanned", "#13 Mask (bundle)"), ("S2", utc(1), "Sam", "item_skipped_nobarcode", "#14 Mystery"),
        ("S2", utc(1), "Sam", "item_photo", "#14 photo (no barcode)"), ("S2", utc(1), "Sam", "item_photo", "#14 bundle component photo (no barcode)"),
        ("S2", utc(1), "Sam", "pack_opened", "x"), ("GONE", utc(1), "Sam", "item_picked", "#2")])
    c.executemany("INSERT INTO live_match_log(import_label,sticker_sku,part,product_sku,action,who,ts) VALUES(?,?,?,?,?,?,?)", [
        ("Live One (late)", "1", 0, "A", "pick_scan", "Pat", loc(20)), ("Live One (late)", "1", 0, "A", "pick_scan", "Pat", loc(20)),
        ("Live Two", "12", 2, "C", "pick_scan", "Pat", loc(1)), ("Live Two", "12", 2, "A", "bundle+", "Pat", loc(1))])
    c.executemany("INSERT INTO audit_log(at,actor,action,detail,ip) VALUES(?,?,?,?,'1.2.3.4')", [
        (utc(10), "Boss", "show.delete", "Live One (late) (12 shipments)"), (utc(5), "Boss", "user.password_reset", "secret-user")])
    c.commit(); c.close()
    return str(p)


def ask(db, tool, **args):
    with core.Reader("alpha", db, db + ".none", db + ".csv") as rd:
        out = inventory.call_tool(rd, tool, args)
    text = json.dumps(out)
    assert not any(x in text for x in PII), tool
    return out


def rows(out):
    return [dict(zip(out["columns"], r)) for r in out["rows"]]


def test_summary_adds_up_and_uses_the_screens_arithmetic(db):
    s = ask(db, "get_inventory_summary")
    assert s["stock_now"]["units"] == 17 and s["stock_now"]["value_at_cost"] == 48.0 and s["stock_now"]["products"] == 3
    w = s["what_makes_it_wrong"]
    assert w["products_below_zero"] == 1 and w["came_on_invoice_without_scannable_barcode"] == {"products": 1, "units_in_stock": 10}
    assert s["came_in"] - s["went_out"] + s["went_out_but_never_came_in"] + s["counts_and_corrections"] == 17
    assert dict((r[0], r[2]) for r in s["moves_by_reason"]["rows"]) == {
        "supplier_invoice": 21, "sold_at_pack": -2, "sold_at_pick": -3, "bundle_product_sold": -1, "manual": -1}
    assert s["waiting_to_enter_stock"] == {"invoices": 1, "units": 30}
    assert s["history_since"]["stock_moves"] == loc(40).replace("T", " ")          # written in UTC, told in local time


def test_products_search_filter_sort_and_pages(db):
    r = ask(db, "list_inventory_products", limit=2)
    assert [x["sku"] for x in rows(r)] == ["A", "B"] and r["next_cursor"] == "2" and r["products"] == 3
    a = rows(r)[0]
    assert (a["units"], a["avg_cost"], a["came_in"], a["went_out"], a["stickers_scanned"]) == (7, 4.0, 11, 3, 2)
    last = ask(db, "list_inventory_products", limit=2, cursor="2")
    assert [x["sku"] for x in rows(last)] == ["C"] and "next_cursor" not in last
    for show, want in (("below_zero", ["C"]), ("invoice_without_barcode", ["B"]), ("archived", ["D"]), ("no_cost", [])):
        assert [x["sku"] for x in rows(ask(db, "list_inventory_products", show=show))] == want, show
    assert [x["sku"] for x in rows(ask(db, "list_inventory_products", search="mask FACE"))] == ["B"]
    assert rows(ask(db, "list_inventory_products", search="%")) == []                 # a wildcard is just a character


def test_moves(db):
    r = ask(db, "list_stock_moves")                                                # last 7 days
    assert r["moves"] == 3 and r["units_taken"] == 5 and [x["reason"] for x in rows(r)] == ["manual", "bundle_product_sold", "sold_at_pick"]
    r = ask(db, "list_stock_moves", product="111111111111")                        # a barcode, whole history
    assert r["moves"] == 5 and r["net_units"] == 7
    assert [x["live"] for x in rows(r)][-3] == "Live One (late)"
    r = ask(db, "list_stock_moves", from_date="2020-01-01", group_by="live")
    assert {x["live"]: x["units_taken"] for x in rows(r)} == {"(not a live)": 1, "Live Two": 4, "Live One (late)": 2}
    got, cur = [], None
    while True:
        r = ask(db, "list_stock_moves", from_date="2020-01-01", limit=3, **({"cursor": cur} if cur else {}))
        got += [x["units"] for x in rows(r)]; cur = r.get("next_cursor")
        if not cur:
            break
    assert got == [-1, -1, -3, -2, 1, 10, 10]


def test_invoices_are_put_back_together(db):
    r = ask(db, "list_supplier_invoices")
    assert [(x["invoice"], x["state"], x["lines"], x["units"], x["units_in_stock"], x["cost"]) for x in rows(r)] == [
        ("po-5", "waiting: awaiting_approval", 1, 30, 0, 60.0), ("import-3", "in_stock", 1, 1, 1, 4.0), ("import-1", "in_stock", 2, 20, 20, 60.0)]
    assert [x["invoice"] for x in rows(ask(db, "list_supplier_invoices", state="waiting"))] == ["po-5"]
    d = ask(db, "list_supplier_invoices", invoice="import-1")
    assert [(x["sku"], x["units"], x["unit_cost"], x["units_now"]) for x in rows(d)] == [("A", 10, 4.0, 7), ("B", 10, 2.0, 10)]
    assert rows(ask(db, "list_supplier_invoices", invoice="po-5"))[0]["units_in_stock_from_it"] == 0
    for bad in ("po-99", "import-2", "x", "po-1; DROP"):
        with pytest.raises(core.ToolError):
            ask(db, "list_supplier_invoices", invoice=bad)


def test_picks_by_kind_even_after_the_live_was_deleted(db):
    r = ask(db, "list_picks")
    assert r["totals"] == {"scanned": 1, "bundle_first_scan": 1, "no_barcode_skip": 1, "photo": 1, "bundle_photo": 1, "ticked_by_hand": 1, "unpicked": 0}
    assert rows(r)[0]["live"] == "(order no longer in the system)"
    assert ask(db, "list_picks", from_date="2020-01-01")["totals"]["scanned"] == 2
    by = rows(ask(db, "list_picks", group_by="person"))
    assert [(x["person"], x["photo"]) for x in by] == [("Sam", 1), ("Pat", 0)]
    assert [x["kind"] for x in rows(ask(db, "list_picks", kind="photo", live="two"))] == ["photo"]


def test_scanned_products(db):
    r = ask(db, "list_scanned_products", product="A")
    assert r["totals"] == {"scanned": {"records": 2, "stickers": 1}, "bundle_product": {"records": 1, "stickers": 1}}
    r = ask(db, "list_scanned_products", from_date="2020-01-01", group_by="product")
    assert [(x["product"], x["name"], x["stickers"]) for x in rows(r)] == [("A", "Lip kit", 2), ("C", "Serum", 1)]


def test_packed_lines_say_what_never_came_off_stock(db):
    r = ask(db, "list_packed_lines")
    assert r["totals"] == {"taken_off": {"lines": 1, "units": 1}, "linked_not_taken": {"lines": 1, "units": 1}, "no_product": {"lines": 2, "units": 3}}
    assert [(x["order"], x["sku"], x["stock"]) for x in rows(r)] == [("O2", "NOBC-16-P0", "no_product"), ("O2", None, "no_product"),
                                                                     ("O1", "B", "linked_not_taken"), ("O1", "C", "taken_off")]
    r = ask(db, "list_packed_lines", stock="linked_not_taken", group_by="product")
    assert rows(r) == [{"product": "B", "name": "Face mask", "units_taken_off": 0, "units_linked_not_taken": 1, "units_no_product": 0}]
    first = ask(db, "list_packed_lines", limit=3)
    assert [x["order"] for x in rows(ask(db, "list_packed_lines", limit=3, cursor=first["next_cursor"]))] == ["O1"]


def test_deleted_lives_with_the_stock_they_took_and_nothing_else_from_the_log(db):
    r = ask(db, "list_inventory_changes")
    d = [dict(zip(r["deleted_lives"]["columns"], x)) for x in r["deleted_lives"]["rows"]][0]
    assert (d["live"], d["packages"], d["units_taken_from_stock"], d["units_given_back"], d["loaded_again_since"]) == ("Live One (late)", 12, 2, 0, False)
    assert "secret-user" not in json.dumps(r) and "1.2.3.4" not in json.dumps(r)
    with pytest.raises(core.ToolError):
        ask(db, "list_inventory_changes", action="user.password_reset")


def test_bad_arguments_are_said_not_guessed(db):
    for tool, args in (("list_picks", {"limit": 501}), ("list_picks", {"limit": True}), ("list_picks", {"cursor": "1 OR 1"}), ("list_stock_moves", {"reason": "x"}),
                       ("list_stock_moves", {"product": "nope"}), ("list_picks", {"from_date": "2026-02-02", "to_date": "2026-01-01"}),
                       ("get_inventory_summary", {"org": "beta"}), ("list_packed_lines", {"group_by": "buyer"})):
        with pytest.raises(core.ToolError):
            ask(db, tool, **args)


def test_nothing_is_written_and_a_new_workspace_reads_as_empty(db, tmp_path):
    before = open(db, "rb").read()
    for t in inventory.TOOLS:
        assert t["annotations"]["readOnlyHint"]
        ask(db, t["name"])
    assert open(db, "rb").read() == before
    with core.Reader("alpha", db, db, db) as rd:
        with pytest.raises(sqlite3.OperationalError):
            inventory.Inventory(rd).c.execute("UPDATE products SET on_hand=0")
    c = sqlite3.connect(tmp_path / "new.db")
    c.executescript(TABLES + "DROP TABLE live_match_log; DROP TABLE order_events;")      # these two appear on first use
    c.close()
    for t in inventory.TOOLS:
        ask(str(tmp_path / "new.db"), t["name"])


def test_a_slow_question_is_stopped(db):
    with core.Reader("alpha", db, db, db, seconds=-1) as rd:
        rd._db(db).set_progress_handler(lambda: 1, 1)
        with pytest.raises(core.ToolError, match="too long"):
            inventory.call_tool(rd, "get_inventory_summary", {})


def test_names_do_not_collide():
    assert not inventory.NAMES & {t["name"] for t in core.TOOLS} and inventory.NAMES == {t["name"] for t in inventory.TOOLS}
