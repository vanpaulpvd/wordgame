#!/usr/bin/env python3
"""Send the daily Links reminder email (run by .github/workflows/reminder.yml).

Environment:
  MAIL_USERNAME, MAIL_PASSWORD  Gmail address + app password (repo secrets)
  MAIL_TO                       recipient (repo secret)
  GAME_URL                      link to the game
  EVENT                         GitHub event name: "schedule" or "workflow_dispatch"
  SEND_HOUR                     Pacific hour the reminder is meant for (default 6)

GitHub's cron is best-effort: runs can start late or be skipped entirely. So the
workflow fires every 30 minutes through the morning, and the first run that lands
inside the send window sends. Later runs see today's email in the Gmail Sent folder
(IMAP, same app password) and skip it. If that lookup fails, only the first slot
(~10 min before SEND_HOUR) sends, so a broken lookup never causes duplicates.

Manual runs always send, with a "[test]" subject, and never suppress the daily one.
"""
import datetime as dt
import email
import email.policy
import imaplib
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
EARLY_MIN = 15      # a run may send up to this many minutes before SEND_HOUR
WINDOW_HOURS = 3    # ...and until this many hours after it
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def in_window(now_local, send_hour):
    """True if now_local is within the morning send window."""
    start = now_local.replace(hour=send_hour, minute=0, second=0, microsecond=0) - dt.timedelta(minutes=EARLY_MIN)
    return start <= now_local < start + dt.timedelta(minutes=EARLY_MIN, hours=WINDOW_HOURS)


def first_slot(now_local, send_hour):
    """Fallback when the Sent-folder lookup fails: only the slot just before SEND_HOUR sends."""
    start = now_local.replace(hour=send_hour, minute=0, second=0, microsecond=0) - dt.timedelta(minutes=EARLY_MIN)
    return start <= now_local < start + dt.timedelta(minutes=EARLY_MIN + 15)


def already_sent(subject, today, user, password):
    """True if a message with exactly this subject is in the Gmail Sent folder since yesterday."""
    with imaplib.IMAP4_SSL("imap.gmail.com", timeout=30) as m:
        m.login(user, password)
        _, boxes = m.list()
        sent = next((b.decode().rsplit(' "/" ', 1)[1] for b in boxes if b and r"\Sent" in b.decode()), None)
        if sent is None:
            raise RuntimeError(r"no \Sent mailbox found")
        m.select(sent, readonly=True)
        y = today - dt.timedelta(days=1)
        _, data = m.search(None, "SINCE", f"{y.day:02d}-{MONTHS[y.month - 1]}-{y.year}", "SUBJECT", '"Links"')
        for num in data[0].split()[-50:]:
            _, parts = m.fetch(num, "(BODY.PEEK[HEADER.FIELDS (SUBJECT)])")
            raw = next((x[1] for x in parts if isinstance(x, tuple)), b"")
            got = email.message_from_bytes(raw, policy=email.policy.default)["Subject"]
            if got and str(got).strip() == subject:
                return True
    return False


def main():
    now = dt.datetime.now(dt.timezone.utc)
    now_local = now.astimezone(TZ)
    manual = os.environ.get("EVENT", "") != "schedule"
    send_hour = int(os.environ.get("SEND_HOUR", "6"))
    user, password = os.environ["MAIL_USERNAME"], os.environ["MAIL_PASSWORD"]
    if not manual and not in_window(now_local, send_hour):
        print(f"{now_local:%H:%M} Pacific is outside the {send_hour}:00 send window; skipping.")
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

    try:
        sent = already_sent(subject, today, user, password)
        print(f"Sent-folder check: today's email {'already sent' if sent else 'not sent yet'}.")
    except Exception as e:  # noqa: BLE001
        sent = None
        print(f"Sent-folder check failed ({e!r}); falling back to the first slot only.")

    if manual:
        subject = "[test] " + subject
    elif sent:
        print(f"Already sent {subject!r} today; skipping.")
        return
    elif sent is None and not first_slot(now_local, send_hour):
        print("Not the first slot and can't confirm whether it was sent; skipping to avoid duplicates.")
        return

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"Links <{user}>"
    msg["To"] = os.environ["MAIL_TO"]
    msg.set_content("\n".join(lines) + "\n")

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
        s.login(user, password)
        s.send_message(msg)
    print(f"Sent: {subject}")


if __name__ == "__main__":
    main()
