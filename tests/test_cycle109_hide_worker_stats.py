"""cycle-109: floor staff (worker/picker) don't see their pack-count displays — the running
counter, the worker home count/rank, the My-Profile numbers, and the leaderboard. Managers / CS /
admin still see everything.
"""


def _as_worker(client, appmod):
    with client.session_transaction() as s:
        s.clear()
        s.update(user="worker1", name="Worker One", role="worker", roles=["worker"], org=appmod.DEFAULT_ORG)
    client.set_cookie("csrf_token", "tok")


def test_worker_leaderboard_redirects(appmod, client):
    _as_worker(client, appmod)
    assert client.get("/leaderboard").status_code in (301, 302)   # floor staff bounced off


def test_admin_leaderboard_ok(appmod, admin):
    assert admin.get("/leaderboard").status_code == 200           # admin still sees it


def test_me_hides_numbers_for_worker(appmod, client):
    _as_worker(client, appmod)
    body = client.get("/me").get_data(as_text=True)
    assert "['rankPill','yourNumbers','achievementsSec']" in body  # hide script present
    assert "if('1'==='1')" in body                                 # flag ON for a worker


def test_me_shows_numbers_for_admin(appmod, admin):
    body = admin.get("/me").get_data(as_text=True)
    assert "if('0'==='1')" in body                                 # flag OFF for admin


def test_hide_helper_by_role(appmod):
    from flask import session as _sess
    for role, expect in (("worker", True), ("picker", True), ("packer", True),
                         ("admin", False), ("manager", False), ("cs", False)):
        with appmod.app.test_request_context("/"):
            _sess["role"] = role; _sess["roles"] = [role]
            assert appmod._hide_worker_stats() is expect, role
    with appmod.app.test_request_context("/"):
        _sess["role"] = "worker"; _sess["roles"] = ["worker", "cs"]
        assert appmod._hide_worker_stats() is False                # worker+cs still sees stats
