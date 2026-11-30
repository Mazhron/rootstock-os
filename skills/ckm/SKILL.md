---
name: ckm
description: Search, file, mark or sync the Claude Knowledge Matrix (CKM) - the owner's private knowledge repo that every project and workstation reads and adds to. Use when the user says "ckm", "knowledge matrix", "the matrix", "add this to the matrix", "what do we know about", "mark that entry", "sync the matrix", or when a lesson, workflow, piece of knowledge or owner ruling that holds beyond this one project was just written. Filing and marking need no question; setting it up, its first push and archiving an entry are the owner's.
---

# /ckm - the Claude Knowledge Matrix, read and fed from any project

PURPOSE: Walk the six moves on the Claude Knowledge Matrix with
  tools/ckm.py: say whether it is set up, search it, file an entry, mark
  an entry, sync it between machines, and set it up on a machine.
INTENT: Mazhron 2026-11-29: "Each project will use it's own knowledge and
  md files, but can add to and look at the central intelligence to help
  fix problems, add knowledge, lessons, workflows and more that others can
  use". And on filing without a question: "if the lesson was learned, it
  was learned."

The CKM is tier two of three: the project's own book is read first, the
CKM second, the public kit third. CKM_METHOD.md is the method; this skill
is its conversational front.

0. STATE. `python tools/ckm.py --status`. "not set up" means this
   machine has no CKM: say so in one line and offer step 6. Never set it
   up unasked.
1. SEARCH. `python tools/ckm.py --search "<the task in a few words>"`
   (add `--domains godot,2d` to narrow). Read the hits with
   `--show <id>`: the marks under an entry are part of it, a correction
   above all. An entry that reads REWRITE DUE is handled in step 4
   before it is used.
2. FILE. When something written into this project's book would hold in
   another project, file it in the same turn, without asking:
   write the body to a scratch file, then
   `python tools/ckm.py --add --kind <knowledge|lessons|workflows|rulings>
   --domain <domain> --title "<title>" --keys "<phrase>, <phrase>"
   --tags <a,b> --body-file <file>`.
   - The Keys are the words a later prompt would use, in the owner's
     voice, never the fix's own jargon.
   - `CKM DUPLICATE?` is an order to read the candidates: mark the
     existing entry (+ or `--correction`), file a refinement
     (`--refines <id> --applies-when "<case>"`), or repeat with `--new`
     only when it truly is new. Amend before add.
   - Never a secret, never a machine path, never a thing true of this
     project alone.
   - Relay the tool's `CKM FILED:` line in the reply. That line is the
     whole notice.
3. MARK. An entry that was used gets its mark in the same turn:
   `--mark <id> --plus` when it worked, `--mark <id> --minus --reason
   "<what failed, where>"` when it did not, `--mark <id> --correction
   --reason "<what is wrong or missing>"`, `--mark <id> --link <other>
   --reason "<why they go together>"`. An entry is never edited by hand.
4. REWRITE DUE (three failures). The Claude that meets it does one of
   two things in that session: files the rewrite
   (`--add ... --supersedes <id>`), or, when the entry is simply no
   longer true, asks the owner once and archives it
   (`--mark <id> --archive --reason "..."`). Nothing is deleted either
   way.
5. SYNC. `python tools/ckm.py --sync`. The session loop runs it; run it
   by hand after a batch of entries another machine is waiting for.
   `NO REMOTE` means NOT shared: say exactly that, never "synced".
   `COMMIT FAILED`, `PULL FAILED`, `PUSH FAILED` and `REBASE IN
   PROGRESS` are relayed with git's lines; never reset, abort or force
   to get past one.
6. SET UP (the owner's word only). First machine:
   `python tools/ckm.py --init "<a folder outside every project>"`, then
   a PRIVATE remote and one first push, asked before it is made. Another
   machine: clone the private repo, then the same `--init` on the clone.
   The folder's path is a machine fact: it goes in the pointer file the
   tool writes and nowhere in a project or kit file.

Search keys: ckm, claude knowledge matrix, the matrix, central
  intelligence, knowledge hub, file an entry, mark an entry, rewrite due,
  sync the matrix, cross-project lessons.
See also: CKM_METHOD.md (the method); LESSONS.md (the lesson law);
  SKILLS.md (the shelf); tools/ckm.py.
