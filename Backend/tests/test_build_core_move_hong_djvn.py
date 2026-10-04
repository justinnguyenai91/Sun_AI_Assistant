# -*- coding: utf-8 -*-
"""Ca co tinh lam hong fact_stock_move, phan DJVN + B03e2b: (v5) moc go-live DJVN (ngay NULL di qua, nhan trung qua
moc, dot bien bo moc); (v6) nhap thieu so luong lay ngay VN / so luong / so nhan tu ban ghi ton cua nhan (sm DELETED
khong gianh cho, chi co sm DELETED -> NULL), moc go-live cat theo ngay lay duoc, xuat thieu ngay lay ngay luc ghi;
dot bien bo +7 gio / bo loc DELETED o sm / khu nhan sm sai chieu phai do; (v6j)-(v6k) t_label trung.

B20e: tach tu test_build_core_move_hong.py (ca giu nguyen) — bo cu 845 s (~67% tran), vuot quy tac 15 phut. Khoi
(v6) dem ca dong TMS cua (v1) (nguon so luong, dong thieu ngay) -> dung lai dung trang thai raw TMS sau (v1)-(v4) bang
seed_plans + seed_v1 (cac khoi (v2)-(v4) chi sua core, hoac them raw roi xoa lai). Nen chung o _move_base.py.

Chay:  python tests/test_build_core_move_hong_djvn.py   (tu thu muc Backend). Khong goi Groq / MES.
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
from _fact_base import (ENV_KEYS, FIXTURE, IMAGE, Clock, Env, docker_ok, insert, logs_of, restore_env, sh,  # noqa: E402
                        start_db)
from _move_base import (DJ, LABEL_DUP_HINT, LABEL_DUP_LOG, gi, gr, ids, move_errs, seed_plans, seed_v1,  # noqa: E402
                        smv)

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
    tmp = tempfile.mkdtemp(prefix="sun_test_bcmd_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q, run = E.q, E.run
        E.seed_base()
        seed_plans(db, "FAC01")
        seed_v1(db)
        g = lambda rid, **kw: gr(db, "FAC01", rid, **kw)  # noqa: E731
        # Trang thai sau (v1)-(v4) cua test_build_core_move_hong.py: TMS da dung sach. Khong them ca (ca nay kiem o
        # bo kia); lan dung hong thi bao ngay o day thay vi de (v6) hong kho doan
        rc = run()
        if rc != 0:
            check("dung TMS sau seed_v1 -> 0 (rc=%s)" % rc, False)
        blk("(v5)")
        # ------------------------------------------------------------------ (v5) DJVN moc go-live
        lr.psql("CREATE DATABASE %s" % DJ)
        with open(FIXTURE, "r", encoding="utf-8") as f:
            schema = f.read()
        r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", DJ, "-X", "-q", "-v", "ON_ERROR_STOP=1",
                "-f", "-"], input=schema, stdin=None)
        check("nap fixture DJVN: %s" % r.stderr.strip()[-300:], r.returncode == 0)
        dins = lambda t, **kw: insert(DJ, t, "DJVN1", **kw)  # noqa: E731
        dins("t_md_line", line_id=1, part_id=1, i_code="L01", i_name="l1", i_state="RUNNING")
        dins("t_md_material_master", i_material_master_id=40, i_code="M1", i_name="m1", i_state="RUNNING")
        dins("t_md_production_order", i_prod_order_id=500, i_prod_order_no="PO1", line_id=1, model_id=42,
             i_plan_date="2026-06-17", i_prod_status="D019003", i_po_type="D020001", i_plan_qty=10, i_state="RUNNING")
        seed_plans(DJ, "DJVN1")
        dg = lambda rid, **kw: gr(DJ, "DJVN1", rid, **kw)  # noqa: E731
        do = lambda rid, **kw: gi(DJ, "DJVN1", rid, **kw)  # noqa: E731
        dg(300, i_good_receipt_date="2026-05-31")
        dg(301, i_good_receipt_date="2026-06-01")
        dg(302, i_good_receipt_date=None, i_good_receipt_qty=None, label_no=None, i_dte_log_i="2026-05-20 10:00")
        # nhan 950: 303 truoc moc (id nho) + 304 sau moc -> loc truoc, khu sau: giu 304
        dg(303, label_id=950, i_good_receipt_date="2026-05-30")
        dg(304, label_id=950, i_good_receipt_date="2026-06-02")
        do(400, i_good_issue_date="2026-05-31")
        do(401, i_good_issue_date="2026-06-01")
        do(402, i_good_issue_date=None, i_dte_log_i="2026-06-05 10:00")
        bc.build_db(DJ, "DJVN1")
        st = {}
        e = move_errs(DJ, "DJVN1", st)
        check("(v5) DJVN --check khong loi nhap/xuat %s" % e, e == [])
        check("(v5) giu tu 01/06 + ngay NULL, nhan trung qua moc giu dong sau moc: %s" % ids(DJ),
              ids(DJ) == "GR301,GR302,GR304,GI401,GI402")
        bg = st.get("fact_before_go_live") or {}
        check("(v5) --check dem dong bi moc loai theo bang x thang %s" % bg,
              bg.get("fact_stock_move/t_good_receipt_result") == {"2026-05": 2}
              and bg.get("fact_stock_move/t_good_issue_result") == {"2026-05": 1})
        check("(v5) nhan trung sau loc = 0 (303 da bi moc loai) %s" % (st.get("move_label_dup"),),
              st.get("move_label_dup") == (0, 0, 0))
        # B03e2b: 402 thieu ngay xuat -> lay ngay luc ghi (05/06), khong con thieu
        check("(v5) dong thieu ngay ghi thang 05 van di qua moc, duoc dem %s" % st.get("move_missing"),
              st.get("move_missing") == {"GR": {"2026-05": (1, 1)}})
        # (d) bo moc chi o lan dung (SQL) -> 300 + 303 (thang 05) vao core, 303 lai gianh nhan 950 cua 304 -> dem lech
        d = sql_dir(tmp, "d", [("WHERE :gr_filter", "WHERE r.i_state <> 'DELETED'")])
        bc.build_db(DJ, "DJVN1", sql_dir=d)
        e = move_errs(DJ, "DJVN1")
        check("(v5d) bo moc trong SQL -> SAI %s" % e, any("GR 2026-05 core 2 != raw 0" in x for x in e))
        # (e) bo moc o CA build lan dem (move_filter) -> dem khop; phep doc lap + cat-thua/core truoc moc bat
        real_mf = bc.move_filter
        bc.move_filter = lambda kind, fac: real_mf(kind, "FAC01")
        try:
            bc.build_db(DJ, "DJVN1")
            e = move_errs(DJ, "DJVN1")
        finally:
            bc.move_filter = real_mf
        check("(v5e) bo moc o ca hai ben -> doc lap + core con dong truoc moc bat %s" % e,
              not [x for x in e if "!=" in x] and any("doc lap" in x for x in e)
              and any("fact_stock_move con 3 dong ngay truoc moc go-live" in x for x in e))
        bc.build_db(DJ, "DJVN1")
        check("sau (v5) sach", move_errs(DJ, "DJVN1") == [])

        blk("(v6)")
        # ------------------------------------------------------------------ (v6) B03e2b: nhap thieu -> ban ghi ton
        # 120: thieu ca ba, sm 700 song -> ngay VN / so luong sm, so nhan t_label. 121: sm 701 DELETED id nho hon
        # (so 99) KHONG gianh cho sm 702 song. 122: nhan chi co sm DELETED -> giu NULL, qty_source NULL (nhu 45 dong
        # DJVN, B03e2e). 123: sm 704 luc 23:30 UTC -> ngay hom sau; sm 705 cung nhan id lon hon -> bi khu. 124: dong
        # result co so -> giu so result du nhan co sm.
        miss = dict(i_good_receipt_qty=None, i_good_receipt_date=None, label_no=None)
        g(120, label_id=960, **miss)
        smv(db, "FAC01", 700, label_id=960, gr_date="2026-09-04 10:00", gr_qty=8.5)
        insert(db, "t_label", "FAC01", label_id=960, label_no="TL960", i_state="HIDDEN")
        g(121, label_id=961, **miss)
        smv(db, "FAC01", 701, label_id=961, gr_date="2026-09-10 10:00", gr_qty=99, i_state="DELETED")
        smv(db, "FAC01", 702, label_id=961, gr_date="2026-09-05 01:00", gr_qty=3)
        g(122, label_id=962, i_dte_log_i="2026-09-05 10:00", **miss)
        smv(db, "FAC01", 703, label_id=962, gr_date="2026-09-05 01:00", gr_qty=4, i_state="DELETED")
        g(123, label_id=963, **miss)
        smv(db, "FAC01", 704, label_id=963, gr_date="2026-09-06 23:30", gr_qty=2)
        smv(db, "FAC01", 705, label_id=963, gr_date="2026-09-20 10:00", gr_qty=77)
        g(124, label_id=964)
        smv(db, "FAC01", 706, label_id=964, gr_date="2026-08-31 20:00", gr_qty=6)
        # 125 (B03e2f): sm 707 SONG nhung gr_qty NULL -> KHONG thay the gi ca (dieu kien thay the can sm.gr_qty co so):
        # date = ngay cua dong result (NULL), qty NULL, so nhan cua result (NULL), qty_source NULL — khong co dong
        # 'stock_movement' ma qty NULL, va khong lay ngay sm (8/9) ghep voi qty rong. t_label TL965 khong duoc dung.
        g(125, label_id=965, i_dte_log_i="2026-09-05 11:00", **miss)
        smv(db, "FAC01", 707, label_id=965, gr_date="2026-09-08 03:00", gr_qty=None)
        insert(db, "t_label", "FAC01", label_id=965, label_no="TL965", i_state="RUNNING")
        rc = run()
        st = {}
        e, lg = logs_of(lambda: move_errs(db, "FAC01", st))
        check("(v6) dung 0, --check sach %s" % e, rc == 0 and e == [])
        check("(v6) t_label sach -> log 0 cap trung %s" % [x for x in lg if "t_label" in x],
              any(LABEL_DUP_LOG % 0 in x for x in lg) and st.get("move_label_raw_dup") == 0)
        got = q("SELECT concat_ws(':', src_id, coalesce(date::text, '-'), coalesce(qty::text, '-'), "
                "coalesce(label_no, '-'), coalesce(qty_source, '-')) FROM mes_core.fact_stock_move "
                "WHERE kind = 'GR' AND src_id BETWEEN 120 AND 125 ORDER BY src_id")
        check("(v6) ngay VN / so luong / so nhan / nguon tu sm; sm gr_qty NULL khong thay the %s" % got,
              got == ["120:2026-09-04:8.5:TL960:stock_movement", "121:2026-09-05:3:-:stock_movement",
                      "122:-:-:-:-", "123:2026-09-07:2:-:stock_movement", "124:2026-09-01:5:LB124:result",
                      "125:-:-:-:-"])
        check("(v6) stats nguon so luong %s" % st.get("move_qty_source"),
              st.get("move_qty_source") == {"GR": {"result": 4, "stock_movement": 3, "<NULL>": 3}, "GI": {"result": 4}})
        check("(v6) con thieu: 104 (khong co sm) + 122 (sm DELETED) + 125 (sm gr_qty NULL) %s" % st.get("move_missing"),
              st.get("move_missing") == {"GR": {"2026-06": (1, 1), "2026-09": (2, 2)}})
        # B03e2f: phep doc lap so ca label_no -> sua tay so nhan la SAI
        q("UPDATE mes_core.fact_stock_move SET label_no = 'SUA_TAY' WHERE kind = 'GR' AND src_id = 120")
        e = move_errs(db, "FAC01")
        check("(v6) sua tay label_no -> doc lap SAI %s" % e,
              len([x for x in e if "lech phep tinh lai doc lap" in x]) == 1
              and "GR:120:M2:purchase:8.500000:2026-09-04:stock_movement:SUA_TAY" in e[0]
              and "GR:120:M2:purchase:8.500000:2026-09-04:stock_movement:TL960" in e[0])
        run()
        check("(v6) ngay result vs ngay VN cua sm: 124 khop (20:00 UTC = 01/09 VN) %s" % (st.get("move_gr_date_vs_sm"),),
              st.get("move_gr_date_vs_sm") == (0, 1) and st.get("move_gi_date_from_log") == (0, 0))
        # dot bien: chi sua core_80, build_core giu nguyen -> phep doc lap phai bat
        dq = lambda e: [x for x in e if "lech phep tinh lai doc lap" in x]  # noqa: E731
        d = sql_dir(tmp, "f", [("THEN (sm.gr_date + interval '7 hours')::date ELSE", "THEN sm.gr_date::date ELSE")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = move_errs(db, "FAC01")
        check("(v6f) bo +7 gio -> 123 ra 06/09, doc lap SAI %s" % e,
              len(dq(e)) == 1 and "GR:123:M2:purchase:2.000000:2026-09-06:stock_movement" in dq(e)[0])
        d = sql_dir(tmp, "g", [("    FROM public.t_stock_movement s\n    WHERE :onhand_filter\n)",
                                "    FROM public.t_stock_movement s\n)")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = move_errs(db, "FAC01")
        check("(v6g) bo loc DELETED o sm -> 701 gianh cho, 122 co so, doc lap SAI %s" % e,
              len(dq(e)) == 1 and "GR:121:M2:purchase:99.000000:2026-09-10:stock_movement" in dq(e)[0]
              and "GR:122:M2:purchase:4.000000:2026-09-05:stock_movement" in dq(e)[0])
        # Bo han `AND sm.rn = 1` thi dong nhan doi lai bi khu nhan cua result gop ve mot dong CHON NGAU NHIEN (row_number
        # hoa theo gr_result_id) -> khong on dinh de kiem; dot bien on dinh: khu nhan o sm giu id LON nhat (705, so 77)
        d = sql_dir(tmp, "h", [("row_number() OVER (PARTITION BY s.label_id ORDER BY s.stock_movement_id)",
                                "row_number() OVER (PARTITION BY s.label_id ORDER BY s.stock_movement_id DESC)")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = move_errs(db, "FAC01")
        check("(v6h) khu nhan o sm sai (giu id lon nhat) -> 123 lay so 77, doc lap SAI %s" % e,
              len(dq(e)) == 1 and "GR:123:M2:purchase:77.000000:2026-09-20:stock_movement" in dq(e)[0])
        check("sau (v6) TMS sach", run() == 0 and move_errs(db, "FAC01") == [])
        # (v6j) B03e2g: t_label khong co PK/UNIQUE -> 2 dong cung (label_id, factory) nhan dong o CA core_80 lan phep doc
        # lap, moi ben tu chon mot so nhan. Cung so nhan thi van sach; --check chi LOG so cap trung (khong SAI), va khi
        # phep doc lap lech thi in them goi y de nguoi doc khong nham voi lech that.
        # core_90 cung noi t_label -> fact_stock_onhand nhan dong va --check onhand SAI (loi "... t_stock_movement ..."
        # lot qua bo loc "stock_move") — dung, nhung khong phai viec cua ca nay nen bo ra.
        mv = lambda e: [x for x in e if not x.startswith("fact_stock_onhand")]  # noqa: E731
        insert(db, "t_label", "FAC01", label_id=960, label_no="TL960", i_state="RUNNING")
        run()
        st = {}
        e, lg = logs_of(lambda: mv(move_errs(db, "FAC01", st)))
        check("(v6j) t_label trung 1 cap -> log 1, khong SAI %s / %s" % (e, [x for x in lg if "t_label" in x]),
              e == [] and any(LABEL_DUP_LOG % 1 in x for x in lg) and st.get("move_label_raw_dup") == 1
              and not any(LABEL_DUP_HINT in x for x in lg))
        q("UPDATE mes_core.fact_stock_move SET label_no = 'SUA_TAY' WHERE kind = 'GR' AND src_id = 120")
        e, lg = logs_of(lambda: mv(move_errs(db, "FAC01")))
        check("(v6j) t_label trung + doc lap lech -> SAI kem goi y %s" % [x for x in lg if "t_label" in x],
              len(dq(e)) == 1 and any(LABEL_DUP_HINT in x for x in lg))
        q("DELETE FROM public.t_label WHERE ctid = (SELECT max(ctid) FROM public.t_label WHERE label_id = 960)")
        check("sau (v6j) TMS sach", run() == 0 and move_errs(db, "FAC01") == [])
        # (v6k) tester B03e2g: dem trung theo (label_id, NHA MAY) — cung label_id khac nha may khong phai trung; nhan
        # DELETED trung van dem (ca core_80 lan phep doc lap noi moi trang thai); 3 dong cung khoa = 1 cap; nhan khong
        # dung toi cung dem. Khong bao gio SAI. Ghi nhan them: t_label trung nhan dong fact_stock_onhand -> --check SAI.
        blk("(v6k)")
        insert(db, "t_label", "DJVN1", label_id=960, label_no="TL960_DJ", i_state="RUNNING")
        run()
        st = {}
        e, lg = logs_of(lambda: move_errs(db, "FAC01", st))
        check("(v6k) cung label_id khac nha may -> 0 cap, sach %s / %s" % (e, [x for x in lg if "t_label" in x]),
              e == [] and st.get("move_label_raw_dup") == 0 and any(LABEL_DUP_LOG % 0 in x for x in lg)
              and not any(LABEL_DUP_HINT in x for x in lg))
        # (v6k) B03e2h: cap trung cua nha may KHAC nam trong cung DB -> khong dem cho nha may dang kiem
        insert(db, "t_label", "DJVN1", label_id=960, label_no="TL960_DJ", i_state="RUNNING")
        run()
        st = {}
        e, lg = logs_of(lambda: move_errs(db, "FAC01", st))
        check("(v6k) trung khoa (960, DJVN1) trong DB FAC01 -> FAC01 dem 0 cap %s / %s"
              % (e, [x for x in lg if "t_label" in x]),
              e == [] and st.get("move_label_raw_dup") == 0 and any(LABEL_DUP_LOG % 0 in x for x in lg))
        q("DELETE FROM public.t_label WHERE label_id = 960 AND i_factory_code = 'DJVN1'")
        insert(db, "t_label", "FAC01", label_id=960, label_no="TL960", i_state="DELETED")
        insert(db, "t_label", "FAC01", label_id=960, label_no="TL960", i_state="DELETED")
        insert(db, "t_label", "FAC01", label_id=99001, label_no="X1", i_state="RUNNING")
        insert(db, "t_label", "FAC01", label_id=99001, label_no="X1", i_state="RUNNING")
        run()
        st = {}
        e, lg = logs_of(lambda: mv(move_errs(db, "FAC01", st)))
        check("(v6k) 3 dong 960 (2 DELETED) + 99001 x2 -> 2 cap, khong SAI, khong goi y %s / %s"
              % (e, [x for x in lg if "t_label" in x]),
              e == [] and st.get("move_label_raw_dup") == 2 and any(LABEL_DUP_LOG % 2 in x for x in lg)
              and not any(LABEL_DUP_HINT in x for x in lg))
        e_all = bc.check_db(db, "FAC01")
        oh = [x for x in e_all if x.startswith("fact_stock_onhand")]
        # Truoc B09c2b6: t_label trung nhan dong ton 700 -> --check onhand SAI (ghi nhan). Tu luat 04/10, nhan 960 co
        # dong DELETED = nhan da xoa -> dong ton 700 bi bo o ca core_90 lan --check, khong con gi de nhan dong
        oh700 = lr.psql("SELECT count(*) FROM mes_core.fact_stock_onhand WHERE src_id = 700", db)
        check("(v6k) nhan 960 co dong DELETED -> ton 700 bi bo (B09c2b6), onhand khong SAI %s %s"
              % (oh700, [x[:160] for x in oh[:3]]), oh == [] and oh700 == ["0"])
        q("DELETE FROM public.t_label WHERE label_id = 99001 OR (label_id = 960 AND i_state = 'DELETED')")
        check("sau (v6k) TMS sach", run() == 0 and move_errs(db, "FAC01") == []
              and not [x for x in bc.check_db(db, "FAC01") if x.startswith("fact_stock_onhand")])
        # DJVN: ngay lay tu sm cat theo moc (16:59 UTC 31/05 = 23:59 VN -> cat; 17:00 UTC = 01/06 VN -> giu); xuat
        # thieu ngay ghi 04/2026 -> ngay tu luc ghi -> cat (nhu 137887/137888)
        dg(305, label_id=970, **miss)
        smv(DJ, "DJVN1", 710, label_id=970, gr_date="2026-05-31 16:59", gr_qty=1)
        dg(306, label_id=971, **miss)
        smv(DJ, "DJVN1", 711, label_id=971, gr_date="2026-05-31 17:00", gr_qty=1)
        do(403, i_good_issue_date=None, i_dte_log_i="2026-04-10 10:00")
        bc.build_db(DJ, "DJVN1")
        st = {}
        e = move_errs(DJ, "DJVN1", st)
        check("(v6) DJVN --check sach %s" % e, e == [])
        check("(v6) DJVN giu 306 (01/06 VN), cat 305 + 403: %s" % ids(DJ),
              ids(DJ) == "GR301,GR302,GR304,GR306,GI401,GI402")
        bg = st.get("fact_before_go_live") or {}
        check("(v6) DJVN dem dong bi cat theo ngay lay duoc %s" % bg,
              bg.get("fact_stock_move/t_good_receipt_result") == {"2026-05": 3}
              and bg.get("fact_stock_move/t_good_issue_result") == {"2026-04": 1, "2026-05": 1})
        got = lr.psql("SELECT string_agg(kind || src_id || ':' || date || ':' || qty_source, ',' ORDER BY src_id) "
                      "FROM mes_core.fact_stock_move WHERE src_id IN (306, 402)", DJ)
        check("(v6) DJVN ngay 306 (tu sm) / 402 (tu luc ghi) %s, xuat lay ngay luc ghi %s"
              % (got, st.get("move_gi_date_from_log")),
              got == ["GR306:2026-06-01:stock_movement,GI402:2026-06-05:result"]
              and st.get("move_gi_date_from_log") == (1, 2))
        # dot bien bo +7 gio ca o SQL LAN MOVE_SOURCE (dem khop nhau): 306 ra 31/05 -> bi cat ca hai ben, chi phep doc
        # lap (AT TIME ZONE) con giu 306 -> SAI
        d = sql_dir(tmp, "i", [("THEN (sm.gr_date + interval '7 hours')::date ELSE", "THEN sm.gr_date::date ELSE")])
        real_ms = dict(bc.MOVE_SOURCE)
        bc.MOVE_SOURCE["GR"] = real_ms["GR"][:3] + (real_ms["GR"][3].replace("(sm.gr_date + interval '7 hours')::date",
                                                                            "sm.gr_date::date"),)
        try:
            bc.build_db(DJ, "DJVN1", sql_dir=d)
            e = move_errs(DJ, "DJVN1")
        finally:
            bc.MOVE_SOURCE.clear()
            bc.MOVE_SOURCE.update(real_ms)
        check("(v6i) bo +7 gio o ca hai ben -> dem khop, doc lap bat 306 %s" % e,
              not [x for x in e if "!=" in x] and len(dq(e)) == 1 and "GR:306:" in dq(e)[0])
        bc.build_db(DJ, "DJVN1")
        check("sau (v6) sach", move_errs(DJ, "DJVN1") == [])
        # (v6k) tester B03e2g: log dem t_label trung co o ca DB DJVN; trung o nhan cua dong bi moc cat cung dem, khong SAI
        st = {}
        e, lg = logs_of(lambda: move_errs(DJ, "DJVN1", st))
        check("(v6k) DJVN log 0 cap %s" % [x for x in lg if "t_label" in x],
              e == [] and st.get("move_label_raw_dup") == 0 and any(LABEL_DUP_LOG % 0 in x for x in lg))
        insert(DJ, "t_label", "DJVN1", label_id=970, label_no="TL970", i_state="RUNNING")
        insert(DJ, "t_label", "DJVN1", label_id=970, label_no="TL970", i_state="RUNNING")
        bc.build_db(DJ, "DJVN1")
        st = {}
        e, lg = logs_of(lambda: mv(move_errs(DJ, "DJVN1", st)))
        check("(v6k) DJVN nhan 970 (dong 305 bi moc cat) trung -> 1 cap, khong SAI %s / %s"
              % (e, [x for x in lg if "t_label" in x]),
              e == [] and st.get("move_label_raw_dup") == 1 and any(LABEL_DUP_LOG % 1 in x for x in lg))
        lr.psql("DELETE FROM public.t_label WHERE label_id = 970", DJ)
        bc.build_db(DJ, "DJVN1")
        check("sau (v6k) DJVN sach", move_errs(DJ, "DJVN1") == [])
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
