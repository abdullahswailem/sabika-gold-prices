#!/usr/bin/env python3
"""
Gold price in Jordan (JOD per gram).

Shops in Jordan use a daily price list published by others. It has no API,
so you enter that day's list once and the script keeps it
for the rest of the day. It also shows the live spot price so you can
see how far the market has moved since the list came out.

Usage:
    # Save today's list (sell/buy). Enter only the karats you have.
    python gold_jordan.py --set 21=74.8/71.5 24=86 18=66.5

    # Liras are worked out from the gram prices automatically. To override a
    # coin with the shop's price per piece, use its name instead of a karat:
    #   rashadi24 rashadi21 rashadi18 english24 english21 english18 swiss local
    python gold_jordan.py --set swiss=SELL/BUY local=SELL/BUY

    # Show today's list (the saved one) next to the live spot price
    python gold_jordan.py

    # Cost of a piece: 8.5 g of 21K with 3 JOD/g workmanship
    python gold_jordan.py --weight 8.5 --karat 21 --workmanship 3

    # Read today's list from a website that republishes it and save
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
# Coins are not on the daily list. Shops price them from the live world
# price of that karat, a little over it when they sell and under it when they
# buy back. Worked out from a shop's list on 2026-12-08 (world 21K 75.33/g):
# Rashadi 7 g 533 sell / 522 buy, English 8 g 609, local ounce 2725, Swiss
# ounce 2780. A price entered with --set wins; with no live price, weight x
# the list gram price is used. Same table as lib/models/coin.dart.
# Since 2026-12-14: the daily list also gives liras (seen on Roya
# News' gold page, gold-jordan.com, "matching the list"): buy = weight
# x that day's gram buy price, sell = weight x gram sell + 5 JOD. Exact on
# 2026-12-12 (21K 76.5/73.2 -> Rashadi 540.5/512.4) and 2026-12-14 (76.1/72.8
# -> Rashadi 537.7/509.6, English 613.8/582.4). So with a list, liras use
# that rule (LIRA_FEE); the live-price margins below are only for days with
# no list, and for the ounces (not on the list).
LIRA_FEE = 5.0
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
# Silver: no published Jordanian list; live world price x purity + margins
# (same as lib/core/constants.dart).
SILVER_PURITIES = [999, 925, 900, 800]
SILVER_SELL_MARGIN = 0.01
SILVER_BUY_MARGIN = -0.01
SILVER_URL = "https://api.gold-api.com/price/XAG"
# Branded 999 bars: grams, sell mark-up over world (ESTIMATES, 2026-12-11;
# same as silverBars in lib/core/constants.dart). Buy-back: SILVER_BAR_BUY_MARGIN.
SILVER_BARS = {
    "swissOunce": (GRAMS_PER_OUNCE, 0.18),
    "uaeOunce": (GRAMS_PER_OUNCE, 0.12),
    "swissKilo": (1000, 0.10),
    "uaeKilo": (1000, 0.08),
}
SILVER_BAR_BUY_MARGIN = -0.01


def silver_jod_per_gram(purity, ounce_usd):
    return ounce_usd * USD_TO_JOD / GRAMS_PER_OUNCE * purity / 1000


def silver_quote(purity, ounce_usd, grams=1):
    """(sell, buy) in JOD for `grams` of silver of `purity`."""
    world = silver_jod_per_gram(purity, ounce_usd) * grams
    return world * (1 + SILVER_SELL_MARGIN), world * (1 + SILVER_BUY_MARGIN)


def silver_bar_quote(bar_id, ounce_usd):
    """(sell, buy) in JOD for one branded 999 silver bar."""
    grams, sell_margin = SILVER_BARS[bar_id]
    world = silver_jod_per_gram(999, ounce_usd) * grams
    return world * (1 + sell_margin), world * (1 + SILVER_BAR_BUY_MARGIN)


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


# ---------- saved daily list ----------

def load_all():
    if DATA_FILE.exists():
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    return {}


def add_liras(day, skip=()):
    """Write the liras into the saved day (weight x gram, + LIRA_FEE when
    selling), so apps already installed, which only read prices from the
    file, show the list's lira prices without a new build. A lira typed
    with --set in the same call (skip) is kept."""
    for name, (_, grams, karat, _, _) in COINS.items():
        g = day.get(str(karat))
        if not name.startswith(("rashadi", "english")) or name in skip or not g:
            continue
        day[name] = {"sell": round(g["sell"] * grams + LIRA_FEE, 2),
                     "buy": round(g["buy"] * grams, 2) if g.get("buy") else None}


def save_today(entries, list_time="by hand", bridge=None):
    """entries like ['21=74.8/71.5', '24=86'].
    list_time: the daily list these are ('10:00', '17:00') when they are
    its exact numbers (read off its picture, or typed by hand), or None when
    they come from a website that only follows it (see _approx_allowed)."""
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
    set_now = {e.split("=")[0].strip().lower() for e in entries}
    add_liras(today, skip=set_now)
    today["_saved_at"] = jordan_now().strftime("%H:%M")
    if list_time == "by hand":
        list_time = "17:00" if jordan_now().hour >= 17 else "10:00"
    if list_time:
        today["_list"] = list_time
        today.pop("_bridge", None)
    else:
        today.pop("_list", None)
        if bridge:
            today["_bridge"] = bridge   # see _bridge_ok
    all_days[str(jordan_today())] = today
    DATA_FILE.write_text(json.dumps(all_days, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved today's list ({jordan_today()}).")


# ---------- fetch the list from a website ----------

# Sites that republish the daily list with its update date, best first.
# saghah.com copies the daily list exactly. gold-price-daily.com moves
# its numbers with the market during the day (on 2026-12-08 at 17:30 it had
# 21K at 77.4 when the 17:00 list said 77.3), so it is only a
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

# The list's 24K sell price is normally a few % above the world price.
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
    # The daily list comes out about 10:00. Before 09:00 the page already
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


# ---------- the list's own picture ----------

# The daily list is posted only as a picture. The
# news site Al-Wakeel republishes that same picture in an article about 10-50
# minutes after each list (10:46 and 17:10 on 2026-12-08/09). The picture
# always has the same layout: the date (2026-12-09), the time (10:00 / 05:00)
# and three rows "buy  sell  karat" for 24K, 21K and 18K. It is read with
# tesseract (OCR). The websites above only follow the list and drift 0.1-0.3
# from it, so their numbers are used only until the picture is out.
WAKEEL_RSS = "https://alwakeelnews.com/rss"
# Local-economy section: every daily-list article of the week, newest first.
WAKEEL_SECTION = "https://alwakeelnews.com/Section_69/%D8%A7%D9%82%D8%AA%D8%B5%D8%A7%D8%AF-%D9%85%D8%AD%D9%84%D9%8A"
_WAKEEL_IMG = re.compile(
    r'<img[^>]+src="(https://(?:www\.)?alwakeelnews\.com/Content/Upload/Editor/[^"]+\.(?:jpe?g|png))"',
    re.I)


def _get_bytes(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (gold-jordan daily price check)"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def _ocr(path):
    """Text of a picture, or '' if tesseract is missing or fails. Also tries
    an enlarged, inverted grey copy (light numbers on a dark table) when
    Pillow is installed."""
    import shutil, subprocess, tempfile
    if not shutil.which("tesseract"):
        print("tesseract is not installed; can't read the list picture.")
        return ""
    paths = [path]
    try:
        from PIL import Image, ImageOps
        img = Image.open(path).convert("L")
        big = img.resize((img.width * 3, img.height * 3), Image.LANCZOS)
        # The prices are light (green / pink / white) on a dark-blue table:
        # make every light pixel black and the rest white.
        bw = big.point(lambda v: 0 if v > 110 else 255)
        h = bw.height
        for pic in (bw.crop((0, int(h * 0.45), bw.width, int(h * 0.82))),
                    bw, ImageOps.invert(big),
                    # Two more looks at the table only (2026-12-23 17:00: just
                    # one pass on GitHub read all six numbers).
                    ImageOps.invert(big).crop((0, int(h * 0.45), bw.width, int(h * 0.82))),
                    img.resize((img.width * 2, img.height * 2), Image.LANCZOS)
                       .point(lambda v: 0 if v > 125 else 255)
                       .crop((0, int(img.height * 0.9), img.width * 2, int(img.height * 1.64)))):
            tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False).name
            pic.save(tmp)
            paths.append(tmp)
    except Exception as e:
        print(f"(no extra picture passes: {e})")
    texts = []
    for pth in paths:
        try:
            texts.append(subprocess.run(
                ["tesseract", pth, "stdout", "--psm", "6", "-l", "eng"],
                capture_output=True, text=True, timeout=90).stdout)
        except Exception as e:
            print(f"tesseract failed: {e}")
    return "\n=====\n".join(texts)


def parse_list_picture(text):
    """From the OCR text of one picture (several tesseract passes separated
    by '====='): (date or None, 'HH:MM' 24h or None, {karat: (sell, buy)}).
    The date and time come from any pass; the prices only when at least two
    passes read the same six numbers (so one misread digit is never saved)."""
    page_date = list_time = None
    seen = []
    for part in text.split("\n=====\n"):
        d = re.search(r"(20\d\d)\s*-\s*(\d\d)\s*-\s*(\d\d)", part)
        # The Arabic letter beside the time can stick to it ("p05:00").
        t = re.search(r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)", part)
        if d and not page_date:
            try:
                page_date = date(int(d.group(1)), int(d.group(2)), int(d.group(3)))
            except ValueError:
                pass
        if t and not list_time:
            h = int(t.group(1))
            if h < 9:          # "05:00 م" is the afternoon list
                h += 12
            list_time = f"{h:02d}:{t.group(2)}"
        # Prices are printed with 3 decimals and the list is rounded to 0.1
        # ("88.400"); a misread "88.4007" is the up arrow read as a 7, so
        # exactly 3 decimals are taken and they must end in "00".
        nums = [float(a + "." + b) for a, b in
                re.findall(r"(?<![\d.])(\d{2,3})[.,](\d00)", part)]
        if len(nums) == 6:
            seen.append(tuple(nums))
    prices = {}
    agreed = [n for n in dict.fromkeys(seen) if seen.count(n) >= 2]
    if len(agreed) == 1:
        nums = agreed[0]
        for k, (a, b) in zip((24, 21, 18), (nums[0:2], nums[2:4], nums[4:6])):
            prices[k] = (max(a, b), min(a, b))
    elif seen:
        print(f"  passes did not agree: {seen}")
    return page_date, list_time, prices


def _picture_problems(prices, near):
    """Extra checks so a misread digit is never saved."""
    problems = []
    if 24 in prices and 21 in prices and 18 in prices:
        for k, want in ((21, 0.8705), (18, 0.7703)):
            r = prices[k][0] / prices[24][0]
            if abs(r - want) > 0.01:
                problems.append(f"{k}K/24K sell ratio {r:.4f} is not about {want}")
    for k, (sell, buy) in prices.items():
        if not 1.0 <= sell - buy <= 9.0:
            problems.append(f"{k}K sell-buy gap {sell - buy:.2f} looks wrong")
        if near and k in near:
            for name, a, b in (("sell", sell, near[k][0]), ("buy", buy, near[k][1])):
                if abs(a - b) > 1.0:
                    problems.append(f"{k}K {name} {a} is far from the website's {b}")
    return problems


def _is_local_gold_title(t):
    """Al-Wakeel titles vary: "انخفاض أسعار الذهب في الأردن الخميس",
    "تعرف على أسعار الذهب محليا الخميس بعد صدور التسعيرة الثانية"..."""
    return "ذهب" in t and "عالمي" not in t and (
        "الأردن" in t or "الاردن" in t or "محلي" in t or "التسعيرة" in t)


def _wakeel_links():
    """Newest first: gold articles from the local-economy section page (it
    keeps a week of them) and the RSS feed (only ~4 hours long)."""
    import html as _html
    links = []
    try:
        page = _get_text(WAKEEL_SECTION, tries=2)
        for href, inner in re.findall(r'<a[^>]+href="(/Section_69/[^"]+)"[^>]*>(.*?)</a>', page, re.S):
            title = _html.unescape(re.sub(r"<[^>]+>", "", inner)).strip()
            if _is_local_gold_title(title):
                links.append("https://alwakeelnews.com" + href)
    except Exception as e:
        print(f"Could not download the Al-Wakeel section page: {e}")
    try:
        rss = _get_text(WAKEEL_RSS)
        for item in re.findall(r"<item>(.*?)</item>", rss, re.S):
            title = re.search(r"<title>(.*?)</title>", item, re.S)
            link = re.search(r"<link>\s*(.*?)\s*</link>", item, re.S)
            if title and link and _is_local_gold_title(_html.unescape(title.group(1))):
                links.insert(0, link.group(1).replace("<![CDATA[", "").replace("]]>", "").strip())
    except Exception as e:
        print(f"Could not download {WAKEEL_RSS}: {e}")
    return list(dict.fromkeys(links))


def read_list_picture(spot, near=None, min_time=None, newer_than=None):
    """Returns (list_time, prices) of today's newest list picture, or
    None. Only lists at or after min_time ('17:00') and after newer_than (the
    list already saved) count. On busy days there can be a third
    list, so the newest one wins."""
    links = _wakeel_links()
    if not links:
        print("Al-Wakeel: no gold article yet.")
        return None
    import tempfile
    found = []
    for link in links[:4]:
        try:
            page = _get_text(link, tries=2)
        except Exception as e:
            print(f"Could not download {link}: {e}")
            continue
        for img_url in dict.fromkeys(_WAKEEL_IMG.findall(page)):
            try:
                tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False).name
                Path(tmp).write_bytes(_get_bytes(img_url))
            except Exception as e:
                print(f"Could not download {img_url}: {e}")
                continue
            page_date, list_time, prices = parse_list_picture(_ocr(tmp))
            print(f"List picture {img_url.rsplit('/', 1)[-1]}: "
                  f"dated {page_date} {list_time}")
            for k in sorted(prices, reverse=True):
                print(f"  {k}K  sell {prices[k][0]:.2f}  buy {prices[k][1]:.2f}")
            if page_date != jordan_today() or not list_time:
                continue
            if (min_time and list_time < min_time) or \
                    (newer_than and list_time <= newer_than):
                print("  (not newer than the list wanted / saved)")
                continue
            problems = check_list(page_date, prices, spot) + _picture_problems(prices, near)
            if problems:
                print("  NOT used:")
                for pr in problems:
                    print(f"    - {pr}")
                continue
            found.append((list_time, prices))
    return max(found, key=lambda f: f[0]) if found else None


# Roya News (royanews.com) writes an article for every daily list, with
# its 24/21/18 table in text, and names its source, 7-17
# minutes after it is out (10:07, 18:09 on 2026-12-14; 10:17 on 12-15).
# Al-Wakeel's picture came at 11:11 on 12-12 and never on 12-15. So Roya is
# read first; the picture stays as the second source. Same checks for both.
ROYA_FEED = "https://royanews.com/category/economy/feed/"


def parse_roya_article(page):
    """{karat: (sell, buy)} from a Roya gold article's table, or {} when the
    page doesn't say the prices are the daily list."""
    text = re.sub(r"<[^>]+>", " ", page)
    text = re.sub(r"\s+", " ", text)
    if "النقابة" not in text:
        return {}
    prices = {}
    for k, sell, buy in re.findall(r"عيار (24|21|18) (\d{2,3}\.\d{1,2}) (\d{2,3}\.\d{1,2})", text):
        prices.setdefault(int(k), (float(sell), float(buy)))
    return prices


def _is_roya_list_title(t):
    """Roya words its titles differently every day ("سعر الذهب في الأردن",
    "تسعيرة ... للذهب"; the second one was missed on 2026-12-23). Only a first
    sieve: the article itself must hold the full table and pass the checks."""
    return "ذهب" in t and "عالمي" not in t and (
        "عيار" in t or "تسعير" in t) and (
        "الأردن" in t or "الاردن" in t or "محلي" in t or "تسعير" in t)


def read_roya(spot, near=None, min_time=None, newer_than=None):
    """Returns (list_time, prices) of today's newest list in Roya's feed, or
    None. 'الصباحية' = 10:00, 'المسائية' = 17:00, other lists = the time the
    article was posted."""
    from email.utils import parsedate_to_datetime
    try:
        feed = _get_text(ROYA_FEED, tries=2)
    except Exception as e:
        print(f"Roya: could not download the feed: {e}")
        return None
    found = []
    for item in re.findall(r"<item>(.*?)</item>", feed, re.S):
        title = re.search(r"<title>(.*?)</title>", item, re.S)
        link = re.search(r"<link>(.*?)</link>", item, re.S)
        pub = re.search(r"<pubDate>(.*?)</pubDate>", item)
        if not (title and link and pub):
            continue
        title = title.group(1)
        if not _is_roya_list_title(title):
            continue
        when = parsedate_to_datetime(pub.group(1)).astimezone(JORDAN_TZ)
        if when.date() != jordan_today():
            continue
        if "الصباحية" in title:
            list_time = "10:00"
        elif "المسائية" in title:
            list_time = "17:00"
        else:
            list_time = when.strftime("%H:%M")
        if (min_time and list_time < min_time) or (newer_than and list_time <= newer_than):
            continue
        try:
            prices = parse_roya_article(_get_text(link.group(1).strip(), tries=2))
        except Exception as e:
            print(f"Roya: could not download the article: {e}")
            continue
        print(f"Roya article {when:%H:%M} ({list_time} list):")
        for k in sorted(prices, reverse=True):
            print(f"  {k}K  sell {prices[k][0]:.2f}  buy {prices[k][1]:.2f}")
        problems = check_list(when.date(), prices, spot) + _picture_problems(prices, near)
        if problems:
            print("  NOT used:")
            for pr in problems:
                print(f"    - {pr}")
            continue
        found.append((list_time, prices))
    return max(found, key=lambda f: f[0]) if found else None


def _recent_exact_list():
    """'2026-12-10 17:03' for the newest daily list of the last
    LAST_LIST_DAYS days, or None."""
    today = jordan_today()
    for d, day in sorted(load_all().items(), reverse=True):
        if day.get("_list") and (today - date.fromisoformat(d)).days <= LAST_LIST_DAYS:
            return f"{d} {day['_list']}"
    return None


def no_list_today():
    """No list comes out on Fridays (see _friday_estimate)."""
    return jordan_today().weekday() == 4


def _approx_allowed(want_pm):
    """A website list may not replace an exact list of the same slot."""
    lt = load_all().get(str(jordan_today()), {}).get("_list")
    if not lt:
        return True
    have_pm = lt[:2].isdigit() and int(lt[:2]) >= 17
    return want_pm and not have_pm


def fetch_today(dry_run=False, exact_only=False, newer=False):
    """Fetch, check and save today's list. Returns 'exact' when the
    list's own numbers were saved (or already are), 'approx' when a
    website's were, None when nothing was.
    newer: only look for a daily list newer than the saved one (the
    13:00 / 21:00 checks for an extra list on busy days); implies exact_only."""
    spot = get_spot_usd_per_ounce()
    min_time = "17:00" if jordan_now().hour >= 17 else None
    lt = load_all().get(str(jordan_today()), {}).get("_list")
    if lt and not newer and (not min_time or lt >= min_time):
        print(f"Today's exact list ({lt}) is already saved.")
        return "exact"
    near = near_url = None
    for url, parse in ((SAGHAH_URL, parse_saghah_page),
                       (FETCH_URL, parse_list_page)):
        near = _read_source(url, parse, spot)
        if near:
            near_url = url
            break
    exact = read_roya(spot, near, min_time, lt)
    if not exact and min_time and not lt:
        # After 17:00 with no exact list saved today: today's 10:00 list
        # still counts (the 17:00 one is often the same and then not posted).
        exact = read_roya(spot, near, None, None)
    if not exact or newer:
        have = exact[0] if exact else lt
        pic = read_list_picture(spot, near, min_time, have)
        exact = max([x for x in (exact, pic) if x], key=lambda f: f[0], default=None)
    if exact:
        list_time, prices = exact
        print(f"Using the {list_time} list itself.")
        if not dry_run:
            save_today([f"{k}={s}/{b}" for k, (s, b) in prices.items()], list_time)
        return "exact"
    if exact_only or newer or not near:
        print("NOT saved.")
        return None
    if no_list_today():
        return _friday_estimate(near, near_url, spot, lt, dry_run)
    last = _recent_exact_list()
    if last and _bridge_ok(near, near_url):
        last = None   # saghah already shows the new list: use it until the picture
    if last:
        # The shops keep selling at the last daily list until the next
        # one; website numbers follow the world price and drift from it.
        print(f"Keeping the last list ({last}) until the next picture is out.")
        return None
    if not _approx_allowed(min_time is not None):
        print("Keeping the saved exact list.")
        return None
    if dry_run:
        print("Website list looks right (dry run, not saved).")
        return "approx"
    print("Saving the website's list until the list picture is out.")
    save_today([f"{k}={s}/{b}" for k, (s, b) in near.items() if k in (24, 21, 18)], None,
               bridge="17:00" if jordan_now().hour >= 17 else "10:00")
    return "approx"


# Fridays: how far the two websites may be apart (JOD per gram), and how far
# above the world price their 24K may be (it is +3.3% to +3.8% on every day seen).
FRIDAY_GAP = 0.5
FRIDAY_PREMIUM = (2.0, 5.0)


def _friday_estimate(near, near_url, spot, lt=None, dry_run=False):
    """No list comes out on Fridays, but the price websites follow the world
    price, and people go by them (owner, 2026-12-25). On the last four Fridays
    they were 0.0-0.3 from Saturday's list, while Thursday's list was 0.5-1.8 off.
    So every run on a Friday saves their newest price as an estimate (`_bridge`,
    never `_list`): the app writes "Estimate" next to it. Nothing is saved when the
    two sites disagree or have not followed the world price. A real list that does
    come out on a Friday wins."""
    if lt:
        print(f"Keeping Friday's own list ({lt}).")
        return "exact"
    if spot:
        prem = near[24][0] / spot_jod_per_gram(24, spot) * 100 - 100
        if not FRIDAY_PREMIUM[0] <= prem <= FRIDAY_PREMIUM[1]:
            print(f"Friday: 24K is {prem:+.1f}% vs the live price, not the usual distance. NOT saved.")
            return None
    if near_url != FETCH_URL:
        other = _read_source(FETCH_URL, parse_list_page, spot)
        far = [k for k in (24, 21, 18) if other and abs(near[k][0] - other[k][0]) > FRIDAY_GAP]
        if far:
            print(f"Friday: the two websites disagree on {far}. NOT saved.")
            return None
    if dry_run:
        print("Friday estimate looks right (dry run, not saved).")
        return "approx"
    print("Friday: no list comes out, saving the websites' price as an estimate.")
    save_today([f"{k}={near[k][0]}/{near[k][1]}" for k in (24, 21, 18)], None, bridge="friday")
    return "approx"


def _bridge_ok(near, url):
    """Between a list's time (10:00 / 17:00) and Al-Wakeel's picture (10-70 min
    later; 71 min on 2026-12-12) the app would show the previous list. saghah
    copies the daily list (exact on 12-08 and 12-12, 0.1 off once), so
    its dated-today numbers are shown meanwhile, but only on a list day, from
    10:00, and only when they differ from the list being shown (so it really
    has the new list). gold-price-daily follows the world price: never used."""
    if url != SAGHAH_URL or no_list_today() or not 10 <= jordan_now().hour < 17:
        return False
    # Morning only: when the 17:00 list is the same as the 10:00 one, saghah
    # just drifts with the world price, which looks like a "new" list (it
    # saved 75.5 on 2026-12-15 while the 17:00 list stayed 75.8).
    # Only the first new numbers of a slot: saghah posts the list exactly,
    # then drifts with the world price (2026-12-15: 75.8 at 10:05, 76.0 at
    # 10:30). So once the bridge saved this slot, keep it until the picture.
    slot = "17:00" if jordan_now().hour >= 17 else "10:00"
    if load_all().get(str(jordan_today()), {}).get("_bridge") == slot:
        print(f"Keeping saghah's first {slot} numbers until the picture is out.")
        return False
    shown = todays_list() or {}
    same = all(k in shown and abs(shown[k]["sell"] - near[k][0]) < 0.05
               and abs((shown[k]["buy"] or 0) - near[k][1]) < 0.05
               for k in (24, 21, 18) if k in near)
    if same:
        print("saghah still shows the current list; nothing new.")
        return False
    print("saghah shows a new list; using it until the list picture is out.")
    return True


# How old a list may be and still be shown before today's is out (covers a
# day off for the list, e.g. a holiday).
LAST_LIST_DAYS = 3


def coin_from_spot(name, ounce_usd):
    """A coin at the live world price plus the shop's margins."""
    _, grams, karat, sell_m, buy_m = COINS[name]
    world = spot_jod_per_gram(karat, ounce_usd) * grams
    return {"sell": world * (1 + sell_m), "buy": world * (1 + buy_m),
            "derived": True}


def todays_list(ounce_usd=None):
    """Returns {karat: {'sell':..,'buy':..,'derived':bool}} or None.
    With the live price, coins follow it (see COINS)."""
    all_days = load_all()
    day_key = str(jordan_today())
    day = all_days.get(day_key)
    if not day or not any(k.isdigit() for k in day):
        # Before today's list (about 10:00) the last list still stands: the
        # shops sell at yesterday's 17:00 list until the new list is out.
        earlier = [d for d in all_days
                   if d < day_key and any(k.isdigit() for k in all_days[d])
                   and (jordan_today() - date.fromisoformat(d)).days <= LAST_LIST_DAYS]
        if not earlier:
            return None
        day_key = max(earlier)
        day = all_days[day_key]
    entered = {int(k): v for k, v in day.items() if k.isdigit()}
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
    # Coins: the price you entered; liras: weight x the list's gram price
    # (+ LIRA_FEE when selling); ounces: the live world price with the shop's
    # margins, else weight x that karat's price per gram.
    for name, (_, grams, karat, _, _) in COINS.items():
        if name in day:
            result[name] = {**day[name], "derived": False}
        elif name.startswith(("rashadi", "english")):
            g = result[karat]
            result[name] = {
                "sell": g["sell"] * grams + LIRA_FEE,
                "buy": g["buy"] * grams if g["buy"] else None,
                "derived": True,
            }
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
    result["_date"] = day_key
    result["_list"] = day.get("_list")
    return result


# ---------- output ----------

def show_prices():
    ounce = get_spot_usd_per_ounce()
    official = todays_list(ounce)

    print(f"\nGold in Jordan — {jordan_now():%Y-%m-%d %H:%M}")
    if official:
        if official["_date"] != str(jordan_today()):
            print(f"Today's list is not out yet: showing the last daily list "
                  f"({official['_date']} {official['_list'] or ''}).")
        print(f"Daily list saved at {official['_saved_at']} (* = worked out: karats "
              "from the gram prices, coins from the live price)")
    else:
        print("No daily list saved for today. Add it with:  --set 21=SELL/BUY 24=SELL ...")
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
        print(f"\n24K list sell price is {prem:+.1f}% vs live spot right now.")
    print("Prices exclude workmanship (المصنعية).")


def piece_cost(weight, karat, workmanship):
    official = todays_list()
    if official and karat in official:
        per_gram = official[karat]["sell"]
        src = ("today's list sell price" if official["_date"] == str(jordan_today())
               else f"the last daily list, {official['_date']}")
    else:
        ounce = get_spot_usd_per_ounce()
        if not ounce:
            sys.exit("No saved list for today and no live price. Add the list with --set.")
        per_gram = spot_jod_per_gram(karat, ounce)
        src = "live spot (no daily list saved)"
    gold = per_gram * weight
    work = workmanship * weight
    print(f"\n{weight} g of {karat}K at {per_gram:.2f} JOD/g ({src})")
    print(f"  Gold:         {gold:8.2f} JOD")
    print(f"  Workmanship:  {work:8.2f} JOD  ({workmanship} JOD/g)")
    print(f"  Total:        {gold + work:8.2f} JOD")


def fetch_until(minutes, exact_only=False):
    """Keep trying every 2 minutes for up to `minutes` until the
    daily list itself for this slot (10:00, or 17:00 after 17:00) is saved. A website
    list may be saved meanwhile (not with exact_only). Returns what fetch_today
    last returned ('exact' / 'approx' / None)."""
    if no_list_today():
        return fetch_today(exact_only=exact_only)   # nothing to wait for
    deadline = time.time() + minutes * 60
    got = None
    while True:
        r = fetch_today(exact_only=exact_only)
        got = r or got
        if r == "exact" or time.time() >= deadline:
            return got
        print("Not the daily list itself yet; trying again in 2 minutes.")
        time.sleep(120)


def main():
    p = argparse.ArgumentParser(description="Gold price in Jordan (JOD/gram)")
    p.add_argument("--set", nargs="+", metavar="KARAT=SELL/BUY",
                   help="save today's list prices, e.g. 21=74.8/71.5 24=86")
    p.add_argument("--weight", type=float, help="weight of a piece in grams")
    p.add_argument("--karat", type=int, default=21, help="karat of the piece (default 21)")
    p.add_argument("--workmanship", type=float, default=0, help="workmanship in JOD per gram")
    p.add_argument("--fetch", action="store_true",
                   help="read today's list from the web, check it and save it")
    p.add_argument("--dry-run", action="store_true", help="with --fetch: show, don't save")
    p.add_argument("--wait", type=int, default=0, metavar="MINUTES",
                   help="with --fetch: keep trying for up to MINUTES until "
                        "the daily list itself is saved")
    p.add_argument("--newer", action="store_true",
                   help="with --fetch: only look for a daily list newer "
                        "than the saved one (an extra list on busy days)")
    p.add_argument("--exact-only", action="store_true",
                   help="with --fetch: save only the daily list itself "
                        "(read off its picture), never a website's")
    args = p.parse_args()

    if args.fetch:
        if args.wait and not args.dry_run:
            ok = fetch_until(args.wait, args.exact_only)
        else:
            ok = fetch_today(dry_run=args.dry_run, exact_only=args.exact_only,
                             newer=args.newer)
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
