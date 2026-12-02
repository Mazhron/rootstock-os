"""THE KEEP-WARM TRIAL (the CEO 2026-09-29, going to bed: "Please make sure we
are keeping real data to find whats best for short vs long term options.
Stick to the maximum of 16 pings and then give me feedback at the end.")

PURPOSE: Run and measure the cache keep-warm ping. `--ping` is what the
  scheduled ping turn calls: it appends one line to the ledger (time, ping N
  of 16, live context tokens, the trial id) and prints the exact reply the
  ping turn gives, or the stop line at the cap. `--report` reads the
  session's transcript and prices every ping turn from the harness's own
  usage records: cache read, cache write, output, the weighted cost, the
  context growth each ping left behind (the residue), hit or MISS, and the
  break-even against the one cache rewrite the pings exist to prevent, at
  both cache-read multipliers (0.025 on Fable 5.1, 0.1 on every other
  model), so the short-pause and the long-pause cases each get a number.
  `--should-arm` (kit v1.74) answers ARM with a cap, or SKIP, before a
  ping loop is armed: the cap is the newest recorded report's break-even
  for the session's model, rounded down (`--cap auto` uses the same
  number); vacation mode inside its window, before its wind-down wake, is
  a SKIP (its own wakes keep the cache warm), and a pause of known length (`--gap-hours`, or the
  night until vacation mode's window opens) is a SKIP when covering it
  takes more pings than the cap. Each answer is ledgered.
  Mazhron 2026-12-02, after nine pings on a 0.1x model cost 136% of the
  rewrite they were meant to save: "Ok, do what you need to do to fix
  his. We need it figured out by tomorrow."
INTENT: The cache lives one hour after its last read; a pause longer than
  that rewrites the whole context at 2x. A ping re-reads it at the read
  multiplier instead. Whether that wins depends on the pause length, the
  context size, the model, and the residue each ping leaves in the context
  for every later turn to re-read. The WORKFLOWS entry priced the ping at
  0.1x and left the residue out; this script measures both so the decision
  (keep, retune, retire) rests on the ledger, not on the arithmetic that
  proposed the trial.

Usage:
    python tools/keepwarm.py --should-arm [--gap-hours H] [--interval 55]
    python tools/keepwarm.py --ping [--trial ID] [--cap auto|N] [--interval 55]
    python tools/keepwarm.py --report [--trial ID] [--session PREFIX] [--record]
    python tools/keepwarm.py --selftest

Ledger: docs/history/keepwarm_runs.txt (append-only; PING lines while the
trial runs, one REPORT line when --report --record is called). This script
writes nothing but ledger appends and deletes nothing (the selftest feeds
the parser lines in memory, no temp file).

Search keys: keep-warm, keepwarm, cache warm, ping trial, cache TTL, cache
rewrite, break-even, residue, 16 pings, 55 minutes, ScheduleWakeup.
See also: WORKFLOWS.md "Keep the cache warm across a pause"; tools/
usage_report.py (the pricing law, the miss detector); tools/checkpoint.py
(the transcript probe); docs/history/cache_misses.txt.
"""
import argparse
import datetime as dt
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import checkpoint as cp  # noqa: E402  (the transcript probe, which_ws)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "docs", "history", "keepwarm_runs.txt")
MARKER = "[keep-warm ping"          # every ping prompt starts with this
CAP_DEFAULT = "auto"                # the measured break-even for the session's model
# used only when the ledger holds no report yet: the 2026-12-02 trial's
# break-even with its closing report turn counted (18.5 at 0.025x, 5.7 at
# 0.1x), rounded down
CAP_FALLBACK = {"fable": 18, "other": 5}
INTERVAL_DEFAULT = 55               # minutes between pings (the TTL is 60)
VACATION_STATE = os.path.join(ROOT, ".claude", "vacation.json")
# the pricing law, copied from usage_report.py so this file imports nothing
# heavy at ping time
W_INPUT, W_WRITE_1H, W_OUTPUT = 1.0, 2.0, 5.0
READ_MULT = {"fable": 0.025, "other": 0.1}
MISS_SHARE = 0.5


def now_str():
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def default_trial():
    return dt.date.today().strftime("T%Y%m%d")


def ledger_lines():
    if not os.path.isfile(LEDGER):
        return []
    with open(LEDGER, encoding="utf-8") as fh:
        return [ln.rstrip("\n") for ln in fh if ln.strip()]


def append(line):
    os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
    with open(LEDGER, "a", encoding="utf-8", newline="") as fh:
        fh.write(line + "\n")


# ------------------------------------------------------------------ ping --
def ping(trial, cap, interval):
    """Append the PING line and print the reply the ping turn gives."""
    n = sum(1 for ln in ledger_lines()
            if "| PING |" in ln and "| %s |" % trial in ln) + 1
    ctx = cp.context_load()
    ctx_s = "%dk" % (ctx // 1000) if ctx else "?"
    append("%s | %s | PING | %s | %d/%d | ctx %s | every %dm" % (
        now_str(), cp.which_ws(), trial, n, cap, ctx_s, interval))
    if n >= cap:
        print("keep-warm: stopped after %d pings (the cap); the report is "
              "next, then re-arm at a real turn if the pause continues" % cap)
        return 1
    print("keep-warm: ping %d of %d" % (n, cap))
    return 0


# ------------------------------------------------------------ should-arm --
def model_class(name):
    return "fable" if "fable" in (name or "").lower() else "other"


def current_model():
    """The model of the newest assistant record in the newest transcript."""
    path = find_transcript(None)
    if not path:
        return ""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 2000000))
            tail = fh.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return ""
    for ln in reversed(tail):
        if '"model"' not in ln:
            continue
        try:
            m = (json.loads(ln).get("message") or {}).get("model") or ""
        except (ValueError, AttributeError):
            continue
        if m and not m.startswith("<"):
            return m
    return ""


def _cap_of(text):
    """A break-even as the report printed it -> the cap, always below it."""
    return max(1, int(math.ceil(float(text))) - 1)


def measured_caps(lines):
    """({fable: cap, other: cap}, source) from the newest REPORT line."""
    for ln in reversed(lines):
        if "| REPORT |" not in ln:
            continue
        f = re.search(r"read 0\.025x: [^/]*?break-even at ([\d.]+) pings", ln)
        o = re.search(r"read 0\.1x: [^/]*?break-even at ([\d.]+) pings", ln)
        if f and o:
            return ({"fable": _cap_of(f.group(1)), "other": _cap_of(o.group(1))},
                    "the report of %s" % ln[:16])
    return dict(CAP_FALLBACK), "the fallback numbers (no recorded report)"


def read_vacation():
    try:
        with open(VACATION_STATE, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def decide_arm(cap, vac, now, interval, gap_hours=None):
    """-> (ARM|SKIP, pings to arm, reason). Pure: no file is read."""
    if vac.get("state") == "on":
        start, end = vac.get("hours", [9, 21])
        every = int(vac.get("every", 30))
        close = now.replace(hour=0, minute=0, second=0, microsecond=0) + dt.timedelta(hours=end)
        if start <= now.hour and now < close - dt.timedelta(minutes=every):
            return ("SKIP", 0, "vacation mode is inside its window: its wake every %d "
                    "minutes keeps the cache warm" % every)
        if gap_hours is None:
            nxt = now.replace(hour=start, minute=0, second=0, microsecond=0)
            if nxt <= now:
                nxt += dt.timedelta(days=1)
            gap_hours = (nxt - now).total_seconds() / 3600.0
    if gap_hours is not None:
        need = max(1, int(math.ceil(gap_hours * 60.0 / interval)))
        if need > cap:
            return ("SKIP", 0, "a pause of %.1f hours takes %d pings, past this model's cap "
                    "of %d: the one rewrite at the next turn is cheaper" % (gap_hours, need, cap))
        return ("ARM", need, "a pause of %.1f hours takes %d pings, inside this model's cap "
                "of %d" % (gap_hours, need, cap))
    return ("ARM", cap, "the pause has no known length: ping up to this model's cap of %d, "
            "its break-even rounded down" % cap)


def resolve_cap(cap_arg, model=None):
    if str(cap_arg).lower() != "auto":
        return int(cap_arg), "given"
    caps, src = measured_caps(ledger_lines())
    cls = model_class(model if model is not None else current_model())
    return caps[cls], "the %s price in %s" % ("Fable" if cls == "fable" else "0.1x", src)


def should_arm(gap_hours, interval, now=None):
    model = current_model()
    cap, src = resolve_cap("auto", model)
    verdict, n, why = decide_arm(cap, read_vacation(), now or dt.datetime.now(),
                                 interval, gap_hours)
    append("%s | %s | SHOULD-ARM | %s | cap %d | %s | %s" % (
        now_str(), cp.which_ws(), verdict, n, model or "model ?", why))
    if verdict == "ARM":
        print("KEEP-WARM ARM --cap %d: %s (model %s; the cap from %s)" % (
            n, why, model or "?", src))
    else:
        print("KEEP-WARM SKIP: %s (model %s; the cap from %s). Arm nothing." % (
            why, model or "?", src))
    return 0


# ---------------------------------------------------------------- report --
def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        for part in content:
            if isinstance(part, dict) and part.get("type") == "text":
                return part.get("text") or ""
            if isinstance(part, dict) and part.get("type") == "tool_result":
                return None          # a tool result, not a human prompt
    return ""


def _ts(rec):
    t = rec.get("timestamp")
    if not t:
        return None
    try:
        return dt.datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone()
    except ValueError:
        return None


def parse_pings(lines):
    """[{n, start, ctx, read, write, inp, out, model, real_turn_before}] -
    one per ping prompt in the transcript lines, its cost = every assistant
    record until the next human prompt."""
    pings, cur, real_since = [], None, False
    for ln in lines:
        try:
            rec = json.loads(ln)
        except ValueError:
            continue
        typ = rec.get("type")
        msg = rec.get("message") or {}
        if typ == "user":
            txt = _text(msg.get("content"))
            if txt is None:
                continue                     # tool result
            if txt.lstrip().startswith(MARKER):
                cur = {"n": len(pings) + 1, "start": _ts(rec), "ctx": 0,
                       "read": 0, "write": 0, "inp": 0, "out": 0,
                       "model": "?", "real_turn_before": real_since}
                pings.append(cur)
                real_since = False
            else:
                cur = None
                real_since = True
        elif typ == "assistant" and cur is not None:
            u = msg.get("usage") or {}
            if not u:
                continue
            rd = int(u.get("cache_read_input_tokens") or 0)
            wr = int(u.get("cache_creation_input_tokens") or 0)
            ip = int(u.get("input_tokens") or 0)
            cur["read"] += rd
            cur["write"] += wr
            cur["inp"] += ip
            cur["out"] += int(u.get("output_tokens") or 0)
            cur["ctx"] = max(cur["ctx"], rd + wr + ip)
            m = (msg.get("model") or "").lower()
            cur["model"] = "fable" if "fable" in m else (m or cur["model"])
    return pings


def weighted(p, mult):
    return (p["inp"] * W_INPUT + p["write"] * W_WRITE_1H
            + p["read"] * mult + p["out"] * W_OUTPUT)


def _k(n):
    n = float(n)
    if abs(n) >= 1000:
        return "%.1fk" % (n / 1000.0)
    return "%d" % n


def report_lines(pings, trial, interval=INTERVAL_DEFAULT):
    if not pings:
        return ["KEEP-WARM REPORT %s: no ping turns in this transcript" % trial]
    out = ["KEEP-WARM REPORT %s: %d ping(s), from the harness usage records"
           % (trial, len(pings))]
    out.append("  n | time  | gap | ctx    | read   | write | out | hit  | "
               "residue | weighted@fable | weighted@0.1")
    prev = None
    cum = {"fable": 0.0, "other": 0.0}
    misses = 0
    residues = []
    for p in pings:
        gap = ("%3dm" % ((p["start"] - prev["start"]).total_seconds() // 60)
               if prev and p["start"] and prev["start"] else "  -")
        hit = "MISS" if p["ctx"] and p["write"] >= MISS_SHARE * p["ctx"] else "hit"
        if hit == "MISS":
            misses += 1
        res = (p["ctx"] - prev["ctx"]) if prev else 0
        if prev and not p["real_turn_before"]:
            residues.append(res)
        wf, wo = weighted(p, READ_MULT["fable"]), weighted(p, READ_MULT["other"])
        cum["fable"] += wf
        cum["other"] += wo
        out.append(" %2d | %s | %s | %6s | %6s | %5s | %3d | %-4s | %+7s | %14s | %12s" % (
            p["n"], p["start"].strftime("%H:%M") if p["start"] else "?",
            gap, _k(p["ctx"]), _k(p["read"]), _k(p["write"]), p["out"], hit,
            (_k(res) if prev else "-") + ("*" if p["real_turn_before"] else ""),
            _k(wf), _k(wo)))
        prev = p
    ctx = pings[-1]["ctx"] or 1
    rewrite = ctx * W_WRITE_1H
    out.append("  (* = a real turn sat between this ping and the last, so "
               "its residue is not the ping's)")
    out.append("  context at the end: %s; one 1h-TTL rewrite of it costs %s "
               "weighted" % (_k(ctx), _k(rewrite)))
    for key, label in (("fable", "Fable 5.1, read 0.025x"),
                       ("other", "any other model, read 0.1x")):
        per = cum[key] / len(pings)
        be = rewrite / per if per else 0
        out.append("  %s: %d pings cost %s weighted (%s each) = %.0f%% of one "
                   "rewrite; break-even at %.1f pings" % (
                       label, len(pings), _k(cum[key]), _k(per),
                       100.0 * cum[key] / rewrite, be))
    if residues:
        avg = sum(residues) / len(residues)
        out.append("  residue: %s tokens per clean ping on average (%d "
                   "measured); %d pings leave %s in the context for every "
                   "later turn to re-read" % (
                       _k(avg), len(residues), len(pings), _k(avg * len(pings))))
    out.append("  misses: %d of %d pings found the cache cold (a MISS means "
               "the gap outran the TTL, or the prefix changed)" % (
                   misses, len(pings)))
    per_f = cum["fable"] / len(pings)
    per_o = cum["other"] / len(pings)
    if per_f > 0 and per_o > 0:
        out.append("  verdict: pinging every %dm beats one rewrite for a pause "
                   "under ~%.0f hours on Fable and ~%.0f hours on any other "
                   "model; past that the rewrite is cheaper. After a checkpoint "
                   "the ping is a bet that the owner comes back to this same "
                   "chat inside that time (a /clear ends it at no cost): "
                   "--should-arm makes the call and --cap auto stops at the "
                   "break-even." % (interval, (rewrite / per_f) * (interval / 60.0),
                                    (rewrite / per_o) * (interval / 60.0)))
    return out


def find_transcript(prefix):
    files = cp._transcript_files()
    if prefix:
        for f in files:
            if os.path.basename(f).startswith(prefix):
                return f
        return None
    return files[0] if files else None


def report(trial, session, record, interval):
    path = find_transcript(session)
    if not path:
        print("KEEP-WARM REPORT: no transcript found")
        return 1
    with open(path, encoding="utf-8") as fh:
        pings = parse_pings(fh)
    lines = report_lines(pings, trial, interval)
    print("\n".join(lines))
    if record and pings:
        append("%s | %s | REPORT | %s | %s" % (
            now_str(), cp.which_ws(), trial, " // ".join(
                ln.strip() for ln in lines if not ln.startswith("  n |")
                and not re.match(r"^\s+\d+ \|", ln))))
    return 0


# -------------------------------------------------------------- selftest --
def _selftest():
    fails = 0

    def rec(typ, content=None, usage=None, ts="2026-09-29T06:00:00Z",
            model="claude-fable-5-1"):
        m = {"content": content}
        if usage:
            m["usage"] = usage
            m["model"] = model
        return json.dumps({"type": typ, "message": m, "timestamp": ts})

    def u(rd, wr, ip=10, out=20):
        return {"cache_read_input_tokens": rd, "cache_creation_input_tokens": wr,
                "input_tokens": ip, "output_tokens": out}

    lines = [
        rec("user", "hello there"),
        rec("assistant", [], u(100000, 500)),
        rec("user", MARKER + " one]", ts="2026-09-29T06:00:00Z"),
        rec("assistant", [], u(100500, 300), ts="2026-09-29T06:00:05Z"),
        rec("user", [{"type": "tool_result", "content": "x"}]),
        rec("assistant", [], u(100800, 200), ts="2026-09-29T06:00:10Z"),
        rec("user", MARKER + " two]", ts="2026-09-29T06:55:00Z"),
        rec("assistant", [], u(101000, 400), ts="2026-09-29T06:55:05Z"),
        rec("user", MARKER + " three]", ts="2026-09-29T08:10:00Z"),
        rec("assistant", [], u(0, 101400), ts="2026-09-29T08:10:05Z"),
    ]
    pings = parse_pings(lines)
    checks = [
        ("three pings parsed", len(pings) == 3),
        ("tool result does not end the ping turn", pings[0]["write"] == 500),
        ("first ping follows a real turn", pings[0]["real_turn_before"]),
        ("second ping is clean", not pings[1]["real_turn_before"]),
        ("context is the biggest box", pings[0]["ctx"] == 101010),
        ("model read as fable", pings[0]["model"] == "fable"),
    ]
    out = report_lines(pings, "SELFTEST")
    text = "\n".join(out)
    checks += [
        ("third ping is a MISS", len(out) > 4 and "MISS" in out[4]),
        ("gap of the second ping is 55m", " 55m " in text),
        ("verdict line present", "verdict: pinging every" in text),
        ("both multipliers reported", "read 0.025x" in text and "read 0.1x" in text),
    ]
    # the cap from the newest REPORT line, rounded below the break-even
    old = ("2026-12-02 00:13 | WS1 | REPORT | KW | x // Fable 5.1, read 0.025x: 9 pings "
           "cost 182.1k weighted (20.2k each) = 41% of one rewrite; break-even at 22 pings "
           "// any other model, read 0.1x: 9 pings cost 612.5k weighted (68.1k each) = "
           "136% of one rewrite; break-even at 7 pings // misses: 0")
    new = old.replace("at 22 pings", "at 22.4 pings").replace("at 7 pings", "at 6.6 pings")
    caps, src = measured_caps(["x | PING | y", old])
    checks += [
        ("caps from a whole-number report", caps == {"fable": 21, "other": 6}),
        ("caps from a one-decimal report", measured_caps([old, new])[0] == {"fable": 22, "other": 6}),
        ("no report: the fallback", measured_caps([])[0] == CAP_FALLBACK),
        ("source named", src.startswith("the report of 2026-12-02")),
        ("the report's own line parses back", measured_caps(
            ["d | W | REPORT | T | " + " // ".join(out)])[1].startswith("the report of")),
        ("model class", model_class("claude-fable-5-2") == "fable"
         and model_class("claude-opus-5-5") == "other" and model_class("") == "other"),
    ]
    # the arm decision: vacation by day, vacation at the wind-down, a known gap, none
    vac = {"state": "on", "hours": [9, 21], "every": 30}
    day = dt.datetime(2026, 12, 3, 14, 7)
    eve = dt.datetime(2026, 12, 3, 20, 45)
    checks += [
        ("vacation by day: skip", decide_arm(6, vac, day, 55)[0] == "SKIP"),
        ("vacation wind-down, cap 6: skip", decide_arm(6, vac, eve, 55)[0] == "SKIP"),
        ("vacation wind-down, cap 22: arm to 09:00", decide_arm(22, vac, eve, 55)[:2] == ("ARM", 14)),
        ("vacation before 09:00: arm to the window", decide_arm(22, vac, day.replace(hour=7), 55)[:2]
         == ("ARM", 3)),
        ("known gap past the cap: skip", decide_arm(6, {}, day, 55, gap_hours=10)[0] == "SKIP"),
        ("known gap inside the cap: arm", decide_arm(6, {}, day, 55, gap_hours=2)[:2] == ("ARM", 3)),
        ("no gap, no vacation: arm to the cap", decide_arm(6, {}, day, 55)[:2] == ("ARM", 6)),
        ("vacation off is no vacation", decide_arm(6, {"state": "off"}, day, 55)[:2] == ("ARM", 6)),
        ("a given cap stays", resolve_cap("9")[0] == 9),
    ]
    for name, ok in checks:
        print("%s: %s" % ("PASS" if ok else "FAIL", name))
        fails += 0 if ok else 1
    print("keepwarm selftest: %d failed" % fails)
    return 1 if fails else 0


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ping", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--record", action="store_true", help="append the report to the ledger")
    ap.add_argument("--trial", default=default_trial())
    ap.add_argument("--cap", default=CAP_DEFAULT, help="auto (the measured break-even) or a number")
    ap.add_argument("--interval", type=int, default=INTERVAL_DEFAULT)
    ap.add_argument("--session", default=None, help="transcript file prefix; default newest")
    ap.add_argument("--should-arm", action="store_true")
    ap.add_argument("--gap-hours", type=float, default=None)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return _selftest()
    if a.should_arm:
        return should_arm(a.gap_hours, a.interval)
    if a.ping:
        return ping(a.trial, resolve_cap(a.cap)[0], a.interval)
    if a.report:
        return report(a.trial, a.session, a.record, a.interval)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
