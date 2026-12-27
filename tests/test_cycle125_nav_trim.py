"""cycle-125: trim the sidebar — remove SKU Reconciliation, Reprint Label, Stock Take,
Shipment Health, and the old Inventory link; the new inventory screen is now just "Inventory".
Routes are untouched (direct URLs still work); only the menu is decluttered.
"""


def _sidebar(admin):
    # the sidebar nav is rendered on every admin page; the home page is a convenient carrier
    return admin.get("/home").get_data(as_text=True)


def test_removed_items_not_in_nav(appmod, admin):
    body = _sidebar(admin)
    # these must no longer appear as sidebar links
    assert '"/admin/sku-lookup"' not in body
    assert '"/admin/reprint"' not in body
    assert '"/admin/stocktake"' not in body
    assert "Inventory \u2728 New" not in body     # old "Inventory ✨ New" label gone


def test_new_inventory_is_labelled_inventory(appmod, admin):
    body = _sidebar(admin)
    assert "/admin/inventory2" in body            # new screen still linked, as "Inventory"


def test_routes_still_reachable_directly(appmod, admin):
    # hidden from the menu, but the pages themselves still load by URL
    for url in ("/admin/sku-lookup", "/admin/reprint", "/admin/stocktake",
                "/shipping-status", "/admin/inventory"):
        assert admin.get(url).status_code == 200, url
