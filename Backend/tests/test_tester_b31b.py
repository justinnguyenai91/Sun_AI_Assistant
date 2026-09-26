# -*- coding: utf-8 -*-
"""B31b — kiem thu doc lap (tester): fact_production_order.defect_qty = tong loi MANUAL cua lenh, --check doc lap,
check_api cot `loi` (tru loi ghi sau lan chup, LECH ghi du lieu moi hon kho).

Ca co tinh lam hong:
  * tinh: _snap_day / newer qua ranh gioi 31/12 -> 01/01 (gio VN), recorded_at khong mui gio / hong / rong;
    _late_cond ngay co dau nhay; _po_defect_raw_sql nha may co dau nhay, DJVN co moc go-live.
  * docker: dot bien core_35 bo loc level (loi vat tu 2,5 lot vao), bo UPDATE = 0; dot bien core_30 cong ca
    DELETED, dem trung serial + model; input_type chu thuong / co dau cach; i_state NULL; qty am / phan so;
    loi tro PO DELETED; bang loi rong; loi MANUAL khoa ngoai tro PO nha may khac CUNG id co ngay sau lan chup
    (check_api _LATE khong duoc tru loi khong nam trong defect_qty).

Chay:  python tests/test_tester_b31b.py   (tu thu muc Backend). Khong goi Groq / MES.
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


class _S:
    def __init__(self, used_at):
        self.used_at = used_at


# ---------------------------------------------------------------------------- tinh
check("_snap_day rong -> None", ca._snap_day(_S([])) is None)
check("_snap_day 31/12 17:00Z -> 01/01 nam sau (gio VN)",
      ca._snap_day(_S([("FAC01", "2026-12-31T17:00:00Z")])) == "2027-01-01")
check("_snap_day 31/12 16:59Z -> 31/12", ca._snap_day(_S([("FAC01", "2026-12-31T16:59:59Z")])) == "2026-12-31")
check("_snap_day khong mui gio = UTC", ca._snap_day(_S([("FAC01", "2026-09-18T18:00:00")])) == "2026-09-19")
check("_snap_day +07:00 giu ngay", ca._snap_day(_S([("FAC01", "2026-12-31T23:59:00+07:00")])) == "2026-12-31")
check("_snap_day hong -> None", ca._snap_day(_S([("FAC01", "hom qua")])) is None)
check("_snap_day lay nhom VUA chon (cuoi danh sach)",
      ca._snap_day(_S([("FAC01", "2026-09-01T01:00:00Z"), ("DJVN1", "2026-09-18T01:00:00Z")])) == "2026-09-18")
import datetime as _dt  # noqa: E402
check("newer qua nam: chup 31/12 17:00Z (01/01 VN) > raw 31/12",
      ca.newer([("FAC01", "2026-12-31T17:00:00Z")], {"FAC01": _dt.date(2026, 12, 31)})
      == [("FAC01", "2027-01-01", "2026-12-31")])
check("newer: nha may la khong co raw -> bo qua", ca.newer([("XYZ", "2027-01-05T00:00:00Z")],
                                                            {"FAC01": _dt.date(2026, 12, 31)}) == [])
check("newer: trung lap chi mot dong", len(ca.newer([("FAC01", "2027-01-05T00:00:00Z")] * 3,
                                                   {"FAC01": _dt.date(2026, 12, 31)})) == 1)
check("_late_cond escape dau nhay", ca._late_cond("2026-09-18'; DROP") == "date > '2026-09-18''; DROP'")
check("_po_defect_raw_sql escape nha may", "= 'FA''C'" in bc._po_defect_raw_sql("FA'C"))
_dj = bc._po_defect_raw_sql("DJVN1")
check("_po_defect_raw_sql DJVN co moc go-live cho PO va loi", _dj.count("2026-06-01") >= 2)
check("PO_COLS loi: defectQty None/chuoi/am", ca.PO_COLS["loi"]({"defectQty": None}) == 0.0
      and ca.PO_COLS["loi"]({}) == 0.0 and ca.PO_COLS["loi"]({"defectQty": -2}) == -2.0)

CORE35, CORE30 = "core_35_po_defect.sql", "core_30_defect.sql"
QTY_CASE = ("       CASE WHEN sp.process_defect_id IS NOT NULL THEN sp.n::numeric\n"
            "            WHEN mo.process_defect_id IS NOT NULL THEN mo.defect_qty::numeric\n"
            "            ELSE 1::numeric END        AS qty,")
_c30 = open(os.path.join(bc.SQL_DIR, CORE30), encoding="utf-8").read()
check("mau dot bien core_30 con khop", QTY_CASE in _c30 and "WHERE :defect_filter\nUNION ALL" in _c30)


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
    tmp = tempfile.mkdtemp(prefix="sun_test_b31b_")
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
        dfx = dict(workstation_id=100, defect_date="2026-09-17", shift="D001001", i_state="RUNNING")
        pd = lambda i, **kw: ins("t_process_defect", **dict(dict(process_defect_id=i, **dfx), **kw))  # noqa: E731

        # ---- bang loi rong: moi PO = 0, --check DAT
        bc.build_db(db, "FAC01")
        check("bang loi rong -> 500 = 0", q("SELECT defect_qty::text FROM mes_core.fact_production_order") == ["0"])
        check("bang loi rong -> --check DAT", bc.check_db(db, "FAC01") == [])

        po(501)
        po(502)
        po(503, i_state="DELETED")
        # 500: MANUAL serial 1 nhan + model 5 (hai loi rieng) = 6
        pd(2000, i_prod_order_plan_id=500, input_type="MANUAL", register_type="D062001")
        ins("t_serial_process_defect", process_defect_id=2000, label_id=7)
        pd(2001, i_prod_order_plan_id=500, input_type="MANUAL", register_type="D062002")
        ins("t_model_process_defect", process_defect_id=2001, defect_qty=5)
        # 500: MOT loi vua co serial (2 nhan) vua co model 3 -> theo core_30 serial truoc = 2 (khong 5)
        pd(2002, i_prod_order_plan_id=500, input_type="MANUAL", register_type="D062001")
        ins("t_serial_process_defect", process_defect_id=2002, label_id=11)
        ins("t_serial_process_defect", process_defect_id=2002, label_id=12)
        ins("t_model_process_defect", process_defect_id=2002, defect_qty=3)
        # 500: DELETED model 50 -> khong tinh
        pd(2003, i_prod_order_plan_id=500, input_type="MANUAL", register_type="D062002", i_state="DELETED")
        ins("t_model_process_defect", process_defect_id=2003, defect_qty=50)
        # 500: loi vat tu cung PO 2.5 -> khong tinh
        ins("t_part_defect", part_defect_id=3000, line_id=1, process_id=10, workstation_id=100, material_id=40,
            prod_order_id=500, defect_qty=2.5, defect_date="2026-09-17", shift="D001001", i_state="RUNNING")
        # 501: input_type chu thuong / co dau cach / NULL -> khong phai 'MANUAL'
        pd(2010, i_prod_order_plan_id=501, input_type="manual", register_type="D062002")
        ins("t_model_process_defect", process_defect_id=2010, defect_qty=4)
        pd(2011, i_prod_order_plan_id=501, input_type=" MANUAL", register_type="D062002")
        ins("t_model_process_defect", process_defect_id=2011, defect_qty=4)
        pd(2012, i_prod_order_plan_id=501, input_type=None, register_type="D062002")
        # 502: qty am va phan so: -3 + 0.3333333 -> -2.6666667 (bao dung so, khong giau)
        pd(2020, i_prod_order_plan_id=502, input_type="MANUAL", register_type="D062002")
        ins("t_model_process_defect", process_defect_id=2020, defect_qty=-3)
        pd(2021, i_prod_order_plan_id=502, input_type="MANUAL", register_type="D062002")
        ins("t_model_process_defect", process_defect_id=2021, defect_qty=0.3333333)
        # loi tro PO DELETED 503 -> khong co lenh nao nhan
        pd(2030, i_prod_order_plan_id=503, input_type="MANUAL", register_type="D062002")
        # 501: loi MANUAL khoa ngoai tro PO 501 cua DJVN1 (cung id), ngay 25/09 (sau lan chup 18/09)
        pd(2040, i_prod_order_plan_id=501, i_prod_order_plan_factory_code="DJVN1", input_type="MANUAL",
           register_type="D062002", defect_date="2026-09-25")
        ins("t_model_process_defect", process_defect_id=2040, defect_qty=8)

        bc.build_db(db, "FAC01")
        got = q("SELECT string_agg(po_id || ':' || defect_qty, ',' ORDER BY po_id) FROM mes_core.fact_production_order")
        check("so kho: 500 = 1 + 5 + 2 = 8, 501 = 0, 502 = -2.6666667 %s" % got,
              got == ["500:8,501:0,502:-2.6666667"])
        e = bc.check_db(db, "FAC01")
        check("--check DAT tren du lieu hong hop le %s" % e,
              not any(x.startswith("fact_production_order.defect_qty") for x in e))

        # ---- check_api: _LATE chi duoc tru loi da nam trong defect_qty
        p = ca.Period("FAC01", "2026-09-01", "2026-09-30")
        sql = ca._po_sql(p, "po_id", "2026-09-18").replace("core.", "mes_core.")
        rows = {r.split("|")[0]: r.split("|")[4] for r in q(sql)}
        check("check_api loi 501 khong bi tru loi cua lenh DJVN1 cung id (can 0, duoc %s)" % rows.get("501"),
              rows.get("501") in ("0", "0.0"))
        check("check_api loi 500 khong doi (khong co loi sau chup) %s" % rows.get("500"), rows.get("500") == "8")

        # ---- dot bien: --check phai SAI
        def mutant(name, fname, pairs):
            d = sql_dir(tmp, name, fname, pairs)
            bc.build_db(db, "FAC01", sql_dir=d)
            got = q("SELECT string_agg(po_id || ':' || defect_qty, ',' ORDER BY po_id) "
                    "FROM mes_core.fact_production_order")
            e = bc.check_db(db, "FAC01")
            check("dot bien %s (%s): --check bao defect_qty lech %s" % (name, got, e),
                  any(x.startswith("fact_production_order.defect_qty lech") for x in e))
        # bo loc level la dot bien TUONG DUONG: loi vat tu co input_type NULL va src_id khong nam trong
        # t_process_defect -> hai lop loc khac da chan; chi kiem so khong doi
        d = sql_dir(tmp, "bo_level", CORE35, [("f.level = 'product' AND ", "")])
        bc.build_db(db, "FAC01", sql_dir=d)
        check("bo loc level (tuong duong) van 500 = 8", q("SELECT defect_qty::text FROM mes_core.fact_production_order "
                                                          "WHERE po_id = 500") == ["8"])
        mutant("bo_update_0", CORE35, [("UPDATE mes_core_new.fact_production_order SET defect_qty = 0;", "")])
        mutant("cong_deleted", CORE30, [("WHERE :defect_filter\nUNION ALL", "WHERE true\nUNION ALL")])
        mutant("trung_serial_model", CORE30,
               [(QTY_CASE, "       (coalesce(sp.n, 0) + coalesce(mo.defect_qty, 0) + CASE WHEN sp.process_defect_id "
                           "IS NULL AND mo.process_defect_id IS NULL THEN 1 ELSE 0 END)::numeric AS qty,")])
        bc.build_db(db, "FAC01")
        check("dung lai ban that -> khong loi defect_qty",
              not any(x.startswith("fact_production_order.defect_qty") for x in bc.check_db(db, "FAC01")))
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
