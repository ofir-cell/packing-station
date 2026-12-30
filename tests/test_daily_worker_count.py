"""Every packer sees the packages they packed today and every picker the orders they picked today,
and the number goes up with each one (not on a timer). One number, their own: no rank, no names.
"""
import csv, io, os, time, uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime as real_datetime

import pytest


def _login(appmod, name, role="worker"):
    c = appmod.app.test_client()
    with c.session_transaction() as s:
        s.clear()
        s.update(user=name, name=name, role=role, roles=[role], org=appmod.DEFAULT_ORG, station="S1")
    c.set_cookie("csrf_token", "tok")
    return c


H = {"X-CSRF-Token": "tok"}


def _name(): return "W" + uuid.uuid4().hex[:8]
def _trk(): return "9400" + uuid.uuid4().hex[:12]


def _pack(c, trk):
    d = c.post("/api/upload", data={"tracking": trk, "station": "S1", "duration": "12",
               "video": (io.BytesIO(b"\x1a\x45\xdf\xa3x"), trk + ".webm")}, headers=H).get_json()
    assert d["ok"], d
    return d["today"]


def _packed(c): return c.get("/api/pack/mystats").get_json()["count"]
def _picked(c): return c.get("/api/pick/my-stats").get_json()["today"]


def _order(appmod, **kw):
    sid = "DC" + uuid.uuid4().hex[:10]
    row = dict(shipment_id=sid, tracking_code=_trk(), status="pending", import_label="DC live", platform="tiktok", **kw)
    db = appmod.sdb(appmod.DEFAULT_ORG)
    db.execute("INSERT INTO shipments(%s) VALUES(%s)" % (",".join(row), ",".join("?" * len(row))), list(row.values()))
    db.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity) VALUES(?,?,'1','X',1)", (sid, "O" + sid))
    db.commit(); db.close()
    return sid, row["tracking_code"]


def _log(appmod, *rows):
    with open(appmod.log_file(appmod.DEFAULT_ORG), "a", newline="") as f:
        csv.writer(f).writerows(rows)


# ── packers ───────────────────────────────────────────────────────────────────
def test_each_box_adds_one_right_away(appmod):
    me = _login(appmod, _name())
    assert _packed(me) == 0
    for n in (1, 2, 3):
        assert _pack(me, _trk()) == n          # on the box's own response
        assert _packed(me) == n                # and on the next page load


def test_same_package_filmed_again_is_one(appmod):
    me = _login(appmod, _name()); t = _trk()
    assert [_pack(me, t), _pack(me, t), _pack(me, _trk())] == [1, 1, 2]


def test_a_failed_save_does_not_count(appmod):
    me = _login(appmod, _name())
    assert not me.post("/api/upload", data={"tracking": "bad code!"}, headers=H).get_json()["ok"]
    assert _packed(me) == 0


def test_only_my_own_boxes_and_no_rank(appmod):
    a, b = _login(appmod, _name()), _login(appmod, _name())
    _pack(a, _trk()); _pack(a, _trk()); _pack(b, _trk())
    assert (_packed(a), _packed(b)) == (2, 1)
    assert set(a.get("/api/pack/mystats").get_json()) == {"ok", "count"}


def test_yesterdays_boxes_do_not_count(appmod):
    n = _name()
    _log(appmod, [_trk(), "S1", "2020-01-01", "23:59:59", 5, "", "", n])
    assert _packed(_login(appmod, n)) == 0


def test_stations_saving_at_the_same_moment(appmod):
    names = [_name() for _ in range(4)]
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda i: _pack(_login(appmod, names[i % 4]), _trk()), range(40)))
    assert [_packed(_login(appmod, n)) for n in names] == [10] * 4


# ── pickers ───────────────────────────────────────────────────────────────────
def test_each_picked_order_adds_one_and_packing_keeps_it(appmod):
    n = _name(); me = _login(appmod, n, "picker"); packer = _login(appmod, _name())
    orders = [_order(appmod) for _ in range(3)]
    for i, (sid, _) in enumerate(orders, 1):
        assert me.post("/api/pick/complete/" + sid, headers=H).get_json() == {"ok": True, "today": i}
        assert _picked(me) == i
    assert not me.post("/api/pick/complete/" + orders[0][0], headers=H).get_json()["ok"]   # twice is once
    assert _pack(packer, orders[0][1]) == 1        # packed by someone else: each keeps their own work
    assert (_picked(me), _packed(me), _picked(packer)) == (3, 0, 0)


def test_an_undone_pick_comes_off(appmod, admin):
    me = _login(appmod, _name(), "picker"); sid, _ = _order(appmod)
    me.post("/api/pick/complete/" + sid, headers=H)
    r = admin.post("/api/shipment/%s/revert" % sid, json={"to": "pending"}, headers=admin.csrf)
    assert r.get_json()["ok"], r.get_json()
    assert _picked(me) == 0


# ── the day ───────────────────────────────────────────────────────────────────
@pytest.fixture
def new_york(appmod, monkeypatch):
    """The production clock (TZ is New York there), set to a given moment."""
    old = os.environ.get("TZ")
    os.environ["TZ"] = "America/New_York"; time.tzset()

    def at(*a):
        class Clock(real_datetime):
            @classmethod
            def now(cls, tz=None): return cls(*a) if tz is None else real_datetime.now(tz)
        monkeypatch.setattr(appmod, "datetime", Clock)
    yield at
    os.environ.pop("TZ") if old is None else os.environ.update(TZ=old)
    time.tzset()


def test_day_is_new_york_midnight_to_midnight(appmod, new_york):
    n = _name()
    def work(picks_utc, packs_local):
        for at in picks_utc: _order(appmod, picked_by=n, picked_at=at)
        for day, t in packs_local: _log(appmod, [_trk(), "S1", day, t, 5, "", "", n])

    def counts():
        from flask import session
        db = appmod.sdb(appmod.DEFAULT_ORG)
        with appmod.app.test_request_context("/"):
            session["org"] = appmod.DEFAULT_ORG
            out = (appmod._picked_today(db, n), appmod._packed_today(n))
        db.close(); return out

    # picks are stored in UTC: 11:59 PM on the 29th, then 12:01 AM, 6:30 PM, 8:30 PM and 11:59 PM on the 30th
    work(["2026-12-30 04:59:00", "2026-12-30 05:01:00", "2026-12-30 23:30:00", "2026-12-31 01:30:00", "2026-12-31 04:59:00"],
         [("2026-12-29", "23:59:00"), ("2026-12-30", "00:01:00"), ("2026-12-30", "20:30:00")])
    new_york(2026, 12, 30, 23, 59, 30)
    assert appmod._today_start_utc() == "2026-12-30 05:00:00"
    assert counts() == (4, 2)                      # the evening still belongs to the same day
    new_york(2026, 12, 31, 0, 0, 30)
    assert counts() == (0, 0)                      # midnight starts from zero
    work(["2026-12-31 05:01:00"], [("2026-12-31", "00:01:00")])
    assert counts() == (1, 1)
    new_york(2026, 7, 1, 21, 0, 0)
    assert appmod._today_start_utc() == "2026-07-01 04:00:00"     # summer time


# ── the screens ───────────────────────────────────────────────────────────────
def test_pack_screen_shows_the_count(appmod):
    html = _login(appmod, _name()).get("/?force=pack").get_data(as_text=True)
    assert html.count('class="todayN"') == 2 and "showToday(d.today)" in html
    assert "Packed today:" in html and "Empacados hoy:" in html
    assert 'id="todayStat" style="display:none' not in html


def test_pick_screen_shows_today_only_to_floor_staff(appmod):
    html = _login(appmod, _name(), "picker").get("/pick").get_data(as_text=True)
    assert 'body[data-role="picker"] .stats-row{display:none' not in html
    assert 'body[data-role="picker"] .session-stat:not(.brand)' in html   # session / week stay hidden
    assert "picked today" in html and "recolectados hoy" in html
