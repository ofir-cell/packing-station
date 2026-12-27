"""cycle-117: live profit totals (_live_totals) understated no-barcode / unpriced items.

Same root cause as cycle-116, but on the live running profit: revenue summed live_sales.unit_price,
which is 0 for items scanned without a price. After the CSV import the real sale price is on the
sold order lines, so the live profit must attribute it (the way /api/profit does) instead of 0.
"""
import uuid


def _seed(A, sdb, *, live_price, order_rev, with_orders):
    tag = uuid.uuid4().hex[:6].upper()
    label = "LT " + tag; sku = "L-" + tag
    c = sdb()
    c.execute("INSERT INTO products(sku,name,barcode,avg_cost) VALUES(?,?,?,1.0)", (sku, "Item " + tag, "NB-" + tag))
    c.execute("INSERT INTO show_product_map(import_label,sticker_sku,part,product_sku,depleted_qty) VALUES(?,?,?,?,0)",
              (label, "13", 1, sku))
    for i in range(2):
        c.execute("""INSERT INTO live_sales(import_label,sticker_sku,part,product_sku,qty,unit_cost,unit_price,sold_at)
                     VALUES(?,?,?,?,1,1.0,?,?)""", (label, "13", 1, sku, live_price, "2026-12-26T10:0%d:00" % i))
        if with_orders:
            sid = "LT%s-%d" % (tag, i)
            c.execute("INSERT INTO shipments(shipment_id,status,import_label,platform) VALUES(?,'pending',?,'tiktok')", (sid, label))
            c.execute("""INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,revenue)
                         VALUES(?,?,'13',?,1,?)""", (sid, "O" + sid, label + " PART 1", order_rev))
    c.commit()
    return label, sku, c


def test_live_profit_uses_order_revenue_when_price_is_zero(appmod, sdb):
    label, sku, c = _seed(appmod, sdb, live_price=0, order_rev=5.0, with_orders=True)
    try:
        tot = appmod._live_totals(c, label, True)
    finally:
        c.close()
    assert tot["units"] == 2
    assert tot["revenue"] == 10.0          # was 0.0 before: 2 order lines x $5
    assert tot["cogs"] == 2.0 and tot["profit"] == 8.0


def test_no_orders_yet_stays_zero(appmod, sdb):
    """During the live, before the CSV import, there are no order lines — 0 is the best available."""
    label, sku, c = _seed(appmod, sdb, live_price=0, order_rev=0.0, with_orders=False)
    try:
        tot = appmod._live_totals(c, label, True)
    finally:
        c.close()
    assert tot["units"] == 2 and tot["revenue"] == 0.0


def test_priced_live_sale_unchanged(appmod, sdb):
    """A live sale that already has a price must not be overwritten by order revenue."""
    label, sku, c = _seed(appmod, sdb, live_price=4.0, order_rev=99.0, with_orders=True)
    try:
        tot = appmod._live_totals(c, label, True)
    finally:
        c.close()
    assert tot["revenue"] == 8.0           # 2 x $4 kept; NOT the $99 order lines
