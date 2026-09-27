# -*- coding: utf-8 -*-
"""B04c — kiem thu doc lap (tester): check_api chi dem loi input_type = 'MANUAL' o moi cau so loi (MANUAL_ONLY).

Ca co tinh lam hong:
  * tinh: moi SQL cua check_api co doc fact_defect deu mang MANUAL_ONLY; khong con chuoi 'MANUAL' viet cung ngoai
    dinh nghia hang; _defect_sql ca ba ky (TMS 08 / TMS 07 / DJVN 07) va ky la; _defect_note tach dung so.
  * docker (Postgres tam, bang core.fact_defect / fact_production_order toi thieu): input_type NULL, chu thuong
    'manual', co khoang trang 'MANUAL ', AUTO, dong part MANUAL, nha may kia, ranh gioi 31/07 - 01/08 - 31/08 - 01/09,
    qty am, ma trieu chung tieng Han; phan tru _LATE chi tru MANUAL (AUTO / NULL / 'manual' sau lan chup khong tru);
    bang trong -> note 0 / 0, khong IndexError.

Chay:  python tests/test_tester_b04c.py   (tu thu muc Backend). Khong goi Groq / MES, khong dung sun_dw.
Container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do. Khong tao thu muc tam.
"""
import io
import os
import re
import secrets
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import check_api as ca  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _core_base import start_container  # noqa: E402
from _fact_base import ENV_KEYS, IMAGE, docker_ok, restore_env, sh  # noqa: E402

fails = 0
n_checks = 0


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ---------------------------------------------------------------------------- tinh
SRC = open(ca.__file__, encoding="utf-8").read()
CODE = SRC.split('"""', 2)[2]
_code_lines = [ln for ln in CODE.splitlines() if not ln.lstrip().startswith("#")]
_manual_lit = [ln.strip() for ln in _code_lines if "'MANUAL'" in ln]
check("chuoi 'MANUAL' viet cung chi o dinh nghia MANUAL_ONLY + chu cua note (%s)" % _manual_lit,
      all(ln.startswith("MANUAL_ONLY =") or ln.startswith("return [\"kho loc input_type='MANUAL'")
          for ln in _manual_lit))
_it = [ln.strip() for ln in _code_lines if "input_type" in ln and "MANUAL_ONLY =" not in ln
       and "column_name = 'input_type'" not in ln and "chua co cot input_type" not in ln
       and "kho loc input_type=" not in ln]
check("khong con dieu kien input_type viet tay ngoai MANUAL_ONLY (%s)" % _it, _it == [])

for _p in (ca.TMS08, ca.TMS07, ca.DJVN07, ca.Period("XXX9", "2026-12-31", "2027-01-01")):
    for _k in ("line_code", "symptom_code"):
        _s = ca._defect_sql(_p, _k)
        check("_defect_sql %s %s: MANUAL_ONLY dung mot lan, level product, dung nha may" % (_p.fac, _k),
              _s.count(ca.MANUAL_ONLY) == 1 and "level = 'product'" in _s and "factory = '%s'" % _p.fac in _s)
for _d in (None, "2026-09-18", "2026-12-31"):
    _s = ca._po_sql(ca.TMS08, "line_code", _d)
    check("_po_sql ngay chup %s: _LATE co MANUAL_ONLY mot lan" % _d, _s.count(ca.MANUAL_ONLY) == 1)

# Moi cho doc fact_defect trong ma deu nam trong ham/hang co MANUAL_ONLY (bat nguoi them cau loi moi quen loc)
_blocks = re.split(r"\n(?=def |[A-Z_]+ = )", CODE)
_miss = [b.split("\n", 1)[0][:60] for b in _blocks if "core.fact_defect" in b and "MANUAL_ONLY" not in b]
check("moi khoi doc core.fact_defect deu dung MANUAL_ONLY (%s)" % _miss, _miss == [])

# _defect_note: tach dung "MANUAL|bo" tu reader_sql; ghi lai SQL
_real = ca.reader_sql
_seen = []
try:
    ca.reader_sql = lambda sql: (_seen.append(sql) or ["7|0"])
    _n = ca._defect_note(ca.DJVN07)
finally:
    ca.reader_sql = _real
check("_defect_note 7|0 -> '7 dong MANUAL, bo 0 dong' (%s)" % _n, "7 dong MANUAL, bo 0 dong" in _n[0])
check("_defect_note: NULL vao cot bo (NOT coalesce(MANUAL_ONLY, false))",
      "NOT coalesce(%s, false)" % ca.MANUAL_ONLY in _seen[0] and "factory = 'DJVN1'" in _seen[0])


# ---------------------------------------------------------------------------- docker
TDB = "b04c_t"
SCHEMA = """
CREATE SCHEMA core;
CREATE TABLE core.fact_defect (factory text, level text, input_type text, qty numeric, date date, line_code text,
  symptom_code text, po_id bigint, po_factory_code text);
CREATE TABLE core.fact_production_order (factory text, po_id bigint, plan_date date, line_code text, model_code text,
  plan_qty numeric, actual_qty numeric, defect_qty numeric);
"""


def fd(fac, level, it, qty, date, line="L01", sym="S1", po=None, pof=None):
    v = [lr._lit(fac), lr._lit(level), "NULL" if it is None else lr._lit(it), str(qty), lr._lit(date),
         lr._lit(line), lr._lit(sym), "NULL" if po is None else str(po), "NULL" if pof is None else lr._lit(pof)]
    return "INSERT INTO core.fact_defect VALUES (%s);" % ", ".join(v)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    real = ca.reader_sql
    try:
        if not start_container(cname, check):
            return
        lr.psql("CREATE DATABASE %s" % TDB)
        lr.psql(SCHEMA, TDB)
        ca.reader_sql = lambda sql: lr.psql(sql, TDB)

        # ---- bang trong: note 0/0, kho rong, khong IndexError
        check("bang trong: _defect_note 0 / 0", "0 dong MANUAL, bo 0 dong" in ca._defect_note(ca.TMS08)[0])
        check("bang trong: kho K07 rong", ca.kho(ca._defect_sql(ca.TMS08, "line_code"), ["dong", "qty"]) == {})
        check("bang trong: _po_note khong do", "tru 0 dong" in ca._po_note(ca.TMS08, "2026-09-18")[0])

        rows = [
            fd("FAC01", "product", "MANUAL", 2, "2026-08-10"),
            fd("FAC01", "product", "MANUAL", 3, "2026-08-01"),          # ranh gioi dau ky
            fd("FAC01", "product", "MANUAL", 1, "2026-08-31"),          # ranh gioi cuoi ky
            fd("FAC01", "product", "MANUAL", 23, "2026-07-31"),         # ngoai ky
            fd("FAC01", "product", "MANUAL", 29, "2026-09-01"),         # ngoai ky
            fd("FAC01", "product", "manual", 5, "2026-08-10"),          # chu thuong: khong phai MANUAL
            fd("FAC01", "product", None, 7, "2026-08-10"),              # NULL
            fd("FAC01", "product", "AUTO", 11, "2026-08-10", line="L02"),
            fd("FAC01", "product", "MANUAL ", 13, "2026-08-10"),        # khoang trang
            fd("FAC01", "part", "MANUAL", 17, "2026-08-10"),            # dong part (gia) khong dem
            fd("DJVN1", "product", "MANUAL", 19, "2026-08-10"),         # nha may kia
            fd("FAC01", "product", "MANUAL", -4, "2026-08-12", line="L03", sym="불량"),  # qty am, ma tieng Han
            # PO 1 (FAC01, 08): defect_qty kho = 10; sau lan chup 18/09: MANUAL 4 (tru), AUTO/NULL/manual (khong tru),
            # MANUAL cua PO trung so nha may kia (khong tru)
            fd("FAC01", "product", "MANUAL", 4, "2026-09-20", po=1, pof="FAC01"),
            fd("FAC01", "product", "AUTO", 100, "2026-09-20", po=1, pof="FAC01"),
            fd("FAC01", "product", None, 60, "2026-09-20", po=1, pof="FAC01"),
            fd("FAC01", "product", "manual", 50, "2026-09-20", po=1, pof="FAC01"),
            fd("DJVN1", "product", "MANUAL", 8, "2026-09-20", po=1, pof="DJVN1"),
            "INSERT INTO core.fact_production_order VALUES ('FAC01', 1, '2026-08-10', 'L01', 'M1', 100, 90, 10);",
        ]
        lr.psql("\n".join(rows), TDB)

        k07 = ca.kho(ca._defect_sql(ca.TMS08, "line_code"), ["dong", "qty"])
        check("K07 kho chi MANUAL dung ky: L01 3 dong / 6, L03 1 / -4, khong L02 (%s)" % dict(k07),
              set(k07) == {"L01", "L03"} and k07["L01"] == {"dong": 3.0, "qty": 6.0}
              and k07["L03"] == {"dong": 1.0, "qty": -4.0})
        k08 = ca.kho(ca._defect_sql(ca.TMS08, "symptom_code"), ["dong", "qty"])
        check("K08 ma trieu chung tieng Han doc duoc (%s)" % dict(k08), k08.get("불량") == {"dong": 1.0, "qty": -4.0})
        n = ca._defect_note(ca.TMS08)[0]
        check("note TMS 08: 4 MANUAL, bo 4 (manual/NULL/AUTO/'MANUAL ') (%s)" % n, "4 dong MANUAL, bo 4 dong" in n)
        k10 = ca.kho(ca._defect_sql(ca.DJVN07, "line_code"), ["dong", "qty"])
        check("DJVN 07 khong an loi thang 08 / TMS (%s)" % dict(k10), k10 == {})
        cols = list(ca.PO_COLS)
        po = ca.kho(ca._po_sql(ca.TMS08, "line_code", "2026-09-18"), cols)
        check("_po_sql: loi = 10 - 4 (chi MANUAL cung nha may sau chup) (%s)" % dict(po),
              po.get("L01", {}).get("loi") == 6.0)
        pn = ca._po_note(ca.TMS08, "2026-09-18")[0]
        check("_po_note: tru 1 dong / 4 (%s)" % pn, "tru 1 dong / 4 loi" in pn)
        po_none = ca.kho(ca._po_sql(ca.TMS08, "line_code", None), cols)
        check("_po_sql khong co ngay chup -> khong tru (10)", po_none.get("L01", {}).get("loi") == 10.0)
        # ranh gioi 31/12 -> 01/01: ky cat ngang nam
        lr.psql(fd("FAC01", "product", "MANUAL", 9, "2026-12-31") + fd("FAC01", "product", "AUTO", 9, "2027-01-01")
                + fd("FAC01", "product", "MANUAL", 2, "2027-01-01"), TDB)
        ky = ca.Period("FAC01", "2026-12-31", "2027-01-01")
        kn = ca.kho(ca._defect_sql(ky, "'x'"), ["dong", "qty"])
        check("ky 31/12 -> 01/01: 2 dong MANUAL / 11 (%s)" % dict(kn), kn.get("x") == {"dong": 2.0, "qty": 11.0})
        lr_ = ca.kho(ca._defect_sql(ca.Period("FAC99", "2026-08-01", "2026-08-31"), "line_code"), ["dong", "qty"])
        check("nha may la FAC99 -> rong", lr_ == {})
    finally:
        ca.reader_sql = real
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])


if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
