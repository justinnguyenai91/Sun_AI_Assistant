# -*- coding: utf-8 -*-
"""B03v4 vong 2 — tester doc lap (vong 3: sua ky vong theo luat moi). Vong 2 thu luat "phia truoc nhuong + chon lai
mot luot": sai im lang o t1a/t1b (lan khai that bi day sang ban khai rac, giu bo mo coi) va gop sai o t3 — khong luat nao
chi dua tren gio ghi dung ca h5 lan t1a. Vong 3 (dieu phoi quyet): ban khai bi hai lan khai cach > 1 giay cung nhan ->
ca MO HO, KHONG sua (fix_rule = mo_ho_ban_khai, excluded = false, phut = so goc, chong gio thi overlap = true).

Ca khang dinh (moi ca deu mo ho — hai phia cua K cach nhau > 20 s):
  (t1a) MES cu: lan khai A ghi 0,3 s SAU ban khai K, bo mo coi X 20 s truoc K; ban khai rac K2 DA XOA 4,52 s sau A.
  (t1b) nhu t1a, K2 con song nhung form khong co ca D001001.
  (t1c) nhu t1a, K2 con song form 16 (khung that).
  (t1e) X mo coi 20 s truoc K_A, A 0,3 s sau K_A, roi lan khai B 0,3 s sau K_B (30 s sau A).
  (t3)  hai tranh chap trong mot ca (X1/K1/A1, X2/K2/A2) + K3 chua ai chon — khong duoc gop hai lan khai bat ky.
  (t0)  --check sach (ca mo ho khong phai "ca da sua" nen chong gio cua no chi dem), dem dung 5 ca mo ho.
Dot bien (--check phai SAI): (n1) core bo co mo ho (sua luon) — t1a; (n2) cung dot bien do o check.

Chay:  python tests/test_build_core_cal_fix_ghep4b.py   (tu thu muc Backend). Khong goi Groq / MES.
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
    tmp = tempfile.mkdtemp(prefix="sun_test_bccfg4b_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q, ins = E.q, E.ins
        E.seed_base()
        for sid, form, code, st, et in ((16, 16, "D001001", "06:00", "18:00"), (20, 20, "D001002", "18:00", "06:00")):
            ins("t_md_shift_info", i_shift_info_id=400 + sid, i_code=code, i_state="RUNNING", start_time=st,
                end_time=et, i_work_form_id=form, work_form_factory_code="FAC01")

        def cal(cid, d, st, et, wt, rt, log, shift="D001001"):
            ins("t_md_work_calendar_summary", i_work_calendar_summary_id=cid, process_id=10, work_date=d,
                i_shift_code=shift, i_type=None, start_time=st, end_time=et, work_time=wt,
                rest_time=rt, over_time=0, i_state="RUNNING", i_dte_log_i=log,
                i_start_date_time=None, i_end_date_time=None)

        def wc(wid, d, form, log, state="RUNNING"):
            ins("t_md_work_calendar", i_work_calendar_id=wid, work_date=d, process_id=10, pr_i_factory_code="FAC01",
                work_form_id=form, work_form_factory_code="FAC01", i_dte_log_i=log, i_state=state)

        def b3(base, d, t, frac=(".10", ".12", ".14")):
            """Bo 3 doan 06-18 (660 phut); t = 'HH:MM:SS' chung, frac = phan le giay."""
            cal(base + 1, d, "06:00", "10:30", 14400, 1800, "%s %s%s" % (d, t, frac[0]))
            cal(base + 2, d, "10:30", "14:30", 12600, 1800, "%s %s%s" % (d, t, frac[1]))
            cal(base + 3, d, "14:30", "18:00", 12600, 0, "%s %s%s" % (d, t, frac[2]))

        # t1a/t1b/t1c: X 01:00:00.10-.14, K 01:00:20.14, A 01:00:20.44-.48, K2 01:00:25.00
        for base, d, k2form, k2state in ((91000, "2024-11-01", 16, "DELETED"), (92000, "2024-11-02", 20, "RUNNING"),
                                         (93000, "2024-11-03", 16, "RUNNING")):
            b3(base, d, "01:00:00")
            wc(base // 10, d, 16, d + " 01:00:20.14")
            b3(base + 100, d, "01:00:20", (".44", ".46", ".48"))
            wc(base // 10 + 1, d, k2form, d + " 01:00:25.00", k2state)
        # t1e: X 00.10-.14, K_A 20.14, A 20.44-.48, K_B 50.00, B 50.30-.34
        d = "2024-11-04"
        b3(94000, d, "01:00:00")
        wc(9400, d, 16, d + " 01:00:20.14")
        b3(94100, d, "01:00:20", (".44", ".46", ".48"))
        wc(9401, d, 16, d + " 01:00:50.00")
        b3(94200, d, "01:00:50", (".30", ".32", ".34"))
        # t3: X1 00.10, K1 20.14, A1 20.44; X2 25.00, K2 45.04, A2 45.34; K3 50.00
        d = "2024-11-05"
        b3(95000, d, "01:00:00")
        wc(9500, d, 16, d + " 01:00:20.14")
        b3(95100, d, "01:00:20", (".44", ".46", ".48"))
        b3(95200, d, "01:00:25", (".00", ".02", ".04"))
        wc(9501, d, 16, d + " 01:00:45.04")
        b3(95300, d, "01:00:45", (".34", ".36", ".38"))
        wc(9502, d, 16, d + " 01:00:50.00")

        def seg(cid):
            r = q("SELECT concat_ws('|', coalesce(fix_rule, '-'), excluded::text) FROM mes_core.%s WHERE src_id = %d"
                  % (CAL, cid))
            return r[0] if r else "<khong co>"

        def line(d, sh_="D001001"):
            r = q("SELECT concat_ws(':', round(minutes), coalesce(round(raw_minutes)::text, '-'), segments, "
                  "fixed_segments, overlap::text) FROM mes_core.%s WHERE date = '%s' AND shift = '%s'" % (LM, d, sh_))
            return r[0] if r else "<khong co dong>"

        bc.build_db(db, "FAC01")
        st = {}
        e = bc.check_db(db, "FAC01", st)
        check("(t0) --check sach %s" % [x[:300] for x in e], e == [])
        check("(t0) dem 5 ca mo ho / 39 doan %r, link %r" % (st.get("cal_fix_ambig"), st.get("cal_fix_link")),
              st.get("cal_fix_ambig") == (5, 39) and (st.get("cal_fix_link") or (0,) * 4)[3] == 5)

        def mo_ho(bases, d, minutes):
            segs = [seg(b + i) for b in bases for i in (1, 2, 3)]
            want = "%d:%d:%d:0:true" % (minutes, minutes, len(segs))
            return segs == ["mo_ho_ban_khai|false"] * len(segs) and line(d) == want, segs, line(d)

        for name, bases, d in (("t1a K2 da xoa", (91000, 91100), "2024-11-01"),
                               ("t1b K2 form khong co ca", (92000, 92100), "2024-11-02"),
                               ("t1c K2 song khung that", (93000, 93100), "2024-11-03"),
                               ("t1e X/A/B", (94000, 94100, 94200), "2024-11-04"),
                               ("t3 hai tranh chap + K3", (95000, 95100, 95200, 95300), "2024-11-05")):
            ok, segs, ln = mo_ho(bases, d, 660 * len(bases))
            check("(%s) ca mo ho: khong sua, khong loai doan nao, overlap %s %s" % (name, segs, ln), ok)

        # Dot bien: bo co mo ho (sua luon nhu B03v3) -> core va check lech tai t1a
        dd = sql_dir(tmp, "n1", [("    WHERE t.span > interval '1 second'", "    WHERE false")])
        bc.build_db(db, "FAC01", sql_dir=dd)
        e2 = bc.check_db(db, "FAC01")
        check("(n1) dot bien core -> --check SAI tai 91* %s" % [x[:400] for x in e2],
              any("lech phep tinh lai doc lap luat sua lich" in x and "91" in x for x in e2))
        bc.build_db(db, "FAC01")
        orig = bc._cal_fix_sql
        a2 = "HAVING max(tk.ms + tk.mt) > 1)"
        check("(n2) tim thay %r trong _cal_fix_sql" % a2, a2 in orig("FAC01"))
        try:
            bc._cal_fix_sql = lambda f: orig(f).replace(a2, "HAVING false)")
            e2 = bc.check_db(db, "FAC01")
        finally:
            bc._cal_fix_sql = orig
        check("(n2) dot bien check -> --check SAI tai 91* %s" % [x[:400] for x in e2],
              any("lech phep tinh lai doc lap luat sua lich" in x and "91" in x for x in e2))
        e2 = bc.check_db(db, "FAC01")
        check("(z) tra hang -> --check sach lai %s" % [x[:300] for x in e2], e2 == [])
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
