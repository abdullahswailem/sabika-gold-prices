#!/usr/bin/env python3
"""Price alerts for the Sabika Jordan app.

In the app people pick a price ("tell me when a gram of 21K falls to 70.00").
Their phone then follows one Firebase topic for that price and language, so
nobody has to be known or stored:

  al_21_le_700_ar   21K, price the customer pays is 70.0 or less, Arabic
  al_24_ge_850_en   24K, price a shop pays is 85.0 or more, English

After each new exact list this looks at which half dinars the price crossed
since the last list it looked at (alerts_state.json) and sends one message to
each of their topics. Website estimates (`_bridge`) are never used, and the
messages hold no price (the app shows it).

  python3 notify_targets.py --dry-run   # show the topics; send and save nothing
  python3 notify_targets.py             # send (needs FCM_SERVICE_ACCOUNT)

Topic names must stay the same as PriceAlert.topic() in the app.
"""
import argparse
import json
import os
import sys
import time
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

TITLE = {"ar": "سبيكة الأردن · وصل السعر الذي تنتظره 🔔", "en": "Sabika Jordan · Your price is here 🔔"}
BODY = {
    ("ar", "le"): "نزل غرام عيار {k} إلى السعر الذي اخترته أو أقل. افتح التطبيق لترى الأسعار.",
    ("ar", "ge"): "ارتفع ما يدفعه المحل لغرام عيار {k} إلى السعر الذي اخترته أو أكثر. افتح التطبيق لترى الأسعار.",
    ("en", "le"): "A gram of {k}K is now at the price you picked, or below it. Open the app to see it.",
    ("en", "ge"): "A shop now pays the price you picked for a gram of {k}K, or more. Open the app to see it.",
}


def latest_exact(all_days):
    """The newest day's exact list as {"list": "2026-12-23 17:00", "24": {...}}."""
    days = [d for d, v in all_days.items() if v.get("_list")]
    if not days:
        return None
    day = all_days[max(days)]
    out = {"list": f"{max(days)} {day['_list']}"}
    for k in KARATS:
        q = day.get(str(k))
        if isinstance(q, dict) and q.get("sell") and q.get("buy"):
            out[str(k)] = {"sell": q["sell"], "buy": q["buy"]}
    return out


def crossed(old, new):
    """[(karat, "le"/"ge", tenths)] of every half dinar the prices reached
    between two lists. Whole numbers only: 73.4 is 7340 hundredths."""
    out = []
    for k in KARATS:
        o, n = old.get(str(k)), new.get(str(k))
        if not o or not n:
            continue
        before, after = round(o["sell"] * 100), round(n["sell"] * 100)
        # Falling: after <= target < before.
        out += [(k, "le", t // 10) for t in range(-(-after // STEP) * STEP, before, STEP)]
        before, after = round(o["buy"] * 100), round(n["buy"] * 100)
        # Rising: before < target <= after.
        out += [(k, "ge", t // 10) for t in range((before // STEP + 1) * STEP, after + 1, STEP)]
    return out


def send(hits, service_account_json):
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account

    info = json.loads(service_account_json)
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/firebase.messaging"])
    session = AuthorizedSession(creds)
    url = f"https://fcm.googleapis.com/v1/projects/{info['project_id']}/messages:send"
    for karat, side, tenths in hits:
        # Somebody waiting for 70.0 and 69.5 gets one message, not two.
        same = f"al_{karat}_{side}"
        for lang in ("ar", "en"):
            payload = {"message": {
                "topic": f"{same}_{tenths}_{lang}",
                "notification": {"title": TITLE[lang], "body": BODY[lang, side].format(k=karat)},
                "android": {"priority": "high", "notification": {"channel_id": "daily_prices", "tag": same}},
                "apns": {"headers": {"apns-collapse-id": same}, "payload": {"aps": {"sound": "default"}}},
            }}
            for wait in (5, 20, None):
                r = session.post(url, json=payload, timeout=30)
                if r.status_code < 500 and r.status_code != 429:
                    break
                if wait:
                    time.sleep(wait)
            print(f"{payload['message']['topic']}: {r.status_code}")
            r.raise_for_status()


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()

    new = latest_exact(load_all())
    if not new:
        print("No exact list yet.")
        return 0
    old = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else None
    if old == new:
        print(f"Already looked at {new['list']}.")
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
        # An old list is no news (GitHub was down for days).
        if not new["list"].startswith(jordan_today().isoformat()):
            print("Not today's list: nothing sent.")
        else:
            key = os.environ.get("FCM_SERVICE_ACCOUNT", "").strip()
            if not key:
                print("::error::FCM_SERVICE_ACCOUNT is not set; nothing sent.")
                return 1
            time.sleep(CACHE_SECONDS)
            send(hits, key)
    STATE_FILE.write_text(json.dumps(new, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
