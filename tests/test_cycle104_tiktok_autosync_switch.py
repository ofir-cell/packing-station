"""cycle-104: TikTok is selection-only by default — a GLOBAL auto-sync switch (off unless
TIKTOK_AUTOSYNC=1) stops the background sweep AND the webhook push for EVERY org, so no live is
opened on its own. CS loads a chosen live from /tiktok/lives (the manual pull is never gated).
"""
import json
import uuid


def _post(client, payload):
    return client.post("/api/tiktok/webhook", data=json.dumps(payload),
                       headers={"Authorization": "sig", "Content-Type": "application/json"})


def test_autosync_off_by_default(appmod, monkeypatch):
    monkeypatch.delenv("TIKTOK_AUTOSYNC", raising=False)
    assert appmod._tt_autosync_on() is False
    for v in ("1", "true", "YES", "on"):
        monkeypatch.setenv("TIKTOK_AUTOSYNC", v)
        assert appmod._tt_autosync_on() is True
    monkeypatch.setenv("TIKTOK_AUTOSYNC", "0")
    assert appmod._tt_autosync_on() is False


def test_sweep_skips_everything_when_autosync_off(appmod, monkeypatch):
    monkeypatch.setattr(appmod, "_tiktok_ready", lambda: True)
    monkeypatch.setattr(appmod, "_tt_autosync_on", lambda: False)
    # If the sweep did not bail out early it would hit the API — make that explode.
    def boom(*a, **k): raise AssertionError("sweep must not call the API when auto-sync is off")
    monkeypatch.setattr(appmod, "_tt_request", boom)
    appmod._tt_sweep_once()        # returns early, no exception


def test_webhook_does_not_ingest_when_autosync_off_even_if_not_paused(appmod, client, monkeypatch):
    A = appmod
    monkeypatch.setattr(A, "_tt_webhook_verify", lambda body, sig: True)
    monkeypatch.setattr(A, "_tt_org_for_shop", lambda shop_id: A.DEFAULT_ORG)
    monkeypatch.setattr(A, "_tt_is_paused", lambda o: False)     # NOT paused…
    monkeypatch.setattr(A, "_tt_autosync_on", lambda: False)     # …but auto-sync globally off
    calls = []
    monkeypatch.setattr(A, "_tt_enqueue_ingest", lambda *a, **k: calls.append(a))
    r = _post(client, {"type": 1, "shop_id": "SHOP", "data": {"order_id": "O" + uuid.uuid4().hex[:6]}})
    assert r.status_code == 200
    assert calls == []            # selection-only: nothing auto-ingested


def test_manual_pull_still_works_when_autosync_off(appmod, admin, monkeypatch):
    """The deliberate per-live pull must never be gated by the auto-sync switch."""
    monkeypatch.setattr(appmod, "_tt_autosync_on", lambda: False)
    captured = {}
    def fake_pull(org, days=30, room_id=None):
        captured["room"] = room_id; return {"ok": True, "loaded": 3, "shows": ["Live X"]}
    monkeypatch.setattr(appmod, "_tt_pull_core", fake_pull)
    r = admin.post("/api/tiktok/pull-live", json={"room_id": "ROOM9", "days": 45}, headers=admin.csrf)
    assert r.status_code == 200 and r.get_json()["ok"] is True
    assert captured["room"] == "ROOM9"
