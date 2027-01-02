# cycle-133: the Live Scan screen (/admin/live-scan) renders and is wired to the engine.
def test_page_renders_and_wired(client, admin):
    r = client.get("/admin/live-scan")
    assert r.status_code == 200
    html = r.data.decode()
    # the core controls are present
    assert "Live Scan" in html
    assert 'id="liveName"' in html
    assert 'id="scan"' in html
    assert 'id="platSeg"' in html
    # wired to every cycle-132 endpoint
    for ep in ["/api/live-scan/start", "/api/live-scan/scan", "/api/live-scan/multi",
               "/api/live-scan/photo", "/api/live-scan/finish-part", "/api/live-scan/undo"]:
        assert ep in html, ep
    # navbar substituted (sidebar rendered) and the screen inherits tenant theme tokens
    assert 'class="sidebar"' in html
    assert "var(--brand" in html


def test_nav_link_present(client, admin):
    r = client.get("/admin/live-scan")
    assert "/admin/live-scan" in r.data.decode()


def test_requires_login(appmod):
    # a fresh client with no session is redirected to login, not 200
    c = appmod.app.test_client()
    r = c.get("/admin/live-scan")
    assert r.status_code in (301, 302, 303, 401, 403)
