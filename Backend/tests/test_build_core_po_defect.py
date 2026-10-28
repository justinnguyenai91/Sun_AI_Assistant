# -*- coding: utf-8 -*-
"""B31b: fact_production_order.defect_qty = tong qty loi level='product' AND input_type='MANUAL' (khong DELETED) theo
po_id, lenh khong loi = 0; so goc MES (i_defect_qty) o cot mes_defect_qty. --check tinh lai DOC LAP tu raw va so hai
chieu (po_id, defect_qty); dot bien core_35 tren ban sao (bo loc MANUAL, sum(qty) -> count(*), bo kiem nha may) va
sua tay bang ket qua deu phai lam --check SAI.

Ca: MANUAL serial (2 nhan khac nhau + nhan trung), MANUAL model (defect_qty 20), MANUAL khong bang con (qty 1), AUTO,
DELETED, khoa ngoai PO tro nha may khac, loi muc vat tu (part) cung PO, PO khong co loi -> 0.

Chay:  python tests/test_build_core_po_defect.py   (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung bien
do. Khong dung toi sun_dw, sun_postgres hay _data.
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
CORE35 = "core_35_po_defect.sql"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def sql_dir(tmp, name, pairs):
    """Chep moi core_*.sql vao thu muc con cua `tmp` (mkdtemp cua bo), thay tung cap (a, b) trong core_35."""
    d = os.path.join(tmp, "sql_" + name)
    os.makedirs(d)
    for f in bc.sql_files():
        shutil.copy(f, d)
    p = os.path.join(d, CORE35)
    with open(p, encoding="utf-8") as fh:
        s = fh.read()
    for a, b in pairs:
        check("dot bien %s: tim thay %r" % (name, a), a in s)
        s = s.replace(a, b)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(s)
    return d


# ---------------------------------------------------------------------------- tinh (khong can docker)
_src = open(os.path.join(bc.SQL_DIR, CORE35), encoding="utf-8").read()
_code = " ".join("\n".join(ln.split("--", 1)[0] for ln in _src.lower().splitlines()).split())
check("core_35 chi loc product + MANUAL, cong sum(qty)",
      "f.level = 'product' and f.input_type = 'manual'" in _code and "sum(f.qty)" in _code and "count(" not in _code)
check("core_35 kiem nha may cua khoa ngoai PO qua fact_defect.po_factory_code (chung voi check_api.late_sql())",
      "f.po_factory_code = f.factory" in _code and "po_factory_code = factory" in ca.late_sql())
_c30 = " ".join(open(os.path.join(bc.SQL_DIR, "core_30_defect.sql"), encoding="utf-8").read().lower().split())
check("core_30 dat po_factory_code o ca hai nhanh",
      "d.i_prod_order_plan_factory_code as po_factory_code," in _c30
      and "d.prod_order_factory_code as po_factory_code," in _c30)
check("core_35 PO khong loi = 0 (khong NULL)", "set defect_qty = 0;" in _code and "coalesce(s.q, 0)" in _code)
_prod = " ".join(open(os.path.join(bc.SQL_DIR, "core_20_production.sql"), encoding="utf-8").read().lower().split())
check("core_20: i_defect_qty chi vao mes_defect_qty, defect_qty tao NULL numeric",
      "o.i_defect_qty as mes_defect_qty," in _prod and "null::numeric as defect_qty," in _prod
      and "o.i_defect_qty as defect_qty" not in _prod)
check("EXPECTED_TYPES: defect_qty numeric, co mes_defect_qty",
      bc.EXPECTED_TYPES.get("fact_production_order.defect_qty") == frozenset({"numeric"})
      and "fact_production_order.mes_defect_qty" in bc.EXPECTED_TYPES)
_raw = bc._po_defect_raw_sql("FAC01")
check("--check tinh lai tu raw, khong doc fact_defect / core_35",
      "public.t_process_defect" in _raw and "fact_defect" not in _raw and "mes_core" not in _raw
      and "d.input_type = 'MANUAL'" in _raw and "i_prod_order_plan_factory_code = 'FAC01'" in _raw)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_po_defect_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db, q, ins = E.db, E.q, E.ins
        E.seed_base()  # PO 500 (i_defect_qty NULL)
        po = lambda pid, **kw: ins("t_md_production_order", **dict(dict(  # noqa: E731
            i_prod_order_id=pid, i_prod_order_no="PO%d" % pid, line_id=1, model_id=42, i_plan_date="2026-09-17",
            i_prod_status="D019003", i_po_type="D020001", i_plan_qty=10, i_actual_qty=0, i_state="RUNNING"), **kw))
        po(501, i_defect_qty=5)  # so MES 5, khong loi nao -> kho 0
        po(502)
        dfx = dict(workstation_id=100, defect_date="2026-09-17", shift="D001001", i_state="RUNNING")
        pd = lambda i, **kw: ins("t_process_defect", **dict(dict(process_defect_id=i, **dfx), **kw))  # noqa: E731
        # 500: serial 2 nhan khac nhau (+1 dong lap nhan 7) = 2; model 20 -> 22
        pd(2000, i_prod_order_plan_id=500, input_type="MANUAL", register_type="D062001")
        for lab in (7, 8, 7):
            ins("t_serial_process_defect", process_defect_id=2000, label_id=lab)
        pd(2001, i_prod_order_plan_id=500, input_type="MANUAL", register_type="D062002")
        ins("t_model_process_defect", process_defect_id=2001, defect_qty=20)
        # AUTO / DELETED / khoa ngoai tro PO nha may khac -> khong tinh
        pd(2002, i_prod_order_plan_id=500, input_type="AUTO", register_type="D062001")
        ins("t_serial_process_defect", process_defect_id=2002, label_id=9)
        pd(2003, i_prod_order_plan_id=500, input_type="MANUAL", register_type="D062002", i_state="DELETED")
        ins("t_model_process_defect", process_defect_id=2003, defect_qty=50)
        pd(2004, i_prod_order_plan_id=500, i_prod_order_plan_factory_code="DJVN1", input_type="MANUAL",
           register_type="D062002")
        ins("t_model_process_defect", process_defect_id=2004, defect_qty=7)
        # 502: MANUAL khong co dong con nao -> qty 1
        pd(2005, i_prod_order_plan_id=502, input_type="MANUAL", register_type="D062002")
        # MANUAL khong PO -> khong vao lenh nao
        pd(2006, i_prod_order_plan_id=None, input_type="MANUAL", register_type="D062002")
        ins("t_model_process_defect", process_defect_id=2006, defect_qty=4)
        # loi muc vat tu cung PO 500: don vi vat tu, khong cong vao so san pham loi
        ins("t_part_defect", part_defect_id=3000, line_id=1, process_id=10, workstation_id=100, material_id=40,
            prod_order_id=500, defect_qty=2.5, defect_date="2026-09-17", shift="D001001", i_state="RUNNING")

        bc.build_db(db, "FAC01")
        got = q("SELECT string_agg(po_id || ':' || defect_qty || ':' || coalesce(mes_defect_qty::text, '-'), ',' "
                "ORDER BY po_id) FROM mes_core.fact_production_order")
        check("defect_qty 500 = 22 (serial 2 + model 20), 501 = 0 (MES 5), 502 = 1 %s" % got,
              got == ["500:22:-,501:0:5,502:1:-"])
        check("kieu cot: defect_qty numeric",
              q("SELECT data_type FROM information_schema.columns WHERE table_schema='mes_core' "
                "AND table_name='fact_production_order' AND column_name='defect_qty'") == ["numeric"])
        st = {}
        e = bc.check_db(db, "FAC01", st)
        check("--check DAT %s" % e, e == [])
        check("stats: 0/0 lech, 1 PO so MES khac so kho (501: 5/0), 2 PO so MES NULL %s"
              % {k: st.get(k) for k in ("po_defect_diff", "po_defect_mes_diff", "po_defect_mes_null")},
              st.get("po_defect_diff") == (0, 0) and st.get("po_defect_mes_diff") == 1
              and st.get("po_defect_mes_null") == 2)
        check("main --check ma 0", E.chk() == 0)

        # ---- sua tay bang ket qua: --check phai SAI
        def tampered(name, sql, want):
            q(sql)
            e = bc.check_db(db, "FAC01")
            check("%s -> --check SAI %s" % (name, e),
                  any(x.startswith("fact_production_order.defect_qty lech") and want in x for x in e))
            bc.build_db(db, "FAC01")
        tampered("defect_qty 501 NULL", "UPDATE mes_core.fact_production_order SET defect_qty = NULL WHERE po_id = 501",
                 "501 kho NULL / raw 0")
        tampered("defect_qty 500 +0.5", "UPDATE mes_core.fact_production_order SET defect_qty = 22.5 WHERE po_id = 500",
                 "500 kho 22.5")
        tampered("defect_qty = so MES", "UPDATE mes_core.fact_production_order SET defect_qty = 5 WHERE po_id = 501",
                 "501 kho 5")

        # ---- dot bien core_35 tren ban sao: dung van qua, --check phai SAI
        def mutant(name, pairs, want):
            d = sql_dir(tmp, name, pairs)
            bc.build_db(db, "FAC01", sql_dir=d)
            got = q("SELECT string_agg(po_id || ':' || defect_qty, ',' ORDER BY po_id) "
                    "FROM mes_core.fact_production_order")
            e = bc.check_db(db, "FAC01")
            check("dot bien %s: %s, --check SAI %s" % (name, got, e),
                  got == [want] and any(x.startswith("fact_production_order.defect_qty lech") for x in e))
        mutant("bo_manual", [("AND f.input_type = 'MANUAL' ", "")], "500:23,501:0,502:1")
        mutant("count", [("sum(f.qty)", "count(*)")], "500:2,501:0,502:1")
        mutant("bo_nha_may", [("           AND f.po_factory_code = f.factory\n", "")], "500:29,501:0,502:1")
        check("fact_defect.po_factory_code = nha may cua khoa ngoai (2004 DJVN1, 2000 FAC01, part 3000 FAC01)",
              q("SELECT string_agg(src_id || ':' || coalesce(po_factory_code, '-'), ',' ORDER BY src_id) "
                "FROM mes_core.fact_defect WHERE src_id IN (2000, 2004, 3000)")
              == ["2000:FAC01,2004:DJVN1,3000:FAC01"])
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
