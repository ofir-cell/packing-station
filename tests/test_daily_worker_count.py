"""Every packer sees the packages they packed today and every picker the orders they picked today,
and the number goes up with each one (not on a timer). One number, their own: no rank, no names.
"""
import csv, io, json, os, shutil, socketserver, subprocess, tempfile, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime as real_datetime
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer

import pytest


def _user(appmod, name, role):
    with appmod.update_json(appmod.USERS_FILE) as users:
        users[name] = {"password": "x", "role": role, "name": name, "org": appmod.DEFAULT_ORG}


def _login(appmod, name, role="worker"):
    _user(appmod, name, role)
    c = appmod.app.test_client()
    with c.session_transaction() as s:
        s.clear()
        s.update(user=name, name=name, role=role, roles=[role], org=appmod.DEFAULT_ORG, station="S1")
    c.set_cookie("csrf_token", "tok")
    return c


H = {"X-CSRF-Token": "tok"}


def _name(): return "w" + uuid.uuid4().hex[:8]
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


# ── the real pages in a real Chrome (GitHub's runners have it), with a fake camera ───────────
CHROME = shutil.which("google-chrome") or shutil.which("google-chrome-stable")

DRIVER = """<script>(async function(){
  var page='__PAGE__',codes='__CODES__'.split(','),out={seen:[]};
  var wait=function(ms){return new Promise(function(r){setTimeout(r,ms)})};
  var until=async function(f,what){var t1=Date.now();while(!f()){if(Date.now()-t1>20000)throw new Error('timeout: '+what);await wait(20)}};
  var box=function(q){var e=document.querySelector(q),r=e.getBoundingClientRect();
    return {w:r.width,inside:r.left>=0&&r.top>=0&&r.right<=innerWidth&&r.bottom<=innerHeight}};
  var read=function(q){return [].map.call(document.querySelectorAll(q),function(e){return e.textContent}).join('/')};
  try{
    if(page==='pack'){
      await until(function(){return !!sm&&st==='r'&&read('.todayN')!=='—/—'},'station ready');
      out.start=read('.todayN');out.badge=box('#todayStat');out.end=box('#endBtn');
      for(var c of codes){startRec(c);await until(function(){return st==='c'},'recording');await wait(1200);finishBox();
        await until(function(){return st==='d'||st==='e'},'saved');out.seen.push(st+':'+read('.todayN'));
        await until(function(){return st==='r'},'ready again')}
    }else{
      await until(function(){return document.getElementById('scanView').classList.contains('on')},'scan screen');await wait(500);
      out.start=read('#todayCount');out.badge=box('.session-stat.brand');
      out.hidden=[box('#sessionCount').w,box('#weekCount').w];
      for(var c of codes){currentDetail=c;currentItems=[];completePick();
        await until(function(){return currentDetail===null},'order done');out.seen.push(read('#todayCount'))}
    }
  }catch(e){out.error=String(e)+' at '+location.href}
  await fetch('/__result',{method:'POST',body:JSON.stringify(out)});
})()</script>"""


class _Srv(socketserver.ThreadingMixIn, WSGIServer):
    daemon_threads = True


class _Quiet(WSGIRequestHandler):
    def log_message(self, *a): pass


def _in_chrome(A, page, role, codes, size):
    """Open the page as a floor worker, do the work, return what the screen showed."""
    name, result = _name(), []
    _user(A, name, role)
    target = {"pack": "/?force=pack&drive=1", "pick": "/pick?show=DC%20live&drive=1"}[page]
    driver = DRIVER.replace("__PAGE__", page).replace("__CODES__", ",".join(codes)).encode()

    def app(env, start):
        if env["PATH_INFO"] == "/__go":
            cookie = A.app.session_interface.get_signing_serializer(A.app).dumps(
                dict(user=name, name=name, role=role, roles=[role], org=A.DEFAULT_ORG, station="S1", station_name="Station 1"))
            start("302 Found", [("Location", target), ("Set-Cookie", "%s=%s; Path=/" % (A.app.config["SESSION_COOKIE_NAME"], cookie))])
            return [b""]
        if env["PATH_INFO"] == "/__result":
            result.append(json.loads(env["wsgi.input"].read(int(env["CONTENT_LENGTH"]))))
            start("200 OK", []); return [b""]
        if "drive=1" not in env.get("QUERY_STRING", ""):
            return A.app(env, start)
        head = {}
        body = b"".join(A.app(env, lambda s, h, e=None: head.update(s=s, h=h))).replace(b"</body>", driver + b"</body>", 1)
        start(head["s"], [(k, v) for k, v in head["h"] if k.lower() != "content-length"] + [("Content-Length", str(len(body)))])
        return [body]

    srv = _Srv(("127.0.0.1", 0), _Quiet); srv.set_app(app)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    prof = tempfile.mkdtemp(prefix="chr-")
    p = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", "--no-first-run", "--disable-gpu", "--mute-audio",
                          "--window-size=%d,%d" % size, "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                          "--user-data-dir=" + prof, "http://localhost:%d/__go" % srv.server_port],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        t1 = time.time()
        while not result and time.time() - t1 < 90: time.sleep(.1)
    finally:
        p.terminate(); p.wait(15); srv.shutdown(); shutil.rmtree(prof, ignore_errors=True)
    assert result, "the page never answered"
    assert not result[0].get("error"), result[0]
    return result[0]


@pytest.mark.skipif(not CHROME, reason="needs Google Chrome")
def test_pack_station_number_goes_up_with_each_box(appmod):
    r = _in_chrome(appmod, "pack", "worker", [_order(appmod)[1] for _ in range(3)], (1366, 768))
    assert r["start"] == "0/0"
    assert r["seen"] == ["d:1/1", "d:2/2", "d:3/3"]        # already new while the screen still says "Saved!"
    assert r["badge"]["w"] > 0 and r["badge"]["inside"] and r["end"]["inside"], r


@pytest.mark.skipif(not CHROME, reason="needs Google Chrome")
def test_pick_ipad_number_goes_up_with_each_order(appmod):
    r = _in_chrome(appmod, "pick", "picker", [_order(appmod)[0] for _ in range(3)], (1024, 768))
    assert r["start"] == "0" and r["seen"] == ["1", "2", "3"]
    assert r["badge"]["w"] > 0 and r["badge"]["inside"], r      # on screen without scrolling
    assert r["hidden"] == [0, 0]                                # session / week stay hidden
