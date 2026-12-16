# Price monitor (beta week 2026-12-12 .. 12-19)

Written by `monitor.py` (GitHub Action `monitor.yml`, every ~2 h, laptop
not needed). One line per run, Jordan time. Prices JOD/g, sell/buy.

- **App shows** = the hosted list the app downloads (`date list-time`;
  `web` = a website's numbers, not the syndicate picture).
- **saghah / daily** = 21K on saghah.com and gold-price-daily.com.
- **Follow 21K** = the shown 21K sell moved by the world price since the
  monitor first saw that list (a test of "follow the market between lists").
- **24K vs world** = app 24K sell above the live world price (normal ~+3..5%).
- ✅ fine · ⚠️ small gap (≥0.3) or late afternoon list · ❌ alarm (GitHub
  emails the owner): no list by 13:00, or app ≥1.0 off both websites,
  or the hosted file not loading.

| Time | App shows | 21K | 24K | 18K | Follow 21K | saghah 21K | daily 21K | Ounce $ | 24K vs world | Check |
|---|---|---|---|---|---|---|---|---|---|---|
| 12-11 Fri 19:21 | 2026-12-10 17:03 | 77.6/74.3 | 89.2/85.5 | 68.7/63.1 | 77.6 | 76.1/72.8 | 75.9/72.6 | 3713 | +5.4% | ⚠️ 21K +1.5 vs saghah; 21K +1.7 vs daily |
| 12-12 Sat 11:44 | 2026-12-12 10:00 | 76.5/73.2 | 87.9/84.2 | 67.7/62.2 | 76.5 | 76.5/73.2 | 76.5/73.2 | 3731 | +3.3% | ✅  |
| 12-13 Sun 02:24 | 2026-12-12 10:00 | 76.5/73.2 | 87.9/84.2 | 67.7/62.2 | 76.5 | 76.5/73.2 | 76.5/73.2 | 3731 | +3.3% | ✅  |
| 12-13 Sun 04:07 | 2026-12-12 10:00 | 76.5/73.2 | 87.9/84.2 | 67.7/62.2 | 76.5 | 76.5/73.2 | 76.5/73.2 | 3731 | +3.3% | ✅  |
| 12-13 Sun 22:52 | 2026-12-13 09:06 | 76.5/73.2 | 87.9/84.2 | 67.7/62.2 | 76.5 | 76.5/73.2 | 76.5/73.2 | 3731 | +3.3% | ⚠️ still the morning list after 19:00 |
| 12-14 Mon 02:12 | 2026-12-13 09:06 | 76.5/73.2 | 87.9/84.2 | 67.7/62.2 | 76.5 | 76.5/73.2 | 76.5/73.2 | 3729 | +3.4% | ✅  |
| 12-14 Mon 18:16 | 2026-12-14 18:05 | 75.6/72.3 | 86.9/83.2 | 66.9/61.5 | 75.6 | 75.4/72.1 | 76.2/72.9 | 3678 | +3.7% | ⚠️ 21K -0.6 vs daily |
| 12-15 Tue 01:25 | 2026-12-14 18:05 | 75.6/72.3 | 86.9/83.2 | 66.9/61.5 | 75.4 | 75.2/71.9 | 75.2/71.9 | 3666 | +4.0% | ⚠️ 21K +0.4 vs saghah; 21K +0.4 vs daily |
| 12-15 Tue 07:05 | 2026-12-14 18:05 | 75.6/72.3 | 86.9/83.2 | 66.9/61.5 | 75.9 | 75.7/72.4 | 75.8/72.5 | 3695 | +3.2% | ✅  |
| 12-15 Tue 09:08 | 2026-12-14 18:05 | 75.6/72.3 | 86.9/83.2 | 66.9/61.5 | 76.0 | 75.8/72.5 | 75.8/72.5 | 3695 | +3.2% | ✅  |
| 12-15 Tue 11:36 | 2026-12-15 web | 76.0/72.7 | 87.4/83.7 | 67.2/61.7 | - | 76.0/72.7 | 76.0/72.7 | 3705 | +3.5% | ✅  |
| 12-15 Tue 15:41 | 2026-12-15 web | 75.9/72.6 | 87.3/83.6 | 67.2/61.7 | - | 76.0/72.7 | 75.8/72.5 | 3706 | +3.3% | ✅  |
| 12-15 Tue 18:36 | 2026-12-15 web | 75.5/72.2 | 86.9/83.2 | 66.8/61.3 | - | 75.7/72.4 | - | 3693 | +3.2% | ✅  |
| 12-15 Tue 21:04 | 2026-12-15 10:00 | 75.8/72.5 | 87.2/83.5 | 67.1/61.6 | 75.8 | 76.2/72.9 | 76.1/72.8 | 3724 | +2.7% | ⚠️ still the morning list after 19:00; 21K -0.4 vs saghah; 21K -0.3 vs daily |
| 12-16 Wed 04:05 | 2026-12-15 10:00 | 75.8/72.5 | 87.2/83.5 | 67.1/61.6 | 75.2 | 75.8/72.5 | 75.9/72.6 | 3694 | +3.6% | ✅  |
