# CKM_METHOD.md - the Claude Knowledge Matrix (PORTABLE, part of the future-project kit)

PURPOSE: How the Claude Knowledge Matrix (CKM) works: one private git
  folder outside every project, a clone on each of the owner's machines,
  where every project files what it learned as one small file per entry
  (knowledge, lessons, workflows, rulings; then by domain), marks an entry
  as worked or failed, and searches all of it, so a thing learned in one
  project is found in the next.
INTENT: Mazhron 2026-11-29: "each project has local files with different
  knowledge, lessons, intent, workflows and everything else, but I want to
  create a localized central intelligence for Claude and each user would
  have this option on their own computer. Each project will use it's own
  knowledge and md files, but can add to and look at the central
  intelligence to help fix problems, add knowledge, lessons, workflows and
  more that others can use". On its name: "Claude Knowledge Matrix" (CKM
  for short), because "Hub just makes it seem... Simple. It's not simple,
  it's going to be awesome and full of things and stuff Claude can learn
  from to make Claude better every day we work together."

Since kit v1.71. The tool is `tools/ckm.py` (the kit's
`reference tools/ckm.py`); the conversational front is the /ckm skill.

## The three tiers (where a learned thing lives)

1. THE PROJECT'S OWN BOOK: LESSONS.md, WORKFLOWS.md, INTENT.md and the
   wiki. Read first, always. Nothing here changes.
2. THE CKM: private to one owner, shared by all of that owner's projects
   and machines. Read second. A project adds to it without asking.
3. THE PUBLIC KIT: knowledge/ and the community inbox. Anything leaving
   the owner's machines for the public still needs the owner's yes
   (CONTRIBUTING.md).

The CKM is optional. A machine without one loses nothing: every command
prints one "not set up" line and the hooks stay silent.

See also: LESSONS.md (the lesson law); knowledge/MANIFEST.md (the public
  tier's kinds and domains).

## Where it lives (a machine fact, never a kit fact)

The CKM is its own folder with its own git history, outside every
project. Its path is recorded once per machine in a pointer file in the
user's Claude folder (`.claude/ckm.json` under the home folder), or in
the environment variable `CKM_HOME`. No project file and no kit file
ever carries the path. `python tools/ckm.py --status` says where it is.

See also: WORKSTATION_METHOD.md (machine facts).

## The filing system (kind first, then domain, then one file per entry)

```
knowledge/<domain>/<id>.md     how a thing works, what it costs
lessons/<domain>/<id>.md       the one right way, learned by a failure
workflows/<domain>/<id>.md     the steps of a repeatable task
rulings/<domain>/<id>.md       the owner's rulings that hold in every project
marks/<entry-id>/<mark-id>.md  one mark per file
index/                         generated on each machine, never committed
```

- A DOMAIN is a short lowercase word: godot, cpp, rust, blender,
  graphics, harness (Claude Code and the process around it), general
  (holds everywhere). A domain folder appears with its first entry.
- ONE ENTRY, ONE HOME. An entry that also matters to another domain
  names it on its `Also:` line and is LISTED in that domain's index. It
  is a view, never a copy: there is one file to mark and to correct.
- THE ID is `<workstation>-<date>-<time>-<title words>`. It is the file
  name, it never changes, and every link between entries is by id.
- THE HEADER is plain lines: the title, ID, Kind, Domain, Also, Tags,
  Keys (the phrases a later prompt would use), From (the project and
  workstation that filed it), Links, Refines with Applies when,
  Supersedes. Then a blank line and the body.

See also: WIKI_METHOD.md (headings as search keys, one home per fact).

## Marks (how an entry earns or loses trust)

An entry is never edited. What a later session learns about it is a new
small file beside it:

| Mark | Meaning | Command |
|---|---|---|
| + | it worked here | `--mark <id> --plus` |
| - | it failed here, with the reason | `--mark <id> --minus --reason "..."` |
| correction | it is wrong or incomplete in this way | `--mark <id> --correction --reason "..."` |
| link | it goes with another entry | `--mark <id> --link <other id> --reason "..."` |
| archive | it is retired, with the reason | `--mark <id> --archive --reason "..."` |

- A FIX FOR ONE CASE is a new entry that REFINES the old one
  (`--add ... --refines <id> --applies-when "Blender"`). The old entry
  stays current and its index line points at the refinement.
- A REWRITE is a new entry that SUPERSEDES the old one
  (`--add ... --supersedes <id>`). The old entry stays on disk, leaves
  the search, and its index line points at its successor.
- THE THREE FAILURES RULE (Mazhron 2026-11-29: "After 3 failures, it
  needs to be rewritten, or archived"): at three - marks the index and
  the search print REWRITE DUE. The next Claude that meets the entry
  rewrites it (a superseding entry) or archives it, in that session.
- `--show <id>` prints an entry with every mark under it, so a
  correction is read next to the text it corrects.

See also: LESSONS.md (TRIED / FAILED BECAUSE / DO INSTEAD, the entry
  shape a lesson keeps here too).

## Reading it (three hops at most)

- THE PROMPT HOOK reads it for you: after the project's own lesson
  lines, it prints a `CKM:` line naming the entries whose Keys, title
  or Tags hit the prompt, for the project's domains. Read those entries
  before the first tool call, the same as a LESSONS line.
- BY HAND: `python tools/ckm.py --search "words" [--domains godot,2d]`,
  then `--show <id>`.
- BY BROWSING: `index/INDEX.md` (the door: kinds by domains), then the
  kind and domain index, then the entry. `index/tags.md` cuts across
  kinds; `index/links.md` holds backlinks and dead links.
- THE PROJECT'S DOMAINS are the `ckm:` word of the install stamp in
  CLAUDE.md: `ckm: godot,2d` reads those domains (and `general`,
  always); `ckm: on` or no word reads every domain; `ckm: off` turns
  the hook line off for that project.
- The indexes are GENERATED by `--index` (every add, every mark and
  every sync that succeeds runs it). Never edit a file under `index/`.

See also: HOOKS_METHOD.md (the prompt hook); WORKFLOW_METHOD.md.

## Writing to it (filed without asking)

Mazhron 2026-11-29: "if the lesson was learned, it was learned." So:

- WHEN: whenever something is written into the project's own book that
  would hold in another project (a lesson, a workflow, a piece of engine
  or tool knowledge, a ruling of the owner's that is not about this one
  project), it is filed in the CKM in the same turn. No question is
  asked; the reply carries the tool's one line, `CKM FILED: ...`.
- HOW: `python tools/ckm.py --add --kind lessons --domain godot
  --title "..." --keys "phrase, phrase" --tags a,b --body-file <file>`.
  A long body goes through a file, never a shell line.
- DUPLICATE SEARCH FIRST: the tool searches before it writes. When it
  prints `CKM DUPLICATE?`, read the candidates and take one of the three
  ways it names: mark the existing entry (+ or a correction), file a
  refinement, or repeat the command with `--new` when it truly is new.
  Amend before add.
- WHAT NEVER GOES IN: a secret, a key, a token; a machine's home path
  (the tool refuses one in an entry's title, body, Keys, Tags or Applies
  when line and in a mark's text; write `<home>`); anything that is only
  true of one project (that stays in the project's book).
- THE LEDGER: a successful add, mark or sync run from a project that has
  a docs/history folder appends one line to that project's
  docs/history/ckm_runs.txt.
- A project that USES an entry marks it: + when it worked, - with the
  reason when it did not.

THE GIT TEST (the owner, 2026-11-30): "if it wouldn't go to Git, it doesn't
go to CKM." A reading, not his words: before an entry is filed, ask whether
its text could be committed to a repository; if it names a secret, a
client's data or anything private to one project, it stays in that
project's book, and only the craft that holds in any project is filed.
He gave the why with it, verbatim: "The intent of CKM is to have a place to
strore knowledge, lessons, workflows, gotchas, intent and more. In this way
any project can reference what was learned in other projects and add it to
their own knowledge. As they learn, they can share. Every project should
maintain the wiki method, refencing other parts, indexes, etc so everything
remains efficient."

See also: LESSONS.md "the lesson law"; SECURITY_METHOD.md (secrets).

## Sharing it between machines (why two machines never collide)

The CKM is one private git repository; each machine holds a clone.
`python tools/ckm.py --sync` commits, pulls with a rebase, pushes, and on
a refused push pulls and pushes again. It never forces a push. The
session loop runs it, so a session starts with the other machines'
entries and a checkpoint sends this machine's.

A rebase has nothing to merge, by construction:
1. an entry is one new file whose name carries the workstation and the
   time, so two machines cannot make the same name;
2. a mark, a correction and a link are each a new file, never an edit;
3. the indexes are generated on each machine and are not committed;
4. a lock file keeps two sessions on one machine from writing at once.

What a sync says when it did not share, each with exit code 1 except
the first:
- `CKM SYNC: NO REMOTE`: the entries are committed on this machine only
  and are NOT shared. Give the folder a private remote, then sync.
- `CKM SYNC: COMMIT FAILED`: git refused the commit (a signing prompt,
  an identity that is not set); the entries are on disk, not committed.
- `CKM SYNC: PULL FAILED` and `CKM SYNC: PUSH FAILED`: git's last lines
  follow. The tool stops there: it never resets, aborts or forces. A
  pull that stopped on a conflict leaves git's own rebase open in the
  CKM folder; the next sync prints `CKM SYNC: REBASE IN PROGRESS` and
  touches nothing until it is finished by hand.
- A tracked file edited by hand (README.md, say) is never committed by
  the tool, and git will refuse to pull over it: the README and the
  marker are written once and left alone.

See also: WORKSTATION_METHOD.md; REPORTING_METHOD.md (the session loop).

## Setting it up

- THE FIRST MACHINE: pick a folder outside every project, then
  `python tools/ckm.py --init "<folder>"`. It makes the layout, a git
  repository and the pointer file. Create a PRIVATE remote for it and
  push once; the owner approves that first push.
- ANOTHER MACHINE: clone the private repository to a folder outside
  every project, then run the same `--init "<folder>"`; on a folder that
  already is a CKM it only writes the pointer file.
- EACH PROJECT: nothing to install beyond the kit. Add the `ckm:` word
  to the stamp when the project should read only some domains.
- The CKM is PRIVATE. It is never made public and never copied into a
  project or into the kit; a thing worth publishing goes through
  CONTRIBUTING.md with the owner's yes.

Search keys: CKM, Claude Knowledge Matrix, central intelligence, knowledge
  hub, shared lessons, cross-project knowledge, marks, plus minus, three
  failures, rewrite due, refines, supersedes, ckm sync, ckm init.
See also: SKILLS.md (/ckm); UPGRADES.md v1.71; LESSONS.md;
  knowledge/MANIFEST.md; CONTRIBUTING.md.
