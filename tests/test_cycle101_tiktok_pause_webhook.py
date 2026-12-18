"""Cycle-101: when TikTok ingestion is PAUSED (manual / selection-only mode), the webhook must not
auto-ingest orders — CS pulls the chosen live instead. When not paused, the webhook enqueues as before."""
import json
import uuid


def _post(client, payload):
    return client.post("/api/tiktok/webhook", data=json.dumps(payload),
                       headers={"Authorization": "sig", "Content-Type": "application/json"})


def test_paused_webhook_does_not_enqueue(appmod, client, monkeypatch):
    A = appmod
    org = A.DEFAULT_ORG
    monkeypatch.setattr(A, "_tt_webhook_verify", lambda body, sig: True)
    monkeypatch.setattr(A, "_tt_org_for_shop", lambda shop_id: org)
    monkeypatch.setattr(A, "_tt_is_paused", lambda o: True)      # paused
    calls = []
    monkeypatch.setattr(A, "_tt_enqueue_ingest", lambda *a, **k: calls.append(a))
    r = _post(client, {"type": 1, "shop_id": "SHOP", "data": {"order_id": "O" + uuid.uuid4().hex[:6]}})
    assert r.status_code == 200
    assert calls == []                                          # paused → no ingest


def test_unpaused_webhook_enqueues(appmod, client, monkeypatch):
    A = appmod
    org = A.DEFAULT_ORG
    monkeypatch.setattr(A, "_tt_webhook_verify", lambda body, sig: True)
    monkeypatch.setattr(A, "_tt_org_for_shop", lambda shop_id: org)
    monkeypatch.setattr(A, "_tt_is_paused", lambda o: False)     # live ingest on
    monkeypatch.setattr(A, "_tt_autosync_on", lambda: True)      # cycle-104: auto-sync explicitly enabled
    calls = []
    monkeypatch.setattr(A, "_tt_enqueue_ingest", lambda *a, **k: calls.append(a))
    r = _post(client, {"type": 1, "shop_id": "SHOP", "data": {"order_id": "O" + uuid.uuid4().hex[:6]}})
    assert r.status_code == 200
    assert len(calls) == 1                                       # not paused + autosync on → ingest enqueued
