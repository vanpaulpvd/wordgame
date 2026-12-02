#!/usr/bin/env python3
"""Send the daily Links reminder email (run by .github/workflows/reminder.yml).

Environment:
  MAIL_USERNAME, MAIL_PASSWORD  Gmail address + app password (repo secrets)
  MAIL_TO                       recipient (repo secret)
  GAME_URL                      link to the game
  CRON                          the cron expression that triggered this run (empty if manual)
  SEND_HOUR                     local hour the reminder is meant for (default 6)

GitHub cron runs in UTC, so the workflow fires at two UTC times one hour apart.
Exactly one of them is the right one for Pacific time on any given day (it
depends on daylight saving); this script sends only from that one.
"""
import datetime as dt
import os
import smtplib
import sys
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate  # noqa: E402  (decodes puzzles.js; no network, no extras)

TZ = ZoneInfo("America/Los_Angeles")
DIFF_NOTE = {
    "easy": "Easy",
    "medium": "Medium",
    "hard": "Hard",
}


def should_send(now_utc, cron, send_hour):
    """True if this run is the one meant for send_hour Pacific today."""
    if not cron:  # manual run (workflow_dispatch): always send
        return True
    minute, hour = cron.split()[:2]
    offset_h = int(now_utc.astimezone(TZ).utcoffset().total_seconds() // 3600)  # -7 or -8
    # Local time this cron slot corresponds to today:
    local_hour = (int(hour) + offset_h) % 24
    # Slots are scheduled ~10 min before the hour (e.g. 5:50) to absorb GitHub's delay.
    target = (send_hour - 1) % 24 if int(minute) >= 30 else send_hour
    return local_hour == target


def main():
    now = dt.datetime.now(dt.timezone.utc)
    cron = os.environ.get("CRON", "").strip()
    send_hour = int(os.environ.get("SEND_HOUR", "6"))
    if not should_send(now, cron, send_hour):
        print(f"Not the right slot for {send_hour}:00 Pacific (cron {cron!r}); skipping.")
        return

    puzzles = generate.read_puzzles()
    launch = dt.date.fromisoformat(generate.LAUNCH)
    today = now.astimezone(TZ).date()
    index = (today - launch).days
    weekday = today.strftime("%A")
    url = os.environ.get("GAME_URL", "").strip()

    if index < 0:
        subject = "Links starts " + launch.strftime("%A")
        lines = [f"The first Links puzzle arrives {launch:%A, %B} {launch.day}.", "", url]
    elif index >= len(puzzles):
        subject = f"Links · {weekday}"
        lines = ["Links is out of puzzles. Generate more with:",
                 "  python tools/generate.py extend --count 100", "", url]
    else:
        p = puzzles[index]
        subject = f"Links #{index + 1} · {weekday}"
        lines = [f"Today's chain: {DIFF_NOTE[p['d']]} · {len(p['w'])} words", "", f"Play: {url}"]
        remaining = len(puzzles) - index - 1
        if remaining < 30:
            lines += ["", f"(Only {remaining} puzzles left after today. Time to generate more.)"]

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"Links <{os.environ['MAIL_USERNAME']}>"
    msg["To"] = os.environ["MAIL_TO"]
    msg.set_content("\n".join(lines) + "\n")

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
        s.login(os.environ["MAIL_USERNAME"], os.environ["MAIL_PASSWORD"])
        s.send_message(msg)
    print(f"Sent: {subject}")


if __name__ == "__main__":
    main()
