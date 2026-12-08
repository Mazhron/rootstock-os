"""Ledger trends -> PROPOSALS: the learning loop's closing step, read-only.

the CEO's ask 2026-09-10 ("Is Rootstock implementing learning loops?"):
the ledgers already MEASURE (usage, tests, links, heat, employees,
compactions); this script reads their tails, compares them with the
THRESHOLDS below and prints proposed rule changes for the owner. It never
applies anything - a proposal is a sentence at standup, and the owner
decides. Standup calls it after THE BUDGET; run it alone any time.

Proposals (each names its ledger and the number that crossed):
  usage_daily.txt   >= N CHECK verdicts in the last 7 lines -> the read
                    diet is slipping; a rising whole-file-read average
  test_runs.txt     >= N FAIL lines in the last 10 -> a flaky group
  wiki_link_runs.txt  dead links > 0 -> fix them (the list is in
                    wiki_links.txt)
  wiki_heat_runs.txt  ACTIVE-UNREAD cold sections >= N -> propose a heading
                      check (cold by read count alone is never a shelf
                      reason - the CEO 2026-09-10; see wiki_heat WHY COLD)
  usage_daily.txt     read-diet CHECKs and big reads point at
                      docs/history/big_reads.txt (per-file, with the fix)
                    (candidates in wiki_heat.txt; nothing moves without
                    the owner's word)
  SUBAGENTS.md ledger  a model's CORRECTED+FAILED share > 25% of its last
                    10 lines -> the escalation rule (SUBAGENTS rule 6)
  compact_runs.txt  >= N compactions in the last 7 days -> checkpoint
                    earlier
  readme_audit_runs.txt  >= N kit-folder commits or >= N days since the last
                    README audit -> run the four-employee cross-reference
                    (tools/readme_audit.py; the lint is the mechanical layer)
  delete_grants.txt / retired_files.txt  informational counts
  11. open_questions.txt  an OPEN question waited past open_question_days ->
                    ask the CEO or resolve it
  12. digest_size.txt   the newest standup digest exceeds digest_warn_bytes ->
                    trim a tail or split a block
  13. loop_runs.txt     a run_all group's last run is older than its entry
                    in loop_stale_days -> the loop law says the main loop
                    calls it; check the session_start hook
When the set of proposals differs from the last run's, one line goes to
docs/history/proposal_runs.txt so the loop has its own history.

THE THRESHOLDS FILE (the CEO's ruling 2026-09-14): these numbers are
proposal-only - nothing here refuses a tool call or protects anything, so
they are NOT safety wiring (unlike the diet guard's constants, which stay
in code). DEFAULTS below are the script's; the owner's tuned numbers live
in .claude/trend_limits.json (COMMITTED, mirrors .claude/fanout_limits.json),
read fresh on every call. `--limits` prints the effective value and its
source (default/json) for every key.

PURPOSE: Reads the tails of the project's history ledgers (usage, tests,
  wiki links, wiki heat, employee corrections, compactions, README audit,
  intent claims, corrections, systems audit, open questions, digest size,
  the run_all loop, the lesson loop, the retrieval evaluation, the grain
  scan), plus one thing that is not a ledger: the kit clone three folders
  up or beside the project (`git log -1` there, read-only, and a byte
  comparison of the project's own kit folder against it, for the push
  schedule of a project that publishes from such a folder; a receiving
  project has none and that rule is silent), compares them against
  tunable thresholds, and prints proposed rule changes, each tagged [DO]
  (a script, hook or employee carries it out in the reply that reads it)
  or [ASK] (only the owner can answer); it applies nothing itself and
  writes one file: a line appended to docs/history/proposal_runs.txt when
  the set of proposals changed (never with --no-record).
INTENT: the CEO's ask 2026-09-10: 'Is Rootstock implementing learning
  loops?' Extended 2026-09-14: open questions get a nudge past N days, and
  the thresholds move to a data file the owner tunes (security and cost/
  efficiency come first; these numbers carry neither, so they are safe to
  externalize).

Search keys: learning loop, proposals, ledger trends, thresholds, rule
change proposal, standup proposals, escalation, cold shelf sweep, open
questions nudge, digest size, loop staleness, trend limits.
See also: tools/standup.py (prints this block); docs/systems/tooling.md
(the learning loop); SUBAGENTS.md rule 6 (escalation); tools/wiki_heat.py;
tools/check_wiki_links.py; tools/usage_report.py; tools/open_questions.py;
.claude/trend_limits.json; .claude/fanout_limits.json (the sibling
pattern); WORKFLOWS.md "Track an open question to the CEO".
"""
import datetime
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HIST = os.path.join(ROOT, "docs", "history")
RUNS = os.path.join(HIST, "proposal_runs.txt")
CONFIG = os.path.join(ROOT, ".claude", "trend_limits.json")  # COMMITTED: the owner's tuned numbers
DEFAULTS = {
    "usage_check_days": 3,      # CHECK verdicts among the last 7 daily lines
    "usage_big_reads": 8,       # avg "big" whole-file reads over the last 7 lines
    "test_fails": 2,            # FAIL lines among the last 10 test runs
    "cold_sections": 10,        # cold sections reported by wiki_heat
    "employee_correction_pct": 25,  # SUBAGENTS rule 6
    "compactions_7d": 2,        # compactions inside the last 7 days
    "readme_audit_kit_commits": 12,  # kit-folder commits since the last README audit
    "readme_audit_days": 30,         # days since the last README audit
    "intent_pending_days": 7,        # an intent claim left PENDING this long
    "corrections_7d": 3,             # corrections recorded inside the last 7 days
    "systems_audit_days": 30,        # days since the last systems audit
    "systems_audit_day_files": 10,   # day files written since the last systems audit
    "open_question_days": 7,         # an OPEN question waited this many days
    "lesson_advised_unwritten": 3,    # ADVISED lines in 7 d with no WRITTEN line and no new entry (THE LESSON LOOP, 2026-09-20)
    "digest_warn_bytes": 10000,      # the standup digest's byte size (24000 before THE DIGEST DIET, 2026-09-14; 12000 to 2026-11-06, then the harness's measured 10,000-char injection cap: LESSONS.md "A hook injection past 10,000 characters")
    "kit_push_days": 2,              # THE PUSH SCHEDULE (NS-38, the CEO 2026-10-13: the kit pulls and pushes "once per day or two")
    "loop_stale_days": {             # per run_all group: days since last run
        "session": 2, "metrics": 2, "check": 2, "regen": 7, "probes": 14, "tests": 7,
    },
}
# THRESHOLDS kept as an alias: older code/callers importing THRESHOLDS still work,
# but it no longer reflects the owner's tuning - use load_limits() for that.
THRESHOLDS = DEFAULTS


def load_limits(path=CONFIG):
    """DEFAULTS overlaid with the owner's tuned numbers from trend_limits.json.
    A missing or broken file, an unknown key or a non-positive value falls
    back silently - this script must never crash standup over its own config."""
    limits = dict(DEFAULTS)
    limits["loop_stale_days"] = dict(DEFAULTS["loop_stale_days"])
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        for k, v in (raw or {}).items():
            if k == "_comment":
                continue
            if k == "loop_stale_days" and isinstance(v, dict):
                for gk, gv in v.items():
                    if gk in DEFAULTS["loop_stale_days"] and isinstance(gv, (int, float)) \
                            and not isinstance(gv, bool) and gv > 0:
                        limits["loop_stale_days"][gk] = int(gv)
            elif k in DEFAULTS and isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
                limits[k] = int(v)
    except Exception:
        pass
    return limits


def limits_table():
    """The --limits printout: key, current, default, source (default/json)."""
    limits = load_limits()
    lines_out = ["ledger_trends limits (DEFAULTS in tools/ledger_trends.py, "
                 "owner tuning in .claude/trend_limits.json)"]
    lines_out.append("  %-30s %12s %12s  %s" % ("key", "current", "default", "source"))
    for k, dv in DEFAULTS.items():
        if k == "loop_stale_days":
            for gk, gdv in dv.items():
                cur = limits["loop_stale_days"][gk]
                src = "json" if cur != gdv else "default"
                lines_out.append("  %-30s %12s %12s  %s" % ("loop_stale_days.%s" % gk, cur, gdv, src))
            continue
        cur = limits[k]
        src = "json" if cur != dv else "default"
        lines_out.append("  %-30s %12s %12s  %s" % (k, cur, dv, src))
    return "\n".join(lines_out)


def data_lines(name):
    path = os.path.join(HIST, name)
    try:
        with open(path, encoding="utf-8") as fh:
            return [ln.rstrip() for ln in fh if ln.strip() and not ln.startswith("#")]
    except OSError:
        return []


def window_list(lines):
    """overnight_windows.txt lines -> [(start, end or None)] as 'YYYY-MM-DD HH:MM'.
    ON opens a window, the next OFF (any workstation: the WS1-recorded vacation
    window covered WS2's run) closes it; an ON with no later OFF runs to now."""
    out, start = [], None
    for ln in lines:
        f = [x.strip() for x in ln.split("|")]
        if len(f) < 2 or f[0] not in ("ON", "OFF"):
            continue
        if f[0] == "ON" and start is None:
            start = f[1]
        elif f[0] == "OFF" and start is not None:
            out.append((start, f[1]))
            start = None
    if start is not None:
        out.append((start, None))
    return out


def count_compactions(lines, windows, since):
    """Rule 6, pure: (counted, overnight_not_counted, manual_not_counted) over the
    compact_runs.txt data lines dated >= since ('YYYY-MM-DD'). Counted = an
    `auto` line not tagged `mode overnight` and, if untagged (an old line), not
    inside an ON..OFF window. pipe-test lines are dropped without a word."""
    counted = night = manual = 0
    for ln in lines:
        if ln[:10] < since or "pipe-test" in ln:
            continue
        f = [x.strip() for x in ln.split("|")]
        trig = f[3] if len(f) > 3 else ""
        if trig == "manual":
            manual += 1
            continue
        if trig != "auto":
            continue
        tagged = [x for x in f[6:] if x.startswith("mode ")]
        if tagged:
            is_night = "mode overnight" in tagged
        else:
            t = ln[:16]
            is_night = any(s <= t and (e is None or t <= e) for s, e in windows)
        if is_night:
            night += 1
        else:
            counted += 1
    return counted, night, manual


def _selftest():
    """Rule 6's counting, every date built from today."""
    fails = 0
    today = datetime.date.today()

    def at(days_ago, hhmm="12:00"):
        return "%s %s" % ((today - datetime.timedelta(days=days_ago)).isoformat(), hhmm)

    def line(when, trig, tail=""):
        return "%s | WS1 | 0.1.0 | %s | ctx ~300k | tasks 4%s" % (when, trig, tail)

    since = (today - datetime.timedelta(days=7)).isoformat()
    wins = window_list([
        "ON | %s | WS1 | aaaaaaaa | vacation" % at(5, "10:00"),
        "OFF | %s | WS2 | bbbbbbbb | " % at(3, "10:00"),
        "ON | %s | WS1 | cccccccc | still on" % at(1, "08:00")])

    def check(name, got, want):
        nonlocal fails
        ok = got == want
        fails += not ok
        print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  got %r want %r" % (got, want)))

    check("windows: closed one and an ON with no OFF", wins,
          [(at(5, "10:00"), at(3, "10:00")), (at(1, "08:00"), None)])
    check("an untagged auto line outside every window counts",
          count_compactions([line(at(2), "auto")], wins, since), (1, 0, 0))
    check("an old auto line inside the closed window is overnight, not counted",
          count_compactions([line(at(4), "auto")], wins, since), (0, 1, 0))
    check("an old auto line after an ON with no OFF is overnight (runs to now)",
          count_compactions([line(at(0, "23:00"), "auto")], wins, since), (0, 1, 0))
    check("a line tagged 'mode overnight' is not counted, windows or none",
          count_compactions([line(at(2), "auto", " | session 12345678 | mode overnight")], [], since),
          (0, 1, 0))
    check("a line tagged 'mode off' counts even inside a window (the tag is exact)",
          count_compactions([line(at(4), "auto", " | session 12345678 | mode off")], wins, since),
          (1, 0, 0))
    check("a manual line is not counted but is reported",
          count_compactions([line(at(2), "manual")], wins, since), (0, 0, 1))
    check("a pipe-test line and a line older than 7 days are dropped",
          count_compactions([line(at(2), "pipe-test"), line(at(9), "auto")], wins, since), (0, 0, 0))
    print("ledger_trends selftest: %d failed" % fails)
    return 1 if fails else 0


def workstation():
    home = os.path.expanduser("~").lower()
    return "WS2" if "travis" in home else ("WS1" if "owner" in home else "WS?")


# THE PROPOSAL LAW (the CEO 2026-09-29, correction C0005, after a standup
# relayed four PROPOSE lines and asked which to work on: "If an audit is
# required, and it can be done with a sub-agent, or a script, it doesn't
# need my permission. Just do it. If the standup digest requires a trim,
# it doesn't need my permission. Do it."): every proposal carries its
# class. DO = a script, a hook, an employee or a diet with a loss test
# carries it out in the reply that reads it, no permission asked. ASK =
# only the owner can answer (a game number, a ruling, a question). CLEARS
# is the DO subset whose proposal disappears once it is done (the ledger
# moves); stop_tick.py's PROPOSAL NAMED check reads it. HOW names the
# scripted way for each DO so the reply never re-derives it.
ACTION = {
    "usage_daily.txt": "DO",          # the read diet: section reads, the big-reads list
    "test_runs.txt": "DO",            # rerun the group, fix or quarantine the flake
    "wiki_link_runs.txt": "DO",       # fix the dead links
    "wiki_heat_runs.txt": "ASK",      # a shelf is never by read count (the CEO 2026-09-10)
    "SUBAGENTS.md ledger": "DO",      # escalate the row's model (SUBAGENTS rule 6)
    "compact_runs.txt": "DO",         # checkpoint earlier
    "readme_audit_runs.txt": "DO",    # four read-only employees, then --record
    "intent_runs.txt": "ASK",         # a declining agreement rate is a conversation
    "intent_log.txt": "DO",           # resolve the stale claims
    "corrections.txt": "DO",          # name the pattern, draft the law; the owner rules on it
    "systems_audit_runs.txt": "DO",   # four read-only employees, then --record
    "open_questions.txt": "ASK",      # only the owner can answer
    "digest_size.txt": "DO",          # the loss test (INTENT.md "The digest diet"), then measure
    "loop_runs.txt": "DO",            # run the group, fix the wiring
    "lesson_runs.txt": "DO",          # write the entry or tune the signal
    "grain_scan_runs.txt": "DO",      # the floor on the category, re-cut, --import, montage (THE GRAIN SCAN, 2026-10-12)
    "retrieval_eval_runs.txt": "DO",  # refresh the Keys lines the query set or the replay found weak (THE RETRIEVAL EVALUATION, 2026-10-13)
}
CLEARS = {"systems_audit_runs.txt", "readme_audit_runs.txt", "digest_size.txt",
          "loop_runs.txt", "wiki_link_runs.txt", "lesson_runs.txt", "intent_log.txt",
          "grain_scan_runs.txt", "retrieval_eval_runs.txt"}
HOW = {
    "systems_audit_runs.txt": "WORKFLOWS.md 'Audit the operating system': four read-only "
                              "employees (the /brief skill), then `python tools/systems_audit.py --record`",
    "readme_audit_runs.txt": "WORKFLOWS.md 'Audit the public README': four read-only employees, "
                             "then `python tools/readme_audit.py --record`",
    "digest_size.txt": "tools/standup.py, the loss test (INTENT.md 'The digest diet'), then "
                       "`python tools/standup.py | wc -c` under digest_warn_bytes",
    "loop_runs.txt": "`python tools/run_all.py --group <group>`, then fix what bypassed the loop",
    "wiki_link_runs.txt": "fix the targets listed in docs/history/wiki_links.txt",
    "lesson_runs.txt": "write the LESSONS.md entry (the /lesson shape) or tune tools/lesson_log.py",
    "intent_log.txt": "`python tools/intent_log.py --resolve <id> ...` for each stale claim",
    "grain_scan_runs.txt": "WORKFLOWS.md 'Scan the plant art for grain': the category in MIN_STAGE_CUT_H, "
                           "`python tools/extract_gemini_sheets.py --only <category>`, the montage, "
                           "--import, `python tools/grain_scan.py` green",
    "retrieval_eval_runs.txt": "WORKFLOWS.md 'Evaluate the lesson retrieval': docs/history/retrieval_eval.txt names "
                               "the missed queries and the noisy entries; add the owner's words to the missed "
                               "entry's Keys line, narrow the noisy one's, `python tools/retrieval_eval.py` green",
}
_LEDGER_RE = re.compile(r"^PROPOSE \(([^)]+)\)")


def ledger_of(prop):
    """'systems_audit_runs.txt' from 'PROPOSE (systems_audit_runs.txt): ...'; '' otherwise."""
    m = _LEDGER_RE.match(prop or "")
    return m.group(1) if m else ""


def action_of(prop):
    """DO or ASK for a proposal line; an unknown ledger is ASK (never do the unnamed)."""
    return ACTION.get(ledger_of(prop), "ASK")


def tagged(prop):
    """The proposal line with its class: 'PROPOSE [DO] (ledger): ...'."""
    return prop.replace("PROPOSE (", "PROPOSE [%s] (" % action_of(prop), 1)


def open_do(props=None):
    """The DO proposals that clear when done - the ones a Stop hook can hold
    the reply to. `props` defaults to a fresh, unrecorded proposals() call."""
    if props is None:
        props = proposals()
    return [p for p in props if action_of(p) == "DO" and ledger_of(p) in CLEARS]


def proposals(th=None):
    th = th or load_limits()
    out = []
    # 1. usage_daily.txt
    # A CHECK is a diet signal only when its reasons name the diet (reads,
    # section share, cache misses); a spend-only CHECK is a busy day, not a
    # slipping habit (the 2026-09-10 echo: two old heavy days kept proposing
    # "the diet is slipping" while the last five days ran 90-100% sectioned).
    lines = data_lines("usage_daily.txt")[-7:]
    diet_re = re.compile(r"heavy whole-file reads|section-read share|cache misses")
    checks = [ln for ln in lines if "| CHECK" in ln and diet_re.search(ln)]
    if len(checks) >= th["usage_check_days"]:
        out.append("PROPOSE (usage_daily.txt): %d of the last %d days carry a READ-DIET "
                   "CHECK (heavy whole reads, low section share or cache misses). "
                   "The files: docs/history/big_reads.txt (`python tools/big_reads.py`) "
                   "- the manager sections or splits them on that report's word, no "
                   "approval needed (the CEO 2026-09-10); misses -> batch CLAUDE.md/"
                   "MEMORY edits at checkpoint." % (len(checks), len(lines)))
    # Big reads: judge the LAST THREE active days, not a 7-day mean that two
    # old heavy days can carry for a week after the habit is fixed.
    bigs = []
    for ln in lines:
        m = re.search(r"\|\s*\d+ \((\d+)\) / \d+,", ln)
        if m:
            bigs.append(int(m.group(1)))
    recent = bigs[-3:]
    if recent and sum(recent) / float(len(recent)) >= th["usage_big_reads"]:
        out.append("PROPOSE (usage_daily.txt): big whole-file reads average %.1f/day "
                   "over the last %d active days - the files and their fix are in "
                   "docs/history/big_reads.txt; section or split them (standing order, "
                   "no approval needed)." % (sum(recent) / float(len(recent)), len(recent)))
    # 2. test_runs.txt
    tests = data_lines("test_runs.txt")[-10:]
    fails = [ln for ln in tests if "FAIL" in ln]
    if len(fails) >= th["test_fails"]:
        groups = sorted({ln.split("|")[3].strip() for ln in fails if ln.count("|") >= 3})
        out.append("PROPOSE (test_runs.txt): %d FAIL lines in the last %d runs (%s) - "
                   "a flaky or broken group; fix or quarantine before the next ship."
                   % (len(fails), len(tests), ", ".join(groups) or "?"))
    # 3. wiki_link_runs.txt
    links = data_lines("wiki_link_runs.txt")
    if links:
        m = re.search(r"dead (\d+)", links[-1])
        if m and int(m.group(1)) > 0:
            out.append("PROPOSE (wiki_link_runs.txt): %s dead wiki link(s) - fix them "
                       "(the list: docs/history/wiki_links.txt)." % m.group(1))
    # 4. wiki_heat_runs.txt
    # Cold by read count alone is NOT a shelf reason in a game project
    # (the CEO 2026-09-10): a system doc goes unread while its system is not
    # being worked on, and the wiki is a human reference too. Only the
    # ACTIVE-UNREAD class (code moved, doc never opened) is worth a look.
    heat = data_lines("wiki_heat_runs.txt")
    if heat:
        m = re.search(r"active-unread (\d+)", heat[-1])
        if m and int(m.group(1)) >= th["cold_sections"]:
            out.append("PROPOSE (wiki_heat_runs.txt): %s cold sections sit in wiki files "
                       "whose CODE moved in the last 30 days but whose doc was never "
                       "opened (active-unread) - check those headings for search keys "
                       "or staleness (docs/history/wiki_heat.txt, WHY COLD). Dormant, "
                       "reference and archive cold is expected and never a shelf reason."
                       % m.group(1))
    # 5. SUBAGENTS.md ledger (rule 6)
    try:
        with open(os.path.join(ROOT, "SUBAGENTS.md"), encoding="utf-8") as fh:
            body = fh.read()
        led = body.split("## THE LEDGER", 1)[1] if "## THE LEDGER" in body else ""
        per = {}
        for ln in led.splitlines():
            parts = [p.strip() for p in ln.split("|")]
            if len(parts) < 5 or not re.match(r"\d{4}-\d\d-\d\d", parts[0]):
                continue
            model = parts[2].split("/")[0].strip().lower()
            outcome = parts[4].split("-")[0].strip().upper()
            per.setdefault(model, []).append(outcome)
        for model, outs in sorted(per.items()):
            last = outs[-10:]
            bad = sum(1 for o in last if o.startswith(("CORRECTED", "FAILED")))
            pct = 100.0 * bad / len(last) if last else 0
            if len(last) >= 4 and pct > th["employee_correction_pct"]:
                out.append("PROPOSE (SUBAGENTS.md ledger): %s corrected/failed on %d of its "
                           "last %d tasks (%.0f%%) - rule 6 says bump the model a tier or "
                           "raise the effort in THE ASSIGNMENTS (dated, attributed)."
                           % (model, bad, len(last), pct))
    except OSError:
        pass
    # 6. compact_runs.txt (IQ-383, the CEO 2026-12-08: only AUTO compactions of work
    # sessions count; overnight and vacation runs compact on purpose, a manual
    # /compact is the owner's own choice)
    week = (datetime.date.today() - datetime.timedelta(days=7)).isoformat()
    n_comp, n_night, n_manual = count_compactions(
        data_lines("compact_runs.txt"), window_list(data_lines("overnight_windows.txt")), week)
    if n_comp >= th["compactions_7d"]:
        left = []
        if n_night:
            left.append("%d in overnight or vacation runs" % n_night)
        if n_manual:
            left.append("%d manual" % n_manual)
        out.append("PROPOSE (compact_runs.txt): %d auto compactions in the last 7 days - "
                   "sessions run past the gauge; checkpoint at the first ADVISED line.%s"
                   % (n_comp, (" (%s not counted)" % " and ".join(left)) if left else ""))
    # 7. readme_audit_runs.txt (the CEO 2026-09-13: the README's third layer)
    # The parity lint (tools/readme_lint.py) catches facts a script can
    # derive; only a four-employee audit catches an answer the wiki holds
    # that the README never says. Propose one when the kit has moved past
    # a commit count or an age since the last recorded audit.
    try:
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import readme_audit  # noqa: E402 - sibling script, same folder
        stamp, days, commits = readme_audit.status()
        if stamp is None:
            out.append("PROPOSE (readme_audit_runs.txt): no README audit on record - run the "
                       "four-employee cross-reference (WORKFLOWS.md 'Audit the public README') "
                       "and `python tools/readme_audit.py --record \"...\"`.")
        elif commits >= th["readme_audit_kit_commits"] or (days or 0) >= th["readme_audit_days"]:
            out.append("PROPOSE (readme_audit_runs.txt): %d kit-folder commit(s) and %s day(s) "
                       "since the last README audit (%s) - the lint keeps the counts honest, "
                       "an audit finds the answers the README never got; run the four-employee "
                       "cross-reference and `--record` it." % (commits, days, stamp))
    except Exception:  # noqa: BLE001 - a missing helper never breaks standup
        pass
    # 8-10. THE INTENT LOOP (the CEO 2026-09-13, INTENT.md "Intent tracking"):
    # the agreement trend, stale claims, clustered corrections, and the
    # systems-audit cadence. Real data, past vs present, improving or not.
    runs = data_lines("intent_runs.txt")
    if runs:
        last = runs[-1]
        if "DECLINING" in last:
            out.append("PROPOSE (intent_runs.txt): the 7-day intent agreement is DECLINING (%s) "
                       "- Claude's reading of asks is drifting from the CEO's; read the "
                       "DIFFERENT lines in docs/history/intent_log.txt and file the missing "
                       "INTENT.md sections (the why) before the next build." % last.split(" | ")[-1])
    try:
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import intent_log  # noqa: E402
        st, order = intent_log.state()
        cutoff = (datetime.datetime.now() - datetime.timedelta(
            days=th["intent_pending_days"])).strftime("%Y-%m-%d %H:%M")
        stale = [i for i in order if st[i]["verdict"] == "PENDING" and st[i]["when"] < cutoff]
        if stale:
            out.append("PROPOSE (intent_log.txt): %d intent claim(s) pending past %d days (%s) - "
                       "resolve each (`python tools/intent_log.py --resolve <id> ...`); an "
                       "unresolved claim is a comparison never made."
                       % (len(stale), th["intent_pending_days"], ", ".join(stale[:5])))
    except Exception:  # noqa: BLE001
        pass
    week = (datetime.date.today() - datetime.timedelta(days=7)).isoformat()
    corr = [ln for ln in data_lines("corrections.txt") if ln.startswith("RECORD | ")
            and ln.split(" | ")[2][:10] >= week]
    # THE PATTERN ROW (2026-09-29): a PATTERN line newer than the newest RECORD
    # means the pattern was named and its law drafted (correction_log.py
    # --pattern); the proposal is done and stays quiet until a new correction.
    named = [ln.split(" | ")[2] for ln in data_lines("corrections.txt") if ln.startswith("PATTERN | ")]
    newest_record = max((ln.split(" | ")[2] for ln in corr), default="")
    if len(corr) >= th["corrections_7d"] and not (named and max(named) > newest_record):
        out.append("PROPOSE (corrections.txt): %d corrections in the last 7 days - a law or an "
                   "INTENT.md section is missing; read their 'what was wrong' words together, "
                   "name the pattern to the CEO and record it (`python tools/correction_log.py "
                   "--pattern <ids> --law \"...\"`)." % len(corr))
    try:
        import systems_audit  # noqa: E402
        stamp, days, dfs, commits = systems_audit.status()
        if stamp is None:
            out.append("PROPOSE (systems_audit_runs.txt): no systems audit on record - run the "
                       "four-lane audit (WORKFLOWS.md 'Audit the operating system') and "
                       "`python tools/systems_audit.py --record \"...\"`.")
        elif (days or 0) >= th["systems_audit_days"] or dfs >= th["systems_audit_day_files"]:
            out.append("PROPOSE (systems_audit_runs.txt): %s day(s) and %d day file(s) since the "
                       "last systems audit (%s) - run the four-lane audit (tokens, process, "
                       "knowledge, features) and `--record` it; its DO proposals are done, its ASK "
                       "proposals relayed."
                       % (days, dfs, stamp))
    except Exception:  # noqa: BLE001
        pass
    # 11. open_questions.txt (the CEO's ruling 2026-09-14): a question only
    # the owner can answer, waiting past open_question_days, is a nudge -
    # never a decision made for them.
    try:
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import open_questions  # noqa: E402
        stale = [(age, r) for age, r in open_questions.open_rows()
                 if age >= th["open_question_days"]]
        if stale:
            age, r = stale[0]  # sorted oldest-first by open_rows()
            extra = (" (also waiting: %s)" % ", ".join(a[1]["id"] for a in stale[1:5])) \
                if len(stale) > 1 else ""
            out.append("PROPOSE (open_questions.txt): %s has waited %d d - ask the CEO or "
                       "resolve it%s." % (r["id"], age, extra))
    except Exception:  # noqa: BLE001
        pass
    # 12. digest_size.txt: the standup digest itself costs a session-start
    # read every time - a growing digest is worth trimming or splitting.
    sizes = data_lines("digest_size.txt")
    if sizes:
        parts = [p.strip() for p in sizes[-1].split("|")]
        if len(parts) >= 4:
            m = re.search(r"(\d+)", parts[2])
            if m and int(m.group(1)) > th["digest_warn_bytes"]:
                out.append("PROPOSE (digest_size.txt): the standup digest is %s bytes (~%s "
                           "tokens) at every session start - trim by the loss test (INTENT.md 'The "
                           "digest diet'), then measure."
                           % (m.group(1), parts[3]))
    # 13. loop_runs.txt (THE LOOP LAW): a run_all group whose last run is
    # older than its loop_stale_days entry means the main loop isn't calling
    # it on the cadence the law expects.
    runs = data_lines("loop_runs.txt")
    latest = {}
    for ln in runs:
        parts = [p.strip() for p in ln.split("|")]
        if len(parts) < 3:
            continue
        try:
            dt = datetime.datetime.strptime(parts[0], "%Y-%m-%d %H:%M")
        except ValueError:
            continue
        group = parts[2]
        if group not in latest or dt > latest[group]:
            latest[group] = dt
    now = datetime.datetime.now()
    # THE EIGHTH TRIM (2026-11-06): one line for every stale group, not one
    # line per group (three identical sentences were 400 bytes of digest).
    stale_groups = []
    for group, max_days in th["loop_stale_days"].items():
        last = latest.get(group)
        if last is not None and (now - last).days > max_days:
            stale_groups.append("%s %d d" % (group, (now - last).days))
    if stale_groups:
        out.append("PROPOSE (loop_runs.txt): %s since the last run - the loop law says the "
                   "main loop calls them; check the session_start hook." % ", ".join(stale_groups))
    # 14. lesson_runs.txt (THE LESSON LOOP, the CEO 2026-09-20): the Stop hook
    # kept advising a lesson and none was written - either the signals are
    # noise (tune lesson_log.py) or the law is being skipped; the owner decides.
    lessons = data_lines("lesson_runs.txt")
    cut = (datetime.datetime.now() - datetime.timedelta(days=7)).strftime("%Y-%m-%d")
    week = [ln for ln in lessons if ln[:10] >= cut]
    advised = sum(1 for ln in week if "| ADVISED |" in ln)
    written = sum(1 for ln in week if "| WRITTEN |" in ln)
    checks = [ln for ln in week if "| CHECK |" in ln]
    ents = [re.search(r"entries (\d+)", ln) for ln in checks]
    ents = [int(m.group(1)) for m in ents if m]
    grew = len(ents) >= 2 and ents[-1] > ents[0]
    if advised >= th["lesson_advised_unwritten"] and not written and not grew:
        out.append("PROPOSE (lesson_runs.txt): LESSON ADVISED %d time(s) in 7 d and LESSONS.md "
                   "gained no entry - either the signals are noise (tune tools/lesson_log.py) "
                   "or the lesson law is being skipped; read the ADVISED lines and decide."
                   % advised)
    # 15. grain_scan_runs.txt (THE GRAIN SCAN, 2026-10-12): a sliced stage reaches
    # the screen grainier than the grainiest mature plant (BLOWN) or was cut
    # under the category's floor (UNDER); the fix is scripted, so it is a DO.
    grain = data_lines("grain_scan_runs.txt")
    if grain:
        m = re.search(r"blown (\d+) \| under (\d+)", grain[-1])
        if m and (int(m.group(1)) or int(m.group(2))):
            out.append("PROPOSE (grain_scan_runs.txt): %s blown and %s under-floor stage(s) in the "
                       "sliced plant art (docs/history/grain_scan.txt names them) - the floor on "
                       "the category, `extract_gemini_sheets.py --only <category>`, the montage, "
                       "--import, the scan green (WORKFLOWS 'Scan the plant art for grain')."
                       % (m.group(1), m.group(2)))
    # 16. retrieval_eval_runs.txt (THE RETRIEVAL EVALUATION, the CEO 2026-10-13):
    # the lesson matcher measured against the hand-written query set and the
    # replayed prompts; a missed query or a noisy entry is a Keys-line fix,
    # scripted to find and plain to apply, so it is a DO.
    rev = data_lines("retrieval_eval_runs.txt")
    if rev:
        m = re.search(r"noisy (\d+) \|.*?\| miss (\d+) \|", rev[-1])
        if m and (int(m.group(1)) or int(m.group(2))):
            out.append("PROPOSE (retrieval_eval_runs.txt): the lesson retrieval missed %s query(ies) "
                       "and has %s noisy entry(ies) (docs/history/retrieval_eval.txt names them and "
                       "what fired instead) - add the owner's words to each missed entry's Keys line, "
                       "narrow the noisy one's, then `python tools/retrieval_eval.py` green "
                       "(WORKFLOWS 'Evaluate the lesson retrieval')." % (m.group(2), m.group(1)))
    # 17. THE PUSH SCHEDULE (NS-38 phase 1, the CEO 2026-10-13: "Instead of
    # pulling from Rootstock once every week, strongly recommend once per day
    # or two from now on. As well as a push/commit schedule to add knowledge."):
    # when the kit repo's last commit is older than the limit AND a kit file
    # differs from the folder, the sync is scripted, so it is a DO. Since kit
    # v1.63 the Rootstock repo is its own source: this rule is for a project
    # that publishes from a kit folder of its own, and a receiving project
    # (no such folder) never hears it.
    try:
        kit_repo = os.path.normpath(os.path.join(ROOT, "..", "..", "..", "rootstock-os"))
        if not os.path.isdir(kit_repo):     # the clone beside the project (2026-11-15)
            kit_repo = os.path.normpath(os.path.join(ROOT, "..", "rootstock-os"))
        kit_src = os.path.join(ROOT, "Future Project MDs")
        if os.path.isdir(os.path.join(kit_repo, ".git")):
            last = subprocess.run(["git", "-C", kit_repo, "log", "-1", "--format=%cs"],
                                  capture_output=True, text=True, timeout=20).stdout.strip()
            age = (datetime.date.today() - datetime.date.fromisoformat(last)).days if last else None
            differ = 0
            for dp, dns, fns in os.walk(kit_src):
                dns[:] = [d for d in dns if d != "__pycache__"]
                for f in fns:
                    if f.endswith(".pyc"):
                        continue
                    a = os.path.join(dp, f)
                    b = os.path.join(kit_repo, os.path.relpath(a, kit_src))
                    try:
                        if open(a, "rb").read() != open(b, "rb").read():
                            differ += 1
                    except OSError:
                        differ += 1
            if age is not None and age >= th["kit_push_days"] and differ:
                out.append("PROPOSE [DO] (the push schedule): the kit repo was last pushed %d d ago "
                           "(limit %d) and %d kit file(s) differ from the folder - "
                           "run the project's own publish step (KIT_SYNC in the hygiene guard; NS-38 phase 1, the CEO 2026-10-13: "
                           "a push/commit schedule to add knowledge)." % (age, th["kit_push_days"], differ))
    except Exception:
        pass  # the kit clone is optional; never crash standup over it
    return out


def info_lines():
    out = []
    n = len(data_lines("delete_grants.txt"))
    if n:
        out.append("grants: %d double-acknowledged deletion(s) on record (delete_grants.txt)" % n)
    n = len(data_lines("retired_files.txt"))
    if n:
        out.append("retired: %d file(s) on the shelf (_retired/, retired_files.txt)" % n)
    return out


def record(props):
    """One ledger line when the proposal set changed since the last line."""
    key = " || ".join(p.split(":", 1)[0] + ":" + p.split(":", 1)[1][:60] for p in props)
    last = data_lines("proposal_runs.txt")
    if last and last[-1].split(" | ", 3)[-1] == (key or "none"):
        return
    new = not os.path.isfile(RUNS)
    with open(RUNS, "a", encoding="utf-8") as fh:
        if new:
            fh.write("# PROPOSAL HISTORY (append-only; one line whenever the ledger trends "
                     "change what is proposed). Read the TAIL.\n"
                     "# date time | ws | count | proposals (truncated)\n")
        fh.write("%s | %s | %d | %s\n" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                                          workstation(), len(props), key or "none"))


def main(argv):
    if "--selftest" in argv:
        return _selftest()
    if "--limits" in argv:
        print(limits_table())
        return 0
    props = proposals(load_limits())
    print("== PROPOSALS ([DO] = done in this reply by a script, a hook or an employee, "
          "THE PROPOSAL LAW 2026-09-29; [ASK] = only the owner can answer; "
          "`python tools/ledger_trends.py --limits`)")
    if props:
        for p in props:
            print("  " + tagged(p))
    else:
        print("  none - every ledger trend is inside its threshold")
    for ln in info_lines():
        print("  " + ln)
    if "--no-record" not in argv:
        record(props)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
