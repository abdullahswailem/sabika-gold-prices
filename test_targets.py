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

# No price in a message, no name of a price source, both languages there.
for text in [*n.TITLE.values(), *(b.format(k="") for b in n.BODY.values())]:
    assert not any(c.isdigit() for c in text), text
assert {lang for lang, _ in n.BODY} == set(n.TITLE) == {"ar", "en"}
print("texts ok")


# A whole day, with a pretend Firebase.
def run(files, hour, key="{}"):
    state, sent = Path(tempfile.mkdtemp()) / "s.json", []
    n.STATE_FILE, n.CACHE_SECONDS = state, 0
    n.send = lambda hits, _: sent.append(hits)
    n.jordan_now = lambda: datetime(2026, 12, 23, hour)
    n.jordan_today = lambda: datetime(2026, 12, 23).date()
    n.os.environ["FCM_SERVICE_ACCOUNT"] = key
    sys.argv = ["notify_targets.py"]
    codes = []
    for f in files:
        n.load_all = lambda f=f: f
        codes.append(n.main())
    return sent, json.loads(state.read_text())["list"] if state.exists() else None, codes


y = {"2026-12-22": {"_list": "17:01", **day(74.9, 71.6)}}
t10 = {**y, "2026-12-23": {"_list": "10:00", **day(73.8, 70.5)}}
t17 = {**y, "2026-12-23": {"_list": "17:00", **day(73.4, 70.1)}}
sent, state, codes = run([y, y, t10, t10, t17], 12)
assert sent == [[(21, "le", 740), (21, "le", 745)], [(21, "le", 735)]], sent
assert state == "2026-12-23 17:00" and codes == [0] * 5
# At night nothing is sent and nothing is forgotten.
assert run([y, t10], 2)[0::2] == ([], [0, 0]) and run([y, t10], 2)[1] == "2026-12-22 17:01"
# Without the key it fails loudly and does not forget.
sent, state, codes = run([y, t10], 12, key="")
assert (sent, state, codes) == ([], "2026-12-22 17:01", [0, 1])
print("a day of lists ok")
