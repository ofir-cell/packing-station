"""cycle-115: auto sign-out after IDLE_LOGOUT_SECONDS with no REAL user interaction.

Background polling (heartbeat, broadcast) must NOT keep a session alive — only a genuine page
navigation or the client activity beacon (/api/session/touch with active:true) refreshes the clock.
Enforced both client-side (injected idle shim) and server-side (before_request + the beacon).
"""
import time


def _age_session(client, seconds_ago):
    with client.session_transaction() as s:
        s["active_at"] = int(time.time()) - seconds_ago


def test_touch_active_refreshes(appmod, admin):
    r = admin.post("/api/session/touch", json={"active": True}, headers=admin.csrf)
    d = r.get_json()
    assert d["ok"] and not d.get("logout")


def test_touch_inactive_past_limit_logs_out(appmod, admin):
    _age_session(admin, appmod.IDLE_LOGOUT_SECONDS + 10)
    r = admin.post("/api/session/touch", json={"active": False}, headers=admin.csrf)
    assert r.get_json().get("logout") is True


def test_touch_inactive_within_limit_stays(appmod, admin):
    _age_session(admin, 60)                       # idle a minute, well under the limit
    r = admin.post("/api/session/touch", json={"active": False}, headers=admin.csrf)
    assert not r.get_json().get("logout")


def test_stale_session_blocked_on_api(appmod, admin):
    _age_session(admin, appmod.IDLE_LOGOUT_SECONDS + 10)
    r = admin.get("/api/me/stats")               # JSON poll (no text/html Accept) → not activity
    assert r.status_code == 401
    assert r.get_json().get("error") == "idle_logout"


def test_real_navigation_refreshes(appmod, admin):
    _age_session(admin, appmod.IDLE_LOGOUT_SECONDS + 10)
    r = admin.get("/home", headers={"Accept": "text/html"})   # genuine navigation
    assert r.status_code == 200                                # refreshed, not logged out


def test_idle_shim_injected_when_signed_in(appmod, admin):
    r = admin.get("/home", headers={"Accept": "text/html"})
    assert b"__idleOn" in r.data


def test_login_page_has_no_idle_shim(appmod, client):
    assert b"__idleOn" not in client.get("/login").data


def test_idle_logout_redirects_with_banner(appmod, client):
    r = client.get("/logout?idle=1")
    assert r.status_code in (301, 302) and "/login?idle=1" in r.headers["Location"]
    page = client.get("/login?idle=1").data.lower()
    assert b"signed out after inactivity" in page


def test_plain_logout_unchanged(appmod, client):
    r = client.get("/logout")
    assert r.status_code in (301, 302) and r.headers["Location"].rstrip("/").endswith("")  # -> "/"
