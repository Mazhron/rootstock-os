"""ckm.py - the Claude Knowledge Matrix: one private git folder where every
project on every workstation files knowledge, lessons, workflows and rulings.

PURPOSE: Keep a private, git-shared folder (the CKM) of small text files: an
  entry (kind knowledge, lessons, workflows or rulings, in a domain) is ONE
  new file, a mark (+, -, correction, link, archive) on an entry is ONE new
  file, and both carry the workstation name and a time in their id, so no two
  machines ever write the same file. This script files an entry (after a
  duplicate search), files a mark, rebuilds the generated index/ folder,
  searches the entries from one cached json file, shows an entry with its
  marks, syncs the folder with its git remote (commit, pull with rebase, push;
  never a forced push, never a history rewrite) and reports status. For the
  prompt hook, hook_lines() returns at most three entries that hit a prompt,
  for the domains the `ckm:` word of the project's CLAUDE.md stamp names
  (stamp_domains: off, on, or a comma list). After a successful add, mark or
  sync run from a project that has a docs/history folder it appends one line
  to that project's docs/history/ckm_runs.txt (through _ledger.py when it sits
  beside this file, which also keeps docs/history/ledger_heads.txt). It never
  deletes, moves or rewrites an entry or a mark; only the generated files
  under index/ are ever rewritten. Every command fails soft (one line, exit 0)
  when the CKM is not set up on this machine.
INTENT: Mazhron 2026-11-29: "I want to create a localized central intelligence
  for Claude and each user would have this option on their own computer. Each
  project will use it's own knowledge and md files, but can add to and look at
  the central intelligence"; "the hub should be commited and pulled to and from
  Git, private repo. In this way all workstations can share in this
  centralized knowledge. Each machine will have a copy of it. We'll need a way
  to prevent accidental overwrites or two machines commiting at the same time.
  Your call on how to make this work." On filing without asking: "if the
  lesson was learned, it was learned"; Knowledge A "remains, but with negative
  marks that it failed. After 3 failures, it needs to be rewritten, or
  archived." Owner rulings are the fourth kind: "Yes".

Usage:
  python tools/ckm.py --init <folder> [--ws WS]
  python tools/ckm.py --add --kind K --domain D --title "T" --body "text"
      [--tags a,b] [--keys "phrase one, phrase two"] [--also d1,d2]
      [--links id,id] [--refines ID --applies-when X] [--supersedes ID] [--new]
  python tools/ckm.py --mark ID (--plus | --minus | --correction |
      --link OTHER | --archive) [--reason "text"]
  python tools/ckm.py --index | --search "query" | --show ID | --sync | --status
  python tools/ckm.py --selftest

Search keys: claude knowledge matrix, ckm, central intelligence, shared
  lessons, knowledge hub, marks, rewrite due, duplicate search, two machines.
See also: CKM_METHOD.md (the method); knowledge/MANIFEST.md (the lesson book's
  manifest); LESSONS.md (the lesson index); tools/lesson_log.py.
"""
import argparse
import contextlib
import datetime
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

try:
    import msvcrt
except ImportError:
    msvcrt = None
try:
    import fcntl
except ImportError:
    fcntl = None

HERE = os.path.dirname(os.path.abspath(__file__))
KINDS = ("knowledge", "lessons", "workflows", "rulings")
MARK_TYPES = ("+", "-", "correction", "link", "archive")
MARK_NAMES = {"+": "plus", "-": "minus", "correction": "correction",
              "link": "link", "archive": "archive"}
NEEDS_REASON = ("-", "correction", "link", "archive")
# One title word shared in title, keys and tags scores at most 3+3+2 = 8, so
# a score of 9 needs two shared words; an identical title always trips (see
# duplicate_candidates).
DUP_SCORE = 9
REWRITE_AT = 3
HOOK_SCORE = 6          # the prompt hook names an entry at this score or more
HOOK_LIMIT = 3          # and at most this many entries
STAMP_RE = re.compile(r"Rootstock v\d+\.\d+ installed[^\n]*")
GIT_EXTRA = []          # spliced in after "git" (the selftest passes -c options)
CLOCK = datetime.datetime.now   # the selftest swaps in a fixed clock
READS = [0]             # count of entry or mark files opened (selftest proof)
NOT_SET_UP = "CKM: not set up on this machine (python tools/ckm.py --init <folder>)"
STOP = set("the and for are but not you all can had her was one our out has his "
           "how its who did get may use with that this from have they will your "
           "what when into then than them been were which about".split())
STATE_ORDER = {"OK": 0, "REFINED": 1, "REWRITE DUE": 2, "SUPERSEDED": 3, "ARCHIVED": 4}
_SEP = "/"
HOME_RE = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/\s]+|"
                     + r"(?<![\w.])" + _SEP + "Users" + _SEP + r"[^/\s]+|"
                     + r"(?<![\w.])" + _SEP + "home" + _SEP + r"[^/\s]+")

README_TEXT = """# The Claude Knowledge Matrix (CKM)

This folder is private. It is the shared memory of every project and every
workstation: what Claude learned, filed as one small file each, so the next
project does not learn it again. Keep it in a private git repository.

The four kinds, each under its own folder and a domain folder inside it:
knowledge, lessons, workflows and rulings (the owner's own words).
The domain `general` holds in every project.

Rules of the folder
- An entry or a mark is never edited by hand and never deleted. A correction
  is a new mark, a rewrite is a new entry that supersedes the old one.
- Every id carries the workstation name and a time, so two machines never
  write the same file. Sync with git (commit, pull with rebase, push).
- index/ is generated on each machine and never committed.
- Marks: plus and minus count; three minus marks make an entry REWRITE DUE.

Commands (python tools/ckm.py): --add, --mark, --search, --show, --index,
--sync, --status, --init.

Start reading at index/INDEX.md (run --index once if it is missing).
"""


# ---------------------------------------------------------------- basics
def now():
    """The current time (a fixed clock inside the selftest)."""
    return CLOCK()


def read_text(path):
    """Read one entry or mark file as utf-8 text with newlines normalised."""
    READS[0] += 1
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read().replace("\r\n", "\n")


def write_text(path, text):
    """Write a generated file whole (utf-8, newline LF); index/ files only."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def slugify(text, limit=40):
    """Lowercase, non-alphanumerics to '-', cut to limit, trimmed of '-'."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower())[:limit].strip("-")


def csv(text):
    """Split a comma list into trimmed non-empty items."""
    if isinstance(text, (list, tuple)):
        text = ",".join(text)
    return [p.strip() for p in (text or "").split(",") if p.strip()]


def tokens(text):
    """Lowercase word tokens of 3+ letters, minus a small stop list."""
    return [t for t in re.findall(r"[a-z0-9]+", (text or "").lower())
            if len(t) >= 3 and t not in STOP]


def default_pointer():
    """The per-machine pointer file path."""
    return os.path.join(os.path.expanduser("~"), ".claude", "ckm.json")


def is_ckm(folder):
    """A CKM folder holds the marker ckm.json at its root."""
    return bool(folder) and os.path.isfile(os.path.join(folder, "ckm.json"))


def ckm_root(pointer=None, env=None):
    """The CKM folder: CKM_HOME, else the pointer file's path, else None."""
    env = os.environ if env is None else env
    home = env.get("CKM_HOME")
    if home and is_ckm(home):
        return os.path.abspath(home)
    pointer = pointer or env.get("CKM_POINTER") or default_pointer()
    try:
        with open(pointer, encoding="utf-8") as fh:
            path = json.load(fh).get("path")
    except (OSError, ValueError, AttributeError):
        return None
    return os.path.abspath(path) if path and is_ckm(path) else None


def write_pointer(pointer, root):
    """Write the per-machine pointer file (a machine fact, never committed)."""
    pointer = pointer or default_pointer()
    os.makedirs(os.path.dirname(pointer), exist_ok=True)
    with open(pointer, "w", encoding="utf-8") as fh:
        json.dump({"path": os.path.abspath(root)}, fh)


def clean_ws(text):
    """A workstation name safe for ids: letters, digits and '-' only."""
    return re.sub(r"[^A-Za-z0-9]+", "-", text or "").strip("-")


def resolve_ws(ws=None):
    """--ws, else workstation_survey.ws_name(), else the slugged host name."""
    name = clean_ws(ws)
    if not name:
        try:
            if HERE not in sys.path:
                sys.path.insert(0, HERE)
            import workstation_survey
            name = clean_ws(workstation_survey.ws_name())
        except Exception:
            name = ""
    if not name:
        import socket
        name = clean_ws(socket.gethostname()).upper() or "WS"
    return name


def resolve_project(project=None, cwd=None):
    """--project, else the git top level's base name, else the cwd's."""
    if project:
        return project
    cwd = cwd or os.getcwd()
    try:
        r = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd,
                           capture_output=True, text=True, timeout=15)
        if r.returncode == 0 and r.stdout.strip():
            return os.path.basename(r.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    return os.path.basename(os.path.abspath(cwd)) or "project"


def stamp(dt=None):
    """The id time part: YYYYMMDD-HHMMSS."""
    return (dt or now()).strftime("%Y%m%d-%H%M%S")


def byline(project, ws):
    """The 'project (WS, date time)' text of From: and By: lines."""
    return "%s (%s, %s)" % (project, ws, now().strftime("%Y-%m-%d %H:%M"))


def home_path_hit(*texts):
    """The first text that carries a machine home path, else None."""
    for t in texts:
        m = HOME_RE.search(t or "")
        if m:
            return m.group(0)
    return None


# ------------------------------------------------------------------ lock
def _try_lock(fh):
    if msvcrt is not None:
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    elif fcntl is not None:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    else:
        raise OSError("no lock available")


def _unlock(fh):
    try:
        if msvcrt is not None:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        elif fcntl is not None:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


@contextlib.contextmanager
def lock(root, timeout=30.0):
    """Hold the OS lock on <root>/.ckm.lock; busy after timeout seconds."""
    fh = open(os.path.join(root, ".ckm.lock"), "a+b")
    got = False
    deadline = time.time() + timeout
    try:
        while True:
            try:
                _try_lock(fh)
                got = True
                break
            except OSError:
                if time.time() >= deadline:
                    break
                time.sleep(0.2)
        if not got:
            print("CKM: busy (another session holds the lock)")
            raise SystemExit(1)
        yield
    finally:
        if got:
            _unlock(fh)
        fh.close()


# ------------------------------------------------------------------- git
def git_available():
    """True when a git executable is on the path."""
    return shutil.which("git") is not None


def git(root, *args):
    """Run git -C root args; return (returncode, output). 127 = no git."""
    cmd = ["git"] + list(GIT_EXTRA) + ["-C", root] + list(args)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120,
                           encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, "git not found or failed: %s" % exc
    out = r.stdout.strip() if r.returncode == 0 else (r.stdout + r.stderr).strip()
    return r.returncode, out


def own_repo(root):
    """True when root is itself the top level of a git repository."""
    rc, out = git(root, "rev-parse", "--show-toplevel")
    if rc != 0 or not out:
        return False
    norm = lambda p: os.path.normcase(os.path.realpath(p))
    return norm(out) == norm(root)


def commit_paths(root, relpaths, message):
    """git add and commit exactly these paths; '' when done, else a note."""
    if not git_available():
        return " (not committed: git not found)"
    if not own_repo(root):
        return " (not committed: not a git repository)"
    rc, out = git(root, "add", "--", *relpaths)
    if rc == 0:
        rc, out = git(root, "commit", "-q", "-m", message, "--", *relpaths)
    return "" if rc == 0 else " (not committed: %s)" % tail(out, 1)


def tail(text, n=5):
    """The last n lines of git's output."""
    return "\n".join(text.splitlines()[-n:])


def has_upstream(root):
    """True when the current branch tracks a remote branch."""
    return git(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")[0] == 0


def count(root, *args):
    """rev-list --count of args as an int (0 on any failure)."""
    rc, out = git(root, "rev-list", "--count", *args)
    return int(out) if rc == 0 and out.isdigit() else 0


# ------------------------------------------------------- reading the files
def parse_doc(text):
    """Split a file into (title, header dict with lowercase keys, body)."""
    lines = text.split("\n")
    title, head, i = "", {}, 0
    while i < len(lines) and lines[i].strip():
        line = lines[i]
        if line.startswith("# ") and not title:
            title = line[2:].strip()
        elif ": " in line or line.endswith(":"):
            k, _, v = line.partition(":")
            head[k.strip().lower()] = v.strip()
        i += 1
    return title, head, "\n".join(lines[i + 1:]).strip()


def mark_when(mark_id):
    """Sort key of a mark id: its date, time and the id itself."""
    m = re.search(r"(\d{8})-(\d{6})", mark_id)
    return (m.group(1), m.group(2), mark_id) if m else ("", "", mark_id)


def scan(root):
    """Read every entry and mark file: (records by id, list of marks)."""
    recs, marks = {}, []
    for kind in KINDS:
        kdir = os.path.join(root, kind)
        if not os.path.isdir(kdir):
            continue
        for dom in sorted(os.listdir(kdir)):
            ddir = os.path.join(kdir, dom)
            if not os.path.isdir(ddir):
                continue
            for fn in sorted(os.listdir(ddir)):
                if not fn.endswith(".md"):
                    continue
                title, h, body = parse_doc(read_text(os.path.join(ddir, fn)))
                eid = h.get("id") or fn[:-3]
                recs[eid] = {
                    "id": eid, "kind": kind, "domain": dom,
                    "also": [d.lower() for d in csv(h.get("also"))],
                    "title": title or eid, "tags": csv(h.get("tags")),
                    "keys": [k.lower() for k in csv(h.get("keys"))],
                    "from": h.get("from", ""), "links": csv(h.get("links")),
                    "refines": h.get("refines", ""),
                    "applies_when": h.get("applies when", ""),
                    "supersedes": h.get("supersedes", ""),
                    "path": "%s/%s/%s" % (kind, dom, fn), "body": body}
    mroot = os.path.join(root, "marks")
    if os.path.isdir(mroot):
        for eid in sorted(os.listdir(mroot)):
            mdir = os.path.join(mroot, eid)
            if not os.path.isdir(mdir):
                continue
            for fn in sorted(os.listdir(mdir)):
                if not fn.endswith(".md"):
                    continue
                _t, h, body = parse_doc(read_text(os.path.join(mdir, fn)))
                marks.append({"id": fn[:-3], "type": h.get("mark", ""),
                              "entry": h.get("entry") or eid, "by": h.get("by", ""),
                              "link": h.get("link", ""), "text": body})
    marks.sort(key=lambda m: mark_when(m["id"]))
    return recs, marks


def compute(recs, marks):
    """Fill each record's marks, state and links; return the dead links."""
    for r in recs.values():
        r.update(plus=0, minus=0, archived=False, corrections=[],
                 superseded_by=[], refined_by=[], link_out=list(r["links"]),
                 backlinks=[])
    dead = []
    for m in marks:
        r = recs.get(m["entry"])
        if r is None:
            continue
        if m["type"] == "+":
            r["plus"] += 1
        elif m["type"] == "-":
            r["minus"] += 1
        elif m["type"] == "archive":
            r["archived"] = True
        elif m["type"] == "correction":
            r["corrections"].append({"id": m["id"], "by": m["by"], "text": m["text"]})
        elif m["type"] == "link" and m["link"]:
            r["link_out"].append(m["link"])
            if m["link"] not in recs:
                dead.append((m["entry"], m["link"], "link mark " + m["id"]))
    for r in recs.values():
        for field, bucket in (("supersedes", "superseded_by"), ("refines", "refined_by")):
            if r[field] in recs:
                recs[r[field]][bucket].append(r["id"])
        for t in r["links"]:
            if t not in recs:
                dead.append((r["id"], t, "Links"))
        for field, label in (("refines", "Refines"), ("supersedes", "Supersedes")):
            if r[field] and r[field] not in recs:
                dead.append((r["id"], r[field], label))
        seen = []
        for t in r["link_out"]:
            if t not in seen:
                seen.append(t)
        r["link_out"] = seen
    for r in recs.values():
        for t in r["link_out"]:
            if t in recs and r["id"] not in recs[t]["backlinks"]:
                recs[t]["backlinks"].append(r["id"])
    for r in recs.values():
        for key in ("superseded_by", "refined_by", "backlinks"):
            r[key].sort()
        if r["archived"]:
            r["state_kind"], r["state"] = "ARCHIVED", "ARCHIVED"
        elif r["superseded_by"]:
            r["state_kind"] = "SUPERSEDED"
            r["state"] = "SUPERSEDED BY " + ", ".join(r["superseded_by"])
        elif r["minus"] >= REWRITE_AT:
            r["state_kind"], r["state"] = "REWRITE DUE", "REWRITE DUE"
        elif r["refined_by"]:
            r["state_kind"] = "REFINED"
            aw = recs[r["refined_by"][0]]["applies_when"]
            r["state"] = "REFINED BY " + ", ".join(r["refined_by"]) + (
                " (applies when: %s)" % aw if aw else "")
        else:
            r["state_kind"], r["state"] = "OK", "OK"
    return dead


def load(root):
    """scan + compute in one call: (records, marks, dead links)."""
    recs, marks = scan(root)
    return recs, marks, compute(recs, marks)


# ------------------------------------------------------------- the index
def entry_line(r, depth, home=None):
    """One index line for an entry; depth '../' steps up to the root."""
    extra = " (home: %s)" % home if home else ""
    return "- [%s](%s%s)%s | %s | tags: %s | +%d -%d | %s" % (
        r["title"], depth, r["path"], extra, r["id"], ", ".join(r["tags"]),
        r["plus"], r["minus"], r["state"])


def build_index(root):
    """Rebuild everything under index/ from the files; return the counts."""
    recs, marks, dead = load(root)
    idx = os.path.join(root, "index")
    lists = {}
    for r in recs.values():
        for dom in [r["domain"]] + [d for d in r["also"] if d != r["domain"]]:
            lists.setdefault((r["kind"], dom), []).append((r, dom != r["domain"]))
    for (kind, dom), items in lists.items():
        items.sort(key=lambda it: (STATE_ORDER[it[0]["state_kind"]], it[0]["title"].lower()))
        body = ["# %s / %s (GENERATED, never edit, never commit)" % (kind, dom), ""]
        body += [entry_line(r, "../../", r["domain"] if view else None) for r, view in items]
        write_text(os.path.join(idx, kind, dom + ".md"), "\n".join(body) + "\n")
    due = sum(1 for r in recs.values() if r["state_kind"] == "REWRITE DUE")
    arch = sum(1 for r in recs.values() if r["state_kind"] == "ARCHIVED")
    doms = sorted({d for (_k, d) in lists})
    door = ["GENERATED, never edit, never commit. Rebuilt by: python tools/ckm.py --index",
            "", "# CKM index", ""]
    if doms:
        door.append("| kind | " + " | ".join(doms) + " |")
        door.append("|---|" + "---|" * len(doms))
        for kind in KINDS:
            cells = []
            for d in doms:
                n = len(lists.get((kind, d), []))
                cells.append("[%d](%s/%s.md)" % (n, kind, d) if n else "0")
            door.append("| %s | %s |" % (kind, " | ".join(cells)))
    else:
        door.append("(no entries yet)")
    door += ["", "REWRITE DUE %d" % due, "ARCHIVED %d" % arch, "DEAD LINKS %d" % len(dead), ""]
    write_text(os.path.join(idx, "INDEX.md"), "\n".join(door))
    tagmap = {}
    for r in recs.values():
        for t in r["tags"]:
            tagmap.setdefault(t.lower(), []).append(r)
    out = ["# Tags (GENERATED, never edit, never commit)", ""]
    for t in sorted(tagmap):
        out.append("## " + t)
        for r in sorted(tagmap[t], key=lambda x: x["title"].lower()):
            out.append("- [%s](../%s) | %s | %s/%s" % (r["title"], r["path"], r["id"],
                                                      r["kind"], r["domain"]))
        out.append("")
    write_text(os.path.join(idx, "tags.md"), "\n".join(out) + "\n")
    out = ["# Links (GENERATED, never edit, never commit)", ""]
    for r in sorted(recs.values(), key=lambda x: x["id"]):
        if not (r["link_out"] or r["backlinks"] or r["refined_by"] or r["corrections"]):
            continue
        out += ["## %s (%s)" % (r["title"], r["id"]),
                "- links to: " + (", ".join(r["link_out"]) or "none"),
                "- linked from: " + (", ".join(r["backlinks"]) or "none"),
                "- refined by: " + (", ".join(r["refined_by"]) or "none"),
                "- corrections: %d" % len(r["corrections"]), ""]
    out.append("## DEAD LINKS")
    out += ["- %s -> %s (%s)" % d for d in dead] or ["none"]
    write_text(os.path.join(idx, "links.md"), "\n".join(out) + "\n")
    keep = ("id", "kind", "domain", "also", "title", "tags", "keys", "from", "path",
            "plus", "minus", "state", "state_kind", "superseded_by", "refined_by",
            "applies_when", "corrections")
    cache = [{k: r[k] for k in keep} for r in sorted(recs.values(), key=lambda x: x["id"])]
    write_text(os.path.join(idx, "entries.json"), json.dumps(cache, indent=1))
    return {"entries": len(recs), "marks": len(marks), "due": due, "dead": len(dead)}


def index_text(c):
    """The one-line report of build_index."""
    return "CKM INDEX: %d entries, %d marks, REWRITE DUE %d, DEAD LINKS %d" % (
        c["entries"], c["marks"], c["due"], c["dead"])


# ------------------------------------------------------------ the search
def score_entry(query, q_tokens, r):
    """Score one record against a query (see the spec's scoring rule)."""
    key_tokens = {t for k in r["keys"] for t in tokens(k)}
    title_tokens, tag_tokens = set(tokens(r["title"])), {t for g in r["tags"] for t in tokens(g)}
    s = 0
    for t in q_tokens:
        s += 3 * (t in key_tokens) + 3 * (t in title_tokens) + 2 * (t in tag_tokens)
    ql = query.lower()
    s += 5 * sum(1 for k in r["keys"] if k and k.lower() in ql)
    return s


def search(query, domains=None, kinds=None, limit=5, include_all=False, root=None):
    """Scored entry dicts from index/entries.json (rebuilt when missing)."""
    root = root or ckm_root()
    if not root:
        return []
    cache = os.path.join(root, "index", "entries.json")
    if not os.path.isfile(cache):
        build_index(root)
    with open(cache, encoding="utf-8") as fh:
        recs = json.load(fh)
    q_tokens = sorted(set(tokens(query)))
    doms = {d.lower() for d in (domains or [])}
    hits = []
    for r in recs:
        if kinds and r["kind"] not in kinds:
            continue
        homes = {r["domain"]} | set(r["also"])
        if doms and not (homes & (doms | {"general"})):
            continue
        if not include_all and r["state_kind"] in ("ARCHIVED", "SUPERSEDED"):
            continue
        s = score_entry(query, q_tokens, r)
        if s > 0:
            hits.append(dict(r, score=s))
    hits.sort(key=lambda r: (-r["score"], r["title"].lower()))
    return hits[:limit]


def search_text(hits, query):
    """Printable search result lines."""
    if not hits:
        return 'CKM SEARCH: nothing for "%s"' % query
    return "\n".join("%d | %s | %s/%s | %s | +%d -%d | %s | %s" % (
        h["score"], h["id"], h["kind"], h["domain"], h["title"], h["plus"],
        h["minus"], h["state"], h["path"]) for h in hits)


def stamp_domains(claude_md=None, env=None):
    """The project's `ckm:` stamp word as (on, domains): (False, []) for off,
    (True, []) for every domain (the word on, or no word), else the list."""
    env = os.environ if env is None else env
    path = claude_md or os.path.join(env.get("CLAUDE_PROJECT_DIR") or os.getcwd(), "CLAUDE.md")
    try:
        with open(path, encoding="utf-8") as fh:
            m = STAMP_RE.search(fh.read())
    except OSError:
        m = None
    w = re.search(r"\|\s*ckm:\s*([A-Za-z0-9,_-]+)", m.group(0)) if m else None
    word = w.group(1).lower() if w else "on"
    if word == "off":
        return False, []
    return True, ([] if word == "on" else [d for d in word.split(",") if d])


def hook_lines(prompt, root=None, claude_md=None, env=None, limit=HOOK_LIMIT):
    """The prompt hook's CKM block: [] or a headline and one line per entry.
    An entry is named only when it scores HOOK_SCORE or more AND either one of
    its Keys phrases is in the prompt or two of the prompt's words hit it."""
    root = root or ckm_root(env=env)
    if not root or not (prompt or "").strip():
        return []
    on, doms = stamp_domains(claude_md, env)
    if not on:
        return []
    query = prompt[:2000]
    q_tokens, ql = set(tokens(query)), query.lower()
    keep = []
    for h in search(query, doms or None, None, 25, False, root):
        words = {t for part in [h["title"]] + h["keys"] + h["tags"] for t in tokens(part)}
        phrase = any(k and k.lower() in ql for k in h["keys"])
        if h["score"] >= HOOK_SCORE and (phrase or len(q_tokens & words) >= 2):
            keep.append(h)
    keep = keep[:limit]
    if not keep:
        return []
    out = ["CKM: %d matching entr%s in the Claude Knowledge Matrix - read after the "
           "project's own lessons and before the first tool call (python tools/ckm.py "
           "--show <id>), then mark what you used + or -:"
           % (len(keep), "y" if len(keep) == 1 else "ies")]
    out += ['  %s/%s "%s" +%d -%d %s - %s' % (h["kind"], h["domain"], h["title"], h["plus"],
                                              h["minus"], h["state"], h["id"]) for h in keep]
    return out


def duplicate_candidates(recs, kind, title, keys):
    """Records of the same kind that look like this new entry, best first."""
    query = " ".join([title] + list(keys))
    q_tokens = sorted(set(tokens(query)))
    found = []
    for r in recs.values():
        if r["kind"] != kind:
            continue
        s = score_entry(query, q_tokens, r)
        if r["title"].strip().lower() == title.strip().lower():
            s = max(s, DUP_SCORE)
        if s >= DUP_SCORE:
            found.append((s, r))
    found.sort(key=lambda p: (-p[0], p[1]["id"]))
    return found[:3]


# --------------------------------------------------------------- writing
def create_unique(directory, base, render):
    """Create <base>.md (or -2, -3 ...) exclusively; never overwrite."""
    os.makedirs(directory, exist_ok=True)
    n = 1
    while True:
        eid = base if n == 1 else "%s-%d" % (base, n)
        path = os.path.join(directory, eid + ".md")
        try:
            with open(path, "x", encoding="utf-8", newline="\n") as fh:
                fh.write(render(eid))
            return eid, path
        except FileExistsError:
            n += 1


def add_entry(root, kind, domain, title, body, tags=(), keys=(), also=(), links=(),
              refines="", applies_when="", supersedes="", new=False, ws=None,
              project=None):
    """File one entry; return (exit code, text, new id)."""
    ws, project = resolve_ws(ws), resolve_project(project)
    kind, domain = (kind or "").lower(), (domain or "").lower()
    title = " ".join((title or "").split())
    body = (body or "").strip()
    tags, keys, links = csv(tags), csv(keys), csv(links)
    also = [d.lower() for d in csv(also)]
    slug_ok = re.compile(r"^[a-z0-9][a-z0-9-]*$")
    if kind not in KINDS:
        return 1, "CKM: kind must be one of " + ", ".join(KINDS), ""
    for d in [domain] + also:
        if not slug_ok.match(d):
            return 1, "CKM: domain '%s' must match [a-z0-9][a-z0-9-]*" % d, ""
    if not title or not body:
        return 1, "CKM: an entry needs a title and a body with text", ""
    hit = home_path_hit(title, body, ", ".join(keys), ", ".join(tags), applies_when)
    if hit:
        return 1, "CKM: refused, the text holds a machine path ('%s'); write <home> instead" % hit, ""
    with lock(root):
        recs, _marks, _dead = load(root)
        for ident in links + [i for i in (refines, supersedes) if i]:
            if ident not in recs:
                return 1, "CKM: no entry with id '%s'" % ident, ""
        if not (new or refines or supersedes):
            cands = duplicate_candidates(recs, kind, title, keys)
            if cands:
                lines = ["CKM DUPLICATE? nothing written; these look like it:"]
                lines += ["  %d | %s | %s | %s" % (s, r["id"], r["title"], r["path"])
                          for s, r in cands]
                lines.append("Ways on: --mark <id> --plus|--correction (it is the same), "
                             "--refines <id> (it adds a case), or --new (it truly is new).")
                return 2, "\n".join(lines), ""
        head = {"ws": ws, "base": "%s-%s-%s" % (ws, stamp(), slugify(title) or "entry")}

        def render(eid):
            rows = ["# " + title, "ID: " + eid, "Kind: " + kind, "Domain: " + domain]
            for name, val in (("Also", ", ".join(also)), ("Tags", ", ".join(tags)),
                              ("Keys", ", ".join(keys))):
                if val:
                    rows.append("%s: %s" % (name, val))
            rows.append("From: " + byline(project, ws))
            for name, val in (("Links", ", ".join(links)), ("Refines", refines),
                              ("Applies when", applies_when), ("Supersedes", supersedes)):
                if val:
                    rows.append("%s: %s" % (name, val))
            return "\n".join(rows) + "\n\n" + body + "\n"

        eid, path = create_unique(os.path.join(root, kind, domain), head["base"], render)
        rel = "%s/%s/%s.md" % (kind, domain, eid)
        note = commit_paths(root, [rel], "CKM: add %s/%s %s" % (kind, domain, eid))
        build_index(root)
    return 0, "CKM FILED: %s (%s/%s) %s%s" % (eid, kind, domain, title, note), eid


def find_entry(root, eid):
    """Relative path of the entry file with this id, or None."""
    for kind in KINDS:
        kdir = os.path.join(root, kind)
        if os.path.isdir(kdir):
            for dom in os.listdir(kdir):
                if os.path.isfile(os.path.join(kdir, dom, eid + ".md")):
                    return "%s/%s/%s.md" % (kind, dom, eid)
    return None


def mark_entry(root, eid, mtype, reason="", other="", ws=None, project=None):
    """File one mark on an entry; return (exit code, text)."""
    ws, project = resolve_ws(ws), resolve_project(project)
    reason = (reason or "").strip()
    if mtype not in MARK_TYPES:
        return 1, "CKM: mark type must be one of " + " ".join(MARK_TYPES)
    if mtype in NEEDS_REASON and not reason:
        return 1, "CKM: a '%s' mark needs a reason (--reason)" % mtype
    if mtype == "link" and not other:
        return 1, "CKM: a link mark needs the other entry id (--link OTHER)"
    hit = home_path_hit(reason)
    if hit:
        return 1, "CKM: refused, the text holds a machine path ('%s'); write <home> instead" % hit
    with lock(root):
        recs, _m, _d = load(root)
        if eid not in recs:
            return 1, "CKM: no entry with id '%s'" % eid
        if mtype == "link" and other not in recs:
            return 1, "CKM: no entry with id '%s'" % other
        was_due = recs[eid]["state_kind"] == "REWRITE DUE"
        base = "%s-%s-%s" % (ws, stamp(), MARK_NAMES[mtype])

        def render(_mid):
            rows = ["MARK: " + mtype, "Entry: " + eid, "By: " + byline(project, ws)]
            if mtype == "link":
                rows.append("Link: " + other)
            return "\n".join(rows) + "\n\n" + reason + ("\n" if reason else "")

        mid, _p = create_unique(os.path.join(root, "marks", eid), base, render)
        note = commit_paths(root, ["marks/%s/%s.md" % (eid, mid)],
                            "CKM: mark %s %s" % (MARK_NAMES[mtype], eid))
        build_index(root)
        recs2, _m2, _d2 = load(root)
    r = recs2[eid]
    text = "CKM MARKED: %s %s (now +%d -%d, %s)%s" % (
        MARK_NAMES[mtype], eid, r["plus"], r["minus"], r["state"], note)
    if r["state_kind"] == "REWRITE DUE" and not was_due:
        text += ("\nCKM REWRITE DUE: the next Claude that meets it rewrites it "
                 "(--add ... --supersedes %s) or archives it (--mark %s --archive)." % (eid, eid))
    return 0, text


def show(root, eid):
    """The entry file, its marks in time order, and its state line."""
    recs, marks, _dead = load(root)
    r = recs.get(eid)
    if r is None:
        return 1, "CKM: no entry with id '%s'" % eid
    out = [read_text(os.path.join(root, r["path"])).rstrip("\n"), "", "MARKS"]
    mine = [m for m in marks if m["entry"] == eid]
    for m in mine:
        extra = " -> " + m["link"] if m["link"] else ""
        out.append("- %s%s | %s | %s" % (m["type"], extra, m["by"], m["text"] or "(no text)"))
    if not mine:
        out.append("(none)")
    out += ["", "STATE: +%d -%d, %s" % (r["plus"], r["minus"], r["state"])]
    return 0, "\n".join(out)


# ------------------------------------------------------------- init, sync
def init_ckm(path, ws=None, pointer=None):
    """Create, join or refuse a CKM folder; return (exit code, text)."""
    ws, root = resolve_ws(ws), os.path.abspath(path)
    if is_ckm(root):
        write_pointer(pointer, root)
        return 0, "CKM INIT: joined %s as %s (pointer written)" % (root, ws)
    if os.path.exists(root) and (not os.path.isdir(root) or os.listdir(root)):
        return 1, "CKM INIT: refused, %s is not empty and is not a CKM; nothing changed" % root
    os.makedirs(root, exist_ok=True)
    write_text(os.path.join(root, "ckm.json"), json.dumps(
        {"format": 1, "created": now().strftime("%Y-%m-%d"), "by": ws}) + "\n")
    write_text(os.path.join(root, "README.md"), README_TEXT)
    write_text(os.path.join(root, ".gitignore"), "index/\n.ckm.lock\n")
    note = ""
    if not git_available():
        note = " (git not found: folder made without a repository)"
    else:
        if not own_repo(root):
            git(root, "init", "-q")
        git(root, "add", "ckm.json", "README.md", ".gitignore")
        rc, out = git(root, "commit", "-q", "-m", "CKM: founded on " + ws)
        if rc != 0:
            note = " (first commit failed: %s)" % tail(out, 1)
    write_pointer(pointer, root)
    return 0, "CKM INIT: founded %s on %s%s" % (root, ws, note)


def sync(root, ws=None, quiet=False):
    """Commit entries and marks, pull with rebase, push; (exit code, text)."""
    ws = resolve_ws(ws)
    if not git_available() or not own_repo(root):
        return 0, "CKM SYNC: nothing to sync (not committed: git not found or no repository)"
    if any(os.path.isdir(os.path.join(root, ".git", d)) for d in ("rebase-merge", "rebase-apply")):
        return 1, ("CKM SYNC: REBASE IN PROGRESS - an earlier pull stopped half way; finish it by "
                   "hand in the CKM folder (git status says how). Nothing was changed.")
    with lock(root):
        dirs = [d for d in KINDS + ("marks",) if os.path.isdir(os.path.join(root, d))]
        if dirs:
            git(root, "add", *dirs)
        # Staged or not is asked of git itself (exit 1 = something is staged): the
        # porcelain text loses its leading space in git(), so it cannot be parsed.
        if git(root, "diff", "--cached", "--quiet")[0] == 1:
            rc, out = git(root, "commit", "-q", "-m", "CKM: sync from " + ws)
            if rc != 0:
                # A commit that failed (a signing prompt, a hook) is never an ok sync.
                return 1, "CKM SYNC: COMMIT FAILED - entries are NOT committed and NOT shared\n" + tail(out)
        rc, out = git(root, "remote")
        names = out.split()
        if not names:
            build_index(root)
            return 0, "CKM SYNC: NO REMOTE - committed on this machine only, NOT shared"
        remote = "origin" if "origin" in names else names[0]
        branch = git(root, "rev-parse", "--abbrev-ref", "HEAD")[1]
        old = git(root, "rev-parse", "HEAD")[1]
        pulled = pushed = 0
        if has_upstream(root):
            rc, out = git(root, "pull", "--rebase")
            if rc != 0:
                return 1, "CKM SYNC: PULL FAILED\n" + tail(out)
            pulled = count(root, old + "..@{u}")
        for _attempt in range(3):
            up = has_upstream(root)
            ahead = count(root, "@{u}..HEAD") if up else count(root, "HEAD")
            rc, out = git(root, *(["push"] if up else ["push", "-u", remote, branch]))
            if rc == 0:
                pushed = ahead
                break
            args = ["pull", "--rebase"] + ([] if up else [remote, branch])
            rc2, out2 = git(root, *args)
            if rc2 != 0:
                return 1, "CKM SYNC: PULL FAILED\n" + tail(out2)
        else:
            return 1, "CKM SYNC: PUSH FAILED\n" + tail(out)
        build_index(root)
        sha = git(root, "rev-parse", "--short", "HEAD")[1]
    text = "CKM SYNC: ok (pulled %d, pushed %d) HEAD %s" % (pulled, pushed, sha)
    return 0, "" if quiet else text


def status(root):
    """The one-line status of the CKM."""
    recs, marks, _dead = load(root)
    per = {k: sum(1 for r in recs.values() if r["kind"] == k) for k in KINDS}
    due = sum(1 for r in recs.values() if r["state_kind"] == "REWRITE DUE")
    unsynced, remote = 0, "no"
    if git_available() and own_repo(root):
        dirs = [d for d in KINDS + ("marks",) if os.path.isdir(os.path.join(root, d))]
        if dirs:
            unsynced += len(git(root, "status", "--porcelain", "-uall", "--", *dirs)[1].splitlines())
        up = has_upstream(root)
        unsynced += count(root, "@{u}..HEAD") if up else count(root, "HEAD")
        remote = "yes" if git(root, "remote")[1].strip() else "no"
    return ("CKM: %s | entries %d (knowledge %d, lessons %d, workflows %d, rulings %d) | "
            "marks %d | REWRITE DUE %d | unsynced %d | remote %s" % (
                root, len(recs), per["knowledge"], per["lessons"], per["workflows"],
                per["rulings"], len(marks), due, unsynced, remote))


def ledger_line(action, what, ws, project, cwd=None):
    """Append one run line to <cwd>/docs/history/ckm_runs.txt when it exists."""
    cwd = cwd or os.getcwd()
    hist = os.path.join(cwd, "docs", "history")
    if not os.path.isdir(hist):
        return False
    path = os.path.join(hist, "ckm_runs.txt")
    line = "%s | %s | %s | %s | %s" % (now().strftime("%Y-%m-%d %H:%M"), ws, action, what, project)
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import _ledger
    except ImportError:
        _ledger = None
    if _ledger is None:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        return True
    return _ledger.append_unless_identical(
        path, line, payload_from_col=2, state_path=os.path.join(hist, "ledger_heads.txt"),
        head_provider=lambda: _ledger._git_state(cwd))


# ------------------------------------------------------------------- CLI
def build_parser():
    """The argparse parser (flags, like the kit's other tools)."""
    ap = argparse.ArgumentParser(description="Claude Knowledge Matrix tool", allow_abbrev=False)
    for flag in ("add", "index", "sync", "status", "selftest", "new", "all", "quiet",
                 "plus", "minus", "correction", "archive"):
        ap.add_argument("--" + flag, action="store_true")
    for flag in ("init", "mark", "search", "show", "link", "kind", "domain", "title", "body",
                 "body-file", "tags", "keys", "also", "links", "refines", "applies-when",
                 "supersedes", "reason", "reason-file", "domains", "kinds", "ws", "project"):
        ap.add_argument("--" + flag, default=None)
    ap.add_argument("--limit", type=int, default=5)
    return ap


def read_arg(value, file_path):
    """A text argument from --x or --x-file."""
    if file_path:
        with open(file_path, encoding="utf-8") as fh:
            return fh.read()
    return value or ""


def main(argv=None, env=None, ledger=True):
    """Run one command; return the exit code."""
    try:
        sys.stdout.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass
    env = os.environ if env is None else env
    a = build_parser().parse_args(argv)
    if a.selftest:
        return selftest()
    if a.init is not None:
        rc, text = init_ckm(a.init, a.ws, env.get("CKM_POINTER") or None)
        print(text)
        return rc
    root = ckm_root(env=env)
    if not root:
        print(NOT_SET_UP)
        return 0
    ws, project = resolve_ws(a.ws), resolve_project(a.project)
    rc, text, what, action = 0, "", "", ""
    if a.add:
        rc, text, what = add_entry(
            root, a.kind, a.domain, a.title, read_arg(a.body, a.body_file), a.tags, a.keys,
            a.also, a.links, a.refines or "", a.applies_when or "", a.supersedes or "",
            a.new, ws, project)
        action = "add"
    elif a.mark:
        kinds = [t for t, on in (("+", a.plus), ("-", a.minus), ("correction", a.correction),
                                 ("link", a.link is not None), ("archive", a.archive)) if on]
        if len(kinds) != 1:
            rc, text = 1, "CKM: give exactly one of --plus --minus --correction --link OTHER --archive"
        else:
            rc, text = mark_entry(root, a.mark, kinds[0], read_arg(a.reason, a.reason_file),
                                  a.link or "", ws, project)
            what, action = "%s %s" % (MARK_NAMES[kinds[0]], a.mark), "mark"
    elif a.index:
        text = index_text(build_index(root))
    elif a.search is not None:
        text = search_text(search(a.search, csv(a.domains) or None, csv(a.kinds) or None,
                                  a.limit, a.all, root), a.search)
    elif a.show:
        rc, text = show(root, a.show)
    elif a.sync:
        rc, text = sync(root, ws, a.quiet)
        what, action = text.replace("CKM SYNC: ", "").split("\n")[0] or "ok", "sync"
    elif a.status:
        text = status(root)
    else:
        text = "CKM: nothing to do (see the usage in the file header)"
    if text:
        print(text)
    if ledger and action and rc == 0:
        ledger_line(action, what or "ok", ws, project)
    return rc


# -------------------------------------------------------------- selftest
class Checks:
    """Counts checks and names the failed ones."""

    def __init__(self):
        self.n, self.failed = 0, []

    def __call__(self, name, cond, detail=""):
        self.n += 1
        if not cond:
            self.failed.append(name)
        print("  %s %s%s" % ("ok  " if cond else "FAIL", name,
                             "" if cond or not detail else " :: " + str(detail)[:200]))


def _files(root, *folders):
    out = []
    for f in folders:
        for dp, _dn, fns in os.walk(os.path.join(root, f)):
            out += [os.path.relpath(os.path.join(dp, fn), root).replace(os.sep, "/") for fn in fns]
    return sorted(out)


def _quiet(fn, *a, **k):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        res = fn(*a, **k)
    return res, buf.getvalue()


def selftest():
    """Exercise every command inside a throwaway folder; never the real CKM."""
    global CLOCK
    base = os.path.join(tempfile.gettempdir(), "ckm_selftest_%s_%d" % (
        datetime.datetime.now().strftime("%Y%m%d_%H%M%S"), os.getpid()))
    os.makedirs(base, exist_ok=True)
    print("ckm selftest in " + base + " (left behind on purpose)")
    saved_extra, saved_clock = list(GIT_EXTRA), CLOCK
    GIT_EXTRA[:] = ["-c", "user.name=ckm selftest", "-c", "user.email=ckm@example.com",
                    "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main",
                    "-c", "core.autocrlf=false"]
    CLOCK = lambda: datetime.datetime(2026, 11, 29, 12, 0, 0)
    chk = Checks()
    try:
        _selftest_body(base, chk)
    finally:
        GIT_EXTRA[:] = saved_extra
        CLOCK = saved_clock
    if chk.failed:
        print("ckm selftest: FAIL (%d of %d checks): %s" % (len(chk.failed), chk.n, "; ".join(chk.failed)))
        return 1
    print("ckm selftest: PASS (%d checks)" % chk.n)
    return 0


def _selftest_body(base, chk):
    have_git = git_available()
    ptr = os.path.join(base, "pointer.json")
    root = os.path.join(base, "main")
    P = dict(ws="WS1", project="selftest")

    def add(title, body="Body text.", kind="lessons", domain="godot", **kw):
        args = dict(P)
        args.update(kw)
        return add_entry(root, kind, domain, title, body, **args)

    def state_of(eid):
        return load(root)[0][eid]

    def skip(name):
        print("  SKIPPED " + name + " (git not found)")

    # 1 init, join, refuse
    rc, text = init_ckm(root, ws="WS1", pointer=ptr)
    chk("init founds the layout", rc == 0 and all(os.path.isfile(os.path.join(root, f)) for f in
        ("ckm.json", "README.md", ".gitignore")), text)
    chk("pointer resolves to the root", ckm_root(pointer=ptr, env={}) == os.path.abspath(root))
    if have_git:
        chk("init made a repo with one commit", os.path.isdir(os.path.join(root, ".git"))
            and count(root, "HEAD") == 1)
    else:
        skip("init made a repo with one commit")
    rc, text = init_ckm(root, ws="WS1", pointer=ptr)
    chk("init again only joins", rc == 0 and "joined" in text and (not have_git or count(root, "HEAD") == 1), text)
    full = os.path.join(base, "nonempty")
    os.makedirs(full)
    with open(os.path.join(full, "x.txt"), "w") as fh:
        fh.write("x")
    rc, text = init_ckm(full, ws="WS1", pointer=ptr)
    chk("init refuses a non-empty folder", rc == 1 and os.listdir(full) == ["x.txt"], text)

    # 2 add, ids, -2
    rc, text, id1 = add("BOM in a tres file", keys="powershell bom")
    path1 = os.path.join(root, "lessons", "godot", id1 + ".md")
    body1 = read_text(path1) if os.path.isfile(path1) else ""
    chk("add writes one file with the header", rc == 0 and "ID: " + id1 in body1
        and "Kind: lessons" in body1 and "Domain: godot" in body1 and id1.startswith("WS1-"), text)
    chk("a filed notice line", text.startswith("CKM FILED: " + id1) and "\n" not in text, text)
    rc, text, id2 = add("BOM in a tres file", new=True)
    chk("same title same second gets -2", rc == 0 and id2 == id1 + "-2", id2)

    # 3 duplicate search
    before = _files(root, *KINDS)
    rc, text, _x = add("BOM in a tres file")
    chk("identical title is refused as a duplicate", rc == 2 and "CKM DUPLICATE?" in text
        and _files(root, *KINDS) == before, text)
    rc, text, id3 = add("BOM in a tres file", refines=id1, applies_when="Blender")
    chk("--refines gets past the duplicate search", rc == 0 and id3 == id1 + "-3", text)
    rc, text, _x = add("Totally different words entirely", body="Another body.", kind="lessons")
    chk("a different title is filed", rc == 0, text)

    # 4 law 5
    win = "C:" + chr(92) + "Users" + chr(92) + "someone" + chr(92) + "x"
    nix = "/".join(["", "home", "someone", "x"])
    r1, t1, _x = add("Path law windows", body="see " + win, kind="knowledge", domain="general")
    r2, t2, _x = add("Path law unix", body="see " + nix, kind="knowledge", domain="general")
    chk("home paths are refused and named", r1 == 1 and r2 == 1 and win.rsplit(chr(92), 1)[0] in t1 and nix.rsplit("/", 1)[0] in t2 and "<home>" in t1, t1)
    r3, t3, _x = add("Path law placeholder", body="see <home>/x and <home>/y", kind="knowledge", domain="general")
    chk("the <home> form is accepted", r3 == 0, t3)

    # 5 marks
    rc, text, eid = add("Marks target alpha", kind="rulings", domain="harness")
    mk = lambda t, reason="": mark_entry(root, eid, t, reason, ws="WS1", project="selftest")
    mk("+")
    mk("-", "failed once")
    r = state_of(eid)
    chk("plus and minus are counted", (r["plus"], r["minus"]) == (1, 1) and r["state"] == "OK")
    chk("a minus without a reason is refused", mk("-")[0] == 1)
    chk("a mark on an unknown id is refused",
        mark_entry(root, "nope-id", "+", ws="WS1", project="selftest")[0] == 1)
    mk("-", "failed twice")
    res = mk("-", "failed thrice")
    chk("the third minus makes REWRITE DUE", state_of(eid)["state_kind"] == "REWRITE DUE"
        and "CKM REWRITE DUE" in res[1], res[1])
    mk("archive", "retired")
    chk("archive makes ARCHIVED and clears REWRITE DUE", state_of(eid)["state"] == "ARCHIVED")

    # 6 refines and supersedes
    chk("refined entry reads REFINED BY", state_of(id1)["state"].startswith("REFINED BY " + id3)
        and "applies when: Blender" in state_of(id1)["state"], state_of(id1)["state"])
    _r, _t, s1 = add("Quartz widget caching", kind="workflows", domain="cpp", keys="quartz cache")
    _r, _t, s2 = add("Quartz widget caching rewritten", kind="workflows", domain="cpp", supersedes=s1)
    chk("old entry reads SUPERSEDED BY", state_of(s1)["state"] == "SUPERSEDED BY " + s2)
    ids = lambda hits: [h["id"] for h in hits]
    chk("search leaves superseded out, include_all brings it back",
        s1 not in ids(search("quartz cache", root=root)) and s2 in ids(search("quartz cache", root=root))
        and s1 in ids(search("quartz cache", include_all=True, root=root)))

    # 7 index
    _r, _t, ida = add("Also listed under blender", kind="lessons", domain="godot", also="blender")
    fix_dir = os.path.join(root, "knowledge", "godot")
    os.makedirs(fix_dir, exist_ok=True)
    with open(os.path.join(fix_dir, "FIX-20261129-000000-fixture.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# Fixture with a dead link\nID: FIX-20261129-000000-fixture\nKind: knowledge\n"
                 "Domain: godot\nLinks: no-such-id-anywhere\n\nFixture body.\n")
    counts = build_index(root)
    idx = os.path.join(root, "index")
    chk("index files exist", all(os.path.isfile(os.path.join(idx, f)) for f in
        ("INDEX.md", "tags.md", "links.md", "entries.json", "lessons/godot.md")))
    gd = read_text(os.path.join(idx, "lessons", "godot.md"))
    bl = read_text(os.path.join(idx, "lessons", "blender.md"))
    chk("an Also entry is listed in both domains as one file", ida in gd and ida in bl
        and "(home: godot)" in bl and sum(1 for f in _files(root, *KINDS) if f.endswith(ida + ".md")) == 1)
    chk("a dead link shows under DEAD LINKS", counts["dead"] >= 1
        and "no-such-id-anywhere" in read_text(os.path.join(idx, "links.md")).split("## DEAD LINKS")[1])
    chk("INDEX.md says GENERATED and counts", "GENERATED" in read_text(os.path.join(idx, "INDEX.md")).splitlines()[0]
        and "DEAD LINKS" in read_text(os.path.join(idx, "INDEX.md")))
    if have_git:
        rc, out = git(root, "status", "--porcelain", "-uall")
        chk("git status shows nothing from index/", rc == 0 and "index/" not in out, out)
    else:
        skip("git status shows nothing from index/")

    # 8 search
    add("Powershell redirect writes a bom", keys="write a tres from a script", new=True)
    add("Script writing habits", tags="tres", body="Habits.")
    hits = search("how do I write a tres from a script", root=root)
    chk("a Keys phrase finds its entry first", hits and hits[0]["title"] == "Powershell redirect writes a bom", hits[:2])
    add("Frobnicate godot thing", kind="knowledge", domain="godot", body="g")
    add("Frobnicate rust thing", kind="knowledge", domain="rust", body="r")
    add("Frobnicate general thing", kind="knowledge", domain="general", body="a")
    doms = {h["domain"] for h in search("frobnicate", domains=["rust"], root=root)}
    chk("domain filter drops godot, keeps rust and general", doms == {"rust", "general"}, doms)
    chk("score 0 returns nothing", search("qqqzzz", root=root) == [])
    cache = os.path.join(idx, "entries.json")
    m0, r0 = os.path.getmtime(cache), READS[0]
    search("frobnicate tres bom", root=root)
    chk("search with the cache opens no entry file", READS[0] == r0 and os.path.getmtime(cache) == m0)
    os.makedirs(os.path.join(base, "o"), exist_ok=True)
    chk("not-found line", "nothing for" in search_text([], "zz"))

    # lock
    busy = []
    with lock(root):
        try:
            _quiet(lambda: lock(root, timeout=0.5).__enter__())
        except SystemExit as exc:
            busy.append(exc.code)
    chk("a second holder of the lock is told it is busy", busy == [1], busy)

    # 10 sync, no remote
    if have_git:
        rc, text = sync(root, ws="WS1")
        chk("sync with no remote says so and exits 0", rc == 0 and "NO REMOTE" in text, text)
        chk("status line", status(root).startswith("CKM: ") and "remote no" in status(root), status(root))
    else:
        skip("sync with no remote")

    # 9 two machines
    if have_git:
        A, B, bare = (os.path.join(base, n) for n in ("A", "B", "remote.git"))
        init_ckm(A, ws="WS1", pointer=ptr)
        subprocess.run(["git"] + GIT_EXTRA + ["init", "--bare", "-q", bare], capture_output=True)
        branch = git(A, "rev-parse", "--abbrev-ref", "HEAD")[1]
        subprocess.run(["git", "--git-dir", bare, "symbolic-ref", "HEAD", "refs/heads/" + branch],
                       capture_output=True)
        git(A, "remote", "add", "origin", bare)
        add_a = lambda t: add_entry(A, "lessons", "godot", t, "From A.", ws="WS1", project="pa")
        add_b = lambda t: add_entry(B, "lessons", "rust", t, "From B.", ws="WS2", project="pb")
        _r, _t, a0 = add_a("Alpha zero entry")
        rc0, t0 = sync(A, ws="WS1")
        subprocess.run(["git"] + GIT_EXTRA + ["clone", "-q", bare, B], capture_output=True)
        chk("first sync pushes and a clone gets the marker", rc0 == 0 and is_ckm(B)
            and os.path.isfile(os.path.join(B, "lessons", "godot", a0 + ".md")), t0)
        _r, _t, a1 = add_a("Beta first entry on A")
        _r, _t, b1 = add_b("Gamma entry on B")
        mark_entry(B, a0, "+", ws="WS2", project="pb")
        s1_, t1_ = sync(A, ws="WS1")
        s2_, t2_ = sync(B, ws="WS2")
        s3_, t3_ = sync(A, ws="WS1")
        chk("three syncs report no conflict", (s1_, s2_, s3_) == (0, 0, 0)
            and "FAILED" not in t1_ + t2_ + t3_, (t1_, t2_, t3_))
        fa, fb = _files(A, *KINDS, "marks"), _files(B, *KINDS, "marks")
        chk("both folders hold the same entry and mark files", fa == fb
            and any(f.endswith(a1 + ".md") for f in fa) and any(f.endswith(b1 + ".md") for f in fa)
            and any(f.startswith("marks/" + a0 + "/WS2-") for f in fa), (fa, fb))
        la, lb = git(A, "log", "--format=%s")[1], git(B, "log", "--format=%s")[1]
        chk("both logs hold both machines' commits", all(i in la and i in lb for i in (a1, b1)), la)
    else:
        skip("two machines")

    # 11 not set up
    gone = os.path.join(base, "no-such-pointer.json")
    chk("ckm_root is None when nothing is set up", ckm_root(pointer=gone, env={}) is None
        and ckm_root(pointer=gone, env={"CKM_HOME": base}) is None)
    rc, out = _quiet(main, ["--status"], {"CKM_POINTER": gone}, False)
    chk("a command prints the not-set-up line and returns 0", rc == 0 and out.strip() == NOT_SET_UP, out)
    rc, out = _quiet(main, ["--search", "frobnicate"], {"CKM_HOME": root}, False)
    chk("the CLI path searches", rc == 0 and "Frobnicate" in out, out)
    fid = search("frobnicate", domains=["rust"], kinds=["knowledge"], root=root)[0]["id"]
    rc, out = _quiet(main, ["--mark", fid, "--plus", "--ws", "WS1", "--project", "p"],
                     {"CKM_HOME": root}, False)
    chk("the CLI path marks", rc == 0 and out.startswith("CKM MARKED: plus " + fid), out)

    # 13 the prompt hook's block and the stamp word
    def stamp_file(name, word):
        path = os.path.join(base, name)
        write_text(path, "# P\n\nRootstock v1.71 installed 2026-11-30 | updates: on%s | level: full\n"
                   % ((" | ckm: " + word) if word else ""))
        return path
    s_none, s_off = stamp_file("stamp_none.md", ""), stamp_file("stamp_off.md", "off")
    s_rust = stamp_file("stamp_rust.md", "rust,2d")
    chk("stamp word: none and on read every domain, off is off, a list is a list",
        stamp_domains(s_none, {}) == (True, []) and stamp_domains(s_off, {}) == (False, [])
        and stamp_domains(s_rust, {}) == (True, ["rust", "2d"])
        and stamp_domains(os.path.join(base, "no-such.md"), {}) == (True, []))
    hl = hook_lines("how do I write a tres from a script here", root, s_none, {})
    chk("the hook block names the entry a Keys phrase hits",
        len(hl) >= 2 and hl[0].startswith("CKM: ") and "Powershell redirect writes a bom" in hl[1], hl)
    chk("the hook block is at most three entries", len(hook_lines(
        "frobnicate godot rust general thing", root, s_none, {})) <= 1 + HOOK_LIMIT)
    chk("one common word alone names nothing", hook_lines("habits", root, s_none, {}) == [])
    chk("ckm: off silences the block", hook_lines(
        "how do I write a tres from a script here", root, s_off, {}) == [])
    hr = hook_lines("frobnicate godot thing please", root, s_rust, {})
    chk("a domain list leaves the godot entry out", hr and not any("/godot " in x for x in hr[1:]), hr)
    chk("no CKM on the machine means no block",
        hook_lines("frobnicate thing", None, s_none, {"CKM_POINTER": gone}) == [])

    # 14 every header field is checked for a home path; a web address is not one
    f = os.path.join(base, "fail")
    init_ckm(f, "WS1", os.path.join(base, "ptr_fail.json"))
    add_entry(f, "lessons", "godot", "Fail fixture one", "Body.", ws="WS1", project="p")
    web = "see github.com" + "/" + "Users" + "/foo/bar for it"
    rc, text, _i = add_entry(f, "knowledge", "general", "A web address is not a home path", web,
                             ws="WS1", project="p")
    chk("a web address with /Users/ in it is accepted", rc == 0, text)
    bad = "C:" + chr(92) + "Users" + chr(92) + "someone"
    rc, text, _i = add_entry(f, "knowledge", "general", "Keys are checked too", "Body.",
                             keys=bad, ws="WS1", project="p")
    chk("a home path in the Keys is refused", rc == 1 and "<home>" in text, text)

    # 15 the sync's failure lines, on a CKM of their own
    if have_git:
        with open(os.path.join(f, "README.md"), "a", encoding="utf-8", newline="\n") as fh:
            fh.write("a hand edit\n")
        rc, text = sync(f, ws="WS1")
        chk("a hand-edited tracked file is not taken for a staged entry",
            rc == 0 and "NO REMOTE" in text, text)
        write_text(os.path.join(f, "lessons", "godot", "WS9-hand-written.md"),
                   "# Hand written\nID: WS9-hand-written\nKind: lessons\nDomain: godot\n\nBody.\n")
        saved = list(GIT_EXTRA)
        GIT_EXTRA.extend(["-c", "user.name=", "-c", "user.email="])   # git refuses an empty identity
        rc, text = sync(f, ws="WS1")
        GIT_EXTRA[:] = saved
        chk("a failed commit is COMMIT FAILED, never ok", rc == 1 and "COMMIT FAILED" in text, text)
        rc, text = sync(f, ws="WS1")
        chk("the sync after it commits the entry", rc == 0 and "NO REMOTE" in text
            and "WS9-hand-written" in git(f, "log", "--name-only", "--format=")[1], text)
        git(f, "remote", "add", "origin", os.path.join(base, "no-such-remote.git"))
        rc, text = sync(f, ws="WS1")
        chk("an unreachable remote is PUSH FAILED or PULL FAILED, never ok",
            rc == 1 and ("PUSH FAILED" in text or "PULL FAILED" in text), text)
        os.makedirs(os.path.join(f, ".git", "rebase-merge"), exist_ok=True)
        rc, text = sync(f, ws="WS1")
        chk("a half-finished rebase stops the sync", rc == 1 and "REBASE IN PROGRESS" in text, text)
    else:
        skip("the sync's failure lines")

    # 16 the ledger line lands in the project's docs/history
    proj = os.path.join(base, "proj")
    os.makedirs(os.path.join(proj, "docs", "history"), exist_ok=True)
    ledger_line("add", "WS1-x-entry", "WS1", "p", cwd=proj)
    runs = os.path.join(proj, "docs", "history", "ckm_runs.txt")
    chk("the ledger line is appended to the project's ckm_runs.txt",
        os.path.isfile(runs) and "| add | WS1-x-entry | p" in read_text(runs))
    chk("no ledger line without a docs/history folder",
        ledger_line("add", "x", "WS1", "p", cwd=base) is False)

    # 12 the source keeps the preservation law
    with open(__file__, encoding="utf-8") as fh:
        src = fh.read()
    needles = ["os." + "remove", "os." + "unlink", "os." + "rmdir", "shutil." + "rmtree",
               "shutil." + "move", "un" + "link("]
    chk("the source holds no deletion or move call", not [n for n in needles if n in src],
        [n for n in needles if n in src])
    chk("the source is ASCII only", all(ord(c) < 128 for c in src))


if __name__ == "__main__":
    sys.exit(main())
