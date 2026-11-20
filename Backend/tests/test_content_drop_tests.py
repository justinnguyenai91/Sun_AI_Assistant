# -*- coding: utf-8 -*-
"""Tests for Tools/content_drop_tests.sh on small simulated git repos.

Each case builds a throwaway git repo (mktemp) with hand-written fake
test files that print DAT / HONG lines, then runs the script against it.
Nothing here depends on the Sun repo: no fixture, no product import.

Run: python tests/test_content_drop_tests.py (from Backend).
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SCRIPT = os.path.join(REPO_ROOT, "Tools", "content_drop_tests.sh")

OK = 0
BAD = 0


def check(name, cond, detail=""):
    global OK, BAD
    if cond:
        OK += 1
    else:
        BAD += 1
        print("SAI: %s %s" % (name, detail))


def run_git(repo, *args):
    result = subprocess.run(["git"] + list(args), cwd=repo,
                            capture_output=True, text=True)
    assert result.returncode == 0, (args, result.stdout, result.stderr)
    return result.stdout.strip()


# A fake test file: MODE "pass" prints DAT, MODE "fail" prints one SAI
# line and HONG. The "# sim <version>" comment line and the MODE line are
# independent lines, so a V1 commit (comment only) cherry-picks cleanly
# onto a tip that only changed MODE.
SIM_FILE = """# sim {version}
import sys
MODE = "{mode}"
if MODE == "pass":
    print("DAT - 0 loi / 1 ca")
else:
    print("SAI: sim fail detail")
    print("HONG - 1 loi / 1 ca")
    sys.exit(1)
"""


def write(repo, relpath, content):
    path = os.path.join(repo, relpath)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)


def commit(repo, message):
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", message)
    return run_git(repo, "rev-parse", "HEAD")


def make_repo():
    repo = tempfile.mkdtemp(prefix="content_drop_sim_")
    run_git(repo, "init", "-q")
    run_git(repo, "config", "user.email", "sim@example.com")
    run_git(repo, "config", "user.name", "sim")
    return repo


def run_script(repo, target, ref, from_commit):
    return subprocess.run(
        [SCRIPT, target, ref, "--tu", from_commit, "--py", sys.executable],
        cwd=repo, capture_output=True, text=True)


def summary_counts(output):
    match = re.search(
        r"CONTENT_DROP_TESTS target=\S+ versions=(\d+) pass=(\d+) "
        r"red=(\d+) superseded=(\d+) held=(\d+) DROPPED=(\d+) ABSENT=(\d+)",
        output)
    assert match, output
    return [int(group) for group in match.groups()]


def short(commit):
    return commit[:7]


def case_cherry_pick_drop():
    # (a) V1 -> V2, target has V1, cherry-pick of V1 lands after V2.
    # The cherry-pick re-applies V1's comment-only diff, so its patch-id
    # equals V1's and it must not count as a superseding commit. Both the
    # V2 blob and the cherry-picked blob are red and unheld, so both drop.
    repo = make_repo()
    try:
        rel = "Backend/tests/test_e700_sim.py"
        keep = "Backend/tests/test_e700_keep.py"
        write(repo, rel, SIM_FILE.format(version="v0", mode="pass"))
        write(repo, keep, SIM_FILE.format(version="keep", mode="pass"))
        root = commit(repo, "sim root")
        write(repo, rel, SIM_FILE.format(version="v1", mode="pass"))
        v1 = commit(repo, "sim v1")
        write(repo, rel, SIM_FILE.format(version="v0", mode="fail"))
        v2 = commit(repo, "sim v2")
        run_git(repo, "cherry-pick", v1)
        tip = run_git(repo, "rev-parse", "HEAD")
        result = run_script(repo, v1, tip, root)
        counts = summary_counts(result.stdout)
        check("cherry-pick: exit 1", result.returncode == 1, result.stdout)
        check("cherry-pick: counts", counts == [2, 0, 2, 0, 0, 2, 0], result.stdout)
        check("cherry-pick: V2 dropped", short(v2) in result.stdout, result.stdout)
    finally:
        shutil.rmtree(repo, ignore_errors=True)


def case_superseded():
    # (b) V1 -> V2 is a genuine change and the target already has V2:
    # V1 is SUPERSEDED and must not run.
    repo = make_repo()
    try:
        rel = "Backend/tests/test_e701_sim.py"
        keep = "Backend/tests/test_e701_keep.py"
        write(repo, rel, SIM_FILE.format(version="v0", mode="pass"))
        write(repo, keep, SIM_FILE.format(version="keep", mode="pass"))
        root = commit(repo, "sim root")
        write(repo, rel, SIM_FILE.format(version="v1", mode="pass"))
        commit(repo, "sim v1")
        write(repo, rel, SIM_FILE.format(version="v1", mode="fail"))
        v2 = commit(repo, "sim v2")
        result = run_script(repo, v2, v2, root)
        counts = summary_counts(result.stdout)
        check("superseded: exit 0", result.returncode == 0, result.stdout)
        check("superseded: counts", counts == [1, 0, 0, 1, 0, 0, 0], result.stdout)
        check("superseded: line", "SUPERSEDED" in result.stdout, result.stdout)
    finally:
        shutil.rmtree(repo, ignore_errors=True)


def case_held():
    # (c) A red version whose commit is in Tools/content_drop_hold.txt
    # is HELD, not DROPPED.
    repo = make_repo()
    try:
        rel = "Backend/tests/test_e702_sim.py"
        keep = "Backend/tests/test_e702_keep.py"
        write(repo, rel, SIM_FILE.format(version="v0", mode="pass"))
        write(repo, keep, SIM_FILE.format(version="keep", mode="pass"))
        root = commit(repo, "sim root")
        write(repo, rel, SIM_FILE.format(version="v1", mode="pass"))
        v1 = commit(repo, "sim v1")
        write(repo, rel, SIM_FILE.format(version="v1", mode="fail"))
        v2 = commit(repo, "sim v2")
        write(repo, "Tools/content_drop_hold.txt",
              "%s simulated hold reason\n" % v2)
        result = run_script(repo, v1, v2, root)
        counts = summary_counts(result.stdout)
        check("held: exit 0", result.returncode == 0, result.stdout)
        check("held: counts", counts == [1, 0, 1, 0, 1, 0, 0], result.stdout)
        check("held: line", "HELD" in result.stdout, result.stdout)
    finally:
        shutil.rmtree(repo, ignore_errors=True)


def case_absent():
    # (d) A version of a file that does not exist on the target is ABSENT
    # and is never run.
    repo = make_repo()
    try:
        keep = "Backend/tests/test_e703_keep.py"
        write(repo, keep, SIM_FILE.format(version="keep", mode="pass"))
        root = commit(repo, "sim root")
        write(repo, "Backend/tests/test_e703_sim.py",
              SIM_FILE.format(version="v0", mode="fail"))
        added = commit(repo, "sim add")
        result = run_script(repo, root, added, root)
        counts = summary_counts(result.stdout)
        check("absent: exit 0", result.returncode == 0, result.stdout)
        check("absent: counts", counts == [1, 0, 0, 0, 0, 0, 1], result.stdout)
        check("absent: line", "ABSENT" in result.stdout, result.stdout)
    finally:
        shutil.rmtree(repo, ignore_errors=True)


check("script exists", os.path.isfile(SCRIPT), SCRIPT)
case_cherry_pick_drop()
case_superseded()
case_held()
case_absent()
print("DAT - 0 loi / %d ca" % OK if BAD == 0 else "HONG - %d loi / %d ca" % (BAD, OK + BAD))
sys.exit(1 if BAD else 0)
