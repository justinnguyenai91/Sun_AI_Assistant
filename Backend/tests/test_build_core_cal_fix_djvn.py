# -*- coding: utf-8 -*-
"""B03v3: luat SUA LICH trong kho — phan DJVN: luat c (djvn_khung_0000) va luat d (night_scan_no_calendar).
Phan TMS (luat a, b, sua tay, dot bien core_50 chung) o test_build_core_cal_fix.py.

Luat chu san pham 26/09 (docs/kho-du-lieu-MES.md muc 7): bo sinh tu khung ca chua cau hinh 00:00-00:00 (form 25-30
DJVN) dung lai theo khung chuan 12 gio: D001001/D001004 06:00-18:00 (nghi 10:00, 14:00), D001005/D001002 18:00-06:00
(nghi 22:00, 02:00) = 660 phut. KHONG tu sinh ca dem: line x ngay co quet 18:00-06:00 gio VN (scan_time luu UTC) ma
process cuoi khong co lich dem -> co night_scan_no_calendar tren moi dong (ca) cua line x ngay do.

Ca: (c) khung 00:00 D001001 -> 06:00-18:00, doan am thanh 210 phut; (c2) khung 00:00 D001002 -> 18:00-06:00; (c3)
khung 00:00 chi 2 doan -> khong sua; (d) quet 22:00 VN, chi co lich ngay -> co; co lich dem (ke ca lich dem vua dung
lai o c2) -> khong co; 17:59 VN va 06:00 VN hom sau -> khong phai dem; 18:00 VN va 05:59 VN hom sau -> dem; quet dem
ngay khong co lich -> chi dem o --check; (m) dot bien (bo luat c, D001002 thanh ca ngay, quet coi la gio VN, ngay san
xuat cua luot quet sai) va sua tay co -> --check SAI.

Chay:  python tests/test_build_core_cal_fix_djvn.py   (tu thu muc Backend). Khong goi Groq / MES.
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
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import FIXTURE, ENV_KEYS, IMAGE, Clock, docker_ok, insert, logs_of, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
CLOCK = Clock("nen")
CLOCK.install()
blk = CLOCK.blk
DJ = "raw_djvn_20260918"
CAL = "fact_work_calendar"
LM = "fact_line_work_minutes"
FIXDIFF = "lech phep tinh lai doc lap luat sua lich"
LMDIFF = "fact_line_work_minutes lech phep tinh lai doc lap"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    CLOCK.count(1)
    if not cond:
        fails += 1
        print("SAI ", name)


def sql_dir(tmp, name, pairs, fname):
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


def load_djvn(cname):
    lr.psql("CREATE DATABASE %s" % DJ)
    with open(FIXTURE, "r", encoding="utf-8") as f:
        schema = f.read()
    r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", DJ, "-X", "-q", "-v", "ON_ERROR_STOP=1",
            "-f", "-"], input=schema, stdin=None)
    check("nap fixture DJVN: %s" % r.stderr.strip()[-300:], r.returncode == 0)
    return r.returncode == 0


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bccfd_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check) or not load_djvn(cname):
            return

        def ins(table, **kw):
            insert(DJ, table, "DJVN1", **kw)

        def q(s):
            return lr.psql(s, DJ)

        ins("t_md_line", line_id=1, part_id=1, i_code="ARMB", i_name="l1", i_state="RUNNING")
        ins("t_md_process", process_id=10, line_id=1, i_code="P1", name="p1", final_yn="Y", i_state="RUNNING")
        ins("t_md_work_station", workstation_id=100, process_id=10, i_code="W1", i_name="w1", i_state="RUNNING")
        # Khung ca nhu raw DJVN 20/09: form 25 / 28 chua cau hinh (00:00-00:00), form 31 / 32 dung
        for sid, form, code, st, et in ((28, 25, "D001001", "00:00", "00:00"), (32, 28, "D001002", "00:00", "00:00"),
                                        (31, 28, "D001005", "00:00", "00:00"), (37, 31, "D001004", "06:00", "18:00"),
                                        (39, 32, "D001005", "18:00", "06:00")):
            ins("t_md_shift_info", i_shift_info_id=sid, i_code=code, i_state="RUNNING", start_time=st, end_time=et,
                i_work_form_id=form, work_form_factory_code="DJVN1")

        def cal(cid, d, sh_, st, et, wt, rt, log):
            ins("t_md_work_calendar_summary", i_work_calendar_summary_id=cid, process_id=10, work_date=d, i_shift_code=sh_,
                i_type="D045001", start_time=st, end_time=et, work_time=wt, rest_time=rt, over_time=0, i_state="RUNNING",
                i_dte_log_i=log, i_start_date_time=d + " 00:00", i_end_date_time=d + " 00:00")

        def wc(wid, d, form, log):
            ins("t_md_work_calendar", i_work_calendar_id=wid, work_date=d, process_id=10, pr_i_factory_code="DJVN1",
                work_form_id=form, work_form_factory_code="DJVN1", i_dte_log_i=log, i_state="RUNNING")

        def day_cal(cid, d):
            # ca ngay that (form 31): 23:00-03:30 / 03:30-07:30 / 07:30-11:00 UTC = 06:00-18:00 VN
            cal(cid, d, "D001004", "23:00", "03:30", 14400, 1800, d + " 01:00:00.10")
            cal(cid + 1, d, "D001004", "03:30", "07:30", 12600, 1800, d + " 01:00:00.12")
            cal(cid + 2, d, "D001004", "07:30", "11:00", 12600, 0, d + " 01:00:00.14")
            wc(cid, d, 31, d + " 01:00:00.50")

        def scan(sid, utc, day):
            ins("t_production_scan", i_scan_id=sid, i_prod_order_id=None, workstation_id=100, final_yn="Y",
                i_state="RUNNING", i_scan_date=day, i_scan_time=utc, scan_type="MANUAL", i_serial_qty=1,
                i_shift="D001001")

        # (c) khung 00:00 D001001: 17:00-03:30 UTC (00:00-10:30 VN, 600) / 03:30-07:30 / 07:30-17:00 (-869)
        cal(64328, "2026-06-03", "D001001", "17:00", "03:30", 36000, 1800, "2026-06-03 01:00:00.10")
        cal(64329, "2026-06-03", "D001001", "03:30", "07:30", 12600, 1800, "2026-06-03 01:00:00.12")
        cal(64330, "2026-06-03", "D001001", "07:30", "17:00", -52140, 0, "2026-06-03 01:00:00.14")
        wc(1, "2026-06-03", 25, "2026-06-03 01:00:00.50")
        # (c2) khung 00:00 D001002 (form 28) -> 18:00-06:00
        cal(64401, "2026-06-04", "D001002", "11:00", "15:30", 14400, 1800, "2026-06-04 02:00:00.10")
        cal(64402, "2026-06-04", "D001002", "15:30", "19:45", 12600, 1800, "2026-06-04 02:00:00.12")
        cal(64403, "2026-06-04", "D001002", "19:45", "23:00", 11700, 0, "2026-06-04 02:00:00.14")
        wc(2, "2026-06-04", 28, "2026-06-04 02:00:00.50")
        # (c3) khung 00:00 nhung chi 2 doan -> khong sua
        cal(64501, "2026-06-05", "D001001", "17:00", "03:30", 36000, 1800, "2026-06-05 01:00:00.10")
        cal(64502, "2026-06-05", "D001001", "03:30", "07:30", 12600, 1800, "2026-06-05 01:00:00.12")
        wc(3, "2026-06-05", 25, "2026-06-05 01:00:00.50")
        # ca dem that (form 32) 11:00-23:00 UTC = 18:00-06:00 VN
        cal(64601, "2026-06-10", "D001005", "11:00", "15:30", 14400, 1800, "2026-06-10 01:00:00.10")
        cal(64602, "2026-06-10", "D001005", "15:30", "19:30", 12600, 1800, "2026-06-10 01:00:00.12")
        cal(64603, "2026-06-10", "D001005", "19:30", "23:00", 12600, 0, "2026-06-10 01:00:00.14")
        wc(4, "2026-06-10", 32, "2026-06-10 01:00:00.50")
        for cid, d in ((64700, "2026-06-12"), (64710, "2026-06-14"), (64720, "2026-06-15")):
            day_cal(cid, d)
        # (d) luot quet (scan_time UTC)
        scan(9001, "2026-06-03 15:00", "2026-06-03")   # 22:00 VN, ngay chi co lich ngay (da dung lai) -> co
        scan(9002, "2026-06-04 21:00", "2026-06-04")   # 04:00 VN 06-05 -> ngay 06-04, lich dem dung lai o c2 -> khong
        scan(9003, "2026-06-10 20:00", "2026-06-10")   # 03:00 VN -> ngay 06-10, co ca dem that -> khong
        scan(9004, "2026-06-12 10:59", "2026-06-12")   # 17:59 VN -> ngay
        scan(9005, "2026-06-12 23:00", "2026-06-13")   # 06:00 VN 06-13 -> ca ngay 06-13 -> khong phai dem cua 06-12
        scan(9006, "2026-06-14 11:00", "2026-06-14")   # 18:00 VN -> dem -> co
        scan(9007, "2026-06-15 22:59", "2026-06-15")   # 05:59 VN 06-16 -> dem cua 06-15 -> co
        scan(9008, "2026-06-20 16:00", "2026-06-20")   # 23:00 VN, ngay khong co lich nao -> chi dem

        def seg(cid):
            return q("SELECT concat_ws('|', coalesce(fix_rule, '-'), excluded::text, coalesce(to_char(fixed_start_at, "
                     "'MM-DD HH24:MI'), '-'), coalesce(to_char(fixed_end_at, 'MM-DD HH24:MI'), '-'), "
                     "coalesce(round(fixed_minutes)::text, '-'), coalesce(round(fixed_rest_minutes)::text, '-'), "
                     "fixed_is_valid::text, round(minutes)) FROM mes_core.%s WHERE src_id = %d" % (CAL, cid))[0]

        def line(d):
            r = q("SELECT string_agg(concat_ws(':', shift, round(minutes), coalesce(round(raw_minutes)::text, '-'), "
                  "segments, invalid_segments, fixed_segments, overlap::text, over_24h::text, night_scan_no_calendar::text), ',' "
                  "ORDER BY shift) FROM mes_core.%s WHERE date = '%s'" % (LM, d))
            return r[0] if r and r[0] else "<khong co dong>"

        def errs():
            return bc.check_db(DJ, "DJVN1")

        blk("(c)")
        bc.build_db(DJ, "DJVN1")
        st = {}
        e, lg = logs_of(lambda: bc.check_db(DJ, "DJVN1", st))
        check("(c) ban that --check sach %s" % e, e == [])
        check("(c) khung 00:00 D001001 -> 06:00-10:30 / 10:30-14:30 / 14:30-18:00 VN %s %s %s"
              % (seg(64328), seg(64329), seg(64330)),
              seg(64328) == "djvn_khung_0000|false|06-03 06:00|06-03 10:30|240|30|true|600"
              and seg(64329) == "djvn_khung_0000|false|06-03 10:30|06-03 14:30|210|30|true|210"
              and seg(64330) == "djvn_khung_0000|false|06-03 14:30|06-03 18:00|210|0|true|-869")
        check("(c) line: 660 (tho 810), doan am thanh hop le %s" % line("2026-06-03"),
              line("2026-06-03") == "D001001:660:810:3:0:3:false:false:true")
        check("(c2) khung 00:00 D001002 -> 18:00-06:00 VN %s %s" % (seg(64401), seg(64403)),
              seg(64401) == "djvn_khung_0000|false|06-04 18:00|06-04 22:30|240|30|true|240"
              and seg(64402) == "djvn_khung_0000|false|06-04 22:30|06-05 02:30|210|30|true|210"
              and seg(64403) == "djvn_khung_0000|false|06-05 02:30|06-05 06:00|210|0|true|195")
        check("(c2) line 660 (tho 645), quet dem co lich dem vua dung lai -> khong co %s" % line("2026-06-04"),
              line("2026-06-04") == "D001002:660:645:3:0:3:false:false:false")
        check("(c3) khung 00:00 chi 2 doan -> khong sua %s / %s" % (seg(64501), line("2026-06-05")),
              seg(64501) == "-|false|06-06 00:00|06-06 10:30|600|30|true|600"
              and line("2026-06-05") == "D001001:810:810:2:0:0:false:false:false")
        blk("(d)")
        check("(d) co lich dem that -> khong co %s" % line("2026-06-10"),
              line("2026-06-10") == "D001005:660:660:3:0:0:false:false:false")
        check("(d) 17:59 VN va 06:00 VN hom sau khong phai dem %s" % line("2026-06-12"),
              line("2026-06-12") == "D001004:660:660:3:0:0:false:false:false")
        check("(d) 18:00 VN / 05:59 VN hom sau la dem, khong lich dem -> co %s %s" % (line("2026-06-14"),
                                                                                     line("2026-06-15")),
              line("2026-06-14") == "D001004:660:660:3:0:0:false:false:true"
              and line("2026-06-15") == "D001004:660:660:3:0:0:false:false:true")
        check("(d) ngay quet dem khong co lich nao -> khong co dong %s" % line("2026-06-20"),
              line("2026-06-20") == "<khong co dong>")
        check("(c)(d) --check dem %s / %s / %s" % (st.get("cal_fix_rules"), st.get("line_min_fixed"),
                                                   st.get("line_min_night")),
              st.get("cal_fix_rules") == {"djvn_khung_0000": (2, 6, 0)}
              and st.get("line_min_fixed") == {"djvn_khung_0000": 2} and st.get("line_min_night") == (3, 1, 3)
              and st.get("cal_fix_diff") == (0, 0) and st.get("line_min_key_diff") == (0, 0)
              and st.get("cal_fix_cross_0600") == (1, 0))
        check("(d) log quet dem khong lich dem %s" % [x for x in lg if "quet dem" in x],
              any("quet dem 18:00-06:00 khong co lich dem: 3 line x ngay co dong (night_scan_no_calendar, 3 dong" in x
                  and "1 line x ngay khong co dong nao" in x for x in lg))

        blk("(t)")
        q("UPDATE mes_core.%s SET night_scan_no_calendar = false WHERE night_scan_no_calendar" % LM)
        e = errs()
        check("(t) sua tay co dem -> SAI %s" % [x[:300] for x in e], any(LMDIFF in x and "3 dong chi co o core" in x
                                                                      for x in e))
        blk("(m)")
        muts = [
            ("m1_bo_luat_c", [("WHEN c3.frame_0000 AND c3.batch_n = 3", "WHEN false AND c3.batch_n = 3")],
             "core_50_calendar.sql", FIXDIFF, "64328:<NULL>:false:2026-06-04 00:00:00"),
            ("m2_d001002_ca_ngay", [("IN ('D001005', 'D001002') THEN time '18:00'", "IN ('D001005') THEN time '18:00'")],
             "core_50_calendar.sql", FIXDIFF, "64401:djvn_khung_0000:false:2026-06-04 06:00:00"),
            ("m3_quet_gio_vn", [("(s.scan_time + interval '7 hours')::time >= time '18:00'",
                                 "s.scan_time::time >= time '18:00'"),
                                ("OR (s.scan_time + interval '7 hours')::time < time '06:00'",
                                 "OR s.scan_time::time < time '06:00'")],
             "core_55_line_minutes.sql", LMDIFF, "1:ARMB:2026-06-03:D001001:10:P1:660.000000"),
            ("m4_ngay_quet", [("(s.scan_time + interval '1 hour')::date", "(s.scan_time + interval '7 hours')::date")],
             "core_55_line_minutes.sql", LMDIFF, "1:ARMB:2026-06-15:D001004:10:P1:660.000000"),
        ]
        for name, pairs, fname, kind, want in muts:
            d = sql_dir(tmp, name, pairs, fname)
            try:
                bc.build_db(DJ, "DJVN1", sql_dir=d)
                e = errs()
            except Exception as ex:  # dung that bai cung la bi chan
                e = ["build loi: %s" % ex]
            check("(m) %s -> --check SAI (%s) %s" % (name, want, [x[:400] for x in e]),
                  any(kind in x and want in x for x in e))
        bc.build_db(DJ, "DJVN1")
        check("(m) dung lai ban that -> sach", errs() == [] and line("2026-06-03") == "D001001:660:810:3:0:3:false:false:true")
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
