"""cycle-119: the redesigned inventory screen at /admin/inventory2 (opt-in, new route).

Smoke-level: the page renders for admin/cs with placeholders resolved, is gated from the floor,
and the live /admin/inventory is still served unchanged.
"""


def test_page_renders_for_admin(appmod, admin):
    r = admin.get("/admin/inventory2")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert 'id="rows"' in body and 'id="panel"' in body          # catalog + product panel present
    assert "ISADMIN=1" in body                                    # __ISADMIN__ resolved for admin
    assert "__ISADMIN__" not in body and "__NAVBAR__" not in body  # no leftover placeholders
    assert "/api/products/catalog" in body                        # wired to the real feed


def test_page_marks_cs_not_admin(appmod, client):
    with client.session_transaction() as s:
        s.clear(); s.update(user="cs1", role="cs", roles=["cs"], name="cs1", org=appmod.DEFAULT_ORG)
    client.set_cookie("csrf_token", "tok")
    body = client.get("/admin/inventory2").get_data(as_text=True)
    assert "ISADMIN=0" in body


def test_page_blocked_for_worker(appmod, client):
    with client.session_transaction() as s:
        s.clear(); s.update(user="w1", role="worker", roles=["worker"], name="w1", org=appmod.DEFAULT_ORG)
    client.set_cookie("csrf_token", "tok")
    r = client.get("/admin/inventory2")
    assert r.status_code in (302, 401, 403)


def test_old_inventory_still_served(appmod, admin):
    assert admin.get("/admin/inventory").status_code == 200


def test_nav_links_to_new_screen(appmod, admin):
    # the new screen is reachable from the sidebar (added alongside the old Inventory link)
    body = admin.get("/admin/inventory").get_data(as_text=True)
    assert "/admin/inventory2" in body


def test_clean_junk_button_present(appmod, admin):
    # the inventory screen has the tracking-junk cleanup button wired to the purge endpoint
    body = admin.get("/admin/inventory2").get_data(as_text=True)
    assert 'id="cleanBtn"' in body and "/api/products/purge-tracking-junk" in body
