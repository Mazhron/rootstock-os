"""Warn-only link checker for the knowledge wiki.

    python tools/check_wiki_links.py             # scan + report + regen ledger
    python tools/check_wiki_links.py --strict     # exit 1 when dead > 0
    python tools/check_wiki_links.py --quiet      # print only the summary line
    python tools/check_wiki_links.py --selftest   # the space-in-a-name cases

THE WIKI: repo-root *.md (non-recursive) + docs/systems/*.md + docs/cold/*.md
+ docs/index/*.md (the core diet's sub-indexes, 2026-09-14)
(skipped if absent). Cross-references come in four forms:

  (a) "See also:" paragraphs - a line starting "See also:" plus continuation
      lines until a blank line, a "## " heading, or end of file. File tokens
      inside (ending .md/.py/.gd/.gdshader/.tscn/.json) are the links; bare
      topic words ("this file", "above") carry no file and are ignored.
  (b) [[name]] wiki links - resolve against any wiki file's basename.
  (c) markdown [text](relative/path) links - schemeless paths only.
  (d) in CLAUDE.md and docs/index/MASTER_INDEX.md, every "docs/systems/<name>.md"
      and "docs/index/<name>.md" mention.

RESOLUTION: repo-root-relative, then relative to the referencing file's own
directory, then by BASENAME anywhere under the wiki's search roots (repo
root *.md, docs/**, tools/**, scripts/**, shaders/**, data/**, scenes/**,
.claude/**). A token resolved only by basename (its written path does not
exist) is reported OK but counted separately, never as dead. A See-also
token that resolves nowhere is tried once more with the words to its left
joined on, so a file name with spaces ("0 - READ ME FIRST.md", "reference
tools/x.py") is found; only an exact file counts.

THE KIT'S OWN FOLDERS (v1.69): inside the kit repo the basename search also
walks hooks/, "reference tools/", skills/, agents/, rules/, knowledge/,
community/ and .github/, after the roots above, so a bare kit file name
with no install twin (release_kit.py, settings.lean.json) resolves by
basename and is not called dead. In every other project nothing changes:
those folders are not walked.

THE ORIGIN'S BOOK (v1.67): inside the kit repo, LESSONS.md is a copy
generated in the origin project, and its links to files only the origin
holds are right where they were written. There such a link is reported
ORIGIN and is not counted dead. In every other project the book is the
project's own and each link is checked as before. The switch is
"origin_links" in .claude/rootstock_modes.json: "exempt" (the default) or
"dead" (the old way, every unresolved link counts).

Also tallies HYGIENE: per docs/systems/*.md file, how many "## " sections
have no "See also:" line before the next heading (informational only).

This script is warn-only by law: it never deletes anything, only regenerates
its own two output files (docs/history/wiki_links.txt overwritten each run,
docs/history/wiki_link_runs.txt appended to).

PURPOSE: Warn-only link checker for the knowledge wiki: scan repo-root,
  docs/systems, docs/cold and docs/index markdown for the four cross-reference forms,
  resolve each against the repo, and report dead links plus See-also
  hygiene. Inside the kit repo a link the origin's generated book makes to
  an origin file is reported ORIGIN, not dead (mode key origin_links), and
  the basename search also walks the kit's own folders.
INTENT: keeps the wiki's cross-reference web honest as it grows without
  deleting or blocking anything, so dead links surface for the manager to
  fix by hand.

Search keys: wiki links, dead links, see also, link checker, hygiene.
See also: docs/systems/tooling.md (the wiki tooling); WIKI_METHOD.md (the
conventions); tools/run_all.py (check group).
"""
import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _ledger

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "history", "wiki_links.txt")
RUNS = os.path.join(ROOT, "docs", "history", "wiki_link_runs.txt")
RUNS_HEADER = (
    "# WIKI LINK CHECK HISTORY (append-only; one line per run).\n"
    "# Read the TAIL for recent runs - never the whole file.\n"
    "# date time | ws | files | links | dead | by-basename | sections without See-also | first dead targets\n"
)

TOKEN_EXT_RE = re.compile(
    r"[\w][\w./-]*\.(?:md|py|gd|gdshader|tscn|json)\b", re.UNICODE)
WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)")
# A double-bracket token that is the syntax's own placeholder word is prose ABOUT the
# syntax ("banked memory bodies quote [[links]] to files"), never a link (2026-11-15).
SYNTAX_WORDS = {"name", "names", "link", "links"}


# A double-bracket token with no letter in it (any alphabet) is data, never a file
# name: a quoted list of grid cells "[[8,-2,7], [8,-1,7]]" in a test failure (a
# receiving install, 2026-12-08). A name in a non-Latin alphabet is still a link.
def not_a_wiki_name(name):
    return (not name or name.lower() in SYNTAX_WORDS
            or not any(ch.isalpha() for ch in name))


MDLINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
SKIP_ROOT_WALK = {".git", ".godot", "__pycache__"}
SEARCH_ROOTS = ["docs", "tools", "scripts", "shaders", "data", "scenes", "Future Project MDs",
                 os.path.join(".claude")]
# THE KIT'S OWN FOLDERS (v1.69): walked for basenames only inside the kit
# repo, after SEARCH_ROOTS, so every earlier resolution keeps its answer. An
# install never holds its kit files under these names (its twins live in
# tools/ and .claude/), so nothing changes there.
KIT_ROOTS = ["hooks", "reference tools", "skills", "agents", "rules", "knowledge",
             "community", ".github"]
# THE ORIGIN'S BOOK (v1.67, the CEO 2026-11-27 on the last two dead links of
# the kit's own clone: "Checker is good"). Root files that reach the kit repo
# as copies generated in the origin project. Their unresolved links are
# ORIGIN there, never dead; anywhere else they are checked like any file.
ORIGIN_BOOKS = ("LESSONS.md",)


def _mode(key, default):
    """One switch from THE MODES FILE (.claude/rootstock_modes.json). A missing
    file or key, or a parse error, means the default (the new way)."""
    try:
        with open(os.path.join(ROOT, ".claude", "rootstock_modes.json"), encoding="utf-8") as fh:
            value = json.load(fh).get(key, default)
        return default if value is None else value
    except Exception:
        return default


def is_kit_repo():
    """True when ROOT is the kit's own repo: the graft log, the front door and
    the reference tools folder an install never has under that name."""
    return (os.path.isfile(os.path.join(ROOT, "UPGRADES.md"))
            and os.path.isfile(os.path.join(ROOT, "0 - READ ME FIRST.md"))
            and os.path.isdir(os.path.join(ROOT, "reference tools")))


def origin_exempt(rel):
    """True when rel is the origin's generated book read inside the kit repo
    with the switch on: its unresolved links are ORIGIN, not dead."""
    return (rel in ORIGIN_BOOKS and _mode("origin_links", "exempt") == "exempt"
            and is_kit_repo())


def strip_punct(tok):
    return tok.strip().strip(")];,.|:")


def wiki_files():
    files = []
    for name in sorted(os.listdir(ROOT)):
        p = os.path.join(ROOT, name)
        if name.endswith(".md") and os.path.isfile(p):
            files.append(p)
    sysdir = os.path.join(ROOT, "docs", "systems")
    if os.path.isdir(sysdir):
        for name in sorted(os.listdir(sysdir)):
            if name.endswith(".md"):
                files.append(os.path.join(sysdir, name))
    colddir = os.path.join(ROOT, "docs", "cold")
    if os.path.isdir(colddir):
        for name in sorted(os.listdir(colddir)):
            if name.endswith(".md"):
                files.append(os.path.join(colddir, name))
    indexdir = os.path.join(ROOT, "docs", "index")  # the core diet's sub-indexes (2026-09-14)
    if os.path.isdir(indexdir):
        for name in sorted(os.listdir(indexdir)):
            if name.endswith(".md"):
                files.append(os.path.join(indexdir, name))
    return files


def build_basename_map():
    """basename (lower) -> list of repo-relative paths, across search roots."""
    bmap = {}

    def add(path):
        rel = os.path.relpath(path, ROOT).replace("\\", "/")
        bmap.setdefault(os.path.basename(path).lower(), []).append(rel)

    for name in os.listdir(ROOT):
        p = os.path.join(ROOT, name)
        if name.endswith(".md") and os.path.isfile(p):
            add(p)

    for root_name in SEARCH_ROOTS + (KIT_ROOTS if is_kit_repo() else []):
        base = os.path.join(ROOT, root_name)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in SKIP_ROOT_WALK]
            for fn in filenames:
                add(os.path.join(dirpath, fn))
    return bmap


def resolve(token, ref_dir, bmap):
    """Return (status, resolved_path_or_None). status in OK/BASENAME/DEAD."""
    tok = token.replace("\\", "/").lstrip("./")
    # (1) repo-root relative
    cand = os.path.normpath(os.path.join(ROOT, tok))
    if os.path.isfile(cand):
        return "OK", tok
    # (2) relative to referencing file's directory
    cand = os.path.normpath(os.path.join(ref_dir, tok))
    if os.path.isfile(cand):
        return "OK", tok
    # (3) by basename anywhere in the search roots
    base = os.path.basename(tok).lower()
    if base in bmap:
        return "BASENAME", bmap[base][0]
    return "DEAD", None


def widen(text, start, token, ref_dir, max_words=6):
    """A file name with a space in it ("0 - READ ME FIRST.md", "reference
    tools/x.py") is cut by the token pattern at its last space. Walk left one
    word at a time and return the first wider name that is a real file, else
    None. An exact file only, never a basename guess, so a dead link stays dead
    (2026-11-25: three of an install's seven dead links were this)."""
    left = text[:start]
    if not left or not left[-1].isspace():
        return None
    parts = []
    for word in reversed(left.split()[-max_words:]):
        for head in (word, word.lstrip("\"'`([")):
            if not head:
                continue
            cand = " ".join([head] + parts + [token])
            for base in (ROOT, ref_dir):
                if os.path.isfile(os.path.normpath(os.path.join(base, cand))):
                    return cand
        parts.insert(0, word)
    return None


def extract_seealso_blocks(lines):
    """Yield (start_line_1based, text) for each See also: paragraph."""
    blocks = []
    i = 0
    n = len(lines)
    while i < n:
        if lines[i].lstrip().startswith("See also:"):
            start = i
            buf = [lines[i]]
            j = i + 1
            while j < n:
                ln = lines[j]
                if ln.strip() == "" or ln.startswith("## "):
                    break
                buf.append(ln)
                j += 1
            blocks.append((start + 1, "\n".join(buf)))
            i = j
        else:
            i += 1
    return blocks


def scan_file(path, bmap, wiki_basenames, is_claude_md):
    """Return (links_checked, dead_list, by_basename_count, sections_total,
    sections_without_seealso) for one wiki file."""
    text = open(path, encoding="utf-8").read()
    lines = text.splitlines()
    ref_dir = os.path.dirname(path)
    rel = os.path.relpath(path, ROOT).replace("\\", "/")

    links_checked = 0
    dead = []
    by_basename = 0
    seen_on_line = {}  # dedupe identical (line, token) pairs

    def record(lineno, token):
        nonlocal links_checked, by_basename
        token = strip_punct(token)
        if not token:
            return
        key = (lineno, token)
        if key in seen_on_line:
            return
        seen_on_line[key] = True
        links_checked += 1
        status, _ = resolve(token, ref_dir, bmap)
        if status == "DEAD":
            dead.append((rel, lineno, token))
        elif status == "BASENAME":
            by_basename += 1

    # (a) See also: blocks
    for start_line, block in extract_seealso_blocks(lines):
        for m in TOKEN_EXT_RE.finditer(block):
            # locate which physical line this match falls on
            offset = m.start()
            lineno = start_line + block.count("\n", 0, offset)
            token = m.group(0)
            if resolve(strip_punct(token), ref_dir, bmap)[0] == "DEAD":
                token = widen(block, offset, strip_punct(token), ref_dir) or token
            record(lineno, token)

    # fenced code blocks are quoted text (banked memories, samples), not
    # live links - collect their line numbers so (b) and (c) skip them
    fenced = set()
    in_fence = False
    for idx, ln in enumerate(lines, start=1):
        if ln.lstrip().startswith("```"):
            in_fence = not in_fence
            fenced.add(idx)
        elif in_fence:
            fenced.add(idx)

    # (b) [[name]] wiki links - resolve against wiki basenames only
    for idx, ln in enumerate(lines, start=1):
        if idx in fenced:
            continue
        for m in WIKILINK_RE.finditer(ln):
            name = strip_punct(m.group(1))
            if not_a_wiki_name(name):
                continue
            key = (idx, "[[%s]]" % name)
            if key in seen_on_line:
                continue
            seen_on_line[key] = True
            links_checked += 1
            target = (name if name.lower().endswith(".md") else name + ".md").lower()
            if target not in wiki_basenames:
                dead.append((rel, idx, "[[%s]]" % name))

    # (c) markdown [text](path) links
    for idx, ln in enumerate(lines, start=1):
        if idx in fenced:
            continue
        for m in MDLINK_RE.finditer(ln):
            target = m.group(1)
            if target.startswith("#"):
                continue
            if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target):  # scheme (http:, mailto:, ...)
                continue
            token = target.split("#", 1)[0]
            if not token:
                continue
            record(idx, token)

    # (d) CLAUDE.md + MASTER_INDEX.md: every docs/systems/<name>.md and docs/index/<name>.md mention
    if is_claude_md:
        for idx, ln in enumerate(lines, start=1):
            for m in re.finditer(r"docs/(?:systems|index)/[\w-]+\.md", ln):
                record(idx, m.group(0))

    # HYGIENE: sections without a See also: line (docs/systems/*.md only)
    sections_total = 0
    sections_without = 0
    if os.path.basename(os.path.dirname(path)) == "systems":
        heading_idxs = [i for i, ln in enumerate(lines) if ln.startswith("## ")]
        for k, hi in enumerate(heading_idxs):
            sections_total += 1
            end = heading_idxs[k + 1] if k + 1 < len(heading_idxs) else len(lines)
            body = lines[hi:end]
            if not any(l.lstrip().startswith("See also:") for l in body):
                sections_without += 1

    return links_checked, dead, by_basename, sections_total, sections_without


def selftest():
    """widen() against a throwaway folder: names with spaces resolve, a name
    that is not there stays unresolved. Touches nothing in the repo."""
    import tempfile
    global ROOT
    keep = ROOT
    fails = []
    with tempfile.TemporaryDirectory() as tmp:
        ROOT = tmp
        os.makedirs(os.path.join(tmp, "reference tools"))
        for name in ("0 - READ ME FIRST.md", os.path.join("reference tools", "x.py")):
            open(os.path.join(tmp, name), "w", encoding="utf-8").close()
        cases = [
            ("See also: (the forms); 0 - READ ME FIRST.md STEP 0.", "FIRST.md",
             "0 - READ ME FIRST.md"),
            ("See also: \"How it is made\"; reference tools/x.py.", "tools/x.py",
             "reference tools/x.py"),
            ("See also: the script\nreference\ntools/x.py.", "tools/x.py",
             "reference tools/x.py"),
            ("See also: (reference tools/x.py).", "tools/x.py", "reference tools/x.py"),
            ("See also: some other tools/gone.py.", "tools/gone.py", None),
            ("See also: tools/x.py.", "tools/x.py", None),
        ]
        for text, token, want in cases:
            got = widen(text, text.index(token), token, tmp)
            if got != want:
                fails.append("%r -> %r, wanted %r" % (text, got, want))
        # THE ORIGIN'S BOOK: exempt only inside the kit repo, only for the
        # book, only with the switch on.
        book = [("not the kit repo: the book is checked", origin_exempt("LESSONS.md"), False)]
        # THE KIT'S OWN FOLDERS: a bare kit file name is dead outside the kit
        # repo and resolves by basename inside it.
        os.makedirs(os.path.join(tmp, "hooks"))
        open(os.path.join(tmp, "hooks", "settings.lean.json"), "w", encoding="utf-8").close()
        outside = build_basename_map()
        book.append(("not the kit repo: a bare reference tool name is dead",
                     resolve("x.py", tmp, outside), ("DEAD", None)))
        book.append(("not the kit repo: a bare hooks file name is dead",
                     resolve("settings.lean.json", tmp, outside), ("DEAD", None)))
        open(os.path.join(tmp, "UPGRADES.md"), "w", encoding="utf-8").close()
        inside = build_basename_map()
        book.append(("the kit repo: a bare reference tool name resolves by basename",
                     resolve("x.py", tmp, inside), ("BASENAME", "reference tools/x.py")))
        book.append(("the kit repo: a bare hooks file name resolves by basename",
                     resolve("settings.lean.json", tmp, inside),
                     ("BASENAME", "hooks/settings.lean.json")))
        book.append(("the kit repo: a name that is nowhere stays dead",
                     resolve("gone.py", tmp, inside), ("DEAD", None)))
        book.append(("the kit repo: the book is exempt", origin_exempt("LESSONS.md"), True))
        book.append(("the kit repo: another file is checked", origin_exempt("WORKFLOWS.md"), False))
        os.makedirs(os.path.join(tmp, ".claude"))
        with open(os.path.join(tmp, ".claude", "rootstock_modes.json"), "w", encoding="utf-8") as fh:
            fh.write('{"origin_links": "dead"}')
        book.append(("the switch on the old way: the book is checked", origin_exempt("LESSONS.md"), False))
        book.append(("a quoted list of grid cells is data, not a link",
                     not_a_wiki_name(strip_punct("8,-2,7")), True))
        book.append(("a real double-bracket name is still a link",
                     not_a_wiki_name(strip_punct("feedback-x")), False))
        book.append(("a name in a non-Latin alphabet is still a link",
                     not_a_wiki_name(strip_punct("日本語")), False))
        for name, got, want in book:
            if got != want:
                fails.append("%s -> %r, wanted %r" % (name, got, want))
        cases = cases + book
    ROOT = keep
    for f in fails:
        print("FAIL " + f)
    print("check_wiki_links selftest: %s (%d cases)" % ("FAIL" if fails else "PASS", len(cases)))
    return 1 if fails else 0


def main():
    ap = argparse.ArgumentParser(description="Warn-only wiki link checker")
    ap.add_argument("--strict", action="store_true",
                     help="exit 1 when dead links are found")
    ap.add_argument("--quiet", action="store_true",
                     help="print only the summary line")
    ap.add_argument("--selftest", action="store_true",
                     help="check the space-in-a-name widening and exit")
    args = ap.parse_args()
    if args.selftest:
        sys.exit(selftest())

    files = wiki_files()
    bmap = build_basename_map()
    wiki_basenames = {os.path.basename(p).lower() for p in files}

    total_links = 0
    total_dead = []
    total_origin = []  # unresolved links of the origin's book, inside the kit repo
    total_basename = 0
    hygiene = []  # (rel, without, total)

    for path in files:
        rel = os.path.relpath(path, ROOT).replace("\\", "/")
        is_claude_md = (os.path.basename(path) in ("CLAUDE.md", "MASTER_INDEX.md"))
        links, dead, by_base, sec_total, sec_without = scan_file(
            path, bmap, wiki_basenames, is_claude_md)
        total_links += links
        if dead and origin_exempt(rel):
            total_origin.extend(dead)
            dead = []
        total_dead.extend(dead)
        total_basename += by_base
        if sec_total:
            hygiene.append((rel, sec_without, sec_total))

    out_lines = []
    out_lines.append("WIKI LINK CHECK")
    out_lines.append("files scanned: %d" % len(files))
    out_lines.append("links checked: %d" % total_links)
    out_lines.append("dead: %d (resolved by basename: %d)" % (len(total_dead), total_basename))
    out_lines.append("")
    for rel, lineno, token in total_dead:
        out_lines.append("DEAD  %s:%d  -> %s" % (rel, lineno, token))
    if total_dead:
        out_lines.append("")
    if total_origin:
        out_lines.append("origin-only: %d (the origin's book names files the kit repo does not hold; "
                         "not dead)" % len(total_origin))
        for rel, lineno, token in total_origin:
            out_lines.append("ORIGIN  %s:%d  -> %s" % (rel, lineno, token))
        out_lines.append("")
    out_lines.append("SECTIONS WITHOUT SEE-ALSO:")
    any_hygiene = False
    for rel, without, total in hygiene:
        if without > 0:
            any_hygiene = True
            out_lines.append("SECTIONS WITHOUT SEE-ALSO: %s %d/%d" % (rel, without, total))
    if not any_hygiene:
        out_lines.append("(none)")
    out_lines.append("")
    summary = "SUMMARY: %d files, %d links, %d dead, %d by-basename" % (
        len(files), total_links, len(total_dead), total_basename)
    if total_origin:
        summary += ", %d origin-only" % len(total_origin)
    out_lines.append(summary)

    report = "\n".join(out_lines) + "\n"

    if args.quiet:
        print(summary)
    else:
        print(report, end="")

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# GENERATED by tools/check_wiki_links.py - the full dead-link "
                  "and hygiene report; never hand-edit\n")
        fh.write(report)

    if not os.path.exists(RUNS):
        with open(RUNS, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(RUNS_HEADER)

    ws = "WS2" if "travis" in os.path.expanduser("~").lower() else "WS1"
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    no_seealso_total = sum(w for _, w, _ in hygiene)
    first_dead = ", ".join(t for _, _, t in total_dead[:3]) or "none"
    run_line = ("%s | %s | %d files | %d links | dead %d | by-basename %d | "
                "no-see-also %d | %s\n") % (
        now, ws, len(files), total_links, len(total_dead), total_basename,
        no_seealso_total, first_dead)
    if total_origin:
        run_line = run_line.rstrip("\n") + " | origin-only %d\n" % len(total_origin)
    _ledger.append_unless_identical(RUNS, run_line)

    if args.strict and total_dead:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
