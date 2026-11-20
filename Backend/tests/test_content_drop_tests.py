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
SCRIPT = os.environ.get(
    "CONTENT_DROP_TESTS_SCRIPT",
    os.path.join(REPO_ROOT, "Tools", "content_drop_tests.sh"))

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


def run_script_ngay(repo, target, ref, tu_ngay):
    return subprocess.run(
        [SCRIPT, target, ref, "--tu-ngay", tu_ngay, "--py", sys.executable],
        cwd=repo, capture_output=True, text=True)


def commit_dated(repo, message, date):
    env = dict(os.environ)
    env["GIT_AUTHOR_DATE"] = date
    env["GIT_COMMITTER_DATE"] = date
    run_git(repo, "add", "-A")
    result = subprocess.run(["git", "commit", "-q", "-m", message],
                            cwd=repo, env=env, capture_output=True, text=True)
    assert result.returncode == 0, (result.stdout, result.stderr)
    return run_git(repo, "rev-parse", "HEAD")


def summary_field(output, name):
    match = re.search(r"%s=(\d+)" % name, output)
    assert match, output
    return int(match.group(1))


def summary_counts(output):
    # Field order per GS E832: versions, pass, red, superseded, held,
    # DROPPED, ABSENT (ABSENT is the trailing compatibility field).
    assert "CONTENT_DROP_TESTS target=" in output, output
    return [summary_field(output, name) for name in
            ("versions", "pass", "red", "superseded", "held",
             "DROPPED", "ABSENT")]


def summary_from(output):
    match = re.search(r"CONTENT_DROP_TESTS target=\S+ from=(\S+)", output)
    assert match, output
    return match.group(1)


def summary_absent_unheld(output):
    match = re.search(r"absent_unheld=(\d+)", output)
    assert match, output
    return int(match.group(1))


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


def case_merge_drop():
    # (e) V1 -> V2 on the lane branch; the integration branch has V1; a
    # MERGE commit into integration (merging the lane tip) lands after V2
    # and its merged blob is new, not an older blob, so only the
    # non-merge rule can block it as a superseding candidate. V2 must be
    # DROPPED. Mutation: allow merge commits as C -> V2 is superseded
    # and this case fails.
    repo = make_repo()
    try:
        rel = "Backend/tests/test_e704_sim.py"
        keep = "Backend/tests/test_e704_keep.py"
        write(repo, rel, SIM_FILE.format(version="v0", mode="pass"))
        write(repo, keep, SIM_FILE.format(version="keep", mode="pass"))
        root = commit(repo, "sim root")
        write(repo, rel, SIM_FILE.format(version="v1", mode="pass"))
        v1 = commit(repo, "sim v1")
        write(repo, rel, SIM_FILE.format(version="v1", mode="fail"))
        v2 = commit(repo, "sim v2")
        lane = run_git(repo, "rev-parse", "--abbrev-ref", "HEAD")
        run_git(repo, "checkout", "-b", "integ", v1)
        write(repo, rel, SIM_FILE.format(version="v2", mode="pass"))
        commit(repo, "sim integ v2")
        run_git(repo, "merge", "--no-ff", "-m", "sim merge lane", lane)
        tip = run_git(repo, "rev-parse", "HEAD")
        result = run_script(repo, tip, tip, root)
        counts = summary_counts(result.stdout)
        check("merge: exit 1", result.returncode == 1, result.stdout)
        check("merge: counts", counts == [3, 2, 1, 0, 0, 1, 0], result.stdout)
        check("merge: V2 dropped",
              ("DROPPED %s" % short(v2)) in result.stdout, result.stdout)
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


def case_revert_drop():
    # (f) V1 -> V2, then an ordinary commit reverts the file to the V1
    # blob, and that revert tip is the target. The revert blob equals an
    # older blob (V1, before V2), so it must not count as a superseding
    # candidate and V2 must be DROPPED. Mutation: drop the older-blob
    # condition -> V2 is superseded and this case fails.
    repo = make_repo()
    try:
        rel = "Backend/tests/test_e705_sim.py"
        keep = "Backend/tests/test_e705_keep.py"
        write(repo, rel, SIM_FILE.format(version="v0", mode="pass"))
        write(repo, keep, SIM_FILE.format(version="keep", mode="pass"))
        root = commit(repo, "sim root")
        write(repo, rel, SIM_FILE.format(version="v1", mode="pass"))
        v1 = commit(repo, "sim v1")
        write(repo, rel, SIM_FILE.format(version="v1", mode="fail"))
        v2 = commit(repo, "sim v2")
        write(repo, rel, SIM_FILE.format(version="v1", mode="pass"))
        tip = commit(repo, "sim revert to v1")
        result = run_script(repo, tip, tip, root)
        counts = summary_counts(result.stdout)
        check("revert: exit 1", result.returncode == 1, result.stdout)
        check("revert: counts", counts == [1, 0, 1, 0, 0, 1, 0], result.stdout)
        check("revert: V2 dropped",
              ("DROPPED %s" % short(v2)) in result.stdout, result.stdout)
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
    # and is never run. Per GS E832 an added file that no later commit
    # deletes is ABSENT_DROPPED and counts toward DROPPED (exit 1);
    # the pre-E832 expectations (exit 0, DROPPED 0) are superseded.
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
        check("absent: exit 1", result.returncode == 1, result.stdout)
        check("absent: counts", counts == [1, 0, 0, 0, 0, 1, 1], result.stdout)
        check("absent: line",
              ("ABSENT-DROPPED %s" % short(added)) in result.stdout,
              result.stdout)
    finally:
        shutil.rmtree(repo, ignore_errors=True)


def case_absent_held():
    # (g) Two versions of files that do not exist on the target: one
    # whose commit is in the hold file is ABSENT-HELD, the other is
    # ABSENT-DROPPED with its one-line commit subject (GS E832: it
    # counts toward DROPPED, so exit is 1; the pre-E832 exit 0 and
    # DROPPED 0 expectations are superseded). Summary adds
    # absent_unheld=1.
    repo = make_repo()
    try:
        keep = "Backend/tests/test_e706_keep.py"
        write(repo, keep, SIM_FILE.format(version="keep", mode="pass"))
        root = commit(repo, "sim root")
        write(repo, "Backend/tests/test_e706_sim.py",
              SIM_FILE.format(version="v0", mode="fail"))
        held_commit = commit(repo, "sim add held")
        write(repo, "Backend/tests/test_e707_sim.py",
              SIM_FILE.format(version="v1", mode="fail"))
        unheld_commit = commit(repo, "sim add unheld")
        write(repo, "Tools/content_drop_hold.txt",
              "%s simulated hold reason\n" % held_commit)
        result = run_script(repo, root, unheld_commit, root)
        counts = summary_counts(result.stdout)
        check("absent-held: exit 1", result.returncode == 1, result.stdout)
        check("absent-held: counts", counts == [2, 0, 0, 0, 0, 1, 2],
              result.stdout)
        check("absent-held: unheld",
              summary_absent_unheld(result.stdout) == 1, result.stdout)
        check("absent-held: held line",
              ("ABSENT-HELD %s" % short(held_commit)) in result.stdout,
              result.stdout)
        check("absent-held: unheld line",
              ("ABSENT-DROPPED %s Backend/tests/test_e707_sim.py sim add unheld"
               % short(unheld_commit)) in result.stdout, result.stdout)
    finally:
        shutil.rmtree(repo, ignore_errors=True)


def case_non_e_name_drop():
    # E832 (a) A test file whose name does not match test_e[6-9]*.py is
    # still a version source: V1 -> V2, the target has V1, V2 is red and
    # unheld, so V2 is DROPPED. Mutation (i): restoring the e[6-9] name
    # filter makes this case fail (the file is never enumerated).
    repo = make_repo()
    try:
        rel = "Backend/tests/test_b53x_sim.py"
        keep = "Backend/tests/test_b53x_keep.py"
        write(repo, rel, SIM_FILE.format(version="v0", mode="pass"))
        write(repo, keep, SIM_FILE.format(version="keep", mode="pass"))
        root = commit(repo, "sim root")
        write(repo, rel, SIM_FILE.format(version="v1", mode="pass"))
        v1 = commit(repo, "sim v1")
        write(repo, rel, SIM_FILE.format(version="v1", mode="fail"))
        v2 = commit(repo, "sim v2")
        result = run_script(repo, v1, v2, root)
        counts = summary_counts(result.stdout)
        check("non-e-name: exit 1", result.returncode == 1, result.stdout)
        check("non-e-name: counts", counts == [1, 0, 1, 0, 0, 1, 0],
              result.stdout)
        check("non-e-name: rot line",
              ("%s | sim v2 | %s | RED | 1" % (short(v2), rel))
              in result.stdout, result.stdout)
    finally:
        shutil.rmtree(repo, ignore_errors=True)


def case_absent_dropped_new():
    # E832 (b) A commit adds a brand-new test file that does not exist
    # on the target and no later commit deletes it: ABSENT_DROPPED,
    # counted in DROPPED, exit 1. Mutation (ii): not counting
    # ABSENT_DROPPED in DROPPED makes this case fail.
    repo = make_repo()
    try:
        keep = "Backend/tests/test_e709_keep.py"
        write(repo, keep, SIM_FILE.format(version="keep", mode="pass"))
        root = commit(repo, "sim root")
        write(repo, "Backend/tests/test_e709_sim.py",
              SIM_FILE.format(version="v0", mode="fail"))
        added = commit(repo, "sim add new test")
        result = run_script(repo, root, added, root)
        counts = summary_counts(result.stdout)
        check("absent-dropped: exit 1", result.returncode == 1,
              result.stdout)
        check("absent-dropped: counts", counts == [1, 0, 0, 0, 0, 1, 1],
              result.stdout)
        check("absent-dropped: fields",
              summary_field(result.stdout, "absent_dropped") == 1
              and summary_field(result.stdout, "absent_deleted") == 0,
              result.stdout)
        check("absent-dropped: rot line",
              ("%s | sim add new test | Backend/tests/test_e709_sim.py"
               " | ABSENT | 1" % short(added)) in result.stdout,
              result.stdout)
    finally:
        shutil.rmtree(repo, ignore_errors=True)


def case_absent_deleted_new():
    # E832 (c) A commit adds a test file and a later commit deletes it:
    # ABSENT_DELETED, not counted, exit 0. Mutation (iii): dropping the
    # deletion check makes this case fail (ABSENT_DROPPED, exit 1).
    repo = make_repo()
    try:
        keep = "Backend/tests/test_e710_keep.py"
        write(repo, keep, SIM_FILE.format(version="keep", mode="pass"))
        root = commit(repo, "sim root")
        rel = "Backend/tests/test_e710_sim.py"
        write(repo, rel, SIM_FILE.format(version="v0", mode="fail"))
        commit(repo, "sim add then delete")
        run_git(repo, "rm", "-q", rel)
        deleted = commit(repo, "sim delete file")
        result = run_script(repo, root, deleted, root)
        counts = summary_counts(result.stdout)
        check("absent-deleted: exit 0", result.returncode == 0,
              result.stdout)
        check("absent-deleted: counts", counts == [1, 0, 0, 0, 0, 0, 1],
              result.stdout)
        check("absent-deleted: fields",
              summary_field(result.stdout, "absent_deleted") == 1
              and summary_field(result.stdout, "absent_dropped") == 0,
              result.stdout)
        check("absent-deleted: line", "ABSENT-DELETED" in result.stdout,
              result.stdout)
    finally:
        shutil.rmtree(repo, ignore_errors=True)


def case_tu_ngay():
    # E832 (d) --tu-ngay excludes commits before the given date: the
    # 2026-11-12 change is outside the range when --tu-ngay is
    # 2026-11-15, so nothing is a version and nothing drops; the same
    # history run with --tu at the root drops the pre-date change.
    repo = make_repo()
    try:
        rel = "Backend/tests/test_e708_sim.py"
        keep = "Backend/tests/test_e708_keep.py"
        write(repo, rel, SIM_FILE.format(version="v0", mode="pass"))
        write(repo, keep, SIM_FILE.format(version="keep", mode="pass"))
        root = commit_dated(repo, "sim root", "2026-11-10T10:00:00+00:00")
        write(repo, rel, SIM_FILE.format(version="v1", mode="fail"))
        commit_dated(repo, "sim old change", "2026-11-12T10:00:00+00:00")
        write(repo, keep, SIM_FILE.format(version="keep2", mode="pass"))
        later = commit_dated(repo, "sim later keep",
                             "2026-11-16T10:00:00+00:00")
        dated = run_script_ngay(repo, root, later, "2026-11-15")
        counts = summary_counts(dated.stdout)
        check("tu-ngay: exit 0", dated.returncode == 0, dated.stdout)
        check("tu-ngay: counts", counts == [0, 0, 0, 0, 0, 0, 0],
              dated.stdout)
        check("tu-ngay: from is first commit on or after the date",
              summary_from(dated.stdout) == short(later), dated.stdout)
        control = run_script(repo, root, later, root)
        counts = summary_counts(control.stdout)
        check("tu-ngay: control exit 1", control.returncode == 1,
              control.stdout)
        check("tu-ngay: control counts", counts == [2, 1, 1, 0, 0, 1, 0],
              control.stdout)
    finally:
        shutil.rmtree(repo, ignore_errors=True)


def case_mixed_commit():
    # E832 (e) Miniature of c8bce0ce: one commit changes a code file,
    # adds a new test file, and changes another test file. Both test
    # files are caught: the changed one runs red and drops, the added
    # one is ABSENT_DROPPED. Mutation (i): restoring the e[6-9] name
    # filter makes this case fail (neither file name matches).
    repo = make_repo()
    try:
        code = "Backend/code_sim.py"
        changed = "Backend/tests/test_b53y_sim.py"
        added_rel = "Backend/tests/test_e312_sim.py"
        keep = "Backend/tests/test_e312_keep.py"
        write(repo, code, "CODE = 0\n")
        write(repo, changed, SIM_FILE.format(version="v0", mode="pass"))
        write(repo, keep, SIM_FILE.format(version="keep", mode="pass"))
        root = commit(repo, "sim root")
        write(repo, code, "CODE = 1\n")
        write(repo, changed, SIM_FILE.format(version="v1", mode="fail"))
        write(repo, added_rel, SIM_FILE.format(version="v0", mode="pass"))
        mixed = commit(repo, "sim mixed change")
        result = run_script(repo, root, mixed, root)
        counts = summary_counts(result.stdout)
        check("mixed: exit 1", result.returncode == 1, result.stdout)
        check("mixed: counts", counts == [2, 0, 1, 0, 0, 2, 1],
              result.stdout)
        check("mixed: changed file dropped",
              ("DROPPED %s %s" % (short(mixed), changed)) in result.stdout,
              result.stdout)
        check("mixed: added file absent-dropped",
              ("ABSENT-DROPPED %s %s" % (short(mixed), added_rel))
              in result.stdout, result.stdout)
        check("mixed: rot lines",
              ("| %s | RED |" % changed) in result.stdout
              and ("| %s | ABSENT |" % added_rel) in result.stdout,
              result.stdout)
    finally:
        shutil.rmtree(repo, ignore_errors=True)


def case_superseded_later_edit():
    # E840 (a) The version runs red on the target, and a later commit
    # on the way to the target edits exactly its test file with a new
    # blob: SUPERSEDED_LATER with by=<later short>, not DROPPED,
    # exit 0. The later commit is not on the ref path (the ref stops
    # at the version commit), so the V1 pass-based SUPERSEDED cannot
    # fire first.
    repo = make_repo()
    try:
        rel = "Backend/tests/test_e840a_sim.py"
        keep = "Backend/tests/test_e840a_keep.py"
        write(repo, rel, SIM_FILE.format(version="v0", mode="pass"))
        write(repo, keep, SIM_FILE.format(version="keep", mode="pass"))
        root = commit(repo, "sim root")
        write(repo, rel, SIM_FILE.format(version="v1", mode="fail"))
        ver = commit(repo, "sim v1")
        write(repo, rel, SIM_FILE.format(version="v2", mode="pass"))
        later = commit(repo, "sim v2")
        result = run_script(repo, later, ver, root)
        counts = summary_counts(result.stdout)
        check("later-edit: exit 0", result.returncode == 0, result.stdout)
        check("later-edit: counts", counts == [1, 0, 1, 0, 0, 0, 0],
              result.stdout)
        check("later-edit: field",
              summary_field(result.stdout, "superseded_later") == 1,
              result.stdout)
        check("later-edit: line",
              ("SUPERSEDED_LATER %s %s by=%s"
               % (short(ver), rel, short(later))) in result.stdout,
              result.stdout)
        check("later-edit: not dropped",
              ("DROPPED %s" % short(ver)) not in result.stdout,
              result.stdout)
    finally:
        shutil.rmtree(repo, ignore_errors=True)


def case_superseded_later_app_only():
    # E840 (b) The E619 trap: after the version commit, the only new
    # change on the way to the target is an app-file edit; the test
    # file's one later touch is a revert to its pre-version blob (old
    # content, not a new version). The version still runs red on the
    # target and stays DROPPED. Mutation (i): treating any later
    # commit (app edits included) as superseding makes this case fail.
    repo = make_repo()
    try:
        rel = "Backend/tests/test_e840b_sim.py"
        keep = "Backend/tests/test_e840b_keep.py"
        app = "Backend/code_sim.py"
        write(repo, rel, SIM_FILE.format(version="v0", mode="pass"))
        write(repo, keep, SIM_FILE.format(version="keep", mode="pass"))
        write(repo, app, "CODE = 0\n")
        root = commit(repo, "sim root")
        write(repo, rel, SIM_FILE.format(version="v1", mode="fail"))
        ver = commit(repo, "sim v1")
        write(repo, rel, SIM_FILE.format(version="v0", mode="pass"))
        commit(repo, "sim revert test file")
        write(repo, app, "CODE = 1\n")
        tip = commit(repo, "sim app only")
        result = run_script(repo, tip, ver, root)
        counts = summary_counts(result.stdout)
        check("later-app: exit 1", result.returncode == 1, result.stdout)
        check("later-app: counts", counts == [1, 0, 1, 0, 0, 1, 0],
              result.stdout)
        check("later-app: field",
              summary_field(result.stdout, "superseded_later") == 0,
              result.stdout)
        check("later-app: dropped line",
              ("DROPPED %s %s" % (short(ver), rel)) in result.stdout,
              result.stdout)
        check("later-app: no later line",
              "SUPERSEDED_LATER " not in result.stdout, result.stdout)
    finally:
        shutil.rmtree(repo, ignore_errors=True)


def case_superseded_later_same_blob():
    # E840 (c) The file is edited after the version commit but the
    # final edit returns it to exactly the version blob, and that tip
    # is the target: the target blob equals the version blob, so the
    # version is not listed at all (the V1 skip), exactly as if the
    # later edits had never happened. The intermediate version runs
    # and passes on the target; nothing is SUPERSEDED_LATER.
    repo = make_repo()
    try:
        rel = "Backend/tests/test_e840c_sim.py"
        keep = "Backend/tests/test_e840c_keep.py"
        write(repo, rel, SIM_FILE.format(version="v0", mode="pass"))
        write(repo, keep, SIM_FILE.format(version="keep", mode="pass"))
        root = commit(repo, "sim root")
        write(repo, rel, SIM_FILE.format(version="v1", mode="fail"))
        commit(repo, "sim v1")
        write(repo, rel, SIM_FILE.format(version="v2", mode="pass"))
        commit(repo, "sim v2")
        write(repo, rel, SIM_FILE.format(version="v1", mode="fail"))
        tip = commit(repo, "sim back to v1")
        result = run_script(repo, tip, tip, root)
        counts = summary_counts(result.stdout)
        check("later-same-blob: exit 0", result.returncode == 0,
              result.stdout)
        check("later-same-blob: counts", counts == [1, 1, 0, 0, 0, 0, 0],
              result.stdout)
        check("later-same-blob: field",
              summary_field(result.stdout, "superseded_later") == 0,
              result.stdout)
        check("later-same-blob: no later line",
              "SUPERSEDED_LATER " not in result.stdout, result.stdout)
    finally:
        shutil.rmtree(repo, ignore_errors=True)


def case_superseded_later_summary():
    # E840 (d) One run with one SUPERSEDED_LATER version and one
    # DROPPED version: the summary counts superseded_later=1 and
    # DROPPED=1 (the superseded-later version is not in DROPPED).
    # Mutation (ii): counting superseded-later versions in DROPPED
    # makes this case fail.
    repo = make_repo()
    try:
        rel1 = "Backend/tests/test_e840d_one.py"
        rel2 = "Backend/tests/test_e840d_two.py"
        keep = "Backend/tests/test_e840d_keep.py"
        write(repo, rel1, SIM_FILE.format(version="one0", mode="pass"))
        write(repo, rel2, SIM_FILE.format(version="two0", mode="pass"))
        write(repo, keep, SIM_FILE.format(version="keep", mode="pass"))
        root = commit(repo, "sim root")
        write(repo, rel1, SIM_FILE.format(version="one1", mode="fail"))
        ver1 = commit(repo, "sim one v1")
        write(repo, rel2, SIM_FILE.format(version="two1", mode="fail"))
        ver2 = commit(repo, "sim two v1")
        write(repo, rel2, SIM_FILE.format(version="two0", mode="pass"))
        commit(repo, "sim two revert")
        write(repo, rel1, SIM_FILE.format(version="one2", mode="pass"))
        later1 = commit(repo, "sim one v2")
        result = run_script(repo, later1, ver2, root)
        counts = summary_counts(result.stdout)
        check("later-summary: exit 1", result.returncode == 1,
              result.stdout)
        check("later-summary: counts", counts == [2, 0, 2, 0, 0, 1, 0],
              result.stdout)
        check("later-summary: field",
              summary_field(result.stdout, "superseded_later") == 1,
              result.stdout)
        check("later-summary: later line",
              ("SUPERSEDED_LATER %s %s by=%s"
               % (short(ver1), rel1, short(later1))) in result.stdout,
              result.stdout)
        check("later-summary: dropped line",
              ("DROPPED %s %s" % (short(ver2), rel2)) in result.stdout,
              result.stdout)
    finally:
        shutil.rmtree(repo, ignore_errors=True)


check("script exists", os.path.isfile(SCRIPT), SCRIPT)
case_cherry_pick_drop()
case_merge_drop()
case_superseded()
case_revert_drop()
case_held()
case_absent()
case_absent_held()
case_non_e_name_drop()
case_absent_dropped_new()
case_absent_deleted_new()
case_tu_ngay()
case_mixed_commit()
case_superseded_later_edit()
case_superseded_later_app_only()
case_superseded_later_same_blob()
case_superseded_later_summary()
print("DAT - 0 loi / %d ca" % OK if BAD == 0 else "HONG - %d loi / %d ca" % (BAD, OK + BAD))
sys.exit(1 if BAD else 0)
