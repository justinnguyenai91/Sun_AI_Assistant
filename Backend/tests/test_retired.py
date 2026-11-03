# -*- coding: utf-8 -*-
"""Gate F of 1B: retired suites (tests/retired.txt) are not run, files are kept, a broken list is red.

Zero Groq / MES / DB / Redis. Cases:
  R1 a valid line retires its suite; other suites are kept
  R2 bad field count / bad date / duplicate -> error (run red)
  R3 a file matching no suite -> warning only, retires nothing
  R4 the real tests/retired.txt: 0 errors, 0 warnings, every retired file still exists on disk
  R5 the real list never retires a guard suite (data, tools, number check, permissions, leaks)
  R6 main(): retired suite not run, listed under RETIRED; --chi still runs it
  M  mutations: drop_retired keeps everything / errors ignored -> named cases go red
Run: python tests/test_retired.py (from Backend, venv python). Last line "DAT — 0 loi / N ca"."""
import io
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import run_all as ra  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


UNIT = [("A suite", ["tests/test_a.py"], ""), ("B suite", ["tests/test_b.py"], ""), ("C suite", ["tests/test_c.py"], "")]
TMP = tempfile.mkdtemp(prefix="retired_")


def write(text):
    p = os.path.join(TMP, "retired.txt")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)
    return p


# R1
e, err, unk = ra.read_retired(write("# comment\n\ntest_a | old route | 1B.5 | 2026-11-04\n"), UNIT)
kept, gone = ra.drop_retired(UNIT, e)
check("R1_entry", list(e) == ["test_a"] and e["test_a"]["reason"] == "old route", str(e))
check("R1_dropped", [u[0] for u in gone] == ["A suite"] and [u[0] for u in kept] == ["B suite", "C suite"])
check("R1_no_errors", err == [] and unk == [], "%s %s" % (err, unk))

# R2
_, err, _ = ra.read_retired(write("test_a | reason | 1B.5\n"), UNIT)
check("R2_field_count", len(err) == 1, str(err))
_, err, _ = ra.read_retired(write("test_a | reason | 1B.5 | 04/11/2026\n"), UNIT)
check("R2_bad_date", len(err) == 1, str(err))
_, err, _ = ra.read_retired(write("test_a | r | t | 2026-11-04\ntests/test_a.py | r | t | 2026-11-04\n"), UNIT)
check("R2_duplicate", len(err) == 1, str(err))
_, err, _ = ra.read_retired(write("test_a |  | t | 2026-11-04\n"), UNIT)
check("R2_empty_field", len(err) == 1, str(err))

# R3
e, err, unk = ra.read_retired(write("test_zz | r | t | 2026-11-04\n"), UNIT)
check("R3_unknown_warning", e == {} and err == [] and len(unk) == 1, "%s %s %s" % (e, err, unk))
check("R3_retires_nothing", len(ra.drop_retired(UNIT, e)[0]) == 3)
e, err, unk = ra.read_retired(os.path.join(TMP, "missing.txt"), UNIT)
check("R3_missing_file", (e, err, unk) == ({}, [], []))

# R4
real, err, unk = ra.read_retired()
check("R4_real_no_errors", err == [] and unk == [], "%s %s" % (err[:3], unk[:3]))
check("R4_real_nonempty", len(real) > 0, str(len(real)))
missing = [f for f in real if not os.path.exists(os.path.join(HERE, f + ".py"))]
check("R4_files_kept", not missing, str(missing))

# R5: guard suites stay in the run (migrated to a fake selector plan instead)
GUARDS = ("test_bai54", "test_b62d", "test_b68", "test_b102", "test_b93", "test_kiem_so", "test_kiem_bi_mat", "test_b111",
          "test_bai56", "test_43_fix_l2", "test_rv_43_FIX_L2", "test_1b")
check("R5_no_guard_retired", not [f for f in real if f.startswith(GUARDS)], str([f for f in real if f.startswith(GUARDS)]))

# R6: main() on a fake UNIT
_saved = (ra.UNIT, ra.RETIRED_FILE, ra.run_unit, ra._don_container_cu, ra._sun_test_containers, ra.CACH_LY_FILE)
RAN = []


def _fake_run_unit(unit, workers=None, timeouts=None, thuan=None, **k):
    RAN.append([u[0] for u in unit])
    return [{"title": u[0], "ok": True, "score": "DAT", "secs": 0.0} for u in unit]


def run_main(argv, retired_text):
    RAN.clear()
    ra.UNIT, ra.RETIRED_FILE = UNIT, write(retired_text)
    ra.run_unit, ra._don_container_cu, ra._sun_test_containers = _fake_run_unit, lambda: [], lambda: set()
    ra.CACH_LY_FILE = os.path.join(TMP, "no_quarantine.txt")
    out, old_out, old_argv = io.StringIO(), sys.stdout, sys.argv
    sys.stdout, sys.argv = out, ["run_all.py"] + argv
    try:
        rc = ra.main()
    finally:
        sys.stdout, sys.argv = old_out, old_argv
        ra.UNIT, ra.RETIRED_FILE, ra.run_unit, ra._don_container_cu, ra._sun_test_containers, ra.CACH_LY_FILE = _saved
    return rc, out.getvalue()


rc, out = run_main([], "test_b | old route | 1B.5 | 2026-11-04\n")
check("R6_not_run", RAN == [["A suite", "C suite"]], str(RAN))
check("R6_listed", "RETIRED: 1 suites" in out and "B suite" in out and "old route" in out, out[-400:])
check("R6_green", rc == 0, str(rc))
rc, out = run_main(["--chi", "test_b"], "test_b | old route | 1B.5 | 2026-11-04\n")
check("R6_chi_runs_retired", RAN == [["B suite"]], str(RAN))
rc, out = run_main([], "test_b | old route | 1B.5\n")
check("R6_bad_list_red", rc == 1 and "ERROR retired.txt" in out, "%s %s" % (rc, out[-300:]))

# M: mutations
_m = []
_real_drop = ra.drop_retired
ra.drop_retired = lambda unit, entries: (list(unit), [])
run_main([], "test_b | old route | 1B.5 | 2026-11-04\n")
_m.append(RAN != [["A suite", "C suite"]])  # R6_not_run would go red
ra.drop_retired = _real_drop
_real_read = ra.read_retired
ra.read_retired = lambda path=None, unit=None: (lambda r: (r[0], [], r[2]))(_real_read(path, unit))
rc, _ = run_main([], "test_b | old route | 1B.5\n")
_m.append(rc != 1)  # R6_bad_list_red would go red
ra.read_retired = _real_read
check("M_mutations_caught", all(_m), str(_m))

print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "CO LOI — %d loi / %d ca" % (len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
