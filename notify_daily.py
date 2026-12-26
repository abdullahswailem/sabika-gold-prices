#!/usr/bin/env python3
"""Daily price notification for the Sabika Jordan app.

Compares today's prices (Jordan time) with the previous saved day and
sends one push message per language through Firebase Cloud Messaging to the
topics prices_ar and prices_en (the app subscribes to one of them).
One message goes out every day at about 12:00, Fridays and holidays too, and it
always says the same: gold is up, down or steady (owner, 2026-12-26).

  python3 notify_daily.py --dry-run     # show the messages, send nothing
  python3 notify_daily.py               # send (needs FCM_SERVICE_ACCOUNT)

FCM_SERVICE_ACCOUNT holds the Firebase service-account JSON (a GitHub secret).
Sends nothing when today's message was already sent (notified.txt).
"""
import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from gold_jordan import (get_spot_usd_per_ounce, jordan_now, jordan_today,  # noqa: E402
                         load_all, spot_jod_per_gram)
SENT_FILE = HERE / "notified.txt"
TOPICS = {"ar": "prices_ar", "en": "prices_en"}
# For a day without a price of its own: the lists' 21K stands 2.97% above the
# world price (0.0-0.3 JOD off on 13 days of December 2026).
WORLD_MARGIN, WORLD_DOUBT = 1.0297, 0.35


def _sell(day, karat):
    q = day.get(str(karat))
    return float(q["sell"]) if isinstance(q, dict) and "sell" in q else None


def build_messages(all_days, today, world=None):
    """Always one of three, on Fridays too: gold is up, down or steady. The owner
    wants exactly these texts (2026-12-26): don't change them, and no neutral ones.
    No price in it (the app shows them, always matching).
    Today's 21K is compared with the day before in the file, so the message always
    says what the app shows. world: today's 21K worked out from the world price,
    for a day without a price of its own (a holiday, or the websites are down).
    None when there is nothing to compare."""
    day = all_days.get(today) or {}
    now, doubt = _sell(day, 21), 0.005
    if now is None:
        now, doubt = world, WORLD_DOUBT
    earlier = [d for d in all_days if d < today and _sell(all_days[d], 21) is not None]
    if now is None or not earlier:
        return None
    diff = now - _sell(all_days[max(earlier)], 21)

    if abs(diff) < doubt:
        ar_t, en_t = "سبيكة الأردن · الذهب ثابت اليوم", "Sabika Jordan · Gold is steady today"
    elif diff > 0:
        ar_t, en_t = "سبيكة الأردن · ارتفع الذهب اليوم 📈", "Sabika Jordan · Gold is up today 📈"
    else:
        ar_t, en_t = "سبيكة الأردن · انخفض الذهب اليوم 📉", "Sabika Jordan · Gold is down today 📉"

    if _sell(day, 21) is None or day.get("_bridge") == "friday":
        # No list comes out on a Friday or a holiday: never say that one did.
        ar_b = "افتح التطبيق لترى الأسعار."
        en_b = "Open the app to see the prices."
    else:
        ar_b = "صدرت تسعيرة الذهب الجديدة. افتح التطبيق لترى الأسعار."
        en_b = "Today's new gold prices are out. Open the app to see them."
    return {"ar": (ar_t, ar_b), "en": (en_t, en_b)}


def send(messages, service_account_json):
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession

    info = json.loads(service_account_json)
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/firebase.messaging"])
    session = AuthorizedSession(creds)
    url = f"https://fcm.googleapis.com/v1/projects/{info['project_id']}/messages:send"
    for lang, (title, body) in messages.items():
        payload = {"message": {
            "topic": TOPICS[lang],
            "notification": {"title": title, "body": body},
            "android": {"priority": "high", "notification": {"channel_id": "daily_prices"}},
            "apns": {"payload": {"aps": {"sound": "default"}}},
        }}
        r = session.post(url, json=payload, timeout=30)
        print(f"{lang}: {r.status_code} {r.text[:200]}")
        r.raise_for_status()


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()

    all_days, today = load_all(), jordan_today().isoformat()
    ounce = None if _sell(all_days.get(today) or {}, 21) else get_spot_usd_per_ounce()
    world = round(spot_jod_per_gram(21, ounce) * WORLD_MARGIN, 1) if ounce else None
    messages = build_messages(all_days, today, world)
    if not messages:
        print("No price to compare; not sending.")   # the 17:30 run tries again
        return 0
    for lang, (t, b) in messages.items():
        print(f"[{lang}] {t}\n      {b}")
    if a.dry_run:
        return 0
    if SENT_FILE.exists() and SENT_FILE.read_text().strip() == today:
        print("Already sent today.")
        return 0
    # When noon did not send, the 17:30 price run does, or else one of GitHub's own
    # runs, which start hours late (18:00-23:00): late is better than no message,
    # but not at night. A run started by hand or by the timer always sends.
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and not 11 <= jordan_now().hour < 21:
        print("Not at night; not sending.")
        return 0
    key = os.environ.get("FCM_SERVICE_ACCOUNT", "").strip()
    if not key:
        print("::warning::FCM_SERVICE_ACCOUNT is not set; nothing sent.")
        return 0
    send(messages, key)
    SENT_FILE.write_text(today + "\n")
    print("Sent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
