# Backup timer (cron-job.org)

**Status: ON since 2026-12-07.** Jobs 9020717 (10:30), 9020723 (12:00),
9020726 (17:30), Asia/Amman. Key "cron-job.org backup" (no expiry, only this
repo, Actions read/write). Test runs: 204.

GitHub sometimes skips scheduled runs (it skipped all of them on 2026-12-06).
cron-job.org starts the workflows at exact times as a backup. Running twice is
safe: the price fetch only commits changes, and the notification is sent once
a day (`notified.txt`).

## 1. GitHub key (owner only, never share it)

https://github.com/settings/personal-access-tokens/new

- Token name: `cron-job.org backup`
- Expiration: the longest offered (write the date in the app's CLAUDE.md, and
  renew it before then)
- Repository access: **Only select repositories** → `sabika-gold-prices`
- Permissions → Repository permissions → **Actions: Read and write**
  (nothing else)
- Generate, copy the key.

## 2. Three jobs on https://cron-job.org (free account)

Settings → time zone **Asia/Amman** (or set it in each job).

| Title | Time (every day) | Workflow file |
|---|---|---|
| Gold prices 10:30 | 10:30 | `daily-prices.yml` |
| Noon notification | 12:00 | `notify-noon.yml` |
| Gold prices 17:30 | 17:30 | `daily-prices.yml` |

For each job:

- URL:
  `https://api.github.com/repos/abdullahswailem/sabika-gold-prices/actions/workflows/WORKFLOW_FILE/dispatches`
- Schedule: custom, every day, the time above
- Advanced → Request method: **POST**
- Advanced → Headers:
  - `Authorization` = `Bearer ` + the key
  - `Accept` = `application/vnd.github+json`
  - `X-GitHub-Api-Version` = `2022-11-28`
- Advanced → Request body: `{"ref":"main"}`
- Save, then "Test run": it should answer **204**.

## Check

```bash
gh run list -L 10    # event "workflow_dispatch" = started by the timer
```
