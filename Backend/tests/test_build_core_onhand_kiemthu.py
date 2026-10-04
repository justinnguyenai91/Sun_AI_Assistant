# -*- coding: utf-8 -*-
"""Ca bien cua nguoi kiem thu cho fact_stock_onhand (B03e3). Chay tu Backend cua worktree (cwd), container tam
sun_test_<ngau nhien>, thu muc mkdtemp. Khong dung sun_dw."""
import io
import logging
import os
import secrets
import shutil
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from _fact_base import ENV_KEYS, Env, docker_ok, insert, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def raises(fn, *a):
    try:
        fn(*a)
        return False
    except bc.CoreError:
        return True


# ---- ham thuan
check("as_of 31/12", bc.as_of_date("raw_tms_20261231") == "2026-12-31")
check("as_of 01/01", bc.as_of_date("raw_djvn_20270101") == "2027-01-01")
check("as_of 29/02 nam nhuan", bc.as_of_date("raw_tms_20280229") == "2028-02-29")
check("as_of _loading", bc.as_of_date("raw_tms_20260920_loading") == "2026-09-20")
for bad in ("raw_tms_20261332", "raw_tms_20270229", "", None, "RAW_TMS_20260920", "raw_tms_2026092", "tms_review",
            "raw_kr_20260920"):
    check("as_of %r -> CoreError" % (bad,), raises(bc.as_of_date, bad))
for bad in ("", None, "fac01", "DJVN1 ", "TMS", "FAC02", "공장"):
    check("onhand_filter %r -> CoreError" % (bad,), raises(bc.onhand_filter, bad))
for bad in ("XYZ", "", None, "fac01"):
    check("onhand_go_live %r -> CoreError" % (bad,), raises(bc.onhand_go_live, bad))
check("onhand_go_live DJVN/TMS", bc.onhand_go_live("DJVN1") == "2026-06-01" and bc.onhand_go_live("FAC01") == "")


def oh(db, fac, st=None):
    return [e for e in bc.check_db(db, fac, st) if "stock_onhand" in e]


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_tester_oh_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db, q = E.db, E.q
        E.seed_base()
        ins = lambda t, **kw: insert(db, t, "DJVN1", **kw)  # noqa: E731
        ins("t_md_uom", i_uom_id=1, i_code="kg", i_name="kg", i_state="RUNNING")
        ins("t_md_material_master", i_material_master_id=43, i_code="M5", i_name="m5", i_state="RUNNING", i_main_unit=1)
        ins("t_md_material_master", i_material_master_id=44, i_code="M6", i_name="자재6", i_state="RUNNING", i_main_unit=1)
        ins("t_md_bin", i_bin_id=1, i_code="B1", i_name="Bin 1", i_state="RUNNING")
        ins("t_md_good_receipt_plan", i_gr_plan_id=800, gr_no="GR800", plan_date="2026-09-01", plan_qty=20,
            gr_type="D020001", material_id=43, i_state="RUNNING")
        # ke hoach nhap tro vat tu khong ton tai -> phai roi xuong nhanh xuat
        ins("t_md_good_receipt_plan", i_gr_plan_id=801, gr_no="GR801", plan_date="2026-09-01", plan_qty=20,
            gr_type="D020001", material_id=999, i_state="RUNNING")
        ins("t_md_good_issue_plan", i_gi_plan_id=810, gi_no="GI810", plan_date="2026-09-01", plan_qty=5,
            gi_type="D020005", material_id=43, i_state="RUNNING")
        ins("t_md_good_issue_plan", i_gi_plan_id=811, gi_no="GI811", plan_date="2026-09-01", plan_qty=5,
            gi_type="D020005", material_id=44, i_state="RUNNING")

        def smv(sid, **kw):
            base = dict(stock_movement_id=sid, label_id=sid, i_gr_plan_id=800, bin_id=1, stock_status="D025001",
                        operation_type="D026001", gr_date="2026-09-01 08:00", gr_qty=10, total_gi_qty=0, stock_qty=10,
                        i_state="RUNNING")
            base.update(kw)
            ins("t_stock_movement", **base)

        def gi(gid, lab, plan, **kw):
            base = dict(gi_result_id=gid, i_gi_plan_id=plan, label_id=lab, bin_id=1, gi_qty=1,
                        i_good_issue_date="2026-09-10", i_state="RUNNING")
            base.update(kw)
            ins("t_good_issue_result", **base)

        # ---- bang trong
        rc0 = bc.build_db(db, "DJVN1")
        st = {}
        e = oh(db, "DJVN1", st)
        check("bang trong: 0 dong, --check sach %s" % e, e == [] and E.n("fact_stock_onhand") == 0
              and st.get("onhand_rows") == (0, 0))
        # ---- ranh gioi moc go-live DJVN
        smv(1, gr_date="2026-05-31 23:59:59.999")
        smv(2, gr_date="2026-06-01 00:00:00")
        smv(3, gr_date=None)
        smv(4, gr_date="2025-12-31 23:59:59")
        smv(5, gr_date="2026-01-01 00:00:00", stock_qty=-2.5)   # so am giu nguyen
        # nhan NULL: hai dong, khong khu
        smv(6, label_id=None, stock_qty=1)
        smv(7, label_id=None, stock_qty=2)
        # nhan 20: dong id nho DELETED, dong lon HIDDEN -> giu HIDDEN
        smv(20, label_id=20, stock_qty=99, i_state="DELETED")
        smv(21, label_id=20, stock_qty=5, i_state="HIDDEN")
        # B03e3c: vat tu theo NHAN (t_label -> t_label_detail -> danh muc); ke hoach nhap chi du phong
        def lab(lid, did, **kw):
            base = dict(label_id=lid, label_detail_id=did, i_state="RUNNING")
            base.update(kw)
            ins("t_label", **base)

        def det(did, mid, **kw):
            base = dict(label_detail_id=did, i_material_id=mid, i_state="RUNNING")
            base.update(kw)
            ins("t_label_detail", **base)
        # nhan 30 khong ke hoach nhap, xuat tung phan 3 lan -> 1 dong, M5 theo nhan
        smv(30, i_gr_plan_id=None, stock_qty=3)
        for g in (3001, 3002, 3003):
            gi(g, 30, 810)
        lab(30, 130)
        det(130, 43)
        # nhan 31: nhan HIDDEN, chi tiet HIDDEN van ra vat tu (M6); lan xuat (ke hoach M5) khong con dung. Truoc
        # B09c2b6 nhan la DELETED; tu luat 04/10 nhan DELETED bi bo han dong ton
        smv(31, i_gr_plan_id=None, stock_qty=4)
        gi(3101, 31, 810, i_state="DELETED")
        gi(3102, 31, 810)
        lab(31, 131, i_state="HIDDEN")
        det(131, 44, i_state="HIDDEN")
        # nhan 32: chi tiet tro vat tu khong co, ke hoach nhap cung tro vat tu khong co -> NULL, plan_id van 801
        smv(32, i_gr_plan_id=801, stock_qty=6)
        gi(3201, 32, 811, label_no=" 라벨-Nhãn 32 ")
        lab(32, 132)
        det(132, 999)
        # nhan 33: bin khong co trong danh muc -> giu dong, bin NULL
        smv(33, bin_id=77)
        # nhan 34: tro chi tiet cua nha may KHAC (FAC01) — chi tiet 134 cung id o DJVN1 (M6) khong duoc lay
        # -> du phong ke hoach nhap 800 (M5)
        smv(34)
        lab(34, 134, label_detail_factory_code="FAC01")
        det(134, 44)
        # nhan 35: chi tiet mo coi (khong co dong nao) -> du phong ke hoach nhap
        smv(35)
        lab(35, 135)
        # nhan 36: chi tiet khong co vat tu, khong ke hoach nhap -> NULL
        smv(36, i_gr_plan_id=None, stock_qty=7)
        lab(36, 136)
        det(136, None)
        # nhan 37: dong ton tro nhan cua nha may khac; t_label 37 o DJVN1 (M6) khong duoc lay -> ke hoach nhap
        smv(37, label_factory_code="FAC01")
        lab(37, 137)
        det(137, 44)
        # nhan 38: nhan khong tro chi tiet -> ke hoach nhap
        smv(38)
        lab(38, None)
        bc.build_db(db, "DJVN1")
        st = {}
        e = oh(db, "DJVN1", st)
        check("bien: --check sach %s" % e, e == [])
        got = q("SELECT string_agg(concat_ws(':', src_id, coalesce(label_id::text,'-'), coalesce(material_code,'-'), "
                "coalesce(material_source,'-'), coalesce(plan_id::text,'-'), coalesce(label_no,'-'), "
                "coalesce(bin_code,'-'), stock_qty, before_go_live::text, state), ',' ORDER BY src_id) "
                "FROM mes_core.fact_stock_onhand")[0]
        want = ("1:1:M5:gr_plan:800:-:B1:10:true:RUNNING,2:2:M5:gr_plan:800:-:B1:10:false:RUNNING,"
                "3:3:M5:gr_plan:800:-:B1:10:false:RUNNING,4:4:M5:gr_plan:800:-:B1:10:true:RUNNING,"
                "5:5:M5:gr_plan:800:-:B1:-2.5:true:RUNNING,6:-:M5:gr_plan:800:-:B1:1:false:RUNNING,"
                "7:-:M5:gr_plan:800:-:B1:2:false:RUNNING,21:20:M5:gr_plan:800:-:B1:5:false:HIDDEN,"
                "30:30:M5:t_label:-:-:B1:3:false:RUNNING,31:31:M6:t_label:-:-:B1:4:false:RUNNING,"
                "32:32:-:-:801:라벨-Nhãn 32:B1:6:false:RUNNING,33:33:M5:gr_plan:800:-:-:10:false:RUNNING,"
                "34:34:M5:gr_plan:800:-:B1:10:false:RUNNING,35:35:M5:gr_plan:800:-:B1:10:false:RUNNING,"
                "36:36:-:-:-:-:B1:7:false:RUNNING,37:37:M5:gr_plan:800:-:B1:10:false:RUNNING,"
                "38:38:M5:gr_plan:800:-:B1:10:false:RUNNING")
        check("bien: dong\n  got  %s\n  want %s" % (got, want), got == want)
        check("bien: nguon vat tu %s" % (st.get("onhand_material_source"),),
              st.get("onhand_material_source") == {"t_label": 2, "gr_plan": 13, "<NULL>": 2})
        check("bien: ly do hong duong nhan %s" % (st.get("onhand_label_miss"),),
              st.get("onhand_label_miss") == {"khong_nhan": (2, 2, "3"), "khong_t_label": (8, 8, "62.5"),
                                              "chi_tiet_null": (1, 1, "10"), "chi_tiet_mo_coi": (2, 2, "20"),
                                              "khong_ra_danh_muc": (2, 2, "13")})
        check("bien: khong con dem nhan xuat nhieu vat tu", "onhand_gi_conflict" not in st)
        check("bien: dem dong khong nhan %s" % (st.get("onhand_no_label"),), st.get("onhand_no_label") == (2, 2, "3"))
        check("bien: stats before %s" % (st.get("onhand_before_go_live"),),
              st.get("onhand_before_go_live") == (3, 3, "17.5"))
        # TMS (khong moc): cung du lieu -> 0 truoc moc
        bc.build_db(db, "FAC01")
        check("TMS: khong co before_go_live",
              q("SELECT count(*) FILTER (WHERE before_go_live) FROM mes_core.fact_stock_onhand") == ["0"])
        bc.build_db(db, "DJVN1")
        # ---- hong: stock_status NULL / la / NaN
        smv(40, stock_status=None)
        bc.build_db(db, "DJVN1")
        e = oh(db, "DJVN1")
        check("stock_status NULL -> SAI %s" % e, any("<NULL>" in x or "blocked NULL" in x for x in e))
        q("DELETE FROM public.t_stock_movement WHERE stock_movement_id=40")
        smv(41, stock_status="D025003")
        bc.build_db(db, "DJVN1")
        e = oh(db, "DJVN1")
        check("stock_status D025003 -> SAI %s" % e, any("D025003" in x for x in e))
        q("DELETE FROM public.t_stock_movement WHERE stock_movement_id=41")
        smv(42, stock_qty="NaN")
        bc.build_db(db, "DJVN1")
        e = oh(db, "DJVN1")
        check("stock_qty NaN -> SAI %s" % e, any("NaN" in x for x in e))
        q("DELETE FROM public.t_stock_movement WHERE stock_movement_id=42")
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


_E0 = {k: os.environ.get(k) for k in ENV_KEYS}
if docker_ok():
    docker_part()
restore_env(_E0)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
