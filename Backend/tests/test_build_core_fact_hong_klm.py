# -*- coding: utf-8 -*-
"""Ca co tinh lam hong fact_loss_time (B03d) va fact_work_calendar / fact_inspection (B03f1): thoi gian dung
may bat thuong, bang con lap dong, ma ca la, lich/kiem tra ngay rac / doi kieu / trung khoa / mo coi.
Tach tu test_build_core_fact_hong.py (B03z, ca giu nguyen) de hai bo chay song song, moi bo < 15 phut.
Nen chung (container, fixture, du lieu co ban, dong ho theo khoi) o _fact_base.py.

Chay:  python tests/test_build_core_fact_hong_klm.py   (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa
qua dung bien do. Khong dung toi sun_dw, sun_postgres hay _data.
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

from _fact_base import ENV_KEYS, IMAGE, Clock, Env, docker_ok, insert, restore_env, sh, start_db  # noqa: E402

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


def note(msg):
    print("GHI NHAN", msg)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bck_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q, ins, run, chk, errs, n, only_core = E.q, E.ins, E.run, E.chk, E.errs, E.n, E.only_core
        # Cung du lieu co ban voi bo fact_hong (PO 500 3 luot quet). Ca o duoi khong phu thuoc cac dong loi cua
        # (i)/(j) ben bo kia (khong ca nao dem fact_defect).
        E.seed_base()
        blk("(k)")
        # ------------------------------------------------------------------ (k) B03d: fact_loss_time
        # Trong tam: so PHUT dung may ra co dung khong. loss_time la GIAY va la so MES tu bao —
        # khong duoc tinh lai tu hai moc thoi gian, cung khong duoc kep bot cho "dep".
        nl = lambda: int(q("SELECT count(*) FROM mes_core.fact_loss_time")[0])  # noqa: E731
        scope = lambda i: q("SELECT scope FROM mes_core.fact_loss_time WHERE src_id=%d" % i)  # noqa: E731
        mins = lambda i: q("SELECT (minutes::float8)::text FROM mes_core.fact_loss_time WHERE src_id=%d" % i)  # noqa: E731
        iv = lambda: q("SELECT src_id||':'||is_valid||':'||coalesce(invalid_reason,'-') "  # noqa: E731
                       "FROM mes_core.fact_loss_time WHERE src_id > 4000 ORDER BY src_id")

        def lo(lid, **kw):
            base = dict(loss_time_id=lid, loss_date="2026-09-17", loss_start_time="2026-09-17 08:00",
                        loss_end_time="2026-09-17 08:30", loss_time=1800, loss_type="D031001",
                        shift="D001001", input_type="MANUAL", reason="may dung", i_state="RUNNING")
            base.update(kw)
            ins("t_loss_time", **base)
        ins("t_md_equipment_id", i_equipment_id_id=30, i_code="EQ30", i_name="may 30", i_state="RUNNING",
            i_equipment_line_id=1, i_equipment_process_id=10, i_equipment_workstation_id=100)
        lo(4000)
        ins("t_machine_loss", loss_time_id=4000, i_equipment_id=30)
        ok = run() == 0 and chk() == 0 and nl() == 1 and scope(4000) == ["machine"] and mins(4000) == ["30"]
        check("(k) co ban loss -> 1 dong machine, 30 phut %s" % ("" if ok else errs()), ok)
        # (k1) bang con lap dong (raw mat khoa chinh sau pg_restore -t): TUYET DOI khong duoc nhan doi
        # lan dung — neu nhan doi thi tong thoi gian dung bao cao len gap doi ma so dong van "khop raw"
        ins("t_machine_loss", loss_time_id=4000, i_equipment_id=30)
        check("(k1) t_machine_loss lap -> van 1 dong, van 30 phut",
              run() == 0 and nl() == 1 and mins(4000) == ["30"] and chk() == 0)
        q("DELETE FROM public.t_machine_loss WHERE loss_time_id=4000 AND ctid <> "
          "(SELECT min(ctid) FROM public.t_machine_loss WHERE loss_time_id=4000)")
        # (k2) mot lan dung co mat o CA HAI bang con (raw that loai tru nhau): khong duoc thanh 2 dong
        ins("t_production_loss", loss_time_id=4000, i_prod_order_id=500, workstation_id=100)
        check("(k2) o ca hai bang con -> van 1 dong, scope machine (%s)" % scope(4000),
              run() == 0 and nl() == 1 and scope(4000) == ["machine"] and chk() == 0)
        q("DELETE FROM public.t_production_loss WHERE loss_time_id=4000")
        # (k3) trung loss_time_id trong raw: tong dong van khop raw nhung khoa nguon trung
        lo(4000, reason="trung")
        run()
        e = errs()
        check("(k3) trung loss_time_id -> --check bat trung src_id %s" % e,
              any("fact_loss_time trung src_id: 1 dong thua" in x for x in e) and e != [])
        q("DELETE FROM public.t_loss_time WHERE reason='trung'")
        check("sau (k3) sach", run() == 0 and nl() == 1 and chk() == 0)
        # (k4) thoi luong bat thuong (raw that: 31 dong am, 941 dong = 0, 113 dong dai hon mot ngay,
        # 397 dong lech so voi hieu hai moc): giu nguyen so cua MES, chi dem, --check KHONG duoc SAI
        lo(4001, loss_time=-600)
        lo(4002, loss_time=0, loss_end_time="2026-09-17 08:00")
        lo(4003, loss_time=200000, loss_end_time="2026-09-19 10:00")
        lo(4004, loss_time=1800, loss_end_time="2026-09-17 09:30")
        run()
        st = {}
        e = bc.check_db(db, "FAC01", st)
        check("(k4) am/0/dai/lech chi duoc dem %s %s" % (st.get("loss_minutes"), e),
              e == [] and st.get("loss_minutes") == (1, 1, 1, 3))
        # Dong sai do MES VAN o lai bang (mai mot MES sua thi dung lai duoc) nhung bi danh dau;
        # 4002 dung 0 phut la lan dung that -> VAN hop le
        check("(k4) dong sai o lai bang, chi bi danh dau (%s)" % iv(),
              nl() == 5 and iv() == ["4001:false:minutes_am", "4002:true:-", "4003:false:qua_24_gio",
                                     "4004:true:-"]
              and st.get("loss_invalid") == {"minutes_am": 1, "qua_24_gio": 1})
        # 4001..4004 khong co bang con nao -> scope 'none'; so phut cua chung KHONG duoc cong vao
        # so phut cua may (4000). Va chi cong dong HOP LE: none = 4002 (0) + 4004 (30) = 30, khong
        # phai 3353,3 — day la khoang cach 4 lan giua bao cao dung va bao cao sai
        check("(k4) so phut di rieng tung scope, chi cong dong hop le %s" % st.get("loss_minutes_by_scope"),
              st.get("loss_minutes_by_scope") == {"machine": "30.0", "none": "30.0"})
        check("(k4) so am giu nguyen, khong kep ve 0 (%s)" % mins(4001), mins(4001) == ["-10"])
        q("DELETE FROM public.t_loss_time WHERE loss_time_id IN (4001, 4002, 4003, 4004)")
        # (k4b) bien tren B03r: dung 24 gio (86400 giay) VAN hop le, them 1 giay la qua_24_gio
        # (bat dot bien `<= 86400` -> `< 86400` hay `<= 86401`)
        lo(4005, loss_time=86400, loss_end_time="2026-09-18 08:00")
        lo(4006, loss_time=86401, loss_end_time="2026-09-18 08:00:01")
        run()
        check("(k4b) 86400 hop le, 86401 qua_24_gio (%s)" % iv(),
              iv() == ["4005:true:-", "4006:false:qua_24_gio"] and chk() == 0)
        q("DELETE FROM public.t_loss_time WHERE loss_time_id IN (4005, 4006)")
        # (k5) hai lan dung chong nhau tren CUNG mot may: chi dem, khong gop — gop lai thi tong thoi
        # gian dung khong con khop con so nha may tu bao
        lo(4010, loss_start_time="2026-09-17 08:15", loss_end_time="2026-09-17 08:45")
        ins("t_machine_loss", loss_time_id=4010, i_equipment_id=30)
        run()
        st = {}
        check("(k5) chong lan cung may duoc dem, --check van 0 %s" % st,
              bc.check_db(db, "FAC01", st) == [] and st.get("loss_overlap") == 1 and nl() == 2)
        q("DELETE FROM public.t_loss_time WHERE loss_time_id=4010")
        q("DELETE FROM public.t_machine_loss WHERE loss_time_id=4010")
        # (k5b) lan dung dai A phu ca B lan C, C chi bi A phu (B ket thuc truoc C bat dau): phai dem
        # 2. lag() chi nhin lan ngay truoc (B) nen ra 1 — bat dot bien quay ve lag().
        # 4000 cua nen la 08:00-08:30 cung may 30 -> doi thanh A 08:00-12:00 (so giay giu nguyen).
        q("UPDATE public.t_loss_time SET loss_end_time='2026-09-17 12:00' WHERE loss_time_id=4000")
        lo(4013, loss_start_time="2026-09-17 08:30", loss_end_time="2026-09-17 08:40", loss_time=600)
        lo(4014, loss_start_time="2026-09-17 09:00", loss_end_time="2026-09-17 09:10", loss_time=600)
        for lid in (4013, 4014):
            ins("t_machine_loss", loss_time_id=lid, i_equipment_id=30)
        run()
        st = {}
        e = bc.check_db(db, "FAC01", st)
        check("(k5b) lan dung bi lan dai phia truoc phu, giua co lan khac -> dem 2 (%s) %s"
              % (st.get("loss_overlap"), e), e == [] and st.get("loss_overlap") == 2 and nl() == 3)
        q("DELETE FROM public.t_loss_time WHERE loss_time_id IN (4013, 4014)")
        q("DELETE FROM public.t_machine_loss WHERE loss_time_id IN (4013, 4014)")
        q("UPDATE public.t_loss_time SET loss_end_time='2026-09-17 08:30' WHERE loss_time_id=4000")
        # (k5c) tester B03r: cung gio bat dau cung may -> 1; may khac -> 0; noi dau duoi (08:30) -> 0;
        # 4018 noi tiep 4017 (08:40) -> 0 (loss_end_time raw NOT NULL nen khong co ca NULL). Tong = 1.
        ins("t_md_equipment_id", i_equipment_id_id=31, i_code="EQ31", i_name="may 31", i_state="RUNNING",
            i_equipment_line_id=1, i_equipment_process_id=10, i_equipment_workstation_id=100)
        lo(4015, loss_start_time="2026-09-17 08:00", loss_end_time="2026-09-17 08:10", loss_time=600)
        lo(4016, loss_start_time="2026-09-17 08:05", loss_end_time="2026-09-17 08:20", loss_time=900)
        lo(4017, loss_start_time="2026-09-17 08:30", loss_end_time="2026-09-17 08:40", loss_time=600)
        lo(4018, loss_start_time="2026-09-17 08:40", loss_end_time="2026-09-17 08:50", loss_time=600)
        for lid, eq in ((4015, 30), (4016, 31), (4017, 30), (4018, 30)):
            ins("t_machine_loss", loss_time_id=lid, i_equipment_id=eq)
        run()
        st = {}
        e = bc.check_db(db, "FAC01", st)
        check("(k5c) cung gio bat dau/may khac/noi dau duoi -> dem 1 (%s) %s"
              % (st.get("loss_overlap"), e), e == [] and st.get("loss_overlap") == 1 and nl() == 5)
        q("DELETE FROM public.t_loss_time WHERE loss_time_id IN (4015, 4016, 4017, 4018)")
        q("DELETE FROM public.t_machine_loss WHERE loss_time_id IN (4015, 4016, 4017, 4018)")
        q("DELETE FROM public.t_md_equipment_id WHERE i_equipment_id_id=31")
        # (k6) may khong co trong danh muc -> mat ma may/line nhung lan dung van con, --check van 0
        ins("t_machine_loss", loss_time_id=4011, i_equipment_id=999)
        lo(4011)
        run()
        check("(k6) may mo coi -> equipment_code/line_code NULL, --check 0",
              q("SELECT coalesce(equipment_code,'-')||coalesce(line_code,'-') FROM mes_core.fact_loss_time "
                "WHERE src_id=4011") == ["--"] and scope(4011) == ["machine"] and chk() == 0)
        q("DELETE FROM public.t_loss_time WHERE loss_time_id=4011")
        q("DELETE FROM public.t_machine_loss WHERE loss_time_id=4011")
        # (k7) ma ca la (D001007/D001008 nhu TMS that) va khong ghi ca: ca hai deu gom ve ca 1 va
        # danh dau shift_defaulted — khong duoc de NULL, cung khong duoc giu ma khong co trong danh muc
        lshift = lambda: q("SELECT shift||':'||shift_defaulted FROM mes_core.fact_loss_time "  # noqa: E731
                           "WHERE src_id=4000")
        q("UPDATE public.t_loss_time SET shift='D001007' WHERE loss_time_id=4000")
        st = {}
        run()
        check("(k7) ma ca la -> gom ve ca 1 (%s)" % lshift(),
              lshift() == ["D001001:true"] and bc.check_db(db, "FAC01", st) == []
              and st.get("loss_shift_defaulted") == 1)
        q("UPDATE public.t_loss_time SET shift=NULL WHERE loss_time_id=4000")
        run()
        check("(k7) khong ghi ca -> cung ca 1 (%s)" % lshift(), lshift() == ["D001001:true"] and chk() == 0)
        # (k7b) B03r: ma ca chi con o dong DELETED cua danh muc = ca khong ton tai -> gom ve ca 1 ca o
        # lan dung (core_40) lan luot quet (core_20). D001000 < D001001: neu ca mac dinh lay ca dong
        # DELETED thi "ca 1" se thanh D001000 -> bat luon dot bien bo loc RUNNING cua ca mac dinh.
        ins("t_md_shift_info", i_shift_info_id=90, i_code="D001000", i_state="DELETED")
        q("UPDATE public.t_loss_time SET shift='D001000' WHERE loss_time_id=4000")
        q("UPDATE public.t_production_scan SET i_shift='D001000' WHERE i_scan_id=1001")
        sshift = lambda: q("SELECT shift||':'||shift_defaulted FROM mes_core.fact_production_scan "  # noqa: E731
                           "WHERE scan_id=1001")
        run()
        check("(k7b) ma ca chi o dong DELETED -> ca 1, danh dau (loss %s, scan %s)" % (lshift(), sshift()),
              lshift() == ["D001001:true"] and sshift() == ["D001001:true"] and chk() == 0)
        # Cung ma ca do ma co them mot dong HIDDEN -> ca that (an khoi man hinh, khong phai xoa)
        ins("t_md_shift_info", i_shift_info_id=91, i_code="D001000", i_state="HIDDEN")
        run()
        check("(k7b) them dong HIDDEN -> giu ma ca (loss %s, scan %s)" % (lshift(), sshift()),
              lshift() == ["D001000:false"] and sshift() == ["D001000:false"] and chk() == 0)
        q("DELETE FROM public.t_md_shift_info WHERE i_shift_info_id IN (90, 91)")
        q("UPDATE public.t_production_scan SET i_shift='D001001' WHERE i_scan_id=1001")
        q("UPDATE public.t_loss_time SET shift='D001001' WHERE loss_time_id=4000")
        check("(k7) ca dung thi giu nguyen, khong danh dau",
              run() == 0 and lshift() == ["D001001:false"] and chk() == 0)
        # (k8) loss_date rac -> ca lan dung ROLLBACK, ban cu nguyen
        lo(4012, loss_date="17/09/2026")
        check("(k8) loss_date rac -> dung 1, ban cu nguyen", run() == 1 and nl() == 1 and only_core())
        q("DELETE FROM public.t_loss_time WHERE loss_time_id=4012")
        check("sau (k) sach", run() == 0 and chk() == 0 and nl() == 1)

        blk("(l)")
        # ------------------------------------------------------------------ (l) B03f1: lich + kiem tra
        # Lich la MAU SO OEE: ngay rac hoac so giay doi kieu phai lam ca lan dung dung lai (ban cu
        # nguyen), khong duoc ra mau so sai am tham.
        ncal = lambda: int(q("SELECT count(*) FROM mes_core.fact_work_calendar")[0])  # noqa: E731

        def cal(cid, **kw):
            base = dict(i_work_calendar_summary_id=cid, process_id=10, work_date="2026-09-17", i_shift_code="D001001",
                        i_type="D045001", work_time=12600, rest_time=1800, over_time=0, i_state="RUNNING")
            base.update(kw)
            ins("t_md_work_calendar_summary", **base)
        cal(5000)
        # B03f2b-2: moi lan kiem phai ra vat tu (material_code NOT NULL) -> lan kiem nao cung co dong ke hoach 6900 (M1)
        ins("t_md_good_receipt_plan", i_gr_plan_id=6900, gr_no="GR6900", material_id=40, i_state="RUNNING")
        for iid in (6000, 6001, 6020):
            ins("t_inspection_gr_plan_result", inspection_id=iid, i_gr_plan_id=6900)
        ins("t_inspection_gr_result", inspection_id=6000, inspection_time="2026-09-17 09:00", qty=10, sample_qty=2,
            ng_qty=0, qc_result="D024002", i_state="RUNNING")
        ok = run() == 0 and chk() == 0 and ncal() == 1 and n("fact_inspection") == 1
        check("(l) co ban lich + kiem tra -> dung 0, --check 0 %s" % ("" if ok else errs()), ok)
        # (l1) work_date rac -> ROLLBACK, loi chi ro cach tim dong hong (co ca bang lich)
        for v in ("17/09/2026", "", "2026-02-30", "abc"):
            cal(5009, work_date=v)
            check("(l1) work_date %r -> dung 1, ban cu nguyen" % v, run() == 1 and ncal() == 1 and only_core())
            try:
                bc.build_db(db, "FAC01")
                check("(l1) work_date %r -> build_db phai loi" % v, False)
            except bc.CoreError as ex:
                check("(l1) work_date %r -> loi chi ro dong hong (%s)" % (v, str(ex)[-80:]),
                      bc.DATE_HINT in str(ex) and "t_md_work_calendar_summary" in str(ex))
            q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id=5009")
        # (l2) work_date NULL -> dong van vao, --check bat date NULL (mau so mat mot doan ma khong ai biet)
        cal(5010, work_date=None)
        run()
        e = errs()
        check("(l2) work_date NULL -> --check bat %s" % e,
              any("fact_work_calendar.date NULL 1" in x for x in e) and e != [])
        q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id=5010")
        # (l3) raw doi kieu work_time sang chuoi: so thi van dung, chu rac thi ROLLBACK
        q("ALTER TABLE public.t_md_work_calendar_summary ALTER COLUMN work_time TYPE varchar(255)")
        cal(5011, work_time="3600")
        check("(l3) work_time chuoi '3600' -> dung 0, minutes numeric 60",
              run() == 0 and chk() == 0
              and q("SELECT (minutes::float8)::text FROM mes_core.fact_work_calendar WHERE src_id=5011") == ["60"])
        q("UPDATE public.t_md_work_calendar_summary SET work_time='abc' WHERE i_work_calendar_summary_id=5011")
        check("(l3) work_time 'abc' -> dung 1, ban cu nguyen", run() == 1 and ncal() == 2 and only_core())
        q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id=5011")
        q("ALTER TABLE public.t_md_work_calendar_summary ALTER COLUMN work_time TYPE integer USING work_time::integer")
        check("sau (l3) sach", run() == 0 and chk() == 0 and ncal() == 1)
        # (l4) cot cua mes_core bi doi kieu (tay ai do / phien ban SQL cu): --check phai SAI ro rang,
        # khong duoc no tung giua chung vi `WHERE NOT is_valid` tren cot text
        for tbl, col in (("fact_work_calendar", "minutes"), ("fact_work_calendar", "is_valid"),
                         ("fact_work_calendar", "date"), ("fact_inspection", "qty"), ("fact_inspection", "ng_qty")):
            q("ALTER TABLE mes_core.%s ALTER COLUMN %s TYPE text" % (tbl, col))
            try:
                e = errs()
            except bc.CoreError as ex:
                e = ["NO: %s" % ex]
            check("(l4) %s.%s thanh text -> --check bao kieu %s" % (tbl, col, e),
                  any(("%s.%s kieu text" % (tbl, col)) in x for x in e) and not any(x.startswith("NO:") for x in e)
                  and chk() == 1)
            run()
        # (l5) process trung trong raw -> doan lich nhan doi -> --check bat qua so dong
        ins("t_md_process", process_id=10, line_id=1, i_code="P1c", name="p1c", i_state="RUNNING")
        run()
        e = errs()
        check("(l5) process trung -> --check bat lich nhan dong %s" % e,
              any(x.startswith("fact_work_calendar 2 dong != t_md_work_calendar_summary 1") for x in e))
        q("DELETE FROM public.t_md_process WHERE i_code='P1c'")
        # (l6) doan lich cua process khong ton tai -> mo coi, chi dem, --check van DAT
        cal(5012, process_id=999)
        run()
        st = {}
        check("(l6) process mo coi -> line NULL, duoc dem, --check 0",
              bc.check_db(db, "FAC01", st) == [] and st.get("calendar_line_orphan") == 1)
        q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id=5012")
        # (l7) trung khoa trong raw (pg_restore -t bo khoa chinh) -> --check bat
        cal(5000, work_time=100)
        ins("t_inspection_gr_result", inspection_id=6000, qty=1, i_state="RUNNING")
        run()
        e = errs()
        check("(l7) trung khoa -> --check bat ca hai %s" % e,
              any("fact_work_calendar trung src_id: 1 dong thua" in x for x in e)
              and any("fact_inspection trung src_id: 1 dong thua" in x for x in e) and e != [])
        q("DELETE FROM public.t_md_work_calendar_summary WHERE work_time=100")
        q("DELETE FROM public.t_inspection_gr_result WHERE qty=1")
        # (l8) kiem tra: ng_qty > qty la so vo ly cua MES -> chi dem/log, --check DAT
        ins("t_inspection_gr_result", inspection_id=6001, inspection_time="2026-09-17 10:00", qty=1, ng_qty=5,
            i_state="RUNNING")
        run()
        st = {}
        check("(l8) ng_qty > qty chi dem, --check 0",
              bc.check_db(db, "FAC01", st) == [] and st.get("inspection_ng_gt_qty") == 1)
        q("DELETE FROM public.t_inspection_gr_result WHERE inspection_id=6001")
        # (t1) tester B03f2b-2: lan kiem CO ke hoach va co 2 dong nhan -> core 1 dong (vat tu ke hoach), phep tinh lai
        # doc lap cung phai 1 dong (khong noi duong nhan khi da co ke hoach) -> --check DAT, khong SAI gia
        ins("t_inspection_gr_result", inspection_id=6030, inspection_time="2026-09-17 11:00", qty=3, i_state="RUNNING")
        ins("t_inspection_gr_plan_result", inspection_id=6030, i_gr_plan_id=6900)
        ins("t_label_detail", label_detail_id=7101, i_material_id=40, i_state="RUNNING")
        for lid in (7001, 7002):
            ins("t_label", label_id=lid, label_detail_id=7101, label_no="L%d" % lid, i_state="RUNNING")
            ins("t_inspection_gr_label_result", inspection_id=6030, gr_plan_inspection_id=6030, label_id=lid)
        rc = run()
        st = {}
        e = bc.check_db(db, "FAC01", st)
        r = q("SELECT count(*) || ':' || string_agg(inspect_kind || ':' || material_source, ',') FROM mes_core.fact_inspection "
              "WHERE src_id = 6030")
        check("(t1) ke hoach + 2 dong nhan -> core 1 dong, --check DAT (rc=%s, %s, %s)" % (rc, r, e),
              rc == 0 and r == ["1:plan:gr_plan"] and e == [] and st.get("inspection_key_diff") == (0, 0))
        q("DELETE FROM public.t_inspection_gr_label_result WHERE inspection_id=6030")
        q("DELETE FROM public.t_label WHERE label_id IN (7001, 7002)")
        q("DELETE FROM public.t_label_detail WHERE label_detail_id=7101")
        q("DELETE FROM public.t_inspection_gr_plan_result WHERE inspection_id=6030")
        q("DELETE FROM public.t_inspection_gr_result WHERE inspection_id=6030")
        check("sau (l) sach", run() == 0 and chk() == 0 and ncal() == 1 and n("fact_inspection") == 1)

        blk("(m)")
        # ------------------------------------------------------------------ (m) B03f1 kiem thu doc lap
        cv = lambda cid, col: q("SELECT coalesce(%s::text, '-') FROM mes_core.fact_work_calendar "  # noqa: E731
                                "WHERE src_id=%d" % (col, cid))
        # (m1) work_time = 0 la bien duoi: VAN hop le (bat dot bien `>= 0` -> `> 0`)
        cal(5020, work_time=0)
        check("(m1) work_time 0 -> dung 0, is_valid true, ly do NULL, minutes 0",
              run() == 0 and chk() == 0 and cv(5020, "is_valid") == ["true"] and cv(5020, "invalid_reason") == ["-"]
              and cv(5020, "minutes::float8") == ["0"])
        q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id=5020")
        # (m2) work_time NULL -> minutes/is_valid NULL: --check phai bat (dong bien mat khoi `WHERE is_valid`)
        cal(5021, work_time=None)
        run()
        e = errs()
        check("(m2) work_time NULL -> --check bat minutes + is_valid NULL %s" % e,
              any("fact_work_calendar.minutes NULL 1" in x for x in e)
              and any("fact_work_calendar.is_valid NULL 1" in x for x in e) and e != [])
        q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id=5021")
        # (m3) process CO trong danh muc nhung line_id NULL -> mo coi, dem, --check van DAT
        ins("t_md_process", process_id=20, line_id=None, line_i_factory_code=None, i_code="P20", name="p20",
            i_state="RUNNING")
        cal(5022, process_id=20)
        run()
        st = {}
        check("(m3) process khong line -> line NULL, process_code co, dem mo coi, --check 0",
              bc.check_db(db, "FAC01", st) == [] and st.get("calendar_line_orphan") == 1
              and cv(5022, "line_id") == ["-"] and cv(5022, "process_code") == ["P20"])
        q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id=5022")
        q("DELETE FROM public.t_md_process WHERE process_id=20")
        # (m4) cung process_id o nha may khac (DJVN1) -> KHONG nhan dong lich (bat dot bien bo khoa factory)
        insert(db, "t_md_process", "DJVN1", process_id=10, line_id=1, i_code="PDJ", name="pdj", i_state="RUNNING")
        run()
        check("(m4) process trung id khac nha may -> lich van 1 dong, process_code P1",
              ncal() == 1 and cv(5000, "process_code") == ["P1"])
        q("DELETE FROM public.t_md_process WHERE i_code='PDJ'")
        # (m5) ranh gioi nam: ca dem bat dau 31/12 23:00 tinh cho work_date, khong phai ngay cua moc bat dau
        cal(5023, work_date="2025-12-31", i_start_date_time="2025-12-31 23:00", i_end_date_time="2026-01-01 07:00")
        cal(5024, work_date="2026-01-01", i_start_date_time="2025-12-31 23:00", i_end_date_time="2026-01-01 07:00")
        check("(m5) 31/12 - 01/01 -> date theo work_date",
              run() == 0 and chk() == 0 and cv(5023, "date") == ["2025-12-31"] and cv(5024, "date") == ["2026-01-01"]
              and cv(5024, "start_at") == ["2025-12-31 23:00:00"])
        q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id IN (5023, 5024)")
        # (m6) kiem tra: 31/12 23:59:59 -> date 31/12; remark Anh/Han + email + dai -> che roi cat 200; qty am giu
        ins("t_inspection_gr_result", inspection_id=6020, inspection_time="2025-12-31 23:59:59", qty=-5, ng_qty=0,
            qc_result="D024001", remark="검사 불합격 NG see qc.lead@dongjin.vn or +84912345678 " + "x" * 190,
            user_id=77, i_state="RUNNING")
        run()
        r = q("SELECT date || '|' || qty || '|' || length(remark) || '|' || remark FROM mes_core.fact_inspection "
              "WHERE src_id=6020")
        check("(m6) kiem tra ranh gioi nam/remark/qty am %s" % [x[:90] for x in r],
              chk() == 0 and len(r) == 1 and r[0].startswith("2025-12-31|-5|200|검사 불합격 NG see [email] or [so-dien-thoai] x")
              and "@" not in r[0] and "912345678" not in r[0])
        q("DELETE FROM public.t_inspection_gr_result WHERE inspection_id=6020")
        # (m7) bang lich + kiem tra rong -> dung 0, --check 0 (bang rong khong phai loi)
        q("ALTER TABLE public.t_md_work_calendar_summary RENAME TO t_cal_keep")
        q("CREATE TABLE public.t_md_work_calendar_summary (LIKE public.t_cal_keep INCLUDING ALL)")
        q("ALTER TABLE public.t_inspection_gr_result RENAME TO t_insp_keep")
        q("CREATE TABLE public.t_inspection_gr_result (LIKE public.t_insp_keep INCLUDING ALL)")
        rc = run()
        check("(m7) lich + kiem tra rong -> dung 0, --check 0, 0 dong",
              rc == 0 and chk() == 0 and ncal() == 0 and n("fact_inspection") == 0)
        q("DROP TABLE public.t_md_work_calendar_summary")
        q("ALTER TABLE public.t_cal_keep RENAME TO t_md_work_calendar_summary")
        q("DROP TABLE public.t_inspection_gr_result")
        q("ALTER TABLE public.t_insp_keep RENAME TO t_inspection_gr_result")
        check("sau (m) sach", run() == 0 and chk() == 0 and ncal() == 1 and n("fact_inspection") == 1)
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
