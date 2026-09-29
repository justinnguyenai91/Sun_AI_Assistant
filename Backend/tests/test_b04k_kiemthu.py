# -*- coding: utf-8 -*-
"""Kiem thu doc lap B04k (kind 'RT' tu t_stock_movement_adjustment_history) — ca co tinh lam hong.

(k1) ranh gioi nam UTC+7: 31/12 16:59:59.999 UTC -> 31/12 VN, 31/12 17:00 UTC -> 01/01 VN; 23:59 UTC -> hom sau.
(k2) trung id giua kind: gr_result_id = stock_mov_adj_his_id -> hai dong khac kind, kg ncc_da_nhap chi dem GR.
(k3) phieu mua (D020001) co RETURN am -> giu dau, move_type purchase, khong vao canh ncc_da_nhap.
(k4) nhan doi vat tu: nhan RT tro vat tu khac ke hoach -> material_code theo ke hoach, --check chi dem.
(k5) ma thao tac viet thuong / co khoang trang -> KHONG phai RETURN (bo), --check sach.
(k6) stock_qty_change NULL, process_time NULL -> giu voi NULL, --check sach.
(k7) phieu khong ton tai / phieu khong co bang con -> dong giu, --check phai bao (khong mat am tham).
(k8) trung stock_mov_adj_his_id trong raw -> --check bao trung (kind, src_id).
(k9) fact_stock_onhand / fact_stock_month khong doi khi them dong RT; facts_daily_move = fact_stock_move theo kind.
(k10) check_api._gr_kho cong GR + RT, khong cong GI (bat SQL).

Chay:  python tests/test_b04k_kiemthu.py   (tu thu muc Backend). Khong goi Groq / MES.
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

from _fact_base import ENV_KEYS, IMAGE, Env, docker_ok, insert, restore_env, sh, start_db  # noqa: E402
from _move_base import gr, ids, move_errs, seed_plans  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
RETURN, CANCEL = "D026012", "D026013"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def rt(db, hid, **kw):
    base = dict(stock_mov_adj_his_id=hid, i_gr_plan_id=3, label_id=800, bin_id=1, operation_type=RETURN,
                stock_qty_change=10, process_time="2026-08-10 03:00", i_dte_log_i="2026-08-10 03:00",
                i_state="RUNNING")
    base.update(kw)
    insert(db, "t_stock_movement_adjustment_history", "FAC01", **base)


def k10_gr_kho():
    """Khong can docker: bat SQL cua _gr_kho."""
    seen = []
    real = ca.kho
    try:
        ca.kho = lambda sql, cols: seen.append(sql) or {}
        for nguon in (ca.NGUON_FACTS, "core"):
            real_n = ca._nguon
            ca._nguon = nguon
            try:
                ca._gr_kho(type("P", (), {"fac": "FAC01"})(), "production", {"LR1"})
            finally:
                ca._nguon = real_n
        ca._gr_kho(type("P", (), {"fac": "FAC01"})(), "production", set())
    finally:
        ca.kho = real
    check("(k10) _gr_kho 2 truy van (tap phieu rong -> khong hoi) %d" % len(seen), len(seen) == 2)
    check("(k10) _gr_kho kind IN ('GR', 'RT') ca hai nguon %s" % seen,
          all("kind IN ('GR', 'RT')" in s and "'GI'" not in s for s in seen))


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b04kkt_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q = E.q
        E.seed_base()
        seed_plans(db, "FAC01")
        ins = lambda t, **kw: insert(db, t, "FAC01", **kw)  # noqa: E731
        ins("t_md_good_receipt_plan", i_gr_plan_id=3, gr_no="GR3RT", plan_date="2026-08-01", plan_qty=10,
            gr_type="D020004", material_id=40, i_state="RUNNING")
        ins("t_md_production_gr_plan", i_gr_plan_id=3, line_id=1, prod_order_id=500)
        ins("t_label", label_id=800, label_no="TL800", i_state="RUNNING")
        # Ton theo nhan + ton cuoi ky co san truoc khi co RT (k9)
        ins("t_stock_movement", stock_movement_id=5000, label_id=900, i_gr_plan_id=1, bin_id=1, stock_status="D025001",
            stock_qty=3, gr_qty=5, gr_date="2026-08-01 01:00", i_state="RUNNING")
        ins(bc.STOCK_SOURCE["warehouse"], stock_closing_report_closing_qty_id=7000, stock="WH1", closing_qty=10,
            month="2026-08", material_id="40", material_code="M1", material_desc="m1", unit_id="EA", lot_no="LOT1",
            i_state="RUNNING")
        gr(db, "FAC01", 100, label_id=900, label_no="LB900", i_good_receipt_date="2026-08-01")   # mua, NCC PT60
        rc = E.run()
        check("dung nen rc=%s" % rc, rc == 0)
        snap_sql = ("SELECT md5(coalesce(string_agg(t::text, ';' ORDER BY t::text), '')) FROM mes_core.%s t")
        before = {t: q(snap_sql % t)[0] for t in ("fact_stock_onhand", "fact_stock_month")}
        ncc0 = q("SELECT coalesce(sum(n_rows), 0) FROM mes_core.kg_edge WHERE rel = 'ncc_da_nhap'")

        # ---------------------------------------------------------------- them dong RT
        r = lambda hid, **kw: rt(db, hid, **kw)  # noqa: E731
        r(1, process_time="2025-12-31 16:59:59.999")     # (k1) 23:59:59 VN 31/12
        r(2, process_time="2025-12-31 17:00")            # (k1) 00:00 VN 01/01
        r(3, process_time="2026-08-31 23:59:59")         # (k1) 06:59 VN 01/09
        r(100, i_gr_plan_id=1, stock_qty_change=-12, label_id=900)    # (k2)(k3) trung id GR100, RETURN am phieu mua
        r(101, i_gr_plan_id=1, operation_type=CANCEL, stock_qty_change=-5, label_id=900)
        # (k4) nhan 801 tro vat tu M2 (41) trong khi phieu 3 la M1
        ins("t_label_detail", label_detail_id=71, i_material_id=41, i_state="RUNNING")
        ins("t_label", label_id=801, label_no="TL801", label_detail_id=71, i_state="RUNNING")
        r(4, label_id=801)
        r(5, operation_type="d026012")                   # (k5) viet thuong
        r(6, operation_type=" D026012")                  # (k5) khoang trang
        r(7, stock_qty_change=None)                      # (k6)
        r(8, process_time=None)                          # (k6)
        rc = E.run()
        st = {}
        e = move_errs(db, "FAC01", st)
        check("(k*) dung rc=%s, --check sach %s" % (rc, e), rc == 0 and e == [])
        got = ids(db, "kind = 'RT'")
        check("(k*) giu RT1,2,3,4,7,8,100,101; bo 5,6: %s" % got, got == "RT1,RT2,RT3,RT4,RT7,RT8,RT100,RT101")
        d = dict(ln.split("|", 1) for ln in q("SELECT src_id || '|' || coalesce(date::text, '<NULL>') FROM "
                                              "mes_core.fact_stock_move WHERE kind = 'RT'"))
        check("(k1) ngay VN: 1=31/12/2025, 2=01/01/2026, 3=01/09/2026 %s" % d,
              d.get("1") == "2025-12-31" and d.get("2") == "2026-01-01" and d.get("3") == "2026-09-01")
        k2 = q("SELECT kind || '|' || move_type || '|' || qty::text FROM mes_core.fact_stock_move WHERE src_id = 100 "
               "ORDER BY kind")
        check("(k2)(k3) src_id 100 co ca GR (5) va RT purchase (-12) %s" % k2,
              k2 == ["GR|purchase|5", "RT|purchase|-12"])
        ncc1 = q("SELECT coalesce(sum(n_rows), 0) FROM mes_core.kg_edge WHERE rel = 'ncc_da_nhap'")
        check("(k3) canh ncc_da_nhap khong doi khi them RT mua %s -> %s" % (ncc0, ncc1), ncc0 == ncc1 and ncc0 != ["0"])
        m4 = q("SELECT material_code FROM mes_core.fact_stock_move WHERE kind = 'RT' AND src_id = 4")
        check("(k4) vat tu theo ke hoach M1 %s" % m4, m4 == ["M1"])
        ld = (st.get("move_label_diff") or {}).get("RT")
        check("(k4) --check dem RT nhan khac vat tu 1 %s" % (ld,), ld is not None and ld[0] == 1)
        k6 = q("SELECT src_id || '|' || coalesce(qty::text, '<NULL>') || '|' || coalesce(date::text, '<NULL>') "
               "FROM mes_core.fact_stock_move WHERE kind = 'RT' AND src_id IN (7, 8) ORDER BY src_id")
        check("(k6) qty NULL / date NULL giu %s" % k6, k6 == ["7|<NULL>|2026-08-10", "8|10|<NULL>"])
        after = {t: q(snap_sql % t)[0] for t in ("fact_stock_onhand", "fact_stock_month")}
        check("(k9) fact_stock_onhand / fact_stock_month khong doi %s %s" % (before, after), before == after)
        n_on = q("SELECT count(*) FROM mes_core.fact_stock_onhand")
        check("(k9) onhand co du lieu de so (khong so rong) %s" % n_on, n_on != ["0"])
        dm = q("SELECT (SELECT string_agg(kind || ':' || n || ':' || coalesce(s::text, '-'), ',' ORDER BY kind) FROM "
               "(SELECT kind, count(*) n, sum(qty) s FROM mes_core.fact_stock_move GROUP BY kind) a) = "
               "(SELECT string_agg(kind || ':' || n || ':' || coalesce(s::text, '-'), ',' ORDER BY kind) FROM "
               "(SELECT kind, sum(rows) n, sum(qty) s FROM mes_core.facts_daily_move GROUP BY kind) b)")
        check("(k9) facts_daily_move = fact_stock_move theo kind %s" % dm, dm == ["t"])

        # ---------------------------------------------------------------- (k7) phieu la / khong bang con
        r(20, i_gr_plan_id=999)
        ins("t_md_good_receipt_plan", i_gr_plan_id=4, gr_no="GR4", plan_date="2026-08-01", plan_qty=1,
            gr_type="D020004", material_id=40, i_state="RUNNING")
        r(21, i_gr_plan_id=4)
        rc = E.run()
        e = move_errs(db, "FAC01")
        got = ids(db, "kind = 'RT' AND src_id IN (20, 21)")
        check("(k7) dong phieu la / khong bang con van giu %s" % got, got == "RT20,RT21")
        check("(k7) --check bao move_type/material NULL (khong mat am tham) rc=%s %s" % (rc, e),
              any(x.startswith("fact_stock_move.move_type NULL") for x in e)
              and any(x.startswith("fact_stock_move.material_code NULL") for x in e))
        q("DELETE FROM public.t_stock_movement_adjustment_history WHERE stock_mov_adj_his_id IN (20, 21)")

        # ---------------------------------------------------------------- (k8) trung id raw
        r(2, process_time="2026-08-15 03:00", stock_qty_change=1)
        rc = E.run()
        e = move_errs(db, "FAC01")
        check("(k8) trung stock_mov_adj_his_id -> --check SAI trung (kind, src_id) rc=%s %s" % (rc, e),
              any("trung (kind, src_id)" in x for x in e))
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
k10_gr_kho()
if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_ENV0)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
