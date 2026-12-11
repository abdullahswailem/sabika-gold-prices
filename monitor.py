#!/usr/bin/env python3
"""Watch the app's prices for a week of beta testing (2026-12-12 .. 12-19).

Run by .github/workflows/monitor.yml every ~2 hours, so it keeps going when
the owner's laptop is off. Each run adds one line to MONITOR.md:

- what the app shows right now (the hosted gold_daily_prices.json, exactly
  as the app downloads it, read through gold_jordan.todays_list),
- the two shop-price websites (saghah.com, gold-price-daily.com),
- the live world price and how far the app's 24K is above it,
- problems: no list late in the day, a website far from the app, the hosted
  file not loading.

Exit 1 (GitHub emails the owner) only for problems a user would notice:
no list by 13:00 on a list day, or the app more than 1.0 JOD/g from both
websites. Small gaps are logged, not alarmed.

Never saves prices. Read only, except MONITOR.md.
"""
import json
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gold_jordan as g  # noqa: E402

RAW_URL = ("https://raw.githubusercontent.com/abdullahswailem/"
           "sabika-gold-prices/main/gold_daily_prices.json")
LOG = HERE / "MONITOR.md"
STATE = HERE / "monitor_state.json"   # world price when each list was first seen
LAST_DAY = "2026-12-19"   # beta week; change to keep monitoring
ALARM_GAP = 1.0      # JOD/g: app vs both websites
NOTE_GAP = 0.3       # JOD/g: logged with a note


def hosted_ok():
    try:
        req = urllib.request.Request(RAW_URL, headers={"User-Agent": "sabika-monitor/1.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode())
        return isinstance(data, dict) and len(data) > 0, data
    except Exception as e:
        return False, str(e)


def site(url, parse):
    try:
        d, p = parse(g._get_text(url, tries=2))
        return d, p
    except Exception:
        return None, {}


def fmt(p, k):
    return f"{p[k][0]:.1f}/{p[k][1]:.1f}" if k in p else "-"


def main():
    now = g.jordan_now()
    today = g.jordan_today()
    if str(today) > LAST_DAY:
        print(f"Monitoring week is over ({LAST_DAY}); change LAST_DAY to go on.")
        return 0
    friday = g.no_list_today()
    spot = g.get_spot_usd_per_ounce()

    ok, hosted = hosted_ok()
    problems, notes = [], []
    if not ok:
        problems.append(f"hosted file not loading ({hosted})")
    else:
        # Read the list the way the app does: the hosted copy (in a temp
        # file, so the repo's gold_daily_prices.json is never touched).
        import tempfile
        tmp = Path(tempfile.mkdtemp()) / "hosted.json"
        tmp.write_text(json.dumps(hosted, ensure_ascii=False), encoding="utf-8")
        g.DATA_FILE = tmp

    app = g.todays_list(spot) or {}
    app_p = {k: (app[k]["sell"], app[k]["buy"]) for k in (24, 21, 18) if k in app}
    shown = f"{app.get('_date', '-')} {app.get('_list') or 'web'}"

    s_date, saghah = site(g.SAGHAH_URL, g.parse_saghah_page)
    d_date, daily = site(g.FETCH_URL, g.parse_list_page)

    # Late list: list day, after 13:00, the app still shows an older day.
    if not friday and now.hour >= 13 and app.get("_date") != str(today):
        problems.append("no list for today after 13:00")
    if not friday and now.hour >= 19 and app.get("_date") == str(today) \
            and (app.get("_list") or "") < "17":
        notes.append("still the morning list after 19:00")

    # Gaps on 21K sell (the price most people ask for).
    gaps = {}
    for name, p in (("saghah", saghah), ("daily", daily)):
        if 21 in p and 21 in app_p:
            gaps[name] = round(app_p[21][0] - p[21][0], 2)
    for name, gap in gaps.items():
        if abs(gap) >= NOTE_GAP:
            notes.append(f"21K {gap:+.1f} vs {name}")
    if gaps and all(abs(x) >= ALARM_GAP for x in gaps.values()) and not friday:
        problems.append(f"app 21K far from both websites ({gaps})")

    # "Follow" = the shown list moved by the world price since the list came
    # out: what the app would show if it followed the market between lists.
    follow = "-"
    key = shown
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    if spot and app.get("_list"):
        state.setdefault(key, spot)
        STATE.write_text(json.dumps(state, indent=1))
        if 21 in app_p:
            follow = f"{app_p[21][0] * spot / state[key]:.1f}"

    prem = "-"
    if spot and 24 in app_p:
        prem = f"{app_p[24][0] / g.spot_jod_per_gram(24, spot) * 100 - 100:+.1f}%"

    if not LOG.exists():
        LOG.write_text(HEADER, encoding="utf-8")
    flag = "❌" if problems else ("⚠️" if notes else "✅")
    line = (f"| {now:%m-%d %a %H:%M} | {shown} | {fmt(app_p, 21)} | {fmt(app_p, 24)} | "
            f"{fmt(app_p, 18)} | {follow} | {fmt(saghah, 21)} | {fmt(daily, 21)} | "
            f"{spot and f'{spot:.0f}' or '-'} | {prem} | {flag} "
            f"{'; '.join(problems + notes)} |\n")
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line)
    print(line)
    return 1 if problems else 0


HEADER = """# Price monitor (beta week 2026-12-12 .. 12-19)

Written by `monitor.py` (GitHub Action `monitor.yml`, every ~2 h, laptop
not needed). One line per run, Jordan time. Prices JOD/g, sell/buy.

- **App shows** = the hosted list the app downloads (`date list-time`;
  `web` = a website's numbers, not the syndicate picture).
- **saghah / daily** = 21K on saghah.com and gold-price-daily.com.
- **Follow 21K** = the shown 21K sell moved by the world price since the
  monitor first saw that list (a test of "follow the market between lists").
- **24K vs world** = app 24K sell above the live world price (normal ~+3..5%).
- ✅ fine · ⚠️ small gap (≥0.3) or late afternoon list · ❌ alarm (GitHub
  emails the owner): no list by 13:00, or app ≥1.0 off both websites,
  or the hosted file not loading.

| Time | App shows | 21K | 24K | 18K | Follow 21K | saghah 21K | daily 21K | Ounce $ | 24K vs world | Check |
|---|---|---|---|---|---|---|---|---|---|---|
"""

if __name__ == "__main__":
    sys.exit(main())
