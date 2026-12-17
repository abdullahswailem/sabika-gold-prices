#!/usr/bin/env bash
# Commit and push gold_estimates.json if it changed.
set -e
if git diff --quiet -- gold_estimates.json; then
  echo "No change."
  exit 0
fi
git config user.name "gold-prices-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add gold_estimates.json
git commit -m "Estimate for $(TZ=Asia/Amman date +%F)"
git pull --rebase
git push
