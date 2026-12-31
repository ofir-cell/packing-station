"""Packing Pace: boxes per packing hour by clock hour, before vs after a change. Admin only."""
import csv
from datetime import datetime, timedelta

import pytest

import pack_pace as P

SINCE = datetime(2026, 5, 15, 0, 0)


def _run(worker, start, n, gap, tag="", dur=20):
    """n boxes, one every `gap` seconds; the first save lands `gap` after `start`."""
    out = []
    for i in range(n):
        t = start + timedelta(seconds=gap * (i + 1))
        out.append({"tracking_number": "%s%s%d%d" % (tag, worker, start.toordinal() * 100 + start.hour, i),
                    "station": "S1", "date": t.strftime("%Y-%m-%d"), "time": t.strftime("%H:%M:%S"),
                    "duration_seconds": str(dur), "video_file": "", "photo_file": "", "worker": worker})
    return out


def _day(d, h=9):
    return datetime(2026, 5, d, h, 0)


def test_pace_is_per_packing_hour_and_a_break_is_left_out():
    # 30 boxes at 60 s, a 40-minute break, 30 more at 60 s.
    rows = _run("Ann", _day(10), 30, 60, "a") + _run("Ann", _day(10) + timedelta(minutes=70), 30, 60, "b")
    n, h = P._sum(P.boxes(rows))
    assert n == 60
    assert P._pace(n, h) == pytest.approx(60, rel=.05)      # not 60 boxes over the 100-minute span


def test_a_box_filmed_twice_is_one_box_but_its_time_counts():
    rows = _run("Ann", _day(10), 10, 60)
    again = dict(rows[-1], time="09:11:00")
    n, h = P._sum(P.boxes(rows + [again]))
    assert n == 10 and h * 3600 == pytest.approx(20 + 9 * 60 + 60)


def test_a_slow_box_longer_than_the_break_limit_is_packing():
    rows = _run("Ann", _day(10), 1, 60)
    slow = dict(rows[0], tracking_number="slow", time="09:16:00", duration_seconds="890")
    assert [e["sec"] for e in P.boxes(rows + [slow])] == [20, 900]


def test_bad_rows_do_not_break_it():
    rows = _run("Ann", _day(10), 2, 60)
    rows += [dict(rows[0], time=""), dict(rows[0], date=None), dict(rows[1], duration_seconds="x", time="09:03:00"),
             dict(rows[1], duration_seconds="999999", time="23:00:00", tracking_number="z", worker=None)]
    ev = P.boxes(rows)
    assert len(ev) == 4 and {e["worker"] for e in ev} == {"Ann", "Unknown"}
    assert all(e["sec"] <= P.MAX_VIDEO_SEC for e in ev)


def _before(gaps, worker="Ann", hour=9):
    r = []
    for i, g in enumerate(gaps):
        r += _run(worker, _day(5 + i, hour), 7200 // g, g)
    return r


def test_same_hours_are_compared_with_each_other():
    # Mornings run at 60/h and evenings at 30/h, before and after alike. After has only a morning:
    # a plain average would call that a gain.
    before = _before([60] * 5) + _before([120] * 5, hour=18)
    d = P.report(before + _run("Ann", _day(15), 120, 60), SINCE, _day(16, 0), 14)
    assert d["after"]["pace"] > d["before"]["pace"] * 1.2
    assert abs(d["change"]) < 2


def test_same_packers_ignores_who_was_on_shift():
    # Fast Ann and slow Bob before; only Ann after, at her usual pace.
    before = _before([60] * 5) + _before([120] * 5, "Bob")
    d = P.report(before + _run("Ann", _day(15), 120, 60), SINCE, _day(16, 0), 14)
    assert d["change"] > 20 and abs(d["same_packers"]) < 2
    bob = [r for r in d["packers"] if r["name"] == "Bob"][0]
    assert bob["change"] is None and bob["after_boxes"] == 0


def _after(gap, n):
    r = []
    for i in range(n):
        r += _run("Ann", _day(15 + i), 7200 // gap, gap)
    return r


@pytest.mark.parametrize("gap,days,word", [(45, 4, "faster"), (80, 4, "slower"), (59, 4, "same"), (45, 1, "early")])
def test_verdict(gap, days, word):
    d = P.report(_before([58, 60, 62, 59, 61, 60]) + _after(gap, days), SINCE, _day(20, 0), 14)
    assert d["verdict"] == word
    assert d["after_days"] == days and d["before_days"] == 6 and d["swing"] < 5


def test_too_little_before_never_gives_a_verdict():
    d = P.report(_before([60, 60]) + _after(40, 4), SINCE, _day(20, 0), 14)
    assert d["verdict"] == "early" and d["swing"] is None
    assert P.report([], SINCE, _day(20, 0), 14)["verdict"] == "none"


def test_one_packer_and_the_period_edges():
    before = _before([60] * 5) + _before([120] * 5, "Bob")
    old = _run("Ann", datetime(2026, 4, 1, 9), 10, 60, "old")
    d = P.report(old + before + _after(30, 1), SINCE, _day(20, 0), 14, worker="Ann")
    assert d["before"]["boxes"] == 600 and d["before"]["packers"] == 1
    assert d["after"]["boxes"] == 240 and d["change"] == pytest.approx(100, abs=3)
    assert d["names"] == ["Ann", "Bob"]


def test_lighter_boxes_are_reported():
    b, a = _before([60] * 5), _after(45, 3)
    items = {r["tracking_number"]: 4 for r in b}
    items.update({r["tracking_number"]: 2 for r in a})
    d = P.report(b + a, SINCE, _day(20, 0), 14, items=items)
    assert d["before"]["items_per_box"] == 4 and d["items_change"] == -50


# ── the server: who may see it, and that it reads this company's log ──

def _as(client, appmod, role, extra=()):
    # A real user record: the server re-reads the role from it on every request.
    with appmod.update_json(appmod.USERS_FILE) as users:
        users["u-" + role] = {"password": "x", "role": role, "name": "U " + role,
                              "extra_roles": list(extra), "org": appmod.DEFAULT_ORG}
    with client.session_transaction() as s:
        s.clear()
        s.update(user="u-" + role, name="U " + role, role=role, roles=[role, *extra], org=appmod.DEFAULT_ORG)
    client.set_cookie("csrf_token", "tok")
    return client


@pytest.mark.parametrize("role", ["manager", "cs", "host", "worker", "picker", "assistant"])
def test_only_admin_opens_the_page_and_the_data(appmod, client, role):
    c = _as(client, appmod, role)
    assert c.get("/admin/pack-pace").status_code == 403
    r = c.get("/api/pack-pace")
    assert r.status_code == 403 and b"packers" not in r.data
    assert "/admin/pack-pace" not in c.get("/home").data.decode()


def test_signed_out_sees_nothing(client):
    assert client.get("/admin/pack-pace").status_code in (301, 302, 401)
    assert client.get("/api/pack-pace").status_code in (301, 302, 401)


def test_the_access_matrix_cannot_open_it(appmod, client, monkeypatch):
    monkeypatch.setattr(appmod, "_page_granted", lambda *a, **k: True)
    c = _as(client, appmod, "manager")
    assert c.get("/admin/pack-pace").status_code == 403 and c.get("/api/pack-pace").status_code == 403
    assert not [p for p in appmod.PAGES if "pack-pace" in p[1]]


def test_admin_gets_page_link_and_numbers(appmod, admin):
    html = admin.get("/admin/pack-pace")
    assert html.status_code == 200 and b"/api/pack-pace" in html.data and b"__DEFSINCE__" not in html.data
    assert "/admin/pack-pace" in admin.get("/home").data.decode()
    day = (datetime.now() - timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    rows = _run("Pace Tester", day - timedelta(days=1), 60, 60) + _run("Pace Tester", day, 80, 45)
    with open(appmod.log_file(appmod.DEFAULT_ORG), "a", newline="") as f:
        csv.DictWriter(f, fieldnames=appmod.LOG_FIELDS).writerows(rows)
    d = admin.get("/api/pack-pace?worker=Pace%20Tester&days=14&since=" + day.strftime("%Y-%m-%dT00:00")).get_json()
    assert d["ok"] and d["before"]["boxes"] == 60 and d["after"]["boxes"] == 80
    assert d["after"]["pace"] == pytest.approx(80, abs=2) and d["verdict"] == "early"


@pytest.mark.parametrize("q", ["since=nope", "since=2026-05-10T10:00&until=2026-05-09T10:00", "since=2999-01-01T00:00",
                               "since=2026-05-10T10:00%2B02:00", "since=2020-01-01T00:00", "days=x"])
def test_bad_dates_are_refused(admin, q):
    r = admin.get("/api/pack-pace?" + q)
    assert r.status_code == 400 and r.get_json()["error"]
