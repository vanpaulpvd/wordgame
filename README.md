# Links

A small daily word-chain puzzle. Each word forms a compound with the word below it:

```
FIRE → WORK → SHOP → LIFT → OFF      (FIREWORK, WORKSHOP, SHOPLIFT, LIFTOFF)
```

Play: **https://vanpaulpvd.github.io/wordgame/**

## How to play

- The first and last words are shown. Each hidden word shows its first letter and its length.
- Tap a row (or use ↑/↓), type a guess, press **Enter**. Guesses must fill the row.
- Right: the row turns teal. Wrong: the row shakes and one more letter is revealed.
  If every letter ends up revealed, the word counts as solved (grey).
- No lives, no timer, no streaks. When you finish you see a one-line result and every link spelled out.
- Progress for today is saved in your browser (`localStorage`, key `links`), along with a flag
  so the how-to panel only pops up on your first visit. Nothing else is stored.

Difficulty follows the week: **Mon–Tue** easy (7 words), **Wed–Fri** medium (7–8 words),
**Sat–Sun** hard (8–9 words, a few less-common compounds).

## How a date becomes a puzzle

`puzzles.js` holds an ordered list of puzzles plus a launch date (`2026-12-03`).
Today's puzzle is number `days since launch + 1`, where "today" is the calendar date in
**America/Los_Angeles**, so a new puzzle appears at midnight Pacific. The generator assigns
each slot a difficulty from that date's weekday. If the list runs out, the game shows a
friendly "out of puzzles" message.

Add `?p=N` to the URL to open puzzle N as a practice round (it does spoil future days).
Practice progress is saved separately, so it never touches today's puzzle.

### Admin mode (random puzzles)

Open the site once with **`?admin=1`** (e.g. `https://vanpaulpvd.github.io/wordgame/?admin=1`).
That browser gets a dice button in the top-left corner and a "Play a random one" button after
each finished puzzle. Each opens a random puzzle as a practice round. Puzzles you've already
practiced are skipped until you've done them all. `?admin=0` turns it off.

This is per-browser (a flag in `localStorage`), not real security. The site is static, so
anyone who knows the trick could do the same. It only keeps the button out of everyone else's view.

The puzzle data is XOR'd and base64-encoded so answers aren't readable at a glance.
It is not secret: `python tools/generate.py show` decodes it.

## Puzzle content

Everything is offline and hand-curated, with no downloads or APIs.

- `tools/compounds.txt`: the word list, written as `HEAD: tail tail* tail! tail+`.
  Unmarked = everyday compound, `*` = less common, `!` = trickier (hard days only),
  `+` = written as two words (e.g. ICE CREAM). Two-word phrases are used only if unmarked,
  at most one per hard puzzle.
- `tools/rejected.txt`: editorial cuts. `HEAD TAIL` bans a link; a full chain bans that chain.
- `tools/generate.py`: builds the graph and searches for chains.

Rules the generator enforces:

- Words are 3–8 letters, and no word repeats within a chain.
- **The next word must be the single natural fit from the word above it.** Given the previous
  word, the first letter and the length, no other known compound may fit. For example,
  FIRE → W _ _ _ is never used, because WORK, WOOD and WALL all fit. Players solve top-down,
  so the last word doesn't help with the early ones.
- Variety: no word repeats within a few days, and no link repeats for weeks (typically ~7).
  The least-used words are tried first.

### Generating more puzzles

```sh
python tools/generate.py extend --count 100   # append 100 puzzles after the existing ones
python tools/generate.py show --from 390      # review (spoilers!)
```

`extend` continues the date sequence and respects recent history, so there are no immediate repeats.
To improve quality, add compounds to `compounds.txt` or cuts to `rejected.txt`, then run
`extend` again. Commit and push `puzzles.js`; GitHub Pages updates in a minute or two.
(`build` regenerates everything from scratch. Only use it before launch, or the days you've
already played will change.)

The reminder email warns you when fewer than 30 puzzles remain.

## Daily reminder email

`.github/workflows/reminder.yml` runs in GitHub's cloud every morning and runs
`tools/send_reminder.py`, which sends a short email through Gmail SMTP. Example subject:
"Links #42 · Wednesday". The body gives the difficulty and the link, with no hints.

Secrets (repo → Settings → Secrets and variables → Actions):
`MAIL_USERNAME` (Gmail address), `MAIL_PASSWORD` (Gmail **app password**), `MAIL_TO`.

```sh
gh secret set MAIL_USERNAME     # paste values when prompted; nothing is stored in files
gh secret set MAIL_PASSWORD
gh secret set MAIL_TO
gh workflow run reminder.yml    # send a test email now
```

### Reliability

GitHub's scheduler is best-effort: runs often start late, and some are skipped entirely.
So the workflow fires every 30 minutes, from about 5:50 to 8:50 AM Pacific. The first run
that lands in the send window (5:45–9:00 AM) sends the email. Later runs look in your Gmail
**Sent** folder (over IMAP, with the same app password), find today's subject, and skip.
If that lookup ever fails, only the first slot is allowed to send, so you never get duplicates.

Manual runs (`gh workflow run reminder.yml`) always send, with a `[test]` subject, and never
suppress the real daily email. Their log also shows whether the Sent-folder check works.
GitHub emails you if a run fails.

### Changing the reminder time

Set `SEND_HOUR: "H"` (Pacific) and change the cron to `20,50 (H+6)-(H+9) * * *` (UTC hours;
both daylight and standard time are covered). Example for 7:00 AM: `20,50 13-16 * * *`.

GitHub pauses scheduled workflows after 60 days without repo activity. The workflow
re-enables itself on every run to prevent that.
