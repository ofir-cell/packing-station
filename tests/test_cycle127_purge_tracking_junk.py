"""cycle-127: one-time cleanup — archive catalog products whose barcode is actually a tracking
number (junk created before the cycle-126 guard). Dry-run previews; apply soft-deletes (archived).
"""
import uuid


def _trk():
    return "99" + str(uuid.uuid4().int)[:22]       # unique, tracking-shaped (>= 20 digits)


def _seed(sdb):
    tag = uuid.uuid4().hex[:5]
    c = sdb()
    for i in range(3):
        t = _trk()
        c.execute("INSERT INTO products(sku,name,barcode,updated_at) VALUES(?,?,?,datetime('now'))",
                  (tag + "J%d" % i, "New product " + t, t))
    # a legit product that must survive
    good = tag + "GOOD"
    c.execute("INSERT INTO products(sku,name,barcode,updated_at) VALUES(?,?,?,datetime('now'))",
              (good, "Real Perfume", "3614270561634"))
    c.commit(); c.close()
    return tag, good


def test_dry_run_counts_without_changing(appmod, admin, sdb):
    tag, good = _seed(sdb)
    d = admin.post("/api/products/purge-tracking-junk?dry=1", headers=admin.csrf).get_json()
    assert d["ok"] and d["dry"] is True and d["count"] >= 3
    # nothing archived yet
    c = sdb()
    try:
        n = c.execute("SELECT COUNT(*) n FROM products WHERE sku LIKE ? AND COALESCE(archived,0)=1",
                      (tag + "%",)).fetchone()["n"]
    finally:
        c.close()
    assert n == 0


def test_apply_archives_junk_keeps_real(appmod, admin, sdb):
    tag, good = _seed(sdb)
    d = admin.post("/api/products/purge-tracking-junk", headers=admin.csrf).get_json()
    assert d["ok"] and d["archived"] >= 3
    c = sdb()
    try:
        junk = c.execute("SELECT COUNT(*) n FROM products WHERE sku LIKE ? AND sku<>? AND COALESCE(archived,0)=1",
                         (tag + "%", good)).fetchone()["n"]
        real = c.execute("SELECT archived FROM products WHERE sku=?", (good,)).fetchone()["archived"]
    finally:
        c.close()
    assert junk == 3
    assert (real or 0) == 0          # the real product is untouched


def test_admin_only(appmod, client, sdb):
    _seed(sdb)
    with client.session_transaction() as s:
        s.clear(); s.update(user="cs1", role="cs", roles=["cs"], name="cs1", org=appmod.DEFAULT_ORG)
    client.set_cookie("csrf_token", "tok")
    r = client.post("/api/products/purge-tracking-junk", headers={"X-CSRF-Token": "tok"})
    assert r.status_code == 403
