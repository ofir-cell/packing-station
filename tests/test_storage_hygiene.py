"""Storage hygiene: old TikTok webhook events are pruned, old raw orders are compressed
but still readable, disk alerts fire once per level, and the storage report / compact
actions are platform-owner only."""
import json, os, uuid
from datetime import datetime, timedelta


def _ts(dt):
    return dt.strftime('%Y-%m-%d %H:%M:%S')


def test_prune_deletes_only_old_events(appmod):
    tag = uuid.uuid4().hex[:6]
    now = datetime.utcnow()
    c = appmod.pdb()
    c.execute("INSERT INTO tiktok_events(shop_id,org_id,type,order_id,status,payload,received_at) "
              "VALUES(?,?,1,?, 'X', ?, ?)", ("s" + tag, "o", "old" + tag, "{}", _ts(now - timedelta(days=45))))
    c.execute("INSERT INTO tiktok_events(shop_id,org_id,type,order_id,status,payload,received_at) "
              "VALUES(?,?,1,?, 'X', ?, ?)", ("s" + tag, "o", "new" + tag, "{}", _ts(now - timedelta(days=5))))
    c.commit(); c.close()
    appmod._tt_prune_raw(now=now)
    c = appmod.pdb()
    left = {r[0] for r in c.execute("SELECT order_id FROM tiktok_events WHERE shop_id=?", ("s" + tag,))}
    c.close()
    assert left == {"new" + tag}


def test_old_raw_is_compressed_and_still_readable(appmod):
    org = "org-" + uuid.uuid4().hex[:6]
    now = datetime.utcnow()
    old_ct = int((now - timedelta(days=90) - datetime(1970, 1, 1)).total_seconds())
    new_ct = int((now - timedelta(days=3) - datetime(1970, 1, 1)).total_seconds())
    big = {"id": "OLD", "line_items": [{"product_name": "Lip " * 200}], "status": "COMPLETED"}
    fresh = {"id": "NEW", "line_items": [], "status": "AWAITING_SHIPMENT"}
    c = appmod.pdb()
    for oid, ct, o in (("OLD", old_ct, big), ("NEW", new_ct, fresh)):
        c.execute("INSERT INTO tiktok_orders(order_id,org_id,shop_id,status,line_items,create_time,raw) "
                  "VALUES(?,?,?,?,?,?,?)", (oid, org, "s", o["status"], "[]", ct, json.dumps(o)))
    c.commit(); c.close()
    res = appmod._tt_prune_raw(now=now)
    assert res["orders_compressed"] >= 1
    c = appmod.pdb()
    rows = {r["order_id"]: r for r in c.execute(
        "SELECT order_id, raw, raw_z, status, line_items FROM tiktok_orders WHERE org_id=?", (org,))}
    c.close()
    assert rows["OLD"]["raw"] == "" and rows["OLD"]["raw_z"], "old raw should be compressed"
    assert len(rows["OLD"]["raw_z"]) < len(json.dumps(big)), "compressed copy should be smaller"
    assert rows["OLD"]["status"] == "COMPLETED" and rows["OLD"]["line_items"] == "[]", "status/items kept"
    assert rows["NEW"]["raw"] and rows["NEW"]["raw_z"] is None, "recent raw untouched"
    stored = {o["id"]: o for o in appmod._tt_stored_orders(org)}
    assert stored["OLD"] == big and stored["NEW"] == fresh, "regroup/export still see every order"


def test_prune_is_idempotent(appmod):
    now = datetime.utcnow()
    appmod._tt_prune_raw(now=now)
    again = appmod._tt_prune_raw(now=now)
    assert again["events_deleted"] == 0 and again["orders_compressed"] == 0


def test_disk_alert_once_per_level(appmod, monkeypatch):
    sent = []
    monkeypatch.setattr(appmod, "_send_email", lambda to, subj, body, *a, **k: sent.append(subj) or (True, None))
    monkeypatch.setenv("DISK_ALERT_EMAIL", "ops@example.com")
    marker = os.path.join(appmod.DATA_DIR, ".disk_alert_level")
    if os.path.exists(marker): os.remove(marker)
    u = lambda pct: {"pct": pct, "used": pct * 10_000_000, "total": 1_000_000_000, "free": (100 - pct) * 10_000_000}
    assert appmod._disk_alert_check(u(50)) is None
    assert appmod._disk_alert_check(u(72)) == 70
    assert appmod._disk_alert_check(u(75)) is None, "no repeat at the same level"
    assert appmod._disk_alert_check(u(88)) == 85
    assert appmod._disk_alert_check(u(90)) is None
    assert appmod._disk_alert_check(u(60)) is None   # re-arms below 65%
    assert appmod._disk_alert_check(u(71)) == 70
    assert len(sent) == 3


def test_storage_report_is_owner_only(appmod, admin, client):
    r = admin.get("/api/ops/storage")
    assert r.status_code in (302, 401, 403), "a tenant admin must not see the platform storage report"
    with client.session_transaction() as s:
        s.update(user="owner", role="superadmin", roles=["superadmin"], org=appmod.DEFAULT_ORG)
    r = client.get("/api/ops/storage?tables=1")
    assert r.status_code == 200
    j = r.get_json()
    assert j["ok"] and j["disk"]["total"] > 0
    plat = [d for d in j["databases"] if d["db"] == "platform"][0]
    names = {t["name"] for t in plat["tables"]}
    assert "tiktok_orders" in names and "tiktok_events" in names


def test_compact_rejects_unknown_db_and_non_owner(appmod, admin, client):
    r = admin.post("/api/ops/storage/compact", json={"db": "platform"}, headers=admin.csrf)
    assert r.status_code in (302, 401, 403)
    with client.session_transaction() as s:
        s.update(user="owner", role="superadmin", roles=["superadmin"], org=appmod.DEFAULT_ORG)
    client.set_cookie("csrf_token", "tok")
    r = client.post("/api/ops/storage/compact", json={"db": "nope"}, headers={"X-CSRF-Token": "tok"})
    assert r.status_code == 400


def test_compact_db_switches_to_incremental(appmod, tmp_path):
    import sqlite3
    p = str(tmp_path / "x.db")
    c = sqlite3.connect(p); c.execute("PRAGMA journal_mode=WAL"); c.execute("CREATE TABLE t(x)")
    c.executemany("INSERT INTO t VALUES(?)", [("y" * 3000,)] * 2000); c.commit()
    c.execute("DELETE FROM t"); c.commit(); c.close()
    before = os.path.getsize(p)
    appmod._compact_db("test", p)
    info = appmod._db_page_info(p)
    assert info["auto_vacuum"] == "incremental"
    assert os.path.getsize(p) < before
    assert appmod._compact_status_read()["state"] == "done"
