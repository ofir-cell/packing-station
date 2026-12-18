"""cycle-103c: CS selection screen for Whatnot — pick one live, load it, rename it.

Mirrors the TikTok /tiktok/lives flow. Selection-only: nothing auto-fills. Network mocked.
"""
import uuid

SID = "30beb00b-b6a3-4d01-bae6-ba7c8541a72d"


def test_pull_live_requires_show_id(appmod, admin, monkeypatch):
    monkeypatch.setattr(appmod, "_wn_ready", lambda: True)
    r = admin.post("/api/whatnot/pull-live", json={}, headers=admin.csrf)
    assert r.status_code == 200 and r.get_json()["ok"] is False


def test_pull_live_renames_and_materializes(appmod, admin, monkeypatch):
    monkeypatch.setattr(appmod, "_wn_ready", lambda: True)
    show_id = SID
    ship = "wnpk-" + uuid.uuid4().hex[:5]; oid = "WO-" + uuid.uuid4().hex[:5]
    collected = {"ok": True,
                 "show": {"show_id": show_id, "title": "ORIGINAL TITLE", "start": "2026-12-17T11:29:44.820Z"},
                 "orders": [{"order_id": oid, "show_id": show_id, "status": "pending_fulfillment",
                             "transaction_type": "auction", "created_at": "2026-12-18T05:00:00.000Z",
                             "items": [{"order_id": oid, "title": "HERA #5", "sku": "", "qty": 1,
                                        "shipment_id": ship}], "shipment_ids": [ship]}],
                 "ships": {}, "labels_pending": 1}
    # The pull must collect from the API (mocked) for THIS show only.
    monkeypatch.setattr(appmod, "_wn_collect_show", lambda sid, with_shipments=True: collected)
    name = "Friday Beauty Drop"
    r = admin.post("/api/whatnot/pull-live", json={"show_id": show_id, "custom_name": name}, headers=admin.csrf)
    assert r.status_code == 200
    body = r.get_json()
    assert body["ok"] and body["loaded"] == 1
    assert body["show"] == name                    # hand-set name won over the title
    c = appmod.sdb(appmod.DEFAULT_ORG)
    lbl = c.execute("SELECT import_label FROM shipments WHERE shipment_id=?", (ship,)).fetchone()
    cust = c.execute("SELECT custom_name FROM whatnot_shows WHERE show_id=?", (show_id,)).fetchone()
    c.close()
    assert lbl["import_label"] == name and cust["custom_name"] == name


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
