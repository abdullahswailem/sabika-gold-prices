#!/usr/bin/env python3
"""Daily price notification for the Sabika Jordan app.

Compares today's syndicate list (Jordan time) with the previous saved day and
sends one push message per language through Firebase Cloud Messaging to the
topics prices_ar and prices_en (the app subscribes to one of them).

  python3 notify_daily.py --dry-run     # show the messages, send nothing
  python3 notify_daily.py               # send (needs FCM_SERVICE_ACCOUNT)

FCM_SERVICE_ACCOUNT holds the Firebase service-account JSON (a GitHub secret).
Sends nothing when today's syndicate picture is not read yet (also Fridays), or when today's message
was already sent (notified.txt).
"""
import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from gold_jordan import load_all, jordan_now, jordan_today  # noqa: E402
SENT_FILE = HERE / "notified.txt"
TOPICS = {"ar": "prices_ar", "en": "prices_en"}


def _sell(day, karat):
    q = day.get(str(karat))
    return float(q["sell"]) if isinstance(q, dict) and "sell" in q else None


def build_messages(all_days, today):
    """Only says whether gold is up, down or steady against the previous
    syndicate list: no numbers (the app shows them, always matching)."""
    day = all_days.get(today)
    if not day or _sell(day, 21) is None or not (day.get("_list") or day.get("_bridge")):
        return None, "today's syndicate picture is not read yet"
    exact = [d for d in all_days if d < today and _sell(all_days[d], 21) is not None
             and all_days[d].get("_list")]
    earlier = exact or [d for d in all_days if d < today and _sell(all_days[d], 21) is not None]
    diff = _sell(day, 21) - _sell(all_days[max(earlier)], 21) if earlier else 0.0
    # No picture yet (Al-Wakeel skipped 2026-12-15), but saghah's first
    # numbers of the 10:00 list are saved (`_bridge`): they can be 0.1 off,
    # so use them only when the move is clearly up or down.
    if not day.get("_list") and abs(diff) < 0.15:
        return None, "only saghah's numbers and the move is too small to be sure"

    if abs(diff) < 0.005:
        ar_t, en_t = "سبيكة الأردن · الذهب ثابت اليوم", "Sabika Jordan · Gold is steady today"
    elif diff > 0:
        ar_t, en_t = "سبيكة الأردن · ارتفع الذهب اليوم 📈", "Sabika Jordan · Gold is up today 📈"
    else:
        ar_t, en_t = "سبيكة الأردن · انخفض الذهب اليوم 📉", "Sabika Jordan · Gold is down today 📉"
    ar_b = "صدرت تسعيرة الذهب الجديدة. افتح التطبيق لترى الأسعار."
    en_b = "Today's new gold prices are out. Open the app to see them."
    return {"ar": (ar_t, ar_b), "en": (en_t, en_b)}, None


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

    today = jordan_today().isoformat()
    messages, why = build_messages(load_all(), today)
    if not messages:
        print(f"Not sending: {why}.")
        return 0
    for lang, (t, b) in messages.items():
        print(f"[{lang}] {t}\n      {b}")
    if a.dry_run:
        return 0
    if SENT_FILE.exists() and SENT_FILE.read_text().strip() == today:
        print("Already sent today.")
        return 0
    # A scheduled retry that GitHub started very late does not send a "noon"
    # message in the evening. A manual run (workflow_dispatch) always sends.
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and jordan_now().hour >= 15:
        print("Too late for the noon message today; not sending.")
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
