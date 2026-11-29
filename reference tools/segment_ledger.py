"""THE SEGMENT LEDGER (the owner's ask 2026-11-29: compaction against /clear).

PURPOSE: Cut every session transcript into SEGMENTS, the stretches between
  two context resets (a /clear starts a new transcript, a compaction goes on
  inside the same one), and write one line per segment with what it cost and
  how it went, labelled by how it was opened and how it was closed, so the
  two reset methods can be compared on cost, savings, benefits and downfalls.
  The overnight segments get their own file, and each run appends one line
  to its own run ledger.
INTENT: Mazhron 2026-11-29: "We will need a separate ledger for the overnight
  compactions for token useage, tool calls, mistakes that need to be
  corrected, etc. The same things we keep track of normally, but specifically
  for overnight compactions. In this way, we can compare it to the /clear
  method we are currently using so we can compare costs, savings, benefits
  and downfalls of one or both methods."

    python tools/segment_ledger.py              # write the three outputs, one summary line
    python tools/segment_ledger.py --days 60    # window of the segment list (default 30)
    python tools/segment_ledger.py --compare    # the comparison table, by closing method
    python tools/segment_ledger.py --selftest   # fixture run, reads nothing of this machine

THE BOUNDARY: the harness writes a record {"type": "system", "subtype":
  "compact_boundary", "compactMetadata": {"trigger": "auto"|"manual", ...}}
  where the compaction happened; the field trigger says auto or manual. The
  record after it (isCompactSummary) carries the summary and an old
  timestamp, so it is left out of a segment's clock. A session's first
  records may hold an attachment whose hookName is SessionStart:<source>
  (startup, clear, resume, compact); with none, the source is "start".
  "Closed by clear" cannot be read from one transcript: it is inferred when
  the chronologically next session of the project opens with source clear
  and no other session has a record between this one's last record and that
  start (any gap, the owner often types /clear days later; overlapping
  sessions make the pairing ambiguous and read "end"). A last segment still being written
  (newest session, last record under 30 minutes old) is "open"; any other
  last segment is "end".

THE COLUMNS (pipe separated; the header line names them):
  weighted tokens use usage_report's weights (fresh input 1, 5-minute cache
  write 1.25, 1-hour write 2, output 5, cache read at the model's discount);
  raw tokens are the plain sum; employees' tokens are the weighted sum of
  the subagent transcripts whose first record falls in the segment; the
  pillar is the biggest of usage_report's four; peak and close context are
  the prompt box (fresh input + cache read + cache written) of the biggest
  and the last assistant turn; rebuild is the weighted cost of the first
  assistant turn after the segment opened. corrections come from the
  corrections ledger and intent DIFFERENT from the intent log, both counted
  by time inside the segment. Four more columns: idle before close (minutes
  from the last assistant record to the boundary record, or to the next
  session's start for a clear; "-" when open or end), delegations corrected
  (docs/history/delegation_pending.txt RESOLVED ... CORRECTED lines, timed by
  the PENDING line of the same id), hook stops (every stop_hook_summary with
  hookErrors: each time a Stop hook sent the manager back, advisory or
  refusal, the two cannot be told apart, so it measures friction, not error)
  and lesson advised (ADVISED lines of docs/history/lesson_runs.txt, which
  lesson_log.py appends with a timestamp).

OVERNIGHT: docs/history/overnight_windows.txt, lines `ON | date time | ws |
  session | label` and `OFF | ...`; a segment is overnight when its start
  falls inside an ON..OFF window of this workstation (an ON with no OFF is
  open ended). With no file, no segment is overnight.

Outputs (REGENERATED whole each run, the transcripts are the ledger):
  docs/history/segment_runs.txt       every segment of the last N days
  docs/history/overnight_runs.txt     only the overnight ones
  docs/history/segment_ledger_runs.txt  one line per run, appended
  (through _ledger.append_unless_identical)

Search keys: segment ledger, compaction against clear, overnight compactions,
  compact_boundary, rebuild cost, reset cost, closed by, opened by.
See also: reference tools/usage_report.py (folder rule and token weights,
  imported here), reference tools/_ledger.py (the run line),
  reference tools/correction_log.py (the corrections ledger),
  docs/history/compact_runs.txt (the PreCompact hook's list).
"""
import argparse
import datetime
import json
import os
import re
import statistics
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import usage_report as UR  # noqa: E402
import _ledger  # noqa: E402

ROOT = os.path.dirname(HERE)
HIST = os.path.join(ROOT, "docs", "history")
SEG_OUT = os.path.join(HIST, "segment_runs.txt")
NIGHT_OUT = os.path.join(HIST, "overnight_runs.txt")
RUNS_OUT = os.path.join(HIST, "segment_ledger_runs.txt")
WINDOWS = os.path.join(HIST, "overnight_windows.txt")
INTENT_LOG = os.path.join(HIST, "intent_log.txt")
CORRECTIONS = os.path.join(HIST, "corrections.txt")

DELEG = os.path.join(HIST, "delegation_pending.txt")
LESSONS = os.path.join(HIST, "lesson_runs.txt")
OPEN_MIN = 30          # a newest session this fresh is still open

COLS = ["start", "end", "ws", "session", "seg", "opened_by", "closed_by",
        "overnight", "prompts", "turns", "tool_calls", "employees",
        "weighted_k", "raw_k", "emp_weighted_k", "top_pillar", "peak_ctx_k",
        "close_ctx_k", "rebuild_k", "corrections", "intent_diff",
        "idle_before_close_min", "delegations_corrected", "hook_stops",
        "lesson_advised"]
HEADER = "# " + " | ".join(COLS)
NOTE = ("# one line per segment, the stretch between two context resets; the "
        "transcripts are the ledger, regenerated whole each run; read the TAIL")


def parse_ts(ts):
    try:
        return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def fmt_local(dt):
    return dt.astimezone().strftime("%Y-%m-%d %H:%M")


def parse_local(text):
    try:
        return datetime.datetime.strptime(text.strip()[:16], "%Y-%m-%d %H:%M").astimezone()
    except ValueError:
        return None


def box_of(u):
    cc = u.get("cache_creation") or {}
    c5, c1 = cc.get("ephemeral_5m_input_tokens"), cc.get("ephemeral_1h_input_tokens")
    if c5 is None and c1 is None:
        c5 = u.get("cache_creation_input_tokens", 0) or 0
    return {"in": u.get("input_tokens", 0) or 0, "out": u.get("output_tokens", 0) or 0,
            "read": u.get("cache_read_input_tokens", 0) or 0,
            "c5": c5 or 0, "c1": c1 or 0}


def bucket(model, u):
    m = UR.blank_model()
    m.update(box_of(u))
    return m


def prompt_text(rec):
    c = (rec.get("message") or {}).get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "".join(b.get("text", "") for b in c
                       if isinstance(b, dict) and b.get("type") == "text")
    return ""


def is_prompt(rec):
    if rec.get("isMeta") or rec.get("isSidechain") or rec.get("isCompactSummary"):
        return False
    t = prompt_text(rec).lstrip()
    return bool(t) and not t.startswith(("<local-command", "<command-name>"))


def scan_session(path):
    """One main transcript -> (start source, [segment dicts in file order])."""
    source, segs, cur, last_id, seen = "start", [], None, "", 0

    def new(opened):
        return {"opened": opened, "t": [], "prompts": 0, "turns": 0, "calls": 0,
                "emp": 0, "wt": 0.0, "raw": 0, "pill": {}, "peak": 0,
                "close": 0, "rebuild": None, "side_wt": 0.0, "closed": "end",
                "last_asst": None, "close_ts": None, "stops": 0}
    cur = new(None)
    with open(path, "rb") as fh:
        for raw in fh:
            try:
                rec = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                continue
            seen += 1
            rt = rec.get("type")
            if rt == "attachment" and seen <= 60:
                hn = (rec.get("attachment") or {}).get("hookName") or ""
                if hn.startswith("SessionStart:") and source == "start":
                    source = hn.split(":", 1)[1] or "start"
            if rt == "system" and rec.get("subtype") == "compact_boundary":
                trig = (rec.get("compactMetadata") or {}).get("trigger") or "auto"
                cur["closed"] = "compact-" + ("manual" if trig == "manual" else "auto")
                cur["close_ts"] = parse_ts(rec.get("timestamp") or "")
                segs.append(cur)
                cur = new(cur["closed"])
                continue
            if rec.get("isCompactSummary"):
                continue
            ts = parse_ts(rec.get("timestamp") or "")
            if rt in ("user", "assistant") and ts:
                cur["t"].append(ts)
            if rt == "user" and is_prompt(rec):
                cur["prompts"] += 1
            if rt == "system" and rec.get("subtype") == "stop_hook_summary" \
                    and rec.get("hookErrors"):
                cur["stops"] += 1
            if rt != "assistant":
                continue
            if ts and (cur["last_asst"] is None or ts > cur["last_asst"]):
                cur["last_asst"] = ts
            msg = rec.get("message") or {}
            for blk in msg.get("content") or []:
                if isinstance(blk, dict) and blk.get("type") == "tool_use":
                    cur["calls"] += 1
                    if blk.get("name") in ("Agent", "Task"):
                        cur["emp"] += 1
            usage = msg.get("usage")
            mid = msg.get("id") or rec.get("requestId") or ""
            if not usage or mid == last_id:
                continue
            last_id = mid
            model = UR.short_model(msg.get("model"))
            if model in ("<synthetic>", "?"):
                continue
            m = bucket(model, usage)
            w = UR.weighted(model, m)
            if rec.get("isSidechain"):
                cur["side_wt"] += w
                continue
            cur["turns"] += 1
            cur["wt"] += w
            cur["raw"] += m["in"] + m["out"] + m["read"] + m["c5"] + m["c1"]
            for k, v in UR.pillars(model, m).items():
                cur["pill"][k] = cur["pill"].get(k, 0) + v
            bx = UR.box(m)
            cur["peak"] = max(cur["peak"], bx)
            cur["close"] = bx
            if cur["rebuild"] is None:
                cur["rebuild"] = w
    segs.append(cur)
    return source, [s for s in segs if s["t"] or s["turns"]]


def employee_files(session_dir):
    """Every employee transcript under <session>/subagents, by os.walk."""
    out = []
    for r, _d, fs in os.walk(session_dir):
        out += [os.path.join(r, f) for f in fs if f.endswith(".jsonl")]
    return out


def employee_sum(path):
    """(first timestamp, weighted tokens) of one employee transcript."""
    first, wt, last_id = None, 0.0, ""
    with open(path, "rb") as fh:
        for raw in fh:
            try:
                rec = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                continue
            ts = parse_ts(rec.get("timestamp") or "")
            if ts and (first is None or ts < first):
                first = ts
            msg = rec.get("message") or {}
            usage = msg.get("usage") if rec.get("type") == "assistant" else None
            mid = msg.get("id") or rec.get("requestId") or ""
            if not usage or mid == last_id:
                continue
            last_id = mid
            model = UR.short_model(msg.get("model"))
            if model in ("<synthetic>", "?"):
                continue
            wt += UR.weighted(model, bucket(model, usage))
    return first, wt


def read_windows(path, ws):
    """[(start, end or None, label)] for this workstation."""
    ons, wins = [], []
    if not path or not os.path.isfile(path):
        return wins
    with open(path, encoding="utf-8", errors="replace") as fh:
        rows = [[p.strip() for p in ln.split("|")] for ln in fh
                if ln.strip() and not ln.startswith("#")]
    for r in rows:
        if len(r) < 3 or r[2] != ws:
            continue
        when = parse_local(r[1])
        label = r[4] if len(r) > 4 else ""
        if not when:
            continue
        if r[0] == "ON":
            ons.append([when, label])
        elif r[0] == "OFF" and ons:
            pick = next((o for o in reversed(ons) if o[1] == label), ons[-1])
            ons.remove(pick)
            wins.append((pick[0], when, pick[1]))
    wins += [(o[0], None, o[1]) for o in ons]
    return wins


def read_times(path, ws, kinds=None, verdict=None):
    """Local datetimes of this workstation's lines: corrections RECORD lines,
    or intent RESOLVED lines whose newest verdict for an id is `verdict`."""
    times = {}
    if not path or not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            if ln.startswith("#") or "|" not in ln:
                continue
            p = [x.strip() for x in ln.split("|")]
            if len(p) < 4 or p[3] != ws:
                continue
            if kinds and p[0] not in kinds:
                continue
            when = parse_local(p[2])
            if not when:
                continue
            if verdict is not None:
                if len(p) < 9:
                    continue
                times[p[1]] = (when, p[8] == verdict)
            else:
                times[p[1] + p[0]] = (when, True)
    return [w for w, ok in times.values() if ok]


def read_deleg(path, ws):
    """Times of delegations whose RESOLVED line says CORRECTED, taken from
    the PENDING line of the same id."""
    if not os.path.isfile(path):
        return []
    pend, fixed = {}, []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            p = [x.strip() for x in ln.split("|")]
            if len(p) >= 4 and p[3] == "PENDING" and p[1] == ws:
                pend[p[2]] = parse_local(p[0])
            elif len(p) >= 3 and p[0] == "RESOLVED" and p[2].startswith("CORRECTED"):
                fixed.append(p[1])
    return [pend[i] for i in fixed if pend.get(i)]


def read_lessons(path, ws):
    """Times of the lesson ledger's ADVISED lines (one per Stop-hook advice)."""
    if not os.path.isfile(path):
        return []
    out = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            p = [x.strip() for x in ln.split("|")]
            if len(p) >= 3 and p[1] == ws and p[2] == "ADVISED" and parse_local(p[0]):
                out.append(parse_local(p[0]))
    return out


def build(dirs, ws, now, windows=(), corrections=(), diffs=(), deleg=(), lessons=()):
    """Every segment of every session under `dirs`, as dicts (oldest first)."""
    sessions = []
    for base in dirs:
        for r, _d, fs in os.walk(base):
            if os.sep + "subagents" in r + os.sep:
                continue
            for f in fs:
                if f.endswith(".jsonl") and os.path.normpath(r) == os.path.normpath(base):
                    p = os.path.join(r, f)
                    src, segs = scan_session(p)
                    ts = [t for s in segs for t in s["t"]]
                    if segs and ts:
                        sessions.append({"id": f[:-6], "dir": os.path.join(base, f[:-6]),
                                         "src": src, "segs": segs,
                                         "first": min(ts), "last": max(ts)})
    sessions.sort(key=lambda s: s["first"])
    out = []
    for i, s in enumerate(sessions):
        nxt = sessions[i + 1] if i + 1 < len(sessions) else None
        gap = (nxt["first"] - s["last"]).total_seconds() / 60 if nxt else None
        emps = [employee_sum(p) for p in employee_files(s["dir"])] if os.path.isdir(s["dir"]) else []
        for n, g in enumerate(s["segs"], 1):
            if n == 1:
                g["opened"] = s["src"] if s["src"] in ("clear", "resume") else (
                    "start" if s["src"] in ("start", "startup") else "compact-auto")
            if n == len(s["segs"]):
                if nxt and nxt["src"] == "clear" and gap >= -1 and not any(
                        o is not s and o is not nxt and o["first"] < nxt["first"]
                        and o["last"] > s["last"] for o in sessions):
                    g["closed"] = "clear"
                    g["close_ts"] = nxt["first"]
                elif nxt is None and (now - s["last"]).total_seconds() / 60 <= OPEN_MIN:
                    g["closed"] = "open"
                else:
                    g["closed"] = "end"
            g["start"], g["end"] = min(g["t"]), max(g["t"])
            g["ws"], g["session"], g["n"] = ws, s["id"][:8], n
        for f, wt in emps:
            if f is None:
                continue
            tgt = next((g for g in s["segs"] if g["start"] <= f <= g["end"]), None)
            if tgt is None:
                before = [g for g in s["segs"] if g["start"] <= f]
                tgt = before[-1] if before else s["segs"][0]
            tgt["side_wt"] += wt
        out += s["segs"]
    for g in out:
        g["night"] = "-"
        for a, b, label in windows:
            if a <= g["start"] and (b is None or g["start"] < b):
                g["night"] = label or "overnight"
        lo = g["start"].replace(second=0, microsecond=0)
        hi = g["end"]
        g["corr"] = sum(1 for t in corrections if lo <= t <= hi + datetime.timedelta(minutes=1))
        g["diff"] = sum(1 for t in diffs if lo <= t <= hi + datetime.timedelta(minutes=1))
        g["deleg"] = sum(1 for t in deleg if lo <= t <= hi + datetime.timedelta(minutes=1))
        g["lesson"] = sum(1 for t in lessons if lo <= t <= hi + datetime.timedelta(minutes=1))
        g["idle"] = None
        if g["closed"] not in ("open", "end") and g["close_ts"] and g["last_asst"]:
            idle = (g["close_ts"] - g["last_asst"]).total_seconds() / 60
            g["idle"] = idle if idle >= 0 else None
    return out


def k(n):
    return "%.1f" % (n / 1000.0)


def line_of(g):
    pill = max(g["pill"].items(), key=lambda kv: kv[1]) if g["pill"] else ("-", 0)
    share = "%s %d%%" % (pill[0], round(100.0 * pill[1] / g["wt"])) if g["wt"] else "-"
    cols = [fmt_local(g["start"]), fmt_local(g["end"]), g["ws"], g["session"],
            str(g["n"]), g["opened"], g["closed"], g["night"], str(g["prompts"]),
            str(g["turns"]), str(g["calls"]), str(g["emp"]), k(g["wt"]), k(g["raw"]),
            k(g["side_wt"]), share, k(g["peak"]), k(g["close"]),
            k(g["rebuild"] or 0), str(g["corr"]), str(g["diff"]),
            "-" if g["idle"] is None else "%.0f" % g["idle"],
            str(g["deleg"]), str(g["stops"]), str(g["lesson"])]
    return " | ".join(cols)


def write_outputs(segs, days, now, seg_out, night_out):
    cutoff = now - datetime.timedelta(days=days)
    shown = [g for g in segs if g["end"] >= cutoff]
    shown.sort(key=lambda g: g["start"])
    night = [g for g in shown if g["night"] != "-"]
    with open(seg_out, "w", encoding="utf-8") as fh:
        fh.write(NOTE + " (last %d days)\n%s\n" % (days, HEADER))
        fh.write("".join(line_of(g) + "\n" for g in shown))
    with open(night_out, "w", encoding="utf-8") as fh:
        fh.write(NOTE + " (overnight only, last %d days)\n%s\n" % (days, HEADER))
        if night:
            fh.write("".join(line_of(g) + "\n" for g in night))
        else:
            fh.write("# no overnight window is on record yet, so no segment is overnight\n")
    return shown, night


def med(xs):
    return statistics.median(xs) if xs else 0


def compare_lines(shown):
    if not shown:
        return ["no segments in the window, nothing to compare"]
    groups = {}
    for g in shown:
        key = (g["closed"], "overnight" if g["night"] != "-" else "attended")
        groups.setdefault(key, []).append(g)
    rows = ["closed by | when | n | median wtd k | mean wtd k | wtd k per call | "
            "median rebuild k | median peak k | corrections | deleg corrected | hook stops | lesson advised (each per 100 calls)"]
    stats = {}
    for key in sorted(groups, key=lambda x: (x[1], x[0])):
        gs = groups[key]
        w = [g["wt"] for g in gs]
        calls = sum(g["calls"] for g in gs)
        per_call = sum(w) / calls if calls else 0
        corr = 100.0 * sum(g["corr"] for g in gs) / calls if calls else 0
        stats[key] = (len(gs), med(w), per_call, med([g["rebuild"] or 0 for g in gs]),
                      med([g["peak"] for g in gs]), corr)
        rate = [100.0 * sum(g[f] for g in gs) / calls if calls else 0
                for f in ("deleg", "stops", "lesson")]
        rows.append("%s | %s | %d | %s | %s | %s | %s | %s | %.1f | %.1f | %.1f | %.1f" % (
            key[0], key[1], len(gs), k(med(w)), k(sum(w) / len(w)), k(per_call),
            k(stats[key][3]), k(stats[key][4]), corr, rate[0], rate[1], rate[2]))
    keys = sorted(stats, key=lambda x: (x[1], x[0]))
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if a[1] != b[1] and a[0] != b[0]:
                continue
            sa, sb = stats[a], stats[b]
            word = "within %s work" % a[1] if a[1] == b[1] else "closed by %s" % a[0]
            what = "%s vs %s" % (a[0], b[0]) if a[1] == b[1] else "%s vs %s" % (a[1], b[1])
            if sb[2] and sa[2]:
                rows.append("%s (%s): %s per tool call cost %s weighted k against %s, "
                            "a ratio of %.2f." % (what, word, a[0] if a[1] == b[1] else a[1],
                                                  k(sa[2]), k(sb[2]), sa[2] / sb[2]))
    rows.append("rests on: " + ", ".join("%s %s n=%d%s" % (
        kk[0], kk[1], stats[kk][0], " (too few to call)" if stats[kk][0] < 5 else "")
        for kk in keys))
    return rows


def run_line(segs_shown, ws, now):
    cl = {}
    for g in segs_shown:
        cl[g["closed"]] = cl.get(g["closed"], 0) + 1
    by = " ".join("%s=%d" % kv for kv in sorted(cl.items())) or "-"
    night = sum(1 for g in segs_shown if g["night"] != "-")
    return "%s | %s | %d | %s | %d" % (now.astimezone().strftime("%Y-%m-%d %H:%M"),
                                       ws, len(segs_shown), by, night)


def load_all(now):
    ws = UR.workstation()
    segs = build(UR.transcript_dirs(), ws, now,
                 read_windows(WINDOWS, ws),
                 read_times(CORRECTIONS, ws, kinds=("RECORD",)),
                 read_times(INTENT_LOG, ws, kinds=("RESOLVED",), verdict="DIFFERENT"),
                 read_deleg(DELEG, ws), read_lessons(LESSONS, ws))
    return ws, segs


# ---------------------------------------------------------------- selftest

def _write(path, recs):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("".join(json.dumps(r) + "\n" for r in recs))


def selftest():
    now = datetime.datetime.now().astimezone().replace(second=0, microsecond=0)
    day = now.replace(hour=0, minute=0) - datetime.timedelta(days=3)

    def at(h, m, extra_days=0):
        return (day + datetime.timedelta(days=extra_days, hours=h, minutes=m)).astimezone(
            datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")

    def user(h, m, text="do it", d=0):
        return {"type": "user", "timestamp": at(h, m, d), "message": {"role": "user", "content": text}}

    def asst(h, m, mid, n_tools=1, tool="Read", d=0):
        return {"type": "assistant", "timestamp": at(h, m, d), "message": {
            "id": mid, "model": "claude-sonnet-5-5",
            "content": [{"type": "tool_use", "id": mid + "t%d" % i, "name": tool, "input": {}}
                        for i in range(n_tools)],
            "usage": {"input_tokens": 10, "output_tokens": 100,
                      "cache_read_input_tokens": 1000,
                      "cache_creation": {"ephemeral_5m_input_tokens": 200,
                                         "ephemeral_1h_input_tokens": 0}}}}
    tmp = tempfile.mkdtemp(prefix="seglab_")
    proj = os.path.join(tmp, "proj")
    s1, s2 = "11111111-aaaa", "22222222-bbbb"
    boundary = {"type": "system", "subtype": "compact_boundary", "timestamp": at(2, 30),
                "compactMetadata": {"trigger": "auto"}}
    summary = {"type": "user", "isCompactSummary": True, "timestamp": at(0, 1),
               "message": {"role": "user", "content": "summary"}}
    _write(os.path.join(proj, s1 + ".jsonl"), [
        user(1, 0), asst(1, 1, "m1", 2), asst(1, 1, "m1", 0),   # repeated id counts once
        user(1, 5), asst(1, 6, "m2", 1, "Agent"),
        boundary, summary,
        user(3, 0), asst(3, 1, "m3", 1), asst(3, 2, "m4", 3),
        {"type": "system", "subtype": "stop_hook_summary", "timestamp": at(3, 2),
         "hookErrors": ["advised"]},
        {"type": "system", "subtype": "stop_hook_summary", "timestamp": at(3, 2),
         "hookErrors": []}])
    _write(os.path.join(proj, s1, "subagents", "agent-x.jsonl"), [
        user(3, 1, "brief"), asst(3, 1, "e1", 0)])
    _write(os.path.join(proj, s2 + ".jsonl"), [
        {"type": "attachment", "timestamp": at(3, 5, 2),
         "attachment": {"type": "hook_success", "hookName": "SessionStart:clear"}},
        user(3, 5, d=2), asst(3, 6, "m5", 1, d=2)])
    win = os.path.join(tmp, "windows.txt")
    with open(win, "w", encoding="utf-8") as fh:
        fh.write("ON | %s | WS1 | 11111111 | night test\n" % fmt_local(day + datetime.timedelta(hours=2, minutes=45)))
        fh.write("OFF | %s | WS1 | 11111111 | night test\n" % fmt_local(day + datetime.timedelta(hours=3, minutes=30)))
    cor = os.path.join(tmp, "corrections.txt")
    with open(cor, "w", encoding="utf-8") as fh:
        fh.write("RECORD | C0001 | %s | WS1 | x | y | z\n" % fmt_local(day + datetime.timedelta(hours=3, minutes=1)))
    ilog = os.path.join(tmp, "intent_log.txt")
    with open(ilog, "w", encoding="utf-8") as fh:
        fh.write("CLAIM | I1 | %s | WS1 | a | t | c |  | PENDING | | \n" % fmt_local(day + datetime.timedelta(hours=1, minutes=2)))
        fh.write("RESOLVED | I1 | %s | WS1 | a | t | c | m | DIFFERENT | s | \n" % fmt_local(day + datetime.timedelta(hours=1, minutes=3)))
    dl = os.path.join(tmp, "deleg.txt")
    with open(dl, "w", encoding="utf-8") as fh:
        fh.write("%s | WS1 | Dx1 | PENDING | m | t\n" % fmt_local(day + datetime.timedelta(hours=3, minutes=1)))
        fh.write("%s | WS1 | Dx2 | PENDING | m | t\n" % fmt_local(day + datetime.timedelta(hours=1, minutes=2)))
        fh.write("RESOLVED | Dx1 | CORRECTED: wrong\nRESOLVED | Dx2 | OK\n")
    ls = os.path.join(tmp, "lessons.txt")
    with open(ls, "w", encoding="utf-8") as fh:
        fh.write("%s | WS1 | ADVISED | x\n" % fmt_local(day + datetime.timedelta(hours=3, minutes=1)))
        fh.write("%s | WS1 | MATCHED | x\n" % fmt_local(day + datetime.timedelta(hours=3, minutes=1)))
    bad = []

    def check(name, got, want):
        if got != want:
            bad.append("%s: got %r want %r" % (name, got, want))
    ws = "WS1"
    segs = build([proj], ws, now, read_windows(win, ws), read_times(cor, ws, ("RECORD",)),
                 read_times(ilog, ws, ("RESOLVED",), "DIFFERENT"),
                 read_deleg(dl, ws), read_lessons(ls, ws))
    check("segment count", len(segs), 3)
    a, b, c = segs
    check("opened", (a["opened"], b["opened"], c["opened"]), ("start", "compact-auto", "clear"))
    check("clear after two days", b["closed"], "clear")
    check("closed", (a["closed"], b["closed"], c["closed"]), ("compact-auto", "clear", "end"))
    # one turn: in 10 + out 100*5 + read 1000*0.1 + c5 200*1.25 = 860 weighted, 1310 raw
    check("tokens seg1", (a["turns"], round(a["wt"]), a["raw"]), (2, 1720, 2620))
    check("tokens seg2", (b["turns"], round(b["wt"]), b["raw"]), (2, 1720, 2620))
    check("tool calls", (a["calls"], b["calls"], c["calls"]), (3, 4, 1))
    check("employees", (a["emp"], b["emp"]), (1, 0))
    check("prompts", (a["prompts"], b["prompts"], c["prompts"]), (2, 1, 1))
    check("overnight", (a["night"], b["night"], c["night"]), ("-", "night test", "-"))
    check("rebuild", round(b["rebuild"]), 860)
    check("peak", a["peak"], 1210)
    check("employee tokens", round(b["side_wt"]), 860)
    check("corrections", (a["corr"], b["corr"], c["corr"]), (0, 1, 0))
    check("intent diff", (a["diff"], b["diff"]), (1, 0))
    check("idle", (round(a["idle"]), round(b["idle"]), c["idle"]), (84, 2 * 1440 + 3, None))
    check("deleg corrected", (a["deleg"], b["deleg"]), (0, 1))
    check("hook stops", (a["stops"], b["stops"]), (0, 1))
    check("lesson advised", (a["lesson"], b["lesson"]), (0, 1))
    out_seg, out_night = os.path.join(tmp, "s.txt"), os.path.join(tmp, "n.txt")
    shown, night = write_outputs(segs, 30, now, out_seg, out_night)
    check("night file", len(night), 1)
    with open(out_seg, encoding="utf-8") as fh:
        check("seg file lines", sum(1 for ln in fh if not ln.startswith("#")), 3)
    rows = compare_lines(shown)
    check("compare rows", sum(1 for r in rows if r.startswith(("compact-auto", "clear", "end"))), 4)
    check("compare empty", compare_lines([]), ["no segments in the window, nothing to compare"])
    empty = os.path.join(tmp, "empty")
    os.makedirs(empty)
    nothing = build([empty], ws, now)
    check("empty folder", nothing, [])
    _, none_night = write_outputs(nothing, 30, now, out_seg, out_night)
    with open(out_night, encoding="utf-8") as fh:
        check("empty night note", "no overnight window" in fh.read(), True)
    if bad:
        print("segment_ledger selftest FAILED:\n  " + "\n  ".join(bad))
        return 1
    print("segment_ledger selftest passed: 3 segments, boundaries, tokens, calls, overnight, compare, empty")
    return 0


def main():
    ap = argparse.ArgumentParser(description="the segment ledger: compaction against /clear")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--compare", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    now = datetime.datetime.now().astimezone()
    ws, segs = load_all(now)
    cutoff = now - datetime.timedelta(days=a.days)
    shown = [g for g in segs if g["end"] >= cutoff]
    if a.compare:
        print("\n".join(compare_lines(shown)))
        return 0
    if not shown:
        print("segment_ledger: no segments in the last %d days" % a.days)
    os.makedirs(HIST, exist_ok=True)
    shown, night = write_outputs(segs, a.days, now, SEG_OUT, NIGHT_OUT)
    line = run_line(shown, ws, now)
    _ledger.append_unless_identical(RUNS_OUT, line)
    print("segment_ledger: %d segments (%d overnight) in the last %d days -> %s | %s"
          % (len(shown), len(night), a.days, os.path.relpath(SEG_OUT, ROOT), line))
    return 0


if __name__ == "__main__":
    sys.exit(main())
