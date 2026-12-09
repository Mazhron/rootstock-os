"""UserPromptSubmit hook: the context gauge + task counter, every prompt
(Tier 1, #3). Until 2026-10-30 it was silent unless a threshold was
crossed; since the percent line it prints one plain gauge line on a
normal turn and an order (DUE, URGENT) past a threshold. The manager
relays the line verbatim (the CEO's 80% rule 2026-09-04; the 8/15 task
thresholds 2026-09-02).

Since 2026-09-20 it also carries THE LESSON LINE (the CEO: "nothing surfaces
a lesson before I start"): the prompt's words are matched against the Keys
line of every LESSONS.md entry (tools/lesson_log.py match_lines) and the
matching headlines, at most three, are printed with their line numbers so the
manager reads the entry before the first tool call; a MATCHED line goes to
docs/history/lesson_runs.txt. Silent on a prompt that hits nothing.

Since 2026-09-13 it also carries THE KIT LINE: "KIT UNSYNCED" while a
portable original is newer than its kit copy or the kit folder is ahead
of the public mirror (tools/refresh_kit.py --check), silent otherwise and
always silent in a project with no kit folder of its own.

Since 2026-09-28 it also carries THE ROUTE LINE (kit v1.33, after Kelsey
Hightower's Zero Token Architecture: the script rule exports the logic, but
WHICH workflow or script handles a prompt was still inferred every turn):
the prompt's words are matched against every WORKFLOWS.md entry's heading
and WHEN line and every reference tool's Search keys (tools/route_index.py,
the lesson matcher) and the hits, at most two of each, are printed under
ROUTE so the scripted way is checked before it is re-derived. (v1.33 kept
no ledger for it; since kit v1.57 each face ledgers one ROUTE line, below.)

Since 2026-09-30 it also carries THE USAGE WINDOW LINE (Rootstock
T-0930-RS-2, the CEO's ask: the standup's budget line is retrospective, but
the plan's own limits are rolling five-hour and seven-day windows):
tools/usage_window.py's gauge_line() (--advise --record, in-process) runs
on every prompt and is printed only when the last 5 hours are already most
of the last 7 days' worst 5-hour stretch; an ADVISED reading is also
ledgered there. Silent otherwise.

Since 2026-10-31 (kit v1.57) THE ROUTE LINE has two faces, picked by the
modes file (.claude/rootstock_modes.json, `route`): "ladder" prints
tools/route_index.py's route_block() - the WORKFLOWS entries and tools as
before, plus the INDEX lines where the facts live, the FILES that already
exist, and an EFFORT line when the matched entry's `EFFORT:` level differs
from the level this session runs at (the hook input's effort.level or the
CLAUDE_EFFORT variable; the CEO 2026-10-31, after the measure that 62% of
metered output was unseen thinking at effort high); when nothing hits a
task-shaped prompt it prints THE INDEX DOOR once per session. "classic" is
the v1.33 two-line ROUTE, byte-for-byte. Either face ledgers one ROUTE line
(docs/history/lesson_runs.txt) so tools/retrieval_eval.py --route scores
them against each other - the old way stays the baseline.

Answers `--selftest` (house pattern: PASS/FAIL lines on the pure line
builder, never stdin or a real prompt).

PURPOSE: UserPromptSubmit hook that prints the checkpoint counter line when
  a task threshold is crossed (8 tasks DUE, 15 dire) and the
  context-remaining line on EVERY prompt (a DUE order under 80%;
  above 80% a plain "context gauge: N% remaining" line, relayed in the reply
  until the /clear - the CEO 2026-10-12: the hook orders the checkpoint, it
  does not advise one), plus since 2026-09-13
  a KIT UNSYNCED line when a portable original is newer than its kit copy,
  and since 2026-09-20 the LESSONS line naming the LESSONS.md entries whose
  Keys match the prompt, so the one right way is read before the first tool call,
  and since 2026-09-28 the ROUTE line naming the WORKFLOWS.md entries and the
  reference tools whose heading, WHEN line or Search keys the prompt hits,
  and since 2026-09-30 a live USAGE WINDOW line (tools/usage_window.py)
  when the rolling five-hour spend is already most of the seven-day peak;
  since 2026-10-31 the ROUTE has a ladder face (index lines, existing
  files, the EFFORT line, the index door once per session) and a classic
  face, chosen by the modes file, both ledgered. What it writes: MATCHED
  and ROUTE lines in docs/history/lesson_runs.txt (through
  tools/lesson_log.py), the index door's once-per-session mark in
  .claude/route_state.json (through tools/route_index.py) and an ADVISED
  reading in the usage window's own ledger (tools/usage_window.py).
  Since kit v1.67 an IDLE line follows the gauge line when the newest
  ASSISTANT record in the transcript's tail (the last reply) is 55 minutes
  old or more; a tail with no assistant record gives no line (the prompt
  cache lasts about an hour; modes key idle_warn, default true). Each line
  printed is ledgered in docs/history/idle_warn_runs.txt.
  Since kit v1.71 a CKM block follows the LESSONS line: the entries of the
  Claude Knowledge Matrix (tools/ckm.py hook_lines) whose Keys, title or
  Tags hit the prompt, for the domains the stamp's `ckm:` word names, at
  most three; nothing is printed when the machine has no CKM, the word is
  off, tools/ckm.py is absent or nothing matches. It reads the CKM's
  generated cache (index/entries.json, rebuilt once by tools/ckm.py when
  it is missing) and writes nothing else.
INTENT: relays the checkpoint and context thresholds and the kit-sync check
  for the price of one gauge line on a normal turn, so the manager
  checkpoints or refreshes the kit only when the harness itself has
  detected the need.

Search keys: prompt hook, context gauge, 80 percent rule, task counter,
kit unsynced, lessons line, lesson loop, route line, which script, usage
window, live budget, rolling window, route block, retrieval ladder, index
door, effort line, modes file, ckm line, knowledge matrix.
See also: tools/ckm.py (hook_lines, the CKM block); CKM_METHOD.md;
tools/checkpoint.py (thresholds + the transcript probe);
tools/hooks/stop_tick.py (the tick that feeds the counter); tools/lesson_log.py
(match_lines); tools/route_index.py (the route line); tools/usage_window.py
(the five-hour/seven-day window line); LESSONS.md; WORKFLOWS.md.
"""
import datetime
import json
import os
import sys

from _hooklib import ROOT, mode, read_input  # noqa: F401  (sets sys.path)
import checkpoint as cp

IDLE_WARN_MIN = 55          # minutes since the newest record that earn the IDLE line
TAIL_BYTES = 64 * 1024      # how much of the transcript's end is read
IDLE_LEDGER = os.path.join(ROOT, "docs", "history", "idle_warn_runs.txt")
IDLE_HEADER = ("# idle_warn_runs: one line each time the prompt hook printed IDLE "
               "(tools/hooks/prompt_gauge.py); read beside cache_miss_runs.txt\n")


def idle_minutes(tail_text, now):
    """Whole minutes between `now` (an aware UTC datetime) and the newest
    `timestamp` of an assistant record in `tail_text` (JSON lines), or None:
    no such record, a parse error, a negative gap. Assistant records only:
    the harness writes the prompt being submitted into the transcript at the
    same moment this hook runs, so a user record would read as no gap at all."""
    try:
        newest = None
        for raw in (tail_text or "").splitlines():
            try:
                rec = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(rec, dict) or rec.get("type") != "assistant":
                continue
            ts = rec.get("timestamp")
            if not isinstance(ts, str):
                continue
            try:
                t = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
            except ValueError:
                continue
            if t.tzinfo is None:
                t = t.replace(tzinfo=datetime.timezone.utc)
            if newest is None or t > newest:
                newest = t
        if newest is None:
            return None
        secs = (now - newest).total_seconds()
        return None if secs < 0 else int(secs // 60)
    except Exception:  # noqa: BLE001 - never raises
        return None


def idle_line(tail_text, now, load_=None, enabled=True):
    """(line, minutes) when the gap is IDLE_WARN_MIN or more, else (None, None)."""
    try:
        if not enabled:
            return None, None
        m = idle_minutes(tail_text, now)
        if m is None or m < IDLE_WARN_MIN:
            return None, None
        ctx = " (~%dk)" % (load_ // 1000) if load_ else ""
        return ("IDLE: %d min since the last reply; the prompt cache lasts about an hour, "
                "so this prompt re-writes the context%s where it would have re-read it. "
                "MANAGER: say this in one line and, if the arc before the gap was closed, "
                "offer a fresh session (/clear) for the next task (relay to the CEO)"
                % (m, ctx)), m
    except Exception:  # noqa: BLE001
        return None, None


def idle_ledger_line(now, ws, minutes, load_, session_id):
    """The five-field ledger line (no newline)."""
    ctx = "ctx ~%dk" % (load_ // 1000) if load_ else "ctx ?"
    return "%s | %s | idle %d min | %s | %s" % (
        now.strftime("%Y-%m-%d %H:%M"), ws, minutes, ctx, str(session_id or "?")[:8])


def append_idle_ledger(line, ledger=IDLE_LEDGER):
    """Append one line, header first on a new file; a failure is swallowed."""
    try:
        os.makedirs(os.path.dirname(ledger), exist_ok=True)
        new = not os.path.isfile(ledger)
        with open(ledger, "a", encoding="utf-8") as fh:
            if new:
                fh.write(IDLE_HEADER)
            fh.write(line + "\n")
    except Exception:  # noqa: BLE001
        pass


def read_tail(path, nbytes=TAIL_BYTES):
    """The last `nbytes` of a file as text, first partial line dropped; "" on any failure."""
    try:
        with open(path, "rb") as fh:
            size = fh.seek(0, os.SEEK_END)
            start = max(0, size - nbytes)
            fh.seek(start)
            raw = fh.read()
        text = raw.decode("utf-8", errors="replace")
        if start > 0:
            text = text.split("\n", 1)[1] if "\n" in text else ""
        return text
    except Exception:  # noqa: BLE001
        return ""


def effort_now(data, env=None):
    """The effort level this session runs at, lowercase, or "" when the
    harness did not say (the hook input's effort.level first, then the
    CLAUDE_EFFORT variable the harness sets for hook commands)."""
    env = os.environ if env is None else env
    lvl = ""
    eff = data.get("effort") if isinstance(data, dict) else None
    if isinstance(eff, dict):
        lvl = str(eff.get("level") or "")
    elif isinstance(eff, str):
        lvl = eff
    if not lvl:
        lvl = str(env.get("CLAUDE_EFFORT") or "")
    return lvl.strip().lower()


def ready_line(ready, load_):
    """THE READY LINE (2026-12-09, the owner: "if you'r at 349/367, it could
    take hours before it fills, right? So, what are some solutions to fix
    that?"): the harness compacts only at its window's trigger, the window is
    read once when the session starts (lowered to 100k mid-session
    2026-12-09: no ask in 5 rounds), and no hook, tool or cron can type
    /compact. So once the handoff is marked ready past the 80% line, a person
    at the keyboard ends the wait by typing /compact; an unattended run keeps
    building. Pure."""
    if not ready or load_ is None or cp.context_remaining(load_) >= 0.80:
        return None
    return ("COMPACT READY: the handoff is marked ready - if the CEO is at the keyboard, the "
            "reply asks the CEO to type /compact now (the harness otherwise waits until the "
            "context reaches its trigger); unattended, keep building")


def gauge_lines(n, load_):
    """The checkpoint + context lines the live hook prints, as a list."""
    lines = []
    if n >= 15:
        lines.append("!!!!! CHECKPOINT URGENT (%d tasks since last checkpoint) - "
                     "checkpoint before taking new work !!!!!" % n)
    elif n >= 8:
        lines.append("~~ CHECKPOINT DUE (%d tasks since last checkpoint) - DO IT: "
                     "ship if mid-batch, then end this reply with the checkpoint; "
                     "an open arc is checkpointed as open ~~" % n)
    if load_ is not None:
        remaining = cp.context_remaining(load_)
        phrase = cp.context_phrase(load_)   # the one gauge shape (2026-11-02)
        if remaining < 0.30:
            lines.append("!!!!! CHECKPOINT URGENT (%s) - checkpoint + /clear NOW; "
                         "auto-compact is lossy !!!!!" % phrase)
        elif remaining < 0.80:
            # THE DUE LINE (the CEO 2026-10-12: "change this hook from
            # advising a checkpoint to DO the checkpoint ... Any conversation
            # after should have a checkpoint happen until the clear/standup
            # ritual is complete"): this fires on EVERY prompt past the 80%
            # line, and every one of those replies ends with a checkpoint.
            lines.append("~~ CHECKPOINT DUE (%s; the CEO's 80%% rule) - DO IT: ship "
                         "if mid-batch, then end this reply with the checkpoint, and "
                         "every reply after it until the /clear + standup; an open "
                         "arc is checkpointed as open ~~" % phrase)
        else:
            # THE PERCENT LINE (the CEO 2026-10-30: "be sure in the future to
            # give me % used or left"; 2026-11-02: same shape as the DUE line):
            # above the 80% line the hook still prints the gauge, and the
            # reply relays it.
            lines.append("context gauge (%s) - relay the gauge in the reply" % phrase)
    return lines


def main():
    data = read_input()
    # THE KEEP-WARM EXCLUSION (the CEO 2026-09-29, the ping retune): a
    # cache keep-warm ping is not a turn; every line this hook would print
    # is context the ping exists to keep small, and the hook law's orders
    # wait for the next real turn. tools/keepwarm.py owns the marker.
    if (data.get("prompt") or "").lstrip().startswith("[keep-warm ping"):
        return
    ws = cp.which_ws()
    n = cp.load().get(ws, (0, ""))[0]
    load_ = cp.context_load()
    lines = gauge_lines(n, load_)
    try:
        import compact_gate as cg
        _m, _p = cg.find_marker(cg.env_ids(data.get("session_id")), cp.ROOT)
        _rl = ready_line(cg.is_ready(_m, cp.ROOT), load_)
        if _rl:
            lines.append(_rl)
    except Exception:  # noqa: BLE001 - the gauge never fails a prompt
        pass
    if lines:
        print("[HOOK prompt_gauge] " + " | ".join(lines)
              + " (relay to the CEO verbatim)")
    # THE IDLE LINE (kit v1.67): a prompt after about an hour of silence pays
    # the cache re-write; say so once, and ledger it. Never raises.
    try:
        if mode("idle_warn", True) and data.get("transcript_path"):
            _now = datetime.datetime.now(datetime.timezone.utc)
            _il, _im = idle_line(read_tail(data["transcript_path"]), _now, load_, True)
            if _il:
                print("[HOOK prompt_gauge] " + _il)
                append_idle_ledger(idle_ledger_line(
                    datetime.datetime.now(), ws, _im, load_, data.get("session_id")))
    except Exception:  # noqa: BLE001 - a hook never crashes the turn
        pass
    # THE KIT LINE (the CEO 2026-09-13: whenever Rootstock is discussed, the
    # kit folder and the public repo are updated in the same batch): one
    # line while an original is newer than its kit copy or the kit is ahead
    # of the mirror.
    try:
        import refresh_kit as _rk
        _kit = _rk.check_line()
    except Exception:  # noqa: BLE001 - a hook never crashes the turn
        _kit = None
    if _kit:
        print("[HOOK prompt_gauge] " + _kit)
    # THE LESSON LINE (the CEO 2026-09-20): the entries whose Keys hit this
    # prompt, read before the first tool call. Silent when nothing matches.
    try:
        import lesson_log as _ll
        _lines = _ll.match_lines(data.get("prompt") or "")
    except Exception:  # noqa: BLE001 - a hook never crashes the turn
        _lines = []
    if _lines:
        print("[HOOK prompt_gauge] " + "\n".join(_lines))
        try:
            _ll.record("MATCHED", " / ".join(x.strip() for x in _lines[1:]))
        except Exception:  # noqa: BLE001
            pass
    # THE CKM BLOCK (kit v1.71, the CEO 2026-11-29: "Each project will use
    # it's own knowledge and md files, but can add to and look at the
    # central intelligence"): the project's own book first (the lines
    # above), then the Claude Knowledge Matrix entries this prompt hits.
    # Silent with no CKM on the machine, `ckm: off` in the stamp, no
    # tools/ckm.py, or no match; one cache read, nothing written.
    try:
        import ckm as _ckm
        _ck = _ckm.hook_lines(data.get("prompt") or "")
    except Exception:  # noqa: BLE001 - a hook never crashes the turn
        _ck = []
    if _ck:
        print("[HOOK prompt_gauge] " + "\n".join(_ck))
    # THE ROUTE LINE (the CEO 2026-09-28, after the ZTA article): the
    # WORKFLOWS entry and the tool this prompt already has, so the routing
    # is a lookup and not an inference. Silent when nothing matches.
    # THE TWO FACES (kit v1.57, the CEO 2026-10-31: "keep the old way stored
    # ... as a baseline"): route=ladder prints route_block() (the how, where
    # the facts live, what exists, the effort, the index door once per
    # session); route=classic prints the v1.33 match_lines() unchanged.
    # Both ledger a ROUTE line so retrieval_eval --route can compare them.
    _prompt = data.get("prompt") or ""
    _routes = []
    try:
        import route_index as _ri
        if mode("route", "ladder") == "classic":
            _routes = _ri.match_lines(_prompt)
            _wf, _tl = _ri.match(_prompt) if _routes else ([], [])
            _ri.route_record("classic", {"wf": len(_wf), "tools": len(_tl)}, _prompt)
        else:
            _eff = effort_now(data) if mode("effort_line", True) else ""
            _routes, _counts = _ri.route_block(_prompt, data.get("session_id"), _eff)
            if not mode("effort_line", True):
                _routes = [x for x in _routes if not x.lstrip().startswith("EFFORT:")]
            _ri.route_record("ladder", _counts, _prompt)
    except Exception:  # noqa: BLE001 - a hook never crashes the turn
        _routes = _routes or []
    if _routes:
        print("[HOOK prompt_gauge] " + "\n".join(_routes))
    # THE USAGE WINDOW LINE (the CEO's ask 2026-09-30, Rootstock T-0930-RS-2):
    # a live rolling five-hour read instead of the next morning's standup
    # line. tools/usage_window.py owns the numbers, the owner-tuned share/
    # floor and the ADVISED ledger; this is silent on a normal turn and a
    # slow cold cache or any exception must never break the gauge.
    try:
        import usage_window as _uw
        _uw_line = _uw.gauge_line()
    except Exception:  # noqa: BLE001 - a hook never crashes the turn
        _uw_line = None
    if _uw_line:
        print("[HOOK prompt_gauge] " + _uw_line)


def _selftest():
    """Exercises gauge_lines() directly - never touches stdin or a prompt."""
    fails = 0
    ok = gauge_lines(0, None) == []
    print(("PASS  " if ok else "FAIL  ") + "n=0, no context load gives no lines")
    fails += not ok
    ok = any("DUE" in x and "DO IT" in x for x in gauge_lines(8, None))
    print(("PASS  " if ok else "FAIL  ") + "n=8 gives a DUE line")
    fails += not ok
    ok = any("URGENT" in x for x in gauge_lines(15, None))
    print(("PASS  " if ok else "FAIL  ") + "n=15 gives an URGENT line")
    fails += not ok
    urgent_load = int(cp.COMPACT_BUDGET * 0.75)  # 25% remaining < 30%
    ok = any("CONTEXT" in x and "URGENT" in x for x in gauge_lines(0, urgent_load))
    print(("PASS  " if ok else "FAIL  ") + "under 30% remaining gives CONTEXT URGENT")
    fails += not ok
    advised_load = int(cp.COMPACT_BUDGET * 0.50)  # 50% remaining, 30-80%
    ok = any("CONTEXT" in x and "DUE" in x and "every reply after" in x
             for x in gauge_lines(0, advised_load))
    print(("PASS  " if ok else "FAIL  ") + "30-80% remaining gives CONTEXT DUE, every reply")
    fails += not ok
    quiet_load = int(cp.COMPACT_BUDGET * 0.10)  # 90% remaining
    got = gauge_lines(0, quiet_load)
    ok = (len(got) == 1 and got[0].startswith("context gauge (CONTEXT: 90% remaining, ")
          and "of ~" in got[0] and "(10% used)" in got[0] and "DUE" not in got[0])
    print(("PASS  " if ok else "FAIL  ") + "above 80% remaining gives the plain gauge line, same shape (2026-11-02)")
    fails += not ok
    try:
        import lesson_log as _ll
        ok = any("LESSONS.md line" in x for x in _ll.match_lines(
            "brief an employee on the wetland species numbers and the lanes envelope"))
        print(("PASS  " if ok else "FAIL  ") + "a prompt hitting a LESSONS.md Keys line gets the lessons line")
        fails += not ok
        ok = _ll.match_lines("standup") == []
        print(("PASS  " if ok else "FAIL  ") + "a short prompt gets no lessons line")
        fails += not ok
    except ImportError:
        print("FAIL  lesson_log.py missing next to checkpoint.py")
        fails += 1
    try:
        import route_index as _ri
        ok = any("WORKFLOWS.md line" in x for x in _ri.match_lines(
            "ship this docs-only batch: commit, export the changelog and push, no build",
            _ri.SELFTEST_WORKFLOWS))
        print(("PASS  " if ok else "FAIL  ") + "a prompt hitting a WORKFLOWS entry gets the route line")
        fails += not ok
        ok = _ri.match_lines("the pine tree looks too dark against the winter snow tiles") == []
        print(("PASS  " if ok else "FAIL  ") + "a game prompt gets no route line")
        fails += not ok
    except ImportError:
        print("FAIL  route_index.py missing next to lesson_log.py")
        fails += 1
    # v1.57: the effort reader and the modes switch, pure
    ok = (effort_now({"effort": {"level": "High"}}, env={}) == "high"
          and effort_now({}, env={"CLAUDE_EFFORT": "medium"}) == "medium"
          and effort_now({}, env={}) == "")
    print(("PASS  " if ok else "FAIL  ") + "effort_now reads the hook input, then CLAUDE_EFFORT, else empty")
    fails += not ok
    ok = mode("route", "ladder") in ("ladder", "classic") and isinstance(mode("effort_line", True), bool)
    print(("PASS  " if ok else "FAIL  ") + "the modes file answers route and effort_line with valid values")
    fails += not ok
    try:
        import route_index as _ri
        _blk, _c = _ri.route_block(
            "ship this docs-only batch: commit, export the changelog and push, no build", door=False, wf_text=_ri.SELFTEST_WORKFLOWS)
        ok = bool(_blk) and _c["wf"] >= 1
        print(("PASS  " if ok else "FAIL  ") + "the ladder face names the same WORKFLOWS entry the classic face does")
        fails += not ok
    except (ImportError, AttributeError):
        print("FAIL  route_index.py lacks route_block (v1.57)")
        fails += 1
    # v1.67: the IDLE line, pure
    import tempfile
    now = datetime.datetime(2026, 11, 27, 12, 0, tzinfo=datetime.timezone.utc)

    def _tail(minutes_ago, typ="assistant"):
        t = now - datetime.timedelta(minutes=minutes_ago)
        return ('{"type": "summary"}\n{"type": "%s", "timestamp": "%s"}\n'
                % (typ, t.strftime("%Y-%m-%dT%H:%M:%S.000Z")))
    ok = idle_line(_tail(54), now, 100000)[0] is None and idle_minutes(_tail(54), now) == 54
    print(("PASS  " if ok else "FAIL  ") + "54 idle minutes gives no IDLE line")
    fails += not ok
    got, mins = idle_line(_tail(55), now, 100000)
    ok = bool(got) and mins == 55 and got.startswith("IDLE: 55 min") and "(~100k)" in got
    print(("PASS  " if ok else "FAIL  ") + "55 idle minutes gives the IDLE line with the context figure")
    fails += not ok
    # the prompt being submitted is already in the transcript when the hook
    # runs: a fresh user record after an old reply must not hide the gap
    both = _tail(70) + _tail(0, "user")
    ok = idle_minutes(both, now) == 70 and idle_minutes(_tail(0, "user"), now) is None
    print(("PASS  " if ok else "FAIL  ") + "the gap is measured from the last reply, never from a user record")
    fails += not ok
    ok = (idle_minutes('{"type": "assistant"}\n{"type": "system", "timestamp": "2026-11-27T10:00:00Z"}\n', now) is None
          and idle_minutes("", now) is None)
    print(("PASS  " if ok else "FAIL  ") + "no usable timestamp gives None")
    fails += not ok
    ok = (idle_minutes('{"type": "assistant", "timestamp": "not a time"}\n{broken', now) is None
          and idle_minutes(None, now) is None
          and idle_minutes(_tail(-5), now) is None)
    print(("PASS  " if ok else "FAIL  ") + "a malformed tail or a negative gap gives None")
    fails += not ok
    ok = idle_line(_tail(300), now, 100000, enabled=False) == (None, None)
    print(("PASS  " if ok else "FAIL  ") + "idle_warn False gives no line")
    fails += not ok
    tmpd = tempfile.mkdtemp(prefix="idle_warn_")
    led = os.path.join(tmpd, "docs", "history", "idle_warn_runs.txt")
    append_idle_ledger(idle_ledger_line(datetime.datetime(2026, 11, 27, 12, 0), "WS1", 61, 100000,
                                        "abcdef123456"), ledger=led)
    rows = open(led, encoding="utf-8").read().splitlines()
    ok = (len(rows) == 2 and rows[0].startswith("# idle_warn_runs:")
          and len(rows[1].split(" | ")) == 5 and rows[1].endswith("| abcdef12")
          and "idle 61 min" in rows[1] and "ctx ~100k" in rows[1])
    print(("PASS  " if ok else "FAIL  ") + "the ledger line has five fields, header first (throwaway folder)")
    fails += not ok
    # THE READY LINE (2026-12-09): a ready handoff past the 80% line asks for /compact
    ok = (ready_line(True, int(cp.COMPACT_BUDGET * 0.9)) is not None
          and "/compact now" in ready_line(True, int(cp.COMPACT_BUDGET * 0.9))
          and ready_line(False, int(cp.COMPACT_BUDGET * 0.9)) is None
          and ready_line(True, int(cp.COMPACT_BUDGET * 0.1)) is None
          and ready_line(True, None) is None)
    print(("PASS  " if ok else "FAIL  ") + "ready line: only a ready handoff past the 80% line asks for /compact")
    fails += not ok
    print("prompt_gauge selftest: %d failed" % fails)
    return 1 if fails else 0


if __name__ == "__main__":
    if "--selftest" in sys.argv[1:]:
        sys.exit(_selftest())
    main()
