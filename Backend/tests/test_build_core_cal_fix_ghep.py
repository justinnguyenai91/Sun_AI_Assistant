# -*- coding: utf-8 -*-
"""B03v3 vong 2 — tester doc lap: luat GHEP phan doan <-> ban khai (cua so truoc 1 giay / sau 60 giay, uu tien form co
ma ca, roi gan nhat, roi ban khai con song, roi id nho; ban khai xen giua tach phan; phan mo coi).

Ca: (g1a) ban khai TRUOC doan dau dung 1,000 s -> ghep; (g1b) 1,001 s -> mo coi; (g2a) SAU doan cuoi dung 60,000 s
-> ghep; (g2b) 60,001 s -> mo coi; (g3a) hai ban khai cung co ma ca cach deu (truoc 0,5 s / sau 0,5 s) -> id nho, mo
ho dem >= 1; (g3b) cach deu, id nho DA XOA / id lon con song -> ban con song (vong 3); (g4) ban khai xen giua bo (0,05 s) -> hai phan cung mot ban khai = MOT bo, khong sua; (g5a) mot bo mo coi
duy nhat -> phut giu nguyen; (g5b) hai bo mo coi (khong khung) -> khong sua, chong gio; (g5c) mo coi SAU + bo co khung
-> mo coi bi loai; (g7) ban khai gan (form khong co ma ca) vs xa (form co ma ca) -> chon xa; (g8) ban khai khac
work_date (01/01) sat hon ban khai dung work_date (31/12, log qua nua dem) -> chi ban khai dung work_date.
Dot bien core_50 (--check phai SAI): (m1) cua so sau 60 -> 59 s; (m2) cua so truoc 1 -> 0,5 s; (m3) bo uu tien form
co ma ca; (m4) bo tach phan theo ban khai xen giua (ca g9: A, K1, B, K2 trong < 1 s); (m6) bo uu tien ban
khai con song. Dot bien phia --check (m5): CAL_LINK_AFTER_SECS = 59 chi o check.
(n) SET enable_nestloop = off cua phien kiem khong lot sang phien khac.

Chay:  python tests/test_build_core_cal_fix_ghep.py   (tu thu muc Backend). Khong goi Groq / MES.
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

from _fact_base import ENV_KEYS, IMAGE, Env, docker_ok, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
CAL = "fact_work_calendar"
LM = "fact_line_work_minutes"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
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
    tmp = tempfile.mkdtemp(prefix="sun_test_bccfg_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q, ins = E.q, E.ins
        E.seed_base()
        for sid, form, code, st, et in ((12, 12, "D001001", "06:00", "14:00"), (16, 16, "D001001", "06:00", "18:00"),
                                        (17, 17, "D001002", "18:00", "06:00")):
            ins("t_md_shift_info", i_shift_info_id=200 + sid, i_code=code, i_state="RUNNING", start_time=st,
                end_time=et, i_work_form_id=form, work_form_factory_code="FAC01")

        def cal(cid, d, st, et, wt, rt, log):
            ins("t_md_work_calendar_summary", i_work_calendar_summary_id=cid, process_id=10, work_date=d,
                i_shift_code="D001001", i_type=None, start_time=st, end_time=et, work_time=wt,
                rest_time=rt, over_time=0, i_state="RUNNING", i_dte_log_i=log,
                i_start_date_time=None, i_end_date_time=None)

        def wc(wid, d, form, log, state="RUNNING"):
            ins("t_md_work_calendar", i_work_calendar_id=wid, work_date=d, process_id=10, pr_i_factory_code="FAC01",
                work_form_id=form, work_form_factory_code="FAC01", i_dte_log_i=log, i_state=state)

        def b3(base, d, t):
            """Bo 3 doan 06-18 (form 16), log t + .10/.12/.14 giay (t la 'HH:MM:SS')."""
            cal(base + 1, d, "06:00", "10:30", 14400, 1800, "%s %s.10" % (d, t))
            cal(base + 2, d, "10:30", "14:30", 12600, 1800, "%s %s.12" % (d, t))
            cal(base + 3, d, "14:30", "18:00", 12600, 0, "%s %s.14" % (d, t))

        def a2(base, d, l1, l2):
            """Bo 2 doan 06-14 (form 12) voi log day du."""
            cal(base + 1, d, "06:00", "10:30", 14400, 1800, l1)
            cal(base + 2, d, "10:30", "14:00", 12600, 0, l2)

        # g1a / g1b: B (form 16, 01:00) roi A (form 12, 03:00): ban khai A TRUOC doan dau 1,000 s / 1,001 s
        d = "2024-11-01"
        wc(6100, d, 16, d + " 01:00:00.00")
        b3(61000, d, "01:00:00")
        wc(6101, d, 12, d + " 03:00:00.000")
        a2(61100, d, d + " 03:00:01.000", d + " 03:00:01.020")
        d = "2024-11-02"
        wc(6200, d, 16, d + " 01:00:00.00")
        b3(62000, d, "01:00:00")
        wc(6201, d, 12, d + " 03:00:00.000")
        a2(62100, d, d + " 03:00:01.001", d + " 03:00:01.020")
        # g2a / g2b: ban khai A SAU doan cuoi 60,000 s / 60,001 s
        d = "2024-11-03"
        wc(6300, d, 16, d + " 01:00:00.00")
        b3(63000, d, "01:00:00")
        a2(63100, d, d + " 03:00:00.000", d + " 03:00:00.020")
        wc(6301, d, 12, d + " 03:01:00.020")
        d = "2024-11-04"
        wc(6400, d, 16, d + " 01:00:00.00")
        b3(64000, d, "01:00:00")
        a2(64100, d, d + " 03:00:00.000", d + " 03:00:00.020")
        wc(6401, d, 12, d + " 03:01:00.021")
        # g3a: A co hai ban khai co ma ca cach deu 0,5 s: id nho (6501, song) truoc, id lon (6502, DA XOA) sau
        d = "2024-11-05"
        wc(6500, d, 16, d + " 01:00:00.00")
        b3(65000, d, "01:00:00")
        wc(6501, d, 12, d + " 03:00:00.000")
        a2(65100, d, d + " 03:00:00.500", d + " 03:00:00.520")
        wc(6502, d, 12, d + " 03:00:01.020", "DELETED")
        # g3b (vong 3): nguoc g3a — id nho (6601) DA XOA truoc 0,5 s, id lon (6602) con song sau 0,5 s -> ban con song;
        # neu lay id nho, bo A khong co khung that -> giu B (lo loi)
        d = "2024-11-06"
        wc(6600, d, 16, d + " 01:00:00.00")
        b3(66000, d, "01:00:00")
        wc(6601, d, 12, d + " 03:00:00.000", "DELETED")
        a2(66100, d, d + " 03:00:00.500", d + " 03:00:00.520")
        wc(6602, d, 12, d + " 03:00:01.020")
        # g4: ban khai xen giua bo (s1, s2, K, s3) -> hai phan, ca hai ghep K -> mot bo
        d = "2024-11-07"
        cal(67001, d, "06:00", "10:30", 14400, 1800, d + " 01:00:00.00")
        cal(67002, d, "10:30", "14:30", 12600, 1800, d + " 01:00:00.30")
        wc(6700, d, 16, d + " 01:00:00.35")
        cal(67003, d, "14:30", "18:00", 12600, 0, d + " 01:00:00.40")
        # g5a: mot bo mo coi duy nhat
        b3(68000, "2024-11-08", "01:00:00")
        # g5b: hai bo mo coi cach 5 s
        b3(69000, "2024-11-09", "01:00:00")
        b3(69100, "2024-11-09", "01:00:05")
        # g5c: bo co khung (01:00) + bo mo coi SAU (03:00)
        d = "2024-11-10"
        wc(7000, d, 16, d + " 01:00:00.00")
        b3(70000, d, "01:00:00")
        b3(70100, d, "03:00:00")
        # g7: B form 12 (01:00); A 3 doan (03:00): ban khai gan 0,1 s form 17 (khong co D001001), xa 5 s form 16
        d = "2024-11-11"
        wc(7100, d, 12, d + " 01:00:00.00")
        a2(71000, d, d + " 01:00:00.10", d + " 01:00:00.12")
        b3(71100, d, "03:00:00")
        wc(7101, d, 17, d + " 03:00:00.24")
        wc(7102, d, 16, d + " 03:00:05.14")
        # g8: work_date 31/12: B form 12 (01:00); A form 16 (23:59:59); ban khai work_date 01/01 sat (0,03 s, form 16
        # DA XOA) va ban khai dung work_date 31/12 log 00:00:10 hom sau (form 16)
        d = "2024-12-31"
        wc(7200, d, 12, d + " 01:00:00.00")
        a2(72000, d, d + " 01:00:00.10", d + " 01:00:00.12")
        cal(72101, d, "06:00", "10:30", 14400, 1800, d + " 23:59:59.90")
        cal(72102, d, "10:30", "14:30", 12600, 1800, d + " 23:59:59.91")
        cal(72103, d, "14:30", "18:00", 12600, 0, d + " 23:59:59.92")
        wc(7201, "2025-01-01", 16, "2024-12-31 23:59:59.95", "DELETED")
        wc(7202, d, 16, "2025-01-01 00:00:10.00")

        # g9: hai lan khai cach < 1 s (A, K1, B, K2) -> tach nho ban khai xen giua, giu B (dot bien m4 phai lo)
        d = "2024-11-12"
        a2(73000, d, d + " 01:00:00.00", d + " 01:00:00.05")
        wc(7300, d, 12, d + " 01:00:00.20")
        cal(73101, d, "06:00", "10:30", 14400, 1800, d + " 01:00:00.50")
        cal(73102, d, "10:30", "14:30", 12600, 1800, d + " 01:00:00.55")
        cal(73103, d, "14:30", "18:00", 12600, 0, d + " 01:00:00.60")
        wc(7301, d, 16, d + " 01:00:00.80")

        def seg(cid):
            r = q("SELECT concat_ws('|', coalesce(fix_rule, '-'), excluded::text) FROM mes_core.%s WHERE src_id = %d"
                  % (CAL, cid))
            return r[0] if r else "<khong co>"

        def line(d, sh_="D001001"):
            r = q("SELECT concat_ws(':', round(minutes), coalesce(round(raw_minutes)::text, '-'), segments, "
                  "fixed_segments, overlap::text) FROM mes_core.%s WHERE date = '%s' AND shift = '%s'" % (LM, d, sh_))
            return r[0] if r else "<khong co dong>"

        def keeps_a(b_first, a_first, d):
            return (seg(b_first) == "khai_lap_bo|true" and seg(a_first) == "khai_lap_bo|false"
                    and line(d).startswith("450:"))

        def keeps_b(b_first, a_first, d):
            return (seg(b_first) == "khai_lap_bo|false" and seg(a_first) == "khai_lap_bo|true"
                    and line(d).startswith("660:"))

        bc.build_db(db, "FAC01")
        st = {}
        e = bc.check_db(db, "FAC01", st)
        check("(0) --check sach %s" % [x[:300] for x in e], e == [])
        link = st.get("cal_fix_link")
        check("(0) cal_fix_link co trong stats va dem mo ho >= 1 (g3a) %r" % (link,), link is not None and link[2] >= 1)

        check("(g1a) ban khai truoc 1,000 s -> ghep, giu A %s %s" % ([seg(61001), seg(61101)], line("2024-11-01")),
              keeps_a(61001, 61101, "2024-11-01"))
        check("(g1b) ban khai truoc 1,001 s -> mo coi, giu B %s %s" % ([seg(62001), seg(62101)], line("2024-11-02")),
              keeps_b(62001, 62101, "2024-11-02"))
        check("(g2a) ban khai sau 60,000 s -> ghep, giu A %s %s" % ([seg(63001), seg(63101)], line("2024-11-03")),
              keeps_a(63001, 63101, "2024-11-03"))
        check("(g2b) ban khai sau 60,001 s -> mo coi, giu B %s %s" % ([seg(64001), seg(64101)], line("2024-11-04")),
              keeps_b(64001, 64101, "2024-11-04"))
        check("(g3a) cach deu -> id nho (song) -> giu A %s %s" % ([seg(65001), seg(65101)], line("2024-11-05")),
              keeps_a(65001, 65101, "2024-11-05"))
        check("(g3b) cach deu, id nho da xoa -> ban con song -> giu A %s %s"
              % ([seg(66001), seg(66101)], line("2024-11-06")), keeps_a(66001, 66101, "2024-11-06"))
        check("(g4) ban khai xen giua -> mot bo, khong sua %s %s" % ([seg(i) for i in (67001, 67003)],
                                                                    line("2024-11-07")),
              seg(67001) == "-|false" and seg(67003) == "-|false" and line("2024-11-07") == "660:660:3:0:false")
        check("(g5a) mot bo mo coi -> giu nguyen phut %s" % line("2024-11-08"),
              seg(68001) == "-|false" and line("2024-11-08") == "660:660:3:0:false")
        check("(g5b) hai bo mo coi -> khong sua (khong co khung that), chong gio %s %s"
              % ([seg(69001), seg(69101)], line("2024-11-09")),
              seg(69001) == "-|false" and seg(69101) == "-|false" and line("2024-11-09").endswith(":6:0:true"))
        check("(g5c) mo coi SAU bo co khung -> mo coi bi loai %s %s" % ([seg(70001), seg(70101)], line("2024-11-10")),
              seg(70001) == "khai_lap_bo|false" and seg(70101) == "khai_lap_bo|true"
              and line("2024-11-10").startswith("660:"))
        check("(g7) uu tien form co ma ca hon ban khai gan -> giu A (form 16) %s %s"
              % ([seg(71001), seg(71101)], line("2024-11-11")),
              seg(71001) == "khai_lap_bo|true" and seg(71101) == "khai_lap_bo|false"
              and line("2024-11-11").startswith("660:"))
        check("(g8) ban khai khac work_date bi bo qua, ban khai log qua nua dem dung work_date duoc ghep %s %s"
              % ([seg(72001), seg(72101)], line("2024-12-31")),
              seg(72001) == "khai_lap_bo|true" and seg(72101) == "khai_lap_bo|false"
              and line("2024-12-31").startswith("660:"))

        check("(g9) hai lan khai cach < 1 s -> tach, giu B %s %s" % ([seg(73001), seg(73101)], line("2024-11-12")),
              seg(73001) == "khai_lap_bo|true"
              and seg(73101) == "khai_lap_bo|false" and line("2024-11-12").startswith("660:"))

        # (n) SET enable_nestloop = off chi trong phien kiem
        check("(n) phien moi sau --check: enable_nestloop van on",
              lr.psql("SHOW enable_nestloop", db) == ["on"])

        muts = (
            ("m1", [("p.t1 + interval '60 seconds'", "p.t1 + interval '59 seconds'")], "63101:"),
            ("m2", [("p.t0 - interval '1 second'", "p.t0 - interval '0.5 second'")], "61101:"),
            ("m3", [("             EXISTS (SELECT 1 FROM public.t_md_shift_info x\n"
                     "                     WHERE x.i_work_form_id = w.work_form_id AND x.work_form_factory_code = "
                     "w.work_form_factory_code\n"
                     "                       AND x.i_code = p.shift AND x.i_state <> 'DELETED') DESC,\n", "")],
             "71101:"),
            ("m4", [(" AND rc.n_rec = lag(rc.n_rec) OVER w", "")], "73001:"),
            ("m6", [("             w.i_state IS DISTINCT FROM 'DELETED' DESC, w.i_work_calendar_id",
                     "             w.i_work_calendar_id")], "66101:"),
        )
        for name, pairs, want in muts:
            dd = sql_dir(tmp, name, pairs)
            bc.build_db(db, "FAC01", sql_dir=dd)
            e = bc.check_db(db, "FAC01")
            hit = [x for x in e if "lech phep tinh lai doc lap luat sua lich" in x]
            check("(%s) dot bien core -> --check SAI%s %s" % (name, "" if want is None else " tai " + want,
                                                             [x[:400] for x in e]),
                  bool(hit) and (want is None or any(want in x for x in hit)))
        bc.build_db(db, "FAC01")
        old = bc.CAL_LINK_AFTER_SECS
        try:
            bc.CAL_LINK_AFTER_SECS = 59
            e = bc.check_db(db, "FAC01")
        finally:
            bc.CAL_LINK_AFTER_SECS = old
        check("(m5) CAL_LINK_AFTER_SECS doi chi o check -> --check SAI %s" % [x[:300] for x in e],
              any("lech phep tinh lai doc lap luat sua lich" in x for x in e))
        e = bc.check_db(db, "FAC01")
        check("(m5) tra hang -> --check sach lai %s" % [x[:300] for x in e], e == [])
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
