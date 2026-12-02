#!/usr/bin/env python3
"""Links puzzle generator.

Builds a graph from tools/compounds.txt and searches for word chains where every
adjacent pair is a compound word (HEAD+TAIL), e.g. FIRE -> WORK -> SHOP -> LIFT.

Usage:
  python tools/generate.py samples [--n K]        print sample chains per difficulty
  python tools/generate.py build [--count N]      rebuild puzzles.js from scratch
  python tools/generate.py extend [--count N]     append N more puzzles (default 100)
  python tools/generate.py show [--from I] [--n K]  decode and print puzzles (spoilers!)

compounds.txt format:  HEAD: tail tail* tail! tail+ ...
  unmarked = very common, * = less common, ! = trickier,
  + = written as two words (only used if also unmarked, max 1 per hard puzzle).

Editorial cuts go in tools/rejected.txt: a whole chain (words separated by
spaces) bans that chain; two words "HEAD TAIL" ban that link everywhere.
"""
import base64
import datetime as dt
import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
PUZZLES_JS = ROOT / "puzzles.js"
KEY = b"links-not-a-secret"
LAUNCH = "2026-12-03"  # date of puzzle #1 (America/Los_Angeles)
SEED = 20261203

# date.weekday() -> difficulty (Mon=0 ... Sun=6)
DAY_DIFF = {0: "easy", 1: "easy", 2: "medium", 3: "medium", 4: "medium", 5: "hard", 6: "hard"}
TIER = {"": 1, "*": 2, "!": 3}
NOT_PLURAL = {"NEWS", "BUS", "GAS", "WITNESS"}


# ---------------------------------------------------------------- graph
def load_graph():
    edges, problems = {}, []  # (head, tail) -> (tier, is_two_words)
    for ln, raw in enumerate((TOOLS / "compounds.txt").read_text(encoding="utf-8").splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        head, _, rest = line.partition(":")
        head = head.strip().upper()
        for tok in rest.split():
            m = re.fullmatch(r"([a-zA-Z]+)(\+?)([*!]?)", tok)
            if not m:
                problems.append(f"line {ln}: bad token {tok!r}")
                continue
            tail = m.group(1).upper()
            for w in (head, tail):
                if not 3 <= len(w) <= 8:
                    problems.append(f"line {ln}: {w} is {len(w)} letters (need 3-8)")
                if w.endswith("S") and not w.endswith("SS") and w not in NOT_PLURAL:
                    problems.append(f"line {ln}: {w} may be a plural")
            if head != tail:
                edges[(head, tail)] = (TIER[m.group(3)], bool(m.group(2)))
    return edges, problems


def load_rejected():
    links, chains = set(), set()
    p = TOOLS / "rejected.txt"
    if p.exists():
        for raw in p.read_text(encoding="utf-8").splitlines():
            words = raw.split("#", 1)[0].upper().split()
            if len(words) == 2:
                links.add(tuple(words))
            elif words:
                chains.add(tuple(words))
    return links, chains


class Graph:
    def __init__(self, edges, banned_links=()):
        banned_links = set(banned_links)
        # Every known link (incl. two-word phrases and banned ones) counts when
        # looking for rival answers -- they still exist in English.
        self.all_out = defaultdict(set)
        for (a, b) in edges:
            self.all_out[a].add(b)
        # Links a puzzle may use: one-word compounds + everyday two-word phrases.
        self.edges = {k: v for k, v in edges.items()
                      if k not in banned_links and (not v[1] or v[0] == 1)}
        # Walk only on links whose tail is the single fit from the head
        # (see rivals); every chain built from them then passes the check.
        self.out = defaultdict(list)
        for (a, b), (t, two) in sorted(self.edges.items()):
            if not self.rivals((a, b), 1):
                self.out[a].append((b, t, two))

    def rivals(self, chain, i):
        """Rival answers for hidden slot i, judged from the word ABOVE only.

        Players solve top-down, so given PREV, the first letter and the length,
        exactly one known compound PREV+X may fit."""
        prev, word = chain[i - 1], chain[i]
        return sorted(b for b in self.all_out[prev]
                      if b != word and len(b) == len(word) and b[0] == word[0])

    def tiers(self, c):
        return [self.edges[(c[i], c[i + 1])][0] for i in range(len(c) - 1)]

    def two_word(self, c):
        return sum(self.edges[(c[i], c[i + 1])][1] for i in range(len(c) - 1))


LIMITS = {  # lengths, (min, max) less-common links, max "!" links, max two-word
    "easy": ([7], (0, 2), 0, 0),
    "medium": ([7, 8], (1, 4), 0, 0),
    "hard": ([8, 9], (2, 8), 2, 1),
}


def fits(diff, chain, tiers, two_word):
    lengths, (lo, hi), max_t3, max_two = LIMITS[diff]
    harder = sum(t >= 2 for t in tiers)
    return (len(chain) in lengths and lo <= harder <= hi
            and sum(t == 3 for t in tiers) <= max_t3 and two_word <= max_two)


def random_chain(g, rng, diff, usage=None, blocked_word=None, blocked_link=None, steps_max=800):
    """Randomized depth-first search for one chain that fits the difficulty.

    Tries less-used words first so the set stays varied; skips blocked words/links."""
    lengths, (lo, hi), max_t3, max_two = LIMITS[diff]
    length = rng.choice(lengths)
    usage = usage if usage is not None else defaultdict(int)
    blocked_word = blocked_word or (lambda w: False)
    blocked_link = blocked_link or (lambda a, b: False)
    steps = [0]

    def dfs(chain, harder, t3, two):
        steps[0] += 1
        if steps[0] > steps_max:
            return None
        if len(chain) == length:
            return tuple(chain) if harder >= lo else None
        left = length - len(chain)
        opts = sorted(g.out[chain[-1]], key=lambda o: usage[o[0]] + rng.random() * 4)
        for b, t, w in opts:
            h2, t32, tw2 = harder + (t >= 2), t3 + (t == 3), two + w
            if b in chain or blocked_word(b) or blocked_link(chain[-1], b):
                continue
            if h2 > hi or t32 > max_t3 or tw2 > max_two or h2 + left - 1 < lo:
                continue
            r = dfs(chain + [b], h2, t32, tw2)
            if r:
                return r
        return None

    starts = [w for w in g.out if not blocked_word(w)]
    if not starts:
        return None
    start = min(rng.sample(starts, min(6, len(starts))), key=lambda w: usage[w] + rng.random())
    return dfs([start], 0, 0, 0)


def valid(g, diff, c):
    return fits(diff, c, g.tiers(c), g.two_word(c)) and         not any(g.rivals(c, i) for i in range(1, len(c) - 1))


# Anti-repetition rules, from strictest to loosest. Each is
# (days a word may not recur, days a link may not recur, max uses of a word, max uses of a link)
RULES = [(5, 120, 12, 3), (4, 90, 18, 4), (3, 60, 25, 5), (2, 45, 32, 6), (2, 30, 40, 7),
         (1, 21, 45, 8), (1, 14, 50, 9), (1, 7, 60, 10)]


def build_day(g, diff, rng, history, usage, link_usage, existing, banned_chains):
    """Pick one chain for the next day given everything chosen before it."""
    n = len(history)
    for word_gap, link_gap, word_cap, link_cap in RULES:
        recent_words = {w for p in history[max(0, n - word_gap):] for w in p}
        recent_links = {l for p in history[max(0, n - link_gap):] for l in zip(p, p[1:])}
        bw = lambda w: w in recent_words or usage[w] >= word_cap
        bl = lambda a, b: (a, b) in recent_links or link_usage[(a, b)] >= link_cap
        for _ in range(250):
            c = random_chain(g, rng, diff, usage, bw, bl)
            if c and c not in existing and c not in banned_chains and valid(g, diff, c):
                return c
        # Fallback: unconstrained samples filtered by the same rules.
        for _ in range(1500):
            c = random_chain(g, rng, diff)
            if c and c not in existing and c not in banned_chains and valid(g, diff, c)                     and not any(bw(w) for w in c) and not any(bl(a, b) for a, b in zip(c, c[1:])):
                return c
    return None


def fmt(c):
    return f"{' → '.join(c)}\n      " + ", ".join(f"{a}·{b}" for a, b in zip(c, c[1:]))


# ---------------------------------------------------------------- puzzles.js
def encode(obj):
    raw = json.dumps(obj, separators=(",", ":")).encode()
    return base64.b64encode(bytes(b ^ KEY[i % len(KEY)] for i, b in enumerate(raw))).decode()


def decode(s):
    x = base64.b64decode(s)
    return json.loads(bytes(b ^ KEY[i % len(KEY)] for i, b in enumerate(x)))


def read_puzzles():
    if not PUZZLES_JS.exists():
        return []
    m = re.search(r'data:\s*"([^"]+)"', PUZZLES_JS.read_text(encoding="utf-8"))
    return decode(m.group(1)) if m else []


def write_puzzles(puzzles):
    PUZZLES_JS.write_text(
        "// Links puzzles, lightly obfuscated so a glance at the source won't spoil answers.\n"
        "// Generated by tools/generate.py -- do not edit by hand.\n"
        f'window.LINKS_DATA = {{ launch: "{LAUNCH}", count: {len(puzzles)}, '
        f'data: "{encode(puzzles)}" }};\n', encoding="utf-8")


def schedule(start, n):
    launch = dt.date.fromisoformat(LAUNCH)
    return [DAY_DIFF[(launch + dt.timedelta(days=start + i)).weekday()] for i in range(n)]


def assemble(g, start, count, rng, prior, banned_chains):
    """Build `count` puzzles day by day, continuing after the `prior` ones."""
    usage, link_usage = defaultdict(int), defaultdict(int)
    history = [tuple(p["w"]) for p in prior]
    for p in history:
        for w in p:
            usage[w] += 1
        for l in zip(p, p[1:]):
            link_usage[l] += 1
    existing = set(history)
    out = []
    for d in schedule(start, count):
        c = build_day(g, d, rng, history, usage, link_usage, existing, banned_chains)
        if not c:
            print(f"WARNING: stopped after {len(out)} puzzles (no {d} chain fits)", file=sys.stderr)
            break
        out.append({"w": list(c), "d": d})
        history.append(c)
        existing.add(c)
        for w in c:
            usage[w] += 1
        for l in zip(c, c[1:]):
            link_usage[l] += 1
    return out


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else "samples"

    def opt(name, default):
        return int(args[args.index(name) + 1]) if name in args else default

    edges, problems = load_graph()
    for p in problems:
        print("CHECK:", p, file=sys.stderr)
    banned_links, banned_chains = load_rejected()
    g = Graph(edges, banned_links)
    print(f"{len(edges)} known links; {len(g.edges)} usable", file=sys.stderr)

    if cmd == "samples":
        n = opt("--n", 0)
        rng = random.Random(opt("--seed", SEED))
        history, usage, lu = [], defaultdict(int), defaultdict(int)
        for d, k in (("easy", n or 2), ("medium", n or 4), ("hard", n or 4)):
            print(f"\n=== {d.upper()} ===")
            for _ in range(k):
                c = build_day(g, d, rng, history, usage, lu, set(history), banned_chains)
                if not c:
                    break
                history.append(c)
                for w in c:
                    usage[w] += 1
                print(fmt(c))
    elif cmd == "build":
        rng = random.Random(opt("--seed", SEED))
        puzzles = assemble(g, 0, opt("--count", 400), rng, [], banned_chains)
        write_puzzles(puzzles)
        print(f"wrote {len(puzzles)} puzzles to puzzles.js")
    elif cmd == "extend":
        prior = read_puzzles()
        rng = random.Random(opt("--seed", SEED + len(prior)))
        new = assemble(g, len(prior), opt("--count", 100), rng, prior, banned_chains)
        write_puzzles(prior + new)
        print(f"added {len(new)} puzzles (total {len(prior) + len(new)})")
    elif cmd == "show":
        ps, launch = read_puzzles(), dt.date.fromisoformat(LAUNCH)
        start = opt("--from", 1)
        for i in range(start - 1, min(len(ps), start - 1 + opt("--n", len(ps)))):
            day = launch + dt.timedelta(days=i)
            print(f"#{i + 1} {day} {day:%a} {ps[i]['d']:6} {fmt(ps[i]['w'])}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
