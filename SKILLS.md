# SKILLS.md - the skills shelf (PORTABLE, part of the future-project kit)

PURPOSE: The skills shelf: catalogs each ritual, standup, checkpoint, ship,
  brief, runaway, preserve, intent, correct, flag, overnight, vacation, as an invocable Claude Code
  skill in .claude/skills/, so a ritual runs from a script instead of from
  memory.
INTENT: Mazhron's ruling 2026-09-03: rituals that live only as law text get
  executed from memory; rituals that live as skills get executed from the
  script.

Founded 2026-09-03 on Mazhron's ruling: rituals that live only as law text
get executed from memory; rituals that live as SKILLS get executed from the
script. A skill is a markdown instruction pack in `.claude/skills/<name>/
SKILL.md`; typing `/<name>` in Claude Code loads it and Claude follows it.
Skills cost nothing at rest - they load only when invoked or clearly needed.

Search keys: skills, slash commands, rituals, plug and play, new project.
See also: SUBAGENT_METHOD.md (delegation the /brief skill enforces),
REPORTING_METHOD.md (the ledgers /standup and /checkpoint read/write),
WIKI_METHOD.md (the conventions every skill assumes), CLAUDE.md (the laws
the skills operationalize).

## The shelf (what each skill does)

- **/standup** - session opener. Runs the standup digest and hands back the
  last exchange (user's prompt + manager's response, both sides, VERBATIM -
  exact words, never paraphrased; mined from the HARNESS TRANSCRIPT, the
  ground-truth record on disk, so it survives a mid-arc /clear) and the
  project state before anything else, then THE BUDGET block (2026-09-10:
  yesterday's and today's weighted spend judged against the previous 7
  active days - a CHECK verdict is relayed verbatim, it names what went
  wrong). Use at every session start and after /clear.
- **/checkpoint** - arc closer. Push, refresh the day file's WHERE WE LEFT
  OFF (both sides of the final exchange VERBATIM + state + next-likely;
  write the reply into the file, then send that exact text), reset the
  task counter, emit the safe-to-clear marker. Ships first if mid-batch;
  only a running employee waits. Runs unasked at the end of any reply a
  hook marked CHECKPOINT DUE, and of every reply after the 80% context
  line until the /clear + standup (Mazhron 2026-10-12, THE DUE LINE); an
  open arc is checkpointed as open.
- **/ship** - batch shipper. Player-readable commit, push, build zips
  (never deleting old ones); the checkpoint counter ticks itself, never
  by hand. Runs after every completed
  batch, unprompted.
- **/brief** - delegation composer. Builds a sub-agent brief per the
  delegation laws (stamp, self-contained context, token budget line,
  diff-only reporting), then verifies cheap and ledgers the outcome.
- **/runaway** - the fan-out guard's numbers, in the owner's hands
  (Mazhron's ask 2026-09-10). Prints every limit current vs default with
  its meaning (`--limits`), takes the owner's changes (`--set`, refusing
  a warn step above its halt), proves the guard still stands
  (`--selftest`), and commits `.claude/fanout_limits.json` - the tuned
  numbers travel with the repo and survive a kit graft. Only the owner
  invokes it to raise a limit; the manager never does on its own.
- **/overnight** - the one switch for unattended work (Mazhron
  2026-11-29: "I don't want this on all the time, I prefer having a human
  in the loop and /clear while I'm here. It's only meant for overnight
  work."). On: `tools/compact_gate.py --overnight on` sets the compaction
  gate, the floor from which the harness may ask, and the ledger's window
  line; every automatic compaction is then refused until a task is
  finished and a handoff is written. Off puts all three back and reads
  the night's evidence. The manager OFFERS it, unasked, when the owner
  talks about work while they sleep or work without their input (kit
  v1.70; an offer is a sentence, never the switch). Only the owner turns it on; with it off the kit
  changes no harness default.
- **/vacation** - overnight mode's multi-day sibling (Mazhron 2026-12-01:
  "it's imperative that session is able to continue working when I'm
  gone, so the project doesn't halt just because I'm gone"). On:
  `tools/vacation.py --on --repo OWNER/NAME` turns overnight mode on,
  names a working window (09:00 to 21:00) and makes one private GitHub
  issue the mailbox; the session then makes one recurring CronCreate job
  that sends "/vacation tick" every 30 minutes inside the window. Each
  wake runs `--tick` (the owner's new comments only, STOP and RESUME, the
  checks, a heartbeat in the issue body) and follows its DO line: the
  owner's messages, the project's intake, the next queue item that needs
  nobody's answer; a question parks its item, never the session. Off
  reports the trip and puts overnight mode back. Only the owner turns it
  on.
- **/preserve** - THE PRESERVATION LAW's front (Mazhron 2026-09-11: the
  law lived in prose plus three loose scripts). Takes a target and offers
  the three lawful moves in order: RETIRE a file (`tools/retire.py`, to
  _retired/, ledgered), SHELVE a wiki section (`tools/cold_shelf.py
  --move`, verbatim, stub + index), or - only when neither does the job -
  the DELETE GRANT: the ask naming the exact target and size, the owner's
  yes, the restatement, the second yes, all four recorded verbatim by
  `tools/delete_grant.py`, then the ONE command. Never invoked by an
  employee; never raises a limit or routes around the preserve guard.
- **/intent** - files the WHY of a ruling in Mazhron's own words (Mazhron
  2026-09-13: "there should be a record of that to compare vs my
  intent"). Asks "What was the intent?" when it is not already stated,
  files a dated ASKED/WHY/GENERALIZES-TO/LIVES-IN section in INTENT.md,
  then resolves the open claim (`tools/intent_log.py --resolve ...
  --verdict same|similar|different`) so Claude's reading is measured
  against Mazhron's actual words. Never invoked by an employee.
- **/correct** - the correction ritual (Mazhron 2026-09-13's feedback-loop
  ask). Asks "What about the last thing I did needs correcting?", records
  Mazhron's words BEFORE fixing anything (`tools/correction_log.py
  --record`, which resolves the matching intent claim DIFFERENT by
  itself), fires /intent's "what was the intent?" question while the
  mismatch is fresh, then fixes and logs `--fixed`. /intent and /correct
  form one loop: a wrong build, the words that named it wrong, the why
  behind the right answer, the fix.
- **hooks** are the shelf's involuntary twin (HOOKS_METHOD.md, 2026-09-06):
  a skill runs when invoked; a hook runs when the harness reaches a moment.
  /standup now fires itself at session start, the checkpoint tick fires
  itself at every reply, and shell guards refuse what the laws forbid. A
  ritual that CAN be mechanical becomes a hook, not a longer skill.

- **/ckm** - the Claude Knowledge Matrix (Mazhron 2026-11-29: "Each
  project will use it's own knowledge and md files, but can add to and
  look at the central intelligence"). The front of tools/ckm.py: say
  whether this machine has a CKM, search it, file an entry (knowledge,
  lessons, workflows or rulings, by domain) in the same turn a thing
  worth keeping was written, without asking, mark an entry + or - or
  correct it, handle REWRITE DUE at three failures, sync between
  machines, and set it up at the owner's word. Optional: a machine
  without a CKM gets one "not set up" line. CKM_METHOD.md is the method.

- **/flag** - the purpose audit (Mazhron 2026-09-13: "Claude should
  always read-only -> Flag -> Explain"). One kit thing at a time: read it
  without editing, compare what its PURPOSE line says with what it does,
  color it GREEN (does what it says, nothing more) / YELLOW (matches in
  substance, something is off) / RED (does what it does not say, or
  crosses a law - Mazhron sees it first), then file the entry with
  `tools/purpose_audit.py --flag` into the kit's FLAGS.md (SAYS / DOES /
  FLAG, hashed to the version reviewed, tallied at the top). Any Claude
  may flag; a missing header is rewritten by script afterwards, never by
  hand in the audit turn.

## THE SKILLS RULE (standing, Mazhron 2026-09-03)

When a ritual or law is BORN or AMENDED, its skill is added or updated IN
THE SAME BATCH - law text and skill never drift apart. Since kit v1.63 a
kit skill is edited in the kit repo itself (skills/ plus this file) and
goes out with the next release; a project that publishes kit things from
a kit folder of its own refreshes its copy there in the same batch.

## New-project bootstrap (plug and play)

THE MASTER SEQUENCE lives in the kit's front door: "0 - READ ME
FIRST.md" (a kit-only file; a new project's Claude reads it
and installs the whole operating system in order: wiki -> reporting ->
delegation -> skills). Skills go LAST because they call the tools the
earlier steps build; each skill degrades gracefully by pointing at its
METHOD file when a tool is missing. Nothing in the skills is
Everwood-specific except named examples (marked "in Everwood").

## Change log

- 2026-09-03 WS1: shelf founded with /standup, /checkpoint, /ship, /brief;
  THE SKILLS RULE established; kit copies created.
- 2026-09-06 WS1: hooks founded as the involuntary twin; /standup,
  /checkpoint and /ship reworded hook-aware (no manual tick; reset last;
  standup not re-run when the SessionStart hook already injected it).
- 2026-09-10 WS1: /runaway added (kit v1.10) - the fan-out guard's
  limits shown and tuned at the owner's word, stored in a committed
  .claude/fanout_limits.json over the script's defaults.
- 2026-09-10 WS1 (evening): /standup relays THE BUDGET block (kit v1.12)
  - the usage sheet's daily line, each day vs the previous seven.
- 2026-09-10 WS1 (night): /checkpoint gains ADVISED MEANS DO IT (kit
  v1.13) - an advisory from the gauge or the counter is acted on at the
  end of that reply, unprompted; the owner simply /clears.
- 2026-09-10 WS1 (late): /brief gains THE PRESERVATION LINE (kit v1.14) -
  every employee brief carries the law that its work contains no
  deletion code and runs no delete command; an employee that needs a
  deletion stops and reports.
- 2026-09-11 WS1: /preserve added (kit v1.16) - the preservation law's
  conversational front: retire, shelve, or the twice-acknowledged delete
  grant, in that order. Same batch: the hygiene guard hook backs THE
  SKILLS RULE mechanically - editing a SKILL.md returns the kit-refresh
  line (copy + shelf entry + README) at the edit.
- 2026-09-13 (Mazhron's intent + correction ruling): /intent and /correct
  join the shelf - the why of every ruling in the owner's words, the
  correction ritual that records the words and asks for the intent at
  once; the intent log compares Claude's reading with the owner's
  (INTENT_METHOD.md).
- 2026-09-13 (kit v1.19): /flag joins the shelf - the purpose audit's
  ritual (read-only, flag green / yellow / red, explain, file in
  FLAGS.md). Nine skills. Every SKILL.md now carries the format header
  (PURPOSE / INTENT after the title) - the format guard blocks a skill
  edit without it.
- 2026-09-30 WS1 (kit v1.41, the fourth README audit): /ship step 1 gains
  THE SECURITY QUESTION (v1.39's graft line the shelf had missed) and
  /brief step 1 THE EMPLOYEE MODEL RULE (v1.40's guard, now stated where
  the brief is composed). Nine skills, unchanged count.
- 2026-10-31 (kit v1.57): /checkpoint gains step 6, ARM THE KEEP-WARM -
  the ping loop armed at the end of a checkpoint reply that leaves the
  session open (WORKFLOWS "Keep the cache warm across a pause"; the old
  WHEN line, never after a checkpoint, kept on record in the entry).
  Nine skills, unchanged count.
- 2026-11-29 (kit v1.68): /overnight added, the front of the one overnight
  switch (the compaction gate, the floor, the ledger's window line). Ten
  skills.
- 2026-11-30 (kit v1.71): /ckm added, the front of the Claude Knowledge
  Matrix (tools/ckm.py, CKM_METHOD.md): search, file, mark, sync, set up.
  Eleven skills.
- 2026-12-01 (kit v1.73): /vacation added, the front of vacation mode
  (tools/vacation.py): days away, a mailbox issue, a wake every 30
  minutes inside a working window. Twelve skills.
