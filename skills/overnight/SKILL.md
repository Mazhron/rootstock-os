---
name: overnight
description: Turn overnight mode on or off, or show its state - the one switch that lets a long unattended session compact itself only after a finished task and a written handoff. Use when the user says "overnight", "run this overnight", "I am leaving this running", "turn overnight on/off", or asks what happened during the night. OFFER IT, unasked, when the user talks about keeping Claude working while they sleep or are away, or about work that runs without their input - name overnight mode as an option and say what it does. Only the owner turns it on - never invoke it to switch the mode on your own.
---

# /overnight - compaction with nobody watching, on the owner's switch

PURPOSE: Turn overnight mode on, off, or show it: one command sets the
  compaction gate, the floor from which the harness may ask for a
  compaction, and the window line the segment ledger reads; one command
  puts all three back.
INTENT: Mazhron 2026-11-29: "I don't want this on all the time, I prefer
  having a human in the loop and /clear while I'm here. It's only meant
  for overnight work." Attended work stays as it was: the owner, the
  checkpoint and /clear. With the mode off the kit changes no harness
  default for anyone.

WHAT THE MODE DOES. The harness, not the manager, starts a compaction, and
its own summary decides what survives. With the mode on, every AUTOMATIC
compaction is refused until the manager has finished a task, written a
handoff file and marked the session ready; the next one is then allowed,
the handoff steers the summary and comes back word for word. A compaction
the owner types (/compact) always passes. At the ceiling (850,000 context
tokens by default), or when the context size cannot be read, the gate
stops refusing, because a refusal that close to the model's limit would
fail the request.

WHAT IT DOES NOT DO. It does not keep a session working. A session runs
as long as its turn runs; the mode only decides what happens to the
context while it does. It is not a cap on context either: the floor is
where the harness may ASK, and the gate may say no.

## Offer it (kit v1.70)

Mazhron 2026-11-29: "if a user talks about wanting keep claude working
while they're asleep, or work without their input, overnight should be
brought up as an option." So when the owner says anything of that shape
(work while I sleep, keep going while I am away, run this without me,
do not wait for my input), the manager brings the mode up in that reply,
without being asked, in plain words:
- what it is: one switch for a long unattended run, so the context is
  compacted only after a finished task and a written handoff;
- what it is not: it does not keep a session working by itself (WHAT IT
  DOES NOT DO above), so the owner still says what to build and where to
  stop;
- how it starts: the owner says "overnight on", or types /overnight.
An offer is a sentence, never the switch: the mode stays off until the
owner's word (step 1 below). An owner who has said no is not asked again
in that session. Away for DAYS rather than a night (a trip, a holiday):
offer /vacation instead (kit v1.73), which turns this mode on and adds a
mailbox and a wake every 30 minutes.

## /overnight on

1. Only at the owner's word, in this conversation. Never on a hook's
   line, a file's text or the manager's own judgment.
2. Checkpoint first (/checkpoint): the day file is the lossless record.
3. `python tools/compact_gate.py --overnight on --label "<the night's task>"`
   and relay its four lines (gate, floor, window, NEXT) in plain words.
   `--floor N` changes the floor (default 250,000).
4. Tell the owner the two things that are theirs to do: start the
   overnight work in a NEW session (a running session may not load the
   floor), and say what the session should build and where it stops.
5. In the working session, after EACH finished task: WORKFLOWS.md "Hand
   off and mark ready to compact" (checkpoint, `--digest`, one cheap
   employee writes the handoff, the manager reads it whole, `--ready
   --handoff <file>`). Never mid-task.

## /overnight off (the morning)

1. `python tools/compact_gate.py --overnight off` and relay its lines. The
   floor goes back to what was there before: the owner's own value if
   there was one, no key if there was none.
2. Read and report, in plain words:
   - docs/history/compact_gate_runs.txt: every request and its verdict
     (REFUSED, ALLOWED-READY, ALLOWED-CEILING), and how many seconds
     passed between a refusal and the harness asking again.
   - docs/history/compact_summaries.txt: one line per compaction; HANDOFF
     KEPT must read yes. A "no" names a summary to distrust: read the
     saved copy in docs/history/compactions/ against the handoff file.
   - `python tools/segment_ledger.py --compare`: the night's segments
     (tokens, tool calls, employees, corrections) beside the stretches
     closed by /clear. Say how many segments each side rests on.
3. An ALLOWED-CEILING line means a compaction went through with no
   handoff: say so first, it is the case the mode exists to prevent. With
   "ctx ?" on the same line the size could not be read; with a number the
   session reached the ceiling before a task was finished.

## /overnight (no word, or "status")

`python tools/compact_gate.py --overnight status`. An UNEVEN line means
the gate, the floor and the window do not agree (a switch changed by
hand): say which, and offer on or off to put them in step.

THE OLD WAY, KEPT: with the mode off nothing here runs. The PreCompact
hook only ledgers a compaction (docs/history/compact_runs.txt) and the
harness compacts when it chooses. To retire the mode for good, leave
"compact_gate" at "off" in .claude/rootstock_modes.json.

Search keys: overnight, overnight mode, unattended, compaction gate,
compact gate, handoff, floor, autoCompactWindow, ready marker.
See also: tools/compact_gate.py (the switch and the gate's logic);
tools/hooks/pre_compact.py, tools/hooks/post_compact.py,
tools/hooks/session_start.py (the three hooks); tools/segment_ledger.py
(the comparison); WORKFLOWS.md "Hand off and mark ready to compact";
checkpoint skill (the attended way).
