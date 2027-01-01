"""The Stock check screen in a real Chrome, on a company built by hand."""
import os, random
import pytest
from test_inventory_value import CHROME, SHOT, _as, _chrome, _serve, own_company  # noqa: F401
from test_stock_rebuild import Shop

DRIVER = """<script>(async function(){
  var out={},wait=function(ms){return new Promise(function(r){setTimeout(r,ms)})},t0=Date.now();
  var until=async function(f,w){while(!f()){if(Date.now()-t0>15000)throw new Error('timeout: '+w);await wait(20)}};
  var all=function(q){return [].map.call(document.querySelectorAll(q),function(e){return e.textContent.trim()})};
  var chip=function(k){document.querySelector('#chips [data-f='+k+']').click();return all('#rows .nm')};
  try{
    await until(function(){return document.body.getAttribute('data-ready')},'the numbers');
    out.big=all('.big,.mid');out.eq=all('.eq .v');out.hist=all('.hist h2')[0];out.li=all('.hist li');
    out.row=all('#rows tr:first-child td').map(function(x){return x.replace(/^(Came in|Left, known|Left, estimated|Calculated|Today|Difference)/,'')});
    out.high=chip('high');out.same=chip('same');out.short=chip('short');out.quiet=chip('quiet');chip('all');
    var q=document.getElementById('q');q.value='serum';q.dispatchEvent(new Event('input'));out.found=all('#rows .nm');
    out.wide=document.documentElement.scrollWidth-innerWidth;
  }catch(e){out.error=String(e)+' '+document.getElementById('sum').textContent.slice(0,200)}
  await fetch('/__result',{method:'POST',body:JSON.stringify(out)});
})()</script>"""


@pytest.fixture
def shop(appmod, own_company):
    org, db = own_company; c = db(); appmod._matchlog_ensure(c); appmod._kit_ensure(c)
    yield org, Shop(c)
    c.close()


@pytest.mark.skipif(not CHROME, reason="needs Google Chrome")
@pytest.mark.parametrize("size", [(1366, 900), (500, 900)])
def test_the_screen_explains_the_gap(appmod, shop, size):
    org, s = shop
    s.product("A", 20, name="Lip Oil <b>", cost=2); s.product("B", 10, name="Serum", cost=3); s.product("C", 2, name="Mascara", cost=5)
    for i in range(3): s.order("a%d" % i, str(i), "A", off=not i)
    s.order("b", "7", "B", off=True)
    for i in range(4): s.order("c%d" % i, "2%d" % i, "C", off=True)
    s.order("u", "30", qty=2); s.c.commit(); before = list(s.c.iterdump())
    res = []; srv = _serve(appmod, org, res, "/admin/stock-check", DRIVER)
    try: _chrome("http://localhost:%d/__go?drive=1" % srv.server_port, size, until=lambda: res)
    finally: srv.shutdown()
    r = res[0]; assert not r.get("error"), r
    assert r["big"] == ["26", "28", "\u22122"] and r["eq"] == ["32", "8", "0", "2", "26"]      # 32 - 8 - 0 + 2 = 26
    assert r["hist"] == "80% of the units that left have a product name" and "2 were ticked as picked, with no scan" in r["li"]
    assert r["row"][0].startswith("Lip Oil <b>") and r["row"][1:] == ["20", "3", "0", "17", "19", "\u22122", "\u22122 left and never came off stock"]
    assert r["high"] == ["Lip Oil <b>"] and sorted(r["same"]) == ["Mascara", "Serum"] and r["short"] == ["Mascara"] and r["quiet"] == [] and r["found"] == ["Serum"] and r["wide"] <= 0, r
    assert list(s.c.iterdump()) == before


@pytest.mark.parametrize("role", ["manager", "cs", "worker", "picker"])
def test_only_an_admin_opens_it(appmod, client, role):
    c = _as(client, appmod, role)
    assert c.get("/api/inventory/rebuild").status_code == 403 and c.get("/admin/stock-check").status_code in (302, 403)


@pytest.mark.skipif(not (CHROME and SHOT), reason="only when pictures are asked for")
def test_take_pictures_of_the_check(appmod, shop):
    org, s = shop; R = random.Random(5); n = 0; stock = {}
    names = ["Velvet Matte Lipstick", "Glossy Lip Oil", "Cream Blush", "Liquid Concealer", "Skin Tint", "Hydrating Serum", "Night Cream", "Brow Gel", "Repair Hair Mask", "Body Mist"]
    for k, nm in enumerate(names):
        for sh in ("Rose", "Sand", "Berry", "Coral"):
            sku = "1%05d" % (len(stock) + 1); came = R.randint(60, 240); noupc = len(stock) % 9 == 4
            s.product(sku, came, name=nm, variant=sh, cost=round(R.uniform(3, 18), 2), code="SUP-%d" % len(stock) if noupc else None, at="2026-10-29 10:%02d:%02d" % (k, len(stock) % 50)); stock[sku] = came
            scan = sku
            if noupc: scan = "84012%07d" % len(stock); s.product(scan, name=nm + " " + sh, code=scan)
            for _ in range(0 if len(stock) % 11 == 6 else R.randint(20, min(came, 90))):
                n += 1; x = R.random()
                s.order("B%d" % n, str(n), "" if x > .86 else scan, off=x < .55, status="pending" if .55 < x < .6 else "packed", dv="DELIVERED" if .55 < x < .6 else None)
                if x > .95: s.event("B%d" % n, "item_skipped_nobarcode", "#%d Beauty Live" % n)
    for i in range(900): s.order("E%d" % i, str(90000 + i)); s.q("UPDATE shipment_items SET picked_at='2026-11-10 10:00:00' WHERE shipment_id=?", "E%d" % i)
    s.product("999001", name="Travel Mist"); s.order("Z", "99999", "999001", off=True, qty=140)
    s.q("INSERT INTO order_events(shipment_id,at,actor,action,detail) VALUES('B1','2026-11-17 09:00:00','Pat','item_scanned','#1 x')")
    s.q("UPDATE order_events SET id=-1 WHERE id=last_insert_rowid()"); s.c.commit()
    srv = _serve(appmod, org, [], "/admin/stock-check")
    try:
        for name, size in (("check", (1366, 1180)), ("check-phone", (500, 1700))):
            _chrome("http://localhost:%d/__go" % srv.server_port, size, "--virtual-time-budget=12000", "--screenshot=" + os.path.join(SHOT, name + ".png"))
            assert os.path.exists(os.path.join(SHOT, name + ".png"))
    finally: srv.shutdown()
