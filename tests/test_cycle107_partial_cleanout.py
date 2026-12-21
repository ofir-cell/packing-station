"""cycle-107: per-part table clean-out. A long live can be cleared 'up to Part N' so those parts
pick while later parts stay blocked until they're cleared too.
"""
import uuid


def _seed(sdb, label, parts):
    """Create one pending shipment per (part) with a sticker name carrying that PART."""
    c = sdb(); ids = {}
    # Stop the one-time clean-out backfill from grandfathering our fresh show as 'already clean'.
    c.execute("CREATE TABLE IF NOT EXISTS show_state(import_label TEXT PRIMARY KEY)")
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('cleanout_backfilled','1')")
    for p in parts:
        sid = "s%d-%s" % (p, uuid.uuid4().hex[:4])
        c.execute("INSERT INTO shipments(shipment_id,status,import_label,platform) VALUES(?,?,?,'tiktok')",
                  (sid, "pending", label))
        c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity) VALUES(?,?,?,?,1)",
                  (sid, "O" + sid, str(p), "$1 BEAUTY 12/13 PART %d" % p))
        ids[p] = sid
    c.commit(); c.close()
    return ids


def test_partial_cleanout_gates_by_part(appmod, admin, sdb):
    A = appmod
    label = "Live " + uuid.uuid4().hex[:5]
    ids = _seed(sdb, label, [1, 2, 3])
    # Clean out only up to part 2.
    r = admin.post("/api/show/cleanout", json={"label": label, "through_part": 2}, headers=admin.csrf)
    assert r.status_code == 200 and r.get_json()["ok"]
    assert r.get_json()["cleaned_part"] == 2
    c = sdb()
    try:
        assert A._order_needs_cleanout(c, label, ids[1]) is False   # part 1 cleared → pickable
        assert A._order_needs_cleanout(c, label, ids[2]) is False   # part 2 cleared → pickable
        assert A._order_needs_cleanout(c, label, ids[3]) is True    # part 3 NOT cleared → blocked
    finally:
        c.close()


def test_clearing_last_part_becomes_full_cleanout(appmod, admin, sdb):
    A = appmod
    label = "Live " + uuid.uuid4().hex[:5]
    ids = _seed(sdb, label, [1, 2])
    # Clearing "up to part 2" where 2 is the highest part → promoted to a full clean-out.
    admin.post("/api/show/cleanout", json={"label": label, "through_part": 2}, headers=admin.csrf)
    c = sdb()
    try:
        assert A._show_needs_cleanout(c, label) is False            # whole show counts as cleaned
        assert A._order_needs_cleanout(c, label, ids[1]) is False
        assert A._order_needs_cleanout(c, label, ids[2]) is False
    finally:
        c.close()


def test_full_cleanout_still_works(appmod, admin, sdb):
    A = appmod
    label = "Live " + uuid.uuid4().hex[:5]
    ids = _seed(sdb, label, [1, 2, 3])
    admin.post("/api/show/cleanout", json={"label": label}, headers=admin.csrf)   # no through_part = full
    c = sdb()
    try:
        for p in (1, 2, 3):
            assert A._order_needs_cleanout(c, label, ids[p]) is False
    finally:
        c.close()
