# -*- coding: utf-8 -*-
"""Ca co tinh lam hong fact_work_calendar / fact_inspection (B03f1), khoi (l) va kiem thu doc lap (m): lich/kiem
tra ngay rac / doi kieu / trung khoa / mo coi.
Tach tu test_build_core_fact_hong_klm.py (B20d, ca giu nguyen) — bo do mat 1.075-1.080 s (~72% tran 25 phut) khi
tang 1 chay song song, vuot quy tac 15 phut. Khoi (k) dung may o test_build_core_fact_hong_k.py; (l) khong dung
dong nao cua (k) nen chi can du lieu co ban.
Nen chung (container, fixture, du lieu co ban, dong ho theo khoi) o _fact_base.py.

Chay:  python tests/test_build_core_fact_hong_lm.py   (tu thu muc Backend). Khong goi Groq / MES.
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
    tmp = tempfile.mkdtemp(prefix="sun_test_bclm_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q, ins, run, chk, errs, n, only_core = E.q, E.ins, E.run, E.chk, E.errs, E.n, E.only_core
        # Cung du lieu co ban voi bo fact_hong (PO 500 3 luot quet). Ca o duoi khong phu thuoc cac dong loi cua
        # (i)/(j) ben bo kia (khong ca nao dem fact_defect), cung khong dung dong dung may con lai sau (k).
        E.seed_base()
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
        # (m6) kiem tra: 31/12 16:59:59 UTC = 31/12 23:59:59 VN -> date 31/12 (B40b vong 2: inspection_time la UTC, ngay
        # theo gio VN); remark Anh/Han + email + dai -> che roi cat 200; qty am giu
        ins("t_inspection_gr_result", inspection_id=6020, inspection_time="2025-12-31 16:59:59", qty=-5, ng_qty=0,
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
