#!/usr/bin/env python3
"""Price alerts for the Sabika Jordan app.

In the app people pick a price ("tell me when a gram of 21K falls to 70.00").
Their phone then follows one Firebase topic for that price and language, so
nobody has to be known or stored:

  al_21_le_700_ar   21K, price the customer pays is 70.0 or less, Arabic
  al_24_ge_850_en   24K, price a shop pays is 85.0 or more, English

After each new exact list this looks which half dinars the prices crossed since
the list before and sends one message to each of their topics. An estimate
(`_bridge`) never sends anything, but it counts as "before": on a Friday people
pick their price from an estimate.

The words hold no price (the app shows it). The data next to them says which
price it was, so the app can still show it when a newer list has moved on.

  python3 notify_targets.py --dry-run   # show the topics; send and save nothing
  python3 notify_targets.py             # send (needs FCM_SERVICE_ACCOUNT)

alerts_state.json is what was looked at last; the workflow keeps it on a branch
of its own (alerts-state), out of the price runs' way.
Topic names must stay the same as PriceAlert.topic() in the app.
"""
import argparse
import json
import os
import sys
import time
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from gold_jordan import jordan_now, jordan_today, load_all  # noqa: E402

STATE_FILE = HERE / "alerts_state.json"
KARATS = (24, 21, 18)
STEP = 50  # half a dinar, in hundredths

# The app reads the price file through GitHub's cache, which can be 5 minutes
# old: the message waits, so the price is there when the app is opened.
CACHE_SECONDS = 310

# A phone that was off for longer than this does not get the message any more:
# there has been a newer list since.
KEEP_SECONDS = 12 * 3600

# Short on purpose: an iPhone cuts a title after about 25 letters.
TITLE = {"ar": "وصل السعر الذي تنتظره 🔔", "en": "Your price is here 🔔"}
BODY = {
    ("ar", "le"): "نزل غرام عيار {k} إلى السعر الذي اخترته أو أقل. افتح التطبيق لترى الأسعار.",
    ("ar", "ge"): "ارتفع ما يدفعه المحل لغرام عيار {k} إلى السعر الذي اخترته أو أكثر. افتح التطبيق لترى الأسعار.",
    ("en", "le"): "A gram of {k}K is now at the price you picked, or below it. Open the app to see it.",
    ("en", "ge"): "A shop now pays the price you picked for a gram of {k}K, or more. Open the app to see it.",
}


def _prices(day):
    return {str(k): {"sell": q["sell"], "buy": q["buy"]} for k in KARATS
            if isinstance(q := day.get(str(k)), dict) and q.get("sell") and q.get("buy")}


def latest_exact(all_days):
    """The newest day's exact list as {"list": "2026-12-23 17:00", "24": {...}}."""
    days = [d for d, v in all_days.items() if v.get("_list")]
    if not days:
        return None
    day = all_days[max(days)]
    return {"list": f"{max(days)} {day['_list']}", **_prices(day)}


def widened(state, all_days):
    """The state, with the highest and lowest prices the app has shown since."""
    days = [d for d, v in all_days.items() if _prices(v)]
    shown = _prices(all_days[max(days)]) if days else {}
    out = {"list": state["list"]}
    for k in map(str, KARATS):
        if k in state:
            q, now = state[k], shown.get(k, state[k])
            out[k] = {**q, "high": max(q["sell"], q.get("high", 0), now["sell"]),
                      "low": min(q["buy"], q.get("low", 1e9), now["buy"])}
    return out


def crossed(old, new):
    """[(karat, "le"/"ge", tenths)] of every half dinar the prices reached
    between two lists. Whole numbers only: 73.4 is 7340 hundredths."""
    out = []
    for k in KARATS:
        o, n = old.get(str(k)), new.get(str(k))
        if not o or not n:
            continue
        before, after = round(o.get("high", o["sell"]) * 100), round(n["sell"] * 100)
        # Falling: after <= target < before.
        out += [(k, "le", t // 10) for t in range(-(-after // STEP) * STEP, before, STEP)]
        before, after = round(o.get("low", o["buy"]) * 100), round(n["buy"] * 100)
        # Rising: before < target <= after.
        out += [(k, "ge", t // 10) for t in range((before // STEP + 1) * STEP, after + 1, STEP)]
    return out


def message(karat, side, tenths, lang, new):
    # Somebody waiting for 70.0 and 69.5 sees one message, not two.
    same = f"al_{karat}_{side}"
    price = new[str(karat)]["sell" if side == "le" else "buy"]
    return {"message": {
        "topic": f"{same}_{tenths}_{lang}",
        "notification": {"title": TITLE[lang], "body": BODY[lang, side].format(k=karat)},
        "data": {"alert": f"{same}_{tenths}", "price": f"{price:.2f}", "list": new["list"]},
        "android": {"priority": "high", "ttl": f"{KEEP_SECONDS}s",
                    "notification": {"channel_id": "price_alerts", "tag": same}},
        "apns": {"headers": {"apns-collapse-id": same, "apns-expiration": str(int(time.time()) + KEEP_SECONDS)},
                 "payload": {"aps": {"sound": "default"}}},
    }}


def send(messages, service_account_json):
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account

    info = json.loads(service_account_json)
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/firebase.messaging"])
    session = AuthorizedSession(creds)
    url = f"https://fcm.googleapis.com/v1/projects/{info['project_id']}/messages:send"
    for m in messages:
        for wait in (5, 20, None):
            r = session.post(url, json=m, timeout=30)
            if r.status_code < 500 and r.status_code != 429:
                break
            if wait:
                time.sleep(wait)
        print(f"{m['message']['topic']}: {r.status_code}")
        r.raise_for_status()


def save(state):
    STATE_FILE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()

    all_days = load_all()
    new = latest_exact(all_days)
    if not new:
        print("No exact list yet.")
        return 0
    old = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else None
    if old:
        same = _prices(old) == _prices(new) and old["list"] == new["list"]
        # Between two lists of a day its entry can be an estimate for a while: the
        # newest exact list in the file is then yesterday's. Never go back.
        if same or new["list"] < old["list"]:
            print(f"No list newer than {old['list']}.")
            if not a.dry_run:
                save(widened(old, all_days))
            return 0
    hits = crossed(old, new) if old else []
    print(f"{old['list'] if old else 'first run'} -> {new['list']}: {len(hits)} prices reached")
    for karat, side, tenths in hits:
        print(f"  {karat}K {'<=' if side == 'le' else '>='} {tenths / 10:.1f}")
    if a.dry_run:
        return 0
    if hits:
        # A late GitHub run must not wake anybody: the next run looks again.
        if not 8 <= jordan_now().hour < 23:
            print("Night in Jordan: left for the next run.")
            return 0
        # Last evening's list stands until 10:00; an older one is no news (GitHub
        # was down for days).
        if (jordan_today() - date.fromisoformat(new["list"][:10])).days > 1:
            print("An old list: nothing sent.")
        else:
            key = os.environ.get("FCM_SERVICE_ACCOUNT", "").strip()
            if not key:
                print("::error::FCM_SERVICE_ACCOUNT is not set; nothing sent.")
                return 1
            time.sleep(CACHE_SECONDS)
            send([message(*h, lang, new) for h in hits for lang in TITLE], key)
    save(new)
    return 0


if __name__ == "__main__":
    sys.exit(main())
