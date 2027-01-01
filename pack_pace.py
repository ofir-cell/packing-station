"""Packing pace by clock hour, before vs after a change (the admin "Packing Pace" screen).

Pure functions over packing-log rows, no Flask and no database, so the arithmetic can be tested
on its own. app.py reads the log, checks the role and serves the result.

What "pace" means here: boxes per hour of PACKING, not per hour of the shift.
  * a box is one tracking number per packer per day (filmed twice = one box);
  * a box's time is the gap since the same packer's previous box, so handling between two videos
    counts. A gap longer than BREAK_SEC is a break or other work: then only the video itself counts.

What "change" means: the boxes packed after the change, against the boxes the BEFORE pace would
have given in the same packing time. Two versions, because a plain average misleads:
  * same clock hours: an after-morning is only compared with before-mornings;
  * same packers: each person is only compared with their own earlier pace.
"""
from datetime import datetime, timedelta
from statistics import pstdev

BREAK_SEC = 600        # a longer gap between two boxes is a break, not packing
MAX_VIDEO_SEC = 3600   # same cut-off as Warehouse Analytics: a longer "recording" is a bogus value
MIN_HOURS = 1.0        # packing hours a packer needs on each side before a percentage is shown
MIN_HOUR_SLOT = 0.5    # ... and a clock hour
MIN_DAY_HOURS = 1.0    # packing hours that make a day count in the day-to-day swing
MIN_BEFORE_DAYS = 3
MIN_AFTER_DAYS = 3


def _name(row):
    n = (row.get("worker") or "").strip()
    return "Unknown" if n in ("", "None") else n


def _when(row):
    try:
        return datetime.strptime((row.get("date") or "") + " " + (row.get("time") or ""), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def boxes(rows):
    """Log rows -> events [{worker, at, sec, box, trk}], one per saved video. `box` is 0 for a repeat
    video of the same package that day: its time counts, the package doesn't count again."""
    ev = []
    for r in rows:
        at = _when(r)
        if not at:
            continue
        try:
            dur = float(r.get("duration_seconds") or 0)
        except ValueError:
            dur = 0.0
        ev.append((_name(r), at, dur if 0 < dur <= MAX_VIDEO_SEC else 0.0, (r.get("tracking_number") or "").strip()))
    ev.sort(key=lambda e: (e[0], e[1]))
    out, prev, seen = [], None, set()
    for worker, at, dur, trk in ev:
        same_day = prev and prev[0] == worker and prev[1].date() == at.date()
        gap = (at - prev[1]).total_seconds() if same_day else None
        # A slow box can take longer than BREAK_SEC: its own video proves the gap was packing.
        sec = gap if gap is not None and gap <= max(BREAK_SEC, dur + 60) else dur
        key = (worker, at.date(), trk)
        out.append({"worker": worker, "at": at, "sec": sec, "box": 0 if key in seen else 1, "trk": trk})
        seen.add(key)
        prev = (worker, at)
    return out


def _sum(events):
    n = sum(e["box"] for e in events)
    h = sum(e["sec"] for e in events) / 3600.0
    return n, h


def _pace(n, h):
    return n / h if n and h > 0 else None


def _pct(after, before):
    return round(100.0 * (after / before - 1), 1) if after is not None and before else None


def _group(events, key):
    g = {}
    for e in events:
        g.setdefault(key(e), []).append(e)
    return {k: _sum(v) for k, v in g.items()}


def like_for_like(before, after, key, need):
    """Change in %, comparing each group (clock hour, packer) only with itself. Groups without
    `need` packing hours on both sides are left out. Returns (pct or None, share of the after
    packing time that could be compared)."""
    b, a = _group(before, key), _group(after, key)
    actual = expected = used = 0.0
    for k, (n, h) in a.items():
        bn, bh = b.get(k, (0, 0))
        if h < need or bh < need or not bn:
            continue
        actual += n
        expected += h * bn / bh
        used += h
    total = sum(h for _, h in a.values())
    return (_pct(actual, expected) if expected else None), (round(100 * used / total) if total else 0)


def _hour(e):
    return e["at"].hour


def _day(e):
    return e["at"].date()


def day_swing(before):
    """How far an ordinary day before the change was from the other days, in % (standard deviation),
    each day at the same clock hours. This is the noise a real change has to beat."""
    days = [d for d, (_, h) in _group(before, _day).items() if h >= MIN_DAY_HOURS]
    diffs = []
    for d in days:
        p, _ = like_for_like([e for e in before if _day(e) != d], [e for e in before if _day(e) == d],
                             _hour, MIN_HOUR_SLOT)
        if p is not None:
            diffs.append(p)
    return (round(pstdev(diffs), 1) if len(diffs) >= MIN_BEFORE_DAYS else None), len(diffs)


def verdict(change, swing, before_days, after_days):
    """'faster' | 'slower' | 'same' | 'early' | 'none', and the % a change must pass to count."""
    if change is None:
        return "none", None
    if swing is None or after_days < 1:
        return "early", None
    need = round(max(3.0, 2 * swing * (1.0 / before_days + 1.0 / after_days) ** 0.5), 1)
    if after_days < MIN_AFTER_DAYS:
        return "early", need
    if abs(change) < need:
        return "same", need
    return ("faster" if change > 0 else "slower"), need


def _side(events, items):
    n, h = _sum(events)
    known = [items[e["trk"]] for e in events if e["box"] and items.get(e["trk"])]
    return {"boxes": n, "hours": round(h, 1), "pace": round(_pace(n, h), 1) if _pace(n, h) else None,
            "sec_per_box": round(3600.0 * h / n) if n else None,
            "days": len({_day(e) for e in events}), "packers": len({e["worker"] for e in events}),
            "items_per_box": round(sum(known) / len(known), 2) if known else None}


def _pair(b, a, need):
    (bn, bh), (an, ah) = b, a
    ok = bh >= need and ah >= need
    bp, ap = _pace(bn, bh), _pace(an, ah)
    return {"before_boxes": bn, "after_boxes": an, "before_hours": round(bh, 1), "after_hours": round(ah, 1),
            "before_pace": round(bp, 1) if bp else None, "after_pace": round(ap, 1) if ap else None,
            "change": _pct(ap, bp) if ok else None}


def window(since, until, days):
    """(first moment of the before period, since, until)."""
    return since - timedelta(days=days), since, until


def report(rows, since, until, days, worker="", items=None):
    """The whole screen as one dict. `rows` may cover more than the two periods; `items` maps a
    tracking number to its number of products (used only to show if the boxes themselves changed)."""
    items = items or {}
    start, since, until = window(since, until, days)
    ev = [e for e in boxes(rows) if start <= e["at"] < until]
    names = sorted({e["worker"] for e in ev})
    everyone = ev
    if worker:
        ev = [e for e in ev if e["worker"] == worker]
    before = [e for e in ev if e["at"] < since]
    after = [e for e in ev if e["at"] >= since]

    bh, ah = _group(before, _hour), _group(after, _hour)
    hours = []
    for h in sorted(set(bh) | set(ah)):
        r = _pair(bh.get(h, (0, 0)), ah.get(h, (0, 0)), MIN_HOUR_SLOT)
        r["hour"] = h
        hours.append(r)

    bw = _group([e for e in everyone if e["at"] < since], lambda e: e["worker"])
    aw = _group([e for e in everyone if e["at"] >= since], lambda e: e["worker"])
    packers = []
    for n in names:
        r = _pair(bw.get(n, (0, 0)), aw.get(n, (0, 0)), MIN_HOURS)
        r["name"] = n
        packers.append(r)
    packers.sort(key=lambda r: (-r["after_boxes"], -r["before_boxes"], r["name"]))

    change, covered = like_for_like(before, after, _hour, MIN_HOUR_SLOT)
    same_packers, _ = like_for_like(before, after, lambda e: e["worker"], MIN_HOURS)
    swing, before_days = day_swing(before)
    after_days = sum(1 for _, h in _group(after, _day).values() if h >= MIN_DAY_HOURS)
    word, need = verdict(change, swing, before_days, after_days)
    b, a = _side(before, items), _side(after, items)
    return {"since": since.strftime("%Y-%m-%d %H:%M"), "until": until.strftime("%Y-%m-%d %H:%M"),
            "from": start.strftime("%Y-%m-%d %H:%M"), "days": days, "worker": worker,
            "before": b, "after": a, "change": change, "covered": covered,
            "same_packers": None if worker else same_packers,
            "items_change": _pct(a["items_per_box"], b["items_per_box"]),
            "swing": swing, "needed": need, "verdict": word, "before_days": before_days, "after_days": after_days,
            "min_after_days": MIN_AFTER_DAYS, "hours": hours, "packers": packers, "names": names}
