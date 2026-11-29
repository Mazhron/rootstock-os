"""PostCompact hook: save the summary the harness wrote and check the handoff
survived it (THE COMPACTION GATE, kit v1.68).

Fires after every compaction. Side effects only, no stdout: the summary text
goes to docs/history/compactions/YYYY-MM-DD-HHMMSS-<session 8>.md under a
four line header, and one line goes to docs/history/compact_summaries.txt.
HANDOFF KEPT says whether the handoff's first 200 characters (whitespace
collapsed) are found in the summary (whitespace collapsed): yes, no, or none
when this session has no consumed or injected handoff.

Answers `--selftest` (PASS/FAIL lines on a temp root, never the real ledgers).

PURPOSE: PostCompact hook that saves each compaction's summary to
  docs/history/compactions/ with a four line header and appends one line to
  docs/history/compact_summaries.txt (date time | ws | session 8 | trigger |
  summary chars | ~tokens | handoff chars | HANDOFF KEPT yes/no/none); never
  prints, never fails the turn.
INTENT: Mazhron 2026-11-29: the running session decides what its summary must
  keep; this is the receipt that shows whether the harness's summary kept
  the handoff word for word, so the trial can be judged on evidence.

Search keys: post compact hook, compact summary, handoff kept, compactions
  folder, compact_summaries ledger.
See also: hooks/pre_compact.py (the gate); tools/compact_gate.py (markers);
hooks/session_start.py (puts the handoff back); docs/history/compact_summaries.txt.
"""
import datetime
import os
import re
import sys

from _hooklib import ROOT, read_input

LEDGER_REL = os.path.join("docs", "history", "compact_summaries.txt")
DIR_REL = os.path.join("docs", "history", "compactions")
HEADER = ("# COMPACT SUMMARIES (PostCompact hook): date time | ws | session (8) | "
          "trigger | summary chars | ~tokens (chars/4) | handoff chars | "
          "HANDOFF KEPT yes/no/none\n")


def _squash(t):
    return re.sub(r"\s+", " ", t or "").strip()


def handoff_kept(handoff, summary):
    """yes / no / none: the first 200 characters of the handoff, whitespace
    collapsed, found in the summary, whitespace collapsed."""
    if not handoff or not handoff.strip():
        return "none"
    return "yes" if _squash(handoff)[:200] in _squash(summary) else "no"


def record(root, ws, data, handoff_path, handoff_text, now=None):
    """Writes the summary file and the ledger line; returns (file, line)."""
    now = now or datetime.datetime.now()
    summary = data.get("compact_summary") or ""
    trigger = data.get("trigger", "?")
    s8 = (data.get("session_id") or "-")[:8]
    d = os.path.join(root, DIR_REL)
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "%s-%s.md" % (now.strftime("%Y-%m-%d-%H%M%S"), re.sub(r"[^A-Za-z0-9_-]", "_", s8)))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("trigger: %s | workstation: %s\n" % (trigger, ws))
        fh.write("session: %s\n" % (data.get("session_id") or "-"))
        fh.write("characters: %d\n" % len(summary))
        fh.write("handoff: %s\n\n" % (handoff_path or "none"))
        fh.write(summary + "\n")
    lp = os.path.join(root, LEDGER_REL)
    fresh = not os.path.isfile(lp)
    hlen = len(handoff_text) if handoff_text else 0
    line = "%s | %s | %s | %s | %d | %d | %d | %s\n" % (
        now.strftime("%Y-%m-%d %H:%M"), ws, s8, trigger, len(summary), len(summary) // 4,
        hlen, handoff_kept(handoff_text, summary))
    with open(lp, "a", encoding="utf-8") as fh:
        if fresh:
            fh.write(HEADER)
        fh.write(line)
    return path, line


def main():
    try:
        data = read_input()
        import checkpoint as cp
        import compact_gate as cg
        ws = cp.which_ws()
        hpath = htext = None
        try:
            m, _ = cg.find_marker(cg.env_ids(data.get("session_id")), ROOT)
            if m and m.get("state") in ("consumed", "injected"):
                htext = cg.handoff_text(m, ROOT)
                hpath = cg.rel(m.get("handoff", ""), ROOT) if htext is not None else None
        except Exception:
            pass
        record(ROOT, ws, data, hpath, htext)
    except Exception:
        pass   # a hook must never crash the turn; the receipt is best effort


def _selftest():
    import tempfile
    fails = 0

    def check(ok, name):
        nonlocal fails
        print(("PASS  " if ok else "FAIL  ") + name)
        fails += not ok

    check(handoff_kept("", "x") == "none" and handoff_kept(None, "x") == "none",
          "handoff_kept: none when there is no handoff")
    ho = "HANDOFF\nTask:   demo\n\nNext: step   two " + "z" * 300
    check(handoff_kept(ho, "intro " + ho.replace("\n", " ") + " end") == "yes",
          "handoff_kept: yes when the first 200 chars survive, whitespace aside")
    check(handoff_kept(ho, "a summary that lost it") == "no", "handoff_kept: no when lost")
    root = tempfile.mkdtemp(prefix="post_compact_")
    now = datetime.datetime(2026, 11, 29, 10, 11, 12)
    data = {"trigger": "auto", "session_id": "abcdef1234567890", "compact_summary": "the summary " + ho}
    p, line = record(root, "WS1", data, "docs/h.md", ho, now)
    body = open(p, encoding="utf-8").read().splitlines()
    check(os.path.basename(p) == "2026-11-29-101112-abcdef12.md" and body[0].startswith("trigger: auto")
          and body[2].startswith("characters: ") and body[3] == "handoff: docs/h.md",
          "record: saved file name and the four line header")
    ll = open(os.path.join(root, LEDGER_REL), encoding="utf-8").read().splitlines()
    f = ll[1].split(" | ")
    check(ll[0].startswith("#") and len(f) == 8 and f[3] == "auto" and f[7] == "yes" and f[6] == str(len(ho)),
          "record: ledger header and eight fields, HANDOFF KEPT yes")
    p2, line2 = record(root, "WS1", {"trigger": "manual", "compact_summary": "bare"}, None, None, now)
    check(line2.rstrip().endswith("| 0 | none") and os.path.isfile(p2), "record: no handoff -> 0 and none")
    print("post_compact selftest: %d failed" % fails)
    return 1 if fails else 0


if __name__ == "__main__":
    if "--selftest" in sys.argv[1:]:
        sys.exit(_selftest())
    main()
