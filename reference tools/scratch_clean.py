"""The scratch cleaner: deletes Claude Code's own leftovers in its temp folder, nothing else.

PURPOSE: delete the build folders and the old scratch folders that Claude Code sessions
  leave in their temp folder (%TEMP%/claude), and anything left in a claude_scratch folder
  at the top of a local drive, so private copies never fill the disk.
INTENT: the owner (a night of parallel employees' private copies filled the system drive,
  about 150 GB over a week, and every build, test and git commit failed): "Any files/folders
  you create to use your tools should be deleted over time when no longer used or useful";
  "I agree with your narrow exception". THE ONE EXCEPTION to THE PRESERVATION LAW
  (hooks/preserve_guard.py EXEMPT_SCRIPTS): this tool refuses every path outside the
  temp folder and the stray folders, never follows a link, deletes only by the three rules
  below, ledgers each run.
  THE STRAY FOLDERS (the owner, of build files an employee left on a backup drive: "Yes,
  this needs to be done with the same scratch cleaner we made"): a folder named
  claude_scratch at the top of a local drive (C: to Z:, fixed or removable; never a network
  drive) is Claude's own by its name. EMPLOYEE_RULES.md rule 4 says no Claude writes there,
  so whatever is in one is a leftover.

THE THREE RULES ("unused" = the newest change among the folder and its folders 3 levels down):
  1. A SESSION'S SCRATCH: a `scratchpad` folder under the temp folder unused for --days (3)
     goes whole.
  2. A BUILD FOLDER: a `target` folder holding cargo's CACHEDIR.TAG inside a scratchpad,
     unused for --build-hours (12), goes whole (it is compiled output; a build remakes it).
  3. A STRAY LEFTOVER: anything inside a stray folder unused for --stray-hours (1) goes whole;
     the stray folder itself goes once it is empty.
A folder in use (the session running now, a copy an employee builds) is newer than every line.

Usage:
  python tools/scratch_clean.py              dry run: lists what would go
  python tools/scratch_clean.py --apply      deletes, one ledger line in docs/history
  --quiet (one line), --days N, --build-hours N, --stray-hours N (each a number of at least 1:
  0 would empty the session running now; a smaller or unreadable number is refused),
  --root PATH and --stray PATH (the selftest's own calls only: refused from the command line, so
  no caller can aim the cleaner at another folder; the purpose audit's RED, v1.75), --selftest
Search keys: scratch clean, disk full, build folder, target folder, CACHEDIR.TAG, temp folder,
  scratchpad, private copy, the one exception, preservation law, claude_scratch
See also: hooks/preserve_guard.py EXEMPT_SCRIPTS; tools/run_all.py group "clean";
  knowledge/lessons/harness.md "A private copy grows a 2 to 3 GB build folder"
"""
import os
import shutil
import stat
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "docs", "history", "scratch_clean_runs.txt")
HEADER = "# SCRATCH CLEAN RUNS: date time | mode | scratch folders | build folders | freed GB | refused | stray N"
STRAY_NAME = "claude_scratch"


def stray_roots():
    """Every <drive>:\\claude_scratch on a local drive (fixed or removable), never a link."""
    if os.name != "nt":
        return []
    try:
        import ctypes
        kind = ctypes.windll.kernel32.GetDriveTypeW
    except (ImportError, AttributeError, OSError):
        return []
    out = []
    for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        if kind(letter + ":\\") not in (2, 3):  # DRIVE_REMOVABLE, DRIVE_FIXED
            continue
        p = letter + ":\\" + STRAY_NAME
        if os.path.isdir(p) and not is_link(p):
            out.append(p)
    return out


def temp_root():
    """Claude Code's temp folder, found the way preserve_guard.py's scratch_root() finds it."""
    for var in ("TEMP", "TMP"):
        base = os.environ.get(var)
        if base:
            return os.path.join(base, "claude")
    base = os.environ.get("LOCALAPPDATA")
    return os.path.join(base, "Temp", "claude") if base else "/tmp/claude"


def is_link(p):
    return os.path.islink(p) or (hasattr(os.path, "isjunction") and os.path.isjunction(p))


def inside(root, p):
    r = os.path.normcase(os.path.realpath(root)).rstrip("\\/")
    q = os.path.normcase(os.path.realpath(p))
    return q.startswith(r + os.sep) and q != r


# The selftest's sandbox: a folder directly inside the system temp folder whose name starts with
# this prefix (tempfile makes it). A fixed rule, never a set a caller could add a root to.
TEST_PREFIX = "scratch_clean_selftest_"


def allowed_root(root):
    """Whether `root` is one the cleaner may work inside, whoever calls it: Claude Code's temp
    folder, a claude_scratch folder at a drive's top, or inside the selftest's own sandbox (a
    caller that imported the module could otherwise pass any root to delete or run)."""
    r = os.path.normcase(os.path.realpath(root)).rstrip("\\/")
    if r == os.path.normcase(os.path.realpath(temp_root())).rstrip("\\/"):
        return True
    head, name = os.path.split(r)
    if name == STRAY_NAME and os.path.splitdrive(head)[1] in ("\\", "/"):
        return True
    tmp = os.path.normcase(os.path.realpath(tempfile.gettempdir())).rstrip("\\/")
    if not r.startswith(tmp + os.sep):
        return False
    return r[len(tmp) + 1:].split(os.sep)[0].startswith(TEST_PREFIX)


def newest(p, depth=3):
    """The newest modification time of folder p and its folders `depth` levels down."""
    best = 0.0
    try:
        best = os.stat(p).st_mtime
        if depth > 0:
            with os.scandir(p) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False):
                        best = max(best, newest(e.path, depth - 1))
    except OSError:
        pass
    return best


def walk_dirs(top, max_depth, want):
    """Folders under top (to max_depth) for which want(path, name) is true; a match is not entered."""
    out, stack = [], [(top, 0)]
    while stack:
        p, d = stack.pop()
        try:
            entries = list(os.scandir(p))
        except OSError:
            continue
        for e in entries:
            if not e.is_dir(follow_symlinks=False) or is_link(e.path):
                continue
            if want(e.path, e.name):
                out.append(e.path)
            elif d + 1 < max_depth:
                stack.append((e.path, d + 1))
    return out


def find_work(root, days, build_hours, now):
    scratches = walk_dirs(root, 3, lambda p, n: n == "scratchpad")
    cut_days, cut_build = now - days * 86400, now - build_hours * 3600
    old_scratch = [s for s in scratches if newest(s) < cut_days]
    builds = []
    for s in scratches:
        if s in old_scratch:
            continue
        for t in walk_dirs(s, 6, lambda p, n: n == "target" and os.path.isfile(os.path.join(p, "CACHEDIR.TAG"))):
            if newest(t) < cut_build:
                builds.append(t)
    return sorted(old_scratch), sorted(builds)


def find_strays(strays, stray_hours, now):
    """[(stray root, child)] for each child (folder or file) of a stray folder unused stray_hours."""
    cut = now - stray_hours * 3600
    out = []
    for r in strays:
        # only a folder NAMED claude_scratch is a stray folder, whoever passed it (the purpose audit's RED, v1.75)
        if os.path.basename(os.path.normpath(r)).lower() != STRAY_NAME:
            continue
        if is_link(r) or not os.path.isdir(r):
            continue
        try:
            kids = list(os.scandir(r))
        except OSError:
            continue
        for e in kids:
            if newest(e.path) < cut:
                out.append((r, e.path))
    return sorted(out)


def _writable_retry(func, path, *_):
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def delete(root, p):
    """Delete folder (or stray file) p whole; False (untouched) for a link, anything outside root,
    or a root that is not the cleaner's own (allowed_root)."""
    if is_link(p) or not inside(root, p) or not allowed_root(root):
        return False
    if os.path.isfile(p):
        _writable_retry(os.remove, p)
        return True
    if sys.version_info >= (3, 12):
        shutil.rmtree(p, onexc=_writable_retry)
    else:
        shutil.rmtree(p, onerror=_writable_retry)
    return True


def drop_empty_stray(r):
    """Remove a stray folder itself once empty (a non-empty folder or a link is never touched)."""
    try:
        if os.path.basename(r.rstrip("\\/")).lower() == STRAY_NAME and not is_link(r) and not os.listdir(r):
            os.rmdir(r)
            return True
    except OSError:
        pass
    return False


def _free(paths):
    """Free bytes summed over the distinct drives of paths, read at each drive's top (a path
    just deleted still counts: reading the free space through it loses what the delete freed)."""
    seen, total = set(), 0
    for p in paths:
        drive = os.path.splitdrive(os.path.realpath(p))[0]
        top = drive + os.sep if drive else os.sep
        if top.lower() in seen:
            continue
        try:
            total += shutil.disk_usage(top).free
            seen.add(top.lower())
        except OSError:
            continue
    return total


def run(root, apply, days=3, build_hours=12, quiet=False, now=None, ledger=True, strays=None, stray_hours=1):
    """strays None = every stray folder on this machine's local drives (stray_roots)."""
    now = time.time() if now is None else now
    strays = stray_roots() if strays is None else strays
    has_root = os.path.isdir(root)
    if not has_root and not strays:
        return (0, 0, 0, 0)
    old_scratch, builds = find_work(root, days, build_hours, now) if has_root else ([], [])
    stray = find_strays(strays, stray_hours, now)
    if not apply:
        if not quiet:
            for s in old_scratch:
                print("WOULD DELETE scratch (unused %d days): %s" % ((now - newest(s)) // 86400, s))
            for t in builds:
                print("WOULD DELETE build folder (unused %d h): %s" % ((now - newest(t)) // 3600, t))
            for _, p in stray:
                print("WOULD DELETE stray leftover (unused %d h): %s" % ((now - newest(p)) // 3600, p))
        print("SCRATCH CLEAN (dry run): %d scratch folders, %d build folders, %d stray leftovers would go"
              % (len(old_scratch), len(builds), len(stray)))
        return (len(old_scratch), len(builds), len(stray), 0)
    drives = ([root] if has_root else []) + [r for r in strays if os.path.isdir(r)]
    free0 = _free(drives)
    refused = 0
    for p in old_scratch + builds:
        if not delete(root, p):
            refused += 1
    for r, p in stray:
        if not delete(r, p):
            refused += 1
    for r in strays:
        if os.path.isdir(r):
            drop_empty_stray(r)
    freed = max(0, _free(drives) - free0)
    line = "%s | apply | %d | %d | %.1f | %d | stray %d" % (time.strftime("%Y-%m-%d %H:%M"), len(old_scratch), len(builds), freed / 1e9, refused, len(stray))
    if ledger:
        os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
        new = not os.path.exists(LEDGER)
        with open(LEDGER, "a", encoding="utf-8") as fh:
            if new:
                fh.write(HEADER + "\n")
            fh.write(line + "\n")
    print("SCRATCH CLEAN: %d scratch folders, %d build folders, %d stray leftovers deleted, %.1f GB freed%s"
          % (len(old_scratch), len(builds), len(stray), freed / 1e9, ", %d refused" % refused if refused else ""))
    return (len(old_scratch), len(builds), len(stray), refused)


def selftest():
    import tempfile
    fails = 0

    def check(cond, label):
        nonlocal fails
        print(("ok   " if cond else "FAIL ") + label)
        fails += 0 if cond else 1

    def make(p, files=()):
        os.makedirs(p, exist_ok=True)
        for f in files:
            with open(os.path.join(p, f), "w") as fh:
                fh.write("x")

    def age(top, secs):
        t = time.time() - secs
        for dp, dns, fns in os.walk(top, topdown=False):
            for f in fns:
                os.utime(os.path.join(dp, f), (t, t))
            os.utime(dp, (t, t))

    with tempfile.TemporaryDirectory() as other:
        make(os.path.join(other, "x"), ["y.txt"])
        check(delete(other, os.path.join(other, "x")) is False and os.path.isfile(os.path.join(other, "x", "y.txt")),
              "a root that is not the cleaner's own is refused, whoever calls delete")
    with tempfile.TemporaryDirectory(prefix=TEST_PREFIX) as tmp:
        root = os.path.join(tmp, "claude")
        old = os.path.join(root, "h1", "sess-old", "scratchpad")
        make(os.path.join(old, "job-1", "core", "target", "debug", "deps"), ["a.rlib"])
        make(os.path.join(old, "job-1", "core", "target"), ["CACHEDIR.TAG"])
        live = os.path.join(root, "h1", "sess-live", "scratchpad")
        tgt = os.path.join(live, "job-2", "core", "target")
        make(os.path.join(tgt, "debug", "deps"), ["b.rlib"])
        make(tgt, ["CACHEDIR.TAG"])
        code = os.path.join(live, "job-2", "core", "src")
        make(code, ["lib.rs"])
        fresh_tgt = os.path.join(live, "job-3", "core", "target")
        make(os.path.join(fresh_tgt, "debug"), ["c.rlib"])
        make(fresh_tgt, ["CACHEDIR.TAG"])
        plain = os.path.join(live, "job-4", "target")
        make(plain, ["notes.txt"])
        s_new = os.path.join(root, "s", "123", "scratchpad")
        make(s_new, ["x.txt"])
        age(old, 10 * 86400)
        age(tgt, 2 * 86400)
        age(plain, 2 * 86400)
        os.utime(live, None)
        n = run(root, apply=False, quiet=True, ledger=False, strays=[])
        check(n[:3] == (1, 1, 0), "the dry run finds the old scratch and the one stale build folder: %s" % (n,))
        check(os.path.isdir(old) and os.path.isdir(tgt), "the dry run deletes nothing")
        run(root, apply=True, quiet=True, ledger=False, strays=[])
        check(not os.path.exists(old), "a scratch folder unused 10 days goes whole")
        check(not os.path.exists(tgt), "a build folder unused 2 days goes")
        check(os.path.isfile(os.path.join(code, "lib.rs")), "the copy's code beside it stays")
        check(os.path.isdir(fresh_tgt), "a build folder in use stays")
        check(os.path.isdir(plain), "a folder named target without CACHEDIR.TAG stays")
        check(os.path.isdir(s_new), "a fresh scratch folder stays")
        outside = os.path.join(tmp, "outside")
        make(outside, ["keep.txt"])
        check(delete(root, outside) is False and os.path.isdir(outside), "a folder outside the temp root is refused")
        check(delete(root, root) is False, "the temp root itself is refused")
        # RULE 3, the stray folders: a test stray folder, never a real drive.
        stray = os.path.join(tmp, "drive", STRAY_NAME)
        s_old = os.path.join(stray, "iq_target")
        make(os.path.join(s_old, "debug"), ["d.rlib"])
        s_file = os.path.join(stray, "old.log")
        make(stray, ["old.log"])
        age(s_old, 3 * 3600)
        os.utime(s_file, (time.time() - 3 * 3600,) * 2)
        s_live = os.path.join(stray, "iq_tmp")
        make(s_live, ["now.txt"])
        sibling = os.path.join(tmp, "drive", "my_files")
        make(sibling, ["keep.txt"])
        age(sibling, 30 * 86400)
        n = run(os.path.join(tmp, "none"), apply=False, quiet=True, ledger=False, strays=[stray])
        check(n[:3] == (0, 0, 2), "the dry run finds the stale stray folder and file, not the one in use: %s" % (n,))
        run(os.path.join(tmp, "none"), apply=True, quiet=True, ledger=False, strays=[stray])
        check(not os.path.exists(s_old) and not os.path.exists(s_file), "a stray leftover unused 3 hours goes")
        check(os.path.isfile(os.path.join(s_live, "now.txt")), "a stray folder used now stays")
        check(os.path.isdir(sibling), "a folder beside the stray folder is never touched")
        check(delete(stray, sibling) is False, "a path outside the stray folder is refused")
        age(s_live, 3 * 3600)
        run(os.path.join(tmp, "none"), apply=True, quiet=True, ledger=False, strays=[stray])
        check(not os.path.exists(stray), "an emptied stray folder goes itself")
        other = os.path.join(tmp, "drive", "not_claude")
        make(other)
        check(drop_empty_stray(other) is False and os.path.isdir(other), "an empty folder of another name stays")
        stray2 = os.path.join(tmp, "drive2", STRAY_NAME)
        make(os.path.join(stray2, "x"), ["y.txt"])
        age(stray2, 3 * 3600)
        refused = main(["--stray", stray2, "--apply", "--stray-hours", "0"])
        check(refused == 2 and os.path.isfile(os.path.join(stray2, "x", "y.txt")),
              "the command line's --stray is refused and touches nothing")
        named = os.path.join(tmp, "drive3", "not_scratch")
        make(os.path.join(named, "x"), ["y.txt"])
        age(named, 3 * 3600)
        check(find_strays([named], 1, time.time()) == [], "a folder of another name is never a stray folder")
        rc = main(["--root", os.path.join(tmp, "none"), "--stray", stray2], testing=True)
        check(rc == 0 and os.path.isfile(os.path.join(stray2, "x", "y.txt")),
              "the command line runs (a dry run through main deletes nothing)")
        check(_free([os.path.join(tmp, "gone", "x")]) > 0, "a deleted folder's drive is still measured")
        # THE FLOOR through main: an age under 1 or not a number is refused, nothing goes
        floor_root = os.path.join(tmp, "floor")
        floor_old = os.path.join(floor_root, "h1", "sess", "scratchpad")
        make(floor_old, ["keep.txt"])
        age(floor_old, 2 * 3600)
        for bad in (["--days", "0"], ["--build-hours", "0.5"], ["--stray-hours", "-1"],
                    ["--days", "nan"], ["--days", "x"], ["--days"]):
            rc = main(["--root", floor_root, "--stray", stray2, "--apply", "--quiet"] + bad, testing=True)
            check(rc == 2 and os.path.isfile(os.path.join(floor_old, "keep.txt")),
                  "%s is refused and deletes nothing" % " ".join(bad))
        rc = main(["--root", floor_root, "--stray", stray2, "--quiet", "--days", "1",
                   "--stray-hours", "1"], testing=True)
        check(rc == 0 and os.path.isfile(os.path.join(floor_old, "keep.txt")),
              "the floor itself (1) runs (a dry run through main)")
    print("scratch_clean selftest: %d failed" % fails)
    return 1 if fails else 0


def main(argv, testing=False):
    if "--selftest" in argv:
        return selftest()
    if not testing and ("--root" in argv or "--stray" in argv):
        print("SCRATCH CLEAN: refused, --root and --stray are for the selftest only "
              "(the cleaner works on Claude Code's temp folder and the drives' claude_scratch folders)")
        return 2

    # THE FLOOR: --days 0 --apply would take the live sessions' scratch and every private copy;
    # each age is at least 1 (a day, or an hour), or the run is refused
    ages = {}
    for flag, default in (("--days", 3), ("--build-hours", 12), ("--stray-hours", 1)):
        if flag not in argv:
            ages[flag] = default
            continue
        try:
            ages[flag] = float(argv[argv.index(flag) + 1])
        except (IndexError, ValueError):
            ages[flag] = None
        if ages[flag] is None or not ages[flag] >= 1:
            print("SCRATCH CLEAN: refused, %s needs a number of at least 1 (0 would take folders "
                  "in use now)" % flag)
            return 2

    root = argv[argv.index("--root") + 1] if "--root" in argv else temp_root()
    if "--stray" in argv:
        strays = [argv[argv.index("--stray") + 1]]
    else:
        strays = [] if "--root" in argv else None  # a test root never scans the real drives
    run(root, apply="--apply" in argv, days=ages["--days"], build_hours=ages["--build-hours"],
        quiet="--quiet" in argv, strays=strays, stray_hours=ages["--stray-hours"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
