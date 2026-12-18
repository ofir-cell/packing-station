"""cycle-105: the Today dashboard breaks the numbers down by sales channel (TikTok / Whatnot),
not TikTok only. /api/today returns a by_channel split; the 'packed but not shipped' alert counts
both channels.
"""
import datetime
import uuid

TODAY = datetime.datetime.now().strftime("%Y-%m-%d")


def _mk(c, sid, platform, label, status, revenue, created=TODAY):
    c.execute("""INSERT INTO shipments(shipment_id,status,platform,import_batch,import_label,show_date,buyer_username)
                 VALUES(?,?,?,?,?,?,?)""",
              (sid, status, platform, platform + "-api", label, TODAY, "buyer-" + sid))
    c.execute("""INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,revenue,created_time)
                 VALUES(?,?,?,?,1,?,?)""",
              (sid, "O" + sid, "SKU1", "Lip", revenue, created + "T05:00:00"))


def test_today_splits_by_channel(appmod, admin, sdb):
    tag = uuid.uuid4().hex[:5]
    c = sdb()
    # TikTok live: one pending + one packed; Whatnot live: one pending.
    _mk(c, "tt1-" + tag, "tiktok", "TT Live " + tag, "pending", 10)
    _mk(c, "tt2-" + tag, "tiktok", "TT Live " + tag, "packed", 5)
    _mk(c, "wn1-" + tag, "whatnot", "WN Live " + tag, "pending", 7)
    c.commit(); c.close()

    r = admin.get("/api/today")
    assert r.status_code == 200
    d = r.get_json()
    chans = {x["key"]: x for x in d.get("by_channel", [])}
    assert "tiktok" in chans and "whatnot" in chans
    tt, wn = chans["tiktok"], chans["whatnot"]
    # Sold today (distinct shipments with items today) — at least our seeded ones.
    assert tt["sold"] >= 2 and wn["sold"] >= 1
    assert tt["revenue"] >= 15 and wn["revenue"] >= 7      # admin sees revenue
    # Fulfillment split (from the backlog shows, which have pending>0).
    assert tt["packed"] >= 1 and tt["pending"] >= 1
    assert wn["pending"] >= 1


def test_channel_revenue_hidden_from_non_admin(appmod, client, sdb):
    # A manager/cs (not admin) gets the channel fulfillment split but no revenue.
    with client.session_transaction() as s:
        s.update(user="cs1", role="cs", roles=["cs"], org=appmod.DEFAULT_ORG)
    client.set_cookie("csrf_token", "tok")
    tag = uuid.uuid4().hex[:5]
    c = sdb(); _mk(c, "wn9-" + tag, "whatnot", "WN " + tag, "pending", 4); c.commit(); c.close()
    d = client.get("/api/today").get_json()
    wn = {x["key"]: x for x in d.get("by_channel", [])}.get("whatnot")
    assert wn is not None and wn["revenue"] is None     # money withheld from non-admins
