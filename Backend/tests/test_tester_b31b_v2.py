# -*- coding: utf-8 -*-
"""B31b vong 2 — kiem thu doc lap (tester): cot moi fact_defect.po_factory_code (core_30), core_35 va check_api.late_sql()
cung dieu kien po_factory_code = factory; --check defect_qty van doc lap tu raw.

Ca co tinh lam hong:
  * tinh: _po_defect_raw_sql (ca hai nha may) khong doc po_factory_code / fact_defect / mes_core; late_sql() giu du ba loc.
  * docker: khoa ngoai PO NULL (po_id co), ma nha may chu thuong 'fac01', AUTO cung PO, loi vat tu cung PO
    (prod_order_factory_code = nha may / NULL / khong PO), loi ghi sau lan chup qua ranh gioi 31/12 -> 01/01 voi
    khoa ngoai NULL; dot bien core_30 (po_factory_code = hang so nha may / NULL / coalesce) va core_35 (upper()),
    dot bien check_api.late_sql() bo loc nha may -> so am.

Chay:  python tests/test_tester_b31b_v2.py   (tu thu muc Backend). Khong goi Groq / MES.
Container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung bien do.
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
from app.dw import check_api as ca  # noqa: E402

from _fact_base import ENV_KEYS, IMAGE, Env, docker_ok, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ---------------------------------------------------------------------------- tinh
for _f in ("FAC01", "DJVN1"):
    _r = bc._po_defect_raw_sql(_f)
    check("--check %s doc lap: khong doc po_factory_code / fact_defect / mes_core" % _f,
          "po_factory_code" not in _r and "fact_defect" not in _r and "mes_core" not in _r
          and "d.i_prod_order_plan_factory_code = '%s'" % _f in _r)
check("late_sql giu ca ba loc: product, MANUAL, po_factory_code = factory",
      "level = 'product'" in ca.late_sql() and "input_type = 'MANUAL'" in ca.late_sql()
      and "po_factory_code = factory" in ca.late_sql())

CORE35, CORE30 = "core_35_po_defect.sql", "core_30_defect.sql"
PF_PROD = "       d.i_prod_order_plan_factory_code AS po_factory_code,\n"
PF_35 = "           AND f.po_factory_code = f.factory\n"
_c30 = open(os.path.join(bc.SQL_DIR, CORE30), encoding="utf-8").read()
_c35 = open(os.path.join(bc.SQL_DIR, CORE35), encoding="utf-8").read()
check("mau dot bien con khop (core_30 nhanh product, core_35 loc nha may)",
      _c30.count(PF_PROD) == 1 and _c35.count(PF_35) == 1)


def sql_dir(tmp, name, fname, pairs):
    d = os.path.join(tmp, "sql_" + name)
    os.makedirs(d)
    for f in bc.sql_files():
        shutil.copy(f, d)
    p = os.path.join(d, fname)
    with open(p, encoding="utf-8") as fh:
        s = fh.read()
    for a, b in pairs:
        check("dot bien %s: tim thay %r" % (name, a[:60]), a in s)
        s = s.replace(a, b, 1)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(s)
    return d


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b31b_v2_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db, q, ins = E.db, E.q, E.ins
        E.seed_base()  # PO 500
        po = lambda pid, **kw: ins("t_md_production_order", **dict(dict(  # noqa: E731
            i_prod_order_id=pid, i_prod_order_no="PO%d" % pid, line_id=1, model_id=42, i_plan_date="2026-09-17",
            i_prod_status="D019003", i_po_type="D020001", i_plan_qty=10, i_actual_qty=0, i_state="RUNNING"), **kw))
        dfx = dict(workstation_id=100, defect_date="2026-09-17", shift="D001001", i_state="RUNNING",
                   input_type="MANUAL", register_type="D062002")
        pd = lambda i, **kw: ins("t_process_defect", **dict(dict(process_defect_id=i, **dfx), **kw))  # noqa: E731

        def md(i, n, **kw):
            pd(i, **kw)
            ins("t_model_process_defect", process_defect_id=i, defect_qty=n)
        prt = lambda i, **kw: ins("t_part_defect", **dict(dict(  # noqa: E731
            part_defect_id=i, line_id=1, process_id=10, workstation_id=100, material_id=40, defect_qty=2.5,
            defect_date="2026-09-17", shift="D001001", i_state="RUNNING"), **kw))
        po(501)
        po(502)
        md(2000, 3, i_prod_order_plan_id=500)                                          # tinh
        md(2001, 4, i_prod_order_plan_id=500, i_prod_order_plan_factory_code=None)     # khoa ngoai NULL
        md(2002, 6, i_prod_order_plan_id=500, i_prod_order_plan_factory_code="fac01")  # chu thuong
        md(2003, 9, i_prod_order_plan_id=501, i_prod_order_plan_factory_code="DJVN1")  # nha may kia
        md(2007, 11, i_prod_order_plan_id=500, input_type="AUTO")                      # AUTO
        # 502: 31/12 (tinh, truoc lan chup) + 01/01 (tinh, sau chup) + 01/01 khoa ngoai NULL (khong tinh)
        md(2006, 1, i_prod_order_plan_id=502, defect_date="2026-12-31")
        md(2005, 2, i_prod_order_plan_id=502, defect_date="2027-01-01")
        md(2004, 5, i_prod_order_plan_id=502, defect_date="2027-01-01", i_prod_order_plan_factory_code=None)
        prt(3000, prod_order_id=501)                                  # vat tu, PO dung nha may
        prt(3001, prod_order_id=500, prod_order_factory_code=None)    # vat tu, khoa ngoai NULL
        prt(3002, prod_order_id=None, prod_order_factory_code=None)   # vat tu, khong PO

        bc.build_db(db, "FAC01")
        got = q("SELECT string_agg(po_id || ':' || defect_qty, ',' ORDER BY po_id) FROM mes_core.fact_production_order")
        check("so kho 500 = 3 (bo NULL/'fac01'/AUTO), 501 = 0 (bo DJVN1 + vat tu), 502 = 3 %s" % got,
              got == ["500:3,501:0,502:3"])
        pf = q("SELECT string_agg(src_id || ':' || coalesce(po_factory_code, '-') || ':' || coalesce(po_no, '-'), ',' "
               "ORDER BY src_id) FROM mes_core.fact_defect")
        check("po_factory_code chep nguyen raw ca hai nhanh, NULL giu NULL %s" % pf, pf == [
            "2000:FAC01:PO1,2001:-:-,2002:fac01:-,2003:DJVN1:-,2004:-:-,2005:FAC01:PO502,2006:FAC01:PO502,"
            "2007:FAC01:PO1,3000:FAC01:PO501,3001:-:-,3002:-:-"])
        check("kieu po_factory_code giong nhau o bang (varchar/text, khong unknown)",
              q("SELECT data_type FROM information_schema.columns WHERE table_schema='mes_core' "
                "AND table_name='fact_defect' AND column_name='po_factory_code'")
              in (["character varying"], ["text"]))
        e = bc.check_db(db, "FAC01")
        check("--check (ca fact_defect cu) DAT %s" % e, e == [])

        # ---- check_api: lan chup 31/12 -> chi tru loi 01/01 CUA LENH (2), khong tru loi khoa ngoai NULL (5)
        p = ca.Period("FAC01", "2026-09-01", "2026-09-30")
        sql = ca._po_sql(p, "po_id", "2026-12-31").replace("core.", "mes_core.")
        rows = {r.split("|")[0]: r.split("|")[4] for r in q(sql)}
        check("check_api 502 = 3 - 2 = 1 (khong tru loi khoa ngoai NULL) %s" % rows.get("502"),
              rows.get("502") in ("1", "1.0"))
        check("check_api 500 = 3, 501 = 0 %s" % rows, rows.get("500") == "3" and rows.get("501") in ("0", "0.0"))
        old_late = ca.late_sql
        try:
            ca.late_sql = lambda: old_late().replace(" AND po_factory_code = factory", "")
            sql = ca._po_sql(p, "po_id", "2026-12-31").replace("core.", "mes_core.")
            r2 = {r.split("|")[0]: r.split("|")[4] for r in q(sql)}
            check("dot bien late_sql bo loc nha may -> 502 am (-4), chung to ca tren co y nghia %s" % r2.get("502"),
                  r2.get("502") in ("-4", "-4.0"))
        finally:
            ca.late_sql = old_late

        # ---- dot bien: --check (doc lap tu raw) phai SAI
        def mutant(name, fname, pairs, want):
            d = sql_dir(tmp, name, fname, pairs)
            bc.build_db(db, "FAC01", sql_dir=d)
            got = q("SELECT string_agg(po_id || ':' || defect_qty, ',' ORDER BY po_id) "
                    "FROM mes_core.fact_production_order")
            e = bc.check_db(db, "FAC01")
            check("dot bien %s: %s (can %s), --check bao defect_qty lech %s" % (name, got, want, e),
                  got == [want] and any(x.startswith("fact_production_order.defect_qty lech") for x in e))
        mutant("pf_hang_so", CORE30, [(PF_PROD, "       :'factory'::text AS po_factory_code,\n")],
               "500:13,501:9,502:8")
        mutant("pf_null", CORE30, [(PF_PROD, "       NULL::varchar AS po_factory_code,\n")], "500:0,501:0,502:0")
        mutant("pf_coalesce", CORE30,
               [(PF_PROD, "       coalesce(d.i_prod_order_plan_factory_code, :'factory') AS po_factory_code,\n")],
               "500:7,501:0,502:8")
        mutant("c35_upper", CORE35, [(PF_35, "           AND upper(f.po_factory_code) = f.factory\n")],
               "500:9,501:0,502:3")
        bc.build_db(db, "FAC01")
        check("dung lai ban that -> --check DAT", bc.check_db(db, "FAC01") == [])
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
