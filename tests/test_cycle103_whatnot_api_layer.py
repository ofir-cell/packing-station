"""cycle-103a: read-only Whatnot Seller API ingestion layer.

Pull one live's orders + pickable items from the API (no CSV). All read-only — no DB writes.
The token has no buyer/address/label-document access, so these assert pickable content +
status + label-readiness only. Network is fully mocked via _wn_request.
"""
import json


SHOW_ID = "30beb00b-b6a3-4d01-bae6-ba7c8541a72d"


def _fake_wn(mapping):
    """Build a _wn_request stand-in from {path_prefix: (status, body)} with cursor support."""
    def _req(method, path, params=None, timeout=15):
        for pref, resp in mapping.items():
            if path == pref or path.startswith(pref):
                return resp
        return (404, {"error": "no stub for " + path})
    return _req


def test_wn_request_builds_url_with_params(appmod, monkeypatch):
    """Regression: _wn_request used _up/_ur/_ue without importing them → NameError('_up')
    on every real call (the Phase-0 probe was never exercised in prod). It must build a
    query string and parse JSON without raising."""
    import json as _json
    monkeypatch.setattr(appmod, "_wn_token", lambda: "wn_pat_tk_test")

    class FakeResp:
        status = 200
        def read(self): return _json.dumps({"data": [{"id": "s1"}], "next_cursor": ""}).encode()
        def __enter__(self): return self
        def __exit__(self, *a): return False

    seen = {}
    import urllib.request as _ur
    def fake_urlopen(req, timeout=15):
        seen["url"] = req.full_url
        return FakeResp()
    monkeypatch.setattr(_ur, "urlopen", fake_urlopen)
    sc, body = appmod._wn_request("GET", "/shows", params={"status": "ended", "limit": 50})
    assert sc == 200 and body["data"][0]["id"] == "s1"
    assert "status=ended" in seen["url"] and "/shows?" in seen["url"]


def test_orders_for_show_filters_by_show_and_stops_on_window(appmod, monkeypatch):
    # Newest-first page: two orders in our show, one in another show, one BEFORE the show start.
    orders = {"data": [
        {"id": "3", "show_id": SHOW_ID, "status": "pending_fulfillment", "created_at": "2026-12-18T05:00:00.000Z",
         "amounts": {"total": {"amount": "4.28"}}, "transaction_type": "auction"},
        {"id": "2", "show_id": "OTHER", "status": "pending_fulfillment", "created_at": "2026-12-18T04:00:00.000Z",
         "amounts": {"total": {"amount": "9"}}},
        {"id": "1", "show_id": SHOW_ID, "status": "cancelled", "created_at": "2026-12-17T12:00:00.000Z",
         "amounts": {"total": {"amount": "4"}}, "cancelled_at": "2026-12-17T13:00:00.000Z"},
        {"id": "0", "show_id": SHOW_ID, "status": "pending_fulfillment", "created_at": "2026-11-01T00:00:00.000Z"},
    ], "next_cursor": ""}
    monkeypatch.setattr(appmod, "_wn_request", _fake_wn({"/orders": (200, orders)}))
    got, err = appmod._wn_orders_for_show(SHOW_ID, since_iso="2026-12-17T11:29:44.820Z")
    assert err is None
    ids = [o["order_id"] for o in got]
    assert ids == ["3", "1"]            # only our show; the pre-window "0" was cut by stop()
    assert got[1]["status"] == "cancelled" and got[1]["cancelled_at"]


def test_order_items_normalize_products(appmod, monkeypatch):
    items = {"data": [{"id": "1661462595", "order_id": "1661466850", "product_id": "672987759",
                       "variant_id": "v1", "product_external_id": None,
                       "purchased_item": {"title": "HERA BEAUTY #2235", "sku": None},
                       "quantity": 2, "shipment_id": "568251135"}]}
    monkeypatch.setattr(appmod, "_wn_request", _fake_wn({"/orders/1661466850/items": (200, items)}))
    got, err = appmod._wn_order_items("1661466850")
    assert err is None and len(got) == 1
    it = got[0]
    assert it["title"] == "HERA BEAUTY #2235" and it["qty"] == 2
    assert it["shipment_id"] == "568251135" and it["sku"] == ""   # live item: no SKU


def test_shipment_label_readiness(appmod):
    # Pulled before Whatnot made the label: status 'created', null tracking → not ready.
    pending = appmod._wn_norm_shipment({"id": "9", "status": "created",
                                        "tracking": {"carrier": "usps", "tracking_code": None}})
    assert pending["label_ready"] is False and pending["carrier"] == "usps"
    # After the label exists.
    ready = appmod._wn_norm_shipment({"id": "9", "status": "label_created",
                                      "tracking": {"carrier": "usps", "tracking_code": "9400100000000000000000"}})
    assert ready["label_ready"] is True and ready["tracking_code"].startswith("9400")


def test_collect_show_assembles_without_writing(appmod, monkeypatch):
    show = {"id": SHOW_ID, "title": "FREE SHIPPING THURSDAY", "status": "ended",
            "scheduled_start_at": "2026-12-17T11:29:44.820Z", "ended_at": "2026-12-18T05:12:10.850Z"}
    orders = {"data": [{"id": "100", "show_id": SHOW_ID, "status": "pending_fulfillment",
                        "created_at": "2026-12-18T05:00:00.000Z", "amounts": {"total": {"amount": "4"}}}],
              "next_cursor": ""}
    items = {"data": [{"id": "it1", "order_id": "100", "product_id": "p1",
                       "purchased_item": {"title": "HERA BEAUTY #2235"}, "quantity": 1,
                       "shipment_id": "s1"}]}
    monkeypatch.setattr(appmod, "_wn_request", _fake_wn({
        "/shows/" + SHOW_ID: (200, show),
        "/orders/100/items": (200, items),
        "/orders": (200, orders),
    }))
    monkeypatch.setattr(appmod, "_WN_PAGE_PAUSE", 0)   # no sleeping in tests
    res = appmod._wn_collect_show(SHOW_ID)
    assert res["ok"] is True and res["count"] == 1
    assert res["show"]["title"] == "FREE SHIPPING THURSDAY"
    o = res["orders"][0]
    assert o["order_id"] == "100" and o["items"][0]["title"] == "HERA BEAUTY #2235"
    assert o["shipment_ids"] == ["s1"]
