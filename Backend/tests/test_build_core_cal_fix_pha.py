# -*- coding: utf-8 -*-
"""B03v3 — tester doc lap: co pha gia dinh cua luat sua lich (bo doan <= 1 giay, ban khai ghi SAU doan cuoi).

Do tren raw 20/09 (chi doc):
  * TMS 2024-07-30..2024-12-07: 374 bo doan co ban khai t_md_work_calendar ghi < 1 giay TRUOC doan dau cua bo (MES cu
    ghi ban khai truoc, doan sau) -> "ban khai = ban ghi ngay sau doan cuoi" noi sai ban khai (212 bo khong noi duoc
    gi, 162 bo noi vao ban khai cua ca khac/form khac). DJVN: 1 bo (PR01 2026-07-10 D001005, f32 ghi 0,11 s truoc).
  * Khoang cach giua cac doan trong mot bo: toi da 0,41 s (TMS) / 0,17 s (DJVN); giua hai lan khai >= 3,96 s.

Ca: (p1) khai lap kieu MES cu (ban khai ghi TRUOC doan) -> phai giu bo cua ban khai sau cung; (p2a) bo doan rai 1,4 s
nhung moi khoang < 1 s -> mot bo, khong sua; (p2b) mot bo co khoang 1,2 s giua hai doan, ca hai phan cung mot ban
khai -> khong phai khai lap, khong duoc loai doan; (p3) hai lan khai cach nhau < 1 s (co ban khai xen giua) -> van
phai tach hai bo, giu bo sau; (p4) ranh gioi 31/12 -> 01/01 (ca dem UTC, quet dem 04:30 VN 01/01 thuoc ngay 31/12);
(p5) ma ca la D009999 khung 00:00 3 doan -> khong dung lai; (p6) doan bat dau dung 06:00 VN / 05:59 VN; (0) --check sach tren du lieu pha, va (0m) core_50 quay lai gia dinh cu
"ban khai = ban ghi ngay SAU doan cuoi" -> --check (phep doc lap ghep ban khai hai phia) phai SAI.

Chay:  python tests/test_build_core_cal_fix_pha.py   (tu thu muc Backend). Khong goi Groq / MES.
Container tam `sun_test_<ngau nhien>` (docker rm -f -v dung ten do); thu muc tam mkdtemp xoa qua dung bien do.
Khong dung toi sun_dw, sun_postgres hay _data.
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

from _fact_base import ENV_KEYS, IMAGE, Clock, Env, docker_ok, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
CLOCK = Clock("pha")
CLOCK.install()
blk = CLOCK.blk
CAL = "fact_work_calendar"
LM = "fact_line_work_minutes"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    CLOCK.count(1)
    if not cond:
        fails += 1
        print("SAI ", name)


def sql_dir(tmp, name, pairs, fname="core_50_calendar.sql"):
    d = os.path.join(tmp, "sql_" + name)
    os.makedirs(d)
    for f in bc.sql_files():
        shutil.copy(f, d)
    p = os.path.join(d, fname)
    with open(p, encoding="utf-8") as fh:
        s = fh.read()
    for a, b in pairs:
        check("dot bien %s: tim thay %r" % (name, a), a in s)
        s = s.replace(a, b)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(s)
    return d


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bccfp_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q, ins = E.q, E.ins
        E.seed_base()
        for sid, form, code, st, et in ((12, 12, "D001001", "06:00", "14:00"), (16, 16, "D001001", "06:00", "18:00"),
                                        (17, 17, "D001002", "18:00", "06:00"), (39, 39, "D009999", "00:00", "00:00")):
            ins("t_md_shift_info", i_shift_info_id=200 + sid, i_code=code, i_state="RUNNING", start_time=st,
                end_time=et, i_work_form_id=form, work_form_factory_code="FAC01")

        def cal(cid, d, sh_, st, et, wt, rt=0, log=None, utc=False):
            ins("t_md_work_calendar_summary", i_work_calendar_summary_id=cid, process_id=10, work_date=d,
                i_shift_code=sh_, i_type="D045001" if utc else None, start_time=st, end_time=et, work_time=wt,
                rest_time=rt, over_time=0, i_state="RUNNING", i_dte_log_i=log,
                i_start_date_time=(d + " 00:00") if utc else None, i_end_date_time=(d + " 00:00") if utc else None)

        def wc(wid, d, form, log):
            ins("t_md_work_calendar", i_work_calendar_id=wid, work_date=d, process_id=10, pr_i_factory_code="FAC01",
                work_form_id=form, work_form_factory_code="FAC01", i_dte_log_i=log, i_state="RUNNING")

        # (p1) MES cu (gio VN, start_at NULL): ban khai ghi TRUOC doan. Form 12 (06-14) roi form 16 (06-18, sau cung)
        wc(501, "2024-10-01", 12, "2024-10-01 04:41:39.48")
        cal(5011, "2024-10-01", "D001001", "06:00", "10:30", 14400, 1800, "2024-10-01 04:41:39.64")
        cal(5012, "2024-10-01", "D001001", "10:30", "14:00", 12600, 0, "2024-10-01 04:41:39.66")
        wc(502, "2024-10-01", 16, "2024-10-01 05:10:00.00")
        cal(5021, "2024-10-01", "D001001", "06:00", "10:30", 14400, 1800, "2024-10-01 05:10:00.15")
        cal(5022, "2024-10-01", "D001001", "10:30", "14:30", 12600, 1800, "2024-10-01 05:10:00.17")
        cal(5023, "2024-10-01", "D001001", "14:30", "18:00", 12600, 0, "2024-10-01 05:10:00.19")
        # (p2a) mot bo rai 1,4 s, moi khoang 0,7 s -> mot bo
        cal(5101, "2024-10-02", "D001001", "06:00", "10:30", 14400, 1800, "2024-10-02 01:00:00.00")
        cal(5102, "2024-10-02", "D001001", "10:30", "14:30", 12600, 1800, "2024-10-02 01:00:00.70")
        cal(5103, "2024-10-02", "D001001", "14:30", "18:00", 12600, 0, "2024-10-02 01:00:01.40")
        wc(511, "2024-10-02", 16, "2024-10-02 01:00:01.60")
        # (p2b) mot bo co khoang 1,2 s (MES cham), chi MOT ban khai -> khong phai khai lap
        cal(5201, "2024-10-03", "D001001", "06:00", "10:30", 14400, 1800, "2024-10-03 01:00:00.00")
        cal(5202, "2024-10-03", "D001001", "10:30", "14:30", 12600, 1800, "2024-10-03 01:00:01.20")
        cal(5203, "2024-10-03", "D001001", "14:30", "18:00", 12600, 0, "2024-10-03 01:00:01.30")
        wc(521, "2024-10-03", 16, "2024-10-03 01:00:01.50")
        # (p3) hai lan khai cach nhau 0,5 s (doan -> ban khai -> doan -> ban khai)
        cal(5301, "2024-10-04", "D001001", "06:00", "10:30", 14400, 1800, "2024-10-04 01:00:00.00")
        cal(5302, "2024-10-04", "D001001", "10:30", "14:00", 12600, 0, "2024-10-04 01:00:00.05")
        wc(531, "2024-10-04", 12, "2024-10-04 01:00:00.20")
        cal(5311, "2024-10-04", "D001001", "06:00", "10:30", 14400, 1800, "2024-10-04 01:00:00.50")
        cal(5312, "2024-10-04", "D001001", "10:30", "14:30", 12600, 1800, "2024-10-04 01:00:00.55")
        cal(5313, "2024-10-04", "D001001", "14:30", "18:00", 12600, 0, "2024-10-04 01:00:00.60")
        wc(532, "2024-10-04", 16, "2024-10-04 01:00:00.80")
        # (p4) 31/12 -> 01/01: ca dem UTC 11:00-23:00 = 18:00-06:00 VN; 01/01 chi co ca ngay
        cal(5401, "2025-12-31", "D001002", "11:00", "15:30", 14400, 1800, "2025-12-31 01:00:00.10", True)
        cal(5402, "2025-12-31", "D001002", "15:30", "19:30", 12600, 1800, "2025-12-31 01:00:00.12", True)
        cal(5403, "2025-12-31", "D001002", "19:30", "23:00", 12600, 0, "2025-12-31 01:00:00.14", True)
        wc(541, "2025-12-31", 17, "2025-12-31 01:00:00.50")
        cal(5411, "2026-01-01", "D001001", "23:00", "03:30", 14400, 1800, "2026-01-01 01:00:00.10", True)
        cal(5412, "2026-01-01", "D001001", "03:30", "07:30", 12600, 1800, "2026-01-01 01:00:00.12", True)
        cal(5413, "2026-01-01", "D001001", "07:30", "11:00", 12600, 0, "2026-01-01 01:00:00.14", True)
        wc(542, "2026-01-01", 16, "2026-01-01 01:00:00.50")
        E.scan(9401, i_scan_date="2025-12-31", i_scan_time="2025-12-31 21:30")  # 04:30 VN 01/01 -> ngay 31/12
        E.scan(9402, i_scan_date="2026-01-01", i_scan_time="2026-01-01 16:00")  # 23:00 VN 01/01 -> ngay 01/01
        # (p5) ma ca la D009999, khung 00:00, 3 doan -> khong dung lai
        cal(5501, "2026-02-02", "D009999", "17:00", "03:30", 36000, 1800, "2026-02-02 01:00:00.10", True)
        cal(5502, "2026-02-02", "D009999", "03:30", "07:30", 12600, 1800, "2026-02-02 01:00:00.12", True)
        cal(5503, "2026-02-02", "D009999", "07:30", "17:00", -52140, 0, "2026-02-02 01:00:00.14", True)
        wc(551, "2026-02-02", 39, "2026-02-02 01:00:00.50")
        # (p6) gio VN dung 06:00 (khong +1 ngay) va 05:59 (+1 ngay)
        cal(5601, "2024-10-05", "D001002", "06:00", "07:00", 3600, 0, "2024-10-05 01:00:00.10")
        cal(5602, "2024-10-05", "D001002", "05:59", "06:00", 60, 0, "2024-10-05 01:00:00.12")

        def seg(cid):
            r = q("SELECT concat_ws('|', coalesce(fix_rule, '-'), excluded::text, coalesce(to_char(fixed_start_at, "
                  "'YYYY-MM-DD HH24:MI'), '-'), coalesce(to_char(fixed_end_at, 'YYYY-MM-DD HH24:MI'), '-'), "
                  "coalesce(round(fixed_minutes)::text, '-')) FROM mes_core.%s WHERE src_id = %d" % (CAL, cid))
            return r[0] if r else "<khong co>"

        def line(d, sh_):
            r = q("SELECT concat_ws(':', round(minutes), coalesce(round(raw_minutes)::text, '-'), segments, "
                  "fixed_segments, overlap::text, night_scan_no_calendar::text) "
                  "FROM mes_core.%s WHERE date = '%s' AND shift = '%s'" % (LM, d, sh_))
            return r[0] if r else "<khong co dong>"

        bc.build_db(db, "FAC01")
        e = bc.check_db(db, "FAC01")
        check("(0) --check sach tren du lieu pha %s" % [x[:300] for x in e], e == [])
        # (0m) gia dinh cu (chi ban khai ghi SAU doan cuoi, khong cua so) -> p1 giu nham bo form 12; --check phai bat
        d = sql_dir(tmp, "0m", [("AND ((w.i_dte_log_i <= p.t0 AND w.i_dte_log_i >= p.t0 - interval '1 second')\n"
                                 "               OR (w.i_dte_log_i >= p.t1 AND w.i_dte_log_i <= p.t1 + interval '60 seconds'))",
                                 "AND w.i_dte_log_i >= p.t1")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = bc.check_db(db, "FAC01")
        check("(0m) core gia dinh cu -> --check SAI tai p1 %s" % [x[:400] for x in e],
              any("lech phep tinh lai doc lap luat sua lich" in x and "5011:khai_lap_bo:false:" in x for x in e))
        bc.build_db(db, "FAC01")

        blk("(p1)")
        check("(p1) ban khai ghi TRUOC doan: bo cua ban khai sau cung (form 16) phai duoc giu %s / %s"
              % ([seg(i) for i in (5011, 5021, 5023)], line("2024-10-01", "D001001")),
              seg(5021).startswith("khai_lap_bo|false|2024-10-01 06:00") and seg(5011).startswith("khai_lap_bo|true|")
              and line("2024-10-01", "D001001").startswith("660:"))
        blk("(p2)")
        check("(p2a) bo rai 1,4 s (moi khoang 0,7 s) -> mot bo, khong sua %s" % line("2024-10-02", "D001001"),
              line("2024-10-02", "D001001") == "660:660:3:0:false:false")
        check("(p2b) mot bo, mot ban khai, khoang 1,2 s -> khong loai doan nao %s / %s"
              % ([seg(i) for i in (5201, 5202, 5203)], line("2024-10-03", "D001001")),
              line("2024-10-03", "D001001").startswith("660:") and not seg(5201).startswith("khai_lap_bo|true"))
        blk("(p3)")
        check("(p3) hai lan khai cach 0,5 s (ban khai xen giua) -> tach bo, giu bo sau %s / %s"
              % ([seg(i) for i in (5301, 5311)], line("2024-10-04", "D001001")),
              seg(5301).startswith("khai_lap_bo|true|") and line("2024-10-04", "D001001") == "660:1110:3:5:false:false")
        blk("(p4)")
        check("(p4) ca dem 31/12 UTC -> 18:00 31/12 .. 06:00 01/01 VN %s %s" % (seg(5401), seg(5403)),
              seg(5401) == "-|false|2025-12-31 18:00|2025-12-31 22:30|240"
              and seg(5403) == "-|false|2026-01-01 02:30|2026-01-01 06:00|210")
        check("(p4) quet 04:30 VN 01/01 thuoc 31/12 co lich dem -> khong co; 23:00 VN 01/01 chi co ca ngay -> co %s / %s"
              % (line("2025-12-31", "D001002"), line("2026-01-01", "D001001")),
              line("2025-12-31", "D001002") == "660:660:3:0:false:false"
              and line("2026-01-01", "D001001") == "660:660:3:0:false:true")
        blk("(p5)")
        check("(p5) ma ca la khung 00:00 -> khong dung lai %s" % seg(5501), seg(5501).startswith("-|false|"))
        blk("(p6)")
        check("(p6) 06:00 VN -> cung ngay, 05:59 VN -> +1 ngay %s / %s" % (seg(5601), seg(5602)),
              seg(5601) == "-|false|2024-10-05 06:00|2024-10-05 07:00|60"
              and seg(5602) == "-|false|2024-10-06 05:59|2024-10-06 06:00|1")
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
