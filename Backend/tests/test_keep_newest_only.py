# -*- coding: utf-8 -*-
"""Keep one raw copy per source (owner 17/11, GS E397).

  (a) load_raw.keep_newest_only drops every raw copy older than the newest per source, keeps the newest,
      never touches names that do not parse as raw copies; lock held by another load -> drops nothing, rc 1.
  (b) job_dem calls `load_raw --keep-newest-only` only when the night is DAT; a failing build step,
      a failing check step, or a failed keep step never fails a DAT night (warning only).
  (c) mutation: keep_newest_only with keep 2 leaves the previous copy -> (a) goes red.

Run: python tests/test_keep_newest_only.py (from Backend). 0 Groq / MES / DB: list_dbs, drop_db and run_step are faked.
"""
import datetime as dt
import io
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import job_dem as jd  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

fails = 0
cases = 0


def check(name, cond):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name)


DBS = ["raw_tms_20261115", "raw_tms_20261116", "raw_djvn_20261115", "raw_djvn_20261116", "raw_tms_20261114",
       "sun_core", "raw_tms_20261116_x", "tms_review"]


def run_keep(dbs, keep_fn=None):
    dropped = []
    saved = lr.list_dbs, lr.drop_db
    lr.list_dbs = lambda: list(dbs)
    lr.drop_db = dropped.append
    tmp = tempfile.mkdtemp(prefix="keep_newest_")
    try:
        rc = (keep_fn or lr.keep_newest_only)(tmp)
    finally:
        lr.list_dbs, lr.drop_db = saved
        shutil.rmtree(tmp, ignore_errors=True)
    return rc, dropped


def case_a(keep_fn=None, label=""):
    rc, dropped = run_keep(DBS, keep_fn)
    check("(a)%s rc 0" % label, rc == 0)
    check("(a)%s drops the three older copies (%s)" % (label, dropped),
          sorted(dropped) == ["raw_djvn_20261115", "raw_tms_20261114", "raw_tms_20261115"])
    check("(a)%s never drops non-raw names" % label,
          not set(dropped) & {"sun_core", "raw_tms_20261116_x", "tms_review"})
    rc, dropped = run_keep(["raw_tms_20261116", "raw_djvn_20261116"], keep_fn)
    check("(a)%s single copy each -> nothing dropped" % label, rc == 0 and dropped == [])


def case_a_locked():
    saved = lr.acquire_lock, lr.list_dbs, lr.drop_db
    dropped = []
    lr.acquire_lock = lambda dest, *a, **kw: None
    lr.list_dbs = lambda: list(DBS)
    lr.drop_db = dropped.append
    try:
        rc = lr.keep_newest_only(tempfile.gettempdir())
    finally:
        lr.acquire_lock, lr.list_dbs, lr.drop_db = saved
    check("(a) lock held by another load -> rc 1, nothing dropped", rc == 1 and dropped == [])


def night(fail_step=None, keep_rc=0):
    calls = []

    def fake_step(cmd, env, log_path, lock, token, timeout=None):
        name = " ".join([cmd[2].rsplit(".", 1)[-1]] + [a for a in cmd[3:] if a.startswith("--")][:1])
        calls.append(name)
        if name == "load_raw --keep-newest-only":
            return keep_rc, "KET QUA: %s" % ("DU" if keep_rc == 0 else "CO LOI")
        if fail_step and name == fail_step:
            return 1, "KET QUA: CO LOI"
        return 0, "KET QUA: DU"

    root = tempfile.mkdtemp(prefix="keep_night_")
    saved = jd.run_step
    jd.run_step = fake_step
    lines = []
    try:
        rc = jd.run(os.path.join(root, "logs"), os.path.join(root, "dest"), False, os.path.join(root, "no_env"),
                    out=lines.append, now=dt.datetime(2026, 11, 17, 1, 30, tzinfo=jd.VN))
        st = jd.read_status(os.path.join(root, "logs")) or {}
    finally:
        jd.run_step = saved
        shutil.rmtree(root, ignore_errors=True)
    return rc, calls, st, lines


def case_b():
    rc, calls, st, lines = night()
    check("(b) DAT night -> cron.out has the keep_newest_only line with the DROP list",
          any(ln.startswith("keep_newest_only: ma 0") for ln in lines)
          and any("KET QUA: DU" in ln for ln in lines if ln.startswith("keep_newest_only")))
    check("(b) DAT night -> keep step runs once, last (%s)" % calls[-2:],
          rc == 0 and calls.count("load_raw --keep-newest-only") == 1 and calls[-1] == "load_raw --keep-newest-only")
    check("(b) DAT night status DAT", st.get("ket_qua") == jd.KQ_DAT)
    for bad in ("build_core", "load_raw --check", "check_api"):
        rc, calls, st, _ = night(fail_step=bad)
        check("(b) %s fails -> HONG, keep step never runs" % bad,
              rc != 0 and "load_raw --keep-newest-only" not in calls and st.get("ket_qua") == jd.KQ_HONG)
    rc, calls, st, lines = night(keep_rc=1)
    check("(b) keep step fails -> night still DAT with a warning (%s)" % (st.get("thong_diep") or "")[:120],
          rc == 0 and st.get("ket_qua") == jd.KQ_DAT and "giu 1 ban raw" in (st.get("thong_diep") or ""))


def keep_two(dest):
    # Mutation (c): previous copy kept
    token = lr.acquire_lock(dest)
    try:
        lr.rotate(2)
    finally:
        lr.release_lock(dest, token)
    return 0


case_a()
case_a_locked()
case_b()
before = fails
_quiet = sys.stdout
sys.stdout = io.StringIO()
try:
    case_a(keep_two, " [mutation keep 2]")
finally:
    sys.stdout = _quiet
caught = fails > before
fails = before
check("(c) mutation keep 2 is caught by (a)", caught)

print("%d/%d ca dung" % (cases - fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
