"""cycle-108: the cancelled-items gate is per-part. A cancelled item from a later part (e.g. part 5)
must not block picking an order from an already-cleared part (1-4). It stays a hard gate: an order
whose own part still has uncleared cancelled items is blocked. Exercised via the pick endpoint
(which runs in a request context, like production).
"""
import uuid


def _seed(sdb):
    label = "Live " + uuid.uuid4().hex[:5]
    c = sdb()
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('cleanout_backfilled','1')")
    ids = {}
    for pt in (1, 2):
        sid = "o%d-%s" % (pt, uuid.uuid4().hex[:4])
        c.execute("INSERT INTO shipments(shipment_id,status,import_label,platform) VALUES(?,?,?,'tiktok')", (sid, "pending", label))
        c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity) VALUES(?,?,?,?,1)",
                  (sid, "O" + sid, str(pt), "BEAUTY PART %d" % pt))
        ids[pt] = sid
        cx = "c%d-%s" % (pt, uuid.uuid4().hex[:4])   # a cancelled item in that part, sitting on the table
        c.execute("INSERT INTO shipments(shipment_id,status,import_label,platform) VALUES(?,?,?,'tiktok')", (cx, "cancelled", label))
        c.execute("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity,cancelled) VALUES(?,?,?,?,1,1)",
                  (cx, "O" + cx, "g" + str(pt), "BEAUTY PART %d" % pt))
    # mark the show cleaned out so only the cancelled-items gate is in play
    c.commit(); c.close()
    return label, ids


def test_cancelled_gate_is_per_part(appmod, admin, sdb):
    label, ids = _seed(sdb)
    admin.post("/api/show/cleanout", json={"label": label}, headers=admin.csrf)   # full cleanout → isolate the cancelled gate
    # Both parts still have uncleared cancelled items → both blocked.
    assert admin.get("/api/pick/" + ids[1]).get_json()["cleanup_blocked"] is True
    assert admin.get("/api/pick/" + ids[2]).get_json()["cleanup_blocked"] is True
    # Clear the PART 1 cancelled group only.
    g1 = [g for g in admin.get("/api/cleanup/" + label).get_json()["groups"] if "1" in str(g.get("part") or "")][0]
    admin.post("/api/cleanup/" + label + "/mark", json={"sku": g1["sku"], "part": g1["part"], "removed": True}, headers=admin.csrf)
    # Part 1 order now pickable; part 2 still blocked by its own uncleared cancel.
    assert admin.get("/api/pick/" + ids[1]).get_json()["cleanup_blocked"] is False
    assert admin.get("/api/pick/" + ids[2]).get_json()["cleanup_blocked"] is True
