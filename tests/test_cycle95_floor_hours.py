"""Cycle-95: Warehouse Analytics 'Floor hours' + 'Pkgs / floor hr'. Floor time is the span from the
first to the last packed box per day (>= the active packing time), summed over days, so a manager can
divide cartons by real time on the floor for a true utilization number."""
import csv
import os
import uuid


def _admin(client, A):
    with client.session_transaction() as s:
        s.update(user="admin", role="admin", roles=["admin"], org=A.DEFAULT_ORG, name="Boss")
    client.set_cookie("csrf_token", "tok")
    return {"X-CSRF-Token": "tok"}


def _ship(A, trk):
    c = A.sdb(A.DEFAULT_ORG)
    sid = "S" + uuid.uuid4().hex[:8]
    c.execute("""INSERT INTO shipments(shipment_id,status,platform,import_batch,import_label,tracking_code,total_items)
                 VALUES(?,'packed','tiktok','b','L',?,1)""", (sid, trk))
    c.commit(); c.close()


def _write_log(A, rows):
    path = A.log_file(A.DEFAULT_ORG)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "time", "worker", "station", "duration_seconds", "tracking_number"])
        w.writeheader()
        for r in rows:
            w.writerow(r)


def test_floor_hours_is_first_to_last_box_span(appmod, client):
    A = appmod; _admin(client, A)
    for t in ("F1", "F2", "F3"):
        _ship(A, t)
    # three boxes 08:00 → 10:00 (2.00 h span), only ~1.5 min of actual video time
    _write_log(A, [
        {"date": "2026-12-09", "time": "08:00:00", "worker": "pat", "station": "1", "duration_seconds": "30", "tracking_number": "F1"},
        {"date": "2026-12-09", "time": "09:00:00", "worker": "pat", "station": "1", "duration_seconds": "30", "tracking_number": "F2"},
        {"date": "2026-12-09", "time": "10:00:00", "worker": "pat", "station": "1", "duration_seconds": "30", "tracking_number": "F3"},
    ])
    d = client.get("/api/packer-analytics?from=2026-12-09&to=2026-12-09&worker=pat").get_json()
    assert d["ok"] is True
    w = next(x for x in d["workers"] if x["worker"] == "pat")
    assert w["packages"] == 3
    assert w["floor_hours"] == 2.0                      # 08:00 → 10:00
    assert w["active_hours"] < w["floor_hours"]         # active (90s) is tiny vs the 2h span
    assert w["pkgs_per_floor_hr"] == 1.5                # 3 boxes / 2 h


def test_floor_never_below_active_single_box(appmod, client):
    A = appmod; _admin(client, A)
    _ship(A, "S1")
    # a single box on a day has no span → floor falls back to the box's own duration, never 0
    _write_log(A, [
        {"date": "2026-12-09", "time": "08:00:00", "worker": "sol", "station": "1", "duration_seconds": "45", "tracking_number": "S1"},
    ])
    d = client.get("/api/packer-analytics?from=2026-12-09&to=2026-12-09&worker=sol").get_json()
    w = next(x for x in d["workers"] if x["worker"] == "sol")
    assert w["floor_hours"] == round(45 / 3600, 2)      # = active, not 0 (no divide-by-zero)
    assert w["pkgs_per_floor_hr"] > 0
