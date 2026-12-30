"""Price alerts: which prices a new list reaches. Run: python3 test_targets.py"""
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import notify_targets as n


def day(sell, buy):
    return {"21": {"sell": sell, "buy": buy}}


def reached(old, new):
    return n.crossed(day(*old), day(*new))


# Falling: every half dinar from the new price up to, not including, the old one.
assert reached((73.4, 70.1), (72.0, 68.7)) == [(21, "le", 720), (21, "le", 725), (21, "le", 730)]
assert reached((73.4, 70.1), (73.1, 69.8)) == []
assert reached((73.5, 70.2), (73.4, 70.1)) == []          # 73.5 was already reached
assert reached((73.6, 70.3), (73.5, 70.2)) == [(21, "le", 735)]  # exactly there counts
# Rising: what a shop pays, up to and including the new price.
assert reached((73.4, 70.1), (74.4, 71.1)) == [(21, "ge", 705), (21, "ge", 710)]
assert reached((73.4, 70.0), (73.8, 70.4)) == []          # 70.0 was already reached
assert reached((73.4, 69.9), (73.5, 70.0)) == [(21, "ge", 700)]
assert reached((73.4, 70.1), (73.4, 70.1)) == []
assert n.crossed({}, day(73, 70)) == []                   # a karat that was missing

# Every pair of prices against the plain definition.
for a in range(690, 760, 3):
    for b in range(690, 760, 3):
        got = {t for _, side, t in reached((a / 10, 60), (b / 10, 60)) if side == "le"}
        assert got == {t for t in range(600, 900, 5) if b <= t < a}, (a, b)
        got = {t for _, side, t in reached((90, a / 10), (90, b / 10)) if side == "ge"}
        assert got == {t for t in range(600, 900, 5) if a < t <= b}, (a, b)
print("crossings ok")

# Only exact lists count; the newest day wins.
days = {"2026-12-22": {"_list": "17:01", **day(74.9, 71.6)}, "2026-12-23": {"_bridge": True, **day(70, 66)}}
assert n.latest_exact(days)["list"] == "2026-12-22 17:01"
assert n.latest_exact({"2026-12-23": day(70, 66)}) is None

# No price in the words of a message, no name of a price source, both languages there.
for text in [*n.TITLE.values(), *(b.format(k="") for b in n.BODY.values())]:
    assert not any(c.isdigit() for c in text), text
assert {lang for lang, _ in n.BODY} == set(n.TITLE) == {"ar", "en"}
# The data beside the words is for the app: which alert, which price, when.
m = n.message(21, "le", 720, "ar", {"list": "2026-12-23 10:00", **day(71.8, 68.5)})["message"]
assert m["topic"] == "al_21_le_720_ar"
assert m["data"] == {"alert": "al_21_le_720", "price": "71.80", "list": "2026-12-23 10:00"}
assert n.message(21, "ge", 685, "en", {"list": "x", **day(71.8, 68.5)})["message"]["data"]["price"] == "68.50"
print("texts ok")


# Whole days, with a pretend Firebase.
def run(files, hour=12, key="{}", today=23):
    """Each of [files] is the price file at one run; a pair also gives its day and hour."""
    state, sent = Path(tempfile.mkdtemp()) / "s.json", []
    n.STATE_FILE, n.CACHE_SECONDS = state, 0
    n.send = lambda messages, _: sent.append(sorted({m["message"]["data"]["alert"] for m in messages}))
    n.os.environ["FCM_SERVICE_ACCOUNT"] = key
    sys.argv = ["notify_targets.py"]
    codes = []
    for f in files:
        f, d, h = f if isinstance(f, tuple) else (f, today, hour)
        n.jordan_now = lambda d=d, h=h: datetime(2026, 12, d, h)
        n.jordan_today = lambda d=d: datetime(2026, 12, d).date()
        n.load_all = lambda f=f: f
        codes.append(n.main())
    return sent, json.loads(state.read_text())["list"] if state.exists() else None, codes


y = {"2026-12-22": {"_list": "17:01", **day(74.9, 71.6)}}
t10 = {**y, "2026-12-23": {"_list": "10:00", **day(73.8, 70.5)}}
t17 = {**y, "2026-12-23": {"_list": "17:00", **day(73.4, 70.1)}}
sent, state, codes = run([y, y, t10, t10, t17])
assert sent == [["al_21_le_740", "al_21_le_745"], ["al_21_le_735"]], sent
assert state == "2026-12-23 17:00" and codes == [0] * 5

# In the evening the day's entry is an estimate until the exact list is read. The
# newest exact list in the file is then yesterday's: that must not be looked at again.
guess = {**y, "2026-12-23": {"_bridge": "17:00", **day(73.5, 70.2)}}
sent, state, _ = run([y, t10, guess, guess, t17])
assert sent == [["al_21_le_740", "al_21_le_745"], ["al_21_le_735"]], sent
assert state == "2026-12-23 17:00"

# Picked on a Friday, from an estimate: above Thursday's list, reached on Saturday.
thu = {"2026-12-24": {"_list": "17:00", **day(73.0, 69.7)}}
fri = {**thu, "2026-12-25": {"_bridge": "friday", **day(74.2, 70.9)}}
sat = {**fri, "2026-12-26": {"_list": "10:00", **day(73.4, 70.1)}}
sent, _, _ = run([(thu, 24, 18), (fri, 25, 11), (fri, 25, 18), (sat, 26, 11), (sat, 26, 13)])
assert sent == [["al_21_ge_700", "al_21_le_735", "al_21_le_740"]], sent

# A list corrected by hand counts, the same one again does not.
fixed = {**y, "2026-12-23": {"_list": "10:00", **day(73.3, 70.0)}}
assert run([y, t10, fixed, fixed])[0] == [["al_21_le_740", "al_21_le_745"], ["al_21_le_735"]]

# At night nothing is sent and nothing is forgotten; last evening's list still
# counts in the morning, an older one does not.
sent, state, codes = run([y, (t17, 23, 23), (t17, 24, 2)])
assert (sent, state, codes) == ([], "2026-12-22 17:01", [0, 0, 0])
assert run([y, (t17, 23, 23), (t17, 24, 9)])[0] == [["al_21_le_735", "al_21_le_740", "al_21_le_745"]]
assert run([y, (t17, 26, 12)])[:2] == ([], "2026-12-23 17:00")

# Without the key it fails loudly and does not forget.
sent, state, codes = run([y, t10], key="")
assert (sent, state, codes) == ([], "2026-12-22 17:01", [0, 1])


# Firebase down: the next run sends it.
def down(*_):
    raise OSError("down")


sent, state, _ = run([y])
keep, n.send, n.load_all = n.send, down, lambda: t10
try:
    n.main()
    raise SystemExit("it hid the failure")
except OSError:
    pass
n.send = keep
assert n.main() == 0 and json.loads(n.STATE_FILE.read_text())["list"] == "2026-12-23 10:00"
assert sent == [["al_21_le_740", "al_21_le_745"]]
print("whole days ok")
