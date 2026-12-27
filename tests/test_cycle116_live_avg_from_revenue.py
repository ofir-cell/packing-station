"""cycle-116: After-Live Cleanup showed 'N sold · avg $0.00' for no-barcode / new products.

A no-barcode item scanned in Live Mode has no target price yet, so live_sales.unit_price defaults
to 0 — the units are counted but the revenue is 0, giving avg $0.00. The real sale price lives on
the sold order line (shipment_items.revenue). The data endpoint must fall back to that revenue to
show a real average, not $0.00. A product that *does* have a live-sale price is left unchanged.
"""
import uuid


def _seed_priceless_live_sale(A, units=2, order_revenue_each=5.0):
    """A product with `units` live_sales rows at unit_price 0, and matching sold order lines that
    DO carry revenue — the exact shape that produced avg $0.00."""
    tag = uuid.uuid4().hex[:6].upper()
    label = "AvgFix " + tag
    sku = "P-" + tag
    c = A.sdb(A.DEFAULT_ORG)
    c.execute("INSERT INTO products(sku,name,barcode) VALUES(?,?,?)", (sku, "Versace 5ml", "NB-" + tag))
    c.execute("""INSERT INTO show_product_map(import_label,sticker_sku,part,product_sku,depleted_qty)
                 VALUES(?,?,?,?,0)""", (label, "13", 1, sku))
    for i in range(units):
        c.execute("""INSERT INTO live_sales(import_label,sticker_sku,part,product_sku,qty,unit_cost,unit_price,sold_at)
                     VALUES(?,?,?,?,1,0,0,?)""", (label, "13", 1, sku, "2026-12-26T10:0%d:00" % i))
        sid = "AF%s-%d" % (tag, i)
        c.execute("INSERT INTO shipments(shipment_id,status,import_label,platform) VALUES(?,'pending',?,'tiktok')", (sid, label))
        c.execute("""INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,revenue)
                     VALUES(?,?,'13',?,1,?)""", (sid, "O" + sid, label + " PART 1", order_revenue_each))
    c.commit(); c.close()
    return label, sku


def _detail(client, label):
    return client.get("/api/product-cleanup", query_string={"show": label}).get_json()


def test_avg_comes_from_order_revenue_when_live_price_is_zero(appmod, admin):
    label, sku = _seed_priceless_live_sale(appmod, units=2, order_revenue_each=5.0)
    d = _detail(admin, label)
    it = [x for x in d["items"] if x["sku"] == sku][0]
    assert it["units"] == 2
    assert it["avg_sold"] == 5.0          # was 0.00 before the fix (revenue 10 / 2 units)


def test_live_sale_with_real_price_is_unchanged(appmod, admin):
    """A product whose live_sales already carry a price must NOT be overwritten by order revenue."""
    tag = uuid.uuid4().hex[:6].upper()
    label = "Keep " + tag; sku = "K-" + tag
    c = appmod.sdb(appmod.DEFAULT_ORG)
    c.execute("INSERT INTO products(sku,name,barcode) VALUES(?,?,?)", (sku, "Priced item", "B" + tag))
    c.execute("INSERT INTO show_product_map(import_label,sticker_sku,part,product_sku,depleted_qty) VALUES(?,?,?,?,0)",
              (label, "20", 0, sku))
    c.execute("""INSERT INTO live_sales(import_label,sticker_sku,part,product_sku,qty,unit_cost,unit_price,sold_at)
                 VALUES(?,?,?,?,3,0,4.0,?)""", (label, "20", 0, sku, "2026-12-26T11:00:00"))
    c.commit(); c.close()
    it = [x for x in _detail(admin, label)["items"] if x["sku"] == sku][0]
    assert it["units"] == 3 and it["avg_sold"] == 4.0
