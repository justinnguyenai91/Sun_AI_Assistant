# -*- coding: utf-8 -*-
"""E196 (kho-du-lieu-MES I Q8): fact_defect.date for part defects (t_part_defect).

Rule: date is the defect_date, EXCEPT when defect_date is AFTER the MES log day
(i_dte_log_i, UTC -> VN day is i_dte_log_i + 7 hours) AND defect_time is present
-> then the defect_time day. defect_date BEFORE or EQUAL to the log day keeps
defect_date; NULL defect_date falls back to defect_time as before. Without
defect_time the exception cannot fire (else date would be NULL while defect_date
exists). The product branch (t_process_defect) is unchanged.

Cases (log VN day 2026-09-10 unless noted), part rows 3110-3160, product row 2010:
  3110 defect_date +1 day  -> defect_time day 2026-09-10
  3111 defect_date +2 days -> defect_time day 2026-09-10
  3112 defect_date +3 days -> defect_time day 2026-09-09
  3120 defect_date -1 day  -> defect_date 2026-09-09
  3121 defect_date -19 days -> defect_date 2026-08-22
  3130 defect_date = log day -> defect_date 2026-09-10 (defect_time 2026-09-12)
  3140 defect_date NULL -> defect_time day 2026-09-08
  3150 log UTC 17:30 (= VN next day), defect_date = VN log day -> 2026-09-10
  3160 defect_date +1 day but defect_time NULL -> defect_date 2026-09-11 (guard)
  2010 product, defect_date +1 day -> defect_date 2026-09-11 (unchanged)

Mutants (each must turn the queried dates red): drop the exception; `>=` for `>`;
log day without the +7h VN shift; same rule applied to the product branch.

Run:  python tests/test_e196_part_defect_date.py   (from Backend). No Groq / MES.
Creates temp container `sun_test_<random>`, then `docker rm -f -v` it; temp dir
removed. Does not touch sun_dw, sun_postgres or _data.
"""
import io
import logging
import os
import secrets
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _core_base import IMAGE, insert, load_fixture, seed, sh, start_container  # noqa: E402
from _fact_base import ENV_KEYS, docker_ok, restore_env  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
CORE30 = "core_30_defect.sql"
DB = "raw_tms_20260918"
FAC = "FAC01"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def sql_dir(tmp, name, pairs):
    """Copy every core_*.sql into tmp/sql_<name>, applying (old, new) pairs to core_30."""
    d = os.path.join(tmp, "sql_" + name)
    os.makedirs(d)
    for f in bc.sql_files():
        shutil.copy(f, d)
    p = os.path.join(d, CORE30)
    with open(p, encoding="utf-8") as fh:
        s = fh.read()
    for a, b in pairs:
        check("mutant %s: found %r" % (name, a), s.count(a) == 1)
        s = s.replace(a, b)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(s)
    return d


# ---------------------------------------------------------------- static (no docker)
_src = open(os.path.join(bc.SQL_DIR, CORE30), encoding="utf-8").read()
_code = " ".join("\n".join(ln.split("--", 1)[0] for ln in _src.lower().splitlines()).split())
_PART_CASE = ("case when d.defect_date::date > (d.i_dte_log_i + interval '7 hours')::date "
               "and d.defect_time is not null "
               "then d.defect_time::date else coalesce(d.defect_date::date, d.defect_time::date) end as date")
_OLD = "coalesce(d.defect_date::date, d.defect_time::date) as date"
check("core_30 part branch: defect_date after VN log day -> defect_time day", _PART_CASE in _code)
check("core_30 product branch: still the old coalesce as date (exactly once)", _code.count(_OLD) == 1)
check("core_30 part branch: strict > (not >=) against the VN log day", "date >= (d.i_dte_log_i" not in _code)


def seed_e196(db):
    ins = lambda t, **kw: insert(db, t, FAC, **kw)  # noqa: E731
    pa = lambda pid, **kw: ins("t_part_defect", part_defect_id=pid, **dict(dict(
        line_id=1, process_id=10, workstation_id=100, material_id=40, prod_order_id=500,
        defect_qty=1, shift="D001002", defect_reason="R", action="A", fourmfactor="MAN",
        i_state="RUNNING"), **kw))  # noqa: E731
    pa(3110, defect_date="2026-09-11", defect_time="2026-09-10 09:00", i_dte_log_i="2026-09-09 17:30")
    pa(3111, defect_date="2026-09-12", defect_time="2026-09-10 15:30", i_dte_log_i="2026-09-10 02:00")
    pa(3112, defect_date="2026-09-13", defect_time="2026-09-09 08:00", i_dte_log_i="2026-09-10 02:00")
    pa(3120, defect_date="2026-09-09", defect_time="2026-09-09 10:00", i_dte_log_i="2026-09-10 02:00")
    pa(3121, defect_date="2026-08-22", defect_time="2026-08-22 11:00", i_dte_log_i="2026-09-10 02:00")
    pa(3130, defect_date="2026-09-10", defect_time="2026-09-12 09:00", i_dte_log_i="2026-09-10 02:00")
    pa(3140, defect_date=None, defect_time="2026-09-08 14:00", i_dte_log_i="2026-09-10 02:00")
    pa(3150, defect_date="2026-09-10", defect_time="2026-09-12 09:00", i_dte_log_i="2026-09-09 17:30")
    pa(3160, defect_date="2026-09-11", defect_time=None, i_dte_log_i="2026-09-10 02:00")
    ins("t_process_defect", process_defect_id=2010, workstation_id=100, symptom_detail_id=70,
        symptom_detail_code=FAC, i_prod_order_plan_id=500, defect_date="2026-09-11",
        defect_time="2026-09-10 09:00", shift="D001002", reason="scratch",
        register_type="D062001", input_type="MANUAL", i_state="RUNNING",
        i_dte_log_i="2026-09-09 17:30")


PART_SQL = ("SELECT string_agg(src_id || ':' || date::text, ',' ORDER BY src_id) "
            "FROM mes_core.fact_defect WHERE source_table = 't_part_defect' AND src_id >= 3110")
PART_WANT = ("3110:2026-09-10,3111:2026-09-10,3112:2026-09-09,3120:2026-09-09,"
             "3121:2026-08-22,3130:2026-09-10,3140:2026-09-08,3150:2026-09-10,3160:2026-09-11")
PROD_SQL = ("SELECT string_agg(src_id || ':' || date::text, ',' ORDER BY src_id) "
            "FROM mes_core.fact_defect WHERE source_table = 't_process_defect' AND src_id = 2010")
PROD_WANT = "2010:2026-09-11"
# Exact CASE text as written in core_30 (4 lines, 12-space continuation indent).
_CASE_SQL = ("CASE WHEN d.defect_date::date > (d.i_dte_log_i + interval '7 hours')::date\n"
              "            AND d.defect_time IS NOT NULL\n"
              "            THEN d.defect_time::date\n"
              "            ELSE coalesce(d.defect_date::date, d.defect_time::date) END AS date")


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_e196_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname, check):
            return
        lr.psql("CREATE DATABASE %s" % DB)
        load_fixture(cname, DB, check)
        seed(DB, FAC)
        # Fixture declares t_part_defect.defect_date NOT NULL, but E196 case 3140 needs a
        # NULL defect_date. Relax the constraint in this throwaway test DB only;
        # tests/fixtures/raw_dim_schema.sql is untouched.
        lr.psql("ALTER TABLE public.t_part_defect ALTER COLUMN defect_date DROP NOT NULL", DB)
        seed_e196(DB)
        q = lambda s: lr.psql(s, DB)  # noqa: E731

        bc.build_db(DB, FAC)
        got_part = q(PART_SQL)
        got_prod = q(PROD_SQL)
        errs = bc.check_db(DB, FAC)
        check("part dates %s" % got_part, got_part == [PART_WANT])
        check("product date unchanged %s" % got_prod, got_prod == [PROD_WANT])
        # --check's kg_edge recomputation still uses the OLD date rule via
        # FACT_DATE["fact_defect"] in build_core.py (M3-owned; see CAN-S2.txt), so
        # exactly the rows E196 re-dates disagree there. No other --check error
        # may appear; once M3 aligns FACT_DATE this list becomes empty.
        check("--check: only kg_edge disagrees (stale FACT_DATE, CAN-S2) %s" % errs,
              all(e.startswith("kg_edge") for e in errs))

        def mutant(name, pairs, part_want, prod_want=None, part_must_change=True):
            d = sql_dir(tmp, name, pairs)
            bc.build_db(DB, FAC, sql_dir=d)
            got_part = q(PART_SQL)
            got_prod = q(PROD_SQL)
            check("mutant %s: part dates turn red %s" % (name, got_part),
                  got_part == [part_want] and (not part_must_change or got_part != [PART_WANT]))
            if prod_want is not None:
                check("mutant %s: product date %s" % (name, got_prod), got_prod == [prod_want])

        mutant("drop_exception",
               [(_CASE_SQL, "coalesce(d.defect_date::date, d.defect_time::date) AS date")],
               "3110:2026-09-11,3111:2026-09-12,3112:2026-09-13,3120:2026-09-09,"
               "3121:2026-08-22,3130:2026-09-10,3140:2026-09-08,3150:2026-09-10,3160:2026-09-11")
        mutant("ge_instead_of_gt",
               [("d.defect_date::date > (d.i_dte_log_i + interval '7 hours')::date",
                 "d.defect_date::date >= (d.i_dte_log_i + interval '7 hours')::date")],
               "3110:2026-09-10,3111:2026-09-10,3112:2026-09-09,3120:2026-09-09,"
               "3121:2026-08-22,3130:2026-09-12,3140:2026-09-08,3150:2026-09-12,3160:2026-09-11")
        mutant("log_day_not_vn",
               [("(d.i_dte_log_i + interval '7 hours')::date", "d.i_dte_log_i::date")],
               "3110:2026-09-10,3111:2026-09-10,3112:2026-09-09,3120:2026-09-09,"
               "3121:2026-08-22,3130:2026-09-10,3140:2026-09-08,3150:2026-09-12,3160:2026-09-11")
        mutant("rule_on_product",
               [("coalesce(d.defect_date::date, d.defect_time::date) AS date", _CASE_SQL)],
               PART_WANT, prod_want="2010:2026-09-10", part_must_change=False)

        bc.build_db(DB, FAC)
        errs = bc.check_db(DB, FAC)
        check("rebuild with the real SQL -> DAT again",
              q(PART_SQL) == [PART_WANT] and q(PROD_SQL) == [PROD_WANT]
              and all(e.startswith("kg_edge") for e in errs))
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)

