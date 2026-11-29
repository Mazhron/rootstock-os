# Lessons - godot (the one-right-way book, the godot slice)
THE SOURCE: a lesson is written in this file, under its own `## ` heading. This header, the manifest and the pointer index are refreshed by `python "reference tools/split_knowledge.py"`; no entry is ever rewritten.

PURPOSE: The godot slice of the one-right-way book, 6 entries whose Tags
  name creative mode, godot, gotchas, process and 2 more:
  each is THE ONE RIGHT WAY first, then TRIED / FAILED BECAUSE / DO
  INSTEAD, in the words of the session that learned it, so a project in
  this domain reads only what applies to it.
INTENT: Mazhron 2026-10-13 (NS-38 phase 2, the knowledge split): a
  stranger's Claude pulls the domain it answered at STEP 0 and nothing
  else; the manifest is the search key across files, the Tags and Keys
  lines the search keys inside this one. This domain: the Godot engine: GDScript, scenes, resources, the editor, its tests.

Search keys: lessons godot, creative mode, godot, gotchas, process, testing, ui, the one right way, knowledge split.
See also: knowledge/MANIFEST.md (every knowledge file, one row each);
  LESSONS.md (the lesson law, the entry shape, the pointer index);
  WORKFLOW_METHOD.md (the steps; a lesson is the judgment).
## Write an engine resource file (.tres, .tscn) from a script or shell
Tags: lessons, gotchas | A shell write puts a BOM or CRLF in a .tres and Godot's parser fails; write engine resources from Python with utf-8 and newline "\n", never from PowerShell redirection
Keys: tres, tscn, resource file, write species file, species files, data/species, powershell write, redirect, bom, project.godot, comments stripped, editor rewrote, generate tres, new species, python script, from a script

THE ONE RIGHT WAY: edit or write a .tres/.tscn from Python (or the Edit
tool) with encoding utf-8 and newline "\n"; the shell guard refuses a
shell redirect into a .tres for this reason. A hand-written .tscn with a
typed node export needs the node_paths entry in its header or the export
silently stays null. Run `--import` headless after any new asset.

- NUANCE (2026-09-21, project.godot): the Godot editor rewrites
  project.godot whenever it saves settings (Mazhron playing in the
  editor is enough): every `;` comment is stripped, sections are
  reordered, and lines equal to the engine default are dropped
  (renderer/rendering_method went, then came back on restore). A
  comment there is a note that lives until the next editor save. Its
  durable home is the topic file (the FRAME LAW in GODOT_FIELD_NOTES.md,
  testing.md and ui.md; the no-physics law in lag-and-latency.md);
  project.godot carries the values. When the editor has rewritten it: `git show
  <last-good>:project.godot` with the version line carried forward,
  never a hand re-type, and commit it as its own batch so the diff
  shows only the restore. The editor keeps its in-memory copy, so a
  version bump written while it is open shows only after a restart.

See also: docs/index/gotchas.md "Gotcha: writing .tres from PowerShell",
"Gotcha: hand-written .tscn node exports"; .claude/rules/game-code.md.

## Anything that can be pressed should wear the new frames (style every Button, or every control of one type, at once)
Tags: lessons, ui, godot | Fill the PROJECT theme at boot; a root-window theme stops at a CanvasLayer and a per-script override is one place per button forever
Keys: theme, Button, stylebox, every button, all buttons, CanvasLayer, project theme, wood_theme.tres, ThemeDB, install_theme, press feedback, pressed, hover, disabled, rebuild, in place, queue_free, canvas item, badge, footer, changing constantly, flicker

THE ONE RIGHT WAY: project.godot names an empty Theme .tres
(gui/theme/custom = assets/ui/wood_theme.tres, written with the Write
tool, never a shell redirect) and one static installer (WoodBox.
install_theme, from Settings._ready before any scene builds) fills its
Button styleboxes for normal / hover / pressed / hover_pressed / disabled
/ focus. Every Button in the game changes at once, CheckBox and the touch
keys inherit the Button type, and a control's own override (map tiles)
still wins. Press feedback is three tints and a 1 px content-margin sink
on the pressed box, not per-button code. Probe the lookup headless first
(a SceneTree script under --script: add a Button under a CanvasLayer and
compare get_theme_stylebox to the box you set) - it takes ten seconds and
settles the question before any wiring.

- TRIED (2026-09-25, the wood buttons): `get_tree().root.theme = theme`
  on the root Window. FAILED BECAUSE: theme lookup walks parent Controls
  and Windows only - it stops at a CanvasLayer - and the HUD, the badges
  and the footer all live under one, so the probe printed false; and
  ThemeDB has no set_project_theme to fall back on at runtime. DO
  INSTEAD: the empty project-theme .tres named in project.godot, filled at
  boot through ThemeDB.get_project_theme() - the probe printed true under
  the CanvasLayer, true for CheckBox, and the override still won.
- NUANCE: one shared StyleBox instance serves every button, so a Random
  wood must roll PER CONTROL (seed = the canvas item id + a generation
  counter), or hover and press would each re-roll the frame under the
  mouse.
- TRIED (2026-09-25 evening, Mazhron: "they shouldn't be changing
  constantly"): leaving the badge strips and the footer as they were -
  queue_free every Button and make new ones on the half-second poll and
  on every tool switch. FAILED BECAUSE: a re-made Button is a NEW canvas
  item, and the per-control seed IS the canvas item; the roll held per
  control exactly as designed while the controls were replaced under it,
  so the HUD wore new woods twice a second. DO INSTEAD: a HUD control that
  lives the whole run updates its Buttons IN PLACE - one Button per key,
  hidden when not shown, text/tip/icon/visibility refreshed - and only a
  window that opens and closes may rebuild, because that is the moment a
  fresh wood is wanted. WOODTEST's `held` check compares the Buttons'
  instance ids across a refresh. The general form: any "seeded by the
  node" look breaks the moment a refresh path re-creates the node.
- NUANCE (the cut, same day): a hollow frame taken apart by geometry
  measures its border as the MEDIAN opaque run across hollow rows, never
  the max (a bark nub at an inner corner read as a border half the frame
  wide) and never a fixed middle band (the bar's underside is thicker
  than its top); see art-pipeline.md "The wood UI frames".
- TRIED (2026-09-26, the dresser clicks: "the new buttons randomize
  everything every time"): detecting "this window just reopened" as
  frames-since-last-draw inside StyleBox._draw (REROLL_GAP 3): a big gap
  meant hidden, so the next draw re-rolled woods and dealt fresh flair.
  FAILED BECAUSE: retained-mode canvas items only redraw when DIRTIED -
  a visible window sitting STILL also stops drawing, so the first
  dresser click after 3 quiet frames (its own emit_changed!) read as a
  reopen and rolled the player's pick away; picking Birch randomized,
  Randomize flair re-rolled the woods too. DO INSTEAD: wire the real
  signal - WoodBox.wear(host, pad) connects the host Control's
  visibility_changed AND its enclosing CanvasLayer's (the big menus
  toggle the LAYER's visible, which a child Control's signal never
  fires for), and the draw never guesses state. The general form: "time
  since last draw" measures DIRTINESS, not visibility; never infer
  hidden/shown from it in a retained-mode renderer.
- NUANCE (2026-09-26, the offline card): "every window" means every
  PanelContainer in the GAME, not every file in scripts/ui/ - the
  while-you-were-away card is built inline in main.gd and kept its old
  StyleBoxFlat through the whole NS-30 sweep until Mazhron saw it. When
  restyling a control type, `Grep "StyleBoxFlat" scripts/` finds the
  inline stragglers the folder sweep misses; each converted window gets
  a self-test flag that its stylebox IS the new kind (OFFLINETEST's
  `card` check is the pattern).

See also: docs/systems/ui.md "The wood frames" (THE BUTTONS AND THE BAR);
docs/systems/art-pipeline.md "The wood UI frames"; WORKFLOWS.md "Cut and
wire the wood UI frames"; scripts/ui/wood_box.gd (install_theme).

## A test that clicks the screen fails headless and passes in a window (FOOTERTEST through --test, 2026-09-25)
Tags: lessons, testing, godot | A synthesized mouse click has nowhere to land without a window; the runner must know which tests are windowed-only, not the person typing the command
Keys: headless, windowed, --windowed, WINDOWED_ONLY, FOOTERTEST, parse_input_event, mouse click, synthesized click, probe FAIL, run_tests, adhoc, --test, capture, _SHOT

THE ONE RIGHT WAY: a test that drives the game through real input (a
synthesized InputEventMouseButton, a screenshot capture, a tutorial
highlight) is listed in tools/run_tests.py WINDOWED_ONLY, and the runner
drops --headless by itself for any batch that holds one; `--windowed`
forces a window for anything else. testing.md names the test as windowed
next to its command. A FAIL line that came from a headless run of a
windowed test stays in the ledger - the fix line follows it.

- TRIED (2026-09-25, after the footer refactor): `python tools/run_tests.py
  --test FOOTERTEST`, trusting that any test the runner lists can run the
  way the groups run. FAILED BECAUSE: the runner passed --headless as it
  does for every group, testing.md called the test "windowed" in prose
  only, and the click on the Upgrades button landed nowhere: "window
  open=false". Nothing in the footer was wrong. DO INSTEAD: put the
  knowledge in the runner (WINDOWED_ONLY), not in prose - the hook forbids
  setting EVERWOOD_*TEST by hand, so the runner is the only door and must
  know the shape of every test it can open.
- NUANCE: a FAIL right after a code change is not evidence against the
  change until the test has run the way it was designed to run. Read
  the FAIL text for what it actually measured (here: the window state,
  not the button) before touching the code.

See also: docs/systems/testing.md (the probes paragraph); tools/run_tests.py
(WINDOWED_ONLY); LESSONS.md "Read a failing probe or a frame-cost spike".

## A self-test that reads a tool-gated label selects the tool first (the soil brush check, 2026-10-06)
Tags: lessons, testing, creative mode | The first run of the soil brush check in CREATIVETEST failed on brush=false though the feature worked: it read `armed_label()` for the brush name while the controller still had tool 1 in hand, and the label only names the brush under tool 2
Keys: self-test, armed_label, tool-gated, select_tool, creative controller, brush, a FAIL that was the test's own assumption, read-out depends on state

THE ONE RIGHT WAY: before a self-test asserts on a readout, label or
tooltip that depends on which tool, mode or panel is active, put the
controller in that state explicitly (`select_tool(2)` here), the way a
player would be. A readout is a function of the whole hand, not of the one
variable the test just set. The same shape as "Write a self-test for a shop
purchase (a FAIL that was the test's own assumption)": when the feature's
own assertions pass and only the readout fails, suspect the test's state.

- TRIED (2026-10-06): `remember_tier(cell)` then `armed_label().contains("brush")`
  with the default tool still in hand. FAILED BECAUSE: `armed_label()` is
  branched on `tool`, and tool 1 reports the armed seed, never the brush.
  DO INSTEAD: `select_tool(2)` first, assert, then `select_tool(2)` again
  to prove the release.
See also: "Write a self-test for a shop purchase"; docs/systems/creative.md
("The hand: four tools, the palette, the picker").

## The list jumps after a purchase so a second click buys the wrong thing (a rebuilt ScrollContainer has no range until it is laid out, 2026-10-19)
Tags: lessons, ui, godot, gotchas | A list rebuilt after a purchase comes back at the top; setting scroll_vertical right after the rebuild, even call_deferred, clamps to 0 because the new box has no scroll range yet; hold the old spot for a few frames
Keys: list jumps, scroll resets, scroll_vertical, ScrollContainer rebuild, rebuilt list at the top, second click wrong row, keep scroll position, call_deferred set_scroll_vertical, no range until layout, hold scroll frames, ash shop purchase, rebirth shop jump, push rejected commit_refs, retry push once

THE ONE RIGHT WAY: when a purchase or a refresh rebuilds a scrolling list
(a new ScrollContainer under the same parent), read `scroll_vertical`
from the old box first, rebuild, then re-set it on the new box for a few
frames (`for i in 3: await get_tree().process_frame; box.scroll_vertical
= keep`), guarded by `is_instance_valid(box)`; a single set and a single
call_deferred both land before the box has a range and clamp to the top.
The better shape, when the rows allow it, is to update the rows in place
and never rebuild. Prove it with a test step that sets 120, buys, waits
two frames and asserts 120 (MEMTEST "keep place", 0.99.70). A sibling
fact from the same ship: `git push` can fail with "remote: fatal error in
commit_refs", a GitHub-side blip; retry once before reading anything
into it.

- TRIED (2026-10-19, T-1019-FB-1, the builder): `_scroll.scroll_vertical =
  keep` immediately after `_show_category`, then the same through
  `call_deferred("set_scroll_vertical", keep)`. FAILED BECAUSE: a fresh
  ScrollContainer reports no range until its first layout pass, so both
  sets clamped to 0 and the view stayed at the top. DO INSTEAD: the
  three-frame hold above (HOLD_SCROLL_FRAMES in ash_shop.gd), a separate
  function nothing awaits.
- TRIED (2026-10-19, the ship): `git push` after the batch commit.
  FAILED BECAUSE: "remote: fatal error in commit_refs", nothing local.
  DO INSTEAD: push again once; it went through on the retry.
See also: scripts/ui/ash_shop.gd (_buy, _hold_scroll); scripts/world/main.gd
MEMTEST "keep place"; docs/systems/ui.md "The unreachable-Percolation
scroll loop"; WORKFLOWS.md "Triage player feedback".

## "It doesn't work" from a play is reproduced before it is theorised (a scratch probe drives the scene's own doors, 2026-11-02)
Tags: lessons, testing, process, godot | Twenty batches of reading the dig path found nothing; two scratch probes settled in minutes that both doors work on this build, which turned the hunt into three questions for the player
Keys: doesn't work, bug report, reproduce, scratch probe, SceneTree script, -s script, headless vs window, synthesized click, parse_input_event, gui_get_hovered_control, opening_action, queen_dig, other project, grep -n -A, arithmetic syntax error, loop var type

THE ONE RIGHT WAY: when the owner reports a play fault ("when I try to X
it doesn't work"), read the path ONCE to learn its doors, then write a
scratch SceneTree script OUTSIDE the repo (the scratchpad), run the real
scene with `godot --path . -s <abs path>` and drive those doors: first
the direct call (headless is fine), then the player's own input as a
synthesized InputEventMouseButton (a WINDOW, never headless - the click
needs somewhere to land) with `gui_get_hovered_control()` printed at the
click so a swallowing Control names itself. A PASS on this machine moves
the fault to the player's path (the menu, the yard, a stale core on the
other machine, a button that never did that by design) and the reply
becomes numbered questions with recommended answers, not a fix to code
that works. Nothing is written into the other project's repo from this
window while its own Claude is open on it.

- TRIED (2026-11-02, Swarm Wars "when I try to dig a hole as the queen,
  it doesn't work"): read zone_controls, the core's order_move_on,
  queen_dig, dig_step, the shader, the day files and the play logs over
  ~20 tool batches looking for a 0.24.3 regression. FAILED BECAUSE: the
  change was a snap that skips the dig row; every reading said "fine" and
  no reading can see a click. DO INSTEAD: the probe above - the direct
  door carved the cell in 330 frames, the synthesized double right click
  took phase 1 to 2 in a window, the action bar's rows were listed (none
  digs the anthill by design), and the reply was three questions.
- TRIED: `L=$(grep -n pattern file | cut -d: -f1); sed -n "${L},$((L+22))p"`.
  FAILED BECAUSE: the grep matched two lines and the arithmetic got
  "958\n965". DO INSTEAD: `grep -n -A22 "pattern" file` (one command, no
  arithmetic), or `head -1` on the grep when a line number is needed.
- TRIED: `for off in [Vector2(...)]: var p := qp + off` in a -s script.
  FAILED BECAUSE: the loop variable is untyped, so `:=` cannot infer.
  DO INSTEAD: `for off: Vector2 in [...]` and `var p: Vector2 = ...`.
See also: WORKFLOWS.md "Probe the selection and the order in a window"
(the Swarm Wars probe this copies); LESSONS.md "A test that clicks the
screen fails headless and passes in a window"; SUBAGENTS.md (the other
window owns its repo).
