"""Stock value on the Inventory screen: the arithmetic (inventory_value.py), who sees money, that the
totals follow the filters, and the real page in a real Chrome."""
import json, os, shutil, socketserver, sqlite3, subprocess, tempfile, threading, time, uuid
from datetime import datetime, timedelta
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer
import pytest
import inventory_value as IV

COLS = "sku,name,barcode,category,variant_name,on_hand,avg_cost,target_price,retail_price,archived"


def _add(c, sku, on_hand, cost=0, target=0, msrp=0, cat="", name=None, barcode=None, variant=None, archived=0):
    c.execute("INSERT INTO products(" + COLS + ") VALUES(?,?,?,?,?,?,?,?,?,?)",
              (sku, name or sku, barcode, cat, variant, on_hand, cost, target, msrp, archived))


@pytest.fixture
def db():
    c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE products(" + COLS + ")")
    c.execute("CREATE TABLE stock_moves(id INTEGER PRIMARY KEY,sku,qty,unit_cost,po_id,note,moved_at,moved_by)")
    return c


def _sum(c, extra="", args=(), money=True):
    return IV.summary(c, IV.ACTIVE + extra, list(args), money)


def test_value_counts_only_units_on_hand_that_have_a_cost(db):
    _add(db, "A", 10, 4.5, 9, 20)
    _add(db, "B", 5)                 # in stock, no cost: counted as units, never as $0 of value
    _add(db, "C", -100, 50, 80, 99)  # below zero must not eat another product's stock
    _add(db, "D", 0, 7, 9)
    _add(db, "Z", 1000, 10, archived=1)
    s = _sum(db)
    assert s["cost"] == {"value": 45.0, "units": 10}
    assert s["target"] == {"value": 90.0, "units": 10} and s["msrp"] == {"value": 200.0, "units": 10}
    assert (s["products"], s["in_stock"], s["units"]) == (4, 2, 15)
    assert (s["nocost"], s["nocost_units"]) == (1, 5)
    assert (s["below"], s["below_units"]) == (1, 100)


def test_empty_columns_and_an_empty_shop(db):
    assert _sum(db)["cost"] == {"value": 0, "units": 0} and _sum(db)["units"] == 0
    db.execute("INSERT INTO products(sku,on_hand) VALUES('N',3)")      # every other column NULL
    assert _sum(db)["nocost_units"] == 3 and IV.categories(db) == [{"name": "", "products": 1, "units": 3}]


def test_no_money_without_the_admin_flag(db):
    _add(db, "A", 10, 4.5, 9, 20)
    s = _sum(db, money=False)
    assert s["units"] == 10 and not {"cost", "target", "msrp"} & set(s)


def test_category_and_cost_band(db):
    _add(db, "A", 1, 4.99, cat="Lips"); _add(db, "B", 1, 5, cat=" lips "); _add(db, "C", 1, 40, cat="Skin"); _add(db, "D", 1)
    def skus(**k):
        sql, a = IV.narrow(**k)
        return "".join(r["sku"] for r in db.execute("SELECT sku FROM products WHERE 1=1" + sql + " ORDER BY sku", a))
    assert skus(category="LIPS") == "AB" and skus(category=IV.NO_CATEGORY) == "D"
    assert [skus(band=b) for b in ("0-5", "5-15", "15-40", "40-")] == ["A", "B", "", "C"]
    assert skus(band="1=1 OR 1") == "ABCD" and skus(category="x' OR '1'='1") == ""


def test_listed_twice(db):
    _add(db, "A", 1, name="Lip Oil", barcode="111"); _add(db, "B", 1, name="Other", barcode="111")
    _add(db, "C", 1, name="Serum "); _add(db, "D", 1, name="serum")
    _add(db, "E", 1, name="Liner", variant="Brown"); _add(db, "F", 1, name="Liner", variant="Black")   # two shades
    _add(db, "G", 1, name="Gone", archived=1); _add(db, "H", 1, name="Gone")
    got = [r["sku"] for r in db.execute("SELECT sku FROM products WHERE " + IV.ACTIVE + " AND (" + IV.DUPES + ") ORDER BY sku")]
    assert got == ["A", "B", "C", "D"]


def test_counted_by_hand(db):
    _add(db, "A", 1); _add(db, "B", 1); _add(db, "C", 1); _add(db, "D", 0)
    day = lambda n: (datetime.now() - timedelta(days=n)).isoformat(timespec="seconds")
    db.executemany("INSERT INTO stock_moves(sku,qty,note,moved_at) VALUES(?,?,?,?)", [
        ("A", 1, "stock take (counted 1)", day(2)), ("A", 1, "stock take (counted 2)", day(1)),
        ("B", 1, "stock take (counted 1)", day(45)), ("C", 1, "manual adjustment", day(1)), ("D", 0, "stock take (counted 0)", day(1))])
    assert IV.counted_since(db, 30) == 1


def _moves(c, *rows):
    """rows: sku, qty, note, then optionally unit_cost, po_id, moved_at, moved_by"""
    rest = (0, None, "2026-12-01 10:00:00", "Dana")
    c.executemany("INSERT INTO stock_moves(sku,qty,note,unit_cost,po_id,moved_at,moved_by) VALUES(?,?,?,?,?,?,?)",
                  [r + rest[len(r) - 3:] for r in rows])


def test_came_in_went_out_and_left_add_up(db):
    _add(db, "A", 62); _add(db, "B", -4); _add(db, "C", 5); _add(db, "Z", 9, archived=1)
    _moves(db, ("A", 100, "PDF PO import", 4), ("A", -40, "sale picked (Show)"), ("A", -3, "sale packed (Old)"), ("A", 2, "unpicked \u2014 stock restored (Show)"),
           ("A", 1, "cancelled \u2014 stock restored (Show)"), ("A", 2, "stock take (counted 62)"), ("B", -4, "bundle sale picked (Show)"),
           ("C", 3, "PO receive", 2, 7), ("C", 2, None), ("Z", 9, "PDF PO import", 1))
    assert IV.in_out(db, ["A", "B", "C", "Q"]) == {"A": (100, 40), "B": (0, 4), "C": (5, 0)} and IV.in_out(db, []) == {}
    f = IV.flow(db, IV.ACTIVE, [], True)
    assert (f["came_in"], f["on_invoices"], f["went_out"], f["other"], f["never_in"], f["units"]) == (105, 103, 44, 2, 4, 67)
    assert f["came_in"] - f["went_out"] + f["never_in"] + f["other"] == f["units"] and f["came_in_cost"] == 406.0
    assert "came_in_cost" not in IV.flow(db, IV.ACTIVE, [], False)


def test_products_from_an_invoice_that_no_scan_can_find(db):
    _add(db, "A", 5, barcode="SUP-77"); _add(db, "B", 5, barcode="012345678905"); _add(db, "C", 5); _add(db, "D", 5)
    _moves(db, ("A", 5, "PDF PO import"), ("B", 5, "PDF PO import"), ("C", 5, "PO receive"), ("D", 5, "manual adjustment"))
    assert [r["sku"] for r in db.execute("SELECT sku FROM products WHERE " + IV.BUCKETS["noscan"] + " ORDER BY sku")] == ["A", "C"]


def test_invoices_are_told_apart(db):
    for s in "ABC": _add(db, s, 1, name="P" + s)
    _moves(db, ("A", 10, "PDF PO import", 2, None, "2026-12-07 21:26:36", "Dana"), ("B", 5, "PDF PO import", 1, None, "2026-12-07 21:26:37", "Dana"),
           ("A", -1, "sale picked (S)"), ("C", 7, "PDF PO import", 3, None, "2026-12-07 21:27:03", "Dana"),
           ("A", 1, "PO receive (scan)", 2, 9, "2026-12-08 10:00:00", "Lee"), ("B", 1, "PO receive (scan)", 2, 9, "2026-12-08 10:09:00", "Lee"))
    v = IV.invoices(db)
    assert [(x["units"], x["cost"], [l["name"] for l in x["lines"]]) for x in v] == [(2, 4.0, ["PA", "PB"]), (7, 21.0, ["PC"]), (15, 25.0, ["PA", "PB"])]


# ── the server ──

def _as(client, appmod, role):
    with appmod.update_json(appmod.USERS_FILE) as users:      # the server re-reads the role on every request
        users["u-" + role] = {"password": "x", "role": role, "name": "U " + role, "org": appmod.DEFAULT_ORG}
    with client.session_transaction() as s:
        s.clear()
        s.update(user="u-" + role, name="U " + role, role=role, roles=[role], org=appmod.DEFAULT_ORG)
    client.set_cookie("csrf_token", "tok")
    return client


@pytest.fixture
def shelf(sdb):
    tk = "IV" + uuid.uuid4().hex[:6].upper(); c = sdb()
    for sku, oh, cost, target, cat in (("A", 10, 4, 10, "Lips"), ("B", 2, 30, 50, "Skin"), ("C", 7, 0, 5, "Lips"), ("D", -3, 6, 9, "Lips")):
        _add(c, tk + sku, oh, cost, target, 0, cat + tk, name=tk + " " + sku)
    c.commit(); c.close()
    return tk


def _get(client, tk, **k):
    return client.get("/api/products/catalog", query_string={"q": tk, **k}).get_json()


def test_totals_follow_the_filters(admin, shelf):
    d = _get(admin, shelf)
    assert d["summary"]["cost"] == {"value": 100.0, "units": 12} and d["summary"]["units"] == 19
    assert (d["counts"]["nocost"], d["counts"]["negative"], d["counts"]["dupes"]) == (1, 1, 0)
    d = _get(admin, shelf, cat="Lips" + shelf)
    assert d["matched"] == 3 and d["summary"]["cost"]["value"] == 40.0 and d["counts"]["all"] == 3
    d = _get(admin, shelf, cat="Lips" + shelf, filter="nocost")
    assert [i["sku"] for i in d["items"]] == [shelf + "C"] and d["summary"]["nocost_units"] == 7
    d = _get(admin, shelf, band="15-40")
    assert [i["sku"] for i in d["items"]] == [shelf + "B"] and d["summary"]["cost"]["value"] == 60.0
    assert [i["sku"][-1] for i in _get(admin, shelf, sort="value", dir="desc")["items"]][:2] == ["B", "A"]


def test_lists_sent_once_per_page_load(admin, shelf):
    assert "categories" not in _get(admin, shelf) and "counted" not in _get(admin, shelf)
    d = _get(admin, shelf, meta=1)
    assert {"name": "Skin" + shelf, "products": 1, "units": 2} in d["categories"]
    assert d["counted"]["of"] >= 3 and d["counted"]["days"] == 30


@pytest.mark.parametrize("role", ["manager", "cs"])
def test_only_admin_gets_money(appmod, client, shelf, role):
    c = _as(client, appmod, role)
    d = _get(c, shelf, band="15-40", sort="value", meta=1)
    assert d["is_admin"] is False and d["matched"] == 4                 # the cost band is ignored, so it can't be used to probe cost
    assert d["summary"]["units"] == 19 and not {"cost", "target", "msrp"} & set(d["summary"])
    assert all("avg_cost" not in i for i in d["items"])


@pytest.mark.parametrize("role", ["worker", "picker", "host"])
def test_floor_staff_are_refused(appmod, client, role):
    assert _as(client, appmod, role).get("/api/products/catalog").status_code == 403


# ── the real page in a real Chrome (GitHub's runners have it) ──
CHROME = shutil.which("google-chrome") or shutil.which("google-chrome-stable")
SHOT = os.environ.get("INV_SHOT_DIR")       # set it to also save pictures of the page

DRIVER = """<script>(async function(){
  var out={},wait=function(ms){return new Promise(function(r){setTimeout(r,ms)})};
  var until=async function(f,w){var t=Date.now();while(!f()){if(Date.now()-t>15000)throw new Error('timeout: '+w);await wait(20)}};
  var tx=function(q){var e=document.querySelector(q);return e?e.textContent.trim():null};
  var n=function(){return document.querySelectorAll('#rows .item').length};
  var go=async function(act,rows,w){act();await until(function(){return n()===rows},w)};
  try{
    await until(function(){return n()>0},'rows');
    out.all=[n(),tx('#vCost')];out.checks=[].map.call(document.querySelectorAll('#checks .cd b'),function(e){return e.textContent});
    out.cats=document.querySelectorAll('#fCat option').length;out.scope0=document.getElementById('scope').classList.contains('on');
    await until(function(){return document.querySelectorAll('#flow .fv').length===4},'in and out');
    var txs=function(q,r){return [].map.call((r||document).querySelectorAll(q),function(e){return e.textContent})};
    out.flow=txs('#flow .fv');out.inout=txs('.dc.flow b',[].filter.call(document.querySelectorAll('.item'),function(e){return e.textContent.indexOf('Lip Oil')>=0})[0]);
    document.getElementById('invBtn').click();await until(function(){return document.querySelector('#vBody details')},'invoices');
    out.inv=[txs('#vBody details td').join('|'),document.querySelectorAll('#vBody .wait').length];document.getElementById('vClose').click();
    document.getElementById('pastBtn').click();await until(function(){return /Every packed/.test(tx('#pastOut'))},'past orders');
    await go(function(){document.querySelector('#checks [data-f=nocost]').click()},1,'no cost');
    out.nocost=[tx('.item .vcell'),tx('#scope span')];
    await go(function(){document.getElementById('fClear').click()},4,'show everything');
    var row=[].filter.call(document.querySelectorAll('.item'),function(e){return e.textContent.indexOf('Lip Liner')>=0})[0];
    var i=row.querySelector('input[data-k=cost]');i.focus();i.value='3';i.dispatchEvent(new Event('input',{bubbles:true}));
    await until(function(){return tx('#vCost')==='$124'},'total after typing a cost');
    out.edited=[row.querySelector('.vcell').textContent,document.activeElement===i];
    out.after=tx('#vCost');
    var s=document.getElementById('fCat');
    await go(function(){s.value='Skin';s.dispatchEvent(new Event('change'))},1,'category');
    out.cat=[tx('#vCost'),tx('.item .vcell')];
    await go(function(){document.getElementById('fClear').click()},4,'show everything again');
    await go(function(){document.querySelector('#checks [data-f=negative]').click()},1,'below zero');
    out.neg=[tx('.item .tag'),tx('.item .vcell'),tx('#vCost')];
    out.wide=document.documentElement.scrollWidth-innerWidth;
  }catch(e){out.error=String(e)+' '+n()}
  await fetch('/__result',{method:'POST',body:JSON.stringify(out)});
})()</script>"""


class _Srv(socketserver.ThreadingMixIn, WSGIServer):      # Chrome keeps spare connections open
    daemon_threads = True


class _Quiet(WSGIRequestHandler):
    def log_message(self, *a): pass


def _serve(A, org, result, page="/admin/inventory2", driver=DRIVER):
    def app(env, start):
        if env["PATH_INFO"] == "/__go":
            u = dict(user="iv-admin", name="Ofir", role="admin", roles=["admin"], org=org)
            cookie = A.app.session_interface.get_signing_serializer(A.app).dumps(u)
            start("302 Found", [("Location", page + "?" + env.get("QUERY_STRING", "") + ("#invoices" if "inv=1" in env.get("QUERY_STRING", "") else "")),
                                ("Set-Cookie", "%s=%s; Path=/" % (A.app.config["SESSION_COOKIE_NAME"], cookie))])
            return [b""]
        if env["PATH_INFO"] == "/__result":
            result.append(json.loads(env["wsgi.input"].read(int(env["CONTENT_LENGTH"])))); start("200 OK", []); return [b""]
        if "drive=1" not in env.get("QUERY_STRING", ""): return A.app(env, start)
        head = {}
        body = b"".join(A.app(env, lambda s, h, e=None: head.update(s=s, h=h))).replace(b"</body>", driver.encode() + b"</body>", 1)
        start(head["s"], [(k, v) for k, v in head["h"] if k.lower() != "content-length"] + [("Content-Length", str(len(body)))])
        return [body]
    srv = _Srv(("127.0.0.1", 0), _Quiet); srv.set_app(app)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _chrome(url, size, *extra, until=None):
    prof = tempfile.mkdtemp(prefix="chr-")
    p = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", "--no-first-run", "--disable-gpu", "--hide-scrollbars",
                          "--window-size=%d,%d" % size, "--user-data-dir=" + prof, *extra, url],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        t1 = time.time()
        while time.time() - t1 < 30 and not (until() if until else p.poll() is not None): time.sleep(.1)
    finally:
        p.terminate(); p.wait(15); shutil.rmtree(prof, ignore_errors=True)


@pytest.fixture
def own_company(appmod):
    """A company of its own, so other tests' products are not on the screen."""
    org = "iv" + uuid.uuid4().hex[:8]
    with appmod.update_json(appmod.USERS_FILE) as users:
        users["iv-admin"] = {"password": "x", "role": "admin", "name": "Ofir", "org": org}
    p = appmod.pdb()      # an internal company, or the billing gate sends the page to "Your plan"
    p.execute("INSERT INTO organizations(org_id,company_name,plan,active,internal) VALUES(?,?,'pro',1,1)", (org, "Sample Beauty"))
    p.commit(); p.close()
    os.makedirs(appmod.org_path(org), exist_ok=True); appmod.sdb_init(org)
    c = appmod.sdb(org); c.execute("INSERT INTO settings(key,value) VALUES('stock_model','packtime_v3')"); c.commit(); c.close()    # not a first boot
    yield org, lambda: appmod.sdb(org)
    with appmod.update_json(appmod.USERS_FILE) as users: users.pop("iv-admin", None)
    p = appmod.pdb(); p.execute("DELETE FROM organizations WHERE org_id=?", (org,)); p.commit(); p.close()


@pytest.mark.skipif(not CHROME, reason="needs Google Chrome")
@pytest.mark.parametrize("size", [(1366, 900), (500, 900)])
def test_the_page_filters_and_adds_up(appmod, own_company, size):
    org, db = own_company; c = db()
    _add(c, "A", 10, 4.25, 10, 15, "Lips", "Lip Oil"); _add(c, "B", 2, 30, 50, 60, "Skin", "Serum")
    _add(c, "C", 7, 0, 5, 9, "Lips", "Lip Liner"); _add(c, "D", -3, 6, 9, 12, "Eyes", "Mascara")
    _moves(c, ("A", 12, "PDF PO import", 4.25), ("A", -4, "sale picked (Show)"))
    c.execute("INSERT INTO purchase_orders(id,status) VALUES(1,'awaiting_approval')"); c.execute("INSERT INTO po_items(po_id,sku,qty_ordered) VALUES(1,'B',6)")
    c.commit(); c.close()
    res = []; srv = _serve(appmod, org, res)
    try: _chrome("http://localhost:%d/__go?drive=1" % srv.server_port, size, until=lambda: res)
    finally: srv.shutdown()
    assert res, "the page never answered"
    r = res[0]; assert not r.get("error"), r
    assert r["all"] == [4, "$103"] and r["cats"] == 4 and r["scope0"] is False      # 42.50 + 60.00
    assert r["checks"] == ["1", "1", "1", "6", "0"]                                  # no cost, below zero, no barcode, units waiting on an invoice, counted by hand
    assert r["flow"] == ["12", "1", "+8", "19"] and r["inout"] == ["12", "4"]         # 12 - 1 + 8 typed in = 19
    assert r["inv"] == ["Lip Oil|12|10", 1]
    assert r["nocost"] == ["No cost", "The totals above are only for: No cost"]
    assert r["edited"] == ["$21.00", True]                                           # and the box being typed in keeps focus
    assert r["after"] == "$124" and r["cat"] == ["$60", "$60.00"]
    assert r["neg"] == ["-3 below zero", "\u2014", "$0"] and r["wide"] <= 0, r


@pytest.mark.skipif(not (CHROME and SHOT), reason="only when pictures are asked for")
def test_take_pictures(appmod, own_company):
    import random
    org, db = own_company; c = db(); rnd = random.Random(7)
    kinds = {"Lips": ["Velvet Matte Lipstick", "Glossy Lip Oil", "Lip Liner Duo", "Plumping Gloss"],
             "Face": ["Skin Tint", "Setting Powder", "Cream Blush", "Liquid Concealer"],
             "Eyes": ["Lengthening Mascara", "Nude Eye Palette", "Brow Gel", "Liquid Eyeliner"],
             "Skincare": ["Hydrating Serum", "Night Cream", "Cleansing Balm", "Vitamin C Drops"],
             "Fragrance": ["Body Mist", "Mini Perfume Set"], "Hair": ["Repair Hair Mask", "Heat Spray"]}
    shades = ["Rose", "Sand", "Berry", "Coral", "Mocha", "Ivory"]; i = 0
    for cat, names in kinds.items():
        for nm in names:
            for sh in shades:
                i += 1; cost = round(rnd.uniform(2.5, 24), 2); oh = rnd.choice([0, 4, 12, 26, 38, 55, 90, 140])
                if i % 9 == 0: cost = 0
                if i % 11 == 0: oh = -rnd.randint(2, 30)
                _add(c, "1%05d" % i, oh, cost, round((cost or 9) * 2.1), round((cost or 9) * 3.4), cat if i % 13 else "",
                     nm, ("SUP-%d" % i if i % 23 == 0 else "8%011d" % (i * 7919)) if i % 40 else "800000000001", sh)
                out = rnd.randint(20, 160); fixed = rnd.choice([0, 0, 0, -2, 3])
                day = "2026-12-%02d 15:%02d:%02d" % (2 + i // 12, 10 + i // 12, (i % 12) // 4)
                _moves(c, ("1%05d" % i, max(oh, 0) + out - fixed - (rnd.randint(2, 9) if oh < 0 else 0), "PDF PO import", cost, None, day, "Dana"),
                       ("1%05d" % i, -out, "sale picked (Sample show)"), *([("1%05d" % i, fixed, "manual adjustment")] if fixed else []))
    c.execute("INSERT INTO purchase_orders(id,status,supplier,created_at) VALUES(1,'awaiting_approval','Sample Supplier','2026-12-27 19:51:56')")
    c.execute("INSERT INTO po_items(po_id,sku,qty_ordered) VALUES(1,'100001',144)")
    c.commit(); c.close()
    srv = _serve(appmod, org, [])
    try:
        for name, size, q in (("desktop", (1366, 1180), ""), ("phone", (500, 1700), ""), ("invoices", (1366, 760), "inv=1")):
            _chrome("http://localhost:%d/__go?%s" % (srv.server_port, q), size, "--virtual-time-budget=6000",
                    "--screenshot=" + os.path.join(SHOT, name + ".png"))
            assert os.path.exists(os.path.join(SHOT, name + ".png"))
    finally: srv.shutdown()
