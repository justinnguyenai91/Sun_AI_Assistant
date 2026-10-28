# -*- coding: utf-8 -*-
"""Reviewer checks for MUSE-B04g-V2 (cross-review, M1).

Extra behaviour not covered by test_check_api_b04g: input_type values a
real MES row can carry that b04g does not list (lowercase fullwidth,
mixed fullwidth/ASCII, ideographic-space and NBSP padding, mixed ASCII
case), checked against a real Postgres table. Pure checks: late_sql has
no module-time constant left, and the warning goes through the shared
phrase catalog in all three locales.
Run: python tests/test_rv_B04g_V2.py (from the Backend directory).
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
from app.ai import khung_tra_loi as ktl  # noqa: E402
from _fact_base import docker_ok, sh, start_db  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


check("late_sql exists and no module constant remains",
      callable(getattr(ca, "late_sql", None))
      and not hasattr(ca, "_LATE") and not hasattr(ca, "_LateSQL"))
_sql = ca.late_sql() if callable(getattr(ca, 'late_sql', None)) else ''
check("late_sql keeps product, MANUAL and factory filters with one date slot",
      "level = 'product'" in _sql and ca.MANUAL_ONLY in _sql
      and "po_factory_code = factory" in _sql and _sql.count("%s") == 1)
check("warning phrase exists in vi/en/ko and renders count and column",
      "WARNING" in ktl.cau("defect_note_unusual_column_value", "en", la=3, cot="input_type")
      and "3" in ktl.cau("defect_note_unusual_column_value", "ko", la=3, cot="input_type"))

# Pure: _defect_note builds a normalising SQL and warns only when needed.
NOTE_OLD = "kho loc input_type='MANUAL' (API chi tra MANUAL, B04c): %s dong MANUAL, bo %s dong AUTO/khac"
_real_reader = ca.reader_sql
try:
    _seen = []
    _box = {"row": "10|5|2"}

    def _fake(sql):
        _seen.append(sql)
        return [_box["row"]]

    ca.reader_sql = _fake
    _note = ca._defect_note(ca.TMS08)
    check("defect_note SQL normalises case, fullwidth and padding, covers NULL",
          _seen and "translate(" in _seen[0] and "upper(" in _seen[0]
          and "btrim(" in _seen[0] and "chr(12288)" in _seen[0]
          and "chr(160)" in _seen[0] and "IS NULL" in _seen[0])
    check("defect_note unusual > 0 gives two lines, second names the column",
          len(_note) == 2 and _note[0] == NOTE_OLD % ("10", "5")
          and "2" in _note[1] and "input_type" in _note[1])
    _box["row"] = "10|5|0"
    check("defect_note unusual = 0 gives exactly the old single line",
          ca._defect_note(ca.TMS08) == [NOTE_OLD % ("10", "5")])
finally:
    ca.reader_sql = _real_reader

if not docker_ok():
    print("GHI NHAN: khong co docker, bo qua phan _defect_note that")
else:
    cname = "sun_test_" + secrets.token_hex(5)
    coredb = "core_rv_b04g_tmp"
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
            # Month 08, FAC01, product. Exact MANUAL: 2. Discarded: 14.
            # Unusual (not MANUAL/AUTO after normalisation): NULL, X, '', MANUALX: 4.
            # The rest normalise to MANUAL/AUTO: lowercase, mixed case,
            # ASCII padding, lowercase fullwidth, mixed fullwidth/ASCII,
            # ideographic-space and NBSP padding, fullwidth AUTO.
            vals = ["MANUAL", "MANUAL", "AUTO", "manual", "MaNuAl", " MANUAL ",
                    "\uff4d\uff41\uff4e\uff55\uff41\uff4c",
                    "\uff2d" + "anual", "MANUAL" + chr(0x3000),
                    "MANUAL" + chr(160), "\uff41\uff55\uff54\uff4f",
                    "AUTO ", None, "X", "", "MANUALX"]
            rows = []
            for v in vals:
                rows.append("('FAC01','product',NULL,'2026-08-06')" if v is None
                            else "('FAC01','product','%s','2026-08-06')" % v)
            rows += ["('FAC01','product','MANUAL','2026-09-05')",
                     "('FAC01','serial','MANUAL','2026-08-06')",
                     "('XXX','product','MANUAL','2026-08-06')"]
            ex(coredb, "INSERT INTO core.fact_defect VALUES " + ",".join(rows) + ";")
            ex(coredb, "INSERT INTO core.fact_defect VALUES "
                       "('FAC01','product','MANUAL','2026-07-10'),"
                       "('FAC01','product','AUTO','2026-07-10');")
            ca.CORE_DB, ca.READER = coredb, "sun_dw"
            note = ca._defect_note(ca.TMS08)
            check("defect_note real month 08: 2 exact MANUAL, 14 discarded, 4 unusual",
                  len(note) == 2 and note[0] == NOTE_OLD % ("2", "14")
                  and "4" in note[1] and "input_type" in note[1])
            check("defect_note real month 07: exactly the old single line",
                  ca._defect_note(ca.TMS07) == [NOTE_OLD % ("1", "1")])
    finally:
        ca.CORE_DB, ca.READER = real_core, real_reader_role
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        sh(["docker", "rm", "-f", "-v", cname])

print("%s \u2014 %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(0 if fails == 0 else 1)
