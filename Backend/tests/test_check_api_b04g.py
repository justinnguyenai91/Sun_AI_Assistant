# -*- coding: utf-8 -*-
"""B04g(1)(2) — check_api: late_sql built at call time; _defect_note counts unusual input_type.

(1) The final SQL of every late-defect use must be built from the MANUAL_ONLY
    in effect at call time (monkeypatch MANUAL_ONLY -> SQL follows), and when
    MANUAL_ONLY is unchanged the generated SQL is byte-identical to the old one.
    There is no _LATE module constant and no _LateSQL compatibility class left.
(2) _defect_note counts rows with an unusual input_type separately (not
    MANUAL/AUTO after normalization: lowercase, extra spaces, fullwidth
    characters; including NULL) and adds one warning line when > 0; = 0 keeps
    exactly the old single note.

The pure part needs no docker. The docker part uses a temp container via
_fact_base (start_db) + a temp core DB with a minimal fact_defect table, calls
the real _defect_note; the container is removed with rm -f -v when done.
Run:  python tests/test_check_api_b04g.py   (from the Backend directory).
"""
import io
import os
import secrets
import sys

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import check_api as ca  # noqa: E402
from _fact_base import docker_ok, sh, start_db  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ============================================================================ (1) late_sql at call time
SQL_1809 = ("SELECT factory AS l_fac, po_id AS l_po, count(*) AS l_n, sum(qty) AS l_qty "
            "FROM core.fact_defect WHERE level = 'product' AND input_type = 'MANUAL' "
            "AND po_factory_code = factory AND date > '2026-09-18' GROUP BY 1, 2")
SQL_NONE = SQL_1809.replace("date > '2026-09-18'", "false")
late_sql = getattr(ca, "late_sql", None)
check("late_sql exists and is callable", callable(late_sql))
check("no _LATE module constant and no _LateSQL class left",
      not hasattr(ca, "_LATE") and not hasattr(ca, "_LateSQL"))
if callable(late_sql):
    check("late_sql byte-identical when MANUAL_ONLY is unchanged (with snapshot day)",
          late_sql() % ca._late_cond("2026-09-18") == SQL_1809)
    check("late_sql byte-identical when MANUAL_ONLY is unchanged (no snapshot day)",
          late_sql() % ca._late_cond(None) == SQL_NONE)

# Monkeypatch MANUAL_ONLY: all 3 real uses follow.
real_only = ca.MANUAL_ONLY
real_nguon = ca._nguon
try:
    ca.MANUAL_ONLY = "input_type = 'X'"
    if callable(late_sql):
        check("monkeypatch MANUAL_ONLY -> late_sql follows", "input_type = 'X'" in late_sql())
    check("monkeypatch MANUAL_ONLY -> _po_sql CORE branch follows",
          "input_type = 'X'" in ca._po_sql(ca.TMS08, "line_code", "2026-09-18"))
    ca._nguon = ca.NGUON_FACTS
    check("monkeypatch MANUAL_ONLY -> _po_sql FACTS branch follows",
          "input_type = 'X'" in ca._po_sql(ca.TMS08, "line_code", "2026-09-18"))
    seen = []
    real_reader = ca.reader_sql
    try:
        ca.reader_sql = lambda sql: seen.append(sql) or ["0|0|0"]
        ca._po_note(ca.TMS08, "2026-09-18")
    finally:
        ca.reader_sql = real_reader
    check("monkeypatch MANUAL_ONLY -> _po_note (third use) follows",
          seen and "input_type = 'X'" in seen[0])
finally:
    ca.MANUAL_ONLY = real_only
    ca._nguon = real_nguon
check("restore MANUAL_ONLY -> SQL back to original",
      callable(late_sql) and late_sql() % ca._late_cond("2026-09-18") == SQL_1809)

# ============================================================================ (2) _defect_note qua reader_sql gia
NOTE_CU = "kho loc input_type='MANUAL' (API chi tra MANUAL, B04c): %s dong MANUAL, bo %s dong AUTO/khac"
real_reader = ca.reader_sql
try:
    seen = []
    box = {"row": "10|5|2"}

    def fake(sql):
        seen.append(sql)
        return [box["row"]]

    ca.reader_sql = fake
    note = ca._defect_note(ca.TMS08)
    check("_defect_note: unusual > 0 -> warning line with the unusual count",
          len(note) == 2 and note[0] == NOTE_CU % ("10", "5")
          and "2" in note[1] and "input_type la" in note[1])
    check("_defect_note: SQL also covers input_type NULL",
          seen and "IS NULL" in seen[0])
    box["row"] = "10|5|0"
    note0 = ca._defect_note(ca.TMS08)
    check("_defect_note: unusual = 0 -> exactly the old single note",
          note0 == [NOTE_CU % ("10", "5")])
finally:
    ca.reader_sql = real_reader

# ============================================================================ docker: _defect_note that
if not docker_ok():
    print("GHI NHAN: khong co docker, bo qua phan _defect_note that")
else:
    cname = "sun_test_" + secrets.token_hex(5)
    coredb = "core_b04g_tmp"
    saved_env = {k: os.environ.get(k) for k in ("DW_PG_EXEC", "DW_PG_USER")}
    real_core, real_reader_role = ca.CORE_DB, ca.READER
    try:
        if start_db(cname, check):
            def ex(db, sql):
                r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", db, "-X", "-q",
                        "-v", "ON_ERROR_STOP=1", "-f", "-"], input=sql, stdin=None)
                check("psql %s: %s" % (db, r.stderr.strip()[-200:]), r.returncode == 0)

            ex("sun_dw", "CREATE DATABASE %s;" % coredb)
            ex(coredb, "CREATE SCHEMA core; CREATE TABLE core.fact_defect "
                       "(factory text, level text, input_type text, date date);")
            # Du lieu tu viet, thang 08 (ky TMS08): MANUAL 2, AUTO 3, 'manual' 1,
            # 'MANUAL ' 1, NULL 1, 'MANUAL' toan chieu rong 1, 'X' 1 -> bo = 8, la = 2 (NULL, X).
            # Dong ngoai ky / khac level / khac factory khong duoc tinh.
            rows = (["('FAC01','product','MANUAL','2026-08-06')"] * 2
                    + ["('FAC01','product','AUTO','2026-08-06')"] * 3
                    + ["('FAC01','product','manual','2026-08-06')",
                       "('FAC01','product','MANUAL ','2026-08-06')",
                       "('FAC01','product',NULL,'2026-08-06')",
                       "('FAC01','product','ＭＡＮＵＡＬ','2026-08-06')",
                       "('FAC01','product','X','2026-08-06')",
                       "('FAC01','product','MANUAL','2026-09-05')",
                       "('FAC01','serial','MANUAL','2026-08-06')",
                       "('XXX','product','MANUAL','2026-08-06')"])
            ex(coredb, "INSERT INTO core.fact_defect VALUES " + ",".join(rows) + ";")
            # Thang 07 (ky TMS07): chi MANUAL/AUTO -> la = 0, ghi chu y het cu.
            ex(coredb, "INSERT INTO core.fact_defect VALUES "
                       "('FAC01','product','MANUAL','2026-07-10'),"
                       "('FAC01','product','AUTO','2026-07-10');")
            ca.CORE_DB, ca.READER = coredb, "sun_dw"
            note = ca._defect_note(ca.TMS08)
            check("_defect_note real month 08: 2 MANUAL, discarded 8, warning for 2 unusual rows",
                  len(note) == 2 and note[0] == NOTE_CU % ("2", "8")
                  and "2" in note[1] and "input_type la" in note[1])
            note07 = ca._defect_note(ca.TMS07)
            check("_defect_note real month 07 (no unusual rows): exactly the old single note",
                  note07 == [NOTE_CU % ("1", "1")])
    finally:
        ca.CORE_DB, ca.READER = real_core, real_reader_role
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        sh(["docker", "rm", "-f", "-v", cname])

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(0 if fails == 0 else 1)
