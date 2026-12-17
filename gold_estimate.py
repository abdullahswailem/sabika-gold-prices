#!/usr/bin/env python3
"""
Estimated gold prices in Jordan (JOD per gram), worked out by us.

estimate = world gold price (gold-api.com) x karat / 24 x our margin,
rounded to 0.1. Nothing is read from news or price websites.

  python3 gold_estimate.py            # show the estimate now, save nothing
  python3 gold_estimate.py --save     # save it for this slot
  python3 gold_estimate.py --selftest

--save keeps one estimate from 10:00 and one from 17:00 (Jordan time), like
shops, which hold a price for hours. The first run in a slot wins; Fridays
and before 10:00 nothing is saved. Exit code 0 = saved or already there,
2 = not saved. Same rules as lib/core/pricing.dart (estimateQuote).
"""
import argparse
import json
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

JORDAN = timezone(timedelta(hours=3))
DATA_FILE = Path(__file__).with_name("gold_estimates.json")
SPOT_URL = "https://api.gold-api.com/price/XAU"
USD_TO_JOD = 0.709
GRAMS_PER_OUNCE = 31.1034768

# karat: (sell, buy) as a share of the world price. Set 2026-12-17 by
# comparing with shop price levels on 12, 14 and 16 December 2026 (within
# 0.15 JOD). Review them if shops drift. Same as estimateMargins in Dart.
MARGINS = {24: (1.0353, 0.9912), 21: (1.0297, 0.9844), 18: (1.0627, 0.9761)}
MAX_JUMP = 0.10     # refuse a world price 10% away from the last one used


def world_price():
    req = urllib.request.Request(SPOT_URL, headers={"User-Agent": "gold-estimate/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return float(json.loads(r.read().decode())["price"])


def estimate(ounce_usd):
    """{karat: (sell, buy)} in JOD per gram."""
    g = ounce_usd * USD_TO_JOD / GRAMS_PER_OUNCE
    return {k: (round(g * k / 24 * s, 1), round(g * k / 24 * b, 1))
            for k, (s, b) in MARGINS.items()}


def day_entry(ounce_usd, hhmm):
    day = {str(k): {"sell": s, "buy": b} for k, (s, b) in estimate(ounce_usd).items()}
    return {**day, "_saved_at": hhmm, "_list": hhmm, "_ounce": round(ounce_usd, 2)}


def save(days, ounce_usd, now):
    """Adds this slot's estimate to days. Returns (saved or present, message)."""
    if now.weekday() == 4:
        return False, "Friday: the last estimate stays."
    if now.hour < 10:
        return False, "Before 10:00: the last estimate stays."
    today = now.strftime("%Y-%m-%d")
    have = days.get(today, {}).get("_list", "")
    if have and (now.hour < 17 or have >= "17:00"):
        return True, f"Already saved for this slot ({have})."
    last = next((days[d]["_ounce"] for d in sorted(days, reverse=True)
                 if days[d].get("_ounce")), None)
    if not ounce_usd > 0 or (last and abs(ounce_usd / last - 1) > MAX_JUMP):
        return False, f"World price {ounce_usd} looks wrong (last {last}); not saved."
    days[today] = day_entry(ounce_usd, now.strftime("%H:%M"))
    return True, f"Saved the estimate of {today} {now:%H:%M}."


def selftest():
    assert estimate(3678) == {24: (86.8, 83.1), 21: (75.5, 72.2), 18: (66.8, 61.4)}, estimate(3678)
    t = lambda d, h: datetime(2026, 12, d, h, 31, tzinfo=JORDAN)
    days = {}
    assert not save(days, 3700, t(17, 9))[0] and not save(days, 3700, t(18, 11))[0]
    assert save(days, 3700, t(17, 10))[0] and days["2026-12-17"]["_list"] == "10:31"
    save(days, 3800, t(17, 12)); assert days["2026-12-17"]["_ounce"] == 3700
    save(days, 3800, t(17, 17)); assert days["2026-12-17"]["_ounce"] == 3800
    save(days, 3900, t(17, 20)); assert days["2026-12-17"]["_ounce"] == 3800
    assert not save(days, 5000, t(19, 10))[0] and not save(days, 0, t(19, 10))[0]
    print("selftest ok")


def main():
    p = argparse.ArgumentParser(description="Estimated gold prices in Jordan")
    p.add_argument("--save", action="store_true")
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args()
    if a.selftest:
        return selftest()
    now = datetime.now(JORDAN)
    ounce = world_price()
    print(f"World price ${ounce:,.2f}/oz, {now:%Y-%m-%d %H:%M} Jordan time")
    for k, (s, b) in estimate(ounce).items():
        print(f"  {k}K  sell {s:.1f}  buy {b:.1f}")
    if not a.save:
        return 0
    days = json.loads(DATA_FILE.read_text(encoding="utf-8")) if DATA_FILE.exists() else {}
    before = json.dumps(days)
    ok, msg = save(days, ounce, now)
    print(msg)
    if json.dumps(days) != before:
        DATA_FILE.write_text(json.dumps(days, indent=2), encoding="utf-8")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
