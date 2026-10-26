# -*- coding: utf-8 -*-
"""B04g(1)(2) — check_api: _LATE dung luc goi; _defect_note dem input_type la.

(1) SQL cuoi cua moi noi dung _LATE phai dung tu MANUAL_ONLY hien hanh luc goi
    (monkeypatch MANUAL_ONLY -> SQL doi theo), va khi MANUAL_ONLY khong doi thi
    SQL sinh ra giong het SQL hien nay (so tung byte).
(2) _defect_note dem rieng so dong co input_type la (khong phai MANUAL/AUTO sau
    khi chuan hoa: chu thuong, khoang trang thua, ky tu toan chieu rong; ke ca
    NULL) va in mot cau canh bao khi > 0; = 0 thi ghi chu y het cu.

Phan thuan khong can docker. Phan docker dung container tam qua _fact_base
(start_db) + mot DB core tam voi bang fact_defect toi thieu, goi _defect_note
that; container bi rm -f khi xong.
Chay:  python tests/test_check_api_b04g.py   (tu thu muc Backend).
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


# ============================================================================ (1) _LATE dung luc goi
SQL_1809 = ("SELECT factory AS l_fac, po_id AS l_po, count(*) AS l_n, sum(qty) AS l_qty "
            "FROM core.fact_defect WHERE level = 'product' AND input_type = 'MANUAL' "
            "AND po_factory_code = factory AND date > '2026-09-18' GROUP BY 1, 2")
SQL_NONE = SQL_1809.replace("date > '2026-09-18'", "false")
late_sql = getattr(ca, "_late_sql", None)
check("_late_sql ton tai va goi duoc", callable(late_sql))
if callable(late_sql):
    check("_late_sql byte-identical khi MANUAL_ONLY khong doi (co ngay chup)",
          late_sql() % ca._late_cond("2026-09-18") == SQL_1809)
    check("_late_sql byte-identical khi MANUAL_ONLY khong doi (khong ngay chup)",
          late_sql() % ca._late_cond(None) == SQL_NONE)

# Monkeypatch MANUAL_ONLY: ca 3 noi dung that + _LATE tuong thich deu doi theo.
real_only = ca.MANUAL_ONLY
real_nguon = ca._nguon
try:
    ca.MANUAL_ONLY = "input_type = 'X'"
    if callable(late_sql):
        check("monkeypatch MANUAL_ONLY -> _late_sql doi theo", "input_type = 'X'" in late_sql())
    check("monkeypatch MANUAL_ONLY -> _po_sql nhanh CORE doi theo",
          "input_type = 'X'" in ca._po_sql(ca.TMS08, "line_code", "2026-09-18"))
    ca._nguon = ca.NGUON_FACTS
    check("monkeypatch MANUAL_ONLY -> _po_sql nhanh FACTS doi theo",
          "input_type = 'X'" in ca._po_sql(ca.TMS08, "line_code", "2026-09-18"))
    check("monkeypatch MANUAL_ONLY -> _LATE (tuong thich) doi theo",
          "input_type = 'X'" in ca._LATE and "input_type = 'X'" in (ca._LATE % ca._late_cond("2026-09-18")))
    seen = []
    real_reader = ca.reader_sql
    try:
        ca.reader_sql = lambda sql: seen.append(sql) or ["0|0|0"]
        ca._po_note(ca.TMS08, "2026-09-18")
    finally:
        ca.reader_sql = real_reader
    check("monkeypatch MANUAL_ONLY -> _po_note (noi dung thu ba) doi theo",
          seen and "input_type = 'X'" in seen[0])
finally:
    ca.MANUAL_ONLY = real_only
    ca._nguon = real_nguon
check("khoi phuc MANUAL_ONLY -> SQL tro lai goc",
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
    check("_defect_note: la > 0 -> them dong canh bao ghi so dong la",
          len(note) == 2 and note[0] == NOTE_CU % ("10", "5")
          and "2" in note[1] and "input_type la" in note[1])
    check("_defect_note: cau SQL xet ca input_type NULL",
          seen and "IS NULL" in seen[0])
    box["row"] = "10|5|0"
    note0 = ca._defect_note(ca.TMS08)
    check("_defect_note: la = 0 -> ghi chu y het cu, dung 1 dong",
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
            check("_defect_note that thang 08: 2 MANUAL, bo 8, canh bao 2 dong la",
                  len(note) == 2 and note[0] == NOTE_CU % ("2", "8")
                  and "2" in note[1] and "input_type la" in note[1])
            note07 = ca._defect_note(ca.TMS07)
            check("_defect_note that thang 07 (khong dong la): y het cu, 1 dong",
                  note07 == [NOTE_CU % ("1", "1")])
    finally:
        ca.CORE_DB, ca.READER = real_core, real_reader_role
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        sh(["docker", "rm", "-f", cname])

print("DAT — 0 loi (%d ca)" % n if fails == 0 else "HONG %d loi / %d ca" % (fails, n))
sys.exit(0 if fails == 0 else 1)
