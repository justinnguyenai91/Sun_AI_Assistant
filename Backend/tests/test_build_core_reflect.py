# -*- coding: utf-8 -*-
"""B08e2 (chu SP 30/09): kho chi tinh luot quet i_reflect = 'Y' nhu API (oee_service / production-result gui reflect=Y).

Ca: (s) tinh: SCAN_FILTER co reflect, hai CTE doc lap (_check_po_go_live, _line_min_keys_sql) viet `IN ('Y')` rieng,
khong dung SCAN_FILTER; (a) fact chi con luot Y (N va NULL bi loai), sum(qty) dung, --check sach va dem luot / san
pham bi loai; (b) facts_daily_output, facts_daily_line_oee.out_qty, canh po_quet_tram khong tinh luot N/NULL;
(c) chen tay luot N vao fact -> --check bao (ca khi so dong van khop); dot bien bo _check_scan_reflect -> im;
(d) dot bien bo reflect khoi SCAN_FILTER (build lan check cung lech) -> dem dong van khop nhung kiem doc lap bao;
(e) DJVN: PO ke hoach truoc moc, sau moc chi co quet reflect N -> PO bi loai, _check_po_go_live im; dot bien
SCAN_FILTER khong reflect -> _check_po_go_live bao thua dung PO do.

Chay:  python tests/test_build_core_reflect.py   (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do. Khong dung toi sun_dw, sun_postgres
hay _data. Nen chung o _fact_base.py.
"""
import inspect
import io
import logging
import os
import secrets
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import ENV_KEYS, FIXTURE, Env, docker_ok, insert, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
DJ = "raw_djvn_20260918"
REFLECT_ERR = "fact_production_scan con "
OLD_SCAN_FILTER = "s.final_yn = 'Y' AND s.i_state <> 'DELETED' AND s.i_cancel_time IS NULL"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def reflect_errs(errs):
    return [x for x in errs if x.startswith(REFLECT_ERR) and "i_reflect" in x]


# --------------------------------------------------------------------------- (s) tinh, khong can docker
check("(s) SCAN_FILTER loc s.i_reflect = 'Y' %s" % bc.SCAN_FILTER, "s.i_reflect = 'Y'" in bc.SCAN_FILTER)
_pg = inspect.getsource(bc._check_po_go_live)
_lm = bc._line_min_keys_sql("FAC01")
check("(s) _check_po_go_live viet reflect rieng `IN ('Y')`, khong dung SCAN_FILTER",
      "i_reflect IN ('Y')" in _pg and "SCAN_FILTER" not in bc._check_po_go_live.__code__.co_names)
check("(s) _line_min_keys_sql quet dem loc reflect `IN ('Y')`", "i_reflect IN ('Y')" in _lm
      and "i_reflect = 'Y'" not in _lm)
check("(s) kiem doc lap reflect khong dung SCAN_FILTER / fact_filter",
      not {"SCAN_FILTER", "fact_filter", "_fact_base"} & set(bc._check_scan_reflect.__code__.co_names))


def seed_reflect(E):
    """seed_base (PO 500, luot 1001-1003 qty 1, reflect mac dinh Y) + 1004 Y tuong minh qty 5, 1005 N qty 7,
    1006 NULL qty 11 (NULL ghi tuong minh: cot co DEFAULT 'Y')."""
    E.seed_base()
    E.scan(1004, i_reflect="Y", i_serial_qty=5)
    E.scan(1005, i_reflect="N", i_serial_qty=7)
    E.scan(1006, i_reflect=None, i_serial_qty=11)


def ids(db, t, col):
    return lr.psql("SELECT coalesce(string_agg(%s::text, ',' ORDER BY %s), '') FROM mes_core.%s" % (col, col, t), db)[0]


def main():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(None)
        seed_reflect(E)
        check("(nen) raw co dung 1 luot N va 1 luot NULL",
              E.q("SELECT count(*) FILTER (WHERE i_reflect = 'N') || ':' || count(*) FILTER (WHERE i_reflect IS NULL) "
                  "|| ':' || count(*) FILTER (WHERE i_reflect = 'Y') FROM public.t_production_scan") == ["1:1:4"])

        # (a) fact chi con luot Y
        bc.build_db(E.db, "FAC01")
        check("(a) fact chi con 1001-1004: %s" % ids(E.db, "fact_production_scan", "scan_id"),
              ids(E.db, "fact_production_scan", "scan_id") == "1001,1002,1003,1004")
        check("(a) sum(qty) = 8 (khong cong 7 cua N, 11 cua NULL): %s" % E.qty(), E.qty() in ("8", "8.0"))
        st = {}
        e = bc.check_db(E.db, "FAC01", st)
        check("(a) --check sach %s" % e, not e)
        check("(a) --check dem 2 luot / 18 sp reflect khac Y bi loai %s"
              % ((st.get("scan_reflect_dropped"), st.get("scan_reflect_dropped_qty")),),
              st.get("scan_reflect_dropped") == 2 and str(st.get("scan_reflect_dropped_qty")) in ("18", "18.0"))

        # (b) bang gop / OEE / canh KG khong tinh luot N/NULL
        fo = E.q("SELECT sum(rows) || ':' || sum(qty) FROM mes_core.facts_daily_output")
        check("(b) facts_daily_output 4 luot / 8 sp %s" % fo, fo in (["4:8"], ["4:8.0"]))
        oq = E.q("SELECT coalesce(sum(out_qty)::text, '<NULL>') FROM mes_core.facts_daily_line_oee "
                 "WHERE line_id = 1 AND date = DATE '2026-09-17'")
        check("(b) facts_daily_line_oee.out_qty = 8 %s" % oq, oq in (["8"], ["8.0"]))
        kq = E.q("SELECT coalesce(sum(n_rows), 0) FROM mes_core.kg_edge WHERE rel = 'po_quet_tram' AND src_id = 500")
        check("(b) canh po_quet_tram 4 luot (khong tinh N/NULL) %s" % kq, kq == ["4"])

        # (c) chen tay luot N vao fact -> kiem doc lap bao dung scan_id
        E.q("INSERT INTO mes_core.fact_production_scan (factory, scan_id, po_id, po_factory_code, date, shift, "
            "shift_defaulted, scan_time, qty, line_id, line_code, workstation_id, workstation_code) "
            "SELECT factory, 1005, po_id, po_factory_code, date, shift, shift_defaulted, scan_time, 7, line_id, "
            "line_code, workstation_id, workstation_code FROM mes_core.fact_production_scan WHERE scan_id = 1004")
        e = bc.check_db(E.db, "FAC01")
        check("(c) chen tay luot N -> --check bao reflect vd scan_id 1005 %s" % e,
              any(x.endswith("vd scan_id 1005") and "con 1 luot" in x for x in reflect_errs(e)))
        # (c2) doi scan_id 1004 -> 1006 (NULL) tai cho: so dong khop raw, chi kiem reflect bat duoc
        E.q("DELETE FROM mes_core.fact_production_scan WHERE scan_id = 1005")
        E.q("UPDATE mes_core.fact_production_scan SET scan_id = 1006 WHERE scan_id = 1004")
        e = bc.check_db(E.db, "FAC01")
        check("(c2) doi luot Y thanh luot NULL (so dong van khop) -> chi kiem reflect bao %s" % e,
              not [x for x in e if "!=" in x] and any(x.endswith("vd scan_id 1006") for x in reflect_errs(e)))
        # Dot bien: bo _check_scan_reflect -> (c2) im (chung minh chinh phep kiem nay bat, khong phai dem dong)
        real_chk = bc._check_scan_reflect
        bc._check_scan_reflect = lambda *a, **kw: []
        try:
            e = bc.check_db(E.db, "FAC01")
        finally:
            bc._check_scan_reflect = real_chk
        check("(c) dot bien bo kiem reflect -> luot NULL trong fact lot qua (khong con loi) %s" % e, not e)

        # (d) dot bien: bo reflect khoi SCAN_FILTER o ca build lan --check -> dem dong khop, kiem doc lap bao
        bc.SCAN_FILTER = OLD_SCAN_FILTER
        try:
            bc.build_db(E.db, "FAC01")
            n_fact = ids(E.db, "fact_production_scan", "scan_id")
            e = bc.check_db(E.db, "FAC01")
        finally:
            bc.SCAN_FILTER = real_scan
        check("(d) SCAN_FILTER khong reflect -> fact co ca 1005/1006 %s" % n_fact, n_fact == "1001,1002,1003,1004,1005,1006")
        check("(d) dem dong van khop (khong '!=') nhung kiem doc lap bao 2 luot %s" % e,
              not [x for x in e if "!=" in x]
              and any("con 2 luot" in x and x.endswith("vd scan_id 1005,1006") for x in reflect_errs(e)))
        bc.build_db(E.db, "FAC01")
        e = bc.check_db(E.db, "FAC01")
        check("(d) dung lai SCAN_FILTER that -> sach %s" % e, not e)

        # (e) DJVN: PO 601 ke hoach 20/05, sau moc chi quet reflect N -> bo; PO 602 cung vay nhung quet Y -> giu
        lr.psql("CREATE DATABASE %s" % DJ)
        with open(FIXTURE, "r", encoding="utf-8") as f:
            schema = f.read()
        r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", DJ, "-X", "-q", "-v", "ON_ERROR_STOP=1",
                "-f", "-"], input=schema, stdin=None)
        check("(e) nap fixture DJVN: %s" % r.stderr.strip()[-300:], r.returncode == 0)
        ins = lambda t, **kw: insert(DJ, t, "DJVN1", **kw)  # noqa: E731
        ins("t_md_line", line_id=1, part_id=1, i_code="L01", i_name="l1", i_state="RUNNING")
        ins("t_md_process", process_id=10, line_id=1, i_code="P1", name="p1", final_yn="Y", i_state="RUNNING")
        ins("t_md_work_station", workstation_id=100, process_id=10, i_code="W1", i_name="w1", i_state="RUNNING")
        ins("t_md_material_master", i_material_master_id=40, i_code="M1", i_name="m1", i_state="RUNNING")
        ins("t_md_bom", i_bom_id=42, material_parent_code_id=40)
        ins("t_md_shift_info", i_shift_info_id=1, i_code="D001001", i_state="RUNNING")
        for pid in (601, 602):
            ins("t_md_production_order", i_prod_order_id=pid, i_prod_order_no="PO%d" % pid, line_id=1, model_id=42,
                i_plan_date="2026-05-20", i_prod_status="D019003", i_po_type="D020001", i_plan_qty=10,
                i_actual_qty=3, i_state="RUNNING")
        for sid, pid, refl, qty in ((7001, 601, "N", 4), (7002, 602, "Y", 2), (7003, 601, None, 9)):
            ins("t_production_scan", i_scan_id=sid, i_prod_order_id=pid, workstation_id=100, final_yn="Y",
                i_state="RUNNING", i_scan_date="2026-06-02", i_scan_time="2026-06-02 03:00", scan_type="SERIAL",
                i_serial_qty=qty, i_shift="D001001", i_reflect=refl)
        # Luot N TRUOC moc: da bi moc loai, khong duoc dem vao "bo vi reflect"
        ins("t_production_scan", i_scan_id=7004, i_prod_order_id=601, workstation_id=100, final_yn="Y",
            i_state="RUNNING", i_scan_date="2026-05-30", i_scan_time="2026-05-30 03:00", scan_type="SERIAL",
            i_serial_qty=100, i_shift="D001001", i_reflect="N")
        bc.build_db(DJ, "DJVN1")
        check("(e) PO 601 (sau moc chi quet N/NULL) bi loai, 602 giu: %s" % ids(DJ, "fact_production_order", "po_id"),
              ids(DJ, "fact_production_order", "po_id") == "602")
        check("(e) fact scan chi 7002: %s" % ids(DJ, "fact_production_scan", "scan_id"),
              ids(DJ, "fact_production_scan", "scan_id") == "7002")
        st = {}
        e = bc.check_db(DJ, "DJVN1", st)
        check("(e) _check_po_go_live im (khong thieu / thua PO) %s" % e,
              not [x for x in e if "thieu" in x or "thua" in x or "!=" in x or "i_reflect" in x])
        check("(e) dem bo vi reflect chi tu moc: 2 luot / 13 sp %s"
              % ((st.get("scan_reflect_dropped"), st.get("scan_reflect_dropped_qty")),),
              st.get("scan_reflect_dropped") == 2 and str(st.get("scan_reflect_dropped_qty")) in ("13", "13.0"))
        # Dot bien: SCAN_FILTER khong reflect -> fact_filter giu 601 (co quet sau moc), kiem PO doc lap bao thua 601
        bc.SCAN_FILTER = OLD_SCAN_FILTER
        try:
            bc.build_db(DJ, "DJVN1")
            e = bc.check_db(DJ, "DJVN1")
        finally:
            bc.SCAN_FILTER = real_scan
        check("(e) dot bien SCAN_FILTER khong reflect -> _check_po_go_live bao thua po_id 601 %s" % e,
              any(x.startswith("fact_production_order thua 1 PO") and x.endswith("po_id 601") for x in e))
        bc.build_db(DJ, "DJVN1")
        e = bc.check_db(DJ, "DJVN1")
        check("(e) dung lai that -> sach %s" % e, not [x for x in e if "thieu" in x or "thua" in x or "i_reflect" in x])
    finally:
        bc.SCAN_FILTER = real_scan
        sh(["docker", "rm", "-f", "-v", cname])
        restore_env(saved)


real_scan = bc.SCAN_FILTER
if docker_ok():
    main()
else:
    check("docker / image %s khong co" % "sun-postgres", False)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
