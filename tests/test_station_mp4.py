"""Packing stations record H.264 MP4 at 720p, and fall back to the WebM recording.

These run the real packing page in a real Chrome with a fake camera: scan a label, film a few
seconds, scan it again, and look at what the server stored. They are skipped where there is no
Chrome (GitHub's runners have it). They prove the page and the server work together; they do not
prove a given warehouse computer can film 720p smoothly — only that computer can.
"""
import json, os, shutil, socketserver, struct, subprocess, tempfile, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer

import pytest

CHROME = next((p for p in (shutil.which("google-chrome"), shutil.which("google-chrome-stable")) if p), None)
needs_chrome = pytest.mark.skipif(not CHROME, reason="needs Google Chrome (H.264 encoder)")


# ── which stations ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("value,s1,s2", [
    (None, "mp4", "mp4"), ("", "mp4", "mp4"), ("all", "mp4", "mp4"),
    ("S1", "mp4", "webm"), ("s1, S3", "mp4", "webm"), ("none", "webm", "webm")])
def test_pack_mp4_stations_variable(appmod, monkeypatch, value, s1, s2):
    monkeypatch.delenv("PACK_MP4_STATIONS", raising=False)
    if value is not None:
        monkeypatch.setenv("PACK_MP4_STATIONS", value)
    assert (appmod._station_rec("S1"), appmod._station_rec("S2")) == (s1, s2)


def test_page_carries_the_station_format(appmod, client, monkeypatch):
    monkeypatch.setenv("PACK_MP4_STATIONS", "S1")
    for sid, want in (("S1", "mp4"), ("S2", "webm")):
        with client.session_transaction() as s:
            s.clear(); s.update(user="w", name="w", role="worker", roles=["worker"], org=appmod.DEFAULT_ORG, station=sid)
        html = client.get("/").get_data(as_text=True)
        assert "REC_WANT='%s'" % want in html and "__STATION_REC__" not in html


# ── tiny MP4 reader (enough to check a recording) ─────────────────────────────
def boxes(b, start=0, end=None):
    end = len(b) if end is None else end
    while start + 8 <= end:
        n, typ, head = struct.unpack(">I", b[start:start+4])[0], b[start+4:start+8], 8
        if n == 1: n, head = struct.unpack(">Q", b[start+8:start+16])[0], 16
        if n == 0: n = end - start
        if n < head: return
        yield typ, start + head, min(start + n, end)
        start += n


def mp4_info(b):
    """{'codec','width','height','frames','fragmented'} of the first video track."""
    out = {"codec": None, "width": 0, "height": 0, "frames": 0, "fragmented": False}

    def walk(s, e):
        for typ, a, z in boxes(b, s, e):
            if typ in (b"moov", b"trak", b"mdia", b"minf", b"stbl", b"moof", b"traf"):
                out["fragmented"] |= typ == b"moof"
                walk(a, z)
            elif typ == b"stsd":
                out["codec"] = b[a+12:a+16].decode("latin1")
                out["width"], out["height"] = struct.unpack(">HH", b[a+16+24:a+16+28])
            elif typ == b"stsz":
                out["frames"] += struct.unpack(">I", b[a+8:a+12])[0]
            elif typ == b"trun":
                out["frames"] += struct.unpack(">I", b[a+4:a+8])[0]
    walk(0, len(b))
    return out


def test_log_line_says_what_was_filmed(appmod, client, capsys):
    A = appmod
    with A.update_json(A.USERS_FILE) as users:
        users["mp4log"] = {"password": "x", "role": "worker", "name": "W", "org": A.DEFAULT_ORG}
    with client.session_transaction() as s:
        s.clear(); s.update(user="mp4log", name="W", role="worker", roles=["worker"], org=A.DEFAULT_ORG)
    client.set_cookie("csrf_token", "tok")
    import io
    trk = "REC" + uuid.uuid4().hex[:10].upper()
    r = client.post("/api/upload", headers={"X-CSRF-Token": "tok", "User-Agent": "Mozilla/5.0 (X11; CrOS x86_64) Chrome/143.0"},
                    content_type="multipart/form-data",
                    data={"tracking": trk, "station": "S4", "duration": "12", "rec": "failed: EncodingError\n[rec] fake",
                          "video": (io.BytesIO(b"\x1a\x45\xdf\xa3" + b"0" * 2048), "v.webm")})
    assert r.get_json()["ok"]
    line = [l for l in capsys.readouterr().out.splitlines() if l.startswith("[rec]")]
    assert len(line) == 1 and "station=S4 format=webm" in line[0] and "ChromeOS/143" in line[0]
    assert "why=failed: EncodingError" in line[0] and trk not in line[0]


@pytest.mark.parametrize("junk", [b"", b"\0" * 40, b"\xff" * 64, b"\0\0\0\x10moov" + b"\0" * 8, b"\0\0\0\x40moov\0\0\0\x01stsd"])
def test_broken_mp4_never_breaks_the_reader(appmod, junk):
    assert len(appmod._mp4_stats(junk)) == 3


# ── the station page in Chrome ────────────────────────────────────────────────
# Runs before the page's own script: optional sabotage of the MP4 recorder.
SABOTAGE = {
    "none": "",
    "unsupported": "var _s=MediaRecorder.isTypeSupported.bind(MediaRecorder);MediaRecorder.isTypeSupported=function(m){return !/avc|mp4/.test(m)&&_s(m)};",
    # the encoder dies one second into the box, the way the spec says: error, data, stop
    "dies": """var _st=MediaRecorder.prototype.start;MediaRecorder.prototype.start=function(){var r=this;_st.apply(r,arguments);
      if(/mp4/.test(r.mimeType))setTimeout(function(){var e=new Event('error');e.error={name:'EncodingError'};r.dispatchEvent(e);if(r.state!=='inactive')r.stop()},1000)};""",
    "wont_start": """var _st=MediaRecorder.prototype.start;MediaRecorder.prototype.start=function(){
      if(/mp4/.test(this.mimeType))throw new DOMException('x','NotSupportedError');return _st.apply(this,arguments)};""",
    # stops normally but hands back nothing
    "empty": """var _B=window.Blob;window.Blob=function(p,o){return (o&&/^video.mp4/.test(o.type))?new _B([],o):new _B(p,o)};window.Blob.prototype=_B.prototype;""",
}
DRIVER = """<script>(async function(){
  var P=new URLSearchParams(location.search),secs=+P.get('secs')||3.3,out={tries:[]};
  var wait=function(ms){return new Promise(function(r){setTimeout(r,ms)})};
  var until=async function(f,ms){var t1=Date.now();while(!f()){if(Date.now()-t1>ms)return false;await wait(50)}return true};
  try{
    out.camera=await until(function(){return !!sm},20000);
    for(var i=0;i<(+P.get('boxes')||1);i++){
      await until(function(){return st!=='e'&&st!=='d'&&st!=='u'},9000);
      startRec(P.get('trk')); await until(function(){return st==='c'},9000); var a=Date.now(); await wait(secs*1000);
      var s=sm.getVideoTracks()[0].getSettings(),m=mr.mimeType,b=mr.videoBitsPerSecond,u0=Date.now();
      finishBox(); await until(function(){return st==='d'||st==='e'},20000);
      out.tries.push({mime:m,from:a,to:u0,kbps:Math.round(b/1000),cam:[s.width,s.height,s.frameRate],end:st,upload_ms:Date.now()-u0});
    }
    var f=(await (await _f('/__last?trk='+P.get('trk'))).text());
    if(f){var h=await _f('/media/video/'+f,{redirect:'manual'}); out.media=[h.status,h.headers.get('content-type'),(await h.blob()).size];
      var v=document.createElement('video');v.muted=true;v.preload='auto';v.src='/media/video/'+f;
      out.play=await new Promise(function(r){v.onerror=function(){r({error:v.error&&v.error.message})};
        v.onended=function(){r({w:v.videoWidth,h:v.videoHeight,ended_at:v.currentTime,duration:String(v.duration)})};
        setTimeout(function(){r({stuck_at:v.currentTime,w:v.videoWidth})},15000);v.play()});}
  }catch(e){out.error=String(e&&e.stack||e)}
  await _f('/__result?id='+P.get('id'),{method:'POST',body:JSON.stringify(out)});
})()</script>"""


class _Srv(socketserver.ThreadingMixIn, WSGIServer):
    daemon_threads = True


class _Quiet(WSGIRequestHandler):
    def log_message(self, *a): pass


class Station:
    """The real app on localhost, with a sign-in link and a script that plays the packer."""

    def __init__(self, A):
        self.A, self.results = A, {}
        with A.update_json(A.USERS_FILE) as users:          # films boxes, and may open videos (cs)
            users["mp4packer"] = {"password": "x", "role": "worker", "extra_roles": ["cs"], "name": "Packer", "org": A.DEFAULT_ORG}
        self.srv = _Srv(("127.0.0.1", 0), _Quiet); self.srv.set_app(self.app)
        self.port = self.srv.server_port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def app(self, env, start):
        from urllib.parse import parse_qs
        A, path = self.A, env["PATH_INFO"]
        q = {k: v[0] for k, v in parse_qs(env.get("QUERY_STRING", "")).items()}
        if path == "/__go":
            cookie = A.app.session_interface.get_signing_serializer(A.app).dumps(
                dict(user="mp4packer", name="Packer", role="worker", roles=["worker", "cs"], org=A.DEFAULT_ORG, station=q["sid"]))
            start("302 Found", [("Location", "/?" + env["QUERY_STRING"]),
                                ("Set-Cookie", "%s=%s; Path=/" % (A.app.config["SESSION_COOKIE_NAME"], cookie))])
            return [b""]
        if path == "/__last":
            f = self.stored(q["trk"]); start("200 OK", [("Content-Type", "text/plain")]); return [(f[-1] if f else "").encode()]
        if path == "/__result":
            self.results[q["id"]] = json.loads(env["wsgi.input"].read(int(env["CONTENT_LENGTH"])))
            start("200 OK", [("Content-Type", "text/plain")]); return [b"ok"]
        if path != "/" or "trk" not in q:
            return A.app(env, start)
        head = {}
        body = b"".join(A.app(env, lambda s, h, e=None: head.update(s=s, h=h)))
        body = body.replace(b"<head>", b"<head><script>var _f=window.fetch.bind(window);" + SABOTAGE[q.get("sab", "none")].encode() + b"</script>", 1)
        body = body.replace(b"</body>", DRIVER.encode() + b"</body>", 1)
        start(head["s"], [(k, v) for k, v in head["h"] if k.lower() != "content-length"] + [("Content-Length", str(len(body)))])
        return [body]

    def stored(self, trk):
        return sorted(f for f in os.listdir(self.A.video_dir(self.A.DEFAULT_ORG)) if trk in f)

    def order(self):
        trk = "9400" + str(uuid.uuid4().int)[:18]
        c = self.A.sdb(self.A.DEFAULT_ORG)
        c.execute("INSERT INTO shipments(shipment_id,tracking_code,buyer_name,status,import_label) VALUES(?,?,?,?,?)",
                  ("MP" + trk[-8:], trk, "Amy", "pending", "MP4 " + trk[-6:]))
        c.commit(); c.close()
        return trk

    def pack(self, sab="none", sid="S1", boxes=1, secs=3.3, flags=(), prefix=(), timeout=75):
        """Film one order at station `sid`; returns what the page saw and what the server stored."""
        trk, rid, prof = self.order(), uuid.uuid4().hex, tempfile.mkdtemp(prefix="chr-")
        url = "http://localhost:%d/__go?id=%s&trk=%s&sid=%s&sab=%s&boxes=%d&secs=%s" % (self.port, rid, trk, sid, sab, boxes, secs)
        cam = [] if any("fake-device" in f for f in flags) else ["--use-fake-device-for-media-stream=fps=30"]
        p = subprocess.Popen([*prefix, CHROME, "--headless=new", "--no-sandbox", "--no-first-run", "--disable-gpu", "--mute-audio",
                              "--autoplay-policy=no-user-gesture-required", "--use-fake-ui-for-media-stream", *cam, *flags,
                              "--user-data-dir=" + prof, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            t1 = time.time()
            while rid not in self.results and time.time() - t1 < timeout: time.sleep(.1)
        finally:
            p.terminate()
            try: p.wait(10)
            except subprocess.TimeoutExpired: p.kill(); p.wait()
            shutil.rmtree(prof, ignore_errors=True)
        res = dict(self.results.get(rid) or {"error": "no result from the page"})
        c = self.A.sdb(self.A.DEFAULT_ORG)
        res["status"] = c.execute("SELECT status FROM shipments WHERE tracking_code=?", (trk,)).fetchone()["status"]; c.close()
        res["files"] = self.stored(trk)
        vd = self.A.video_dir(self.A.DEFAULT_ORG)
        res["paths"] = [os.path.join(vd, f) for f in res["files"]]
        res["data"] = open(res["paths"][-1], "rb").read() if res["files"] else b""
        res["server_stats"] = self.A._mp4_stats(res["data"])
        return res


@pytest.fixture(scope="module")
def runs(appmod):
    """Every scenario once, side by side (each is a few seconds of real-time filming)."""
    old = os.environ.get("PACK_MP4_STATIONS"); os.environ["PACK_MP4_STATIONS"] = "S1"
    st = Station(appmod)
    todo = {"mp4": {}, "off": {"sid": "S2"}, "unsupported": {"sab": "unsupported"}, "dies": {"sab": "dies"},
            "wont_start": {"sab": "wont_start"}, "empty": {"sab": "empty", "boxes": 2}}
    try:
        with ThreadPoolExecutor(3) as ex:
            yield dict(zip(todo, ex.map(lambda k: st.pack(**k), todo.values())))
    finally:
        st.srv.shutdown()
        os.environ.pop("PACK_MP4_STATIONS", None)
        if old is not None: os.environ["PACK_MP4_STATIONS"] = old


def _webm(r):
    assert not r.get("error"), r["error"]
    assert r["tries"][-1]["end"] == "d" and r["status"] == "packed"
    assert len(r["files"]) == 1 and r["files"][0].endswith(".webm") and r["data"][:4] == b"\x1a\x45\xdf\xa3"
    assert r["media"][:2] == [200, "video/webm"] and r["play"].get("ended_at"), (r["media"], r["play"])


@needs_chrome
def test_station_films_h264_mp4_at_720p(runs):
    r = runs["mp4"]
    assert not r.get("error"), r["error"]
    assert r["tries"][0]["end"] == "d" and r["status"] == "packed"
    assert "avc1" in r["tries"][0]["mime"] and r["tries"][0]["cam"][:2] == [1280, 720]
    assert len(r["files"]) == 1 and r["files"][0].endswith(".mp4") and r["data"][4:8] == b"ftyp"
    i = mp4_info(r["data"])
    assert (i["codec"], i["width"], i["height"]) == ("avc1", 1280, 720)
    assert r["server_stats"] == (1280, 720, i["frames"])         # what the log line reports
    assert i["frames"] >= 20                                     # ~15 a second for 3.3 s, with room for a busy runner
    assert r["media"] == [200, "video/mp4", len(r["data"])]
    assert r["play"].get("ended_at", 0) > 2 and r["play"]["w"] == 1280, r["play"]      # plays to the end


@needs_chrome
def test_station_switched_off_films_as_before(runs):
    _webm(runs["off"])
    assert runs["off"]["tries"][0]["mime"].startswith("video/webm") and runs["off"]["tries"][0]["cam"][1] == 720


@needs_chrome
def test_browser_without_h264_films_webm(runs):
    _webm(runs["unsupported"])
    assert runs["unsupported"]["tries"][0]["cam"][1] == 720


@needs_chrome
def test_encoder_dying_mid_box_carries_on_in_webm(runs):
    _webm(runs["dies"])


@needs_chrome
def test_recorder_that_will_not_start_uses_webm(runs):
    _webm(runs["wont_start"])


@needs_chrome
def test_empty_mp4_is_never_saved_as_proof(runs):
    r = runs["empty"]
    assert [t["end"] for t in r["tries"]] == ["e", "d"]          # "upload failed", then filmed again
    assert "mp4" in r["tries"][0]["mime"] and "webm" in r["tries"][1]["mime"]
    _webm(r)
