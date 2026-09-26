# -*- coding: utf-8 -*-
"""B03v4 — tester doc lap: buoc `lnw` (ban khai bi phan hai phia cung chon; chia theo ca). Vong 2: khoang giua hai
phia <= CAL_BATCH_GAP_SECS giu ca hai; lon hon -> phia truoc nhuong neu moi phan cua no con ban khai chua ai chon, khong
thi phia sau nhuong; phan nhuong chon lai mot luot.

Ca khang dinh (dung hanh vi mong muon, khong khoa hanh vi sai):
  (h1) ban khai xen giua MOT bo, KHONG cach deu (s1 .00, s2 .30, K .33, s3 .40 — khoang 0,03 / 0,07 s): van la mot
       bo, khong loai doan nao (g4 chi dat vi cach deu dung 0,05 s).
  (h3) mot ban khai (form 18 co D001001 + D001002) sinh doan cho hai ca: ca D001001 phan TRUOC K 4,86 s, ca D001002
       phan SAU K 0,3 s -> moi ca giu K (chia theo ca); ca D001001 co bo mo coi cu -> bi loai, giu bo co K.
  (h4) lan khai MES cham tach hai phan CUNG PHIA (truoc K), qua nua dem 31/12/2023 -> 01/01/2024 -> mot bo, khong sua.
  (h5) ban khai K_A cua lan khai that A (song, form 16) nam 0,5 s TRUOC lan khai B (ban khai rieng K_B DA XOA, 7,48 s
       sau B): dung = giu A (660 phut), loai B.
Ca ghi nhan (in ra, khong tinh loi): (h2) hai lan khai khac nhau cach deu 0,8 s quanh K (vong 2: tach hai bo).
Dot bien (--check phai SAI): (m10) core "phia sau luon nhuong" (= "phia xa nhuong" o h5) — h5; (m11) cung dot bien do
chi o check; (m12) core bo chia theo ca — h3; (m13) check bo chia theo ca — h3; (m14) core bo nguong 1 s — h1;
(m15) check bo nguong 1 s — h1.

Chay:  python tests/test_build_core_cal_fix_ghep4.py   (tu thu muc Backend). Khong goi Groq / MES.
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
    tmp = tempfile.mkdtemp(prefix="sun_test_bccfg4_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q, ins = E.q, E.ins
        E.seed_base()
        for sid, form, code, st, et in ((12, 12, "D001001", "06:00", "14:00"), (16, 16, "D001001", "06:00", "18:00"),
                                        (18, 18, "D001001", "06:00", "18:00"), (19, 18, "D001002", "18:00", "06:00")):
            ins("t_md_shift_info", i_shift_info_id=300 + sid, i_code=code, i_state="RUNNING", start_time=st,
                end_time=et, i_work_form_id=form, work_form_factory_code="FAC01")

        def cal(cid, d, st, et, wt, rt, log, shift="D001001"):
            ins("t_md_work_calendar_summary", i_work_calendar_summary_id=cid, process_id=10, work_date=d,
                i_shift_code=shift, i_type=None, start_time=st, end_time=et, work_time=wt,
                rest_time=rt, over_time=0, i_state="RUNNING", i_dte_log_i=log,
                i_start_date_time=None, i_end_date_time=None)

        def wc(wid, d, form, log, state="RUNNING"):
            ins("t_md_work_calendar", i_work_calendar_id=wid, work_date=d, process_id=10, pr_i_factory_code="FAC01",
                work_form_id=form, work_form_factory_code="FAC01", i_dte_log_i=log, i_state=state)

        def b3(base, d, logs, shift="D001001"):
            """Bo 3 doan 06-18 (660 phut) voi 3 log day du."""
            cal(base + 1, d, "06:00", "10:30", 14400, 1800, logs[0], shift)
            cal(base + 2, d, "10:30", "14:30", 12600, 1800, logs[1], shift)
            cal(base + 3, d, "14:30", "18:00", 12600, 0, logs[2], shift)

        def a2(base, d, l1, l2):
            """Bo 2 doan 06-14 (450 phut)."""
            cal(base + 1, d, "06:00", "10:30", 14400, 1800, l1)
            cal(base + 2, d, "10:30", "14:00", 12600, 0, l2)

        # h1: K xen giua mot bo, khong cach deu
        d = "2024-10-01"
        b3(81000, d, (d + " 01:00:00.00", d + " 01:00:00.30", d + " 01:00:00.40"))
        wc(8100, d, 16, d + " 01:00:00.33")
        # h2 (ghi nhan): bo mo coi B (.10/.12/.14), K 0,8 s sau, lan khai A 0,8 s sau K
        d = "2024-10-02"
        b3(82000, d, (d + " 01:00:00.10", d + " 01:00:00.12", d + " 01:00:00.14"))
        wc(8200, d, 12, d + " 01:00:00.94")
        a2(82100, d, d + " 01:00:01.74", d + " 01:00:01.76")
        # h3: bo mo coi cu D001001 (00:50), roi mot lan khai: D001001 truoc K 4,86 s, K, D001002 sau K 0,3 s
        d = "2024-10-03"
        b3(83000, d, (d + " 00:50:00.10", d + " 00:50:00.12", d + " 00:50:00.14"))
        b3(83100, d, (d + " 01:00:00.10", d + " 01:00:00.12", d + " 01:00:00.14"))
        wc(8300, d, 18, d + " 01:00:05.00")
        cal(83201, d, "18:00", "06:00", 39600, 0, d + " 01:00:05.30", "D001002")
        # h4: lan khai MES cham hai phan cung phia (truoc K), qua nua dem 31/12/2023 -> 01/01/2024
        d = "2023-12-31"
        b3(84000, d, (d + " 23:59:59.10", d + " 23:59:59.12", "2024-01-01 00:00:00.40"))
        wc(8400, d, 16, "2024-01-01 00:00:03.00")
        # h5: lan khai A (song) + K_A 11,86 s sau; lan khai B 0,5 s sau K_A, ban khai rieng K_B DA XOA 7,48 s sau B
        d = "2024-10-05"
        b3(85000, d, (d + " 01:00:00.10", d + " 01:00:00.12", d + " 01:00:00.14"))
        wc(8500, d, 16, d + " 01:00:12.00")
        a2(85100, d, d + " 01:00:12.50", d + " 01:00:12.52")
        wc(8501, d, 12, d + " 01:00:20.00", "DELETED")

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
        check("(0) --check sach %s" % [x[:300] for x in e], e == [])
        print("  cal_fix_link =", st.get("cal_fix_link"))

        segs = [seg(i) for i in (81001, 81002, 81003)]
        check("(h1) K xen giua mot bo khong cach deu (0,03/0,07 s) -> mot bo, khong loai %s %s"
              % (segs, line("2024-10-01")),
              segs == ["-|false"] * 3 and line("2024-10-01") == "660:660:3:0:false")
        print("  (h2 ghi nhan) hai lan khai cach deu 0,8 s quanh K: %s %s"
              % ([seg(82001), seg(82101)], line("2024-10-02")))
        check("(h3) ca D001001: bo co K giu, bo mo coi cu loai %s %s" % ([seg(83001), seg(83101)], line("2024-10-03")),
              seg(83001) == "khai_lap_bo|true" and seg(83101) == "khai_lap_bo|false"
              and line("2024-10-03").startswith("660:"))
        check("(h3) ca D001002 cung K: khong sua %s %s" % (seg(83201), line("2024-10-03", "D001002")),
              seg(83201) == "-|false" and line("2024-10-03", "D001002") == "660:660:1:0:false")
        segs = [seg(i) for i in (84001, 84002, 84003)]
        check("(h4) hai phan cung phia qua nua dem 31/12 -> mot bo %s %s" % (segs, line("2023-12-31")),
              segs == ["-|false"] * 3 and line("2023-12-31") == "660:660:3:0:false")
        check("(h5) K_A cua lan khai that A nam 0,5 s truoc B (K_B da xoa) -> giu A, loai B %s %s"
              % ([seg(85001), seg(85101)], line("2024-10-05")),
              seg(85001) == "khai_lap_bo|false" and seg(85101) == "khai_lap_bo|true"
              and line("2024-10-05").startswith("660:"))

        # Ghi nhan: hanh vi B03v3 (bo buoc lnw) tren h1 / h5, de so sanh
        dd = sql_dir(tmp, "b03v3", [("    LEFT JOIN lnw l ON l.process_id", "    LEFT JOIN lnk l ON l.process_id")])
        bc.build_db(db, "FAC01", sql_dir=dd)
        print("  (ghi nhan B03v3) h1 %s %s | h5 %s %s" % ([seg(i) for i in (81001, 81002, 81003)], line("2024-10-01"),
                                                         [seg(85001), seg(85101)], line("2024-10-05")))
        bc.build_db(db, "FAC01")
        m10 = [("WHEN t.k_sau = coalesce(t.truoc_nhuong, false) THEN t.wid",
                "WHEN t.k_sau = false THEN t.wid")]
        dd = sql_dir(tmp, "m10_ghi", m10)
        bc.build_db(db, "FAC01", sql_dir=dd)
        print("  (ghi nhan 'phia sau / phia xa nhuong') h5 %s %s" % ([seg(85001), seg(85101)], line("2024-10-05")))
        muts = (
            ("m10", m10, "85001:"),
            ("m12", [("WINDOW k AS (PARTITION BY l.process_id, l.date, l.shift, l.wid)",
                      "WINDOW k AS (PARTITION BY l.process_id, l.date, l.wid)")], "83101:"),
            ("m14", [("t.span <= interval '1 second'", "t.span <= interval '0 second'")], "81001:"),
        )
        for name, pairs, want in muts:
            dd = sql_dir(tmp, name, pairs)
            bc.build_db(db, "FAC01", sql_dir=dd)
            e = bc.check_db(db, "FAC01")
            hit = [x for x in e if "lech phep tinh lai doc lap luat sua lich" in x]
            check("(%s) dot bien core -> --check SAI tai %s %s" % (name, want, [x[:400] for x in e]),
                  bool(hit) and any(want in x for x in hit))
        bc.build_db(db, "FAC01")
        orig = bc._cal_fix_sql
        m11 = [("WHEN b.sau <> tk.tr_nh THEN t.wid", "WHEN b.sau THEN t.wid")]
        m13 = [("tk AS (SELECT b.pid, b.d, b.sh, b.wid,", "tk AS (SELECT b.pid, b.d, b.wid,"),
               ("WHERE b.wid IS NOT NULL GROUP BY b.pid, b.d, b.sh, b.wid", "WHERE b.wid IS NOT NULL GROUP BY b.pid, "
                "b.d, b.wid"),
               ("AND tk.sh = b.sh ", "")]
        m15 = [("CASE WHEN coalesce(tk.ms + tk.mt, 0) <= 1 THEN", "CASE WHEN coalesce(tk.ms + tk.mt, 0) <= 0 THEN")]
        for name, pairs, want in (("m11", m11, "85001:"), ("m13", m13, "83101:"), ("m15", m15, "81001:")):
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
