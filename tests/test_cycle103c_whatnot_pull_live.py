"""cycle-103c: CS selection screen for Whatnot — pick one live, load it, rename it.

Mirrors the TikTok /tiktok/lives flow. Selection-only: nothing auto-fills. Network mocked.
"""
import uuid

SID = "30beb00b-b6a3-4d01-bae6-ba7c8541a72d"


def test_pull_live_requires_show_id(appmod, admin, monkeypatch):
    monkeypatch.setattr(appmod, "_wn_ready", lambda: True)
    r = admin.post("/api/whatnot/pull-live", json={}, headers=admin.csrf)
    assert r.status_code == 200 and r.get_json()["ok"] is False


def test_pull_live_starts_in_background_and_renames(appmod, admin, monkeypatch):
    monkeypatch.setattr(appmod, "_wn_ready", lambda: True)
    # Background worker is stubbed so this test only checks the fast path: start + rename.
    monkeypatch.setattr(appmod, "_wn_materialize_show", lambda org, sid, **k: {"ok": True, "loaded": 0})
    show_id = SID
    name = "Friday Beauty Drop"
    r = admin.post("/api/whatnot/pull-live", json={"show_id": show_id, "custom_name": name}, headers=admin.csrf)
    assert r.status_code == 200
    body = r.get_json()
    assert body["ok"] and body.get("started") is True     # returns at once, work runs in background
    c = appmod.sdb(appmod.DEFAULT_ORG)
    cust = c.execute("SELECT custom_name FROM whatnot_shows WHERE show_id=?", (show_id,)).fetchone()
    c.close()
    assert cust and cust["custom_name"] == name           # rename applied synchronously


def test_pull_worker_materializes_and_reports_progress(appmod, monkeypatch):
    show_id = "22222222-b6a3-4d01-bae6-ba7c8541a72d"
    ship = "wnpk-" + uuid.uuid4().hex[:5]; oid = "WO-" + uuid.uuid4().hex[:5]
    collected = {"ok": True,
                 "show": {"show_id": show_id, "title": "ORIGINAL TITLE", "start": "2026-12-17T11:29:44.820Z"},
                 "orders": [{"order_id": oid, "show_id": show_id, "status": "pending_fulfillment",
                             "transaction_type": "auction", "created_at": "2026-12-18T05:00:00.000Z",
                             "items": [{"order_id": oid, "title": "HERA #5", "sku": "", "qty": 1,
                                        "shipment_id": ship}], "shipment_ids": [ship]}],
                 "ships": {}, "labels_pending": 1}

    def fake_collect(sid, with_shipments=True, progress=None):
        if progress: progress(1, 1)          # report 100%
        return collected
    monkeypatch.setattr(appmod, "_wn_collect_show", fake_collect)
    # Run the worker synchronously (what the background thread calls).
    appmod._wn_pull_worker(appmod.DEFAULT_ORG, show_id)
    job = appmod._wn_job_get(appmod.DEFAULT_ORG, show_id)
    assert job["status"] == "done" and job["loaded"] == 1
    assert job["done"] == 1 and job["total"] == 1
    c = appmod.sdb(appmod.DEFAULT_ORG)
    lbl = c.execute("SELECT import_label FROM shipments WHERE shipment_id=?", (ship,)).fetchone()
    c.close()
    assert lbl is not None


def test_recent_shows_lists_and_dedupes(appmod, admin, monkeypatch):
    monkeypatch.setattr(appmod, "_wn_ready", lambda: True)

    def fake_req(method, path, params=None, timeout=15):
        st = (params or {}).get("status")
        if st == "ended":
            return (200, {"data": [{"id": "s1", "title": "Thursday Live", "status": "ended",
                                    "ended_at": "2026-12-18T05:00:00.000Z"}], "next_cursor": ""})
        if st == "live":
            return (200, {"data": [{"id": "s2", "title": "Live Now", "status": "live",
                                    "scheduled_start_at": "2026-12-18T06:00:00.000Z"}], "next_cursor": ""})
        return (200, {"data": [], "next_cursor": ""})
    monkeypatch.setattr(appmod, "_wn_request", fake_req)
    r = admin.get("/api/whatnot/shows")
    assert r.status_code == 200
    shows = r.get_json()["shows"]
    ids = {s["show_id"] for s in shows}
    assert ids == {"s1", "s2"}
    live = [s for s in shows if s["show_id"] == "s2"][0]
    assert live["status"] == "live" and live["name"] == "Live Now"
