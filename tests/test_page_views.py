"""Temporary HTML page-view log.

PAGE_VIEW_LOG_UNTIL (ISO date, UTC) turns logging on through that day. Unset,
unparseable, or in the past leaves it off. Only GET HTML pages are stored, in
the session org's shipments.db, as the Flask url rule plus role and username.
"""
import os
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone


def _mk_org(appmod, prefix="pv"):
    org = prefix + uuid.uuid4().hex[:8]
    c = appmod.pdb()
    c.execute(
        "INSERT INTO organizations(org_id,company_name,brand_mark,sub_status,plan,active) "
        "VALUES(?,?,?,'active','pro',1)",
        (org, org, org[:12].upper()))
    c.commit()
    c.close()
    appmod.provision_org(org)
    return org


def _login(appmod, role, org, name=None):
    name = name or role
    uname = "%s-%s" % (role, uuid.uuid4().hex[:8])
    with appmod.update_json(appmod.USERS_FILE) as users:
        users[uname] = {"password": "x", "role": role, "name": name, "org": org}
    client = appmod.app.test_client()
    with client.session_transaction() as s:
        s.update(user=uname, role=role, roles=[role], name=name, org=org)
    client.set_cookie("csrf_token", "tok")
    return client, uname


def _views(appmod, org):
    path = appmod.shipments_db_path(org)
    if not os.path.isfile(path):
        return []
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    try:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='page_views'").fetchone():
            return []
        return [dict(r) for r in c.execute(
            "SELECT ts,route,role,user_id FROM page_views ORDER BY id").fetchall()]
    finally:
        c.close()


def _columns(appmod, org):
    c = sqlite3.connect(appmod.shipments_db_path(org))
    try:
        return [r[1] for r in c.execute("PRAGMA table_info(page_views)").fetchall()]
    finally:
        c.close()


def _table(html, table_id):
    m = re.search(r'<table id="%s">.*?</table>' % table_id, html, re.S)
    assert m, "missing table %s" % table_id
    return m.group(0)


def _opens(html, table_id, attr, key):
    chunk = _table(html, table_id)
    m = re.search(r'%s="%s".*?<td class="n">(\d+)</td>' % (attr, re.escape(key)), chunk, re.S)
    assert m, "%s %s not in %s" % (attr, key, table_id)
    return int(m.group(1))


def test_logging_follows_until_date(appmod, monkeypatch):
    org = _mk_org(appmod)
    client, _user = _login(appmod, "admin", org)

    def hit():
        r = client.get("/admin/equipment")
        assert r.status_code == 200, r.status_code
        return _views(appmod, org)

    monkeypatch.delenv("PAGE_VIEW_LOG_UNTIL", raising=False)
    assert hit() == []
    monkeypatch.setenv("PAGE_VIEW_LOG_UNTIL", "not-a-date")
    assert hit() == []
    monkeypatch.setenv("PAGE_VIEW_LOG_UNTIL", "2026/12/22")
    assert hit() == []
    yesterday = (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()
    monkeypatch.setenv("PAGE_VIEW_LOG_UNTIL", yesterday + "T23:59:59Z")
    assert hit() == []

    today = datetime.now(timezone.utc).date().isoformat()
    monkeypatch.setenv("PAGE_VIEW_LOG_UNTIL", today)
    assert len(hit()) == 1
    # A full ISO datetime uses the date prefix. Whitespace is ignored.
    monkeypatch.setenv("PAGE_VIEW_LOG_UNTIL", "  2099-01-01T00:00:00Z  ")
    assert len(hit()) == 2
    monkeypatch.setenv("PAGE_VIEW_LOG_UNTIL", yesterday)
    assert len(hit()) == 2


def test_html_pages_store_rule_role_and_username(appmod, monkeypatch):
    monkeypatch.setenv("PAGE_VIEW_LOG_UNTIL", "2099-12-31")
    org = _mk_org(appmod)
    admin, admin_user = _login(appmod, "admin", org, name="Ada Admin")
    secret = "qsecret-" + uuid.uuid4().hex
    screens = [
        "/admin/equipment?keep=" + secret,
        "/admin/geo-analytics",
        "/leaderboard?window=month&token=" + secret,
        "/admin/repeat-customers",
        "/admin/data-check",
    ]
    for path in screens:
        r = admin.get(path)
        assert r.status_code == 200, path
        assert r.mimetype == "text/html"
    worker, worker_user = _login(appmod, "worker", org, name="Wynn Worker")
    assert worker.get("/pick").status_code == 200
    assert worker.get("/m/pick").status_code == 200

    rows = _views(appmod, org)
    assert [r["route"] for r in rows] == [
        "/admin/equipment", "/admin/geo-analytics", "/leaderboard",
        "/admin/repeat-customers", "/admin/data-check", "/pick", "/m/pick",
    ]
    assert all(r["role"] == "admin" and r["user_id"] == admin_user for r in rows[:5])
    assert rows[5]["role"] == "worker" and rows[5]["user_id"] == worker_user
    assert rows[6]["role"] == "worker" and rows[6]["user_id"] == worker_user
    blob = repr(rows)
    assert secret not in blob
    assert "?" not in blob
    for r in rows:
        assert re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$", r["ts"])
    assert _columns(appmod, org) == ["id", "ts", "route", "role", "user_id"]
    # The control-plane database never receives this table.
    c = sqlite3.connect(appmod.PLATFORM_DB)
    try:
        assert c.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='page_views'").fetchone() is None
    finally:
        c.close()


def test_api_static_health_and_errors_are_not_logged(appmod, monkeypatch):
    monkeypatch.setenv("PAGE_VIEW_LOG_UNTIL", "2099-12-31")
    org = _mk_org(appmod)
    admin, _admin_user = _login(appmod, "admin", org)
    worker, _worker_user = _login(appmod, "worker", org)
    assert admin.get("/api/leaderboard").status_code == 200
    assert admin.get("/api/equipment").status_code == 200
    assert admin.get("/api/geo-analytics").status_code == 200
    assert admin.get("/api/repeat-customers").status_code == 200
    assert admin.get("/m/api/pick/extras").status_code == 200
    assert admin.get("/m/static/mobile.css").status_code == 200
    assert admin.get("/m/static/pick.js").status_code == 200
    admin.get("/healthz")
    admin.get("/health")
    admin.get("/favicon.ico")
    admin.get("/static/no-such-file")
    assert worker.get("/admin/data-check").status_code == 403
    assert worker.get("/m/").status_code in (301, 302)
    posted = admin.post("/api/equipment", json={"packing_stations": 1, "pullers": 1},
                         headers={"X-CSRF-Token": "tok"})
    assert posted.status_code != 500
    assert _views(appmod, org) == []


def test_report_is_admin_only_and_stays_in_the_session_org(appmod, monkeypatch):
    monkeypatch.setenv("PAGE_VIEW_LOG_UNTIL", "2099-12-31")
    org = _mk_org(appmod)
    other = _mk_org(appmod)
    # A row that must never show up for `org`, even if the query string names `other`.
    c = sqlite3.connect(appmod.shipments_db_path(other))
    c.execute("CREATE TABLE page_views(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, route TEXT, role TEXT, user_id TEXT)")
    c.execute("INSERT INTO page_views(ts,route,role,user_id) VALUES(?,?,?,?)",
              ("2099-01-01 00:00:00", "/only-other-org", "cs", "other-secret-user"))
    c.commit()
    c.close()

    anon = appmod.app.test_client()
    assert anon.get("/admin/page-views").status_code in (301, 302)
    for role in ("worker", "cs", "manager", "host"):
        client, _uname = _login(appmod, role, org)
        assert client.get("/admin/page-views").status_code == 403, role
        if role == "worker":
            home = client.get("/leaderboard")
            assert home.status_code == 200
            assert 'href="/admin/page-views"' not in home.get_data(as_text=True)

    admin, _admin_user = _login(appmod, "admin", org, name="Ada Admin")
    assert admin.get("/admin/equipment").status_code == 200
    assert admin.get("/leaderboard").status_code == 200
    worker, _worker_user = _login(appmod, "worker", org)
    assert worker.get("/leaderboard").status_code == 200

    report = admin.get("/admin/page-views?org=" + other)
    assert report.status_code == 200
    body = report.get_data(as_text=True)
    assert "Ada Admin" in body
    assert 'href="/admin/page-views"' in body
    assert "Logging is on through 2099-12-31" in body
    assert _opens(body, "watch", "data-route", "/admin/equipment") == 1
    assert _opens(body, "watch", "data-route", "/admin/geo-analytics") == 0
    # leaderboard: the worker checked above, this admin, and the worker below
    assert _opens(body, "watch", "data-route", "/leaderboard") == 3
    assert _opens(body, "watch", "data-route", "/admin/repeat-customers") == 0
    assert _opens(body, "watch", "data-route", "/admin/data-check") == 0
    for label in ("Equipment", "Geography", "Leaderboard", "Repeat Customers", "Data check"):
        assert label in _table(body, "watch")
    assert _opens(body, "by-role", "data-role", "admin") == 2
    assert _opens(body, "by-role", "data-role", "worker") == 2
    assert "only-other-org" not in body
    assert "other-secret-user" not in body
    assert "/only-other-org" not in [r["route"] for r in _views(appmod, org)]
    assert [r["route"] for r in _views(appmod, other)] == ["/only-other-org"]


def test_report_when_logging_is_off_still_renders(appmod, monkeypatch):
    monkeypatch.delenv("PAGE_VIEW_LOG_UNTIL", raising=False)
    org = _mk_org(appmod)
    admin, _user = _login(appmod, "admin", org)
    # A page open while logging is off must not create a row, and the report
    # still loads so the counts can be read after the window ends.
    assert admin.get("/admin/equipment").status_code == 200
    report = admin.get("/admin/page-views")
    assert report.status_code == 200
    body = report.get_data(as_text=True)
    assert "Logging is off" in body
    assert _opens(body, "watch", "data-route", "/admin/equipment") == 0
    assert _views(appmod, org) == []


def test_log_failure_does_not_break_the_page(appmod, monkeypatch):
    monkeypatch.setenv("PAGE_VIEW_LOG_UNTIL", "2099-12-31")

    def boom(*_a, **_k):
        raise RuntimeError("disk full")

    monkeypatch.setattr(appmod, "_record_page_view", boom)
    org = _mk_org(appmod)
    admin, _user = _login(appmod, "admin", org)
    r = admin.get("/admin/equipment")
    assert r.status_code == 200
    assert b"Equipment" in r.data
    assert _views(appmod, org) == []
