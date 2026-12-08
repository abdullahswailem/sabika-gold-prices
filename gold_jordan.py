#!/usr/bin/env python3
"""
Gold price in Jordan (JOD per gram).

Shops in Jordan use the official daily price list from the jewellers'
syndicate (نقابة أصحاب محلات تجارة وصياغة الحلي والمجوهرات). The syndicate
has no API, so you enter that day's list once and the script keeps it
for the rest of the day. It also shows the live spot price so you can
see how far the market has moved since the list came out.

Usage:
    # Save today's syndicate list (sell/buy). Enter only the karats you have.
    python gold_jordan.py --set 21=74.8/71.5 24=86 18=66.5

    # Liras are worked out from the gram prices automatically. To override a
    # coin with the shop's price per piece, use its name instead of a karat:
    #   rashadi24 rashadi21 rashadi18 english24 english21 english18 swiss local
    python gold_jordan.py --set swiss=SELL/BUY local=SELL/BUY

    # Show today's list (the saved one) next to the live spot price
    python gold_jordan.py

    # Cost of a piece: 8.5 g of 21K with 3 JOD/g workmanship
    python gold_jordan.py --weight 8.5 --karat 21 --workmanship 3

    # Read today's syndicate list from a website that republishes it and save
    # it. Refuses the list if it is not dated today or does not look right
    # next to the live price. Exit code 0 = saved, 2 = not saved.
    python gold_jordan.py --fetch
    python gold_jordan.py --fetch --dry-run     # show, don't save

Live price source: gold-api.com (no key needed). If it fails, the script
tries goldapi.io when an env var GOLDAPI_KEY is set.
"""

import argparse
import json
import os
import sys
import time
import urllib.request
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    JORDAN_TZ = ZoneInfo("Asia/Amman")
except Exception:                     # no tz database: Jordan is UTC+3
    JORDAN_TZ = timezone(timedelta(hours=3))


def jordan_now():
    """Time in Jordan, also when the script runs on a server in another zone."""
    return datetime.now(JORDAN_TZ)


def jordan_today():
    return jordan_now().date()

USD_TO_JOD = 0.709          # JOD is pegged to the US dollar
GRAMS_PER_OUNCE = 31.1034768
KARATS = [24, 22, 21, 18, 14]

# Coins and ounces: name -> (label, gold weight in grams, karat,
#                            sell margin, buy margin).
# Coins are not on the syndicate's list. Shops price them from the live world
# price of that karat, a little over it when they sell and under it when they
# buy back. Worked out from a shop's list on 2026-12-08 (world 21K 75.33/g):
# Rashadi 7 g 533 sell / 522 buy, English 8 g 609, local ounce 2725, Swiss
# ounce 2780. A price entered with --set wins; with no live price, weight x
# the syndicate gram price is used. Same table as lib/models/coin.dart.
LIRA_SELL, LIRA_BUY = 0.0107, -0.010
COINS = {
    "rashadi24": ("Rashadi lira 24K  ليرة رشادي",      7.0, 24, LIRA_SELL, LIRA_BUY),
    "rashadi21": ("Rashadi lira 21K  ليرة رشادي",      7.0, 21, LIRA_SELL, LIRA_BUY),
    "rashadi18": ("Rashadi lira 18K  ليرة رشادي",      7.0, 18, LIRA_SELL, LIRA_BUY),
    "english24": ("English lira 24K  ليرة انجليزي",    8.0, 24, LIRA_SELL, LIRA_BUY),
    "english21": ("English lira 21K  ليرة انجليزي",    8.0, 21, LIRA_SELL, LIRA_BUY),
    "english18": ("English lira 18K  ليرة انجليزي",    8.0, 18, LIRA_SELL, LIRA_BUY),
    "swiss":     ("Swiss ounce 24K   أونصة سويسري",    GRAMS_PER_OUNCE, 24, 0.0383, LIRA_BUY),
    "local":     ("Local ounce 24K   أونصة محلي",      GRAMS_PER_OUNCE, 24, 0.0178, LIRA_BUY),
}
DATA_FILE = Path(__file__).with_name("gold_daily_prices.json")


# ---------- live spot price ----------

def _get_json(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": "gold-jordan/1.1", **(headers or {})})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode())


def get_spot_usd_per_ounce():
    try:
        return float(_get_json("https://api.gold-api.com/price/XAU")["price"])
    except Exception:
        pass
    key = os.environ.get("GOLDAPI_KEY")
    if key:
        try:
            data = _get_json("https://www.goldapi.io/api/XAU/USD", {"x-access-token": key})
            return float(data["price"])
        except Exception:
            pass
    return None


def spot_jod_per_gram(karat, ounce_usd):
    return ounce_usd * USD_TO_JOD / GRAMS_PER_OUNCE * karat / 24


# ---------- saved daily syndicate list ----------

def load_all():
    if DATA_FILE.exists():
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    return {}


def save_today(entries):
    """entries like ['21=74.8/71.5', '24=86']"""
    all_days = load_all()
    today = all_days.get(str(jordan_today()), {})
    for e in entries:
        try:
            k, prices = e.split("=")
            k = k.strip().lower()
            if k not in COINS:
                k = str(int(k.upper().rstrip("K")))
            sell, _, buy = prices.partition("/")
            today[k] = {"sell": float(sell), "buy": float(buy) if buy else None}
        except ValueError:
            sys.exit(f"Can't read '{e}'. Use the form 21=74.8/71.5, 24=86 or swiss=2700/2580 "
                     f"(coins: {', '.join(COINS)})")
    today["_saved_at"] = jordan_now().strftime("%H:%M")
    all_days[str(jordan_today())] = today
    DATA_FILE.write_text(json.dumps(all_days, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved today's list ({jordan_today()}).")


# ---------- fetch the list from a website ----------

# Sites that republish the syndicate list with its update date, best first.
# saghah.com copies the syndicate list exactly. gold-price-daily.com moves
# its numbers with the market during the day (on 2026-12-08 at 17:30 it had
# 21K at 77.4 when the syndicate's 17:00 list said 77.3), so it is only a
# backup. Check that a site allows this use before publishing its numbers.
SAGHAH_URL = "https://saghah.com/prices"
FETCH_URL = "https://gold-price-daily.com/gold-jo/"

# Levantine month names used on Jordanian sites.
AR_MONTHS = {
    "كانون الثاني": 1, "شباط": 2, "آذار": 3, "اذار": 3, "نيسان": 4, "أيار": 5,
    "ايار": 5, "حزيران": 6, "تموز": 7, "آب": 8, "اب": 8, "أيلول": 9, "ايلول": 9,
    "تشرين الأول": 10, "تشرين الاول": 10, "تشرين الثاني": 11,
    "كانون الأول": 12, "كانون الاول": 12,
}

# The syndicate's 24K sell price is normally a few % above the world price.
# Outside this band the list is probably old or misread, so it is refused.
PREMIUM_MIN, PREMIUM_MAX = -1.0, 8.0


def _get_text(url, tries=3):
    # The site sometimes times out (it did at 17:30 on 2026-12-07 and the
    # afternoon list was only saved at 23:54), so try a few times.
    req = urllib.request.Request(url, headers={"User-Agent": "gold-jordan/1.2 (daily price check)"})
    for n in range(1, tries + 1):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception as e:
            if n == tries:
                raise
            print(f"Download try {n} failed ({e}); trying again in {15 * n} s")
            time.sleep(15 * n)


def _page_date(text):
    m = re.search(r"آخر تحديث\s*:\s*(\d{1,2})\s+([^\d|]+?)\s+(\d{4})", text)
    if m:
        month = AR_MONTHS.get(m.group(2).strip())
        if month:
            return date(int(m.group(3)), month, int(m.group(1)))
    return None


def parse_saghah_page(page):
    """Returns (date or None, {karat: (sell, buy)}) from saghah.com/prices.
    Reads the lines 'سعر عيار 21 في الأردن' -> 'شراء 74.00 د.أ، بيع 77.30 د.أ'
    (its liras are weight x gram, so they are not used)."""
    page_date = _page_date(page)
    prices = {}
    for k, buy, sell in re.findall(
            r'سعر عيار (\d{2}) في الأردن\\?"\s*,\s*\\?"description\\?"\s*:\s*'
            r'\\?"شراء ([\d.]+) د\.أ، بيع ([\d.]+) د\.أ', page):
        prices.setdefault(int(k), (float(sell), float(buy)))
    return page_date, prices


def parse_list_page(page):
    """Returns (date or None, {karat: (sell, buy)}) from the page HTML."""
    text = re.sub(r"<[^>]+>", " ", page)
    text = re.sub(r"\s+", " ", text)

    page_date = _page_date(text)

    # Only the shop table ("prices at jewellers' shops"). The page also has a
    # market table (JOD / USD columns) that must not be read as sell / buy.
    start = text.find("بمحلات الصاغة بدون مصنعية")
    if start < 0:
        return page_date, {}
    end = text.find("اسعار الليرة", start)
    table = text[start:end if end > 0 else start + 2000]

    prices = {}
    for k, sell, buy in re.findall(
            r"غرام ذهب عيار (\d{2})\s+([\d.]+)\s+([\d.]+)", table):
        prices.setdefault(int(k), (float(sell), float(buy)))
    return page_date, prices


def check_list(page_date, prices, spot_ounce):
    """Returns a list of problems; empty means the list looks right."""
    problems = []
    # The syndicate publishes about 10:00. Before 09:00 the page already
    # carries today's date but still shows yesterday's numbers (seen on
    # 2026-12-07 when GitHub ran a late run after midnight), so refuse it.
    if jordan_now().hour < 9:
        problems.append(f"too early ({jordan_now():%H:%M}): today's list "
                        "comes out about 10:00")
    if page_date != jordan_today():
        problems.append(f"page is dated {page_date}, not today ({jordan_today()})")
    for k in (24, 21, 18):
        if k not in prices:
            problems.append(f"{k}K is missing")
    for k, (sell, buy) in prices.items():
        if not buy < sell:
            problems.append(f"{k}K buy {buy} is not below sell {sell}")
        if not 10 < sell < 1000:
            problems.append(f"{k}K sell {sell} is out of range")
    if 24 in prices and 21 in prices:
        ratio = prices[21][0] / prices[24][0]
        if abs(ratio - 21 / 24) > 0.04:
            problems.append(f"21K/24K ratio {ratio:.3f} is far from 0.875")
    if 24 in prices and spot_ounce:
        prem = prices[24][0] / spot_jod_per_gram(24, spot_ounce) * 100 - 100
        if not PREMIUM_MIN <= prem <= PREMIUM_MAX:
            problems.append(f"24K is {prem:+.1f}% vs the live price "
                            f"(expected {PREMIUM_MIN:+.0f}% to {PREMIUM_MAX:+.0f}%)")
    return problems


def _read_source(url, parse, spot):
    """Returns the prices from one site, or None if missing or wrong."""
    try:
        page = _get_text(url)
    except Exception as e:
        print(f"Could not download {url}: {e}")
        return None
    page_date, prices = parse(page)
    print(f"Read from {url} (dated {page_date}):")
    for k in sorted(prices, reverse=True):
        print(f"  {k}K  sell {prices[k][0]:.2f}  buy {prices[k][1]:.2f}")
    problems = check_list(page_date, prices, spot)
    if problems:
        print("NOT used:")
        for pr in problems:
            print(f"  - {pr}")
        return None
    return prices


def fetch_today(dry_run=False):
    """Fetch, check and save today's list. Returns True when saved."""
    spot = get_spot_usd_per_ounce()
    prices = None
    for url, parse in ((SAGHAH_URL, parse_saghah_page),
                       (FETCH_URL, parse_list_page)):
        prices = _read_source(url, parse, spot)
        if prices:
            break
    if not prices:
        print("NOT saved.")
        return False
    if dry_run:
        print("Looks right (dry run, not saved).")
        return True
    save_today([f"{k}={s}/{b}" for k, (s, b) in prices.items() if k in (24, 21, 18)])
    return True


def coin_from_spot(name, ounce_usd):
    """A coin at the live world price plus the shop's margins."""
    _, grams, karat, sell_m, buy_m = COINS[name]
    world = spot_jod_per_gram(karat, ounce_usd) * grams
    return {"sell": world * (1 + sell_m), "buy": world * (1 + buy_m),
            "derived": True}


def todays_list(ounce_usd=None):
    """Returns {karat: {'sell':..,'buy':..,'derived':bool}} or None.
    With the live price, coins follow it (see COINS)."""
    day = load_all().get(str(jordan_today()))
    if not day:
        return None
    entered = {int(k): v for k, v in day.items() if k.isdigit()}
    if not entered:
        return None
    # Karats you didn't enter are worked out from the nearest one you did, by purity.
    ref = 21 if 21 in entered else max(entered)
    result = {}
    for k in KARATS:
        if k in entered:
            result[k] = {**entered[k], "derived": False}
        else:
            r = entered[ref]
            result[k] = {
                "sell": r["sell"] * k / ref,
                "buy": r["buy"] * k / ref if r["buy"] else None,
                "derived": True,
            }
    # Coins: the price you entered, else the live world price with the shop's
    # margins, else weight x that karat's price per gram.
    for name, (_, grams, karat, _, _) in COINS.items():
        if name in day:
            result[name] = {**day[name], "derived": False}
        elif ounce_usd:
            result[name] = coin_from_spot(name, ounce_usd)
        else:
            g = result[karat]
            result[name] = {
                "sell": g["sell"] * grams,
                "buy": g["buy"] * grams if g["buy"] else None,
                "derived": True,
            }
    result["_saved_at"] = day.get("_saved_at", "?")
    return result


# ---------- output ----------

def show_prices():
    ounce = get_spot_usd_per_ounce()
    official = todays_list(ounce)

    print(f"\nGold in Jordan — {jordan_now():%Y-%m-%d %H:%M}")
    if official:
        print(f"Syndicate list saved at {official['_saved_at']} (* = worked out: karats "
              "from the gram prices, coins from the live price)")
    else:
        print("No syndicate list saved for today. Add it with:  --set 21=SELL/BUY 24=SELL ...")
    if ounce:
        print(f"Live spot: ${ounce:,.2f}/oz")
    else:
        print("Live spot: unavailable (no internet or the API is down)")

    print(f"\n{'Karat':<6}{'Sell':>9}{'Buy':>9}{'Spot':>9}")
    print("-" * 33)
    for k in KARATS:
        sell = buy = "-"
        spot = f"{spot_jod_per_gram(k, ounce):.2f}" if ounce else "-"
        if official:
            o = official[k]
            sell = f"{o['sell']:.2f}" + ("*" if o["derived"] else "")
            buy = f"{o['buy']:.2f}" if o["buy"] else "-"
        print(f"{str(k) + 'K':<6}{sell:>9}{buy:>9}{spot:>9}")

    print(f"\n{'Coins (JOD per piece)':<36}{'Sell':>10}{'Buy':>10}{'Spot':>10}")
    print("-" * 66)
    for name, (label, grams, karat, _, _) in COINS.items():
        sell = buy = "-"
        spot = f"{spot_jod_per_gram(karat, ounce) * grams:.2f}" if ounce else "-"
        if official:
            o = official[name]
            star = "*" if o["derived"] else ""
            sell = f"{o['sell']:.2f}" + star
            buy = (f"{o['buy']:.2f}" + star) if o["buy"] else "-"
        print(f"{label:<36}{sell:>10}{buy:>10}{spot:>10}")

    if official and ounce:
        prem = official[24]["sell"] / spot_jod_per_gram(24, ounce) * 100 - 100
        print(f"\n24K syndicate sell price is {prem:+.1f}% vs live spot right now.")
    print("Prices exclude workmanship (المصنعية).")


def piece_cost(weight, karat, workmanship):
    official = todays_list()
    if official and karat in official:
        per_gram = official[karat]["sell"]
        src = "today's syndicate sell price"
    else:
        ounce = get_spot_usd_per_ounce()
        if not ounce:
            sys.exit("No saved list for today and no live price. Add the list with --set.")
        per_gram = spot_jod_per_gram(karat, ounce)
        src = "live spot (no syndicate list saved)"
    gold = per_gram * weight
    work = workmanship * weight
    print(f"\n{weight} g of {karat}K at {per_gram:.2f} JOD/g ({src})")
    print(f"  Gold:         {gold:8.2f} JOD")
    print(f"  Workmanship:  {work:8.2f} JOD  ({workmanship} JOD/g)")
    print(f"  Total:        {gold + work:8.2f} JOD")


def _today_list():
    entry = dict(load_all().get(str(jordan_today()), {}))
    entry.pop("_saved_at", None)
    return entry


def fetch_until(minutes):
    """Fetch, and keep trying every 2 minutes for up to `minutes` while the
    list is not saved yet or, in the afternoon, is still the morning list
    (the afternoon list comes out about 17:00 but can be a little late).
    Returns True when a list for today was saved."""
    deadline = time.time() + minutes * 60
    before = _today_list()
    want_change = bool(before) and jordan_now().hour >= 17
    while True:
        ok = fetch_today()
        if ok and not (want_change and _today_list() == before):
            return True
        if time.time() >= deadline:
            if ok:
                print("The afternoon list is the same as the morning one.")
            return ok
        print("Not new yet; trying again in 2 minutes.")
        time.sleep(120)


def main():
    p = argparse.ArgumentParser(description="Gold price in Jordan (JOD/gram)")
    p.add_argument("--set", nargs="+", metavar="KARAT=SELL/BUY",
                   help="save today's syndicate prices, e.g. 21=74.8/71.5 24=86")
    p.add_argument("--weight", type=float, help="weight of a piece in grams")
    p.add_argument("--karat", type=int, default=21, help="karat of the piece (default 21)")
    p.add_argument("--workmanship", type=float, default=0, help="workmanship in JOD per gram")
    p.add_argument("--fetch", action="store_true",
                   help="read today's syndicate list from the web, check it and save it")
    p.add_argument("--dry-run", action="store_true", help="with --fetch: show, don't save")
    p.add_argument("--wait", type=int, default=0, metavar="MINUTES",
                   help="with --fetch: keep trying for up to MINUTES until "
                        "a new list is saved")
    args = p.parse_args()

    if args.fetch:
        if args.wait and not args.dry_run:
            ok = fetch_until(args.wait)
        else:
            ok = fetch_today(dry_run=args.dry_run)
        if not ok or args.dry_run:
            sys.exit(0 if ok else 2)
    if args.set:
        save_today(args.set)
    if args.weight:
        piece_cost(args.weight, args.karat, args.workmanship)
    else:
        show_prices()


if __name__ == "__main__":
    main()
