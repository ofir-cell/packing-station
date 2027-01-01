"""An item with no barcode is photographed (or skipped) at picking and named later in After-Live
Cleanup. Whenever that happens, its units leave stock exactly once, off the product the invoice put
in, and an invoice that comes after that still adds up."""
import io, os
import pytest
from test_inventory_value import CHROME, SHOT, _chrome, _serve, own_company  # noqa: F401
from test_stock_at_pick import w, _confirm                                    # noqa: F401

JPG = lambda: {"file": (io.BytesIO(b"\xff\xd8\xffjpg"), "p.jpg")}


def photo(w, sid, kind="photo", n=0):
    r = w.client.post("/api/pick/item/%d/%s" % (w.line(sid, n), kind), data=JPG(), headers=w.hdr, content_type="multipart/form-data").get_json()
    assert r["ok"], r
    return (r.get("component") or {}).get("sku")


def name(w, sticker, k, **j): return w.post("/api/live/sticker-assign", show=w.show, sticker=sticker, part=0, qty=1, name="typed by hand", product_sku=k + w.t, **j)
def name_part(w, nb, k): return w.post("/api/live/kit-component-assign", component_sku=nb, name="typed by hand", product_sku=k + w.t)


def finish(w, sid):
    """Everything that can still happen to the order; none of it may move stock again."""
    for st in ("packed", "shipped"):
        w.q("UPDATE shipments SET status=?, packed_by='Pat' WHERE shipment_id=?", st, sid)
        for _ in range(2): w.do("_deplete_stock_for", sid)
    w.do("_deplete_show_packed", w.show)


WHEN = ("before packing", "after packing", "after shipping")


def until(w, sid, when):
    if when != WHEN[0]: w.pack(sid)
    if when == WHEN[2]: w.q("UPDATE shipments SET status='shipped' WHERE shipment_id=?", sid)


@pytest.mark.parametrize("when", WHEN)
@pytest.mark.parametrize("how", ["photo", "skip"])
def test_one_item_comes_off_once_whenever_it_is_named(w, how, when):
    w.product("A"); s = w.order("7"); n = w.q("SELECT COUNT(*) n FROM products")[0]["n"]
    photo(w, s) if how == "photo" else w.post("/api/pick/item/%d/skip" % w.line(s))
    until(w, s, when); assert w.left("A") == 100
    assert name(w, "7", "A")["ok"] and w.left("A") == 99
    assert not name(w, "7", "A")["ok"]                                            # a second click
    finish(w, s); assert w.left("A") == 99; w.check("A")
    assert w.q("SELECT COUNT(*) n FROM products")[0]["n"] == n                    # no second entry for the same product


@pytest.mark.parametrize("when", WHEN)
def test_a_bundle_photo_comes_off_once_whenever_it_is_named(w, when):
    a = w.product("A"); w.product("B"); s = w.order("7")
    w.post("/api/pick/item/%d/kit-add" % w.line(s), code=a); nb = photo(w, s, "kit-photo")
    until(w, s, when); assert (w.left("A"), w.left("B")) == (99, 100)
    assert name_part(w, nb, "B")["ok"]; assert (w.left("A"), w.left("B")) == (99, 99)
    finish(w, s); assert (w.left("A"), w.left("B")) == (99, 99); w.check("A"); w.check("B")
    assert not w.q("SELECT 1 FROM products WHERE sku=?", nb)


@pytest.mark.parametrize("when", WHEN)
def test_every_photo_in_a_bundle_is_one_item_also_when_they_are_the_same_product(w, when):
    a = w.product("A"); w.product("B"); s, x = w.order("7"), w.order("8")
    w.post("/api/pick/item/%d/kit-add" % w.line(s), code=a); two = [photo(w, s, "kit-photo") for _ in range(2)]; same = photo(w, s, "kit-photo")
    assert photo(w, x, "kit-photo") is None; extra = photo(w, x, "kit-photo")      # a bundle that starts with a photo
    until(w, s, when); until(w, x, when)
    for nb in two: name_part(w, nb, "B")
    name_part(w, same, "A"); assert (w.left("A"), w.left("B")) == (98, 98)        # A was scanned once and photographed once
    name_part(w, extra, "B"); name(w, "8", "B"); assert w.left("B") == 96
    finish(w, s); finish(w, x); assert (w.left("A"), w.left("B")) == (98, 96); w.check("A"); w.check("B")


def test_named_before_it_is_picked_and_put_back_when_unpicked(w):
    w.product("A"); s = w.order("7")
    w.client.post("/api/live/sticker-photo", data=dict(JPG(), show=w.show, sticker="7", part="0"), headers=w.hdr, content_type="multipart/form-data")
    assert name(w, "7", "A")["ok"] and w.left("A") == 100                         # still on the shelf
    w.post("/api/pick/item/%d/toggle" % w.line(s)); assert w.left("A") == 99
    w.post("/api/pick/item/%d/toggle" % w.line(s)); assert w.left("A") == 100; w.check("A")


def test_a_product_that_is_gone_changes_nothing(w):
    w.product("A"); s = w.order("7"); photo(w, s); w.q("UPDATE products SET archived=1 WHERE sku=?", "A" + w.t)
    assert "Pick another" in name(w, "7", "A")["error"] and w.left("A") == 100
    assert not w.q("SELECT 1 FROM show_product_map WHERE import_label=? AND product_sku<>''", w.show)


def test_cleanup_lists_the_shows_whose_photos_wait(w):
    w.product("A"); s = w.order("7"); photo(w, s); b = w.order("8"); photo(w, b, "kit-photo"); nb = photo(w, b, "kit-photo")
    w.q("UPDATE show_product_map SET mapped_at='2026-01-01T10:00:00' WHERE import_label=?", w.show)        # however old
    n = lambda: {x["label"]: x["photos"] for x in w.client.get("/api/product-cleanup/shows").get_json()["shows"]}.get(w.show)
    assert n() == 3; name(w, "7", "A"); name_part(w, nb, "A"); assert n() == 1


def test_the_list_offers_the_product_from_the_invoice(w):
    w.product("A", 40); w.q("UPDATE products SET name=? WHERE sku=?", "GLO Glo Serum Deluxe, 5ml " + w.t, "A" + w.t)
    d = w.client.get("/api/live/name-suggest", query_string={"q": "glo 5 ml serum " + w.t}).get_json()["items"]
    assert d[0]["sku"] == "A" + w.t and d[0]["on_hand"] == 40 and "avg_cost" not in d[0]


@pytest.mark.parametrize("left,cost,want", [(0, 0, (7, 4.0)), (0, 9, (7, 4.0)), (5, 2, (12, 3.67))])
def test_an_invoice_that_comes_later(w, left, cost, want):
    w.product("A", left, cost)
    for i in range(3): s = w.order(str(i)); photo(w, s); w.pack(s); name(w, str(i), "A")
    assert w.left("A") == left - 3
    _confirm(w, {"name": "Product A, as the supplier writes it", "supplier_sku": "S" + w.t, "store_sku": "A" + w.t, "qty": 10, "unit_cost": 4})
    r = w.q("SELECT on_hand,avg_cost FROM products WHERE sku=?", "A" + w.t)[0]
    assert (r["on_hand"], round(r["avg_cost"], 2)) == want; w.check("A", left)


def test_an_invoice_line_offers_the_product_below_zero(w, monkeypatch):
    s = w.order("7"); photo(w, s); w.pack(s); w.post("/api/live/sticker-assign", show=w.show, sticker="7", part=0, qty=1, name="Zorba mask " + w.t, cost=2)
    line = {"name": "ZORBA Night Mask %s 50ml" % w.t, "supplier_sku": "Q" + w.t, "barcode": "", "qty": 10, "unit_cost": 4}
    monkeypatch.setattr(w.A, "_ai_extract_line_items", lambda f: (True, [dict(line)]))
    it = w.client.post("/api/products/import-pdf", data=JPG(), headers=w.hdr, content_type="multipart/form-data").get_json()["items"][0]
    assert not it["store_sku"] and it["similar"][0]["on_hand"] == -1
    _confirm(w, dict(line, store_sku=it["similar"][0]["sku"])); r = w.q("SELECT on_hand,avg_cost FROM products WHERE sku=?", it["similar"][0]["sku"])[0]
    assert tuple(r) == (9, 4.0)


DRIVER = """<script>(async function(){
  var out={},wait=function(ms){return new Promise(function(r){setTimeout(r,ms)})},t0=Date.now(),$=function(q){return document.querySelector(q)};
  var until=async function(f,w){while(!f()){if(Date.now()-t0>15000)throw new Error('timeout: '+w);await wait(20)}};
  var type=function(v){$('#nbName').value=v;$('#nbName').dispatchEvent(new Event('input'))};
  try{
    await until(function(){return document.querySelectorAll('.nbcard').length===3},'photos');
    out.badge=$('.show.on .badge').textContent;out.blind=$('#nbBlind').textContent.slice(0,6);
    type('something new');document.querySelectorAll('.nbcard')[0].click();out.fresh=$('#nbAssign').textContent;
    document.querySelectorAll('.nbcard')[1].click();type('glo 5 ml serum');
    await until(function(){return $('.nbopt')},'suggestions');out.first=$('.nbopt b').textContent;out.stock=$('.nbopt span').textContent;
    if(SHOOT){await wait(400);await fetch('/__result',{method:'POST',body:JSON.stringify(out)});return}
    $('.nbopt').click();out.button=$('#nbAssign').textContent;$('#nbAssign').click();
    await until(function(){return /named/.test($('#nbMsg').textContent)},'saved');out.msg=$('#nbMsg').textContent;
    out.left=document.querySelectorAll('.nbcard').length;out.wide=document.documentElement.scrollWidth-innerWidth;
  }catch(e){out.error=String(e)}
  await fetch('/__result',{method:'POST',body:JSON.stringify(out)});
})()</script>"""


@pytest.mark.skipif(not CHROME, reason="needs Google Chrome")
@pytest.mark.parametrize("size", [(1366, 900), (500, 900)])
def test_the_screen_names_two_photos_at_once(appmod, own_company, size):
    org, db = own_company; c = db()
    c.execute("INSERT INTO products(sku,name,on_hand,avg_cost) VALUES('1001','GLO That Glo Serum Deluxe, 5ml <b>',40,2)")
    c.execute("INSERT INTO products(sku,name,on_hand,avg_cost) VALUES('1002','Glo Eye Cream, 5ml',12,2)")
    for i in range(4):
        c.execute("INSERT INTO shipments(shipment_id,status,platform,import_batch,import_label) VALUES(?,'packed','tiktok','csv','Live 1')", ("B%d" % i,))
        c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,picked) VALUES(?,?,?,'Beauty Live',1,1)", ("B%d" % i, "O%d" % i, str(i)))
        if i: c.execute("INSERT INTO show_product_map(import_label,sticker_sku,part,product_sku,photo_url,mapped_at) VALUES('Live 1',?,0,'','x.jpg','2026-12-30T10:00:00')", (str(i),))
    c.commit(); res = []
    shoot = [True] if SHOT else []
    for s in shoot:
        srv = _serve(appmod, org, res, "/admin/product-cleanup", DRIVER.replace("SHOOT", "true"))
        try: _chrome("http://127.0.0.1:%d/__go?drive=1" % srv.server_port, size, "--screenshot=" + os.path.join(SHOT, "names-%d.png" % size[0]), "--virtual-time-budget=9000")
        finally: srv.shutdown()
        res.clear()
    srv = _serve(appmod, org, res, "/admin/product-cleanup", DRIVER.replace("SHOOT", "false"))
    try: _chrome("http://127.0.0.1:%d/__go?drive=1" % srv.server_port, size, until=lambda: res)
    finally: srv.shutdown()
    assert res and "error" not in res[0], res
    r = res[0]
    assert r["badge"] == "3 photos to name" and r["blind"] == "1 more" and r["fresh"] == "Save as a new product (1)"
    assert r["first"] == "GLO That Glo Serum Deluxe, 5ml <b>" and r["stock"] == "40 in stock" and r["button"] == "Assign to selected (2)"
    assert r["msg"] == "\u2713 2 photos named" and r["left"] == 1 and r["wide"] <= 0
    assert [x[0] for x in db().execute("SELECT on_hand FROM products ORDER BY sku")] == [38, 12]
