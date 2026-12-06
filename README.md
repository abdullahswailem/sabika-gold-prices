# Daily gold prices in Jordan

`gold_daily_prices.json` holds the jewellers' syndicate list for each day, in
JOD per gram (sell = shop sells, buy = shop buys back). It is read by the
Sabika app from:

https://raw.githubusercontent.com/ufcappdeveloper-debug/sabika-gold-prices/main/gold_daily_prices.json

A GitHub Action (`.github/workflows/daily-prices.yml`) runs
`python3 gold_jordan.py --fetch` at 10:30 and 17:30 Jordan time (the syndicate
publishes about 10:00 and 17:00), with retries after each, because GitHub
sometimes skips scheduled runs. The script only saves a
list that is dated today (Jordan time) and passes its checks; otherwise it saves
nothing and the app falls back to the live world price. If there is still no
list by 13:00 Jordan time the run fails, and GitHub emails the owner.

Fix a list by hand:

```bash
python3 gold_jordan.py --set 24=SELL/BUY 21=SELL/BUY 18=SELL/BUY
git commit -am "Fix list" && git push
```

`gold_jordan.py` is a copy of `tools/gold_jordan.py` in the app project. Keep the two the same.

## Noon notification

`.github/workflows/notify-noon.yml` runs at about 12:00 Jordan time, with retries until 13:30; it sends once a
day (`notified.txt`) and a scheduled run never sends after 15:00. It gets the
latest list, then `notify_daily.py` compares 21K with the previous saved day
and sends "gold is up / down / steady" to the app's topics `prices_ar` and
`prices_en` through Firebase Cloud Messaging. It needs the repository secret
`FCM_SERVICE_ACCOUNT` (the Firebase service-account JSON). Without it the run
only shows a warning. `python3 notify_daily.py --dry-run` shows the message.
