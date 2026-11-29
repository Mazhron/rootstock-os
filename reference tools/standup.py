"""THE STANDUP DIGEST (TOKEN_IDEAS idea 7, APPROVED by the CEO 2026-09-02:
"this goes along with my rules of creating a script for everything").

Replaces the manager reading every handoff note and changelog wholesale after
a pull: prints a ~20-line digest - recent commits, the newest WS-note
headlines, the tail of every history ledger, and the open roadmap index. The
manager reads THIS, then opens full notes only where the digest points.

Usage:  python tools/standup.py [--commits N] [--no-usage] [--selftest]   (default 2)

THE DIGEST DIET (the CEO 2026-09-14, "the most important pieces are context
and efficiency. As long as there is no loss there, I'm happy"): the digest
is the largest fixed load at session start, so it prints only what the
manager acts on. THE LOSS TEST: a line leaves the digest only when it is a
duplicate of another block, or carries no verdict and is one `tail -1`
away by a path the digest already prints. THE LAST EXCHANGE and WHERE WE
LEFT OFF are never cut. LEDGER TAILS prints a ledger's newest line in full
only when it carries a verdict (CHECK, FAIL, RED, STALE, WARN, UNSYNCED,
a cliff) or is newer than the previous standup (digest_size.txt's last
line); the rest collapse to name + date on shared lines; ledgers another
block already shows are skipped. Commits default to 2; RECENT DAYS prints
each day's first clause. THE FOURTH TRIM (2026-09-29, the proposal law):
a no-verdict ledger line stamped inside THE LAST EXCHANGE's window was
written by the exchange the digest already replays verbatim, so it
collapses to `name date ^exchange`; THE LOOP groups the run_all groups
that share a last-run stamp on one line; the auto "changelog: export"
commits are skipped (git log has them). THE SIXTH TRIM (2026-10-31): the
day file's copy of the exchange is now written in the whole-turn shape
(a THE LAST EXCHANGE: label, then the CEO: / The manager: paragraphs)
and the quote-shape filter let it print under the verbatim block, a
duplicate under the loss test; diet_exchange_copy drops either shape
when the transcript replayed it, and the "omitted here" line prints
only when something was dropped. THE SEVENTH TRIM (2026-11-03): a verdict
word followed by a zero count ("WARN 0 | FAIL 0", the security audit's
all-clear shape) is a count, not a verdict; the 11-02 audit line (450
bytes) printed in full at every standup for two days on that match, one
`tail -1` away. has_verdict blanks the zero counts before it looks.
THE EIGHTH TRIM (2026-11-06, the day the harness's 10,000-char injection
cap was measured; LESSONS.md "A hook injection past 10,000 characters"):
a commit subject prints its first 160 chars (git log has the rest); a
verdict sentence two ledgers carry (output_shape.txt and its _runs twin)
prints once, the shorter line collapsing to `name date =other`; a verdict
older than the previous standup AND older than seven days collapses to
`name date VERDICT` on the quiet lines - the verdict stays visible, the
body is one `tail -1` away; and the session_start header lost the dated
quotes it carried (they live in HOOKS_METHOD.md).
THE NINTH TRIM (2026-11-07, the loss test on a 14.5k digest): the quiet
ledger lines keep only the names that carry a word (a verdict, `ok`,
`=other`); the plain `name date` and `^exchange` names collapse to a
count, ls docs/history/ names them and `tail -1` dates them; the
default commits shown drop 3 to 2 (the version line stays); a roadmap
entry over 150 chars prints id + first clause + a short last clause
(NEXT_STEPS.md has the rest). The delivery itself is
the hook's: past the cap it parks whole sections in a named file (THE
CAP SPLIT, tools/hooks/session_start.py); this script prints the whole
digest and digest_size.txt measures the whole, as before.

THE BUDGET (the CEO 2026-09-10, TOKEN_IDEAS 20): the digest refreshes the
usage sheet silently (tools/usage_report.py --quiet, incremental, ~2 s)
and prints the tail of docs/history/usage_daily.txt - yesterday's and
today's weighted spend judged against the previous 7 active days, with
the verdict. --no-usage skips the refresh (no transcripts, no time).

PURPOSE: Prints the post pull standup digest: the last exchange mined from
  harness transcripts (the folders named for the repo root or the folder
  above it, and any carrying the repo name), the day file's WHERE WE LEFT
  OFF, the usage budget
  line, THE LOOP (each run_all group's age), ledger trend proposals, version
  and recent commits, ROOTSTOCK UPDATES (since kit v1.70: runs the
  rootstock_update_check.py --brief that sits beside this script, 45 s cap,
  output cut to head 45 + tail 14 lines when over 60, skipped silently when the file is absent; it only
  reports), THE CORE (check_claude_md.py's OK/WARN line, run as a
  subprocess so the owner sees the core's size every session), WS notes
  from docs/index/notes.md, ledger tails, the open roadmap index (since kit
  v1.67 each line ends with the days since the item was last touched and
  STALE at 14 or more; modes key roadmap_age, default true), and OPEN
  QUESTIONS TO THE OWNER. Two of its blocks run a script that writes: the
  budget line runs tools/usage_report.py --quiet (the usage sheet and its
  cache are rewritten) and the proposals run tools/ledger_trends.py (one
  line appended to docs/history/proposal_runs.txt when the proposals
  changed). The version line reads project.godot until that block is
  adapted to the project.
INTENT: the CEO 2026-09-02: 'this goes along with my rules of creating a
  script for everything.'

Search keys: standup, pull digest, rootstock updates section, update search on, session start, catch-up, the budget,
weighted spend, digest diet, loss test, quiet ledgers, eighth trim, stale
verdict, commit cap, cap split. See also: TOKEN_IDEAS.md ideas 7 + 20; docs/history/
ledgers; NEXT_STEPS.md; tools/usage_report.py (the daily line).
See also: TOKEN_IDEAS.md ideas 7 and 20; docs/history ledgers;
  NEXT_STEPS.md; tools/usage_report.py (the daily line);
  tools/ledger_trends.py (the proposals block).
"""
import argparse
import datetime
import glob
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sh(args):
    try:
        return subprocess.run(args, cwd=ROOT, capture_output=True, text=True,
                              timeout=60).stdout.strip()
    except OSError:
        return ""  # tool missing (e.g. no git) - sections degrade, not crash


def _slug(path):
    """Claude Code names its per-project transcript folder by slugging the
    launch directory (every non-alphanumeric char -> '-')."""
    return re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(path)).lower()


def _transcript_files():
    """Top-level session transcripts for THIS project, newest first.
    Matches the slug of the repo root, its parent (Claude Code may be
    launched from either), or any folder containing the repo name."""
    base = os.path.join(os.path.expanduser("~"), ".claude", "projects")
    if not os.path.isdir(base):
        return []
    wanted = {_slug(ROOT), _slug(os.path.dirname(ROOT))}
    repo_slug = re.sub(r"[^A-Za-z0-9]", "-", os.path.basename(ROOT)).lower()
    dirs = []
    for d in os.listdir(base):
        full = os.path.join(base, d)
        if not os.path.isdir(full):
            continue
        dl = d.lower()
        if dl in wanted or repo_slug in dl:
            dirs.append(full)
    files = []
    for d in dirs:
        files += glob.glob(os.path.join(d, "*.jsonl"))
    return sorted(files, key=os.path.getmtime, reverse=True)


def _local_stamp(ts):
    import datetime
    try:
        dt = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt.astimezone().strftime("%Y-%m-%d %H:%M")
    except (ValueError, AttributeError):
        return ts or "?"


_CAP = 2000  # chars replayed per side (was 8000; the safeguard fix, 2026-11-03 PM); the full text stays in the transcript

# THE PASTE UNWRAP (2026-10-06): a prompt the owner pastes into the chat box
# arrives as <pasted_content id="..."> ... </pasted_content id="..."> and so
# starts with "<" exactly like a harness wrapper. Dropping it left the build
# session with no human prompt at all, and the digest replayed the PREVIOUS
# session's exchange - stale, the one loss the diet forbids. The tags go,
# the words stay; the wrapper filter below then sees the human's text.
_PASTE_RE = re.compile(r"</?pasted_content\b[^>]*>")


def unwrap_paste(txt):
    """Strip <pasted_content ...> wrappers; everything else is untouched."""
    return _PASTE_RE.sub("", txt or "")



def _mine_exchange(path):
    """One transcript -> (asst_ts, user_ts, user_txt, imgs, asst_txt) for the
    final user-prompt -> assistant-text-reply pair, or None."""
    events = []
    try:
        fh = open(path, encoding="utf-8")
    except OSError:
        return None
    with fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            typ = rec.get("type")
            if typ not in ("user", "assistant") or rec.get("isSidechain") \
                    or rec.get("isMeta"):
                continue
            content = (rec.get("message") or {}).get("content")
            if typ == "user":
                if isinstance(content, str):
                    txt, imgs = content, 0
                else:
                    blocks = [b for b in (content or []) if isinstance(b, dict)]
                    if any(b.get("type") == "tool_result" for b in blocks):
                        continue  # tool output, not the human typing
                    txt = "\n".join(b.get("text", "") for b in blocks
                                    if b.get("type") == "text")
                    imgs = sum(1 for b in blocks if b.get("type") == "image")
                txt = unwrap_paste(txt)
                s = txt.strip()
                if s.startswith("<") or s.startswith("Caveat:"):
                    continue  # harness command wrappers, not the human
                if not s and not imgs:
                    continue
                events.append((rec.get("timestamp", ""), "user", txt, imgs))
            else:
                txt = "\n".join(b.get("text", "") for b in (content or [])
                                if isinstance(b, dict)
                                and b.get("type") == "text")
                if txt.strip():
                    events.append((rec.get("timestamp", ""), "asst", txt, 0))
    return final_pair(events)


_RELAY_HEADS = ("THE LAST EXCHANGE", "LAST PROMPT", "LAST RESPONSE")


def strip_nested_relay(text):
    """THE RELAY NEVER NESTS (the CEO, 2026-11-03 PM): a manager reply that
    opened a session carries its own relay of the previous exchange; mining
    that reply and relaying it again nests the quote one level deeper each
    session (the 11-03 day file held three levels). Those relay blocks (a
    THE LAST EXCHANGE / LAST PROMPT / LAST RESPONSE head and the `>` lines
    under it) are dropped from the mined response; the rest is kept."""
    kept, dropping = [], False
    for ln in (text or "").splitlines():
        s = ln.strip().lstrip("> ").strip("*# ").upper()
        if any(h in s for h in _RELAY_HEADS):
            dropping = True
            continue
        if dropping and (ln.strip().startswith(">") or not ln.strip()):
            continue
        dropping = False
        kept.append(ln)
    return "\n".join(kept).strip()


def final_pair(events):
    """(asst_ts, user_ts, user_txt, imgs, asst_txt) for the final human
    prompt and the FINAL TEXT SEGMENT of the turn that answered it, or None.

    THE FINAL-SEGMENT RULE (the CEO, 2026-11-03 PM, reverting the morning's
    whole-turn rule): the final message of a turn is the one written to
    stand alone; the segments before it are working narration between tool
    calls. Replaying that narration verbatim, nested one level deeper per
    session, is what the safeguard reads as reasoning extraction and it
    stopped three sessions on 11-03. The final segment is the reply; any
    relay nested inside it is stripped (strip_nested_relay)."""
    ai = next((i for i in range(len(events) - 1, -1, -1)
               if events[i][1] == "asst"), None)
    if ai is None:
        return None
    ui = next((i for i in range(ai - 1, -1, -1)
               if events[i][1] == "user"), None)
    if ui is None:
        return None
    u, a = events[ui], events[ai]
    if u[2].strip().lower().lstrip("/") == "standup":
        return None  # that's THIS session invoking standup - not an exchange
    return (a[0], u[0], u[2], u[3], strip_nested_relay(a[2]))


def print_last_exchange():
    # THE LAST EXCHANGE comes from the HARNESS TRANSCRIPT, not the day file
    # (the CEO's third ruling on this, 2026-09-03 PM3): the day-file copy is
    # only as fresh as the last checkpoint, and twice now the exchange
    # replayed stale or condensed. The transcript on disk is ground truth -
    # every prompt and reply, word for word, written by the harness itself.
    # Standup replays the final pair verbatim; nothing depends on manager
    # discipline anymore.
    best = None
    best_file = None
    for path in _transcript_files()[:8]:
        got = _mine_exchange(path)
        if got and (best is None or got[0] > best[0]):
            best, best_file = got, path
    if not best:
        print("== THE LAST EXCHANGE: no harness transcripts found - falling "
              "back to the day file's WHERE WE LEFT OFF below.")
        return None
    asst_ts, user_ts, user_txt, imgs, asst_txt = best
    sess = os.path.basename(best_file).split(".")[0][:8]
    print("== THE LAST EXCHANGE (harness transcript = ground truth; "
          "session %s)" % sess)
    print("  USER'S LAST PROMPT (verbatim, %s):" % _local_stamp(user_ts))
    body = user_txt.strip() or "(no text)"
    if len(body) > _CAP:
        body = body[:_CAP] + "\n[truncated - full text in the transcript]"
    for ln in body.splitlines():
        print("  > " + ln)
    if imgs:
        print("  > [+ %d image attachment(s)]" % imgs)
    print("  MANAGER'S LAST RESPONSE (verbatim, %s):" % _local_stamp(asst_ts))
    body = asst_txt.strip()
    if len(body) > _CAP:
        body = body[:_CAP] + "\n[truncated - full text in the transcript]"
    for ln in body.splitlines():
        print("  > " + ln)
    # THE FOURTH TRIM: the window a ledger line must fall in to count as
    # written by this exchange (tails_plan collapses those - a duplicate).
    return (_local_stamp(user_ts), _local_stamp(asst_ts))


def print_budget():
    """THE BUDGET: refresh the usage sheet quietly, then the daily line's
    tail - each day's weighted spend vs the previous 7 active days. A
    missing script or transcript set degrades to one line, never a crash."""
    script = os.path.join(ROOT, "tools", "usage_report.py")
    daily = os.path.join(ROOT, "docs", "history", "usage_daily.txt")
    if not os.path.isfile(script):
        return

    try:
        subprocess.run([sys.executable, script, "--quiet"], cwd=ROOT,
                       capture_output=True, text=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired):
        pass
    print("== THE BUDGET (weighted tokens = what counts against the plan; "
          "each day vs the previous 7 active days - usage_daily.txt tail)")
    try:
        with open(daily, encoding="utf-8") as fh:
            lines = [ln.rstrip() for ln in fh if ln.strip()]
    except OSError:
        print("  (no usage_daily.txt yet - run tools/usage_report.py)")
        return
    header = [ln for ln in lines if ln.startswith("#")]
    body = [ln for ln in lines if not ln.startswith("#")]
    if header:
        print("  " + header[-1].lstrip("# "))
    # THE SIXTH TRIM (2026-10-26, the loss test): the previous day's line
    # prints only when it carries a verdict; otherwise it is one tail away
    # in the ledger the header names, and today's line carries the trend.
    shown = body[-2:] if len(body) > 1 and has_verdict(body[-2]) else body[-1:]
    for ln in shown:
        print("  " + ln)
    if any("CHECK:" in ln for ln in shown):
        print("  manager: a CHECK verdict names what went wrong - relay it verbatim.")


def print_open_questions():
    """THE OPEN QUESTIONS block (the CEO's ruling 2026-09-14): open ones,
    oldest first, so a question waiting on the owner never scrolls off a
    ledger nobody rereads. Silent on any failure - never blocks standup."""
    try:
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import open_questions
        ages = open_questions.open_rows()
    except Exception:
        print("== OPEN QUESTIONS TO THE OWNER (unavailable)")
        return
    oldest = ages[0][0] if ages else 0
    print("== OPEN QUESTIONS TO THE OWNER (%d open, oldest %s d)" % (len(ages), oldest))
    for age, r in ages:
        print("  %s | %sd | %s" % (r["id"], age if age >= 0 else "?", r["question"]))


# THE LOOP LAW (the CEO's ruling: "Any script that should be run multiple
# times must be called by the main looping script; every action, every
# standup"). Fixed list matching tools/run_all.py's GROUPS keys (check,
# regen, tests, metrics, probes, builds, session) - a plain list rather
# than importing run_all.py, which would run its module-level code.
LOOP_GROUPS = ["check", "regen", "tests", "metrics", "probes", "builds", "session"]


def print_loop():
    """THE LOOP block: last run per run_all group, from loop_runs.txt
    (`date time | ws | group | seconds | result`, written by run_all.py)."""
    import datetime
    print("== THE LOOP (run_all groups, from loop_runs.txt)")
    latest = {}
    path = os.path.join(ROOT, "docs", "history", "loop_runs.txt")
    try:
        with open(path, encoding="utf-8") as fh:
            for ln in fh:
                ln = ln.strip()
                if not ln or ln.startswith("#"):
                    continue
                parts = [p.strip() for p in ln.split("|")]
                if len(parts) < 3:
                    continue
                latest[parts[2]] = parts[0]
    except OSError:
        pass
    for row in loop_rows(latest, datetime.datetime.now()):
        print("  " + row)


def loop_rows(latest, now):
    """THE FOURTH TRIM (2026-09-29): the run_all groups that share a last-run
    stamp print on one line (`check, regen | last run ... | 0 d`), in
    LOOP_GROUPS order of first appearance; the never-run groups share the
    last line."""
    import datetime
    order, members = [], {}
    for g in LOOP_GROUPS:
        when = latest.get(g) or "never"
        if when not in members:
            order.append(when)
            members[when] = []
        members[when].append(g)
    rows = []
    for when in sorted(order, key=lambda w: w == "never"):  # never-run last
        names = ", ".join(members[when])
        if when == "never":
            rows.append("%s | never" % names)
            continue
        try:
            dt = datetime.datetime.strptime(when, "%Y-%m-%d %H:%M")
            rows.append("%s | last run %s | %d d" % (names, when, (now - dt).days))
        except ValueError:
            rows.append("%s | last run %s" % (names, when))
    return rows


# ---- THE DIGEST DIET helpers (pure; covered by --selftest) -----------------

# Ledgers another digest block already prints in full (THE BUDGET, THE LOOP,
# PROPOSALS, OPEN QUESTIONS, RECENT DAYS) or that only summarize a *_runs
# sibling printed on the same list. One `tail -1` away, never lost.
SHOWN_ELSEWHERE = {
    "usage_daily.txt", "loop_runs.txt", "proposal_runs.txt", "open_questions.txt",
    "days_index.txt", "wiki_heat.txt", "wiki_links.txt", "big_reads.txt",
    "intent_metrics.txt", "usage_metrics.txt", "cache_misses.txt", "core_diet.txt",
    "ledger_heads.txt",
}
# THE FIFTH TRIM (2026-09-29): a trailing word boundary, so a constant name such
# as WARN_TOKENS in a ledger's prose is not a verdict; the readme_audit line
# (600 bytes, 01:37) printed in full on that false match.
# THE SIXTH TRIM (2026-10-26, the loss test): a zero count ("WARN 0 | FAIL 0")
# is an all-clear, not a verdict (the security_audit line, 400 bytes, printed
# in full for a month on it); and a full line is capped at TAIL_CAP bytes with
# the ledger named for the rest (the systems_audit narrative, 1.7k bytes).
TAIL_CAP = 600
_VERDICT = re.compile(r"\b(CHECK|FAIL|STALE|WARN|UNSYNCED|ERROR|STALL|MISSING)\b(?! 0\b)|\bRED [1-9]|\bmissing required: (?!none)")
_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})(?: (\d{2}:\d{2}))?")  # first date in the line


STALE_VERDICT_DAYS = 7   # THE EIGHTH TRIM: a verdict this old and already shown collapses to its word
COMMIT_CAP = 160         # THE EIGHTH TRIM: a commit subject's first 160 chars; git log has the rest


def commit_line(line, cap=COMMIT_CAP):
    """A long commit subject prints its head and says where the rest is."""
    if len(line) <= cap:
        return line
    return line[:cap].rstrip() + " ... [git log]"


def verdict_word(line):
    """The first verdict token of a line ('FAIL', 'CHECK', 'RED 2'), else ''."""
    m = _VERDICT.search(_ZERO_COUNT.sub("", line))
    return m.group(0) if m else ""


def _days_old(stamp, today):
    try:
        d = datetime.date.fromisoformat(stamp[:10])
    except ValueError:
        return None
    return (today - d).days


def dedupe_verdicts(full):
    """THE EIGHTH TRIM: when the verdict sentence of one full line (from its
    verdict word to the end) sits inside another full line of a different
    ledger, the shorter line is a duplicate: it leaves `full` and comes back
    as a quiet entry 'name date =other'. Returns (full, quiet_extra)."""
    kept, extra = [], []
    for name, line in full:
        blanked = _ZERO_COUNT.sub("", line)
        m = _VERDICT.search(blanked)
        sentence = blanked[m.start():].strip() if m else ""
        twin = None
        if len(sentence) >= 20:
            for other, oline in full:
                if other != name and len(oline) > len(line) and sentence in _ZERO_COUNT.sub("", oline):
                    twin = other
                    break
        if twin:
            st = line_stamp(line)
            short = name[:-4] if name.endswith(".txt") else name
            extra.append("%s %s =%s" % (short, st[5:10] if st else "-",
                                       twin[:-4] if twin.endswith(".txt") else twin))
        else:
            kept.append((name, line))
    return kept, extra


def cap_tail(name, line, cap=TAIL_CAP):
    """A full ledger line longer than `cap` prints its head and names the
    ledger for the rest (the loss test: the rest stays one tail -1 away)."""
    if len(line) <= cap:
        return line
    return "%s ... [+%d bytes: tail -1 docs/history/%s]" % (line[:cap].rstrip(), len(line) - cap, name)


# THE SEVENTH TRIM (2026-11-03): "WARN 0" or "FAIL 0" is a count of nothing,
# not a verdict; blanked before the verdict words are looked for.
_ZERO_COUNT = re.compile(r"\b(FAIL|WARN|ERROR|MISSING|STALE)\s+0\b")


def has_verdict(line):
    """True when a ledger line carries something the manager must see."""
    return bool(_VERDICT.search(_ZERO_COUNT.sub("", line)))


def line_stamp(line):
    """'YYYY-MM-DD HH:MM' (or 'YYYY-MM-DD'): the first date in the line's head, else ''."""
    m = _DATE.search(line[:80])
    if not m:
        return ""
    return m.group(1) + (" " + m.group(2) if m.group(2) else "")


def last_standup_stamp(ledger_text):
    """The previous standup's 'YYYY-MM-DD HH:MM' from digest_size.txt, else ''."""
    for ln in reversed(ledger_text.splitlines()):
        st = line_stamp(ln)
        if st:
            return st
    return ""


def in_window(stamp, window):
    """True when 'YYYY-MM-DD HH:MM' `stamp` lies inside (first, last), both
    inclusive, minute granularity; a bare date never does."""
    return bool(window and stamp and len(stamp) > 10
                and window[0] <= stamp <= window[1])


def tails_plan(ledgers, since, window=None, today=None):
    """ledgers: [(name, newest_line[, previous_line])] -> (full: [(name, line)],
    quiet: [name date]). Full when the line has a verdict or is newer than
    `since`; quiet otherwise. THE REPEATED ALL-CLEAR (2026-09-29, the second
    trim, the loss test): a new line that only says all is well, after a
    previous line that said the same, duplicates it - it collapses to
    'name date ok' and stays one `tail -1` away. THE EXCHANGE WINDOW (the
    fourth trim, same day): `window` = (user stamp, assistant stamp) of THE
    LAST EXCHANGE; a no-verdict line stamped inside it was written by that
    exchange, which the digest replays verbatim above - a duplicate, so it
    collapses to 'name date ^exchange'."""
    full, quiet = [], []
    today = today or datetime.date.today()
    for row in ledgers:
        name, line = row[0], row[1]
        prev = row[2] if len(row) > 2 else ""
        if name in SHOWN_ELSEWHERE:
            continue
        st = line_stamp(line)
        short = name[:-4] if name.endswith(".txt") else name
        if has_verdict(line):
            age = _days_old(st, today) if st else None
            # THE EIGHTH TRIM: shown at an earlier standup and older than a
            # week - the verdict word stays on the quiet lines, the body is
            # one `tail -1` away. A line with no stamp cannot be judged old.
            if (st and since and st <= since and age is not None
                    and age > STALE_VERDICT_DAYS):
                quiet.append("%s %s %s" % (short, st[5:10], verdict_word(line)))
            else:
                full.append((name, line))
        elif st and since and st > since:
            if in_window(st, window):
                quiet.append("%s %s ^exchange" % (short, st[5:10]))
            elif prev and all_clear(line) and all_clear(prev):
                quiet.append("%s %s ok" % (short, st[5:10]))
            else:
                full.append((name, line))
        else:
            quiet.append("%s %s" % (short, st[5:10] if st else "-"))
    full, extra = dedupe_verdicts(full)
    quiet.extend(extra)
    return full, quiet


def compact_quiet(quiet):
    """THE NINTH TRIM: of the quiet entries keep those that carry a word after
    the date (a verdict, ok, =other); a plain `name date` or `name date
    ^exchange` is a name and a date - `ls docs/history/` has the name,
    `tail -1` the date - so those collapse to a count.
    Returns (kept, folded_count)."""
    kept, folded = [], 0
    for q in quiet:
        parts = q.split(" ")
        word = parts[2] if len(parts) > 2 else ""
        if word and word != "^exchange":
            kept.append(q)
        else:
            folded += 1
    return kept, folded


def wrap_names(names, width=96, indent="    "):
    out, cur = [], ""
    for n in names:
        piece = (", " if cur else "") + n
        if len(cur) + len(piece) > width and cur:
            out.append(indent + cur)
            cur = n
        else:
            cur += piece
    if cur:
        out.append(indent + cur)
    return out


_ALL_CLEAR = re.compile(r"\b(PASS|clean|ok|none|OK|WRITTEN|already checkpointed|no verdict)\b")


def keep_commit(line):
    """THE FOURTH TRIM: the auto 'changelog: export vX (n changes)' commits
    carry no context the version line lacks; git log has them."""
    return not re.search(r"\bchangelog: export\b", line)


def all_clear(line):
    """True when a ledger line says only that nothing is wrong."""
    return bool(_ALL_CLEAR.search(line)) and not has_verdict(line)


def _mode(key, default):
    """One switch from THE MODES FILE (.claude/rootstock_modes.json). A missing
    file or key, or a parse error, means the default (the new way)."""
    try:
        with open(os.path.join(ROOT, ".claude", "rootstock_modes.json"), encoding="utf-8") as fh:
            value = json.load(fh).get(key, default)
        return default if value is None else value
    except Exception:
        return default


ROADMAP_STALE_DAYS = 14   # an open roadmap item untouched this many days prints STALE
_NS_ID = re.compile(r"\[(NS-[^\]]+)\]")
_NS_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def roadmap_ages(text, today):
    """{item id: whole days from the item's NEWEST date to today}. The newest
    date is the latest YYYY-MM-DD in the item's INDEX line or in the
    `- proposed:` and `- changes:` lines of its `## [NS-n]` section (to the
    next `## `). An item with no date is left out."""
    newest = {}

    def note(item, chunk):
        for m in _NS_DATE.findall(chunk):
            try:
                d = datetime.date.fromisoformat(m)
            except ValueError:
                continue
            if item not in newest or d > newest[item]:
                newest[item] = d
    section = None
    for ln in text.splitlines():
        m = _NS_ID.search(ln)
        if ln.startswith("- [NS-") and m:
            note(m.group(1), ln)
        elif ln.startswith("## "):
            section = m.group(1) if m else None
        elif section and (ln.startswith("- proposed:") or ln.startswith("- changes:")):
            note(section, ln)
    return {k: (today - v).days for k, v in newest.items()}


def roadmap_suffix(item, ages):
    """' | N d' (' | N d STALE' at or past ROADMAP_STALE_DAYS); '' with no date."""
    if item not in ages:
        return ""
    n = ages[item]
    return " | %d d%s" % (n, " STALE" if n >= ROADMAP_STALE_DAYS else "")


def roadmap_block(ns_text, today, show_age):
    """The OPEN ROADMAP section as a list of lines: the heading, then one
    line per open item. show_age False is the old way, byte for byte: no
    ages are computed and no line carries a suffix."""
    out = ["== OPEN ROADMAP (NEXT_STEPS.md; a long entry prints first clause ... last clause%s)"
           % ("; N d = days since the item was last touched, STALE past %d" % ROADMAP_STALE_DAYS
              if show_age else "")]
    ns_ages = roadmap_ages(ns_text, today) if show_age else {}
    for ln in ns_text.splitlines(True):
        if ln.startswith("- [NS-"):
            m = _NS_ID.search(ln)
            suffix = roadmap_suffix(m.group(1), ns_ages) if (show_age and m) else ""
            out.append("  " + roadmap_line(ln, cap=150, head_cap=80, tail_cap=80).rstrip("\n") + suffix)
    return out


def roadmap_line(line, cap=200, head_cap=110, tail_cap=130):
    """THE DIGEST DIET (2026-09-29, the second trim): a roadmap line longer
    than `cap` prints as its first clause and its last clause (the NEXT /
    status clause), joined by ' ... '; the whole line stays in NEXT_STEPS.md,
    and WHERE WE LEFT OFF carries the next step in full."""
    line = line.strip()
    if len(line) <= cap:
        return line
    m = re.match(r"(- \[NS-\d+\]\s*)(.*)", line, flags=re.S)
    prefix, body = (m.group(1), m.group(2)) if m else ("", line)
    head = re.split(r";| \(", body, maxsplit=1)[0].strip().rstrip(",:")
    if len(head) > head_cap:
        head = head[:head_cap].rstrip() + "..."
    nxt = body.rfind("NEXT")
    if nxt > 0:
        tail = body[nxt:]
    elif ";" in body:
        tail = body.rsplit(";", 1)[-1].strip()
    else:  # one long clause: the head alone, the file has the rest
        return line[:cap].rstrip() + "..."
    if len(tail) > tail_cap:
        tail = tail[:tail_cap].rstrip() + "..."
    if tail.startswith(head):
        return prefix + tail
    return "%s%s ... %s" % (prefix, head, tail)


def first_clause(summary, cap=150):
    """A days_index summary's first clause: up to the first ';' or ' then ',
    capped; the full line stays in days_index.txt."""
    cut = re.split(r";| then |\. ", summary, maxsplit=1)[0].strip().rstrip(",:")
    return cut if len(cut) <= cap else cut[:cap].rstrip() + "..."


# The first head is the shape the origin project's own day files carry; a
# new project's checkpoint writes USER'S LAST PROMPT (skills/checkpoint).
_EXCHANGE_QUOTE_HEADS = ("MAZHRON'S LAST PROMPT", "MANAGER'S LAST RESPONSE",
                         "USER'S LAST PROMPT")
_LABEL = re.compile(r"^[A-Z][A-Z0-9 /'-]{3,}:")  # STATE:, OPEN QUEUE / NEXT LIKELY:


def diet_exchange_copy(lines, replayed):
    """THE SIXTH TRIM (2026-10-31): the day file's WHERE WE LEFT OFF carries
    its own copy of the exchange; when the transcript block above replayed
    it verbatim, the copy is a duplicate under the loss test. Two shapes:
    the quote shape (a MAZHRON'S LAST PROMPT / MANAGER'S LAST RESPONSE /
    USER'S LAST PROMPT head and its `>` lines) and the whole-turn shape
    (a THE LAST EXCHANGE: label, then the CEO: / The manager: paragraphs
    up to the next ALL-CAPS label or the section's end). Returns (kept,
    dropped); without a replay nothing is dropped."""
    if not replayed:
        return list(lines), False
    kept, dropped, quoting, in_block = [], False, False, False
    for ln in lines:
        s = ln.strip()
        if s.startswith(_EXCHANGE_QUOTE_HEADS):
            quoting, dropped = True, True
            continue
        if quoting and (s.startswith(">") or s == ""):
            continue
        quoting = False
        if s.startswith("THE LAST EXCHANGE"):
            in_block, dropped = True, True
            continue
        if in_block:
            if _LABEL.match(s):
                in_block = False
            else:
                continue
        kept.append(ln)
    while kept and not kept[-1].strip():
        kept.pop()
    return kept, dropped


def cap_lines(text, limit=60):
    """-> the update section's lines, capped at the head AND the tail (pure):
    all of them when there are at most `limit`, else the first 45, one
    `... N more line(s)` line, then the last 14, so the POLICY line and the
    pointer line the checker ends with are never cut."""
    lines = text.splitlines()
    if len(lines) <= limit:
        return lines
    head, tail = 45, 14
    cut = len(lines) - head - tail
    return (lines[:head]
            + ["  ... %d more line(s): python tools/rootstock_update_check.py --force" % cut]
            + lines[-tail:])


def print_rootstock_updates():
    """ROOTSTOCK UPDATES (kit v1.70): run the update checker (--brief) that
    sits in this script's own folder and print its report, capped head and
    tail. Prints nothing when the checker is not there; never raises (any
    failure is one skipped line); the checker only reports."""
    here = os.path.dirname(os.path.abspath(__file__))
    script = os.path.join(here, "rootstock_update_check.py")
    if not os.path.isfile(script):
        return
    try:
        res = subprocess.run([sys.executable, script, "--brief"], cwd=ROOT,
                             capture_output=True, encoding="utf-8",
                             errors="replace", timeout=45)
        if res.returncode != 0:
            raise RuntimeError("exit %d" % res.returncode)
        out = res.stdout.strip()
        lines = out.splitlines()
        print("== ROOTSTOCK UPDATES (the search is on by default since kit v1.70; "
              "the stamp's updates word turns it off: never)")
        if len(lines) == 1 and (lines[0].startswith("ROOTSTOCK CHECK: last checked")
                                or "policy is 'never'" in lines[0]):
            print("  " + lines[0])
            return
        for ln in cap_lines(out):
            print("  " + ln)
    except subprocess.TimeoutExpired:
        print("== ROOTSTOCK UPDATES (check skipped: timed out after 45 s)")
    except Exception as e:  # noqa: BLE001 - the digest never crashes on a check
        print("== ROOTSTOCK UPDATES (check skipped: %s)" % e)


def selftest():
    fails = []

    def check(name, cond):
        print(("PASS  " if cond else "FAIL  ") + name)
        if not cond:
            fails.append(name)
    check("CHECK is a verdict", has_verdict("2026-09-14 | WS1 | CHECK: spend +229%"))
    check("PASS clean is not", not has_verdict("2026-09-11 16:53 | WS2 | raingoal | 1/1 PASS"))
    check("RED 0 is not, RED 2 is", not has_verdict("| RED 0 |") and has_verdict("| RED 2 |"))
    check("WARN 0 / FAIL 0 is not, FAIL 1 is", not has_verdict("| PASS 0 | WARN 0 | FAIL 0 |") and has_verdict("| FAIL 1 |"))
    check("a long full line is capped and names its ledger", cap_tail("x_runs.txt", "v" * 700).endswith("tail -1 docs/history/x_runs.txt]") and cap_tail("x_runs.txt", "short") == "short")
    check("PROPOSE: none is not", not has_verdict("== PROPOSE: none"))
    # THE EIGHTH TRIM (2026-11-06)
    long_subject = "abcdef1 " + "word " * 60
    check("commit_line caps a long subject at 160 and names git log",
          len(commit_line(long_subject)) <= 160 + len(" ... [git log]")
          and commit_line(long_subject).endswith("[git log]") and commit_line("abc short") == "abc short")
    today = datetime.date(2026, 11, 6)
    since = "2026-11-03 10:23"
    old_fail = ("contribution_lint_runs.txt", "2026-10-13 12:42 | 1 | 1 | FAIL")
    new_fail = ("test_runs.txt", "2026-11-05 09:00 | 2 | FAIL 2")
    unstamped = ("output_shape.txt", "VERDICT: CHECK: effort high on 100% of 56 requests")
    f, q = tails_plan([old_fail, new_fail, unstamped], since, today=today)
    check("a verdict older than the last standup and a week collapses to its word on the quiet lines",
          "contribution_lint_runs 10-13 FAIL" in q and old_fail not in f)
    check("a recent verdict and an unstamped verdict stay full",
          new_fail in f and unstamped in f)
    twin = ("output_shape_runs.txt",
            "2026-11-03 10:24 | WS1 | active days 7 | CHECK: effort high on 100% of 56 requests")
    f, q = tails_plan([unstamped, twin], since, today=today)
    check("the shorter of two lines carrying one verdict sentence collapses to =other",
          twin in f and unstamped not in f and "output_shape - =output_shape_runs" in q)
    f, q = tails_plan([("a_runs.txt", "2026-11-05 | CHECK: alpha beta gamma delta"),
                       ("b_runs.txt", "2026-11-05 | CHECK: alpha beta gamma delta epsilon")],
                      since, today=today)
    check("a different verdict sentence is not a twin (prefix alone is not containment)",
          len(f) == 1 and f[0][0] == "b_runs.txt" and "a_runs 11-05 =b_runs" in q)
    check("a cliff is", has_verdict("cliffs: r8 LIFT STALL (<+5%)"))
    check("missing required: none is not", not has_verdict("20/20 present | missing required: none"))
    check("a constant name is not (WARN_TOKENS)", not has_verdict("3 WRONG applied (WARN_TOKENS 1,000 to 1,500 at two README lines"))
    check("WARN: still is", has_verdict("| WARN: 5 tool(s) changed in 30d"))
    check("line_stamp reads date+time", line_stamp("2026-09-14 16:35 | WS1 | x") == "2026-09-14 16:35")
    check("line_stamp reads a bare date", line_stamp("2026-09-14 | WS1 | x") == "2026-09-14")
    check("line_stamp empty without a date", line_stamp("files 47 | sections 687") == "")
    check("line_stamp finds a date later in the head", line_stamp("RESOLVED | I0040 | 2026-09-14 16:55 | WS1") == "2026-09-14 16:55")
    check("first_clause drops a trailing comma", first_clause("I0002 explained, then x") == "I0002 explained")
    check("last_standup_stamp takes the newest dated line",
          last_standup_stamp("# hdr\n2026-09-14 10:00 | a\n2026-09-14 16:39 | b\n") == "2026-09-14 16:39")
    full, quiet = tails_plan([("a_runs.txt", "2026-09-14 17:00 | new"),
                              ("b_runs.txt", "2026-09-10 | old | PASS"),
                              ("c_runs.txt", "2026-09-01 | FAIL"),
                              ("d_runs.txt", "2026-09-12 | FAIL"),
                              ("usage_daily.txt", "2026-09-14 | CHECK")], "2026-09-14 16:39",
                             today=datetime.date(2026, 9, 14))
    check("newer than the last standup prints in full", ("a_runs.txt", "2026-09-14 17:00 | new") in full)
    check("old and clean collapses to name + date", "b_runs 09-10" in quiet)
    # THE EIGHTH TRIM (2026-11-06): shown before and older than a week ->
    # the verdict word on the quiet lines; a verdict two days old stays full.
    check("old with a verdict older than a week collapses to its word",
          "c_runs 09-01 FAIL" in quiet and not any(n == "c_runs.txt" for n, _ in full))
    check("old with a verdict inside the week prints in full", any(n == "d_runs.txt" for n, _ in full))
    check("shown-elsewhere ledgers are skipped", not any(n == "usage_daily.txt" for n, _ in full))
    check("first_clause cuts at ';'", first_clause("Pulled WS2; then more") == "Pulled WS2")
    check("first_clause cuts at ' then '", first_clause("I0002 explained then THE AUDIT") == "I0002 explained")
    check("first_clause caps long text", first_clause("x" * 200).endswith("..."))
    check("wrap_names wraps", len(wrap_names(["n%02d 09-14" % i for i in range(30)])) > 1)
    # THE SECOND TRIM (2026-09-29): the repeated all-clear and the roadmap line.
    check("all_clear: PASS clean is", all_clear("2026-09-28 23:45 | WS1 | 139 | 0 | PASS | clean"))
    check("all_clear: a CHECK is not", not all_clear("2026-09-28 | WS1 | CHECK: spend +30%"))
    check("all_clear: numbers alone are not", not all_clear("2026-09-28 23:45 | WS1 | 15 | 2.1 | x.md (3)"))
    # THE SEVENTH TRIM (2026-11-03): a zero count is not a verdict, a nonzero one is.
    check("has_verdict: WARN 0 | FAIL 0 is a count, not a verdict",
          not has_verdict("2026-11-02 12:03 | WS1 | hand-walked only | PASS 0 | WARN 0 | FAIL 0 | prose"))
    check("has_verdict: WARN 2 still is", has_verdict("2026-11-02 12:03 | WS1 | PASS 0 | WARN 2 | FAIL 0"))
    check("all_clear: the zero-count audit line is", all_clear("2026-11-02 12:03 | WS1 | PASS 0 | WARN 0 | FAIL 0"))
    full, quiet = tails_plan([("f_runs.txt", "2026-09-28 23:45 | WS1 | PASS | clean",
                               "2026-09-28 21:02 | WS1 | PASS | clean"),
                              ("g_runs.txt", "2026-09-28 23:45 | WS1 | PASS | clean",
                               "2026-09-28 21:02 | WS1 | FAIL | 2"),
                              ("h_runs.txt", "2026-09-28 23:45 | WS1 | 15 | 2.1", "")],
                             "2026-09-28 21:02")
    check("a repeated all-clear collapses to name date ok", quiet == ["f_runs 09-28 ok"])
    check("an all-clear after a verdict prints in full", any(n == "g_runs.txt" for n, _ in full))
    check("a new line with numbers prints in full", any(n == "h_runs.txt" for n, _ in full))
    short = "- [NS-7] itch upload automation via butler (ON HOLD - the CEO 2026-08-31: holding off for now)"
    check("roadmap_line keeps a short entry whole", roadmap_line(short) == short)
    long_ = ("- [NS-30] The Everwood UI theme: wood borders BUILT 2026-09-25 (v0.99.36: five woods); "
             "wood BUTTONS BUILT (v0.99.38); the flair decals BUILT by WS2 2026-09-26; the HUD hover "
             "popups BUILT 2026-09-28 (v0.99.47); NEXT (the CEO 2026-09-28: \"add the UI to everything "
             "except the world map zone tiles\") the wood on every other still-flat surface")
    rl = roadmap_line(long_)
    check("roadmap_line keeps the id and the first clause", rl.startswith("- [NS-30] The Everwood UI theme: wood borders BUILT 2026-09-25"))
    check("roadmap_line keeps the NEXT clause", "NEXT (the CEO 2026-09-28" in rl and rl.endswith("still-flat surface"))
    check("roadmap_line drops the middle", "flair decals" not in rl and " ... " in rl)
    nonext = "- [NS-2] Vitality gates: per-run purchase (BUILT 2026-09-21 as the road; " + "x" * 150 + "; first-pass prices await the retune)"
    check("roadmap_line without NEXT keeps the last clause", roadmap_line(nonext).endswith("first-pass prices await the retune)"))
    oneclause = "- [NS-8] First-pass numbers to retune: " + "y" * 250
    check("roadmap_line caps a single long clause", roadmap_line(oneclause).endswith("...") and len(roadmap_line(oneclause)) <= 204)
    # THE FOURTH TRIM (2026-09-29): the exchange window, loop rows, commits.
    win = ("2026-09-29 10:23", "2026-09-29 10:25")
    check("in_window: inside", in_window("2026-09-29 10:24", win))
    check("in_window: the edges are inside", in_window("2026-09-29 10:23", win) and in_window("2026-09-29 10:25", win))
    check("in_window: before is not", not in_window("2026-09-29 10:22", win))
    check("in_window: a bare date is not", not in_window("2026-09-29", win))
    check("in_window: no window is not", not in_window("2026-09-29 10:24", None))
    full, quiet = tails_plan([("k_runs.txt", "2026-09-29 10:24 | WS1 | REPORT | T1 | long prose", ""),
                              ("v_runs.txt", "2026-09-29 10:24 | WS1 | FAIL | 1", ""),
                              ("n_runs.txt", "2026-09-29 09:00 | WS1 | 15 | 2.1", "")],
                             "2026-09-29 01:25", win)
    check("a line written by the exchange collapses to ^exchange", quiet == ["k_runs 09-29 ^exchange"])
    check("a verdict inside the window still prints in full", any(n == "v_runs.txt" for n, _ in full))
    check("a new line outside the window prints in full", any(n == "n_runs.txt" for n, _ in full))
    check("tails_plan without a window is unchanged",
          tails_plan([("k_runs.txt", "2026-09-29 10:24 | x", "")], "2026-09-29 01:25")[0]
          == [("k_runs.txt", "2026-09-29 10:24 | x")])
    import datetime as _dt
    now = _dt.datetime(2026, 9, 29, 12, 0)
    rows = loop_rows({"check": "2026-09-29 02:25", "regen": "2026-09-29 02:25", "metrics": "2026-09-29 02:25",
                      "session": "2026-09-29 02:25", "probes": "2026-09-28 13:39"}, now)
    check("loop_rows groups a shared stamp", rows[0] == "check, regen, metrics, session | last run 2026-09-29 02:25 | 0 d")
    check("loop_rows keeps a lone group", rows[1] == "probes | last run 2026-09-28 13:39 | 0 d")
    check("loop_rows shares one never line", rows[2] == "tests, builds | never")
    check("loop_rows: empty ledger = all never",
          loop_rows({}, now) == ["check, regen, tests, metrics, probes, builds, session | never"])
    check("keep_commit drops a changelog export", not keep_commit("140ef83c changelog: export v0.99.48-alpha (1 changes)"))
    check("keep_commit keeps a patch note", keep_commit("a0de4403 The keep-warm ping retuned on three fixes"))
    check("unwrap_paste keeps a pasted ruling",
          unwrap_paste('<pasted_content id="a198">1.) Correct, it removes</pasted_content id="a198">')
          == "1.) Correct, it removes")
    check("unwrap_paste leaves a command wrapper for the filter",
          unwrap_paste("<command-name>/clear</command-name>").startswith("<"))
    turn = [("t0", "user", "go?", 0), ("t1", "asst", "Yes, because.", 0),
            ("t2", "asst", "CHECKPOINT - safe to /clear.", 0)]
    got = final_pair(turn)
    check("final_pair replays the final text segment only",
          got[4] == "CHECKPOINT - safe to /clear.")
    check("final_pair stamps the turn at its last segment", got[0] == "t2")
    nested = ("Done.\n\n**THE LAST EXCHANGE** (session x):\n\n> **the CEO:** go\n\n"
              "> **Manager:** went\n\nState: v1\nUSER'S LAST PROMPT (verbatim):\n"
              "> hi\nNext: y")
    check("the relay never nests: a quoted exchange inside the reply is dropped",
          strip_nested_relay(nested) == "Done.\n\nState: v1\nNext: y")
    check("a reply without a relay is kept whole",
          strip_nested_relay("a\n> quoted code\nb") == "a\n> quoted code\nb")
    older = final_pair([("s0", "user", "old", 0), ("s1", "asst", "stale", 0)] + turn)
    check("final_pair starts at the final human prompt",
          older[2] == "go?" and older[4] != "stale")
    check("final_pair ignores this session's standup",
          final_pair([("t0", "user", "/standup", 0), ("t1", "asst", "x", 0)]) is None)
    day = ["STATE: v1", "", "OPEN QUEUE / NEXT LIKELY:", "1. x", "",
           "THE LAST EXCHANGE:", 'the CEO: "add it"', "The manager: done,",
           "and pushed."]
    kept, dropped = diet_exchange_copy(day, True)
    check("sixth trim drops the whole-turn exchange copy", dropped and kept == day[:4])
    kept, dropped = diet_exchange_copy(day, False)
    check("sixth trim keeps the copy without a replay", not dropped and kept == day)
    quoted = ["STATE: v1", "MAZHRON'S LAST PROMPT (verbatim):", "> add it", "",
              "MANAGER'S LAST RESPONSE (verbatim):", "> done", "NEXT: y"]
    kept, dropped = diet_exchange_copy(quoted, True)
    check("the quote shape still drops", dropped and kept == ["STATE: v1", "NEXT: y"])
    kept, dropped = diet_exchange_copy(["STATE: v1", "NEXT: y"], True)
    check("nothing to drop reports no omission", not dropped and kept == ["STATE: v1", "NEXT: y"])
    import tempfile as _tf
    _recs = [
        {"type": "user", "timestamp": "t1", "message": {"content": "the question"}},
        {"type": "assistant", "timestamp": "t2", "message": {"content": [{"type": "text", "text": "the main summary"}]}},
        {"type": "assistant", "timestamp": "t3", "message": {"content": [{"type": "tool_use", "name": "Bash"}]}},
        {"type": "user", "timestamp": "t4", "message": {"content": [{"type": "tool_result", "content": "ok"}]}},
        {"type": "assistant", "timestamp": "t5", "message": {"content": [{"type": "text", "text": "the trailing note"}]}},
    ]
    # one fixture file in the OS temp dir, rewritten each run (never deleted:
    # THE PRESERVATION LAW keeps scripts from removing anything)
    _p = os.path.join(_tf.gettempdir(), "standup_selftest_mine.jsonl")
    with open(_p, "w", encoding="utf-8") as _fh:
        for _r in _recs:
            _fh.write(json.dumps(_r) + "\n")
    _got = _mine_exchange(_p)
    # the 2026-10-30 whole-turn rule was reverted by THE FINAL-SEGMENT RULE
    # (2026-11-03 PM, the safeguard fix): the mined response is the final segment.
    check("the mined response is the final text segment (2026-11-03 PM)",
          _got is not None and _got[4] == "the trailing note" and _got[2] == "the question")
    # THE ROADMAP AGE (2026-11-27)
    ns_today = datetime.date(2026, 11, 27)
    ns_text = ("## INDEX\n\n- [NS-1] a thing (WS1 2026-11-20)\n- [NS-2] b (WS1 2026-11-01)\n- [NS-3] c (no date)\n\n"
               "## [NS-2] b\n- proposed: WS1 2026-11-01, x\n- changes: 2026-11-13 WS1, y\n\n## [NS-1] a\n- proposed: WS1 2026-11-20\n")
    ns_ages = roadmap_ages(ns_text, ns_today)
    check("roadmap age from the INDEX date alone", ns_ages.get("NS-1") == 7)
    check("a later changes date wins over the INDEX date", ns_ages.get("NS-2") == 14)
    check("roadmap STALE exactly at 14 and not at 13",
          roadmap_suffix("a", {"a": 14}) == " | 14 d STALE" and roadmap_suffix("a", {"a": 13}) == " | 13 d")
    rb_text = "- [NS-1] an item (WS1 2026-11-01)\n\n## [NS-1] an item\n- proposed: WS1 2026-11-01.\n"
    rb_day = datetime.date(2026, 11, 20)
    rb_off = roadmap_block(rb_text, rb_day, False)
    rb_on = roadmap_block(rb_text, rb_day, True)
    check("roadmap_age False prints the old heading and the bare line, through the print path",
          rb_off == ["== OPEN ROADMAP (NEXT_STEPS.md; a long entry prints first clause ... last clause)",
                     "  - [NS-1] an item (WS1 2026-11-01)"])
    check("roadmap_age True adds the heading words and the age with STALE, through the print path",
          "STALE past 14" in rb_on[0] and rb_on[1].endswith(" | 19 d STALE"))
    check("an item with no date gets no suffix", "NS-3" not in ns_ages and roadmap_suffix("NS-3", ns_ages) == "")
    cap_in = "\n".join("l%d" % i for i in range(100))
    cap_out = cap_lines(cap_in)
    check("cap_lines: at most 60 lines are all kept",
          cap_lines("\n".join("l%d" % i for i in range(60))) == ["l%d" % i for i in range(60)])
    check("cap_lines: over 60 keeps the first 45, a 41-more line, the last 14",
          len(cap_out) == 60 and cap_out[:45] == ["l%d" % i for i in range(45)]
          and cap_out[45].startswith("  ... 41 more line(s)")
          and cap_out[46:] == ["l%d" % i for i in range(86, 100)])
    print("standup selftest: %d failed" % len(fails))
    return 1 if fails else 0


def main():
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    ap = argparse.ArgumentParser(description="Post-pull standup digest")
    ap.add_argument("--commits", type=int, default=2)  # THE DIGEST DIET: was 12
    ap.add_argument("--no-usage", action="store_true",
                    help="skip the usage-sheet refresh + THE BUDGET block")
    args = ap.parse_args()

    # THE LAST EXCHANGE prints FIRST and comes from the harness transcript
    # (see print_last_exchange). The day file's WHERE WE LEFT OFF follows as
    # the STATE summary (version, shipped, queue, next-likely) - it still
    # stores the checkpoint-time exchange for the searchable record, but
    # verbatim replay no longer depends on it.
    replayed = print_last_exchange()

    days = sorted(glob.glob(os.path.join(ROOT, "docs", "history", "days", "*.md")))
    if days:
        import datetime
        newest = os.path.basename(days[-1])
        file_date = newest[:10]
        today = datetime.date.today().isoformat()
        if file_date == today:
            print("== SAME DAY - continuing %s" % newest)
        else:
            try:
                gap = (datetime.date.fromisoformat(today)
                       - datetime.date.fromisoformat(file_date)).days
                ago = "%d day(s) ago" % gap
            except ValueError:
                ago = "?"
            print("== NEW DAY (last log %s, %s) - PREVIOUS day's close below;"
                  % (file_date, ago))
            print("   manager: create today's day file at the first checkpoint.")
        body = open(days[-1], encoding="utf-8").read()
        wm = re.search(r"## WHERE WE LEFT OFF.*?(?=\n## |\Z)", body, flags=re.S)
        print("== WHERE WE LEFT OFF (%s)" % newest)
        if wm:
            # THE DIGEST DIET (2026-09-14, after ledger_trends proposed a trim
            # at 33k bytes): when the transcript block above already replayed
            # the exchange verbatim, the day file's copy of the same quote
            # blocks is not printed twice - only its STATE / NEXT lines.
            # THE SIXTH TRIM (2026-10-31): both exchange shapes, one helper.
            kept, dropped = diet_exchange_copy(wm.group(0).splitlines()[1:], replayed)
            for ln in kept:
                print("  " + ln)
            if dropped:
                print("  (prompt + response omitted here: the transcript block above is the verbatim record)")
        else:
            print("  (no WHERE WE LEFT OFF section yet - see the file's "
                  "COMPLETED list)")

    if not args.no_usage:
        print_budget()

    print_loop()

    # THE LEARNING LOOP's closing step (the CEO 2026-09-10): ledger trends
    # become proposals the owner rules on; nothing is applied by a script.
    out = sh([sys.executable, os.path.join(ROOT, "tools", "ledger_trends.py")])
    if out:
        print(out.rstrip())

    print("== VERSION + RECENT COMMITS (auto changelog exports skipped)")
    # Version source is per-project: Everwood reads project.godot. In a
    # non-Godot install, adapt this block (package.json, pyproject.toml,
    # a VERSION file...) - a missing source degrades to "?", never crashes.
    try:
        with open(os.path.join(ROOT, "project.godot"), encoding="utf-8") as fh:
            m = re.search(r'config/version="([^"]+)"', fh.read())
        print("  version: %s" % (m.group(1) if m else "?"))
    except OSError:
        print("  version: ? (no project.godot - adapt the version block)")
    log = sh(["git", "log", "--oneline", "-%d" % args.commits])
    if log:
        for ln in log.splitlines():
            if keep_commit(ln):
                print("  " + commit_line(ln))
    else:
        print("  (no git history - not a git repo, or git unavailable)")

    print_rootstock_updates()

    # THE POINTER CORE (2026-09-14): the notes live in docs/index/notes.md now;
    # the core's size is said out loud here so the owner sees it every session.
    print("== THE CORE (CLAUDE.md; tools/check_claude_md.py; Anthropic: under 200 lines)")
    try:
        out = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "check_claude_md.py")],
                             cwd=ROOT, capture_output=True, text=True, timeout=20).stdout.strip()
        print("  " + (out.splitlines()[0] if out else "(no output)"))
        for ln in out.splitlines()[1:6]:
            print("  " + ln)
    except Exception as e:  # noqa: BLE001 - the digest never crashes on a lint
        print("  (lint did not run: %s)" % e)

    print("== NEWEST WS NOTES (headlines only - open docs/index/notes.md for a body)")
    try:
        with open(os.path.join(ROOT, "docs", "index", "notes.md"), encoding="utf-8") as fh:
            heads = re.findall(r"^- \*\*(→ (?:BOTH )?WS[^:]{0,110})", fh.read(),
                               flags=re.M)
        for h in heads[:6]:
            print("  " + h.strip())
    except OSError:
        print("  (no docs/index/notes.md)")

    # THE DIGEST DIET (2026-09-14): one tail line per ledger, not two - the
    # previous line is one `tail -2` away when a comparison is wanted, and
    # thirty ledgers at two lines each were a third of the digest.
    # THE DIGEST DIET (the CEO 2026-09-14, "no loss" as the test): a
    # ledger's newest line prints in full only when it carries a verdict or
    # is newer than the previous standup; the rest collapse to name + date.
    hist = os.path.join(ROOT, "docs", "history")
    try:
        with open(os.path.join(hist, "digest_size.txt"), encoding="utf-8") as fh:
            since = last_standup_stamp(fh.read())
    except OSError:
        since = ""
    ledgers = []
    for path in sorted(glob.glob(os.path.join(hist, "*.txt"))):
        with open(path, encoding="utf-8") as fh:
            lines = [ln.rstrip() for ln in fh if ln.strip()
                     and not ln.startswith("#")]
        if lines:
            ledgers.append((os.path.basename(path), lines[-1],
                            lines[-2] if len(lines) > 1 else ""))
    full, quiet = tails_plan(ledgers, since, replayed if isinstance(replayed, tuple) else None)
    print("== LEDGER TAILS (docs/history/; full line = a verdict or new since the last standup%s; `tail -3 <ledger>` for a trend)"
          % (" " + since if since else ""))
    for name, line in full:
        print("  %s: %s" % (name, cap_tail(name, line)))
    if quiet:
        kept, folded = compact_quiet(quiet)
        print("  quiet: %d more ledgers, no verdict, unchanged or written by THE LAST EXCHANGE (`ls docs/history/`, `tail -1 <ledger>`)%s"
              % (folded, "; with a word:" if kept else ""))
        for ln in wrap_names(kept):
            print(ln)

    show_age = bool(_mode("roadmap_age", True))
    try:
        with open(os.path.join(ROOT, "NEXT_STEPS.md"), encoding="utf-8") as fh:
            ns_text = fh.read()
        for out_line in roadmap_block(ns_text, datetime.date.today(), show_age):
            print(out_line)
    except OSError:
        print("  (no NEXT_STEPS.md)")

    print_open_questions()

    days_index = os.path.join(ROOT, "docs", "history", "days_index.txt")
    if os.path.isfile(days_index):
        print("== RECENT DAYS (docs/history/days/)")
        with open(days_index, encoding="utf-8") as fh:
            lines = [ln.rstrip() for ln in fh if ln.strip()
                     and not ln.startswith("#")]
        for ln in lines[-3:]:
            parts = [x.strip() for x in ln.split(" | ", 3)]
            if len(parts) == 4:  # THE DIGEST DIET: the first clause; the file has the rest
                print("  %s | %s | %s | %s" % (parts[0], parts[1], parts[2], first_clause(parts[3])))
            else:
                print("  " + ln)


if __name__ == "__main__":
    main()
