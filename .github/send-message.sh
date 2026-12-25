#!/usr/bin/env bash
# Send today's message if no run has sent it yet, and note that in notified.txt.
# Used by notify-noon.yml and, when noon did not send, by daily-prices.yml.
set -e
today=$(TZ=Asia/Amman date +%F)

# A run that stood in the queue has an old copy of the note: look at the newest.
git fetch -q origin main
if [ "$(git show FETCH_HEAD:notified.txt)" = "$today" ]; then
  echo "Already sent today."
  exit 0
fi

# GitHub hands out the old price file for up to 5 minutes: wait, so whoever taps
# the message sees the prices it talks about.
age=$(( $(date +%s) - $(git log -1 --format=%ct -- gold_daily_prices.json) ))
if [ "$age" -lt 300 ]; then
  echo "New prices: waiting $((300 - age)) s."
  sleep $((300 - age))
fi

python3 -m pip install -q google-auth requests
python3 -I notify_daily.py

git add gold_daily_prices.json notified.txt
if git diff --cached --quiet; then
  echo "No change."
  exit 0
fi
git config user.name "gold-prices-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git commit -q -m "Daily message $today"
for i in 1 2 3 4 5; do
  if git pull -q --rebase --autostash && git push -q; then exit 0; fi
  sleep 10
done
echo "::error::The message was sent, but notified.txt could not be saved."
exit 1
