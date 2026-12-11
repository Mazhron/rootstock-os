"""PreCompact hook: ledger every compaction (Tier 1, #4).

Appends one line to docs/history/compact_runs.txt - when, which WS,
version, manual/auto, context load, unbanked task count, then the session
(first 8) and the overnight mode as two trailing fields - so we can see
how often the lossy summary fires versus our lossless checkpoints. The
SessionStart hook re-injects the standup digest right after, which is the
real recovery; this hook only keeps the receipt.

Answers `--selftest` (house pattern: PASS/FAIL lines on a stub ledger,
never the real one).

PURPOSE: PreCompact hook that appends one ledger line per compaction (when,
  workstation, version, manual or auto trigger, context load, unbanked task
  count, then the session and the mode trailing: eight fields) to
  docs/history/compact_runs.txt, and on an auto trigger tells the
  manager the session_start hook will re-inject the standup digest right
  after; also clears diet_guard's RE-READ marks for this session (via
  forget_session_reads(), imported defensively) since a compaction empties
  what was "already in context."; with the modes key compact_gate = "on"
  (THE COMPACTION GATE, 2026-11-29) it refuses every automatic compaction
  (exit 2) until tools/compact_gate.py --ready names a handoff, then allows
  it and prints the handoff form as the summary's instructions, and ledgers
  every request in docs/history/compact_gate_runs.txt.
INTENT: keeps a receipt of how often the harness's lossy auto-compact fires
  versus the project's lossless checkpoints, so the pattern is visible
  without re-reading anything; and (the gate) lets the running session
  decide what its summary must keep instead of a fixed autocompact point.

Search keys: compact hook, auto compact ledger, compaction count, re-read
marks, forget_session_reads.
See also: tools/compact_gate.py (decide(), the markers); docs/history/
compact_gate_runs.txt (the gate's ledger); docs/history/compact_runs.txt (the ledger); tools/hooks/
session_start.py (the recovery); REPORTING_METHOD.md (the Ledger rule);
tools/hooks/diet_guard.py (the RE-READ marks this hook clears).
"""
import datetime
import os
import sys

from _hooklib import ROOT, emit, mode, project_version, read_input
import checkpoint as cp

try:
    from diet_guard import forget_session_reads  # RE-READ marks don't outlive a compaction
except Exception:
    forget_session_reads = None  # diet_guard missing or broken - this hook must never crash

DEFAULT_LEDGER = os.path.join(ROOT, "docs", "history", "compact_runs.txt")


def ledger_line(ws, version, trigger, ctx, n, now, session="unknown", overnight=False):
    """The one data line this hook appends per compaction. Two TRAILING fields
    (IQ-383, 2026-12-08): the session's first 8 characters and the mode, so
    the standup can tell an overnight or vacation test run from a work
    session; old readers split on ' | ' and read the first six unchanged."""
    return "%s | %s | %s | %s | %s | tasks %d | session %s | mode %s\n" % (
        now.strftime("%Y-%m-%d %H:%M"), ws, version, trigger, ctx, n,
        (session or "unknown")[:8], "overnight" if overnight else "off")


def overnight_on(root=ROOT):
    """True when the one overnight switch (the one vacation mode uses too) is on."""
    try:
        import compact_gate as cg
        return cg._read_json(os.path.join(root, cg.SWITCH_STATE_REL))[0].get("state") == "on"
    except Exception:
        return False   # an unreadable switch is 'off'; the ledger is evidence only


def session8(ids):
    """First 8 characters of the session id, from the ids dict or a bare id."""
    if not isinstance(ids, dict):
        ids = {"stdin_session": ids or ""}
    return ((ids.get("env_session") or ids.get("stdin_session") or "unknown")[:8]) or "unknown"


def append_ledger(ws, version, trigger, ctx, n, now, ledger=DEFAULT_LEDGER,
                  session="unknown", overnight=False):
    new = not os.path.isfile(ledger)
    with open(ledger, "a", encoding="utf-8") as fh:
        if new:
            fh.write("# COMPACT RUNS (PreCompact hook): every harness "
                     "compaction - when | WS | version | manual/auto | "
                     "context load | unbanked tasks | session (first 8) | "
                     "mode overnight/off (the last two from 2026-12-08). "
                     "Read the TAIL.\n")
        fh.write(ledger_line(ws, version, trigger, ctx, n, now, session, overnight))


DEFAULT_CEILING = 850000


def _gate_on():
    try:
        return mode("compact_gate", "off") == "on"
    except Exception:
        return False   # an unreadable switch is the old way


def own_context(data):
    """Context tokens of THE SESSION THAT ASKED: the last usage record of the
    hook's own transcript_path. With two to four sessions open on one
    project the newest transcript may be another session's (the trial's
    finding, 2026-11-29), so the project-wide probe is only the fallback."""
    import json
    path = (data or {}).get("transcript_path") or ""
    if path and os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as fh:
                lines = fh.readlines()
        except OSError:
            lines = []
        for ln in reversed(lines[-400:]):
            try:
                u = (json.loads(ln).get("message") or {}).get("usage")
            except Exception:
                continue
            if not u:
                continue
            total = (int(u.get("input_tokens") or 0)
                     + int(u.get("cache_read_input_tokens") or 0)
                     + int(u.get("cache_creation_input_tokens") or 0))
            if total > 0:
                return total
    return cp.context_load()


def verdict_on_error(trigger, ctx_err, ctx_tokens, ceiling):
    """The failure direction when the gate itself throws, pure and on
    purpose (the flag pass's finding, 2026-11-29). A compaction the owner
    typed always passes, an error or not. A refusal only delays an
    automatic one (the harness asks again), so an error below the ceiling
    REFUSES; but a refusal at or near the model's limit fails the request,
    so at or above the ceiling, or when the size is unknown (it may be
    large), the compaction is ALLOWED with the standing form."""
    if trigger == "manual":
        return "ALLOWED-MANUAL"
    if ctx_err or ctx_tokens is None or ctx_tokens >= ceiling:
        return "ALLOWED-CEILING"
    return "REFUSED"


def gate_main(data):
    """THE COMPACTION GATE (2026-11-29). With the switch on: refuse an
    automatic compaction (exit 2, stderr names the command) unless a ready
    marker exists or the context is at the ceiling; on an allowed one print
    ONLY the instructions text on stdout (no JSON in this mode)."""
    import compact_gate as cg
    trigger = data.get("trigger", "?")
    ids = cg.env_ids(data.get("session_id"))
    ws = cp.which_ws()
    ctx_tokens, ctx_err = None, False
    try:
        ctx_tokens = own_context(data)
    except Exception:
        ctx_err = True
    ceiling = DEFAULT_CEILING
    verdict, instr, marker, mpath = "REFUSED", "", None, None
    try:
        ceiling = int(mode("compact_gate_ceiling", DEFAULT_CEILING))
        marker, mpath = cg.find_marker(ids, ROOT)
        verdict, instr = cg.decide(trigger, ctx_tokens, marker, "on", ceiling, ROOT)
    except Exception:
        verdict = verdict_on_error(trigger, ctx_err, ctx_tokens, ceiling)
        instr = cg.standing_form() if verdict != "REFUSED" else ""
    ctx = "ctx ~%dk" % (ctx_tokens // 1000) if ctx_tokens else "ctx ?"
    used_handoff = (bool(marker) and cg.is_ready(marker, ROOT)
                    and verdict.startswith("ALLOWED") and cg.HANDOFF_INTRO in instr)
    hpath = cg.rel(marker.get("handoff", ""), ROOT) if used_handoff else "-"
    try:
        cg.append_gate_ledger(ROOT, ws, ids, trigger, ctx, verdict, hpath)
    except Exception:
        pass   # the ledger is evidence, never a reason to fail the turn
    if verdict == "REFUSED":
        sys.stderr.write("compaction refused by the gate: no handoff is ready. When the "
                         "task is finished and its context is recorded, run: python "
                         "tools/compact_gate.py --ready --handoff <file>\n")
        sys.exit(2)
    if verdict == "OFF":
        return
    forget = data.get("session_id") or "unknown"
    if forget_session_reads:
        try:
            forget_session_reads(forget)
        except Exception:
            pass
    try:
        n = cp.load().get(ws, (0, ""))[0]
        append_ledger(ws, project_version(), trigger, ctx, n, datetime.datetime.now(),
                      session=session8(ids), overnight=overnight_on())
    except Exception:
        pass
    if used_handoff and mpath:
        cg.set_state(mpath, "consumed", consumed_trigger=trigger)
    sys.stdout.write(instr)
    sys.stdout.flush()


def main():
    data = read_input()
    if _gate_on():
        return gate_main(data)
    trigger = data.get("trigger", "?")
    if forget_session_reads:
        try:
            forget_session_reads(data.get("session_id") or "unknown")
        except Exception:
            pass  # a guard must never crash the turn
    ws = cp.which_ws()
    n = cp.load().get(ws, (0, ""))[0]
    load_ = cp.context_load()
    ctx = "ctx ~%dk" % (load_ // 1000) if load_ else "ctx ?"
    try:
        import compact_gate as cg
        sess = session8(cg.env_ids(data.get("session_id")))
    except Exception:
        sess = session8(data.get("session_id"))
    append_ledger(ws, project_version(), trigger, ctx, n,
                  datetime.datetime.now(), session=sess, overnight=overnight_on())
    if trigger == "auto":
        emit({"systemMessage": "[hook] auto-compact fired (%s, %d unbanked "
                               "tasks) - the summary is lossy; the standup "
                               "digest will be re-injected after it."
                               % (ctx, n)})


def _selftest():
    """Appends to a temp ledger only - never touches the real one."""
    import tempfile
    fails = 0
    tmpdir = tempfile.mkdtemp()
    ledger = os.path.join(tmpdir, "compact_runs.txt")
    now = datetime.datetime(2026, 9, 13, 12, 0)
    append_ledger("WS1", "0.1.0-alpha", "pipe-test", "ctx ~1k", 3, now,
                  ledger=ledger)
    lines = open(ledger, encoding="utf-8").readlines()
    ok = len(lines) == 2 and lines[0].startswith("# COMPACT RUNS")
    print(("PASS  " if ok else "FAIL  ") + "header line written on a new ledger")
    fails += not ok
    line = ledger_line("WS1", "0.1.0-alpha", "pipe-test", "ctx ~1k", 3, now)
    ok = len(line.rstrip("\n").split(" | ")) == 8
    print(("PASS  " if ok else "FAIL  ") + "data line carries the 6 old fields and the 2 trailing ones")
    fails += not ok
    on_f = ledger_line("WS1", "0.1.0", "auto", "ctx ~1k", 3, now,
                       session="abcdef1234567890", overnight=True).rstrip("\n").split(" | ")
    ok = on_f[:6] == ["2026-09-13 12:00", "WS1", "0.1.0", "auto", "ctx ~1k", "tasks 3"] \
        and on_f[6:] == ["session abcdef12", "mode overnight"]
    print(("PASS  " if ok else "FAIL  ") + "switch on: '| session <first 8> | mode overnight' trails the old six")
    fails += not ok
    off_f = ledger_line("WS1", "0.1.0", "auto", "ctx ~1k", 3, now,
                        session="abcdef1234567890").rstrip("\n").split(" | ")
    ok = off_f[6:] == ["session abcdef12", "mode off"]
    print(("PASS  " if ok else "FAIL  ") + "switch off: '| session <first 8> | mode off' trails the old six")
    fails += not ok
    ok = session8({"env_session": "", "stdin_session": "1234567890"}) == "12345678" \
        and session8({"env_session": "", "stdin_session": ""}) == "unknown"
    print(("PASS  " if ok else "FAIL  ") + "session8 takes the first 8 characters, 'unknown' when no id")
    fails += not ok
    # the real switch, read through compact_gate._read_json, on a temp root
    import compact_gate as _cg
    sroot = tempfile.mkdtemp()
    os.makedirs(os.path.join(sroot, ".claude", "compact_gate"))
    ok = overnight_on(sroot) is False
    sw = os.path.join(sroot, _cg.SWITCH_STATE_REL)
    with open(sw, "w", encoding="utf-8") as fh:
        fh.write('{"state": "on"}')
    ok = ok and overnight_on(sroot) is True
    with open(sw, "w", encoding="utf-8") as fh:
        fh.write('{"state": "off"}')
    ok = ok and overnight_on(sroot) is False
    print(("PASS  " if ok else "FAIL  ") + "overnight_on reads the switch file (absent/off False, on True)")
    fails += not ok

    # forget_session_reads: guarded import never crashes, and when diet_guard
    # is present (it is, in this repo) it actually clears the session's
    # RE-READ marks - tested on a plain dict so no real state file is touched.
    if forget_session_reads:
        fake_state = {"sessions": {"x": {"admitted_reads": {"a": "1:2"},
                                          "reread_offered": {"a": 1}}}}
        forget_session_reads("x", fake_state)
        ok = ("admitted_reads" not in fake_state["sessions"]["x"]
              and "reread_offered" not in fake_state["sessions"]["x"])
    else:
        ok = True  # diet_guard not importable - the guarded import degraded safely
    print(("PASS  " if ok else "FAIL  ")
          + "forget_session_reads clears this session's RE-READ marks (or degrades safely)")
    fails += not ok

    # THE COMPACTION GATE: off is the old way, byte for byte; on is tested by
    # tools/compact_gate.py --selftest (decide) and by the fired run.
    import io
    import contextlib
    try:
        import compact_gate as cg
        ok = cg.decide("auto", 900000, None, "off", 850000) == ("OFF", "")
    except Exception:
        ok = False
    print(("PASS  " if ok else "FAIL  ") + "gate off: decide() answers OFF with no instructions")
    fails += not ok
    ok = not _gate_on() or mode("compact_gate") == "on"
    print(("PASS  " if ok else "FAIL  ") + "gate switch readable")
    fails += not ok
    rdir = tempfile.mkdtemp(prefix="gate_pre_")
    hand = os.path.join(rdir, "h.md")
    open(hand, "w", encoding="utf-8").write("NEXT: finish the demo\n")
    gids = {"env_session": "", "env_pid": "", "stdin_session": "selftest-session-id"}
    cg.ready(rdir, hand, "demo", gids)
    gm, gp = cg.find_marker(gids, rdir)
    gv, gi = cg.decide("auto", 10, gm, "on", 850000, rdir)
    ok = gv == "ALLOWED-READY" and "NEXT: finish the demo" in gi
    print(("PASS  " if ok else "FAIL  ") + "gate on, ready marker: allowed with the handoff form")
    fails += not ok
    ok = cg.decide("auto", 10, None, "on", 850000, rdir)[0] == "REFUSED"
    print(("PASS  " if ok else "FAIL  ") + "gate on, no marker, below the ceiling: refused")
    fails += not ok
    tpath = os.path.join(tmpdir, "own.jsonl")
    with open(tpath, "w", encoding="utf-8") as fh:
        fh.write('{"message": {"usage": {"input_tokens": 5, "cache_read_input_tokens": 300, '
                 '"cache_creation_input_tokens": 20}}}\n{"type": "system"}\n')
    ok = own_context({"transcript_path": tpath}) == 325
    print(("PASS  " if ok else "FAIL  ") + "own_context: the size comes from the hook's own transcript_path")
    fails += not ok
    ok = (verdict_on_error("manual", False, 10, 850000) == "ALLOWED-MANUAL"
          and verdict_on_error("auto", False, 10, 850000) == "REFUSED"
          and verdict_on_error("auto", False, None, 850000) == "ALLOWED-CEILING"
          and verdict_on_error("auto", True, 10, 850000) == "ALLOWED-CEILING"
          and verdict_on_error("auto", False, 850000, 850000) == "ALLOWED-CEILING")
    print(("PASS  " if ok else "FAIL  ") + "the gate throws: a typed one passes, an unknown size or the ceiling allows, the rest is refused")
    fails += not ok

    print("pre_compact selftest: %d failed" % fails)
    return 1 if fails else 0


if __name__ == "__main__":
    if "--selftest" in sys.argv[1:]:
        sys.exit(_selftest())
    main()
