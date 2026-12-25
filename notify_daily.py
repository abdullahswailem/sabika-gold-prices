#!/usr/bin/env python3
"""Daily price notification for the Sabika Jordan app.

Compares today's prices (Jordan time) with the previous saved day and
sends one push message per language through Firebase Cloud Messaging to the
topics prices_ar and prices_en (the app subscribes to one of them).
One message goes out every day, Fridays and holidays too (owner, 2026-12-25).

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
from gold_jordan import load_all, jordan_now, jordan_today  # noqa: E402
SENT_FILE = HERE / "notified.txt"
TOPICS = {"ar": "prices_ar", "en": "prices_en"}


def _sell(day, karat):
    q = day.get(str(karat))
    return float(q["sell"]) if isinstance(q, dict) and "sell" in q else None


def _doubt(day):
    """How far a day's 21K may be off: a list is exact, saghah's first numbers of
    a list were 0.1 off, a Friday's estimate 0.0-0.3 from the next list (on
    2026-12-25 it was 0.2 under Thursday's list while the world price stood still)."""
    if day.get("_list"):
        return 0.005
    return 0.35 if day.get("_bridge") == "friday" else 0.15


def build_messages(all_days, today):
    """Always returns a message. It only says whether gold is up, down or
    steady against the day before in the file, the same comparison as the arrow
    in the app: no numbers (the app shows them, always matching). When that is
    not sure, it says neither."""
    day = all_days.get(today) or {}
    now = _sell(day, 21)
    if now is None:
        # Nothing for today: a holiday, or the websites were down.
        return {"ar": ("سبيكة الأردن · أسعار الذهب", "افتح التطبيق لترى آخر الأسعار."),
                "en": ("Sabika Jordan · Gold prices", "Open the app to see the latest prices.")}

    earlier = [d for d in all_days if d < today and _sell(all_days[d], 21) is not None]
    last = all_days[max(earlier)] if earlier else day
    diff = now - _sell(last, 21)
    doubt = max(_doubt(day), _doubt(last))
    if abs(diff) < doubt and doubt < 0.01:
        ar_t, en_t = "سبيكة الأردن · الذهب ثابت اليوم", "Sabika Jordan · Gold is steady today"
    elif abs(diff) < doubt:
        ar_t, en_t = "سبيكة الأردن · أسعار الذهب اليوم", "Sabika Jordan · Today's gold prices"
    elif diff > 0:
        ar_t, en_t = "سبيكة الأردن · ارتفع الذهب اليوم 📈", "Sabika Jordan · Gold is up today 📈"
    else:
        ar_t, en_t = "سبيكة الأردن · انخفض الذهب اليوم 📉", "Sabika Jordan · Gold is down today 📉"

    if day.get("_bridge") == "friday":
        # No new list on a Friday: never say that one is out.
        ar_b = "أسعار اليوم تقديرية. افتح التطبيق لتراها."
        en_b = "Today's prices are an estimate. Open the app to see them."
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

    today = jordan_today().isoformat()
    messages = build_messages(load_all(), today)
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
