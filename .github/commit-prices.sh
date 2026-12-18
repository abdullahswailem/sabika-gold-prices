#!/usr/bin/env bash
# Commit and push gold_daily_prices.json if it changed.
set -e
if git diff --quiet -- gold_daily_prices.json; then
  echo "No change."
  exit 0
fi
git config user.name "gold-prices-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add gold_daily_prices.json
git commit -m "Prices for $(TZ=Asia/Amman date +%F)"
git pull --rebase
git push
