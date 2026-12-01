"""Cycle-10 / cycle-92: the table-cleanout gate applies to every live — TikTok and Whatnot alike.
(Whatnot used to be exempt; it has cancelled/failed orders on the table too, so it now runs the same
pre-live cleanout loop.) The one-time 'cleanout_backfilled' migration exempts shows that existed
before the feature shipped, so these tests mark the backfill done first to test a fresh show."""
import uuid


def _backfilled(c):
    # Pretend the one-time migration already ran, so a newly created show is NOT auto-exempted.
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('cleanout_backfilled','1')")
    c.commit()


def _mk_show(c, label, platform, status="pending"):
    sid = f"S-{uuid.uuid4().hex[:8]}"
    c.execute("""INSERT INTO shipments(shipment_id,status,platform,import_batch,import_label)
                 VALUES(?,?,?,?,?)""",
              (sid, status, platform, platform + "-batch", label))
    c.execute("""INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity)
                 VALUES(?,?,?,?,1)""", (sid, "O-" + sid, "SK1", "Thing"))
    c.commit()
    return sid


def test_whatnot_show_needs_cleanout_like_tiktok(appmod, sdb):
    c = sdb()
    _backfilled(c)
    lbl = "WN Show " + uuid.uuid4().hex[:5]
    _mk_show(c, lbl, "whatnot")
    assert appmod._show_platform(c, lbl) == "whatnot"
    assert appmod._show_needs_cleanout(c, lbl) is True    # cycle-92: no longer exempt
    appmod._show_mark_cleanout(c, lbl, "tester")
    assert appmod._show_needs_cleanout(c, lbl) is False   # released after cleanout
    c.close()


def test_tiktok_show_still_needs_cleanout_until_marked(appmod, sdb):
    c = sdb()
    _backfilled(c)
    lbl = "TT Show " + uuid.uuid4().hex[:5]
    _mk_show(c, lbl, "tiktok")
    assert appmod._show_platform(c, lbl) == "tiktok"
    assert appmod._show_needs_cleanout(c, lbl) is True    # still gated
    appmod._show_mark_cleanout(c, lbl, "tester")
    assert appmod._show_needs_cleanout(c, lbl) is False   # released after cleanout
    c.close()


def test_show_with_no_pending_is_false(appmod, sdb):
    c = sdb()
    _backfilled(c)
    lbl = "WN Done " + uuid.uuid4().hex[:5]
    _mk_show(c, lbl, "whatnot", status="shipped")
    assert appmod._show_needs_cleanout(c, lbl) is False   # nothing to pick → no gate
    c.close()
