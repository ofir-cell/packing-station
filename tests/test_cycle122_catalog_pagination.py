"""cycle-122: /api/products/catalog pagination — 25/50/100 per page, navigable."""
import uuid


def _seed(sdb, n, token):
    c = sdb()
    for i in range(n):
        c.execute("""INSERT INTO products(sku,name,barcode,avg_cost,target_price,on_hand,updated_at)
                     VALUES(?,?,?,5,10,20,datetime('now','-'||?||' seconds'))""",
                  (token + "%03d" % i, token + " item " + str(i), "B" + token + str(i), i))
    c.commit(); c.close()


def _cat(admin, token, page=None, per=None):
    url = "/api/products/catalog?q=" + token
    if page: url += "&page=" + str(page)
    if per: url += "&per=" + str(per)
    return admin.get(url).get_json()


def test_default_25_per_page(appmod, admin, sdb):
    tk = uuid.uuid4().hex[:6].upper()
    _seed(sdb, 30, tk)
    d = _cat(admin, tk)
    assert d["per"] == 25 and d["page"] == 1
    assert d["matched"] == 30 and d["pages"] == 2
    assert len(d["items"]) == 25


def test_second_page(appmod, admin, sdb):
    tk = uuid.uuid4().hex[:6].upper()
    _seed(sdb, 30, tk)
    d = _cat(admin, tk, page=2)
    assert d["page"] == 2 and len(d["items"]) == 5


def test_per_50_and_100(appmod, admin, sdb):
    tk = uuid.uuid4().hex[:6].upper()
    _seed(sdb, 60, tk)
    assert len(_cat(admin, tk, per=50)["items"]) == 50
    d100 = _cat(admin, tk, per=100)
    assert d100["per"] == 100 and d100["pages"] == 1 and len(d100["items"]) == 60


def test_invalid_per_defaults_25(appmod, admin, sdb):
    tk = uuid.uuid4().hex[:6].upper()
    _seed(sdb, 10, tk)
    assert _cat(admin, tk, per=37)["per"] == 25


def test_page_clamped_to_last(appmod, admin, sdb):
    tk = uuid.uuid4().hex[:6].upper()
    _seed(sdb, 10, tk)
    d = _cat(admin, tk, page=99)   # only 1 page exists
    assert d["page"] == 1 and len(d["items"]) == 10


def test_pages_respect_filter(appmod, admin, sdb):
    """Pagination total follows the active filter, not the whole catalog."""
    tk = uuid.uuid4().hex[:6].upper()
    _seed(sdb, 30, tk)                     # all have cost+target, so none "needs cost"
    d = admin.get("/api/products/catalog?q=" + tk + "&filter=needscost").get_json()
    assert d["matched"] == 0 and d["pages"] == 1 and d["items"] == []
