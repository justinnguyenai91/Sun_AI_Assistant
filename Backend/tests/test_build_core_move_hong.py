# -*- coding: utf-8 -*-
"""Ca co tinh lam hong fact_stock_move (B03e2a), phan TMS (v1)-(v4): nhan nhap trung (ke ca dong DELETED id nho hon
cung nhan — khong duoc gianh cho), bo DELETED giu HIDDEN, ngay rac -> ROLLBACK voi DATE_HINT dung bang, vat tu / bang
con mo coi -> NOT NULL SAI, sua tay core -> --check SAI, va dot bien (bo khu trung / bo DELETED / khu truoc loc sau)
phai do.

B20e: tach (v5) DJVN moc go-live va (v6)-(v6k) B03e2b sang test_build_core_move_hong_djvn.py (ca giu nguyen) — bo
cu 845 s (~67% tran), vuot quy tac 15 phut. Nen chung (du lieu mau, dong v1, dot bien SQL) o _move_base.py.

Chay:  python tests/test_build_core_move_hong.py   (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung
bien do. Khong dung toi sun_dw, sun_postgres hay _data.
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
from app.dw import load_raw as lr  # noqa: E402

import _move_base as mb  # noqa: E402
from _fact_base import ENV_KEYS, IMAGE, Clock, Env, docker_ok, insert, restore_env, sh, start_db  # noqa: E402
from _move_base import SENT, gi, gr, ids, move_errs, seed_plans, seed_v1  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
CLOCK = Clock("nen")
CLOCK.install()
blk = CLOCK.blk
n_checks = 0


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    CLOCK.count(1)
    if not cond:
        fails += 1
        print("SAI ", name)


def sql_dir(tmp, name, pairs):
    return mb.sql_dir(tmp, name, pairs, check)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bcm_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q, run, chk = E.q, E.run, E.chk
        E.seed_base()
        seed_plans(db, "FAC01")
        g = lambda rid, **kw: gr(db, "FAC01", rid, **kw)  # noqa: E731
        o = lambda rid, **kw: gi(db, "FAC01", rid, **kw)  # noqa: E731
        blk("(v1)")
        # ------------------------------------------------------------------ (v1) co ban TMS
        # Dong nhap/xuat (giai thich tung dong): _move_base.seed_v1
        seed_v1(db)
        rc = run()
        st = {}
        e = move_errs(db, "FAC01", st)
        check("(v1) dung 0, --check TMS khong loi nhap/xuat %s" % e, rc == 0 and e == [] and chk() == 0)
        check("(v1) dong giu: %s" % ids(db), ids(db) == "GR100,GR102,GR103,GR104,GI200,GI201,GI202,GI204")
        got = q("SELECT concat_ws(':', kind, src_id, move_type, object_type, date, plan_id, plan_no, order_no, "
                "material_code, material_name, unit, qty, bin_code, bin_name, label_no, lot_no, partner_code, "
                "pur_order_no, so_no, line_code, po_no, state) FROM mes_core.fact_stock_move "
                "WHERE src_id IN (100, 103, 104, 200, 201) ORDER BY kind DESC, src_id")
        check("(v1) cot tung dong (vat tu theo id, don vi KG tu danh muc, uom DELETED -> NULL, NCC/line/PO) %s" % got,
              got == ["GR:100:purchase:D020001:2026-09-01:1:GR1:ORD1:M2:m2:KG:5:B1:Bin 1:LB900:LOT1:PT60:PUR1:RUNNING",
                      "GR:103:production:D070001:2026-09-01:2:GR2:M1:m1:7:B1:Bin 1:LB103:L01:PO1:HIDDEN",
                      "GR:104:production:D070001:2:GR2:M1:m1:B1:Bin 1:LOT1:L01:PO1:RUNNING",
                      "GI:200:shipping:D020001:2026-09-02:11:GI11:M3:m3:2:B1:Bin 1:LB900:PT60:SO1:RUNNING",
                      "GI:201:production:D020005:2026-09-03:12:GI12:M1:m1:1.25:B1:Bin 1:LB900:L01:PO1:RUNNING"])
        cols = q("SELECT column_name FROM information_schema.columns WHERE table_schema='mes_core' "
                 "AND table_name='fact_stock_move' ORDER BY ordinal_position")
        check("(v1) dung danh sach cot %s" % cols,
              cols == ["factory", "src_id", "kind", "move_type", "object_type", "date", "log_time", "plan_id", "plan_no",
                       "order_no", "material_id", "material_code", "material_name", "unit", "qty", "qty_source", "bin_code",
                       "bin_name", "label_no", "lot_no", "partner_id", "partner_code", "pur_order_no", "so_no", "line_code", "po_no",
                       "state", "line_id", "po_id", "po_factory_code"])
        # Bo log_time: seed lay now() cho cot timestamp NOT NULL -> "...12.5..." / "...25000..." trong phan giay
        # thinh thoang khop -> SAI gia ~1/600 lan (B05p). Cot timestamp khong the chua gia ban / ty gia.
        check("(v1) khong lot chuoi canh gac / gia ban / ty gia",
              q("SELECT count(*) FROM (SELECT (to_jsonb(t) - 'log_time')::text AS s FROM mes_core.fact_stock_move t) x "
                "WHERE s LIKE %s OR s LIKE '%%12.5%%' OR s LIKE '%%25000%%'"
                % lr._lit("%" + SENT + "%")) == ["0"])
        check("(v1) stats: nhan trung 1/1/0, doc lap 0/0, xuat y het 1, qty<=0 GI 1, loai la D070001 x2 %s" % st,
              st.get("move_label_dup") == (1, 1, 0) and st.get("move_key_diff") == (0, 0) and st.get("move_gi_dup") == 1
              and st.get("move_nonpositive") == {"GI": 1, "GR": 0}
              and st.get("move_object_type_odd") == {"GR": {"D070001": 2}}
              and st.get("move_by_kind") == {"GR": 4, "GI": 4})
        check("(v1) dem dong thieu ngay/so luong theo thang ghi %s" % st.get("move_missing"),
              st.get("move_missing") == {"GR": {"2026-06": (1, 1)}})
        # nhan LB900: nhap 5, xuat 2 + 1,25 + 1,25 = 4,5 -> khong vuot; LB103: nhap 7, xuat 0
        check("(v1) nhan xuat vuot nhap 0 %s" % (st.get("move_label_over"),), st.get("move_label_over") == (0, 0))
        check("(v1) nguon so luong: 104 khong co ban ghi ton -> NULL %s" % st.get("move_qty_source"),
              st.get("move_qty_source") == {"GR": {"result": 3, "<NULL>": 1}, "GI": {"result": 4}}
              and st.get("move_gr_date_vs_sm") == (0, 0) and st.get("move_gi_date_from_log") == (0, 0))
        check("(v1) TMS khong co thong ke moc", "fact_before_go_live" not in st)

        blk("(v2)")
        # ------------------------------------------------------------------ (v2) sua tay core -> --check SAI
        indep = lambda e: [x for x in e if "lech phep tinh lai doc lap" in x]  # noqa: E731
        q("UPDATE mes_core.fact_stock_move SET qty = 6 WHERE kind = 'GR' AND src_id = 100")
        e = move_errs(db, "FAC01")
        check("(v2) sua qty -> chi phep doc lap bat, in hai chieu %s" % e,
              len(e) == 1 and len(indep(e)) == 1 and "(GR:100:M2:purchase:6.000000:2026-09-01:result:LB900)" in e[0]
              and "(GR:100:M2:purchase:5.000000:2026-09-01:result:LB900)" in e[0])
        check("(v2) main --check -> 1", chk() == 1)
        run()
        q("UPDATE mes_core.fact_stock_move SET move_type = 'production' WHERE kind = 'GR' AND src_id = 100")
        e = move_errs(db, "FAC01")
        check("(v2) sua move_type (gia tri hop le nhung sai) -> SAI %s" % e,
              len(indep(e)) == 1 and "GR:100:M2:production" in indep(e)[0])
        run()
        q("UPDATE mes_core.fact_stock_move SET move_type = 'shipping' WHERE kind = 'GR' AND src_id = 102")
        e = move_errs(db, "FAC01")
        check("(v2) move_type la voi kind -> bao gia tri la %s" % e,
              any("kind/move_type la: GR/shipping (1 dong)" in x for x in e))
        run()
        q("DELETE FROM mes_core.fact_stock_move WHERE kind = 'GI' AND src_id = 202")
        e = move_errs(db, "FAC01")
        check("(v2) xoa mot dong -> lech dem theo thang + doc lap %s" % e,
              any("GI 2026-09 core 3 != raw 4" in x for x in e) and len(indep(e)) == 1)
        run()
        q("INSERT INTO mes_core.fact_stock_move (factory, src_id, kind, move_type, material_code) "
          "SELECT factory, src_id, kind, move_type, material_code FROM mes_core.fact_stock_move WHERE src_id = 200")
        e = move_errs(db, "FAC01")
        check("(v2) nhan doi dong -> trung (kind, src_id) %s" % e,
              any("trung (kind, src_id): 1 dong thua" in x for x in e))
        run()
        check("sau (v2) sach", move_errs(db, "FAC01") == [])

        blk("(v3)")
        # ------------------------------------------------------------------ (v3) ngay rac / mo coi
        before = ids(db)
        for tbl, key, col, rid, mk in (("t_good_receipt_result", "gr_result_id", "i_good_receipt_date", 110, g),
                                        ("t_good_issue_result", "gi_result_id", "i_good_issue_date", 210, o)):
            # '2026/09/01' Postgres tu doc duoc thanh ngay (khong phai loi) -> chi dung chuoi that su rac
            for v in ("abc", "2026-13-01", ""):
                mk(rid, **{col: v})
                try:
                    bc.build_db(db, "FAC01")
                    check("(v3) %s %r -> build_db phai loi" % (col, v), False)
                except bc.CoreError as ex:
                    check("(v3) %s %r -> loi ngay + DATE_HINT chi dung bang" % (col, v),
                          bc.DATE_HINT in str(ex) and ("public.%s WHERE %s !~" % (tbl, col)) in str(ex)
                          and ("SELECT %s, %s" % (key, col)) in str(ex))
                check("(v3) %s %r -> ban cu nguyen" % (col, v), ids(db) == before and E.only_core())
                q("DELETE FROM public.%s WHERE %s = %d" % (tbl, key, rid))
        # dong DELETED mang ngay rac: TMS khong co moc -> ::date chi chay tren dong da loc
        g(111, i_state="DELETED", i_good_receipt_date="rac")
        check("(v3) ngay rac o dong DELETED (TMS) -> dung 0", run() == 0 and ids(db) == before)
        q("DELETE FROM public.t_good_receipt_result WHERE gr_result_id = 111")
        # vat tu mo coi (ke hoach tro vat tu 999) va ke hoach khong co bang con -> NOT NULL SAI, dong van o lai
        insert(db, "t_md_good_receipt_plan", "FAC01", i_gr_plan_id=3, gr_no="GR3", plan_date="2026-09-01",
               plan_qty=1, gr_type="D020001", material_id=999, i_state="RUNNING")
        g(112, i_gr_plan_id=3)
        run()
        e = move_errs(db, "FAC01")
        check("(v3) vat tu + bang con mo coi -> NOT NULL SAI, dem van khop %s" % e,
              "fact_stock_move.material_code NULL 1 dong" in e and "fact_stock_move.move_type NULL 1 dong" in e
              and not [x for x in e if "!=" in x or "doc lap" in x])
        # ke hoach mo coi han (result tro ke hoach khong ton tai)
        q("DELETE FROM public.t_good_receipt_result WHERE gr_result_id = 112")
        g(113, i_gr_plan_id=77)
        run()
        e = move_errs(db, "FAC01")
        check("(v3) result mo coi ke hoach -> van giu dong, NOT NULL SAI %s" % e,
              "fact_stock_move.material_code NULL 1 dong" in e and ids(db, "src_id = 113") == "GR113")
        q("DELETE FROM public.t_good_receipt_result WHERE gr_result_id = 113")
        # bang con lap dong (raw mat khoa chinh) -> nhan doi dong: dem theo thang + trung khoa bat
        insert(db, "t_md_purchase_gr_plan", "FAC01", i_gr_plan_id=1, pur_order_no="PUR1", supplier_id=60)
        run()
        e = move_errs(db, "FAC01")
        check("(v3) bang con lap dong -> SAI (dem + trung khoa) %s" % e,
              any("trung (kind, src_id)" in x for x in e) and any("GR 2026-09 core" in x for x in e))
        q("DELETE FROM public.t_md_purchase_gr_plan WHERE ctid = (SELECT max(ctid) FROM public.t_md_purchase_gr_plan "
          "WHERE i_gr_plan_id = 1)")
        check("sau (v3) sach", run() == 0 and move_errs(db, "FAC01") == [] and ids(db) == before)

        blk("(v4)")
        # ------------------------------------------------------------------ (v4) dot bien phai do
        # (a) bo khu nhan trung trong SQL
        d = sql_dir(tmp, "a", [("WHERE r.rn = 1 OR r.label_id IS NULL", "WHERE true")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = move_errs(db, "FAC01")
        check("(v4a) bo khu nhan trung -> SAI (dem + doc lap) %s" % e,
              any("GR 2026-09 core 4 != raw 3" in x for x in e) and any("doc lap" in x for x in e))
        # (b) bo DELETED ca o lan dung LAN phep dem (STATE_LIVE doc luc goi): dem van khop, chi phep doc lap bat
        keep = bc.STATE_LIVE
        bc.STATE_LIVE = "i_state IS NOT NULL"
        try:
            bc.build_db(db, "FAC01")
            e = move_errs(db, "FAC01")
        finally:
            bc.STATE_LIVE = keep
        check("(v4b) bo DELETED o ca build lan dem -> chi phep doc lap bat %s" % e,
              len(e) == 1 and "doc lap" in e[0] and "GI:203" in e[0])
        # (c) khu trung truoc khi loc DELETED (99 DELETED gianh cho 102)
        d = sql_dir(tmp, "c", [("AND tl.i_factory_code = r.label_factory_code\n    WHERE :gr_filter\n)",
                                "AND tl.i_factory_code = r.label_factory_code\n)"),
                               ("WHERE r.rn = 1 OR r.label_id IS NULL", "WHERE (r.rn = 1 OR r.label_id IS NULL) "
                                                                        "AND r.i_state <> 'DELETED'")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = move_errs(db, "FAC01")
        check("(v4c) khu truoc loc sau -> 102 mat, SAI %s" % e,
              ids(db, "kind = 'GR'") == "GR100,GR103,GR104" and any("doc lap" in x for x in e)
              and any("!=" in x for x in e))
        run()
        check("sau (v4) sach", move_errs(db, "FAC01") == [])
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
CLOCK.show()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
