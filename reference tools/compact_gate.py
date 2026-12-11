"""THE COMPACTION GATE: the manager's side and the shared logic (kit v1.68).

The harness, not the manager, starts a compaction. This gate refuses every
AUTOMATIC compaction until the manager has marked a task finished and
written a handoff file, then lets the next one through with the handoff as
the summary's instructions, and the SessionStart hook puts the handoff back
into the new context word for word. hooks/pre_compact.py, hooks/post_compact.py
and hooks/session_start.py import this file (it sits next to them in tools/).

PURPOSE: marks a session READY for one compaction (--ready --handoff FILE),
  withdraws that mark, shows the gate's state, builds a mechanical digest of
  this session's transcript for a cheaper employee who writes the handoff
  (--digest), is the ONE overnight switch (--overnight on|off|status: the
  gate, the floor and the ledger's window line together), and holds the pure
  decide() the PreCompact hook calls: OFF, ALLOWED-MANUAL, ALLOWED-READY,
  ALLOWED-CEILING or REFUSED, with the standing or handoff instructions text
  that becomes the summary's guidance.
INTENT: Mazhron 2026-11-29: "I don't want the autocompact set to 200k.
  Because theres a big chance that some context we want will be cut out. I
  want whatever Claude is running at the time to decide what it should have
  in it's context (via a cheaper sub-agent), checkpoint like always, then
  choose to compact on it's own when it's completed a task and has recorded
  the context that it needs saved."

Usage:
  python tools/compact_gate.py --ready --handoff <file> [--task "<name>"]
  python tools/compact_gate.py --withdraw | --status | --digest
  python tools/compact_gate.py --overnight on|off|status [--label "<text>"] [--floor N]
  python tools/compact_gate.py --selftest

Search keys: compaction gate, compact gate, handoff, precompact refuse,
  autocompact, ready marker, overnight window, transcript digest.
See also: hooks/pre_compact.py (the gate), hooks/post_compact.py (the saved
summary and the HANDOFF KEPT check), hooks/session_start.py (the handoff
block first), docs/history/compact_gate_runs.txt (the trial's evidence),
tools/checkpoint.py (context_load, transcript folder).
"""
import argparse
import datetime
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)   # works from tools/ and from "reference tools/"

GATE_DIR_REL = os.path.join(".claude", "compact_gate")
LEDGER_REL = os.path.join("docs", "history", "compact_gate_runs.txt")
OVERNIGHT_REL = os.path.join("docs", "history", "overnight_windows.txt")
HANDOFF_MAX = 8000        # a handoff file longer than this is refused by --ready
FORM_MAX = 9500           # the instructions text, under the harness's 10,000
DIGEST_MAX = 24000
DEFAULT_CEILING = 850000
DEFAULT_FLOOR = 250000    # overnight only: the context size from which the harness may ask
SWITCH_STATE_REL = os.path.join(".claude", "compact_gate", "overnight.json")
_GATE_RE = re.compile(r'("compact_gate"\s*:\s*")(on|off)(")')
VERDICTS = ("OFF", "ALLOWED-MANUAL", "ALLOWED-READY", "ALLOWED-CEILING", "REFUSED")

STANDING = (
    "Write the summary so the work can continue without the lost turns.\n"
    "Keep: the task in progress and its next step.\n"
    "Keep: every ruling of the owner in his exact words, each with its date.\n"
    "Keep: the files changed and not yet released.\n"
    "Keep: the open questions put to the owner, each with the recommended answer.\n"
    "Keep: the employees still running and what each owes.\n"
    "Leave out: tool output, file contents, the standup digest and anything\n"
    "docs/history/days/ already holds, because the session start hook injects\n"
    "the digest again after the compaction.\n"
    "Plain text, no preamble."
)

HANDOFF_INTRO = (
    "The text under HANDOFF below was written by the session before this "
    "compaction and is the authority on what matters next. Reproduce it word "
    "for word in the summary under the heading HANDOFF, before anything else. "
    "Then, for anything the handoff lacks, apply this list.")


# ---------------------------------------------------------------- the forms

def standing_form():
    return STANDING


def handoff_form(text, rel_path="the handoff file"):
    """The handoff form: intro, the standing list, then the handoff text, all
    under FORM_MAX characters; a longer handoff is cut at a line end with one
    line naming the file that holds the rest."""
    head = HANDOFF_INTRO + "\n\n" + STANDING + "\n\nHANDOFF\n"
    room = FORM_MAX - len(head)
    text = text.strip("\n")
    if len(text) <= room:
        return head + text
    note = "\n[cut here: the rest is in %s]" % rel_path
    room -= len(note)
    cut = text[:max(0, room)]
    nl = cut.rfind("\n")
    if nl > 0:
        cut = cut[:nl]
    return head + cut + note


# ------------------------------------------------------------------ markers

def gate_dir(root=ROOT):
    return os.path.join(root, GATE_DIR_REL)


def _now():
    return datetime.datetime.now()


def _stamp(dt=None):
    return (dt or _now()).strftime("%Y-%m-%d %H:%M:%S")


def env_ids(stdin_session=None):
    """Every id this process can see; a missing one is ''."""
    return {"env_session": os.environ.get("CLAUDE_CODE_SESSION_ID", "") or "",
            "env_pid": os.environ.get("CLAUDE_PID", "") or "",
            "stdin_session": stdin_session or ""}


def _key(ids):
    k = ids.get("env_session") or ids.get("stdin_session") or \
        ("pid-" + ids["env_pid"] if ids.get("env_pid") else "unknown")
    return re.sub(r"[^A-Za-z0-9_-]", "_", k)[:64]


def read_marker(path):
    try:
        with open(path, encoding="utf-8") as fh:
            m = json.load(fh)
        return m if isinstance(m, dict) else None
    except Exception:
        return None


def find_marker(ids, root=ROOT):
    """(marker, path) of the newest marker sharing ANY non-empty id with
    `ids` (env session, env pid, stdin session), else (None, None)."""
    mine = {v for v in (ids.get("env_session"), ids.get("env_pid"),
                        ids.get("stdin_session")) if v}
    if not mine:
        return None, None
    files = glob.glob(os.path.join(gate_dir(root), "*.json"))
    for p in sorted(files, key=os.path.getmtime, reverse=True):
        m = read_marker(p)
        if not m:
            continue
        theirs = {v for v in (m.get("ids") or {}).values() if v}
        if mine & theirs:
            return m, p
    return None, None


def write_marker(path, marker):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(marker, fh, indent=1)


def set_state(path, state, **extra):
    """Rewrite a marker's state (and extra fields) in place; never raises."""
    try:
        m = read_marker(path) or {}
        m["state"] = state
        m.setdefault("times", {})[state] = _stamp()
        m.update(extra)
        write_marker(path, m)
        return True
    except Exception:
        return False


def handoff_text(marker, root=ROOT):
    """The handoff file's text for a marker, or None when unreadable/empty."""
    try:
        p = marker.get("handoff") or ""
        if not os.path.isabs(p):
            p = os.path.join(root, p)
        with open(p, encoding="utf-8") as fh:
            t = fh.read()
        return t if t.strip() else None
    except Exception:
        return None


def rel(path, root=ROOT):
    try:
        r = os.path.relpath(path, root)
        return path if r.startswith("..") else r.replace("\\", "/")
    except ValueError:
        return path


def is_ready(marker, root=ROOT):
    return bool(marker) and marker.get("state") == "ready" \
        and handoff_text(marker, root) is not None


# ------------------------------------------------------------------- decide

def decide(trigger, ctx_tokens, marker, gate_mode, ceiling, root=ROOT):
    """Pure (file reads aside): (verdict, instructions).
    OFF / ALLOWED-MANUAL / ALLOWED-READY / ALLOWED-CEILING / REFUSED."""
    if gate_mode != "on":
        return "OFF", ""
    ready = is_ready(marker, root)
    form = (handoff_form(handoff_text(marker, root) or "",
                         rel(marker.get("handoff", ""), root))
            if ready else standing_form())
    if trigger == "manual":
        return "ALLOWED-MANUAL", form
    if ready:
        return "ALLOWED-READY", form
    # A size that cannot be read may be a large one, and a refusal near the
    # model's limit fails the request: unknown counts as at the ceiling.
    if ctx_tokens is None or ctx_tokens >= ceiling:
        return "ALLOWED-CEILING", standing_form()
    return "REFUSED", ""


# ------------------------------------------------------------ gate ledger

GATE_LEDGER_HEADER = ("# COMPACT GATE RUNS (PreCompact hook): every request, any "
                      "verdict - date time | ws | stdin session (8) | env session "
                      "(8 or -) | env pid | trigger | ctx | verdict | seconds since "
                      "this session's previous line | handoff path or -\n")


def _parse_stamp(s):
    try:
        return datetime.datetime.strptime(s.strip(), "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def seconds_since_previous(ledger, session8, now):
    """Seconds since the previous ledger line of this session, or '-'."""
    try:
        with open(ledger, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 16384))
            tail = fh.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return "-"
    for ln in reversed(tail):
        if ln.startswith("#"):
            continue
        p = [x.strip() for x in ln.split("|")]
        if len(p) >= 10 and p[2] == session8:
            t = _parse_stamp(p[0])
            if t:
                return str(int((now - t).total_seconds()))
    return "-"


def append_gate_ledger(root, ws, ids, trigger, ctx, verdict, handoff="-", now=None):
    now = now or _now()
    path = os.path.join(root, LEDGER_REL)
    s8 = (ids.get("stdin_session") or "-")[:8]
    e8 = (ids.get("env_session") or "-")[:8]
    secs = seconds_since_previous(path, s8, now)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fresh = not os.path.isfile(path)
    with open(path, "a", encoding="utf-8") as fh:
        if fresh:
            fh.write(GATE_LEDGER_HEADER)
        fh.write("%s | %s | %s | %s | %s | %s | %s | %s | %s | %s\n" % (
            _stamp(now), ws, s8, e8, ids.get("env_pid") or "-", trigger, ctx,
            verdict, secs, handoff or "-"))


# --------------------------------------------------------------- ready etc.

def ready(root, handoff, task, ids, ctx=None, now=None):
    """(ok, one line). Refuses a missing, empty or oversize handoff."""
    p = handoff if os.path.isabs(handoff) else os.path.join(root, handoff)
    if not os.path.isfile(p):
        return False, "REFUSED: the handoff file is missing: %s" % handoff
    try:
        with open(p, encoding="utf-8") as fh:
            t = fh.read()
    except OSError as exc:
        return False, "REFUSED: the handoff file cannot be read: %s" % exc
    if not t.strip():
        return False, "REFUSED: the handoff file is empty: %s" % handoff
    if len(t) > HANDOFF_MAX:
        return False, ("REFUSED: the handoff is %d characters, over the %d limit; "
                       "shorten it: %s" % (len(t), HANDOFF_MAX, handoff))
    now = now or _now()
    marker = {"state": "ready", "handoff": os.path.abspath(p), "task": task or "",
              "ids": ids, "times": {"ready": _stamp(now)},
              "ctx_at_ready": ctx}
    mpath = os.path.join(gate_dir(root), _key(ids) + ".json")
    write_marker(mpath, marker)
    return True, ("READY: the next compaction of this session is allowed with the "
                  "handoff (%d characters, %s)" % (len(t), rel(p, root)))


def withdraw(root, ids):
    m, p = find_marker(ids, root)
    if not m:
        return False, "no marker for this session"
    set_state(p, "withdrawn")
    return True, "WITHDRAWN: the handoff file stays; the next compaction is refused again"


def overnight(root, on, label, ids, ws, now=None):
    """The window line the segment ledger reads. A second ON (or a second
    OFF) in a row appends nothing: the open window stays the one on record."""
    now = now or _now()
    path = os.path.join(root, OVERNIGHT_REL)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    word = "ON" if on else "OFF"
    last = last_window_line(root)
    if last.startswith(word + " | "):
        return last
    sid = (ids.get("env_session") or ids.get("stdin_session") or "-")[:8]
    line = "%s | %s | %s | %s | %s\n" % (word, now.strftime("%Y-%m-%d %H:%M"), ws, sid, label or "")
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(line)
    return line.strip()


def last_window_line(root=ROOT):
    try:
        with open(os.path.join(root, OVERNIGHT_REL), encoding="utf-8") as fh:
            lines = [ln.strip() for ln in fh if ln.strip() and not ln.startswith("#")]
        return lines[-1] if lines else ""
    except OSError:
        return ""


# ------------------------------------------------- the run's scratch sweep
# THE RUN'S SCRATCH SWEEP: scratch piles up on the system drive during an unattended
# run, so the scratch cleaner runs itself every hour or so while overnight or vacation mode
# is on, and once when it is turned off. The Stop hook calls sweep_if_due() while this
# machine is inside a run; the switch calls spawn_sweep() once at OFF. The cleaner runs as
# its own process (preserve_guard refuses an in-process import of it), detached and
# windowless, so neither the hook nor the switch waits on a big delete. In a run a copy's
# build folder goes after 2 hours unused (the cleaner's default is 12, which let a night's
# build folders outlive the night); at OFF the run is over, so 1 hour, the cleaner's floor.
# The folder in use is always newer.
SWEEP_EVERY_MIN = 60
SWEEP_BUILD_HOURS = 2
SWEEP_OFF_BUILD_HOURS = 1
SCRATCH_LEDGER_REL = os.path.join("docs", "history", "scratch_clean_runs.txt")
SWEEP_MARK_REL = os.path.join(GATE_DIR_REL, "sweep_spawned.txt")


def last_sweep_time(root=ROOT):
    """The later of the cleaner's last --apply ledger line and the last spawn
    mark (a sweep still deleting has written no ledger line yet), or None."""
    times = []
    try:
        with open(os.path.join(root, SCRATCH_LEDGER_REL), encoding="utf-8") as fh:
            applied = [ln for ln in fh if " | apply | " in ln]
        if applied:
            times.append(_parse_stamp(applied[-1].split(" | ")[0].strip() + ":00"))
    except OSError:
        pass
    try:
        with open(os.path.join(root, SWEEP_MARK_REL), encoding="utf-8") as fh:
            times.append(_parse_stamp(fh.read().strip()))
    except OSError:
        pass
    times = [t for t in times if t]
    return max(times) if times else None


def sweep_due(root=ROOT, now=None, every_min=SWEEP_EVERY_MIN):
    last = last_sweep_time(root)
    return last is None or ((now or _now()) - last).total_seconds() >= every_min * 60


def spawn_sweep(root=ROOT, build_hours=SWEEP_BUILD_HOURS, now=None):
    """Start the cleaner detached (--apply --quiet --build-hours N); True when
    started. A root with no tools/scratch_clean.py (a selftest's) starts nothing."""
    script = os.path.join(root, "tools", "scratch_clean.py")
    if not os.path.isfile(script):
        return False
    flags = 0
    if os.name == "nt":   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
        flags = 0x00000008 | 0x00000200 | 0x08000000
    try:
        subprocess.Popen([sys.executable, script, "--apply", "--quiet", "--build-hours", str(build_hours)],
                         cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True)
    except Exception:  # noqa: BLE001 - a sweep never breaks the hook or the switch
        return False
    try:
        os.makedirs(os.path.join(root, GATE_DIR_REL), exist_ok=True)
        with open(os.path.join(root, SWEEP_MARK_REL), "w", encoding="utf-8") as fh:
            fh.write(_stamp(now))
    except OSError:
        pass
    return True


def sweep_if_due(root=ROOT, now=None):
    """The Stop hook's call inside a run: one sweep an hour at most."""
    return spawn_sweep(root, SWEEP_BUILD_HOURS, now) if sweep_due(root, now) else False


# ------------------------------------------------- the one overnight switch
# THE OVERNIGHT SWITCH (Mazhron 2026-11-29: "I don't want this on all the
# time, I prefer having a human in the loop and /clear while I'm here. It's
# only meant for overnight work."). One command changes three things and one
# command puts all three back: the gate in the modes file, the floor in the
# project's local settings (the context size from which the harness may ASK
# for a compaction; the gate still decides), and the window line the segment
# ledger reads. Off leaves every harness default as the harness ships it.

def _read_json(path):
    """(dict, state): state is 'ok', 'absent' or 'bad'. A file that does not
    parse is never rewritten by this tool."""
    if not os.path.isfile(path):
        return {}, "absent"
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return (d, "ok") if isinstance(d, dict) else ({}, "bad")
    except Exception:
        return {}, "bad"


def _write_json(path, d):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=2)
        fh.write("\n")


def set_gate_mode(root, on):
    """Sets "compact_gate" in the install's modes file. The value is changed
    in place, so the file's own layout and its old-way notes stay as written."""
    path = os.path.join(root, ".claude", "rootstock_modes.json")
    want = "on" if on else "off"
    d, state = _read_json(path)
    if state == "bad":
        return "UNCHANGED (%s does not parse; set \"compact_gate\": \"%s\" by hand)" % (
            rel(path, root), want)
    if state == "ok":
        with open(path, encoding="utf-8", newline="") as fh:
            text = fh.read()
        if _GATE_RE.search(text):
            new = _GATE_RE.sub(lambda m: m.group(1) + want + m.group(3), text, count=1)
            if new != text:
                with open(path, "w", encoding="utf-8", newline="") as fh:
                    fh.write(new)
            return want
    d["compact_gate"] = want
    _write_json(path, d)
    return want


def set_floor(root, on, floor=DEFAULT_FLOOR):
    """Writes the floor on, and on off puts back exactly what was there
    before: the owner's own value if there was one, no key if there was none."""
    path = os.path.join(root, ".claude", "settings.local.json")
    spath = os.path.join(root, SWITCH_STATE_REL)
    d, state = _read_json(path)
    if state == "bad":
        return "UNCHANGED (%s does not parse)" % rel(path, root)
    st, _ = _read_json(spath)
    key = "autoCompactWindow"
    if on:
        if st.get("state") != "on":   # a second "on" never forgets the first one's memory
            st = {"state": "on", "had_key": key in d, "previous": d.get(key)}
        d[key] = int(floor)
        msg = "%d (the harness may ask from here; the gate decides)" % int(floor)
    else:
        if st.get("state") == "on":
            if st.get("had_key"):
                d[key] = st.get("previous")
                msg = "put back to %s, the value from before" % st.get("previous")
            else:
                d = dict((k, v) for k, v in d.items() if k != key)
                msg = "taken out, the harness default again"
        else:
            msg = "left as it is (this switch did not write it)"
        st = dict(st, state="off")
    if state == "ok" or d:
        _write_json(path, d)
    _write_json(spath, st)
    return msg


def overnight_switch(root, on, label, ids, ws, floor=DEFAULT_FLOOR, now=None):
    out = ["OVERNIGHT %s" % ("ON" if on else "OFF"),
           "  gate   : " + set_gate_mode(root, on),
           "  floor  : " + set_floor(root, on, floor),
           "  window : " + overnight(root, on, label, ids, ws, now)]
    if on:
        out.append("  NEXT   : start the overnight work in a NEW session (a running session may "
                   "not load the floor); after each finished task write a handoff and run "
                   "--ready --handoff <file>; in the morning run --overnight off.")
    else:
        if spawn_sweep(root, SWEEP_OFF_BUILD_HOURS, now):
            out.append("  sweep  : the scratch cleaner started (build folders unused %d h go; "
                       "its line lands in %s)" % (SWEEP_OFF_BUILD_HOURS, SCRATCH_LEDGER_REL.replace(os.sep, "/")))
        out.append("  NEXT   : read docs/history/compact_gate_runs.txt (every request and its "
                   "verdict) and run python tools/segment_ledger.py --compare.")
    return "\n".join(out)


ENV_WINDOW_KEYS = ("CLAUDE_CODE_AUTO_COMPACT_WINDOW", "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE")


def env_overrides(root=ROOT, env=None, user_settings=None):
    """THE ENV TRAP (2026-12-09, the Claude Code docs, model-config "Set the
    auto-compact window"): CLAUDE_CODE_AUTO_COMPACT_WINDOW overrides /autocompact
    and every autoCompactWindow setting, the floor too; CLAUDE_AUTOCOMPACT_PCT_OVERRIDE
    moves the trigger to that percent of the window. Either one, in the process
    environment or in any settings file's "env" block, makes the floor's numbers
    wrong. [(name, value, where)]. Never raises."""
    env = os.environ if env is None else env
    if user_settings is None:
        user_settings = os.path.join(os.path.expanduser("~"), ".claude", "settings.json")
    out = []
    for k in ENV_WINDOW_KEYS:
        if env.get(k):
            out.append((k, env.get(k), "the environment"))
    for p in (os.path.join(root, ".claude", "settings.json"),
              os.path.join(root, ".claude", "settings.local.json"), user_settings):
        try:
            d, _ = _read_json(p)
            e = d.get("env") if isinstance(d, dict) else None
        except Exception:  # noqa: BLE001
            e = None
        for k in ENV_WINDOW_KEYS:
            if isinstance(e, dict) and e.get(k) not in (None, ""):
                out.append((k, str(e.get(k)), rel(p, root)))
    return out


def overnight_status(root=ROOT, env=None, user_settings=None):
    md = read_modes(root)
    d, state = _read_json(os.path.join(root, ".claude", "settings.local.json"))
    last = last_window_line(root)
    on = md["compact_gate"] == "on"
    floor = d.get("autoCompactWindow")
    out = ["OVERNIGHT is %s" % ("ON" if on else "OFF"),
           "  gate   : %s (ceiling %s)" % (md["compact_gate"], md["compact_gate_ceiling"]),
           "  floor  : %s" % (floor if floor is not None else "none, the harness default"),
           "  window : %s" % (last or "none on record")]
    if on != last.startswith("ON | ") or (on and floor is None):
        out.append("  UNEVEN : the three do not agree; run --overnight on or --overnight off "
                   "to put them in step.")
    for k, v, where in (env_overrides(root, env, user_settings) if on else []):
        out.append("  ENV    : %s=%s in %s %s; remove it, or the floor's numbers are wrong "
                   "(the window is read when the session starts)." % (
                       k, v, where, "beats every autoCompactWindow, the floor too"
                       if k == "CLAUDE_CODE_AUTO_COMPACT_WINDOW" else
                       "moves the trigger to that percent of the window"))
    return "\n".join(out)


# ------------------------------------------------------------------- modes

def read_modes(root=ROOT):
    out = {"compact_gate": "off", "compact_gate_ceiling": DEFAULT_CEILING}
    try:
        with open(os.path.join(root, ".claude", "rootstock_modes.json"), encoding="utf-8") as fh:
            d = json.load(fh)
        for k in out:
            if k in d:
                out[k] = d[k]
    except Exception:
        pass
    return out


def _ws():
    try:
        sys.path.insert(0, HERE)
        import checkpoint as cp
        return cp.which_ws()
    except Exception:
        return "WS?"


# ------------------------------------------------------------------ digest

def _text_of(content):
    """(text, has_tool_result) from a message's content."""
    if isinstance(content, str):
        return content, False
    parts, tr = [], False
    for b in content or []:
        if isinstance(b, dict):
            if b.get("type") == "tool_result":
                tr = True
            elif b.get("type") == "text":
                parts.append(b.get("text") or "")
    return "\n".join(parts), tr


def digest_from_lines(lines, cap=DIGEST_MAX):
    """Mechanical extract of the records since the last compaction or the
    start: prompts word for word (1,500 each), each assistant turn's final
    text (1,200), files touched with counts, Agent dispatches, context load.
    Under `cap` characters, the newest kept when it must cut."""
    turns, files, agents, ctx = [], {}, [], None
    for ln in lines:
        try:
            r = json.loads(ln)
        except Exception:
            continue
        if not isinstance(r, dict):
            continue
        if r.get("isCompactSummary") or r.get("subtype") == "compact_boundary":
            turns, files, agents = [], {}, []
            continue
        if r.get("isSidechain"):
            continue
        msg = r.get("message") or {}
        u = msg.get("usage")
        if u:
            t = (int(u.get("input_tokens") or 0) + int(u.get("cache_read_input_tokens") or 0)
                 + int(u.get("cache_creation_input_tokens") or 0))
            if t > 0:
                ctx = t
        if r.get("type") == "user" and not r.get("isMeta"):
            text, tr = _text_of(msg.get("content"))
            if tr or not text.strip():
                continue
            turns.append({"prompt": text.strip()[:1500], "final": ""})
        elif r.get("type") == "assistant":
            c = msg.get("content")
            if isinstance(c, list):
                texts = [b.get("text") or "" for b in c
                         if isinstance(b, dict) and b.get("type") == "text"]
                if texts and texts[-1].strip() and turns:
                    turns[-1]["final"] = texts[-1].strip()[:1200]
                for b in c:
                    if not (isinstance(b, dict) and b.get("type") == "tool_use"):
                        continue
                    inp = b.get("input") or {}
                    if b.get("name") in ("Edit", "Write", "NotebookEdit"):
                        f = inp.get("file_path") or inp.get("notebook_path")
                        if f:
                            files[f] = files.get(f, 0) + 1
                    elif b.get("name") in ("Agent", "Task"):
                        agents.append(str(inp.get("description") or "(no description)")[:200])
    head = "COMPACT GATE DIGEST (mechanical; the input for the handoff writer)\n"
    tail = "\n== FILES WRITTEN OR EDITED (count)\n" + (
        "\n".join("  %s x%d" % (f, n) for f, n in files.items()) or "  (none)")
    tail += "\n== AGENT DISPATCHES\n" + (
        "\n".join("  - " + a for a in agents) or "  (none)")
    tail += "\n== CONTEXT LOAD\n  " + (("~%dk tokens" % (ctx // 1000)) if ctx else "unknown")
    blocks = ["== TURN %d\nUSER: %s\nFINAL: %s" % (i + 1, t["prompt"], t["final"] or "(none)")
              for i, t in enumerate(turns)]
    kept = list(blocks)
    cut = 0
    while kept and len(head + "\n".join(kept) + tail) > cap - 80:
        kept.pop(0)
        cut += 1
    note = "(%d older turns cut to fit)\n" % cut if cut else ""
    return head + note + "\n".join(kept) + tail


def find_transcript(session_id=None):
    try:
        sys.path.insert(0, HERE)
        import checkpoint as cp
        files = cp._transcript_files()
    except Exception:
        return None
    if session_id:
        for f in files:
            if os.path.splitext(os.path.basename(f))[0] == session_id:
                return f
    return files[0] if files else None


def digest(session_id=None):
    p = find_transcript(session_id or os.environ.get("CLAUDE_CODE_SESSION_ID"))
    if not p:
        return "(no transcript found for this project)"
    with open(p, encoding="utf-8", errors="replace") as fh:
        return digest_from_lines(fh.readlines())


# -------------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description="the compaction gate, the manager's side")
    ap.add_argument("--ready", action="store_true")
    ap.add_argument("--handoff")
    ap.add_argument("--task", default="")
    ap.add_argument("--withdraw", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--digest", action="store_true")
    ap.add_argument("--overnight", choices=("on", "off", "status"))
    ap.add_argument("--floor", type=int, default=DEFAULT_FLOOR)
    ap.add_argument("--label", default="")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return _selftest()
    ids = env_ids()
    if a.ready:
        if not a.handoff:
            print("REFUSED: --ready needs --handoff <file>")
            return 1
        ctx = None
        try:
            sys.path.insert(0, HERE)
            import checkpoint as cp
            ctx = cp.context_load()
        except Exception:
            pass
        ok, msg = ready(ROOT, a.handoff, a.task, ids, ctx)
        print(msg)
        return 0 if ok else 1
    if a.withdraw:
        ok, msg = withdraw(ROOT, ids)
        print(msg)
        return 0 if ok else 1
    if a.status:
        md = read_modes(ROOT)
        print("compact_gate: %s | ceiling: %s" % (md["compact_gate"], md["compact_gate_ceiling"]))
        m, p = find_marker(ids, ROOT)
        print("this session's marker: " + (("%s, handoff %s, task %r" % (
            m.get("state"), rel(m.get("handoff", ""), ROOT), m.get("task"))) if m else "none"))
        try:
            with open(os.path.join(ROOT, LEDGER_REL), encoding="utf-8") as fh:
                for ln in fh.read().splitlines()[-5:]:
                    print("  " + ln)
        except OSError:
            print("  (no gate ledger yet)")
        return 0
    if a.digest:
        print(digest())
        return 0
    if a.overnight == "status":
        print(overnight_status(ROOT))
        return 0
    if a.overnight:
        print(overnight_switch(ROOT, a.overnight == "on", a.label, ids, _ws(), a.floor))
        return 0
    ap.print_help()
    return 0


# ---------------------------------------------------------------- selftest

def _selftest():
    fails = 0

    def check(ok, name):
        nonlocal fails
        print(("PASS  " if ok else "FAIL  ") + name)
        fails += not ok

    tmp = tempfile.mkdtemp(prefix="compact_gate_")
    hf = os.path.join(tmp, "handoff.md")
    with open(hf, "w", encoding="utf-8") as fh:
        fh.write("TASK: demo\nNEXT: step two\n")
    ids = {"env_session": "sess-aaaa-1111", "env_pid": "4242", "stdin_session": "sess-bbbb-2222"}
    ok_, msg = ready(tmp, hf, "demo", ids, 1000)
    check(ok_ and "READY" in msg, "--ready writes a marker for a good handoff")
    m, mp = find_marker(ids, tmp)
    check(m is not None and m["state"] == "ready" and m["ids"] == ids, "the marker holds all three ids")
    # decide() over every row
    c = 850000
    check(decide("auto", 5, m, "off", c, tmp) == ("OFF", ""), "decide: gate off -> OFF, no instructions")
    v, i = decide("manual", 5, None, "on", c, tmp)
    check(v == "ALLOWED-MANUAL" and i == STANDING, "decide: manual, no marker -> ALLOWED-MANUAL, standing form")
    v, i = decide("manual", 5, m, "on", c, tmp)
    check(v == "ALLOWED-MANUAL" and "NEXT: step two" in i, "decide: manual, ready marker -> handoff form")
    v, i = decide("auto", 5, m, "on", c, tmp)
    check(v == "ALLOWED-READY" and "NEXT: step two" in i and "HANDOFF" in i, "decide: auto + ready -> ALLOWED-READY, handoff form")
    v, i = decide("auto", c, None, "on", c, tmp)
    check(v == "ALLOWED-CEILING" and i == STANDING, "decide: auto, not ready, at the ceiling -> ALLOWED-CEILING")
    v, i = decide("auto", c - 1, None, "on", c, tmp)
    check(v == "REFUSED" and i == "", "decide: auto, not ready, below the ceiling -> REFUSED")
    v, i = decide("auto", None, None, "on", c, tmp)
    check(v == "ALLOWED-CEILING" and i == STANDING,
          "decide: auto, ctx unknown, not ready -> ALLOWED-CEILING (an unknown size may be a large one)")
    spent = dict(m, state="consumed")
    check(decide("auto", 5, spent, "on", c, tmp)[0] == "REFUSED", "decide: a consumed marker is not ready")
    gone = dict(m, handoff=os.path.join(tmp, "nope.md"))
    check(decide("auto", 5, gone, "on", c, tmp)[0] == "REFUSED", "decide: ready but the handoff file unreadable -> REFUSED")
    # the forms' limits
    check(len(STANDING) < 1200 and STANDING.count("\n") <= 10, "standing form: about ten lines")
    big = "\n".join("line %d %s" % (n, "x" * 60) for n in range(400))
    f = handoff_form(big, "docs/handoff.md")
    check(len(f) <= FORM_MAX and "docs/handoff.md" in f.splitlines()[-1] and "cut here" in f,
          "handoff form: a long handoff is cut under %d at a line end, naming the file" % FORM_MAX)
    check(len(handoff_form("short")) < FORM_MAX and handoff_form("short").endswith("short"),
          "handoff form: a short handoff is whole")
    # --ready refusals
    ok_, msg = ready(tmp, os.path.join(tmp, "missing.md"), "", ids)
    check(not ok_ and "missing" in msg, "--ready refuses a missing file")
    empty = os.path.join(tmp, "empty.md")
    open(empty, "w", encoding="utf-8").write("  \n")
    ok_, msg = ready(tmp, empty, "", ids)
    check(not ok_ and "empty" in msg, "--ready refuses an empty file")
    over = os.path.join(tmp, "over.md")
    open(over, "w", encoding="utf-8").write("x" * (HANDOFF_MAX + 1))
    ok_, msg = ready(tmp, over, "", ids)
    check(not ok_ and "over the" in msg, "--ready refuses an oversize file")
    # matching on any one id
    for k in ("env_session", "env_pid", "stdin_session"):
        probe = {"env_session": "", "env_pid": "", "stdin_session": ""}
        probe[k] = ids[k]
        mm, _ = find_marker(probe, tmp)
        check(mm is not None, "marker matches on %s alone" % k)
    mm, _ = find_marker({"env_session": "other", "env_pid": "1", "stdin_session": "zzz"}, tmp)
    check(mm is None, "a stranger's ids match nothing")
    # state changes
    check(set_state(mp, "consumed", trigger="auto") and read_marker(mp)["state"] == "consumed",
          "set_state: consumed")
    ok_, msg = withdraw(tmp, ids)
    check(ok_ and read_marker(mp)["state"] == "withdrawn", "--withdraw sets withdrawn, the file stays")
    check(os.path.isfile(hf), "the handoff file is untouched")
    # gate ledger: seconds since the previous line of the session
    t0 = datetime.datetime.now().replace(microsecond=0)
    append_gate_ledger(tmp, "WS1", ids, "auto", "ctx ~9k", "REFUSED", "-", t0)
    append_gate_ledger(tmp, "WS1", ids, "auto", "ctx ~9k", "REFUSED", "-", t0 + datetime.timedelta(seconds=37))
    ll = open(os.path.join(tmp, LEDGER_REL), encoding="utf-8").read().splitlines()
    check(ll[0].startswith("#") and len(ll) == 3 and ll[2].split(" | ")[8] == "37"
          and ll[1].split(" | ")[8] == "-" and len(ll[2].split(" | ")) == 10,
          "gate ledger: header, 10 fields, seconds since the previous line of the session")
    # overnight
    line = overnight(tmp, True, "demo", ids, "WS1", t0)
    overnight(tmp, False, "demo", ids, "WS1", t0)
    ol = open(os.path.join(tmp, OVERNIGHT_REL), encoding="utf-8").read().splitlines()
    check(line.startswith("ON | ") and len(ol) == 2 and ol[1].startswith("OFF | "), "--overnight appends ON and OFF lines")
    # the run's scratch sweep: once an hour at most, a spawn mark counts
    sroot = tempfile.mkdtemp(prefix="compact_gate_sweep_")
    check(sweep_due(sroot, t0) and last_sweep_time(sroot) is None, "sweep: due when the cleaner never ran")
    os.makedirs(os.path.join(sroot, "docs", "history"))
    with open(os.path.join(sroot, SCRATCH_LEDGER_REL), "w", encoding="utf-8") as fh:
        fh.write("# when | mode\n%s | apply | 0 | 0 | 0.0 | 0 | stray 0\n"
                 % (t0 - datetime.timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M"))
    check(not sweep_due(sroot, t0), "sweep: not due 30 minutes after an apply line")
    check(sweep_due(sroot, t0 + datetime.timedelta(minutes=31)), "sweep: due an hour after the apply line")
    check(spawn_sweep(sroot, SWEEP_BUILD_HOURS, t0) is False
          and not os.path.exists(os.path.join(sroot, SWEEP_MARK_REL)), "sweep: a root with no cleaner starts nothing")
    os.makedirs(os.path.join(sroot, GATE_DIR_REL))
    with open(os.path.join(sroot, SWEEP_MARK_REL), "w", encoding="utf-8") as fh:
        fh.write(_stamp(t0 + datetime.timedelta(minutes=40)))
    check(not sweep_due(sroot, t0 + datetime.timedelta(minutes=61)),
          "sweep: a spawn mark newer than the ledger holds the next sweep off")
    check(not sweep_if_due(sroot, t0 + datetime.timedelta(minutes=61)), "sweep_if_due: nothing when not due")
    # the one switch: gate, floor and window together, and all three put back
    sw = tempfile.mkdtemp(prefix="compact_gate_switch_")
    os.makedirs(os.path.join(sw, ".claude"))
    mp = os.path.join(sw, ".claude", "rootstock_modes.json")
    lp = os.path.join(sw, ".claude", "settings.local.json")
    with open(mp, "w", encoding="utf-8") as fh:
        fh.write('{\n  "other": 1,\n  "compact_gate": "off",\n  "_old_way": {\n'
                 '    "compact_gate": "off - the note that must not change"\n  }\n}\n')
    with open(lp, "w", encoding="utf-8") as fh:
        fh.write('{"idleCompaction": false, "autoCompactWindow": 400000}\n')
    rep = overnight_switch(sw, True, "night one", ids, "WS1", 250000, t0)
    overnight_switch(sw, True, "night one again", ids, "WS1", 300000, t0)
    mt = open(mp, encoding="utf-8").read()
    ld = json.load(open(lp, encoding="utf-8"))
    wl = open(os.path.join(sw, OVERNIGHT_REL), encoding="utf-8").read().splitlines()
    check(rep.startswith("OVERNIGHT ON") and '"compact_gate": "on"' in mt
          and "off - the note that must not change" in mt and '"other": 1' in mt
          and ld == {"idleCompaction": False, "autoCompactWindow": 300000} and len(wl) == 1
          and "OVERNIGHT is ON" in overnight_status(sw) and "UNEVEN" not in overnight_status(sw),
          "overnight on: gate on in place, floor written, one window line, a second on adds none")
    _none = os.path.join(sw, "no-user-settings.json")
    check("ENV    : CLAUDE_CODE_AUTO_COMPACT_WINDOW=1000000 in the environment"
          in overnight_status(sw, {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "1000000"}, _none)
          and "ENV " not in overnight_status(sw, {}, _none),
          "status names an env window that beats every setting (the env trap)")
    overnight_switch(sw, False, "", ids, "WS1", 250000, t0)
    overnight_switch(sw, False, "", ids, "WS1", 250000, t0)
    mt = open(mp, encoding="utf-8").read()
    ld = json.load(open(lp, encoding="utf-8"))
    wl = open(os.path.join(sw, OVERNIGHT_REL), encoding="utf-8").read().splitlines()
    check('"compact_gate": "off",' in mt and ld == {"idleCompaction": False, "autoCompactWindow": 400000}
          and len(wl) == 2 and "OVERNIGHT is OFF" in overnight_status(sw),
          "overnight off: gate off, the owner's own floor value put back, off twice changes nothing more")
    bare = tempfile.mkdtemp(prefix="compact_gate_bare_")
    overnight_switch(bare, True, "", ids, "WS1", 250000, t0)
    on_ok = (read_modes(bare)["compact_gate"] == "on"
             and json.load(open(os.path.join(bare, ".claude", "settings.local.json"),
                                encoding="utf-8")) == {"autoCompactWindow": 250000})
    overnight_switch(bare, False, "", ids, "WS1", 250000, t0)
    check(on_ok and read_modes(bare)["compact_gate"] == "off"
          and json.load(open(os.path.join(bare, ".claude", "settings.local.json"),
                             encoding="utf-8")) == {},
          "overnight on a bare install: both files made, and off leaves no floor behind")
    with open(lp, "w", encoding="utf-8") as fh:
        fh.write("{ not json")
    check(set_floor(sw, True).startswith("UNCHANGED") and open(lp, encoding="utf-8").read() == "{ not json",
          "a settings file that does not parse is reported and never rewritten")
    # digest from a fake transcript
    def rec(**k):
        return json.dumps(k)
    fake = [
        rec(type="user", message={"content": "old prompt"}),
        rec(type="user", isCompactSummary=True, message={"content": "summary"}),
        rec(type="user", message={"content": "do the thing " + "p" * 2000}),
        rec(type="assistant", message={"content": [
            {"type": "text", "text": "working"},
            {"type": "tool_use", "name": "Edit", "input": {"file_path": "a.py"}},
            {"type": "tool_use", "name": "Edit", "input": {"file_path": "a.py"}},
            {"type": "tool_use", "name": "Agent", "input": {"description": "audit it"}}],
            "usage": {"input_tokens": 10, "cache_read_input_tokens": 90000}}),
        rec(type="user", message={"content": [{"type": "tool_result", "content": "x"}]}),
        rec(type="assistant", message={"content": [{"type": "text", "text": "done " + "f" * 2000}]}),
    ]
    d = digest_from_lines(fake)
    check("old prompt" not in d and "do the thing" in d and "a.py x2" in d and "audit it" in d
          and "~90k" in d and "p" * 1487 in d and "p" * 1488 not in d,
          "digest: since the last compaction, prompt capped at 1,500, files counted, agents, context load")
    manyturns = []
    for n in range(200):
        manyturns.append(rec(type="user", message={"content": "prompt %d %s" % (n, "q" * 1000)}))
        manyturns.append(rec(type="assistant", message={"content": [{"type": "text", "text": "r%d" % n}]}))
    d = digest_from_lines(manyturns)
    check(len(d) <= DIGEST_MAX and "prompt 199" in d and "prompt 0 " not in d and "older turns cut" in d,
          "digest: under the cap, newest kept")
    print("compact_gate selftest: %d failed" % fails)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
