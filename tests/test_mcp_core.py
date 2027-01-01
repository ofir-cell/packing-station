"""Claude connector, the questions themselves: right numbers, one company, no buyer details,
no writes. Runs without booting the app (mcp_connector.core is plain sqlite3)."""
import importlib.util
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

import pytest

_P = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mcp_connector", "core.py")
_s = importlib.util.spec_from_file_location("mcp_core_alone", _P)
core = importlib.util.module_from_spec(_s); sys.modules["mcp_core_alone"] = core; _s.loader.exec_module(core)

PII = ("Zelda Buyerson", "zelda_wins", "12 Secret Lane", "33324", "Hiddenville")
TODAY = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
Y = TODAY - timedelta(days=1)
RULES = [{"name": "Alpha LLC", "shops": ["Alpha Shop"], "lives": ["alpha", "wn show"]},
         {"name": "Beta Inc", "shops": ["shop-b"], "lives": ["beta"]}]


def us(dt):
    return dt.strftime("%m/%d/%Y ") + dt.strftime("%I:%M:%S %p").lstrip("0")


@pytest.fixture
def world(tmp_path):
    ship, plat, log = tmp_path / "s.db", tmp_path / "p.db", tmp_path / "log.csv"
    c = sqlite3.connect(ship)
    c.execute("""CREATE TABLE shipments(shipment_id TEXT PRIMARY KEY, tracking_code TEXT, buyer_username TEXT, buyer_name TEXT,
        address_full TEXT, postal_code TEXT, status TEXT, platform TEXT, show_date TEXT, import_label TEXT, imported_at TEXT,
        picked_by TEXT, packed_at TEXT, packed_by TEXT, hold INTEGER, delivery_status TEXT, delivered_at TEXT, ship_by INTEGER)""")
    c.execute("""CREATE TABLE shipment_items(id INTEGER PRIMARY KEY, shipment_id TEXT, order_id TEXT, sku TEXT, product_name TEXT,
        quantity INTEGER, revenue REAL, cancelled INTEGER DEFAULT 0, cancel_reason TEXT, created_time TEXT, picked INTEGER DEFAULT 0,
        buyer_city TEXT)""")
    p = sqlite3.connect(plat)
    p.execute("CREATE TABLE tiktok_shops(org_id TEXT, shop_id TEXT, shop_name TEXT, active INTEGER)")
    p.execute("CREATE TABLE tiktok_orders(org_id TEXT, order_id TEXT, shop_id TEXT)")
    p.execute("""CREATE TABLE tiktok_events(id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id TEXT, org_id TEXT, type INTEGER,
        order_id TEXT, status TEXT, payload TEXT, received_at TEXT)""")
    p.executemany("INSERT INTO tiktok_shops VALUES(?,?,?,1)",
                  [("o1", "shop-a", "Alpha Shop"), ("o1", "shop-b", "Beta Shop"), ("o2", "shop-x", "Rival Shop")])

    def ship_row(sid, live, status, sold, items, platform="tiktok", trk=None, **k):
        c.execute("""INSERT INTO shipments(shipment_id,tracking_code,buyer_username,buyer_name,address_full,postal_code,status,platform,
                     show_date,import_label,imported_at,packed_by,packed_at,ship_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (sid, trk or "TRK" + sid, "zelda_wins", "Zelda Buyerson", "12 Secret Lane", "33324", status, platform,
                   sold.date().isoformat(), live, (sold + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M:%S"),
                   k.get("packed_by"), k.get("packed_at"), k.get("ship_by", 0)))
        for oid, name, qty, rev, cx in items:
            c.execute("""INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,revenue,cancelled,cancel_reason,
                         created_time,buyer_city) VALUES(?,?,?,?,?,?,?,?,?,'Hiddenville')""",
                      (sid, oid, "7", name, qty, rev, cx, "Changed mind" if cx else None,
                       us(sold) if platform == "tiktok" else sold.isoformat()))

    late = Y.replace(hour=23, minute=30)
    ship_row("P1", "Evening · 1", "packed", late, [("O100001", "Lip Kit Part 1", 1, 10.0, 0), ("O100002", "Lip Kit Part 2", 1, 20.5, 0)],
             packed_by="Ana P", packed_at="2026-01-02 03:04:05")
    ship_row("P2", "Evening · 1", "pending", late + timedelta(hours=1), [("O100003", "Mask for @zelda_wins", 2, 30.0, 0), ("O100004", "Mask", 1, 9.0, 1)])
    ship_row("P3", "Evening · 1", "giveaway", late, [("O100005", "Givvy", 1, 0, 0)])
    ship_row("cancel_9", "Evening · 1", "cancelled", late, [("O100009", "Serum", 1, 0, 1)])
    ship_row("P4", "Late drop", "picked", Y, [("O200001", "Ring", 1, 500.0, 0)], ship_by=int((datetime.now() - timedelta(hours=5)).timestamp()))
    ship_row("P5", "WN Show", "issue", Y, [("W300001", "Cream", 1, 7.0, 0)], platform="whatnot")
    ship_row("P6", "Mystery", "pending", Y, [("Z400001", "Thing", 1, 99.0, 0)])
    now = datetime.now(timezone.utc)

    def ev(org, shop, oid, status, ago_h):
        p.execute("INSERT INTO tiktok_events(shop_id,org_id,type,order_id,status,payload,received_at) VALUES(?,?,1,?,?,?,?)",
                  (shop, org, oid, status, json.dumps({"name": "Zelda Buyerson"}), (now - timedelta(hours=ago_h)).strftime("%Y-%m-%d %H:%M:%S")))
    for i in range(300):
        ev("o1", "shop-a", "OLD%05d" % i, "DELIVERED", 90)
    for o in ("O100001", "O100002", "O100003", "O100005"):
        ev("o1", "shop-a", o, "AWAITING_SHIPMENT", 20)
    ev("o1", "shop-b", "O200001", "AWAITING_SHIPMENT", 19)
    ev("o2", "shop-x", "RIVAL01", "AWAITING_SHIPMENT", 3)
    ev("o1", "shop-a", "O100003", "CANCEL", 2)
    c.commit(); c.close(); p.commit(); p.close()
    log.write_text("tracking_number,station,date,time,duration_seconds,video_file,photo_file,worker\n"
                   "TRKP1,S1,2026-01-01,22:04:05,41.5,S1_TRKP1_220405.webm,None,Ana P\n")
    paths = (str(ship), str(plat), str(log))

    def make(org="o1", rules=RULES, **k):
        return core.Reader(org, *paths, businesses=core.Businesses(rules), base_url="https://x.test", **k)
    make.paths = paths
    return make


def ask(world, tool, _r=None, **args):
    with (_r or world()) as r:
        return core.call_tool(r, tool, args)


def _live(d, name):
    return next(x for x in d["lives"] if x["live"] == name)


def test_live_numbers(world):
    d = ask(world, "get_live", live="evening")           # a unique part of the name is enough
    assert d["sales"] == 60.5 and d["orders"] == 3 and d["units"] == 4
    assert d["cancelled_orders"] == 2 and d["cancelled_units"] == 2 and d["giveaway_packages"] == 1
    assert d["average_order"] == round(60.5 / 3, 2) and d["minutes_first_to_last_sale"] == 60
    assert d["packages"] == {"to_ship": 2, "packed": 1, "picked_waiting_to_pack": 0, "not_picked_yet": 1,
                             "flagged_issue": 0, "cancelled": 1}
    assert d["top_products"][0]["product"] == "Lip Kit" and d["top_products"][0]["sales"] == 30.5
    assert len(d["by_hour"]) == 2 and sum(h["sales"] for h in d["by_hour"]) == 60.5
    assert d["cancel_reasons"] == [{"reason": "Changed mind", "orders": 2}]
    assert d["cancelled_on_tiktok_after_loading"]["not_packed_yet"] == ["O100003"]


def test_businesses_never_mix(world):
    d = ask(world, "list_lives")
    # neither live name says whose it is: the shop on TikTok's notifications decides
    assert _live(d, "Evening · 1")["business"] == "Alpha LLC" and _live(d, "Evening · 1")["shop"] == "Alpha Shop"
    assert _live(d, "Late drop")["business"] == "Beta Inc"
    assert _live(d, "WN Show")["business"] == "Alpha LLC"
    assert _live(d, "Mystery")["business"] == core.UNASSIGNED
    t = d["totals_by_business"]
    assert t["Alpha LLC"]["sales"] == 67.5 and t["Beta Inc"]["sales"] == 500.0 and t[core.UNASSIGNED]["sales"] == 99.0
    assert not any(k.startswith("total") and k != "totals_by_business" for k in d)
    assert {x["live"] for x in ask(world, "list_lives", business="beta")["lives"]} == {"Late drop"}
    with pytest.raises(core.ToolError):
        ask(world, "list_lives", business="nobody")


def test_unknown_or_conflicting_is_unassigned(world):
    b = core.Businesses(RULES)
    assert b.of("Beta night", {"id": "shop-a", "name": "Alpha Shop"}) == core.UNASSIGNED
    assert b.of("alpha and beta") == core.UNASSIGNED and b.of("Beta night") == "Beta Inc"
    for raw in ("", "{oops", "[]", '{"o1": "x"}', '{"o2": []}'):
        assert core.load_business_rules(raw, "o1").of("alpha") == core.UNASSIGNED
    assert {x["business"] for x in ask(world, "list_lives", _r=world(rules=[]))["lives"]} == {core.UNASSIGNED}


def test_daily_results_split_at_midnight(world):
    d = ask(world, "get_daily_results", business="Alpha")
    by = {(x["day"], x["platform"]): x for x in d["days"]}
    y, t = Y.date().isoformat(), TODAY.date().isoformat()
    assert by[(y, "tiktok")]["sales"] == 30.5 and by[(t, "tiktok")]["sales"] == 30.0
    assert by[(y, "whatnot")]["sales"] == 7.0 and d["totals_by_business"]["Alpha LLC"]["sales"] == 67.5


def test_orders_to_ship(world):
    d = ask(world, "list_orders_to_ship")
    assert d["waiting_by_business"] == {"Alpha LLC": 2, "Beta Inc": 1, core.UNASSIGNED: 1}
    assert d["packages"][0]["package"] == "P4"            # a known deadline comes first
    late = next(x for x in d["lives"] if x["live"] == "Late drop")
    assert late["past_ship_by"] == 1 and late["ship_by_known_for"] == 1
    assert [p["package"] for p in ask(world, "list_orders_to_ship", stage="to_pack")["packages"]] == ["P4"]


def test_find_order_by_any_number(world):
    for code in ("O100001", "TRKP1"):
        d = ask(world, "find_order", code=code)
        pk = d["packages"][0]
        assert d["found"] and pk["package"] == "P1" and pk["packed_by"] == "Ana P" and pk["business"] == "Alpha LLC"
        assert pk["packing_videos"][0]["link"] == "https://x.test/media/video/S1_TRKP1_220405.webm"
    assert ask(world, "find_order", code="O100003")["packages"][0]["orders"][0]["tiktok_status"]["status"] == "CANCEL"
    assert ask(world, "find_order", code="OLD00001")["tiktok_status"]["status"] == "DELIVERED"   # seen, not loaded
    assert ask(world, "find_order", code="NOPE12345")["found"] is False
    for bad in ("%%%%%%", "a", "x' OR 1=1", None):
        with pytest.raises(core.ToolError):
            ask(world, "find_order", code=bad)


def test_activity_is_windowed_and_per_shop(world):
    d = ask(world, "get_tiktok_activity", hours=24)
    a = next(s for s in d["shops"] if s["shop"] == "Alpha Shop")
    assert a["orders_with_updates"] == 4 and a["latest_status"] == {"AWAITING_SHIPMENT": 3, "CANCEL": 1}
    assert sum(h["orders"] for h in a["new_orders_by_hour"]) == 4
    assert {s["shop"] for s in ask(world, "get_tiktok_activity", hours=5)["shops"]} == {"Alpha Shop"}
    with pytest.raises(core.ToolError):
        ask(world, "get_tiktok_activity", hours=5000)


ALL = [("get_overview", {}), ("list_lives", {}), ("get_live", {"live": "Evening · 1"}), ("get_daily_results", {}),
       ("list_orders_to_ship", {}), ("find_order", {"code": "O100003"}), ("get_tiktok_activity", {})]


def test_no_buyer_details_in_any_answer(world):
    assert {t for t, _ in ALL} == {t["name"] for t in core.TOOLS}
    for tool, args in ALL:
        text = json.dumps(ask(world, tool, **args), ensure_ascii=False)
        assert not [p for p in PII if p.lower() in text.lower()], tool


def test_another_company_sees_nothing_of_this_one(world):
    for tool, args in (("get_tiktok_activity", {}), ("get_overview", {})):
        text = json.dumps(ask(world, tool, _r=world(org="o1"), **args))
        assert "Rival" not in text and "RIVAL" not in text
    with world(org="o2") as r:
        assert [s["name"] for s in r.shops().values()] == ["Rival Shop"]
        assert r._shop_ids(["O100001", "RIVAL01"]) == {"RIVAL01": "shop-x"}


def test_sqlite_itself_refuses_writes(world):
    with world() as r:
        for path in world.paths[:2]:
            with pytest.raises(sqlite3.OperationalError):
                r._db(path).execute("CREATE TABLE x(a)")
        with pytest.raises(sqlite3.OperationalError):
            r._db(world.paths[0]).execute("UPDATE shipments SET status='packed'")


def test_slow_questions_are_cut_off(world):
    with world(seconds=-1) as r, pytest.raises(core.ToolError, match="too long"):
        r._ship("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM n WHERE i<5000000) SELECT MAX(i) FROM n")


def test_bad_arguments_are_explained(world):
    for tool, args in (("list_lives", {"from_date": "yesterday"}), ("list_lives", {"from_date": "2026-01-01", "to_date": "2026-12-01"}),
                       ("list_lives", {"from_date": "2026-02-01", "to_date": "2026-01-01"}), ("list_lives", {"org": "o2"}),
                       ("get_live", {}), ("get_live", {"live": "nothing like it"}), ("list_orders_to_ship", {"stage": "x"})):
        with pytest.raises(core.ToolError):
            ask(world, tool, **args)
    with pytest.raises(KeyError):
        ask(world, "drop_tables")


@pytest.mark.parametrize("raw,want", [("12/31/2026 12:05:09 AM", (0, 5)), ("12/31/2026 12:05:09 PM", (12, 5)),
                                      ("12/31/2026 9:31:22 PM", (21, 31)), ("2026-12-31T21:31:22", (21, 31)),
                                      ("2026-12-31 21:31", (21, 31)), ("2026-12-31", (0, 0))])
def test_sale_times(raw, want):
    d = core.parse_sale_time(raw)
    assert (d.hour, d.minute) == want and d.date().isoformat() == "2026-12-31"


def test_unreadable_times():
    for raw in ("", None, "soon", "13/45/2026", "2026-02-31 10:00"):
        assert core.parse_sale_time(raw) is None
