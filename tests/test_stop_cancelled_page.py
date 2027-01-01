"""The card "Stop orders that TikTok cancelled" in a real Chrome: count, trial on one order, put back, switch off."""
import json, threading, time
import pytest
import test_show_money as B
from test_one_live_per_csv import shop, _where, _real_live      # noqa: F401 (fixtures)
from test_load_live import load      # noqa: F401

DRIVER = """<script>(async function(){
  var out={steps:[],errors:[]},$=function(i){return document.getElementById(i)},wait=function(ms){return new Promise(function(r){setTimeout(r,ms)})};
  window.onerror=function(m){out.errors.push(m)};
  var till=async function(what,f){var t=Date.now();while(!f()&&Date.now()-t<12000)await wait(50);out.steps.push([what,!!f()])};
  await till('starts off',function(){return /Off/.test($('folState').textContent)});
  out.both=[$('cntBtn').disabled,$('folOn').disabled];
  $('folIds').value='__ID__ __ID2__';$('folIds').oninput();$('cntBtn').click();
  await till('count shown',function(){return /order\\(s\\) would stop/.test($('cntOut').textContent)});out.count=$('cntOut').innerText;
  $('folIds').value='__ID__';$('folIds').oninput();$('folOn').click();
  await till('on',function(){return /On for 1 chosen/.test($('folState').textContent)});
  await fetch('/__look');folLoad();
  await till('stopped',function(){return /Put back/.test($('folLog').textContent)});out.log=$('folLog').innerText;
  out.wide=document.documentElement.scrollWidth-innerWidth;
  $('folLog').querySelector('[data-back]').click();
  await till('put back',function(){return /Put back by/.test($('folLog').textContent)});
  $('folOff').click();await till('off again',function(){return /Off/.test($('folState').textContent)});
  out.err=$('folErr').textContent;await fetch('/__result',{method:'POST',body:JSON.stringify(out)});
})()</script>"""


@pytest.mark.skipif(not B.CHROME, reason="needs Google Chrome")
@pytest.mark.parametrize("path,size", [("/__go?drive=1", (1366, 1150)), ("/__phone", (600, 2100))])
def test_the_card_works_from_count_to_put_back(appmod, shop, load, monkeypatch, path, size):
    A = appmod; A._tt_follow_switch(A.DEFAULT_ORG, False); _real_live(A, shop); assert load()["ok"]; c = A.sdb(A.DEFAULT_ORG); A.follow.ensure(c); c.execute("DELETE FROM follow_log"); c.execute("DELETE FROM follow_wait"); c.commit(); c.close()
    for o in ("a1", "b"): shop.orders[o + shop.t]["status"] = "CANCELLED"
    before = _where(A, shop); monkeypatch.setattr(B, "DRIVER", DRIVER.replace("__ID__", "b" + shop.t).replace("__ID2__", "a1" + shop.t))
    with A.update_json(A.USERS_FILE) as users: users["sm-chrome"] = {"password": "x", "role": "admin", "name": "Admin", "org": A.DEFAULT_ORG}
    res, seen = [], []; srv = B._serve(A, A.DEFAULT_ORG, "/admin/tiktok?x=1", res); real = srv.get_app()
    def app(env, start):
        if env["PATH_INFO"] == "/__look": A._tt_follow_all(); seen.append(_where(A, shop)); start("200 OK", []); return [b""]
        return real(env, start)
    srv.set_app(app); stop = threading.Event()
    def loop():
        while not stop.wait(.2): A._tt_follow_counts()
    th = threading.Thread(target=loop, daemon=True); th.start()
    try: B._chrome("http://localhost:%d%s" % (srv.server_port, path), size, until=lambda: res)
    finally:
        srv.shutdown(); stop.set(); th.join(10); A._tt_follow_switch(A.DEFAULT_ORG, False)
        with A.update_json(A.USERS_FILE) as users: users.pop("sm-chrome", None)
    assert res, "the page never answered"
    r = res[0]; print(json.dumps(r, ensure_ascii=False))
    assert all(ok for _, ok in r["steps"]) and not r["errors"] and not r["err"] and r["both"] == [True, True], r
    assert "2 order(s) would stop" in r["count"] and "Nothing was changed" in r["count"] and r["wide"] <= 0
    assert seen[0]["b"][0][3] == 1 and seen[0]["a1"][0][3] == 0 and _where(A, shop) == before      # only the chosen one, and back as it was
