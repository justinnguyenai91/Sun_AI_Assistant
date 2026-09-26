# -*- coding: utf-8 -*-
"""B03v4 vong 3 — tester doc lap vong cuoi: ranh gioi / thu tu luat / pham vi cua co ca mo ho (mo_ho_ban_khai).

Ca khang dinh:
  (u1)  hai phia cua K cach DUNG 1,000 s (X .14 | K .64 | B 01.14) -> KHONG mo ho (nguong la "> 1 s"), mot bo.
  (u1b) cach 1,010 s -> ca mo ho, khong sua.
  (u2)  ca mo ho ma bo K (X 1 doan + A 2 doan) khung 00:00 dung 3 doan (luat c khop) -> van mo ho, KHONG dung lai.
  (u2b) nhu u2 o ca D001005 mau form 11 (luat a khop) -> van mo ho.
  (u3)  ca mo ho co bo thu hai (K_B khung that, ghi sau) -> luat b KHONG loai doan nao (excluded = false het).
  (u4)  (ghi nhan thiet ke) X xa 20 s CUNG PHIA voi P (P 0,2 s truoc K, Q 0,3 s sau K): span = 0,5 s -> khong mo ho,
        X/P/Q gop mot bo (cung phia giu het); chong gio -> overlap bat.
  (u5)  cung khung gio o process 11 (khong final) nhung ban khai chi o mot phia -> luat b binh thuong (X loai);
        process 10 cung ngay mo ho — co mo ho chia theo process.
  (u6)  lich moi (start_at co, UTC) qua nua dem 31/12/2025 -> 01/01/2026: X / K / A cach 20 s -> mo ho.
  (t0)  --check sach, dem dung 5 ca mo ho (u1b, u2, u2b, u3, u6; u5 process 11 khong mo ho).
Dot bien (--check phai SAI):
  (n3)  core: mo_ho xet SAU djvn_khung_0000 -> u2 bi dung lai.        (n4) cung dot bien o check.
  (n5)  core: bo loc "khong phai ca mo ho" o keep -> u3 bi loai doan. (n6) check: bo "mh.pid IS NULL" o giu.
  (n7)  core: mo_ho sau khai_lap_bo + bo loc keep -> u3.              (n8) cung o check.
  (n9)  core: nguong "> 1 s" -> ">= 1 s" -> u1 thanh mo ho.           (n10) check: "> 1" -> ">= 1".
  (n11) core_55: fixed_segments dem ca co mo_ho -> --check fact_line_work_minutes SAI.
  (e1)  (thu tuong duong) core chi dat mo_ho ngay sau khai_lap_bo (excluded) trong c4 -> KHONG doi ket qua (keep da loai
        ca mo ho nen excluded = false) — dot bien tuong duong, --check sach la dung. (e2) cung o check.

Chay:  python tests/test_build_core_cal_fix_ghep4c.py   (tu thu muc Backend). Khong goi Groq / MES.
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
    tmp = tempfile.mkdtemp(prefix="sun_test_bccfg4c_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q, ins = E.q, E.ins
        E.seed_base()
        ins("t_md_process", process_id=11, line_id=1, i_code="P2", name="p2", final_yn="N", i_state="RUNNING")
        for sid, form, code, st, et in ((16, 16, "D001001", "06:00", "18:00"), (30, 30, "D001001", "00:00", "00:00")):
            ins("t_md_shift_info", i_shift_info_id=500 + sid, i_code=code, i_state="RUNNING", start_time=st,
                end_time=et, i_work_form_id=form, work_form_factory_code="FAC01")

        def cal(cid, d, st, et, wt, rt, log, pid=10, sa=None, sh_="D001001"):
            ins("t_md_work_calendar_summary", i_work_calendar_summary_id=cid, process_id=pid, work_date=d,
                i_shift_code=sh_, i_type=None, start_time=st, end_time=et, work_time=wt,
                rest_time=rt, over_time=0, i_state="RUNNING", i_dte_log_i=log,
                i_start_date_time=sa, i_end_date_time=sa)

        def wc(wid, d, form, log, pid=10, state="RUNNING"):
            ins("t_md_work_calendar", i_work_calendar_id=wid, work_date=d, process_id=pid, pr_i_factory_code="FAC01",
                work_form_id=form, work_form_factory_code="FAC01", i_dte_log_i=log, i_state=state)

        def b3(base, d, logs, pid=10):
            """Bo 3 doan 06-18 gio VN (660 phut), lich cu (start_at NULL)."""
            cal(base + 1, d, "06:00", "10:30", 14400, 1800, logs[0], pid)
            cal(base + 2, d, "10:30", "14:30", 12600, 1800, logs[1], pid)
            cal(base + 3, d, "14:30", "18:00", 12600, 0, logs[2], pid)

        def t3(d, hms, fr):
            return tuple("%s %s%s" % (d, hms, f) for f in fr)

        # u1: X .10-.14, K .64, B 01.14-.18 -> span 1,000 s
        d = "2024-12-01"
        b3(71000, d, t3(d, "01:00:00", (".10", ".12", ".14")))
        wc(7100, d, 16, d + " 01:00:00.64")
        b3(71100, d, t3(d, "01:00:01", (".14", ".16", ".18")))
        # u1b: B 01.15 -> span 1,010 s
        d = "2024-12-02"
        b3(72000, d, t3(d, "01:00:00", (".10", ".12", ".14")))
        wc(7200, d, 16, d + " 01:00:00.64")
        b3(72100, d, t3(d, "01:00:01", (".15", ".17", ".19")))
        # u2: X 1 doan 00.10, K (form 30 = khung 00:00) 20.14, A 2 doan 20.44 -> bo K dung 3 doan (luat c khop)
        d = "2024-12-03"
        cal(73001, d, "06:00", "10:30", 14400, 1800, d + " 01:00:00.10")
        wc(7300, d, 30, d + " 01:00:20.14")
        cal(73002, d, "10:30", "14:30", 12600, 1800, d + " 01:00:20.44")
        cal(73003, d, "14:30", "18:00", 12600, 0, d + " 01:00:20.46")
        # u2b: ca D001005 mau form 11 (luat a) chia X 1 doan / K / A 2 doan
        cal(73201, d, "14:45", "22:30", 27900, 0, d + " 01:00:00.10", sh_="D001005")
        wc(7301, d, 16, d + " 01:00:20.14")
        cal(73202, d, "18:00", "14:45", 74700, 0, d + " 01:00:20.44", sh_="D001005")
        cal(73203, d, "22:30", "06:00", 27000, 0, d + " 01:00:20.46", sh_="D001005")
        # u3: X 00.10, K_A 20.14, A 20.44, K_B 50.00, B 50.30 (K_B khung that, sau cung)
        d = "2024-12-04"
        b3(74000, d, t3(d, "01:00:00", (".10", ".12", ".14")))
        wc(7400, d, 16, d + " 01:00:20.14")
        b3(74100, d, t3(d, "01:00:20", (".44", ".46", ".48")))
        wc(7401, d, 16, d + " 01:00:50.00")
        b3(74200, d, t3(d, "01:00:50", (".30", ".32", ".34")))
        # u4: X 00.10, P 19.80, K 20.00, Q 20.30
        d = "2024-12-05"
        b3(75000, d, t3(d, "01:00:00", (".10", ".12", ".14")))
        b3(75100, d, t3(d, "01:00:19", (".80", ".82", ".84")))
        wc(7500, d, 16, d + " 01:00:20.04")
        b3(75200, d, t3(d, "01:00:20", (".34", ".36", ".38")))
        # u5: cung ngay u1b, process 11: X 00.10, K ghi 2 phut sau X (X mo coi), A 0,3 s sau K -> hai bo, luat b.
        d = "2024-12-02"
        b3(76000, d, t3(d, "01:00:00", (".10", ".12", ".14")), pid=11)
        wc(7600, d, 16, d + " 01:02:00.00", pid=11)
        b3(76100, d, t3(d, "01:02:00", (".30", ".32", ".34")), pid=11)
        # u6: lich moi UTC (23:00-03:30 / 03:30-07:30 / 07:30-11:00 UTC = 06-18 VN), qua nua dem nam moi
        d = "2025-12-31"
        sa = "2025-12-30 23:00"
        for base, logs in ((77000, ("2025-12-31 23:59:50.10", "2025-12-31 23:59:50.12", "2025-12-31 23:59:50.14")),
                           (77100, ("2026-01-01 00:00:10.44", "2026-01-01 00:00:10.46", "2026-01-01 00:00:10.48"))):
            cal(base + 1, d, "23:00", "03:30", 14400, 1800, logs[0], sa=sa)
            cal(base + 2, d, "03:30", "07:30", 12600, 1800, logs[1], sa=sa)
            cal(base + 3, d, "07:30", "11:00", 12600, 0, logs[2], sa=sa)
        wc(7700, d, 16, "2026-01-01 00:00:10.14")

        def seg(cid):
            r = q("SELECT concat_ws('|', coalesce(fix_rule, '-'), excluded::text) FROM mes_core.%s WHERE src_id = %d"
                  % (CAL, cid))
            return r[0] if r else "<khong co>"

        def segs(bases):
            return [seg(b + i) for b in bases for i in (1, 2, 3)]

        def line(d):
            r = q("SELECT concat_ws(':', round(minutes), coalesce(round(raw_minutes)::text, '-'), segments, "
                  "fixed_segments, overlap::text) FROM mes_core.%s WHERE date = '%s' AND shift = 'D001001'" % (LM, d))
            return r[0] if r else "<khong co dong>"

        MO = "mo_ho_ban_khai|false"
        bc.build_db(db, "FAC01")
        st = {}
        e = bc.check_db(db, "FAC01", st)
        check("(t0) --check sach %s" % [x[:300] for x in e], e == [])
        check("(t0) dem 5 ca mo ho / 27 doan (u1b, u2, u2b, u3, u6) %r, link %r"
              % (st.get("cal_fix_ambig"), st.get("cal_fix_link")),
              st.get("cal_fix_ambig") == (5, 27) and (st.get("cal_fix_link") or (0,) * 4)[3] == 5)
        s = segs((71000, 71100))
        check("(u1) span dung 1,000 s -> mot bo, khong mo ho %s %s" % (s, line("2024-12-01")),
              s == ["-|false"] * 6 and line("2024-12-01") == "1320:1320:6:0:true")
        s = segs((72000, 72100))
        check("(u1b) span 1,010 s -> mo ho %s %s" % (s, line("2024-12-02")),
              s == [MO] * 6 and line("2024-12-02") == "1320:1320:6:0:true")
        s = [seg(i) for i in (73001, 73002, 73003)]
        check("(u2) mo ho thang luat c (khung 00:00, bo K 3 doan) %s %s" % (s, line("2024-12-03")),
              s == [MO] * 3 and line("2024-12-03") == "660:660:3:0:false")
        s = [seg(i) for i in (73201, 73202, 73203)]
        check("(u2b) mo ho thang luat a (mau form 11 D001005) %s" % s, s == [MO] * 3)
        s = segs((74000, 74100, 74200))
        check("(u3) mo ho thang luat b (khong loai doan) %s %s" % (s, line("2024-12-04")),
              s == [MO] * 9 and line("2024-12-04") == "1980:1980:9:0:true")
        s = segs((75000, 75100, 75200))
        check("(u4) ghi nhan: X xa cung phia gop vao bo K, khong mo ho %s %s" % (s, line("2024-12-05")),
              s == ["-|false"] * 9 and line("2024-12-05") == "1980:1980:9:0:true")
        s = segs((76000, 76100))
        check("(u5) process 11 cung ngay u1b: luat b binh thuong %s" % s,
              s == ["khai_lap_bo|true"] * 3 + ["khai_lap_bo|false"] * 3)
        s = segs((77000, 77100))
        check("(u6) lich UTC qua nam moi -> mo ho %s %s" % (s, line("2025-12-31")),
              s == [MO] * 6 and line("2025-12-31") == "1320:1320:6:0:true")

        c4_first = "           CASE WHEN c3.mo_ho THEN 'mo_ho_ban_khai'\n                WHEN c3.excluded"
        c4_first_to = "           CASE WHEN c3.excluded"
        # mo_ho dat NGAY SAU excluded (truoc luat a/c)
        c4_swap = ("           CASE WHEN c3.excluded THEN 'khai_lap_bo'\n                WHEN c3.mo_ho THEN 'mo_ho_ban_khai'\n"
                   "                WHEN c3.excluded")
        keep_f = ("      AND NOT EXISTS (SELECT 1 FROM mh WHERE mh.process_id = f.process_id AND mh.date = f.date "
                  "AND mh.shift = f.shift)\n")
        muts = (
            ("n3", [(c4_first, c4_first_to),
                    ("                     THEN 'djvn_khung_0000'\n",
                     "                     THEN 'djvn_khung_0000'\n                WHEN c3.mo_ho THEN 'mo_ho_ban_khai'\n")],
             "73001:"),
            ("n5", [(keep_f, "")], "74001:"),
            ("n7", [(keep_f, ""), (c4_first, c4_swap)], "74001:"),
            ("n9", [("t.span > interval '1 second'", "t.span >= interval '1 second'")], "71001:"),
        )
        for name, pairs, want in muts:
            dd = sql_dir(tmp, name, pairs)
            bc.build_db(db, "FAC01", sql_dir=dd)
            e = bc.check_db(db, "FAC01")
            hit = [x for x in e if "lech phep tinh lai doc lap luat sua lich" in x]
            check("(%s) dot bien core -> --check SAI tai %s %s" % (name, want, [x[:400] for x in e]),
                  bool(hit) and any(want in x for x in hit))
        # e1: doi thu tu trong c4 thoi (tuong duong)
        dd = sql_dir(tmp, "e1", [(c4_first, c4_swap)])
        bc.build_db(db, "FAC01", sql_dir=dd)
        e = bc.check_db(db, "FAC01")
        check("(e1) doi thu tu c4 thoi la dot bien tuong duong -> --check sach %s" % [x[:300] for x in e], e == [])
        # n11: core_55 dem ca co mo ho vao fixed_segments
        dd = sql_dir(tmp, "n11", [("count(*) FILTER (WHERE g.fix_rule <> 'mo_ho_ban_khai') AS fixed_segments",
                                   "count(g.fix_rule) AS fixed_segments")], fname="core_55_line_minutes.sql")
        bc.build_db(db, "FAC01", sql_dir=dd)
        e = bc.check_db(db, "FAC01")
        check("(n11) core_55 dem mo ho vao fixed_segments -> --check SAI %s" % [x[:300] for x in e],
              any(LM in x for x in e))

        bc.build_db(db, "FAC01")
        orig = bc._cal_fix_sql
        w4_first = "CASE WHEN w3.mo THEN 'mo_ho_ban_khai' WHEN w3.loai"
        cmuts = (
            ("n4", [(w4_first, "CASE WHEN w3.loai"),
                    ("AND w3.sh IN ('D001001', 'D001004', 'D001002', 'D001005') THEN 'djvn_khung_0000' ",
                     "AND w3.sh IN ('D001001', 'D001004', 'D001002', 'D001005') THEN 'djvn_khung_0000' "
                     "WHEN w3.mo THEN 'mo_ho_ban_khai' ")], "73001:"),
            ("n6", [(" AND mh.pid IS NULL), ", "), ")], "74001:"),
            ("n8", [(" AND mh.pid IS NULL), ", "), "),
                    (w4_first, "CASE WHEN w3.loai THEN 'khai_lap_bo' WHEN w3.mo THEN 'mo_ho_ban_khai' WHEN w3.loai")],
             "74001:"),
            ("e2", [(w4_first, "CASE WHEN w3.loai THEN 'khai_lap_bo' WHEN w3.mo THEN 'mo_ho_ban_khai' WHEN w3.loai")],
             None),
            ("n10", [("HAVING max(tk.ms + tk.mt) > 1)", "HAVING max(tk.ms + tk.mt) >= 1)")], "71001:"),
        )
        for name, pairs, want in cmuts:
            s0 = orig("FAC01")
            for a, _ in pairs:
                check("(%s) tim thay %r trong _cal_fix_sql" % (name, a), a in s0)

            def mut(f, pairs=pairs):
                s = orig(f)
                for a, b in pairs:
                    s = s.replace(a, b)
                return s
            try:
                bc._cal_fix_sql = mut
                e = bc.check_db(db, "FAC01")
            finally:
                bc._cal_fix_sql = orig
            if want is None:
                check("(%s) dot bien tuong duong o check -> --check sach %s" % (name, [x[:300] for x in e]), e == [])
                continue
            check("(%s) dot bien check -> --check SAI tai %s %s" % (name, want, [x[:400] for x in e]),
                  any("lech phep tinh lai doc lap luat sua lich" in x and want in x for x in e))
        e = bc.check_db(db, "FAC01")
        check("(z) tra hang -> --check sach lai %s" % [x[:300] for x in e], e == [])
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
