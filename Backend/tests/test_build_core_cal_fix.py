# -*- coding: utf-8 -*-
"""B03v3: luat SUA LICH trong kho (MES that de nguyen) — phan TMS: luat a (tms_d001005_2024), luat b (khai_lap_bo),
bien gio UTC / gio VN, sua tay core, dot bien core_50. Phan DJVN (khung 00:00, quet dem) o test_build_core_cal_fix_djvn.py.

Luat chu san pham 26/09 (docs/kho-du-lieu-MES.md muc 7): ngay san xuat 06:00 -> 06:00 hom sau gio VN; lich TMS tu
2025-02 luu UTC, lich cu (start_at NULL) gio VN; khai lap -> giu bo cua ban khai SAU CUNG co khung that; mau form 11
(14:45-22:30 / 18:00-14:45 / 22:30-06:00) -> 18:00-22:30 / 22:30-02:30 / 02:30-06:00 = 660 phut.

Ca: (s) tinh — hang so, cot, phep doc lap khong dung core/bo loc; (a) mau form 11 gio VN -> sua, raw giu nguyen; (a2)
cung chuoi gio nhung luu UTC -> KHONG sua (bien mui gio), mau luu UTC -> sua; (a3) thieu mot doan -> khong sua;
(b) khai lap 3 lan (ban khai cu + ban khai sau cung + bo mo coi) -> giu bo ban khai sau cung; (b2) ban khai sau cung
khung 00:00 -> giu ban khai truoc co khung that, khong dung lai theo luat c; (b3) hai bo khong ban khai -> khong sua
(khong doan), chi dem; (t) sua tay core (vuot 06:00, chong gio, fix_rule la, bo co loai) -> SAI; (m) dot bien core_50
(bo luat a, bo luat b, giu ban khai dau, bo +7 gio, cua so ban khai sau = 0) -> --check SAI.

Chay:  python tests/test_build_core_cal_fix.py   (tu thu muc Backend). Khong goi Groq / MES.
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

from _fact_base import ENV_KEYS, IMAGE, Clock, Env, docker_ok, logs_of, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
CLOCK = Clock("tinh")
CLOCK.install()
blk = CLOCK.blk
CAL = "fact_work_calendar"
LM = "fact_line_work_minutes"
CORE50 = "core_50_calendar.sql"
FIXDIFF = "lech phep tinh lai doc lap luat sua lich"
LMDIFF = "fact_line_work_minutes lech phep tinh lai doc lap"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    CLOCK.count(1)
    if not cond:
        fails += 1
        print("SAI ", name)


def code_of(fn):
    """Mot hang chuoi cua ham (bo docstring) — de kiem phep doc lap khong dung ten core/bo loc."""
    doc = fn.__doc__
    return [c for c in fn.__code__.co_consts if isinstance(c, str) and c != doc]


# --------------------------------------------------------------------------- (s) tinh, khong can docker
blk("(s)")
check("(s) hang so luat", bc.CAL_FIX_RULES == ("khai_lap_bo", "tms_d001005_2024", "djvn_khung_0000")
      and bc.CAL_BATCH_GAP_SECS == 1 and bc.VN_UTC_HOURS == 7
      and bc.CAL_STD_SLOTS == ((1, 0, 270, 30), (2, 270, 510, 30), (3, 510, 720, 0))
      and sum(b - a - n for _, a, b, n in bc.CAL_STD_SLOTS) == 660)
check("(s) cot moi: NOT NULL / kieu",
      {"excluded", "fixed_is_valid"} <= set(bc.FACT_NOT_NULL[CAL])
      and not {"fixed_minutes", "fixed_start_at", "fix_rule"} & set(bc.FACT_NOT_NULL[CAL])
      and {"fixed_segments", "night_scan_no_calendar"} <= set(bc.FACT_NOT_NULL[LM])
      and "raw_minutes" not in bc.FACT_NOT_NULL[LM]
      and bc.EXPECTED_TYPES[CAL + ".fixed_start_at"] == {"timestamp without time zone"}
      and bc.EXPECTED_TYPES[CAL + ".fixed_minutes"] == {"numeric"}
      and bc.EXPECTED_TYPES[CAL + ".excluded"] == {"boolean"}
      and bc.EXPECTED_TYPES[LM + ".raw_minutes"] == {"numeric"}
      and bc.EXPECTED_TYPES[LM + ".night_scan_no_calendar"] == {"boolean"})
_c50 = open(os.path.join(bc.SQL_DIR, CORE50), encoding="utf-8").read()
check("(s) core_50 ghi du ten luat, khung chuan, nguong bo 1 giay, +7 gio khi co start_at",
      all("'%s'" % r in _c50 for r in bc.CAL_FIX_RULES)
      and "(VALUES (1, 0, 270, 30), (2, 270, 510, 30), (3, 510, 720, 0))" in _c50
      and "<= interval '1 second'" in _c50
      and "CASE WHEN c.i_start_date_time IS NULL THEN interval '0' ELSE interval '7 hours' END AS vs" in _c50)
# Phep doc lap: khong dung bo loc / nguon cua lan dung (sua core_50 hay bo loc thi --check van dung doc lap)
_BAN = {"fact_filter", "_fact_go_live", "go_live_cond", "CAL_FILTER", "FACT_SOURCE", "STATE_LIVE", "FACT_DATE",
        "load_sql", "SQL_DIR", "CAL_TABLE", "SCAN_FILTER"}
for _fn in (bc._cal_fix_sql, bc._line_min_keys_sql):
    _names = set(_fn.__code__.co_names)
    check("(s) %s doc lap %s" % (_fn.__name__, sorted(_names & _BAN)),
          not _names & _BAN and not any("core_5" in c or "cal_filter" in c.lower() or "fact_work_calendar" in c
                                        or "mes_core_new" in c for c in code_of(_fn)))
_fx = bc._cal_fix_sql("FAC01")
check("(s) _cal_fix_sql tu raw, loc DELETED truoc ::date, khong moc o TMS / co moc o DJVN",
      "FROM public.t_md_work_calendar_summary WHERE i_state NOT IN ('DELETED')" in _fx
      and "public.t_md_work_calendar cw" in _fx and "public.t_md_shift_info si" in _fx
      and "x.d >= DATE '2026-06-01'" in bc._cal_fix_sql("DJVN1") and "x.d >=" not in _fx
      and "'14:45-22:30|18:00-14:45|22:30-06:00'" in _fx and "(1, 0, 270, 30), (2, 270, 510, 30)" in _fx)
check("(s) --check so tung doan hai chieu",
      "EXCEPT ALL" in bc._cal_fix_keys_sql("FAC01") and "FROM mes_core.fact_work_calendar" in bc._cal_fix_keys_sql("FAC01"))


def sql_dir(tmp, name, pairs, fname=CORE50):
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
    tmp = tempfile.mkdtemp(prefix="sun_test_bccf_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q, ins = E.q, E.ins
        E.seed_base()
        # Khung ca theo kieu lich (form): nhu raw TMS (form 11 D001005 18-06, 12 D001001 06-14, 16 D001001 06-18,
        # 17 D001002 18-06) + form 30 khung 00:00 chua cau hinh
        for sid, form, code, st, et in ((11, 11, "D001005", "18:00", "06:00"), (12, 12, "D001001", "06:00", "14:00"),
                                        (16, 16, "D001001", "06:00", "18:00"), (17, 17, "D001002", "18:00", "06:00"),
                                        (30, 30, "D001001", "00:00", "00:00")):
            ins("t_md_shift_info", i_shift_info_id=100 + sid, i_code=code, i_state="RUNNING", start_time=st, end_time=et,
                i_work_form_id=form, work_form_factory_code="FAC01")

        def cal(cid, d, sh_, st, et, wt, rt=0, log=None, utc=False, pid=10):
            ins("t_md_work_calendar_summary", i_work_calendar_summary_id=cid, process_id=pid, work_date=d,
                i_shift_code=sh_, i_type="D045001" if utc else None, start_time=st, end_time=et, work_time=wt,
                rest_time=rt, over_time=0, i_state="RUNNING", i_dte_log_i=log,
                i_start_date_time=(d + " 00:00") if utc else None, i_end_date_time=(d + " 00:00") if utc else None)

        def wc(wid, d, form, log, pid=10, state="RUNNING"):
            ins("t_md_work_calendar", i_work_calendar_id=wid, work_date=d, process_id=pid, pr_i_factory_code="FAC01",
                work_form_id=form, work_form_factory_code="FAC01", i_dte_log_i=log, i_state=state)

        # (a) mau form 11, lich cu gio VN (start_at NULL): 1.365 phut -> 660
        cal(33551, "2024-12-16", "D001005", "18:00", "14:45", 28800, 45900, "2024-12-16 02:00:00.10")
        cal(33552, "2024-12-16", "D001005", "14:45", "22:30", 26100, 1800, "2024-12-16 02:00:00.12")
        cal(33553, "2024-12-16", "D001005", "22:30", "06:00", 27000, 0, "2024-12-16 02:00:00.14")
        wc(13668, "2024-12-16", 11, "2024-12-16 02:00:00.50")
        # (a2) cung chuoi gio nhung luu UTC -> gio VN 21:45-05:30 ... khong phai mau -> khong sua (van chong gio)
        cal(34001, "2025-03-10", "D001005", "18:00", "14:45", 28800, 45900, "2025-03-10 02:00:00.10", True)
        cal(34002, "2025-03-10", "D001005", "14:45", "22:30", 26100, 1800, "2025-03-10 02:00:00.12", True)
        cal(34003, "2025-03-10", "D001005", "22:30", "06:00", 27000, 0, "2025-03-10 02:00:00.14", True)
        # ... mau that luu UTC (gio VN tru 7) -> sua
        cal(34011, "2025-03-11", "D001005", "11:00", "07:45", 28800, 45900, "2025-03-11 02:00:00.10", True)
        cal(34012, "2025-03-11", "D001005", "07:45", "15:30", 26100, 1800, "2025-03-11 02:00:00.12", True)
        cal(34013, "2025-03-11", "D001005", "15:30", "23:00", 27000, 0, "2025-03-11 02:00:00.14", True)
        # (a3) thieu doan 18:00-14:45 -> khong phai mau
        cal(34021, "2024-12-17", "D001005", "14:45", "22:30", 26100, 1800, "2024-12-17 02:00:00.12")
        cal(34022, "2024-12-17", "D001005", "22:30", "06:00", 27000, 0, "2024-12-17 02:00:00.14")
        # (b) khai lap 3 lan, luu UTC (23:00 UTC = 06:00 VN): ban khai form 12 -> form 16 (sau cung, khung that)
        # -> bo mo coi (ban khai ghi sau no la form 17 cua ca D001002: khong co khung cho D001001)
        cal(71177, "2026-06-27", "D001001", "23:00", "03:45", 15300, 1800, "2026-06-27 05:59:33.08", True)
        cal(71178, "2026-06-27", "D001001", "03:45", "07:00", 11700, 0, "2026-06-27 05:59:33.16", True)
        wc(26899, "2026-06-27", 12, "2026-06-27 05:59:33.29")
        cal(71186, "2026-06-27", "D001001", "23:00", "03:30", 14400, 1800, "2026-06-27 06:33:36.07", True)
        cal(71187, "2026-06-27", "D001001", "03:30", "07:30", 12600, 1800, "2026-06-27 06:33:36.09", True)
        cal(71188, "2026-06-27", "D001001", "07:30", "11:00", 12600, 0, "2026-06-27 06:33:36.11", True)
        wc(26903, "2026-06-27", 16, "2026-06-27 06:33:36.21")
        cal(71190, "2026-06-27", "D001001", "23:00", "03:45", 15300, 1800, "2026-06-27 06:40:00.10", True)
        cal(71191, "2026-06-27", "D001001", "03:45", "07:30", 11700, 0, "2026-06-27 06:40:00.12", True)
        wc(26910, "2026-06-27", 17, "2026-06-27 06:41:30.00")
        # (b2) ban khai sau cung form 30 (khung 00:00) -> giu form 16 truoc do; bo form 30 bi loai, KHONG dung lai
        cal(72001, "2026-07-01", "D001001", "23:00", "03:30", 14400, 1800, "2026-07-01 03:58:31.40", True)
        cal(72002, "2026-07-01", "D001001", "03:30", "07:30", 12600, 1800, "2026-07-01 03:58:31.45", True)
        cal(72003, "2026-07-01", "D001001", "07:30", "11:00", 12600, 0, "2026-07-01 03:58:31.49", True)
        wc(26001, "2026-07-01", 16, "2026-07-01 03:58:31.53")
        cal(72011, "2026-07-01", "D001001", "17:00", "03:45", 36900, 1800, "2026-07-01 04:01:33.47", True)
        cal(72012, "2026-07-01", "D001001", "03:45", "07:30", 11700, 1800, "2026-07-01 04:01:33.51", True)
        cal(72013, "2026-07-01", "D001001", "07:30", "17:00", -52140, 0, "2026-07-01 04:01:33.54", True)
        wc(26003, "2026-07-01", 30, "2026-07-01 04:01:33.82")
        # (b3) hai bo, khong ban khai nao -> khong sua, van chong gio
        cal(73001, "2026-08-01", "D001001", "23:00", "03:30", 14400, 0, "2026-08-01 01:00:00.10", True)
        cal(73002, "2026-08-01", "D001001", "23:00", "03:45", 15300, 0, "2026-08-01 02:00:00.10", True)

        def seg(cid):
            return q("SELECT concat_ws('|', coalesce(fix_rule, '-'), excluded::text, coalesce(to_char(fixed_start_at, "
                     "'MM-DD HH24:MI'), '-'), coalesce(to_char(fixed_end_at, 'MM-DD HH24:MI'), '-'), "
                     "coalesce(round(fixed_minutes)::text, '-'), coalesce(round(fixed_rest_minutes)::text, '-'), "
                     "fixed_is_valid::text, round(minutes)) FROM mes_core.%s WHERE src_id = %d" % (CAL, cid))[0]

        def line(d, sh_):
            r = q("SELECT concat_ws(':', round(minutes), coalesce(round(raw_minutes)::text, '-'), segments, "
                  "invalid_segments, fixed_segments, overlap::text, over_24h::text, night_scan_no_calendar::text) "
                  "FROM mes_core.%s WHERE date = '%s' AND shift = '%s'" % (LM, d, sh_))
            return r[0] if r else "<khong co dong>"

        def errs():
            return bc.check_db(db, "FAC01")

        blk("(a)")
        bc.build_db(db, "FAC01")
        st = {}
        e, lg = logs_of(lambda: bc.check_db(db, "FAC01", st))
        check("(a) ban that --check sach %s" % e, e == [])
        check("(a) doan 14:45-22:30 -> o 1 18:00-22:30 %s" % seg(33552),
              seg(33552) == "tms_d001005_2024|false|12-16 18:00|12-16 22:30|240|30|true|435")
        check("(a) doan 22:30-06:00 -> o 2 22:30-02:30 %s" % seg(33553),
              seg(33553) == "tms_d001005_2024|false|12-16 22:30|12-17 02:30|210|30|true|450")
        check("(a) doan 18:00-14:45 -> o 3 02:30-06:00, so goc giu 480 %s" % seg(33551),
              seg(33551) == "tms_d001005_2024|false|12-17 02:30|12-17 06:00|210|0|true|480")
        check("(a) line: 660 phut, tho 1365, 3 doan da sua, het chong %s" % line("2024-12-16", "D001005"),
              line("2024-12-16", "D001005") == "660:1365:3:0:3:false:false:false")
        check("(a) raw MES khong doi (kho chi doc)",
              q("SELECT string_agg(start_time || '-' || end_time || '-' || work_time, ',' ORDER BY "
                "i_work_calendar_summary_id) FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id "
                "BETWEEN 33551 AND 33553") == ["18:00:00-14:45:00-28800,14:45:00-22:30:00-26100,22:30:00-06:00:00-27000"])
        blk("(a2)")
        check("(a2) cung chuoi gio luu UTC -> khong sua, van chong %s / %s" % (seg(34002), line("2025-03-10", "D001005")),
              seg(34002) == "-|false|03-10 21:45|03-11 05:30|435|30|true|435"
              and line("2025-03-10", "D001005") == "1365:1365:3:0:0:true:false:false")
        check("(a2) mau that luu UTC -> sua (gio VN) %s / %s" % (seg(34012), line("2025-03-11", "D001005")),
              seg(34012) == "tms_d001005_2024|false|03-11 18:00|03-11 22:30|240|30|true|435"
              and line("2025-03-11", "D001005") == "660:1365:3:0:3:false:false:false")
        check("(a3) thieu mot doan -> khong sua %s" % line("2024-12-17", "D001005"),
              line("2024-12-17", "D001005") == "885:885:2:0:0:false:false:false" and seg(34021).startswith("-|false|"))
        blk("(b)")
        check("(b) khai lap 3 lan: bo ban khai cu bi loai %s %s" % (seg(71177), seg(71178)),
              seg(71177) == "khai_lap_bo|true|-|-|-|-|false|255" and seg(71178) == "khai_lap_bo|true|-|-|-|-|false|195")
        check("(b) bo mo coi bi loai %s" % seg(71190), seg(71190) == "khai_lap_bo|true|-|-|-|-|false|255"
              and seg(71191) == "khai_lap_bo|true|-|-|-|-|false|195")
        check("(b) giu bo ban khai sau cung, gio VN 06:00 %s" % seg(71186),
              seg(71186) == "khai_lap_bo|false|06-27 06:00|06-27 10:30|240|30|true|240"
              and seg(71188) == "khai_lap_bo|false|06-27 14:30|06-27 18:00|210|0|true|210")
        check("(b) line: 660 phut (tho 1560), 7 doan co fix_rule, het chong %s" % line("2026-06-27", "D001001"),
              line("2026-06-27", "D001001") == "660:1560:3:0:7:false:false:false")
        check("(b2) ban khai sau cung khung 00:00 -> giu form 16, bo form 30 bi loai (khong dung lai) %s / %s"
              % (seg(72011), line("2026-07-01", "D001001")),
              seg(72011) == "khai_lap_bo|true|-|-|-|-|false|615" and seg(72013) == "khai_lap_bo|true|-|-|-|-|false|-869"
              and seg(72001) == "khai_lap_bo|false|07-01 06:00|07-01 10:30|240|30|true|240"
              and line("2026-07-01", "D001001") == "660:1470:3:0:6:false:false:false")
        check("(b3) khong ban khai nao -> khong sua (khong doan), van chong %s" % line("2026-08-01", "D001001"),
              line("2026-08-01", "D001001") == "495:495:2:0:0:true:false:false" and seg(73001).startswith("-|false|"))
        fx = st.get("cal_fix_rules")
        check("(a)(b) --check dem ca theo luat %s / %s" % (fx, st.get("line_min_fixed")),
              fx == {"khai_lap_bo": (2, 13, 7), "tms_d001005_2024": (2, 6, 0)}
              and st.get("line_min_fixed") == {"khai_lap_bo": 2, "tms_d001005_2024": 2}
              and st.get("cal_fix_diff") == (0, 0) and st.get("line_min_key_diff") == (0, 0)
              and st.get("cal_fix_cross_0600") == (1, 0) and st.get("cal_fix_overlap") == (2, 0))
        check("(a)(b) log so ca theo luat %s" % [x for x in lg if "luat sua lich" in x],
              any("luat sua lich (B03v3)" in x and "khai_lap_bo 2 ca / 13 doan (loai 7)" in x
                  and "tms_d001005_2024 2 ca / 6 doan (loai 0)" in x for x in lg))
        check("(a)(b) log phut tho -> da sua o process cuoi %s" % [x for x in lg if "ca da sua" in x],
              any("khai_lap_bo 2, tms_d001005_2024 2 — 4 ca, phut tho 5760.0 -> da sua 2640.0, con chong gio 0" in x
                  for x in lg))
        good = q("SELECT md5(string_agg(concat_ws(':', src_id, fix_rule, excluded, fixed_start_at, fixed_end_at, "
                 "fixed_minutes, fixed_is_valid), ',' ORDER BY src_id)) FROM mes_core.%s" % CAL)

        # (t) sua tay core -> SAI
        blk("(t)")
        q("UPDATE mes_core.%s SET fixed_end_at = fixed_end_at + interval '1 hour' WHERE src_id = 33551" % CAL)
        e = errs()
        check("(t1) doan da sua vuot 06:00 hom sau -> SAI %s" % e,
              any("1 ca da sua con doan vuot 06:00 hom sau" in x for x in e) and any(FIXDIFF in x for x in e))
        bc.build_db(db, "FAC01")
        q("UPDATE mes_core.%s SET fixed_start_at = fixed_start_at - interval '30 minutes' WHERE src_id = 33553" % CAL)
        e = errs()
        check("(t2) chong gio trong ca da sua -> SAI %s" % e,
              any("1 ca da sua con doan chong gio" in x for x in e) and any(FIXDIFF in x for x in e))
        bc.build_db(db, "FAC01")
        q("UPDATE mes_core.%s SET fix_rule = 'tu_sua' WHERE src_id = 33552" % CAL)
        e = errs()
        check("(t3) fix_rule la -> SAI %s" % e, any("co fix_rule la: tu_sua" in x for x in e))
        bc.build_db(db, "FAC01")
        q("UPDATE mes_core.%s SET excluded = false, fixed_is_valid = true, fixed_minutes = minutes WHERE src_id = 71177"
          % CAL)
        e = errs()
        check("(t4) bo co loai o doan khai lap cu -> SAI %s" % e,
              any(FIXDIFF in x and "1 dong chi co o core (71177:khai_lap_bo:false:" in x for x in e))
        bc.build_db(db, "FAC01")
        q("UPDATE mes_core.%s SET minutes = raw_minutes WHERE fixed_segments > 0" % LM)
        e = errs()
        check("(t5) mau so line lay lai so tho -> SAI %s" % [x[:300] for x in e],
              any(LMDIFF in x and "4 dong chi co o core" in x for x in e))

        # (m) dot bien core_50 -> --check SAI (phep doc lap khong dung core_50)
        blk("(m)")
        muts = [
            ("m1_bo_luat_a", [("WHEN pa.process_id IS NOT NULL THEN 'tms_d001005_2024'",
                               "WHEN false THEN 'tms_d001005_2024'")], "33552:<NULL>:false:2024-12-16 14:45:00"),
            ("m2_bo_luat_b", [("WHERE f.frame_real AND f.n_batches > 1", "WHERE false AND f.n_batches > 1")],
             "71177:<NULL>:false:"),
            ("m3_giu_ban_khai_dau", [("f.wt DESC, f.batch DESC", "f.wt ASC, f.batch DESC")], "71177:khai_lap_bo:false:"),
            ("m4_bo_7_gio", [("ELSE interval '7 hours' END AS vs", "ELSE interval '0' END AS vs")],
             "34001:<NULL>:false:2025-03-10 18:00:00"),
            # cua so ban khai ghi SAU doan cuoi = 0 -> moi bo (b) thanh mo coi, khong con bo nao co khung that
            ("m5_cua_so_sau_0", [("p.t1 + interval '60 seconds'", "p.t1 + interval '0 seconds'")],
             "71177:<NULL>:false:"),
        ]
        for name, pairs, want in muts:
            d = sql_dir(tmp, name, pairs)
            try:
                bc.build_db(db, "FAC01", sql_dir=d)
                e = errs()
            except Exception as ex:  # dung that bai cung la bi chan
                e = ["build loi: %s" % ex]
            check("(m) %s -> --check SAI, doan sai hien ra (%s) %s" % (name, want, [x[:400] for x in e]),
                  any(FIXDIFF in x and want in x for x in e))
        bc.build_db(db, "FAC01")
        check("(m) dung lai ban that -> sach, giong lan dau", errs() == [] and q(
            "SELECT md5(string_agg(concat_ws(':', src_id, fix_rule, excluded, fixed_start_at, fixed_end_at, "
            "fixed_minutes, fixed_is_valid), ',' ORDER BY src_id)) FROM mes_core.%s" % CAL) == good)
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
