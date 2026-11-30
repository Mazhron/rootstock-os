"""Compile the KNOWLEDGE INDEX from Tags: lines across the wiki.

    python tools/export_tag_index.py            # write KNOWLEDGE_INDEX.md and the cold shelf file
    python tools/export_tag_index.py --dry-run  # print summary only
    python tools/export_tag_index.py --selftest # the split and the render on canned entries

THE TAG CONVENTION (the CEO approved 2026-09-03): any section whose content
is hard-won knowledge (a lesson, a trap, a doctrine) carries, directly under
its `## ` heading, a line:

    Tags: tag1, tag2 | one-line brief of the takeaway

This script sweeps repo-root *.md + docs/systems/*.md + docs/index/*.md and generates
KNOWLEDGE_INDEX.md (repo root, GENERATED - never hand-edit): one section per
tag, one clickable line per entry linking to the section's TRUE home. No
knowledge is duplicated - the index is links + briefs only. New files and
new tags appear automatically on the next run. Prefer the starter tags
(lessons, gotchas, architecture, performance, process, design, economy);
invent a new one only when none fits - the summary prints the tag inventory
so drift is visible.

THE SHARED-TAG FLOOR (K3 of the systems audit of 2026-11-26 in a receiving install, built
2026-11-30): a tag is a grouping only when TAG_FLOOR (2) entries or more
carry it. On 2026-11-30 the index held 473 entries under 1,228 tags, 857
of them carried by ONE entry: `Grep "^## " KNOWLEDGE_INDEX.md` printed
1,228 headings, most of them a section of one line that the entry's shared
tags already listed. So the output is two files:
  KNOWLEDGE_INDEX.md                      the tags TAG_FLOOR entries carry;
  docs/cold/KNOWLEDGE_INDEX_SINGLES.md    the tags under the floor (the cold
                                          shelf, WIKI_METHOD.md), GENERATED,
                                          one line in docs/cold/INDEX.md.
Nothing is dropped: every (tag, entry) pair lands in exactly one of the
two, and every ENTRY stays in the hot file - an entry none of whose tags
is shared keeps its alphabetically first tag there. A tag moves back by
itself the run after a second entry carries it. The prompt hook's ROUTE
(tools/route_index.py INDEX_FILES) reads both files, so a prompt that hits
a single-entry tag is still routed.

PURPOSE: Sweep repo-root, docs/systems and docs/index markdown for Tags lines under
  headings and compile KNOWLEDGE_INDEX.md, one section per tag with links to
  each section's true home; a tag carried by fewer than TAG_FLOOR entries
  is written to docs/cold/KNOWLEDGE_INDEX_SINGLES.md instead.
INTENT: makes the wiki's hard-won lessons browsable by tag without
  duplicating any knowledge, per the tag convention the CEO approved
  2026-09-03; the floor keeps the tag list short enough to read (the
  systems audit of 2026-11-26 in a receiving install, K3).

Search keys: knowledge index, tags, lessons compiled, browsable pitfalls,
  shared tag floor, single-entry tags, KNOWLEDGE_INDEX_SINGLES.
See also: WIKI_METHOD.md (the convention, the cold shelf);
  tools/route_index.py (the reader); tools/cold_shelf.py (the shelf's index
  line); docs/systems/testing.md "The knowledge index self-tests".
"""
import argparse
import datetime
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "KNOWLEDGE_INDEX.md")
COLD_REL = "docs/cold/KNOWLEDGE_INDEX_SINGLES.md"
COLD_PREFIX = "../../"     # the cold file's links climb from docs/cold/ to the repo root
SHELF_INDEX_REL = "docs/cold/INDEX.md"
TAG_FLOOR = 2              # entries a tag needs to be a section of the hot file
SKIP_ROOT = {"KNOWLEDGE_INDEX.md", "CHANGELOG.md", "context_dump.txt"}


def slug(heading):
    """GitHub-style anchor: lowercase, drop punctuation, spaces to hyphens."""
    s = heading.strip().lower()
    s = re.sub(r"[^\w\- ]", "", s, flags=re.UNICODE)
    return s.replace(" ", "-")


def scan_lines(lines, rel, warn=print):
    """[(tags[], heading, brief, rel)] for every Tags line under a heading."""
    entries = []
    heading = None
    for ln in lines:
        m = re.match(r"##+ (.+)", ln)
        if m:
            heading = m.group(1).strip()
            continue
        t = re.match(r"Tags:\s*([^|]+)\|\s*(.+)", ln)
        if t and heading:
            tags = [w.strip().lower() for w in t.group(1).split(",") if w.strip()]
            entries.append((tags, heading, t.group(2).strip(), rel))
        elif re.match(r"Tags:", ln):
            warn("WARN %s: malformed Tags line (need 'Tags: a, b | brief'): %s"
                 % (rel, ln.strip()))
    return entries


def scan(path, rel):
    with open(path, encoding="utf-8") as fh:
        return scan_lines(fh, rel)


def group(entries):
    """{tag: [(heading, brief, rel)]} in sweep order."""
    by_tag = {}
    for tags, heading, brief, rel in entries:
        for tag in tags:
            by_tag.setdefault(tag, []).append((heading, brief, rel))
    return by_tag


def split_tags(by_tag, floor=TAG_FLOOR):
    """(hot, cold): a tag `floor` entries carry is hot. A tag under the
    floor is cold, unless one of its entries is listed under no hot tag
    yet: then it stays hot, so no entry ever leaves the hot file (tags are
    walked in sorted order, so the tag kept is the alphabetically first)."""
    hot = {t: v for t, v in by_tag.items() if len(v) >= floor}
    listed = set()
    for v in hot.values():
        listed.update((rel, heading) for heading, _, rel in v)
    cold = {}
    for tag in sorted(by_tag):
        if tag in hot:
            continue
        v = by_tag[tag]
        keys = [(rel, heading) for heading, _, rel in v]
        if any(k not in listed for k in keys):
            hot[tag] = v
            listed.update(keys)
        else:
            cold[tag] = v
    return hot, cold


def render(by_tag, head, prefix=""):
    """The file's lines: the head, then one `## Tag` section per tag in
    sorted order, one link line per entry. `prefix` goes before each link
    target (the cold file sits two folders down)."""
    lines = list(head)
    for tag in sorted(by_tag):
        lines.append("## %s" % tag.capitalize())
        lines.append("")
        for heading, brief, rel in by_tag[tag]:
            lines.append("- [%s](%s%s#%s) - %s" % (heading, prefix, rel, slug(heading), brief))
        lines.append("")
    return lines


def hot_head(n_cold):
    head = [
        "# KNOWLEDGE INDEX (GENERATED - do not hand-edit)",
        "",
        "Every hard-won fact in this project's wiki, grouped by tag and linked",
        "to its one true home. Regenerate: `python tools/export_tag_index.py`.",
        "Tag a section by putting `Tags: tag1, tag2 | one-line brief` directly",
        "under its heading (convention: WIKI_METHOD.md).",
        "",
    ]
    if n_cold:
        head += [
            "THE SHARED-TAG FLOOR: a tag is a section here when %d entries or more" % TAG_FLOOR,
            "carry it. The %d tags under that floor are on the cold shelf," % n_cold,
            "%s (generated by the same run). Every entry" % COLD_REL,
            "is still listed in this file under a tag it shares, so a tag grep that",
            "misses here is repeated there and nothing else is read from it.",
            "",
        ]
    return head


def cold_head(n_cold):
    return [
        "# KNOWLEDGE INDEX, THE TAGS UNDER THE FLOOR (GENERATED - do not hand-edit)",
        "",
        "The cold shelf's half of KNOWLEDGE_INDEX.md: the %d tags fewer than %d" % (n_cold, TAG_FLOOR),
        "entries carry. Each entry below is also listed in the hot file under a",
        "tag it shares. Read a section here only when a tag grep of the hot file",
        "misses or the prompt hook's ROUTE line names this file. Regenerate:",
        "`python tools/export_tag_index.py` (it writes both files; a tag moves",
        "back to the hot file by itself once a second entry carries it).",
        "Search keys: knowledge index, single-entry tags, tags under the floor, cold shelf.",
        "See also: KNOWLEDGE_INDEX.md (the hot file); docs/cold/INDEX.md (the shelf index);",
        "tools/export_tag_index.py (the generator).",
        "",
    ]


def ensure_shelf_line(root, n_cold, today=None):
    """One line in docs/cold/INDEX.md for the generated shelf file, written
    once (the index is append-only; a later run finds the file named and
    adds nothing). True when a line was written."""
    index_path = os.path.join(root, *SHELF_INDEX_REL.split("/"))
    try:
        with open(index_path, encoding="utf-8") as fh:
            if COLD_REL in fh.read():
                return False
    except OSError:
        pass
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import cold_shelf  # the shelf's own writer: the header and the line's shape are its
    from pathlib import Path
    cold_shelf.append_index_line(
        Path(index_path), today or datetime.date.today().isoformat(), "generated",
        "KNOWLEDGE_INDEX.md", "(every tag fewer than %d entries carry)" % TAG_FLOOR, n_cold,
        "the shared-tag floor: a tag one entry carries is no grouping; regenerated every run by "
        "tools/export_tag_index.py, never restored by hand", COLD_REL)
    return True


def sweep_files():
    files = []
    for name in sorted(os.listdir(ROOT)):
        if name.endswith(".md") and name not in SKIP_ROOT:
            files.append((os.path.join(ROOT, name), name))
    sysdir = os.path.join(ROOT, "docs", "systems")
    for name in sorted(os.listdir(sysdir)):
        if name.endswith(".md"):
            files.append((os.path.join(sysdir, name), "docs/systems/" + name))
    indexdir = os.path.join(ROOT, "docs", "index")  # the core diet's sub-indexes carry Tags lines too (2026-09-14)
    if os.path.isdir(indexdir):
        for name in sorted(os.listdir(indexdir)):
            if name.endswith(".md"):
                files.append((os.path.join(indexdir, name), "docs/index/" + name))
    return files


def _write(path, lines):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


def main():
    ap = argparse.ArgumentParser(description="Compile KNOWLEDGE_INDEX.md from Tags: lines")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        sys.exit(_selftest())

    files = sweep_files()
    entries = []
    for path, rel in files:
        entries += scan(path, rel)
    by_tag = group(entries)
    total = len(entries)
    hot, cold = split_tags(by_tag)

    print("tag inventory: " + (", ".join("%s(%d)" % (t, len(v))
          for t, v in sorted(hot.items())) or "(no Tags lines found)"))
    print("%d tagged sections across %d files scanned" % (total, len(files)))
    print("tags: %d in KNOWLEDGE_INDEX.md (%d entries or more each), %d under the floor in %s"
          % (len(hot), TAG_FLOOR, len(cold), COLD_REL))
    if args.dry_run:
        return

    _write(OUT, render(hot, hot_head(len(cold))))
    print("wrote KNOWLEDGE_INDEX.md (%d tags, %d entries)" % (len(hot), total))
    if cold:
        _write(os.path.join(ROOT, *COLD_REL.split("/")), render(cold, cold_head(len(cold)), COLD_PREFIX))
        print("wrote %s (%d tags)" % (COLD_REL, len(cold)))
        if ensure_shelf_line(ROOT, len(cold)):
            print("wrote one line to %s" % SHELF_INDEX_REL)


# ----------------------------------------------------------------- selftest --
_CANNED = """# a topic file
Tags: stray, line | a Tags line above every heading is malformed
## The first trap
Tags: lessons, gotchas, only-here | the first brief
body
## The second trap
Tags: lessons, Gotchas | the second brief
## A lone section
Tags: zebra, alone | the lone brief
## No brief here
Tags: lessons, nobrief
"""


def _selftest():
    import tempfile
    fails = 0

    def check(label, ok):
        nonlocal fails
        print(("PASS  " if ok else "FAIL  ") + label)
        fails += not ok

    warns = []
    entries = scan_lines(_CANNED.splitlines(), "docs/systems/t.md", warn=warns.append)
    check("three sections tagged; a Tags line with no brief or above every heading warns and is left out",
          len(entries) == 3 and len(warns) == 2)
    check("tags are lowercased", entries[1][0] == ["lessons", "gotchas"])
    by_tag = group(entries)
    hot, cold = split_tags(by_tag)
    check("a tag two entries carry is hot", set(("lessons", "gotchas")) <= set(hot))
    check("a tag one entry carries is cold when a shared tag lists that entry",
          "only-here" in cold and "only-here" not in hot)
    check("an entry with no shared tag keeps its alphabetically first tag hot, the other cold",
          "alone" in hot and "zebra" in cold)
    pairs = lambda d: sorted((t, e) for t, v in d.items() for e in v)
    check("every (tag, entry) pair lands in exactly one file",
          sorted(pairs(hot) + pairs(cold)) == pairs(by_tag) and not set(hot) & set(cold))
    listed = set(e for v in hot.values() for e in v)
    check("every entry is in the hot file", len(listed) == len(entries))
    h3, c3 = split_tags(by_tag, floor=3)
    check("the floor is a number: at 3 no tag is shared, the first tag in sorted order holds its entries up",
          "gotchas" in h3 and "lessons" in c3 and len(set(e for v in h3.values() for e in v)) == 3)
    hot_lines = render(hot, hot_head(len(cold)))
    cold_lines = render(cold, cold_head(len(cold)), COLD_PREFIX)
    check("the hot file's links are root-relative and its head names the cold file",
          "- [The first trap](docs/systems/t.md#the-first-trap) - the first brief" in hot_lines
          and any(COLD_REL in ln for ln in hot_lines[:14]))
    check("the cold file's links climb two folders",
          "- [The first trap](../../docs/systems/t.md#the-first-trap) - the first brief" in cold_lines)
    check("with nothing under the floor the hot head says nothing of a shelf",
          not any("cold" in ln for ln in hot_head(0)))
    tmp = tempfile.mkdtemp(prefix="tag_index_")
    first = ensure_shelf_line(tmp, 2, today="2026-11-30")
    second = ensure_shelf_line(tmp, 5, today="2026-12-01")
    with open(os.path.join(tmp, "docs", "cold", "INDEX.md"), encoding="utf-8") as fh:
        data = [ln for ln in fh.read().splitlines() if ln.startswith("20")]
    check("the shelf index gets its line once, in the shelf's own shape",
          first and not second and len(data) == 1
          and data[0].startswith("2026-11-30 | generated | KNOWLEDGE_INDEX.md | ## ")
          and data[0].endswith(COLD_REL))
    print("export_tag_index selftest: %d failed" % fails)
    return 1 if fails else 0


if __name__ == "__main__":
    main()
