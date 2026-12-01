"""VACATION MODE: a session that keeps working for days with the owner away
(kit v1.73).

Overnight mode keeps one unattended night's context small. Vacation mode is
its multi-day sibling: it turns overnight mode on, names a working window
(09:00 to 21:00 by default) and a wake interval (30 minutes by default),
and makes one private GitHub issue the MAILBOX between the owner's phone and
the session. The harness's own scheduler (CronCreate, session-only) wakes
the session with "/vacation tick"; every wake runs this script once, and
the script prints one block that ends in a DO line, so a wake with no news
costs one short turn.

PURPOSE: switch vacation mode on and off (--on, --off, --status); on each
  scheduled wake (--tick) read the mailbox issue's new comments (only the
  owner's are shown as words to act on), honour STOP and RESUME, run the
  configured checks, stamp a heartbeat into the issue body, ledger the
  tick and print what this wake must do (the window, the first wake of a
  day, the wind-down before the window closes); post the session's answers
  and questions to the mailbox (--post, --post-file). It keeps its state
  in .claude/vacation.json, appends to docs/history/vacation_runs.txt,
  refuses a mailbox repo gh does not call private, and switches overnight
  mode only on its own on and off.
INTENT: Mazhron 2026-12-01: "We need to build a Vacation protocol that uses
  similar overnight concepts to save on context and sets up chron jobs to
  run checks for both Git (where I will share messages or requests with WS1
  while I'm gone and WS1 can give feedback), and for that Claude session to
  perform it's normal standup routine and all of it's processes to keep an
  eye on the project." And: "the Vacation days will only be available from
  9am-9pm, anything after waits until the next day. The chron jobs will run
  every 30 minutes."

Usage:
  python tools/vacation.py --on --repo OWNER/NAME [--issue N] [--owner LOGIN]
                           [--hours 9-21] [--every 30] [--check "<cmd>"]...
                           [--floor N] [--label "<text>"]
  python tools/vacation.py --tick
  python tools/vacation.py --post "<text>" | --post-file <file>
  python tools/vacation.py --status | --off
  python tools/vacation.py --selftest

Search keys: vacation mode, vacation protocol, away for days, mailbox issue,
  heartbeat, cron tick, scheduled wake, STOP RESUME, working window.
See also: skills/vacation/SKILL.md (the work order each wake follows),
  tools/compact_gate.py (overnight mode, which --on and --off switch),
  docs/history/vacation_runs.txt (every switch, tick and post).
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)   # works from tools/ and from "reference tools/"

STATE_REL = os.path.join(".claude", "vacation.json")
LEDGER_REL = os.path.join("docs", "history", "vacation_runs.txt")
EVERY_ALLOWED = (10, 15, 20, 30, 60)
CRON_OFFSET = 7            # minutes past the hour: off the :00 and :30 marks
SHOW_MAX = 2000            # an owner comment longer than this is cut, its link kept
CHECK_TIMEOUT = 900
GH_TIMEOUT = 60
WORDS = ("STOP", "RESUME")
# gh posts as the signed-in account, usually the owner's own: every comment the
# session writes carries this invisible mark, and the tick never reads one back.
MARK = "<!-- rootstock-vacation -->"


# ------------------------------------------------------------------ pure parts

def parse_hours(text):
    m = re.match(r"^\s*(\d{1,2})\s*-\s*(\d{1,2})\s*$", text or "")
    if not m:
        raise ValueError("--hours takes START-END in whole hours, e.g. 9-21")
    a, b = int(m.group(1)), int(m.group(2))
    if not (0 <= a < b <= 24):
        raise ValueError("--hours needs 0 <= START < END <= 24")
    return a, b


def cron_expr(start, end, every):
    """The one recurring schedule: every N minutes inside [start, end)."""
    if every not in EVERY_ALLOWED:
        raise ValueError("--every takes one of %s" % ", ".join(map(str, EVERY_ALLOWED)))
    mins = sorted((CRON_OFFSET + k * every) % 60 for k in range(60 // every))
    hours = "%d" % start if end - start == 1 else "%d-%d" % (start, end - 1)
    return "%s %s * * *" % (",".join(map(str, mins)), hours)


def in_window(now, start, end):
    return start <= now.hour < end


def wind_down(now, end, every):
    """True from one interval before the window closes: no new build starts."""
    close = now.replace(hour=0, minute=0, second=0, microsecond=0) + datetime.timedelta(hours=end)
    return now >= close - datetime.timedelta(minutes=every)


def control_word(body):
    """STOP or RESUME alone on a comment's first non-empty line, else None."""
    for line in (body or "").splitlines():
        s = line.strip().strip("*_`").strip().rstrip(".!").upper()
        if s:
            return s if s in WORDS else None
    return None


def split_comments(comments, owner, after_id):
    """New comments only (id above after_id), the session's own (MARK) skipped,
    the owner's kept whole, anyone else's counted."""
    mine, others = [], 0
    for c in comments:
        if int(c.get("id", 0)) <= int(after_id or 0) or MARK in (c.get("body") or ""):
            continue
        if (c.get("login") or "").lower() == (owner or "").lower():
            mine.append(c)
        else:
            others += 1
    mine.sort(key=lambda c: int(c["id"]))
    return mine, others


def ticked_today(ledger_lines, today):
    return any(l.startswith(today) and " | TICK | " in l and " | outside | " not in l
               for l in ledger_lines)


def last_tick(ledger_lines):
    for l in reversed(ledger_lines):
        if " | TICK | " in l and " | outside | " not in l:
            try:
                return datetime.datetime.strptime(l[:16], "%Y-%m-%d %H:%M")
            except ValueError:
                return None
    return None


def do_line(paused, inside, first, winding, end):
    if not inside:
        return "DO: nothing. Outside the window; end the turn in one line."
    if paused:
        return ("DO: PAUSED by the owner. Answer any owner message above with --post; build "
                "nothing, run nothing else. A comment RESUME restarts the work.")
    if winding:
        return ("DO: WIND-DOWN (the window closes at %02d:00). Answer the owner first; start no new "
                "build; finish or park the task in hand, hand it off (overnight), post the day's "
                "summary with --post, end the turn." % end)
    if first:
        return ("DO: FIRST WAKE OF THE DAY. Run this project's standup, post a short digest with "
                "--post, then the work order (skills/vacation/SKILL.md).")
    return ("DO: the work order (skills/vacation/SKILL.md): owner messages, then the intake, then "
            "the next buildable queue item. Nothing to do: end the turn in one line.")


def issue_body(st, stamp, ws, note):
    a, b = st["hours"]
    return "\n".join([
        "Mailbox for this project's unattended session (Rootstock vacation mode).",
        "",
        "How to use it:",
        "- Write a comment. The session reads this issue every %d minutes between %02d:00 and "
        "%02d:00 and answers here. Anything later waits for the next morning." % (st["every"], a, b),
        "- Only comments by `%s` are read as instructions. Anyone else's are counted, never acted on."
        % st["owner"],
        "- `STOP` alone on the first line pauses all work. `RESUME` restarts it.",
        "- The session's questions carry a tag such as `Q3`. Answer with the tag: `Q3: yes`.",
        "",
        "Heartbeat: last wake %s (%s) | %s" % (stamp, ws, note),
        "If this stamp is more than an hour old inside the window, the session is down or busy.",
    ])


# ------------------------------------------------------------------ io parts

def _now():
    return datetime.datetime.now()


def _stamp(dt=None):
    return (dt or _now()).strftime("%Y-%m-%d %H:%M")


def _ws():
    try:
        sys.path.insert(0, HERE)
        import checkpoint as cp
        return cp.which_ws()
    except Exception:
        return "WS?"


def read_state(root=ROOT):
    try:
        with open(os.path.join(root, STATE_REL), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def write_state(st, root=ROOT):
    path = os.path.join(root, STATE_REL)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=2)
        fh.write("\n")


def ledger_lines(root=ROOT):
    try:
        with open(os.path.join(root, LEDGER_REL), encoding="utf-8") as fh:
            return [l.rstrip("\n") for l in fh]
    except Exception:
        return []


def ledger(root, ws, kind, *fields):
    path = os.path.join(root, LEDGER_REL)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(" | ".join([_stamp(), ws, kind] + [str(f) for f in fields]) + "\n")


def gh(args, body=None):
    """Runs gh, a body going in on stdin (--body-file -); returns (ok, stdout or the error)."""
    try:
        r = subprocess.run(["gh"] + args, input=body, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=GH_TIMEOUT)
        if r.returncode != 0:
            err = (r.stderr or r.stdout or "").strip().splitlines()
            return False, (err[-1] if err else "gh exit %d" % r.returncode)
        return True, r.stdout
    except Exception as e:
        return False, "%s: %s" % (type(e).__name__, e)


def fetch_comments(st):
    q = "repos/%s/issues/%d/comments?per_page=100" % (st["repo"], st["issue"])
    jq = '.[] | {id: .id, login: .user.login, at: .created_at, url: .html_url, body: .body} | @json'
    ok, out = gh(["api", q, "--paginate", "--jq", jq])
    if not ok:
        return None, out
    rows = []
    for line in out.splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
    return rows, ""


def post(st, text, ws):
    head = "%s\n**[%s %s]** " % (MARK, ws, _now().strftime("%a %H:%M"))
    return gh(["issue", "comment", str(st["issue"]), "--repo", st["repo"], "--body-file", "-"],
              body=head + text)


def heartbeat(st, ws, note):
    return gh(["issue", "edit", str(st["issue"]), "--repo", st["repo"], "--body-file", "-"],
              body=issue_body(st, _stamp(), ws, note))


def run_check(cmd, root=ROOT):
    try:
        r = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=CHECK_TIMEOUT)
        lines = [l for l in (r.stdout + r.stderr).splitlines() if l.strip()]
        return r.returncode == 0, (lines[-1].strip()[:200] if lines else "(no output)")
    except subprocess.TimeoutExpired:
        return False, "timed out after %ds" % CHECK_TIMEOUT
    except Exception as e:
        return False, "%s: %s" % (type(e).__name__, e)


def _gate():
    sys.path.insert(0, HERE)
    import compact_gate as cg
    return cg


# ------------------------------------------------------------------ commands

def cmd_on(a, root=ROOT):
    ws = _ws()
    start, end = parse_hours(a.hours)
    cron = cron_expr(start, end, a.every)
    owner = a.owner
    if not owner:
        ok, out = gh(["api", "user", "--jq", ".login"])
        if not ok:
            return "VACATION NOT ON: no --owner given and gh could not say who is signed in (%s)" % out
        owner = out.strip()
    ok, vis = gh(["repo", "view", a.repo, "--json", "visibility", "--jq", ".visibility"])
    if not ok or vis.strip().upper() != "PRIVATE":
        return ("VACATION NOT ON: %s is not a private repo by gh's word (%s); a mailbox comment is "
                "an instruction, so the mailbox lives only in a private repo" % (a.repo, vis.strip()))
    st = {"state": "on", "since": _stamp(), "repo": a.repo, "issue": a.issue, "owner": owner,
          "hours": [start, end], "every": a.every, "checks": a.check or [],
          "label": a.label or "", "paused": False, "last_comment_id": 0, "ws": ws}
    if not st["issue"]:
        ok, out = gh(["issue", "create", "--repo", a.repo, "--title",
                      "Vacation mailbox (%s, from %s)" % (ws, _now().strftime("%Y-%m-%d")),
                      "--body-file", "-"], body=issue_body(st, "not yet", ws, "starting"))
        m = re.search(r"/issues/(\d+)", out or "")
        if not ok or not m:
            return "VACATION NOT ON: the mailbox issue could not be made (%s)" % out.strip()
        st["issue"] = int(m.group(1))
    rows, err = fetch_comments(st)
    if rows is None:
        return "VACATION NOT ON: the mailbox cannot be read (%s)" % err
    st["last_comment_id"] = max([int(r["id"]) for r in rows] or [0])
    write_state(st, root)
    cg = _gate()
    night = cg.overnight_switch(root, True, "vacation: " + (a.label or "away"), cg.env_ids(), ws,
                                a.floor or cg.DEFAULT_FLOOR)
    heartbeat(st, ws, "on, first wake at the next scheduled time")
    post(st, "Vacation mode is on. I read this issue every %d minutes from %02d:00 to "
             "%02d:00. Write here; `STOP` pauses me, `RESUME` restarts me." % (a.every, start, end), ws)
    ledger(root, ws, "ON", "%s#%d" % (st["repo"], st["issue"]), "%d-%d every %d" % (start, end, a.every),
           "checks %d" % len(st["checks"]), st["label"] or "-")
    return "\n".join([
        "VACATION ON",
        "  mailbox : https://github.com/%s/issues/%d (owner %s)" % (st["repo"], st["issue"], owner),
        "  window  : %02d:00 to %02d:00, a wake every %d minutes" % (start, end, a.every),
        "  checks  : %s" % ("; ".join(st["checks"]) or "none (add with --check on a new --on)"),
        night,
        "  CRON    : CronCreate cron=\"%s\" prompt=\"/vacation tick\" recurring=true" % cron,
        "            session-only: it lives in THIS session and ends with it; it expires in 30 days.",
        "  NEXT    : make the CronCreate call above in the session that will do the work, then",
        "            run one --tick by hand and read its DO line.",
    ])


def cmd_tick(root=ROOT, now=None):
    st = read_state(root)
    ws = _ws()
    now = now or _now()
    if st.get("state") != "on":
        return "VACATION OFF: nothing to do. DO: delete this session's vacation cron job (CronList, CronDelete)."
    start, end = st["hours"]
    every = st["every"]
    if not in_window(now, start, end):
        ledger(root, ws, "TICK", "outside", "-", "-", "-")
        return "VACATION %s outside %02d:00-%02d:00\n%s" % (now.strftime("%H:%M"), start, end,
                                                          do_line(False, False, False, False, end))
    lines = ledger_lines(root)
    first = not ticked_today(lines, now.strftime("%Y-%m-%d"))
    prev = last_tick(lines)
    out = []
    rows, err = fetch_comments(st)
    mine, others = ([], 0)
    if rows is None:
        out.append("  MAILBOX ERROR: %s (the tick goes on without it)" % err)
    else:
        mine, others = split_comments(rows, st["owner"], st.get("last_comment_id", 0))
        if rows:
            st["last_comment_id"] = max([int(st.get("last_comment_id", 0))] + [int(r["id"]) for r in rows])
    for c in mine:
        word = control_word(c.get("body"))
        if word == "STOP" and not st.get("paused"):
            st["paused"] = True
            ledger(root, ws, "PAUSE", c["url"])
            post(st, "Paused. I build nothing until a `RESUME` comment.", ws)
        elif word == "RESUME" and st.get("paused"):
            st["paused"] = False
            ledger(root, ws, "RESUME", c["url"])
            post(st, "Resumed. Back to the work order at this wake.", ws)
        body = (c.get("body") or "").strip()
        out.append("  OWNER %s (%s):" % (c["at"], c["url"]))
        out.extend("    " + l for l in body[:SHOW_MAX].splitlines())
        if len(body) > SHOW_MAX:
            out.append("    [cut at %d characters; read the rest at the link]" % SHOW_MAX)
    paused = bool(st.get("paused"))
    ok_n = fail_n = 0
    if not paused:
        for cmd in st.get("checks", []):
            ok, last = run_check(cmd, root)
            ok_n += ok
            fail_n += not ok
            out.append("  CHECK %s %s: %s" % ("ok  " if ok else "FAIL", cmd, last))
    winding = wind_down(now, end, every)
    phase = "paused" if paused else "wind-down" if winding else "first" if first else "work"
    if prev and not first and (now - prev).total_seconds() > 3 * 60 * every:
        out.append("  GAP: the last wake was %s; the session was busy or down in between." % _stamp(prev))
    write_state(st, root)
    note = "%s | owner msgs %d | checks %d ok %d fail" % (phase, len(mine), ok_n, fail_n)
    hb_ok, hb = heartbeat(st, ws, note)
    if not hb_ok:
        out.append("  HEARTBEAT NOT STAMPED: %s" % hb)
    ledger(root, ws, "TICK", phase, "owner %d others %d" % (len(mine), others),
           "checks %d ok %d fail" % (ok_n, fail_n), "mailbox " + ("ok" if rows is not None else "error"))
    head = "VACATION %s | %s | owner %d new, others %d (not shown) | checks %d ok, %d fail" % (
        now.strftime("%H:%M"), phase, len(mine), others, ok_n, fail_n)
    return "\n".join([head] + out + [do_line(paused, True, first, winding, end)])


def cmd_post(text, root=ROOT):
    st = read_state(root)
    if st.get("state") != "on":
        return "NOT POSTED: vacation mode is off."
    if not text.strip():
        return "NOT POSTED: the text is empty."
    ws = _ws()
    ok, out = post(st, text.strip(), ws)
    if not ok:
        return "NOT POSTED: %s" % out
    ledger(root, ws, "POST", "%d chars" % len(text.strip()))
    return "POSTED to %s#%d (%d chars)" % (st["repo"], st["issue"], len(text.strip()))


def report(root=ROOT):
    lines = ledger_lines(root)
    starts = [i for i, l in enumerate(lines) if " | ON | " in l]
    span = lines[starts[-1]:] if starts else []

    def n(kind):
        return sum(1 for l in span if " | %s | " % kind in l)
    work = [l for l in span if " | TICK | " in l and " | outside | " not in l]
    fails = sum(1 for l in work if not re.search(r"checks \d+ ok 0 fail", l))
    errors = sum(1 for l in work if l.endswith("mailbox error"))
    return ("  report  : %d wakes in the window, %d posts, %d pauses, %d resumes, %d wakes with a "
            "failed check, %d with a mailbox error (%s)" % (len(work), n("POST"), n("PAUSE"),
                                                          n("RESUME"), fails, errors, LEDGER_REL))


def cmd_off(root=ROOT):
    st = read_state(root)
    ws = _ws()
    was_on = st.get("state") == "on"
    if was_on:
        post(st, "Vacation mode is off. The owner is back.", ws)
        heartbeat(st, ws, "OFF since %s" % _stamp())
        cg = _gate()
        night = cg.overnight_switch(root, False, "", cg.env_ids(), ws)
    else:   # overnight mode the owner switched on by itself is not this switch's to undo
        night = "  overnight: left as it is (vacation mode was not on)"
    st["state"] = "off"
    write_state(st, root)
    ledger(root, ws, "OFF", st.get("repo", "-"), "was on" if was_on else "was not on")
    return "\n".join(["VACATION OFF", report(root), night,
                      "  CRON    : delete the vacation job in the session that ran it (CronList, CronDelete).",
                      "  NEXT    : read the mailbox issue whole, then close it."])


def cmd_status(root=ROOT):
    st = read_state(root)
    if st.get("state") != "on":
        return "VACATION is OFF"
    a, b = st["hours"]
    return "\n".join([
        "VACATION is ON since %s%s" % (st["since"], " (PAUSED by the owner)" if st.get("paused") else ""),
        "  mailbox : https://github.com/%s/issues/%d (owner %s)" % (st["repo"], st["issue"], st["owner"]),
        "  window  : %02d:00 to %02d:00, every %d minutes; cron \"%s\"" % (a, b, st["every"],
                                                                         cron_expr(a, b, st["every"])),
        report(root)])


# ------------------------------------------------------------------ selftest

def _selftest():
    fails = []

    def eq(name, got, want):
        if got != want:
            fails.append("%s: got %r, want %r" % (name, got, want))
    eq("hours", parse_hours("9-21"), (9, 21))
    for bad in ("21-9", "9", "0-25"):
        try:
            parse_hours(bad)
            fails.append("hours accepted %r" % bad)
        except ValueError:
            pass
    eq("cron 30", cron_expr(9, 21, 30), "7,37 9-20 * * *")
    eq("cron 60", cron_expr(9, 21, 60), "7 9-20 * * *")
    eq("cron 15 one hour", cron_expr(9, 10, 15), "7,22,37,52 9 * * *")
    try:
        cron_expr(9, 21, 45)
        fails.append("cron accepted every 45")
    except ValueError:
        pass
    d = datetime.datetime(2026, 12, 3, 20, 37)
    eq("in window", in_window(d, 9, 21), True)
    eq("past window", in_window(d.replace(hour=21, minute=7), 9, 21), False)
    eq("before window", in_window(d.replace(hour=8, minute=59), 9, 21), False)
    eq("wind-down at 20:37", wind_down(d, 21, 30), True)
    eq("no wind-down at 20:07", wind_down(d.replace(minute=7), 21, 30), False)
    eq("stop", control_word("\n  STOP\nplease"), "STOP")
    eq("stop bold", control_word("**stop.**"), "STOP")
    eq("resume", control_word("Resume"), "RESUME")
    eq("not a word", control_word("stop the build on item 4"), None)
    eq("empty", control_word(""), None)
    rows = [{"id": 5, "login": "Owner1", "body": "old"},
            {"id": 9, "login": "someone", "body": "do this"},
            {"id": 8, "login": "owner1", "body": "new"},
            {"id": 7, "login": "OWNER1", "body": "newer first"},
            {"id": 10, "login": "owner1", "body": MARK + "\n**[WS1 Thu 09:37]** the session's own"}]
    mine, others = split_comments(rows, "owner1", 5)
    eq("owner only, own posts skipped, in order", [c["id"] for c in mine], [7, 8])
    eq("others counted", others, 1)
    L = ["2026-12-03 08:07 | WS1 | TICK | outside | - | - | -",
         "2026-12-03 09:07 | WS1 | ON | r#1 | 9-21 every 30 | checks 0 | -",
         "2026-12-03 09:37 | WS1 | TICK | first | owner 0 others 0 | checks 0 ok 0 fail | mailbox ok",
         "2026-12-03 10:07 | WS1 | POST | 40 chars"]
    eq("ticked today", ticked_today(L, "2026-12-03"), True)
    eq("an outside tick is not the first", ticked_today(L[:2], "2026-12-03"), False)
    eq("not ticked", ticked_today(L, "2026-12-04"), False)
    eq("last tick", last_tick(L), datetime.datetime(2026, 12, 3, 9, 37))
    eq("do outside", do_line(False, False, True, False, 21).startswith("DO: nothing"), True)
    eq("do paused", do_line(True, True, True, True, 21).startswith("DO: PAUSED"), True)
    eq("do wind-down", do_line(False, True, True, True, 21).startswith("DO: WIND-DOWN"), True)
    eq("do first", do_line(False, True, True, False, 21).startswith("DO: FIRST"), True)
    body = issue_body({"hours": [9, 21], "every": 30, "owner": "o"}, "2026-12-03 09:37", "WS1", "work")
    eq("body heartbeat", "Heartbeat: last wake 2026-12-03 09:37 (WS1) | work" in body, True)
    eq("body has no at-mention", "@" in body, False)
    # one fixed folder, its two files rewritten each run and never removed
    tmp = os.path.join(tempfile.gettempdir(), "rootstock_vacation_selftest")
    os.makedirs(os.path.join(tmp, "docs", "history"), exist_ok=True)
    open(os.path.join(tmp, LEDGER_REL), "w").close()
    write_state({}, tmp)
    eq("tick when off", cmd_tick(tmp).startswith("VACATION OFF"), True)
    off = cmd_off(tmp)
    eq("off when never on leaves overnight alone", "left as it is" in off, True)
    eq("off ledgered as was not on", ledger_lines(tmp)[-1].endswith("was not on"), True)
    eq("post when off", cmd_post("hi", tmp).startswith("NOT POSTED"), True)
    write_state({"state": "on", "hours": [9, 21], "every": 30, "repo": "r/r", "issue": 1,
                 "owner": "o", "checks": []}, tmp)
    out = cmd_tick(tmp, now=datetime.datetime(2026, 12, 3, 22, 7))
    eq("tick outside reads no mailbox", "outside" in out and "MAILBOX" not in out, True)
    eq("outside tick ledgered", ledger_lines(tmp)[-1].split(" | ")[2:4], ["TICK", "outside"])
    eq("report after outside", "0 wakes in the window" in report(tmp), True)
    # each command once through main (LESSONS: a selftest that calls the functions has not
    # run the command line); only while this install's own mode is off, so nothing is sent
    if read_state(ROOT).get("state") != "on":
        import contextlib
        import io
        for argv, want, code in ((["--status"], "VACATION is OFF", 0),
                                 (["--tick"], "VACATION OFF", 0),
                                 (["--post", "x"], "NOT POSTED", 0),
                                 (["--on", "--repo", "r/r", "--hours", "21-9"], "VACATION NOT ON", 2)):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(argv)
            eq("main %s" % argv[0], (buf.getvalue().startswith(want), rc), (True, code))
    for f in fails:
        print("FAIL " + f)
    print("vacation selftest: %d failed" % len(fails))
    return 1 if fails else 0


def main(argv=None):
    p = argparse.ArgumentParser(description="vacation mode: days away, a mailbox issue, scheduled wakes")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--on", action="store_true")
    g.add_argument("--off", action="store_true")
    g.add_argument("--status", action="store_true")
    g.add_argument("--tick", action="store_true")
    g.add_argument("--post")
    g.add_argument("--post-file")
    g.add_argument("--selftest", action="store_true")
    p.add_argument("--repo")
    p.add_argument("--issue", type=int)
    p.add_argument("--owner")
    p.add_argument("--hours", default="9-21")
    p.add_argument("--every", type=int, default=30)
    p.add_argument("--check", action="append")
    p.add_argument("--floor", type=int)
    p.add_argument("--label")
    a = p.parse_args(argv)
    if a.selftest:
        return _selftest()
    if a.on:
        if not a.repo:
            p.error("--on needs --repo OWNER/NAME (a private repo: the mailbox's words are instructions)")
        try:
            print(cmd_on(a))
        except ValueError as e:
            print("VACATION NOT ON: %s" % e)
            return 2
    elif a.off:
        print(cmd_off())
    elif a.status:
        print(cmd_status())
    elif a.tick:
        print(cmd_tick())
    elif a.post is not None:
        print(cmd_post(a.post))
    else:
        with open(a.post_file, encoding="utf-8") as fh:
            print(cmd_post(fh.read()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
