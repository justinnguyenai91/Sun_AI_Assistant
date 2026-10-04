# -*- coding: utf-8 -*-
"""Kiem thu doc lap fact_stock_move (B03e2a) — ca bien them ngoai test_build_core_move_hong.py.

Chay:  python tests/test_build_core_move_kiemthu.py   (tu thu muc Backend). Khong goi Groq / MES.
Container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung bien do.
"""
import io
import logging
import os
import re
import secrets
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import ENV_KEYS, IMAGE, Env, docker_ok, insert, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout)
fails = 0
n_checks = 0


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def raises(fn):
    try:
        fn()
    except bc.CoreError:
        return True
    except Exception:  # noqa: BLE001
        return False
    return False


# ---------------------------------------------------------------- (k1) move_filter thuan Python
check("(k1) kind la 'XX' -> CoreError", raises(lambda: bc.move_filter("XX", "FAC01")))
check("(k1) kind chu thuong 'gr' -> CoreError", raises(lambda: bc.move_filter("gr", "FAC01")))
check("(k1) kind rong -> CoreError", raises(lambda: bc.move_filter("", "DJVN1")))
f = bc.move_filter("GR", "FAC01")
check("(k1) TMS khong moc (B09c2b6: + bo nhan chet): %s" % f, f == "r.i_state <> 'DELETED' AND " + bc.label_live("r"))
f = bc.move_filter("GI", "DJVN1")
check("(k1) DJVN GI co moc 2026-06-01 tren ngay xuat, ngay NULL di qua: %s" % f,
      f.startswith("g.i_state <> 'DELETED' AND ") and "2026-06-01" in f and "g.i_good_issue_date::date" in f
      and "IS NULL" in f)
check("(k1) nha may la -> khong moc (nhu cac fact khac)",
      bc.move_filter("GI", "XYZ") == "g.i_state <> 'DELETED' AND " + bc.label_live("g"))
_old = dict(bc.GO_LIVE_MONTH)
try:
    bc.GO_LIVE_MONTH["DJVN1"] = "2026-13"
    check("(k1) moc sai dang -> CoreError", raises(lambda: bc.move_filter("GR", "DJVN1")))
finally:
    bc.GO_LIVE_MONTH.clear()
    bc.GO_LIVE_MONTH.update(_old)
with open(os.path.join(os.path.dirname(bc.__file__), "sql", "core_80_move.sql"), encoding="utf-8") as fh:
    _mv = fh.read()
check("(k1) cot core khong nam trong danh sach cam", not any(
    re.search(r"\bAS\s+%s\b" % re.escape(c), _mv, re.I) for c in bc.FORBIDDEN_COLUMNS))


def gr(db, rid, **kw):
    base = dict(gr_result_id=rid, i_gr_plan_id=1, label_id=rid, label_no="LB%d" % rid, bin_id=1,
                i_good_receipt_qty=5, i_good_receipt_date="2026-09-01", i_state="RUNNING")
    base.update(kw)
    insert(db, "t_good_receipt_result", "FAC01", **base)


def gi(db, rid, **kw):
    base = dict(gi_result_id=rid, i_gi_plan_id=12, label_id=rid, label_no="LB%d" % rid, bin_id=1, gi_qty=1.25,
                i_good_issue_date="2026-09-03", i_state="RUNNING")
    base.update(kw)
    insert(db, "t_good_issue_result", "FAC01", **base)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bcmk_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        E.seed_base()
        ins = lambda t, **kw: insert(db, t, "FAC01", **kw)  # noqa: E731
        ins("t_md_uom", i_uom_id=1, i_code="Kg", i_name="kg", i_state="RUNNING")
        ins("t_md_material_master", i_material_master_id=41, i_code="VT-한글", i_name="vật tư 한국어 ñ",
            i_state="DELETED", i_main_unit=1)
        ins("t_md_bin", i_bin_id=1, i_code="B1", i_name="Bin 1", i_state="RUNNING")
        ins("t_md_good_receipt_plan", i_gr_plan_id=1, gr_no="GR1", plan_date="2026-09-01", plan_qty=10,
            gr_type="D020001", material_id=41, i_state="RUNNING")
        ins("t_md_purchase_gr_plan", i_gr_plan_id=1, pur_order_no="PUR1")
        ins("t_md_good_issue_plan", i_gi_plan_id=12, gi_no="GI12", plan_date="2026-09-01", plan_qty=10,
            gi_type="D020005", material_id=40, i_state="RUNNING")
        ins("t_md_production_gi_plan", i_gi_plan_id=12, line_id=1, i_prod_order_id=500)

        # (k2) bang nhap/xuat RONG -> dung 0, --check khong loi nhap/xuat, bang ton tai 0 dong
        rc = E.run()
        st = {}
        e = [x for x in bc.check_db(db, "FAC01", st) if "stock_move" in x]
        check("(k2) raw rong -> dung 0, check sach %s" % e, rc == 0 and e == [])
        check("(k2) fact_stock_move 0 dong", E.n("fact_stock_move") == 0)
        check("(k2) stats rong %s" % (st.get("move_by_kind"),), st.get("move_by_kind") == {}
              and st.get("move_key_diff") == (0, 0))

        # (k3) ranh gioi nam 31/12 - 01/01 (TMS khong moc) -> giu ca hai, dem theo thang dung
        gr(db, 10, i_good_receipt_date="2025-12-31")
        gr(db, 11, i_good_receipt_date="2026-01-01")
        # (k4) nhan 700: 20 DELETED, 21 DELETED, 22 song -> giu 22
        gr(db, 20, label_id=700, label_no="L700", i_state="DELETED")
        gr(db, 21, label_id=700, label_no="L700", i_state="DELETED")
        gr(db, 22, label_id=700, label_no="L700")
        # (k5) nhan 701: 30 HIDDEN (id nho) + 31 RUNNING -> giu 30 (HIDDEN la dong song)
        gr(db, 30, label_id=701, label_no="L701", i_state="HIDDEN")
        gr(db, 31, label_id=701, label_no="L701")
        # (k6) nhan 702: 40 va 41 KHAC noi dung (so luong) -> giu 40, dem "khac noi dung" = 1
        gr(db, 40, label_id=702, label_no="L702", i_good_receipt_qty=3)
        gr(db, 41, label_id=702, label_no="L702", i_good_receipt_qty=9)
        # (k7) nhap so luong am -> giu nguyen so MES, dem qty<=0 GR
        gr(db, 50, i_good_receipt_qty=-5)
        # (k8) id nho hon nhung chen sau (thu tu vat ly nguoc): nhan 703, chen 61 truoc 60 -> giu 60
        gr(db, 61, label_id=703, label_no="L703")
        gr(db, 60, label_id=703, label_no="L703")
        # (k9) xuat so le double: 0.1 + 0.2 tren hai dong -> tong numeric 0.3 dung
        gi(db, 80, gi_qty=0.1)
        gi(db, 81, gi_qty=0.2)
        rc = E.run()
        st = {}
        e = [x for x in bc.check_db(db, "FAC01", st) if "stock_move" in x]
        check("(k3-k9) dung 0, check sach %s" % e, rc == 0 and e == [])
        got = E.q("SELECT coalesce(string_agg(kind || src_id, ',' ORDER BY kind DESC, src_id), '') "
                  "FROM mes_core.fact_stock_move")[0]
        check("(k3-k8) dong giu %s" % got, got == "GR10,GR11,GR22,GR30,GR40,GR50,GR60,GI80,GI81")
        m = E.q("SELECT to_char(date, 'YYYY-MM') || '=' || count(*) FROM mes_core.fact_stock_move WHERE src_id IN (10, 11) "
                "AND kind = 'GR' GROUP BY to_char(date, 'YYYY-MM') ORDER BY 1")
        check("(k3) 2025-12 va 2026-01 moi thang 1 dong %s" % m, m == ["2025-12=1", "2026-01=1"])
        check("(k6) nhan trung (nhan/dong bo/khac noi dung) %s" % (st.get("move_label_dup"),),
              st.get("move_label_dup") == (3, 3, 1))
        check("(k7) qty <= 0 GR 1 %s" % st.get("move_nonpositive"), (st.get("move_nonpositive") or {}).get("GR") == 1)
        q = E.q("SELECT qty::text FROM mes_core.fact_stock_move WHERE kind='GR' AND src_id=50")
        check("(k7) qty am giu nguyen %s" % q, q == ["-5"])
        s = E.q("SELECT sum(qty)::text FROM mes_core.fact_stock_move WHERE kind='GI'")[0]
        check("(k9) tong xuat 0.1+0.2 = 0.3 (numeric) %s" % s, s in ("0.3", "0.30"))
        u = E.q("SELECT material_code || '|' || material_name || '|' || coalesce(unit, '<NULL>') "
                "FROM mes_core.fact_stock_move WHERE kind='GR' AND src_id=10")
        check("(k10) vat tu DELETED van ra ma, tieng Han/Viet giu nguyen, don vi KG %s" % u,
              u == ["VT-한글|vật tư 한국어 ñ|KG"])
        # (k11) tu tay doi date core 1 dong -> doc lap bat
        E.q("UPDATE mes_core.fact_stock_move SET date = date + 1 WHERE kind='GR' AND src_id=11")
        e = [x for x in bc.check_db(db, "FAC01") if "stock_move" in x]
        check("(k11) sua date -> SAI %s" % e, any("doc lap" in x for x in e))
        # (k12) sua material_code -> doc lap bat
        E.run()
        E.q("UPDATE mes_core.fact_stock_move SET material_code = 'M1' WHERE kind='GR' AND src_id=22")
        e = [x for x in bc.check_db(db, "FAC01") if "stock_move" in x]
        check("(k12) sua material_code -> SAI %s" % e, any("doc lap" in x for x in e))
        # (k13) doi kind GR->GI mot dong (src_id khong trung) -> SAI
        E.run()
        E.q("UPDATE mes_core.fact_stock_move SET kind = 'GI', move_type = 'production' WHERE kind='GR' AND src_id=30")
        e = [x for x in bc.check_db(db, "FAC01") if "stock_move" in x]
        check("(k13) doi kind -> SAI %s" % e, bool(e))
        # (k14) B03e2c: cot cam RIENG tung bang. Tu tay them cot vao core -> --check phai bat; `remark` hop le
        # o fact_inspection nen khong duoc cam chung
        E.run()
        E.q("ALTER TABLE mes_core.fact_stock_move ADD COLUMN currency text")
        e = [x for x in bc.check_db(db, "FAC01") if "cot cam" in x]
        check("(k14) fact_stock_move co currency -> SAI %s" % e, any("fact_stock_move.currency" in x for x in e))
        E.run()
        E.q("ALTER TABLE mes_core.fact_stock_move ADD COLUMN remark text")
        e = [x for x in bc.check_db(db, "FAC01") if "cot cam" in x]
        check("(k14) fact_stock_move co remark -> SAI %s" % e, any("fact_stock_move.remark" in x for x in e))
        E.run()
        E.q("ALTER TABLE mes_core.fact_loss_time ADD COLUMN html_content oid")
        e = [x for x in bc.check_db(db, "FAC01") if "cot cam" in x]
        check("(k14) fact_loss_time co html_content -> SAI %s" % e,
              any("fact_loss_time.html_content" in x for x in e))
        # i_usr_log_* = danh tinh nguoi ghi (core_80 ghi ro KHONG lay)
        E.run()
        E.q("ALTER TABLE mes_core.fact_stock_move ADD COLUMN i_usr_log_i text")
        e = [x for x in bc.check_db(db, "FAC01") if "cot cam" in x]
        check("(k14) fact_stock_move co i_usr_log_i -> SAI %s" % e, any("fact_stock_move.i_usr_log_i" in x for x in e))
        # ten co ngoac kep chu hoa van la cung mot cot cam -> so khong phan biet hoa/thuong
        E.run()
        E.q('ALTER TABLE mes_core.fact_stock_move ADD COLUMN "Currency" text')
        e = [x for x in bc.check_db(db, "FAC01") if "cot cam" in x]
        check("(k14) fact_stock_move co \"Currency\" -> SAI %s" % e, any("fact_stock_move.Currency" in x for x in e))
        # B03e2d: khoang trang thua trong ten cot ("currency ") van la cot cam
        E.run()
        E.q('ALTER TABLE mes_core.fact_stock_move ADD COLUMN "currency " text')
        e = [x for x in bc.check_db(db, "FAC01") if "cot cam" in x]
        check("(k14) fact_stock_move co \"currency \" -> SAI %s" % e, any("fact_stock_move.currency " in x for x in e))
        E.run()
        E.q("ALTER TABLE mes_core.fact_loss_time ADD COLUMN i_usr_log_i text")
        e = [x for x in bc.check_db(db, "FAC01") if "cot cam" in x]
        check("(k14) fact_loss_time co i_usr_log_i -> SAI %s" % e, any("fact_loss_time.i_usr_log_i" in x for x in e))
        E.run()
        has = E.q("SELECT count(*) FROM information_schema.columns WHERE table_schema = 'mes_core' "
                  "AND table_name = 'fact_inspection' AND column_name = 'remark'")
        e = [x for x in bc.check_db(db, "FAC01") if "cot cam" in x]
        check("(k14) dung lai sach: khong cot cam du fact_inspection co remark %s %s" % (has, e),
              has == ["1"] and e == [])
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_ENV0)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
