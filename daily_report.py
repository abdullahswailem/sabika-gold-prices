#!/usr/bin/env python3
"""Daily on-track report for the beta week, from today's MONITOR.md lines.

Prints a short Markdown report (title on the first line) and appends the
verdict to DAILY_REPORT.md. monitor-daily.yml posts it as a GitHub issue,
so the owner gets it by e-mail / the GitHub app with the laptop off.
"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gold_jordan as g  # noqa: E402

LOG = HERE / "MONITOR.md"
OUT = HERE / "DAILY_REPORT.md"


def main():
    # GitHub often starts the 22:40 run hours late (11:11 next day on
    # 2026-12-13), so before 20:00 the report is about yesterday.
    from datetime import timedelta
    now = g.jordan_now()
    if now.hour < 20:
        now = (now - timedelta(days=1)).replace(hour=23, minute=59)
    day = now.date()
    tag = f"{now:%m-%d}"
    rows = [l for l in LOG.read_text(encoding="utf-8").splitlines()
            if l.startswith(f"| {tag} ")]
    friday = day.weekday() == 4
    cells = [[c.strip() for c in r.strip("|").split("|")] for r in rows]
    bad = [c for c in cells if c[-1].startswith("❌")]
    warn = [c for c in cells if c[-1].startswith("⚠️")]
    # The day's lists come from the saved file, not from the monitor lines
    # (GitHub skips monitor runs, which gave a false ❌ on 2026-12-13).
    saved = g.load_all().get(str(day), {})
    lists = [f"{day} {saved['_list']}"] if saved.get("_list") else []

    gaps = []
    for c in cells:
        gaps += [float(x) for x in re.findall(r"21K ([+-][\d.]+) vs", c[-1])]
    worst = max(gaps, key=abs) if gaps else 0.0

    if bad:
        verdict = f"❌ Needs a look: {len(bad)} alarm(s)"
    elif not friday and not lists:
        verdict = "❌ No syndicate list saved today"
    else:
        verdict = "✅ On track" + ("" if rows else " (no monitor runs: GitHub skipped them)")

    title = f"Daily price report {now:%a %Y-%m-%d}: {verdict}"
    body = [title, "",
            f"- Runs today: {len(rows)} (✅ {len(rows) - len(bad) - len(warn)}, "
            f"⚠️ {len(warn)}, ❌ {len(bad)})",
            f"- Lists the app showed today: {', '.join(lists) or ('none (Friday: no list)' if friday else 'none')}",
            f"- Largest 21K gap vs a website: {worst:+.1f} JOD/g"
            + (" (Friday: the app keeps Thursday's list)" if friday and abs(worst) >= 0.3 else ""),
            ""]
    if bad:
        body.append("Alarms:")
        body += [f"- {c[0]}: {c[-1]}" for c in bad]
        body.append("")
    body += ["Today's lines:", "",
             "| Time | App shows | 21K | Follow 21K | saghah 21K | daily 21K | Check |",
             "|---|---|---|---|---|---|---|"]
    body += [f"| {c[0]} | {c[1]} | {c[2]} | {c[5]} | {c[6]} | {c[7]} | {c[-1]} |" for c in cells]
    body += ["", "Full log: MONITOR.md · plan: distribution/MONITOR_WEEK.md (app project)",
             "", "@abdullahswailem"]
    text = "\n".join(body)
    if not OUT.exists():
        OUT.write_text("# Daily reports (beta week)\n\n", encoding="utf-8")
    with OUT.open("a", encoding="utf-8") as f:
        f.write(f"- {now:%a %Y-%m-%d}: {verdict}; runs {len(rows)}, "
                f"worst 21K gap {worst:+.1f}\n")
    print(text)


if __name__ == "__main__":
    main()
