# Daily gold prices in Jordan

`gold_daily_prices.json` holds the jewellers' syndicate list for each day, in
JOD per gram (sell = shop sells, buy = shop buys back). It is read by the
Sabika app from:

https://raw.githubusercontent.com/ufcappdeveloper-debug/sabika-gold-prices/main/gold_daily_prices.json

A GitHub Action (`.github/workflows/daily-prices.yml`) runs
`python3 gold_jordan.py --fetch` several times a day. The script only saves a
list that is dated today (Jordan time) and passes its checks; otherwise it saves
nothing and the app falls back to the live world price. If there is still no
list by 16:00 Jordan time the run fails, and GitHub emails the owner.

Fix a list by hand:

```bash
python3 gold_jordan.py --set 24=SELL/BUY 21=SELL/BUY 18=SELL/BUY
git commit -am "Fix list" && git push
```

`gold_jordan.py` is a copy of `tools/gold_jordan.py` in the app project. Keep the two the same.
