"""One live: the arithmetic (show_money.py), what TikTok sends, who may see it, and the real page in a real Chrome."""
import csv, io, json, re, os, shutil, sqlite3, subprocess, tempfile, threading, time, uuid
from datetime import datetime, timedelta
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer

import pytest

import show_money as M

T0 = (datetime.now() - timedelta(days=12)).replace(hour=19, minute=0, second=0, microsecond=0)
TS = int(T0.timestamp())


@pytest.fixture
def db():
    c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
    c.executescript("""
      CREATE TABLE shipments(shipment_id TEXT PRIMARY KEY, tracking_code, status, import_label, imported_at, platform, shipping_fee);
      CREATE TABLE shipment_items(id INTEGER PRIMARY KEY, shipment_id, order_id, sku, product_name, quantity, revenue, cancelled, created_time, cancel_reason);
      CREATE TABLE products(sku, avg_cost, retail_price); CREATE TABLE stock_moves(sku, qty, unit_cost);
      CREATE TABLE show_product_map(import_label, sticker_sku, part, product_sku, photo_url);
      CREATE TABLE live_sales(import_label, sticker_sku, part, product_sku, unit_cost);
      CREATE TABLE order_events(id INTEGER PRIMARY KEY, shipment_id, at, actor, action);""")
    M.ensure(c)
    return c


def _ship(c, sid, label="L1", status="pending", oid=None, rev=10, fee=0, qty=1, sku="1", cancelled=0, at=T0, platform="tiktok", name="Thing", why=None):
    c.execute("INSERT OR IGNORE INTO shipments(shipment_id,tracking_code,status,import_label,imported_at,platform,shipping_fee) VALUES(?,?,?,?,?,?,?)",
              (sid, "TRK" + sid, status, label, "2026-05-04 23:00:00", platform, fee))
    c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,revenue,cancelled,created_time,cancel_reason) VALUES(?,?,?,?,?,?,?,?,?)",
              (sid, oid or "O" + sid, sku, name, qty, rev, cancelled, at if isinstance(at, str) else at.isoformat() if at else None, why))


def _order(oid, sale=100, ship=-5, fee=-6, aff=-2, promo=-3, refund=0, net=None, est=False, cust=4, **k):
    p = "est_" if est else ""
    total = fee + aff + promo - 1       # one dollar of a fee whose name this code has never seen
    d = {"type": "ORDER", "id": "T" + oid, "order_id": oid, "order_create_time": TS,
         p + "revenue_amount": str(sale + refund), p + "shipping_cost_amount": str(ship), p + "fee_tax_amount": str(total),
         p + "settlement_amount": str(sale + refund + ship + total if net is None else net),
         "revenue_breakdown": {"refund_subtotal_before_discount_amount": str(refund)},
         "shipping_cost_breakdown": {"customer_paid_shipping_fee_amount": str(cust)},
         "fee_tax_breakdown": {"fee": {"referral_fee_amount": str(fee), "affiliate_commission_amount": str(aff),
                                       "smart_promotion_fee_amount": str(promo), "brand_new_thing_amount": "-1"}, "tax": {}}}
    d.update(k)
    return d


def _hold(oid, amount, rid=None, release=TS + 30 * M.DAY):
    return {"type": "RESERVE", "associated_order_id": oid, "reserve_id": rid or "R" + oid, "reserve_amount": str(amount),
            "reserve_status": "COLLECTED" if amount < 0 else "RELEASED", "estimated_release_time": release}


class TikTok:
    """Answers like the Finance API, two rows a page, and remembers what was asked."""
    def __init__(self, statements, unsettled=()):
        self.statements, self.unsettled, self.calls, self.fail = statements, list(unsettled), [], None

    def __call__(self, path, params):
        self.calls.append(path); self.asked = getattr(self, "asked", []) + [(path, params)]
        if self.fail and self.fail in path:
            return {"code": 105005, "message": "no permission"}
        if path == M.STATEMENTS:
            return {"code": 0, "data": {"statements": [{k: v for k, v in s.items() if k != "tx"} for s in self.statements]}}
        rows = self.unsettled if path == M.UNSETTLED else [s for s in self.statements if s["id"] in path][0]["tx"]
        i = int(params.get("page_token") or 0)
        d = {"transactions": rows[i:i + 2], "next_page_token": str(i + 2) if i + 2 < len(rows) else ""}
        if path != M.UNSETTLED:
            d["total_settlement_amount"] = str(sum(float(t.get("settlement_amount") or 0) for t in rows))
        return {"code": 0, "data": d}


def _st(sid, tx, status="PAID"):
    return {"id": sid, "statement_time": TS + 5 * M.DAY, "payment_status": status, "tx": tx,
            "settlement_amount": str(sum(float(t.get("settlement_amount") or 0) for t in tx))}


def test_every_cent_lands_on_one_line():
    r = M.parse(_order("1", refund=-20))
    assert (r["sales"], r["refunds"], r["shipping"], r["cust_ship"]) == (10000, -2000, -500, 400)
    assert (r["commission"], r["creators"], r["promos"], r["ads"], r["other"]) == (-600, -200, -300, 0, -100)
    assert r["net"] == r["sales"] + r["refunds"] + r["shipping"] + sum(r[p] for p in M.PARTS) + r["adjust"]
    adj = M.parse({"type": "CHARGE_BACK", "adjustment_order_id": "9", "adjustment_amount": "-7", "settlement_amount": "-7"})
    assert adj["order_id"] == "9" and adj["net"] == adj["adjust"] == -700
    assert M.parse(_hold("1", -12.5))["reserve"] == -1250 and M.parse(_hold("1", -12.5))["net"] == 0
    assert [M._part(n) for n in ("gmv_max_ad_fee_amount", "affiliate_ads_commission_amount", "campaign_period_fee_sp_amount", "platform_commission_amount")] \
        == ["ads", "ads", "promos", "commission"]


def test_where_the_money_is_adds_up(db):
    for i in "1234":
        _ship(db, i, rev=100)
    _ship(db, "x", label="L2", rev=100)
    tt = TikTok([_st("S1", [_order("O1"), _hold("O1", -20), _order("Ox"), _hold("Ox", -50)]),
                 _st("S2", [_order("O2"), _hold("O2", -10, release=TS + 40 * M.DAY)], "PROCESSING")],
                [_order("O3", est=True), _order("O1", est=True)])       # O1 still listed as unsettled after it settled
    M.sync(db, tt, "shop", TS + 6 * M.DAY)
    m = M.tiktok_money(db, "L1")
    assert m["left"] == 3 * 8300 and m["estimate"] == 8300
    assert (m["paid"], m["onway"], m["reserve"]) == (6300, 7300, 3000)
    assert m["paid"] + m["onway"] + m["reserve"] + m["estimate"] == m["left"]
    assert m["orders"] == {"settled": 2, "estimated": 1, "missing": 1}
    assert (m["reserve_from"], m["reserve_to"]) == (TS + 30 * M.DAY, TS + 40 * M.DAY)
    assert M.tiktok_money(db, "nope") is None


def test_a_released_hold_moves_to_the_bank_and_reloading_changes_nothing(db):
    _ship(db, "1", rev=100)
    tt = TikTok([_st("S1", [_order("O1"), _hold("O1", -20)])])
    M.sync(db, tt, "shop", TS + 6 * M.DAY)
    tt.statements.append(_st("S9", [_hold("O1", 20)]))
    for _ in range(2):
        M.sync(db, tt, "shop", TS + 36 * M.DAY)
    m = M.tiktok_money(db, "L1")
    assert (m["paid"], m["reserve"], m["reserve_to"]) == (8300, 0, 0)
    assert sum("S1" in p for p in tt.calls) == 1                       # a loaded statement is not downloaded again
    assert db.execute("SELECT SUM(off) FROM money_statements").fetchone()[0] == 0


def test_a_payout_that_arrives_later(db):
    _ship(db, "1", rev=100); tt = TikTok([_st("S1", [_order("O1")], "PROCESSING")])
    M.sync(db, tt, "shop", TS); assert M.tiktok_money(db, "L1")["onway"] == 8300
    tt.statements[0]["payment_status"] = "PAID"
    M.sync(db, tt, "shop", TS); assert M.tiktok_money(db, "L1")["paid"] == 8300


def test_a_refused_call_keeps_the_old_estimates(db):
    _ship(db, "1", rev=100); tt = TikTok([], [_order("O1", est=True), _order("O2", est=True), _order("O3", est=True)])
    M.sync(db, tt, "shop", TS); tt.fail = "unsettled"
    with pytest.raises(M.Refused):
        M.sync(db, tt, "shop", TS)
    db.rollback()
    assert M.tiktok_money(db, "L1")["estimate"] == 8300


def test_one_error_at_tiktok_does_not_stop_the_whole_load(db, monkeypatch):
    waits = []; monkeypatch.setattr(M.time, "sleep", waits.append)
    _ship(db, "1", rev=100); _ship(db, "2", rev=100); _ship(db, "3", rev=100)
    tt = TikTok([_st("S1", [_order("O1"), _order("O2"), _order("O3")])]); bad = []
    def get(path, params):
        if "S1" in path and params.get("page_token") and len(bad) < 2:
            bad.append(path); return {"code": 2000012809, "message": "RPCError"}
        return tt(path, params)
    M.sync(db, get, "shop", TS)
    assert waits == [2, 5] and M.tiktok_money(db, "L1")["left"] == 3 * 8300      # and no page is counted twice
    waits.clear(); tt.fail = "unsettled"                                       # no permission: asking again is no use
    with pytest.raises(M.Refused): M.sync(db, tt, "shop", TS)
    assert not waits
    with pytest.raises(M.Refused): M.sync(db, lambda *a: {"code": 5, "message": "down"}, "shop", TS)
    assert waits == list(M.AGAIN)


def test_the_money_of_one_live_alone(db):
    _ship(db, "1", rev=100); _ship(db, "2", rev=100); _ship(db, "x", label="L2", rev=100, at=T0 - timedelta(days=5))
    old = _order("Ox", est=True, order_create_time=TS - 5 * M.DAY)
    M.sync_live(db, TikTok([], [old]), "shop", M.live_span(db, "L2", datetime.fromisoformat), TS)
    tt = TikTok([], [_order("O1", est=True), _order("O2", est=True)])
    span = M.live_span(db, "L1", datetime.fromisoformat); assert span == (TS - M.DAY, TS + M.DAY)
    for _ in range(3):                                                # pressing Load again changes nothing
        M.sync_live(db, tt, "shop", span, TS + 3600)
    assert M.tiktok_money(db, "L1")["estimate"] == 2 * 8300 and M.tiktok_money(db, "L2")["estimate"] == 8300
    asked = [p for path, p in tt.asked if path == M.UNSETTLED]; assert {p["search_time_ge"] for p in asked} == {span[0]}
    tt.unsettled.pop(0); tt.statements.append(_st("S1", [_order("O1"), _hold("O1", -20)]))      # the first order settled
    M.sync_live(db, tt, "shop", span, TS + 6 * M.DAY); m = M.tiktok_money(db, "L1")
    assert m["orders"] == {"settled": 1, "estimated": 1, "missing": 0} and m["reserve"] == 2000 and m["left"] == 2 * 8300
    tt.asked.clear(); M.sync(db, tt, "shop", TS + 6 * M.DAY)          # loading one live is not the shop's first full load
    first = [p for path, p in tt.asked if path == M.STATEMENTS][0]; assert first["statement_time_ge"] == TS + (6 - M.FIRST_DAYS) * M.DAY
    assert M.live_span(db, "nope", datetime.fromisoformat) is None


def test_the_database_is_not_locked_while_tiktok_answers(db):
    _ship(db, "1", rev=100); db.commit(); tt = TikTok([_st("S1", [_order("O1")])], [_order("O1", est=True)]); inside = []
    def get(path, params):
        inside.append(db.in_transaction); return tt(path, params)
    M.sync(db, get, "shop", TS); M.sync_live(db, get, "shop", (TS - M.DAY, TS + M.DAY), TS)
    assert inside and not any(inside)


def test_a_label_tiktok_has_not_charged_yet_is_not_zero(db):
    """Before delivery TikTok's shipping figure is only what the buyer paid, as a plus."""
    for i in "123":
        _ship(db, i, rev=100)
    new = lambda i: _order("O" + i, ship=4, est=True)
    M.sync(db, TikTok([], [new(i) for i in "123"]), "shop", TS)
    m = M.tiktok_money(db, "L1")
    assert m["label"] == {"cents": 0, "waiting": 3, "known": "none"} and m["lines"]["cust_ship"] == 1200
    assert M.profit(m, {"cents": 1, "units": 3, "known": 3})["at_most"]
    tt = TikTok([_st("S1", [_order("O1", ship=-5), _order("O2", ship=4)])], [new("3")])       # 2 settled, its label is still to come
    M.sync(db, tt, "shop", TS + 6 * M.DAY)
    assert M.tiktok_money(db, "L1")["label"] == {"cents": 900, "waiting": 2, "known": "some"}
    bare = _order("O2", sale=0, ship=-3, fee=0, aff=0, promo=1, cust=0)
    tt.statements.append(_st("S2", [_order("O3", ship=-2), bare])); tt.unsettled = []
    M.sync(db, tt, "shop", TS + 7 * M.DAY); m = M.tiktok_money(db, "L1")
    assert m["label"] == {"cents": 1800, "waiting": 0, "known": "all"} and m["left"] == 30000 - 3600 + 1200 - 1800


def test_a_charge_or_refund_alone_does_not_settle_an_order(db):
    _ship(db, "1", rev=100); _ship(db, "2", rev=100)
    bare = lambda oid, ship=0, refund=0: _order(oid, sale=0, ship=ship, fee=0, aff=0, promo=1, refund=refund, cust=0)
    M.sync(db, TikTok([_st("S1", [bare("O1", ship=-3), bare("O2", refund=-50)])], [_order("O1", ship=4, est=True)]), "shop", TS + 6 * M.DAY)
    m = M.tiktok_money(db, "L1")
    assert m["orders"] == {"settled": 0, "estimated": 1, "missing": 1} and m["lines"]["sales"] == 10000
    assert m["label"] == {"cents": 300, "waiting": 0, "known": "all"}


def test_half_a_live_is_never_shown_as_the_whole(db):
    for i in range(30):
        _ship(db, str(i), rev=100)
    tt = TikTok([_st("S1", [_order("O%d" % i) for i in range(28)])])
    M.sync_live(db, tt, "shop", (TS - M.DAY, TS + M.DAY), TS + 6 * M.DAY)
    m = M.tiktok_money(db, "L1")
    assert m["partial"] and m["loading"] and M.profit(m, {"cents": 1, "units": 30, "known": 30}) is None
    M.sync(db, tt, "shop", TS + 6 * M.DAY); m = M.tiktok_money(db, "L1")
    assert m["partial"] and not m["loading"]                            # all is loaded: TikTok just doesn't have the rest
    tt.statements.append(_st("S2", [_order("O28")])); M.sync(db, tt, "shop", TS + 6 * M.DAY)
    assert not M.tiktok_money(db, "L1")["partial"]                      # one of thirty changes nothing worth saying


def test_statements_are_read_again_when_their_reading_changed(db, monkeypatch):
    _ship(db, "1", rev=100); tt = TikTok([_st("S1", [_order("O1")])])
    M.sync(db, tt, "shop", TS); M.sync(db, tt, "shop", TS); assert sum("S1" in p for p in tt.calls) == 1
    monkeypatch.setattr(M, "PARSE", "next")
    for _ in range(2):
        M.sync(db, tt, "shop", TS)
    assert sum("S1" in p for p in tt.calls) == 2 and M.tiktok_money(db, "L1")["left"] == 8300


def _scan(c, sticker, part, sku, cost=None, retail=0, photo=None, label="L1"):
    c.execute("INSERT INTO show_product_map VALUES(?,?,?,?,?)", (label, sticker, part, sku, photo))
    if cost is not None: c.execute("INSERT INTO products VALUES(?,?,?)", (sku, cost, retail))


def _part(name):
    m = re.search(r"part (\d+)", name or "", re.I); return int(m.group(1)) if m else 0


def _why(cost): return {k: v for k, v in cost["missing"].items() if v}


def test_profit_is_only_called_profit_when_every_unit_has_a_cost(db):
    _ship(db, "1", rev=100, sku="7", qty=2); _ship(db, "2", rev=100, sku="8"); _ship(db, "3", sku="7", cancelled=1)
    _scan(db, "7", 3, "P7", 12.5)
    M.sync(db, TikTok([_st("S1", [_order("O1"), _order("O2")])]), "shop", TS)
    cost = M.product_cost(db, "L1", _part); assert (cost["cents"], cost["units"], cost["known"], cost["sold_cents"]) == (2500, 3, 2, 10000)
    p = M.profit(M.tiktok_money(db, "L1"), cost)
    assert p == {"cents": 16600 - 2500, "missing_units": 1, "at_most": True, "final": False}
    _scan(db, "8", 0, "P8", 1)
    p = M.profit(M.tiktok_money(db, "L1"), M.product_cost(db, "L1", _part))
    assert p["final"] and p["cents"] == 16600 - 2600


def test_every_unit_without_a_cost_has_its_reason(db):
    for i, st in enumerate(["pending", "picked", "packed", "picked", "packed", "packed", "cancelled"]):
        _ship(db, str(i), sku="S%d" % i, status=st, qty=i + 1)
    assert M.product_cost(db, "L1", _part)["missing"] == {"unpicked": 1, "unscanned": 2 + 3 + 4 + 5 + 6, "photo": 0, "no_cost": 0, "wrong": 0}
    _scan(db, "S2", 0, "", photo="x.jpg"); _scan(db, "S3", 0, "P3", 0); _scan(db, "S4", 0, "P4", 80, 50); _scan(db, "S5", 0, "P5", 2); _scan(db, "S6", 0, "P5")
    cost = M.product_cost(db, "L1", _part)
    assert cost["missing"] == {"unpicked": 1, "unscanned": 2, "photo": 3, "no_cost": 4, "wrong": 5}
    assert (cost["known"], cost["units"], cost["cents"]) == (6, 21, 1200)
    db.execute("UPDATE products SET avg_cost=3 WHERE sku='P3'")                                         # its invoice came in
    assert M.product_cost(db, "L1", _part)["cents"] == 2400


def test_a_sticker_number_in_another_part_is_another_product(db):
    _ship(db, "1", sku="7", name="Live part 1", status="packed"); _ship(db, "2", sku="7", name="Live part 2", status="packed")
    _scan(db, "7", 1, "P1", 5)
    cost = M.product_cost(db, "L1", _part); assert (cost["cents"], _why(cost)) == (500, {"unscanned": 1})
    _scan(db, "7", 2, "P2", 9); assert M.product_cost(db, "L1", _part)["cents"] == 1400
    _ship(db, "3", sku="7", name="No number", status="packed")                                       # one of two products: no guess
    assert _why(M.product_cost(db, "L1", _part)) == {"unscanned": 1}
    _ship(db, "4", sku="9", name="Live part 2", status="packed"); _scan(db, "9", 0, "P9", 1)            # scanned without a part
    assert M.product_cost(db, "L1", _part)["cents"] == 1500


def test_bundles_typed_costs_and_a_cost_that_cannot_be(db):
    _ship(db, "1", sku="1", qty=2, status="packed"); _scan(db, "1", 0, "A", 10)
    assert M.product_cost(db, "L1", _part)["cents"] == 2000
    db.execute("INSERT INTO products VALUES('B',3,0)")
    db.execute("INSERT INTO show_kit(import_label,sticker_sku,part,component_sku,qty) VALUES('L1','1',0,'B',2)")
    assert M.product_cost(db, "L1", _part)["cents"] == 3200
    db.execute("UPDATE products SET avg_cost=0 WHERE sku='B'"); assert _why(M.product_cost(db, "L1", _part)) == {"no_cost": 2}   # part of a bundle is no cost
    _ship(db, "2", sku="2", status="packed"); _scan(db, "2", 0, "NOBC-2-P0")
    db.execute("INSERT INTO live_sales VALUES('L1','2',0,'NOBC-2-P0',4.5)"); assert M.product_cost(db, "L1", _part)["cents"] == 450
    _ship(db, "3", sku="3", status="packed"); _scan(db, "3", 0, "W", 600, 90)
    assert _why(M.product_cost(db, "L1", _part)) == {"no_cost": 2, "wrong": 1}
    db.executemany("INSERT INTO stock_moves VALUES('W',?,?)", [(2, 30), (1, 36), (-1, 0), (4, 600)])    # the invoices say 32 on average
    assert M.product_cost(db, "L1", _part)["cents"] == 450 + 3200


def test_sold_cancelled_and_progress(db):
    _ship(db, "1", status="packed", rev=100, fee=4); _ship(db, "2", status="shipped", rev=50); _ship(db, "3", status="picked", rev=10)
    _ship(db, "4", rev=30); _ship(db, "5", status="cancelled", rev=70, fee=9, cancelled=1); _ship(db, "6", status="giveaway", rev=0)
    s = M.sold(db, "L1")
    assert (s["cents"], s["orders"], s["cancelled_cents"], s["cancelled_orders"], s["cust_ship"]) == (19000, 4, 7000, 1, 400)
    assert M.counts(db, "L1") == {"boxes": 4, "picked": 3, "packed": 2, "pct_picked": 75, "pct_packed": 50}
    assert M.counts(db, "nope")["pct_packed"] is None


def test_an_order_nobody_paid_for_is_not_a_cancelled_sale(db):
    _ship(db, "1", rev=100)
    _ship(db, "2", status="cancelled", rev=0, cancelled=1, at=None, why="Bought by mistake")
    _ship(db, "3", status="cancelled", rev=0, cancelled=1, at=None, why="Customer overdue to pay")
    _ship(db, "4", status="cancelled", rev=0, cancelled=1, at=None, why="No reason known")       # the file says it was never paid
    _ship(db, "5", status="cancelled", rev=30, cancelled=1, why="Cliente atrasado con el pago")  # from the API, in Spanish
    _ship(db, "6", status="cancelled", rev=0, cancelled=1, at=None, why="Buyer requested cancellation")   # uploaded before amounts were kept
    _ship(db, "7", rev=50); _ship(db, "7", rev=20, sku="2", cancelled=1, why="payment failed")   # one product of a paid order
    M.note_cancelled(db, [dict(order_id="O2", revenue=40, paid_time="01/01/2026"), dict(order_id="O3", revenue=25.5, paid_time=""),
                          dict(order_id="O4", revenue=10, paid_time=""), dict(order_id="O9")])
    s = M.sold(db, "L1")
    assert (s["cents"], s["orders"]) == (15000, 2)
    assert (s["cancelled_orders"], s["cancelled_cents"], s["cancelled_no_amount"]) == (3, 6000, 1)
    assert (s["unpaid_orders"], s["unpaid_cents"], s["unpaid_no_amount"]) == (3, 6550, 0)


def test_the_parts_of_one_live(db):
    part_num = lambda n: int((re.search(r"part (\d+)", n or "", re.I) or [0, 0])[1])
    parse = lambda x: datetime.strptime(x, "%m/%d/%Y %I:%M:%S %p") if x else None
    t = lambda h, m: "05/05/2026 %d:%02d:00 PM" % (h, m)        # TikTok's file: Pacific time
    for i in range(4):
        _ship(db, "a%d" % i, rev=10, name="Sample live PART 1", at=t(1, 10 * i))
    for i in range(3):
        _ship(db, "b%d" % i, rev=20, name="Sample live PART 2", at=t(4, 10 * i))
    _ship(db, "c", status="cancelled", rev=0, cancelled=1, at=None, name="Sample live PART 2", why="Bought by mistake")
    _ship(db, "g", rev=0, name="Free sample", at="05/06/2026 1:00:00 PM")                         # a day later: not the live
    d = M.build(db, "L1", part_num=part_num, parse_time=parse)
    assert [(p["name"], p["cents"], p["orders"], p["cancelled_orders"], p["start"][-5:], p["sec"]) for p in d["parts"]] == \
        [("Part 1", 4000, 4, 0, "16:00", 1800), ("Part 2", 6000, 3, 1, "19:00", 1200)]
    assert d["sold"]["cents"] == 10000 and d["live"]["sec"] == 3000 and d["live"]["start"][-5:] == "16:00" and d["live"]["end"][-5:] == "19:20"
    db.execute("UPDATE shipment_items SET product_name='Sample live PART 1' WHERE revenue>0")
    assert M.build(db, "L1", part_num=part_num, parse_time=parse)["parts"] == []                  # one part is just the live


def _ev(c, who, sid, action, minute):
    c.execute("INSERT INTO order_events(shipment_id,at,actor,action) VALUES(?,?,?,?)",
              (sid, (datetime(2026, 5, 5, 14) + timedelta(minutes=minute)).strftime("%Y-%m-%d %H:%M:%S"), who, action))


def test_net_picking_time(db):
    for i in "123":
        _ship(db, i)
    _ship(db, "x", label="L2")
    for m, sid, act in ((0, "1", "opened"), (2, "1", "item_scanned"), (3, "1", "picked"), (4, "2", "opened"), (6, "2", "picked"),
                        (9, "x", "opened"), (10, "x", "picked"),             # 4 minutes on another show
                        (12, "3", "pack_started"), (14, "3", "packed"),      # packing is not picking
                        (60, "3", "opened"), (61, "3", "picked")):           # after a break
        _ev(db, "Ann", sid, act, m)
    _ev(db, "Bob", "1", "opened", 1); _ev(db, "Bob", "2", "opened", 2)       # only looked
    p = M.pick_time(db, "L1")
    assert p == {"sec": 7 * 60, "boxes": 3, "sec_per_box": 140, "pickers": 1}
    assert M.pick_time(db, "L2")["sec"] == 4 * 60 and M.pick_time(db, "nope") is None


def _log(worker, trk, at, dur=40):
    return {"tracking_number": trk, "station": "S1", "date": at.strftime("%Y-%m-%d"), "time": at.strftime("%H:%M:%S"),
            "duration_seconds": str(dur), "video_file": "", "photo_file": "", "worker": worker}


def test_net_packing_time_adds_up_packers_and_days():
    d = datetime(2026, 5, 5, 9)
    rows = [_log("Ann", "TRK1", d), _log("Ann", "other", d + timedelta(minutes=2)), _log("Ann", "TRK2", d + timedelta(minutes=5)),
            _log("Bob", "TRK3", d), _log("Bob", "TRK4", d + timedelta(hours=3)), _log("Ann", "TRK5", d + timedelta(days=1))]
    p = M.pack_time(M.log_rows([dict.fromkeys(rows[0], "date")] + rows, d), {"TRK1", "TRK2", "TRK3", "TRK4", "TRK5"})
    assert p["sec"] == 40 + 180 + 40 + 40 + 40 and (p["boxes"], p["packers"], p["days"]) == (5, 2, 2)
    assert M.pack_time(M.log_rows(rows, d), {"zzz"}) is None


def test_live_length_prefers_tiktok_then_whatnot_then_sales():
    sales = [T0 + timedelta(minutes=m) for m in (10, 50, 170)]
    s = lambda i, a, b: {"id": i, "start": TS + a * 60, "end": TS + b * 60}
    assert M.live_window(sales, [s("7", 0, 180), s("8", 300, 400)], {"8"})["sec"] == 100 * 60        # the same room wins
    w = M.live_window(sales, [s("7", 0, 180)], set()); assert (w["sec"], w["source"]) == (10800, "tiktok")
    w = M.live_window(sales, [s("7", 150, 400)], set(), 190); assert (w["sec"], w["source"]) == (190 * 60, "whatnot")
    w = M.live_window(sales, [], set()); assert (w["sec"], w["source"]) == (40 * 60, "sales")          # two hours with no sale: off air
    assert M.live_window([], [], set()) is None


def test_whatnot_show(db):
    db.execute("CREATE TABLE whatnot_shows(show_id,label)"); db.execute("INSERT INTO whatnot_shows VALUES('w','L1')")
    _ship(db, "1", rev=100, platform="whatnot")
    wait = {"sales": {"amount": "100.00"}, "calculation_status": "PENDING", "estimated_earnings": None, "stream_minutes": 90}
    M.store_whatnot(db, "w", wait, TS); assert M.build(db, "L1")["money"] is None
    M.store_whatnot(db, "w", dict(wait, calculation_status="GENERATED", estimated_earnings={"amount": "70.50"}), TS)
    d = M.build(db, "L1")
    assert d["money"]["left"] == 7050 and d["money"]["lines"]["other"] == -2950 and d["live"]["sec"] == 5400
    assert M.build(db, "nope") is None


# ── the server ──

PANEL = b'id="lm"'


def _as(client, appmod, role, extra=(), org=None):
    org = org or appmod.DEFAULT_ORG
    with appmod.update_json(appmod.USERS_FILE) as users:      # the server re-reads the role on every request
        users["sm-" + role] = {"password": "x", "role": role, "name": "U " + role, "extra_roles": list(extra), "org": org}
    with client.session_transaction() as s:
        s.clear(); s.update(user="sm-" + role, name="U " + role, role=role, roles=[role, *extra], org=org)
    client.set_cookie("csrf_token", "tok")
    return client


def _real(c, label, n=3, **k):
    """A show in the real tables."""
    for i in range(n):
        sid = label + str(i)
        c.execute("INSERT INTO shipments(shipment_id,tracking_code,status,import_label,platform,shipping_fee) VALUES(?,?,?,?,?,?)",
                  (sid, "TRK" + sid, k.get("status", "pending"), label, k.get("platform", "tiktok"), 4))
        c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,revenue,cancelled,created_time) VALUES(?,?,?,?,?,?,0,?)",
                  (sid, "O" + sid, "1", "Thing", 1, 100, (T0 + timedelta(minutes=30 * i)).isoformat()))


def _internal(appmod, org):
    """An internal company, or the billing gate answers instead of the page."""
    p = appmod.pdb(); p.execute("INSERT INTO organizations(org_id,company_name,plan,active,internal) VALUES(?,?,'pro',1,1)", (org, "Sample company"))
    p.commit(); p.close()


@pytest.fixture
def show(sdb):
    label = "SM" + uuid.uuid4().hex[:8]; c = sdb(); _real(c, label); c.commit(); c.close()
    return label


@pytest.mark.parametrize("role", ["manager", "cs", "host", "worker", "picker", "assistant"])
def test_only_admin_gets_the_money(appmod, client, show, role, monkeypatch):
    c = _as(client, appmod, role)
    for grant in (False, True):
        if grant: monkeypatch.setattr(appmod, "_page_granted", lambda *a, **k: True)
        r = c.get("/api/show-money?show=" + show)
        assert r.status_code == 403 and b"sold" not in r.data
        page = c.get("/admin/shipments?show=" + show)
        assert PANEL not in page.data and b"show-money" not in page.data
        if role in ("manager", "cs"): assert page.status_code == 200 and b'id="listWrap"' in page.data
    assert not [p for p in appmod.PAGES if "show-money" in p[1]]


def test_signed_out(client, show):
    assert client.get("/api/show-money?show=" + show).status_code in (301, 302, 401)


def test_admin_opens_one_live(admin, show):
    assert PANEL not in admin.get("/admin/shipments").data                       # no live chosen: the page is as before
    page = admin.get("/admin/shipments?show=" + show).data
    assert PANEL in page and page.index(PANEL) < page.index(b'id="stats"') < page.index(b'id="listWrap"')
    d = admin.get("/api/show-money?show=" + show).get_json()
    assert d["sold"]["cents"] == 30000 and d["sold"]["cust_ship"] == 1200 and d["live"]["sec"] == 3600 and d["money"] is None
    assert "No TikTok shop" in d["notice"] or "permission" in d["notice"]
    assert admin.get("/api/show-money?show=nope-" + show).status_code == 404
    assert admin.get("/api/show-money").status_code == 400


FILE = ["Order ID", "Order Status", "Cancel Reason", "Package ID", "Tracking ID", "Seller SKU", "Product Name", "Quantity", "SKU Subtotal After Discount",
        "Shipping Fee After Discount", "Created Time", "Paid Time", "Buyer Username", "Recipient"]


def test_uploading_a_live_and_its_cancellations(appmod, admin):
    t = uuid.uuid4().hex[:8]; label = "SM file " + t
    def up(rows, **k):
        f = io.StringIO(); w = csv.writer(f); w.writerow(FILE); w.writerows(rows)
        r = admin.post("/api/shipments/import", headers={"X-CSRF-Token": "tok"}, content_type="multipart/form-data",
                       data=dict(k, label=label, file=(io.BytesIO(f.getvalue().encode()), "x.csv"))).get_json()
        assert r["ok"], r
    at = "05/05/2026 1:%02d:00 PM\t"
    up([["A%d%s" % (i, t), "To ship", "", "P%d%s" % (i, t), "TR%d%s" % (i, t), str(i), "Sample live PART %d" % (1 + i // 2), 1, "1,000.50" if i == 3 else 10, 4, at % (10 * i), at % (10 * i), "b", "B"] for i in range(4)])
    up([["C1" + t, "Canceled", "Bought by mistake", "", "", "91", "Sample live PART 1", 1, 15, 0, at % 5, at % 6, "b", "B"],
        ["C2" + t, "Canceled", "Customer overdue to pay", "", "", "92", "Sample live PART 2", 1, 70, 0, at % 7, "\t", "b", "B"]], kind="tiktok_cancel")
    d = admin.get("/api/show-money?show=" + label).get_json(); s = d["sold"]
    assert (s["cents"], s["orders"], s["cust_ship"]) == (103050, 4, 1600)
    assert (s["cancelled_orders"], s["cancelled_cents"], s["unpaid_orders"], s["unpaid_cents"]) == (1, 1500, 1, 7000)
    assert [(p["name"], p["cents"]) for p in d["parts"]] == [("Part 1", 2000), ("Part 2", 101050)] and d["live"]["start"][-5:] == "16:00"
    c = appmod.sdb(appmod.DEFAULT_ORG)           # other screens add up revenue without looking at `cancelled`: it must stay empty there
    assert c.execute("SELECT SUM(COALESCE(revenue,0)) FROM shipment_items WHERE order_id LIKE 'C_" + t + "'").fetchone()[0] == 0; c.close()


def test_another_company_sees_nothing(appmod, client, show):
    org = "sm" + uuid.uuid4().hex[:8]; os.makedirs(appmod.org_path(org), exist_ok=True); appmod.sdb_init(org)
    _internal(appmod, org)
    c = _as(client, appmod, "admin", org=org)
    assert c.get("/api/show-money?show=" + show).status_code == 404


def _shop(appmod, org, scopes):
    c = appmod.pdb()
    c.execute("INSERT OR REPLACE INTO tiktok_shops(org_id,shop_id,shop_cipher,access_token,access_expire_at,granted_scopes,active) VALUES(?,?,?,?,?,?,1)",
              (org, "sh-" + org, "cipher", "tok", int(time.time()) + 90000, scopes)); c.commit(); c.close()


def test_sync_asks_tiktok_only_with_permission_and_only_reads(appmod, monkeypatch):
    org = "sm" + uuid.uuid4().hex[:8]; os.makedirs(appmod.org_path(org), exist_ok=True); appmod.sdb_init(org)
    c = appmod.sdb(org); _real(c, "Live A"); c.commit(); c.close()
    tt = TikTok([_st("S" + org, [_order("OLive A0"), _hold("OLive A0", -20)])], [_order("OLive A1", est=True)]); seen = []
    def fake(method, url, params=None, signed=False, access_token=None, **k):
        seen.append((method, params.get("shop_cipher"), signed)); path = url[len(appmod.TIKTOK_API_BASE):]
        if "shop_lives" in path:
            return {"code": 0, "data": {"live_stream_sessions": [{"id": "77", "title": "May", "start_time": str(TS - 600), "end_time": str(TS + 7200)}]}}
        return tt(path, params)
    monkeypatch.setattr(appmod, "_tt_request", fake)
    _shop(appmod, org, "seller.order.info"); appmod._money_sync_org(org); assert not seen
    _shop(appmod, org, "seller.finance.info,data.shop_analytics.public.read"); appmod._money_sync_org(org)
    assert seen and all(s == ("GET", "cipher", True) for s in seen)
    assert [s["id"] for s in appmod._tt_load_sessions(org)] == ["77"]           # TikTok's own field name for the list of lives
    c = appmod.sdb(org); m = M.build(c, "Live A", sessions=appmod._tt_load_sessions(org), parse_time=appmod._parse_sale_dt)
    assert m["money"]["left"] == 16600 and m["live"]["sec"] == 7800 and M.state(c)["error"] == ""
    c.execute("UPDATE shipments SET import_label='New name'"); c.commit()       # renaming a show keeps its money
    assert M.tiktok_money(c, "New name")["left"] == 16600; c.close()
    # Paused: nothing is asked, the old figures stay and the screen says so. A pause half way stops it too.
    rows = lambda: [tuple(x) for x in appmod.sdb(org).execute("SELECT shipment_id,import_label,status FROM shipments ORDER BY 1")]
    before = rows(); appmod._tt_set_paused(org, True); seen.clear()
    assert appmod._money_sync_org(org) is False and not seen
    c = appmod.sdb(org); m = M.tiktok_money(c, "New name"); st = M.state(c)
    assert m["left"] == 16600 and "paused" in appmod._money_notice(org, "tiktok", m, st) and "as of" in appmod._money_notice(org, "tiktok", m, st)
    assert "paused" in appmod._money_notice(org, "tiktok", None, {}) and "paused" not in appmod._money_notice(org, "whatnot", None, {}); c.close()
    appmod._tt_set_paused(org, False)
    monkeypatch.setattr(appmod, "_tt_pull_live_sessions", lambda *a, **k: appmod._tt_set_paused(org, True))
    assert appmod._money_sync_org(org) is False and not seen
    appmod._tt_set_paused(org, False); monkeypatch.undo(); monkeypatch.setattr(appmod, "_tt_request", fake)
    assert rows() == before                                                     # no show was created, renamed or changed
    tt.fail = "statements"; assert appmod._money_sync_org(org) is None
    c = appmod.sdb(org); assert "105005" in M.state(c)["error"]; c.close()
    c = appmod.pdb(); c.execute("DELETE FROM tiktok_shops WHERE org_id=?", (org,)); c.commit(); c.close()


def test_loading_a_live_brings_its_money_and_never_fails(appmod, monkeypatch):
    org = "sm" + uuid.uuid4().hex[:8]; os.makedirs(appmod.org_path(org), exist_ok=True); appmod.sdb_init(org)
    c = appmod.sdb(org); _real(c, "Live A"); c.commit(); c.close()
    go = lambda label="Live A", **k: appmod._money_for_live(org, label, **k); tt = TikTok([], [_order("OLive A%d" % i, est=True) for i in range(2)])
    def fake(method, url, params=None, signed=False, access_token=None, timeout=30, **k):
        assert method == "GET" and timeout <= 30
        return tt(url[len(appmod.TIKTOK_API_BASE):], params)
    monkeypatch.setattr(appmod, "_tt_request", fake)
    before = [tuple(x) for x in appmod.sdb(org).execute("SELECT * FROM shipments ORDER BY 1")]
    _shop(appmod, org, "seller.order.info"); assert go()["state"] == "no_permission" and not tt.calls
    _shop(appmod, org, "seller.order.info,seller.finance.info")
    r = go(); assert (r["state"], r["with_figures"], r["orders"]) == ("estimate", 2, 3) and "estimate" in r["text"]
    kept = lambda: [sorted(repr(tuple(x)[1:] if t == "money_tx" else tuple(x)) for x in appmod.sdb(org).execute("SELECT * FROM " + t)) for t in ("money_tx", "money_statements")]
    was = kept(); assert was[0] and go() == r and go() == r and kept() == was      # pressed again: no second copy of the money
    assert go("no such live")["state"] == "no_orders" and go(budget=0)["state"] == "later"
    tt.fail = "unsettled"; assert go()["state"] == "failed"
    c = appmod.sdb(org); assert M.tiktok_money(c, "Live A")["estimate"] == 16600; c.close()      # a refusal keeps what was there
    monkeypatch.setattr(appmod, "_tt_request", lambda *a, **k: 1 / 0); assert go()["state"] == "failed"
    monkeypatch.setattr(appmod, "_tt_valid_token", lambda *a: 1 / 0); assert go()["state"] == "failed"
    appmod._tt_set_paused(org, True); assert go()["state"] == "paused"; appmod._tt_set_paused(org, False)
    monkeypatch.setattr(appmod, "sdb", lambda *a: 1 / 0); assert go()["state"] == "failed"; monkeypatch.undo()
    assert [tuple(x) for x in appmod.sdb(org).execute("SELECT * FROM shipments ORDER BY 1")] == before
    c = appmod.pdb(); c.execute("DELETE FROM tiktok_shops WHERE org_id=?", (org,)); c.commit(); c.close()


# ── the real page in a real Chrome (GitHub's runners have it) ──
CHROME = shutil.which("google-chrome") or shutil.which("google-chrome-stable")

DRIVER = """<script>(async function(){
  var out={},t=Date.now(),wait=function(ms){return new Promise(function(r){setTimeout(r,ms)})};
  while(!(document.querySelector('.lm .g')&&document.querySelector('#listWrap tr.row'))&&Date.now()-t<15000)await wait(50);
  out.text=(document.getElementById('lmOut')||{}).innerText;out.rows=document.querySelectorAll('#listWrap tr.row').length;
  out.wide=document.documentElement.scrollWidth-innerWidth;
  var q=function(s){return [].slice.call(document.querySelectorAll(s))},R=function(e){return e.getBoundingClientRect()};
  out.cols=q('.lm .g')[0].children;out.cols=[].slice.call(out.cols).filter(function(e,i,a){return R(e).top===R(a[0]).top}).length;
  out.tall=Math.round(R(document.getElementById('lm')).height);out.heights=q('.lm .g>.b').map(function(e){return Math.round(R(e).height)});
  out.seg=q('.lm .strip i').map(function(e){return Math.round(R(e).width)});
  out.hit=q('.lm .b .r').filter(function(e){var a=R(e.children[0]),b=R(e.children[1]);return a.right>b.left+1&&a.top<b.bottom-2&&b.top<a.bottom-2}).map(function(e){return e.innerText});
  out.cut=[].filter.call(document.querySelectorAll('.lm .b,.lm .r,.lm .v'),function(e){return e.scrollWidth>e.clientWidth+1}).map(function(e){return e.innerText});
  await fetch('/__result',{method:'POST',body:JSON.stringify(out)});
})()</script>"""


class _Quiet(WSGIRequestHandler):
    def log_message(self, *a): pass


def _serve(A, org, url, result):
    def app(env, start):
        if env["PATH_INFO"] == "/__go":
            u = dict(user="sm-chrome", name="Admin", role="admin", roles=["admin"], org=org)
            cookie = A.app.session_interface.get_signing_serializer(A.app).dumps(u)
            start("302 Found", [("Location", url + "&" + env.get("QUERY_STRING", "")), ("Set-Cookie", "%s=%s; Path=/" % (A.app.config["SESSION_COOKIE_NAME"], cookie))])
            return [b""]
        if env["PATH_INFO"] == "/__phone":          # Chrome's own window can't be as narrow as a phone; a frame can
            start("200 OK", [("Content-Type", "text/html")])
            return [b'<body style="margin:0"><iframe src="/__go?drive=1" style="border:0;width:390px;height:2000px"></iframe>']
        if env["PATH_INFO"] == "/__result":
            result.append(json.loads(env["wsgi.input"].read(int(env["CONTENT_LENGTH"])))); start("200 OK", []); return [b""]
        if "drive=1" not in env.get("QUERY_STRING", ""): return A.app(env, start)
        head = {}
        body = b"".join(A.app(env, lambda s, h, e=None: head.update(s=s, h=h))).replace(b"</body>", DRIVER.encode() + b"</body>", 1)
        start(head["s"], [(k, v) for k, v in head["h"] if k.lower() not in ("content-length", "x-frame-options", "content-security-policy")] + [("Content-Length", str(len(body)))])
        return [body]
    srv = WSGIServer(("127.0.0.1", 0), _Quiet); srv.set_app(app)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _chrome(url, size, *extra, until=None):
    prof = tempfile.mkdtemp(prefix="chr-")
    p = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", "--no-first-run", "--disable-gpu", "--hide-scrollbars",
                          "--window-size=%d,%d" % size, "--user-data-dir=" + prof, *extra, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        t1 = time.time()
        while time.time() - t1 < 60 and not (until() if until else p.poll() is not None): time.sleep(.1)
    finally:
        p.terminate(); p.wait(15); shutil.rmtree(prof, ignore_errors=True)


LIVE, NEW = "Sample live", "New live"


@pytest.fixture
def company(appmod):
    """A company of its own with one made-up live, so other tests' data is not on the screen."""
    org = "sm" + uuid.uuid4().hex[:8]
    with appmod.update_json(appmod.USERS_FILE) as users:
        users["sm-chrome"] = {"password": "x", "role": "admin", "name": "Admin", "org": org}
    _internal(appmod, org); os.makedirs(appmod.org_path(org), exist_ok=True); appmod.sdb_init(org)
    c = appmod.sdb(org); log, paid, way, uns = [], [], [], []
    for i in range(240):
        sid, oid = "PKG%04d" % i, "ORD%04d" % i; gone = i % 24 == 23; rev = 18 + i * 7 % 35
        st = "cancelled" if gone else "packed" if i < 196 else "picked" if i < 220 else "pending"
        c.execute("INSERT INTO shipments(shipment_id,tracking_code,status,import_label,platform,shipping_fee,buyer_name) VALUES(?,?,?,?,?,?,?)",
                  (sid, "TRK" + sid, st, LIVE, "tiktok", 3.99, "Sample buyer %d" % i))
        c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,revenue,cancelled,created_time,cancel_reason) VALUES(?,?,?,?,1,?,?,?,?)",
                  (sid, oid, str(i % 12), "Sample live PART %d" % (1 + i // 120), rev, int(gone), (T0 + timedelta(seconds=55 * i)).isoformat(),
                   None if not gone else "Customer overdue to pay" if i % 48 == 23 else "Bought by mistake"))
        if gone: continue
        o = _order(oid, sale=rev, ship=-4.6 if i < 150 else 3.99, cust=3.99, fee=round(-.06 * rev, 2), aff=0, promo=round(-.04 * rev, 2), est=i >= 150)
        (paid if i < 90 else way if i < 150 else uns).append(o)
        if i < 150: (paid if i < 90 else way).append(_hold(oid, round(-.1 * rev, 2), release=TS + (34 + i // 60) * M.DAY))
        at = T0 + timedelta(hours=19, seconds=75 * (i // 2))
        if st in ("packed", "picked"):
            for k, act in ((0, "opened"), (50, "item_scanned"), (65, "picked")):
                c.execute("INSERT INTO order_events(shipment_id,at,actor,action) VALUES(?,?,?,?)",
                          (sid, (at + timedelta(seconds=k)).strftime("%Y-%m-%d %H:%M:%S"), "Picker %d" % (i % 2), act))
        if st == "packed": log.append(_log("Packer %d" % (i % 3), "TRK" + sid, T0 + timedelta(hours=16, seconds=95 * (i // 3))))
    for i in range(40):                                                 # a live that just ended: nothing shipped, all estimates
        c.execute("INSERT INTO shipments(shipment_id,tracking_code,status,import_label,platform,shipping_fee) VALUES(?,?,'pending',?,'tiktok',3.99)", ("N%d" % i, "TRKN%d" % i, NEW))
        c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,revenue,cancelled,created_time) VALUES(?,?,'1','Thing',1,50,0,?)",
                  ("N%d" % i, "NEW%d" % i, (T0 + timedelta(days=4, minutes=i)).isoformat()))
        uns.append(_order("NEW%d" % i, sale=50, ship=3.99, cust=3.99, fee=-1.5, aff=0, promo=0, est=True))
    for s in range(12):
        c.execute("INSERT INTO show_product_map(import_label,sticker_sku,part,product_sku) VALUES(?,?,0,?)", (LIVE, str(s), "P%d" % s))
        c.execute("INSERT INTO products(sku,name,avg_cost) VALUES(?,?,?)", ("P%d" % s, "Sample", 0 if s == 11 else 6 + s / 2))
    M.ensure(c); M.sync(c, TikTok([_st("A" + org, paid), _st("B" + org, way, "PROCESSING")], uns), "shop", TS + 6 * M.DAY)
    c.commit(); c.close()
    with open(appmod.log_file(org), "a", newline="") as f: csv.DictWriter(f, fieldnames=appmod.LOG_FIELDS).writerows(log)
    appmod._tt_store_session(org, {"id": "1", "title": "x", "start_time": TS - 300, "end_time": TS + 13500})
    yield org
    with appmod.update_json(appmod.USERS_FILE) as users: users.pop("sm-chrome", None)


@pytest.mark.skipif(not CHROME, reason="needs Google Chrome")
@pytest.mark.parametrize("path,size,cols", [("/__go?drive=1", (1366, 1150), 4), ("/__go?drive=1", (820, 1150), 2), ("/__phone", (600, 2100), 2)])
def test_the_page_in_a_browser(appmod, company, path, size, cols):
    from urllib.parse import quote
    res = []; srv = _serve(appmod, company, "/admin/shipments?show=" + quote(LIVE), res)
    try: _chrome("http://localhost:%d%s" % (srv.server_port, path), size, until=lambda: res)
    finally: srv.shutdown()
    assert res, "the page never answered"
    r = res[0]; t = r["text"] or ""; print(json.dumps(r, ensure_ascii=False))
    order = ["Sold", "Commissions and fees", "Shipping", "Customers paid", "We paid", "Cancellations", "Picked", "Packed",
             "Live length", "Net working time", "In TikTok\u2019s reserve", "Product cost", "Units without a cost", "Parts of this live", "Part 1", "Part 2", "What is left", "Where that money is"]
    at = [t.find(x) for x in order]; assert -1 not in at and at == sorted(at), (order, at, t)
    assert "3 h 50 min" in t and "Profit, at most" in t and r["rows"] == 240
    assert re.search(r"Cancellations\s+5\s", t) and re.search(r"Never paid\s+5\s", t)
    assert r["wide"] <= 0 and not r["cut"] and not r["hit"] and r["cols"] == cols, r
    assert "Not picked yet" not in t and "Product has no cost in Inventory\n" in t and re.search(r"have a cost \u00b7 9\d%", t)
    assert "Labels so far" in t and "Left before the other shipping labels" in t and "Not settled yet" in t


@pytest.mark.skipif(not CHROME, reason="needs Google Chrome")
def test_a_new_live_says_what_is_not_known_yet(appmod, company):
    from urllib.parse import quote
    res = []; srv = _serve(appmod, company, "/admin/shipments?show=" + quote(NEW), res)
    try: _chrome("http://localhost:%d/__go?drive=1" % srv.server_port, (1366, 1150), until=lambda: res)
    finally: srv.shutdown()
    t = res[0]["text"]; print(t)
    assert "Label cost not known yet" in t and "TikTok charges it after delivery" in t and "$159.60" in t
    assert "TikTok\u2019s estimate for all 40 orders" in t and "TikTok commission (3.0%)" in t
    assert "It fills in as the live is picked" in t and "0 of 40 units have a cost" in t and re.search(r"Not picked yet\s+40\s", t)
    assert "Left before shipping labels" in t and "\u2212$159.60" not in t and "$0.00" not in t.split("Cancellations")[0]
