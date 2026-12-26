"""Fridays (an estimate, never called a list) and the message of every day.
Run: python3 test_friday.py   (real prices of December 2026, own temp files, sends nothing)"""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

import gold_jordan as g
import notify_daily as n

tmp = Path(tempfile.mkdtemp())
g.DATA_FILE = tmp / "lists.json"
n.SENT_FILE = tmp / "notified.txt"
THU, FRI, SAT = "2026-12-24", "2026-12-25", "2026-12-26"
THURSDAY = {24: (85.9, 82.2), 21: (74.8, 71.5), 18: (66.2, 60.7)}
SITE = {24: (85.8, 82.1), 21: (74.6, 71.3), 18: (66.0, 60.6)}
MOVED = {24: (86.3, 82.6), 21: (75.0, 71.7), 18: (66.4, 61.0)}
spot, sites, roya = 3637.0, {}, None
g.get_spot_usd_per_ounce = lambda: spot
g._read_source = lambda url, parse, s: sites.get(url)
g.read_roya = lambda *a, **k: roya
g.read_list_picture = lambda *a, **k: None


def at(day, hour):
    d = date.fromisoformat(day)
    g.jordan_today = n.jordan_today = lambda: d
    g.jordan_now = n.jordan_now = lambda: datetime(d.year, d.month, d.day, hour, 0)


def quiet(f, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return f(*a, **k)


def start():
    g.DATA_FILE.write_text("{}")
    at(THU, 17)
    quiet(g.save_today, [f"{k}={s}/{b}" for k, (s, b) in THURSDAY.items()], "17:00")
    at(FRI, 12)


def both(prices, second=None):
    sites.clear()
    sites.update({g.SAGHAH_URL: prices, g.FETCH_URL: second or prices})


def saved(day):
    return json.loads(g.DATA_FILE.read_text()).get(day)


# 1. Friday: the websites' price is saved, marked as an estimate, with its liras.
start(); both(SITE)
assert quiet(g.fetch_today) == "approx"
f = saved(FRI)
assert f["21"] == {"sell": 74.6, "buy": 71.3} and f["_bridge"] == "friday" and "_list" not in f
assert any(k.startswith("rashadi") for k in f)
both(MOVED)                                                  # the next run brings newer numbers
assert quiet(g.fetch_today) == "approx" and saved(FRI)["21"]["sell"] == 75.0

# 2. Not saved: sites apart, a price that did not follow the world, no site, only lists wanted.
start(); both(SITE, {k: (s + 0.8, b + 0.8) for k, (s, b) in SITE.items()})
assert quiet(g.fetch_today) is None and saved(FRI) is None
start(); both(SITE); spot = 3800.0
assert quiet(g.fetch_today) is None and saved(FRI) is None
spot = 3637.0; sites.clear()
assert quiet(g.fetch_today) is None and saved(FRI) is None
both(SITE)
assert quiet(g.fetch_today, exact_only=True) is None and quiet(g.fetch_today, newer=True) is None
assert quiet(g.fetch_today, dry_run=True) == "approx" and saved(FRI) is None
sites.pop(g.FETCH_URL)                                       # one site alone is enough
assert quiet(g.fetch_today) == "approx" and saved(FRI)["21"]["sell"] == 74.6

# 3. A real list on a Friday replaces the estimate and stays.
roya = ("10:00", THURSDAY)
assert quiet(g.fetch_today) == "exact" and saved(FRI)["_list"] == "10:00" and "_bridge" not in saved(FRI)
roya = None; both(MOVED); at(FRI, 18)
assert quiet(g.fetch_today) == "exact" and saved(FRI)["21"]["sell"] == 74.8

# 4. Saturday: the usual rules. The same numbers again are not a new list.
start(); both(SITE); quiet(g.fetch_today); at(SAT, 10)
assert quiet(g.fetch_today) is None and saved(SAT) is None
both(MOVED)
assert quiet(g.fetch_today) == "approx" and saved(SAT)["_bridge"] == "10:00"

# 5. The message: always up, down or steady, on Fridays too, and no number.
def day(sell, **more):
    return {"21": {"sell": sell, "buy": sell - 3.3}, **more}


UP, DOWN, SAME = "ارتفع الذهب اليوم", "انخفض الذهب اليوم", "الذهب ثابت اليوم"
ENGLISH = {UP: "Gold is up today", DOWN: "Gold is down today", SAME: "Gold is steady today"}
cases = [   # the day before, today, 21K by the world price -> title, does it say a list is out?
    (day(77.6, _list="17:03"), day(76.5, _bridge="friday"), None, DOWN, False),   # Friday 12-11
    (day(73.2, _list="17:00"), day(74.7, _bridge="friday"), None, UP, False),     # Friday 11-27
    (day(74.8, _list="17:00"), day(74.6, _bridge="friday"), None, DOWN, False),   # Friday 12-25
    (day(74.8, _list="17:00"), day(74.8, _bridge="friday"), None, SAME, False),
    (day(74.8, _list="17:00"), day(74.9, _list="10:00"), None, UP, True),         # a list on a Friday
    (day(74.6, _bridge="friday"), day(74.6, _list="10:00"), None, SAME, True),    # Saturday 12-26
    (day(74.6, _bridge="friday"), day(74.8, _list="10:00"), None, UP, True),
    (day(74.8, _list="17:00"), day(74.8, _list="10:00"), None, SAME, True),
    (day(74.8, _list="17:00"), day(74.7, _list="10:00"), None, DOWN, True),
    (day(74.8, _list="17:00"), day(74.9, _bridge="10:00"), None, UP, True),
    (day(74.8, _list="17:00"), day(74.7, _list="10:00"), 80.0, DOWN, True),       # its own price wins
    (day(74.8, _list="17:00"), None, 75.4, UP, False),                            # no price of its own
    (day(74.8, _list="17:00"), None, 75.0, SAME, False),
    (day(74.8, _list="17:00"), None, 74.2, DOWN, False),
]
for before, now, world, title, new_list in cases:
    (ar_t, ar_b), (en_t, en_b) = n.build_messages(
        {THU: before, **({FRI: now} if now else {})}, FRI, world).values()
    assert title in ar_t and en_t.startswith(f"Sabika Jordan · {ENGLISH[title]}"), (title, ar_t, en_t)
    assert ("صدرت" in ar_b) == ("are out" in en_b) == new_list and "افتح التطبيق" in ar_b, (ar_b, en_b)
    assert not re.search(r"\d|نقاب|syndicate|تقديري|estimate", " ".join((ar_t, ar_b, en_t, en_b)))
assert n.build_messages({THU: day(74.8, _list="17:00")}, FRI) is None      # nothing known: no guess
assert n.build_messages({FRI: day(74.6, _bridge="friday")}, FRI) is None

# 6. Once a day, also by a retry that GitHub starts hours late, but not at night.
sent = []
n.send = lambda messages, key: sent.append(messages)
os.environ.update(GITHUB_EVENT_NAME="schedule", FCM_SERVICE_ACCOUNT="x")
sys.argv = ["notify_daily.py"]
n.load_all = lambda: {THU: day(74.8, _list="17:00")}
n.get_spot_usd_per_ounce = lambda: None
at(FRI, 12); quiet(n.main)
assert not sent and not n.SENT_FILE.exists()                 # nothing known at noon: 17:30 tries again
n.get_spot_usd_per_ounce = lambda: 3700.0                    # the world price alone: 21K about 76.0
for hour, want in ((0, 0), (22, 0), (18, 1), (19, 1)):
    at(FRI, hour); quiet(n.main)
    assert len(sent) == want, (hour, sent)
assert UP in sent[0]["ar"][0]
print("fridays ok")
