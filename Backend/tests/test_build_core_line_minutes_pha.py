# -*- coding: utf-8 -*-
"""B03v — kiem thu doc lap (tester): co pha fact_line_work_minutes.

Ca: process cuoi HIDDEN; final_yn 'y' thuong / NULL; doan start = end (0 phut); doan 00:00-00:00 86400; ca chi co
doan hop le 0 phut; ranh gioi 31/12 - 01/01 qua nua dem; 86400 vs 86401 giay; ma line / process tieng Han; process
final DELETED co lich; dot bien core_55 (chong gio tinh ca doan sai, cham nhau tinh la chong, bo HAVING, bo loc
DELETED, final_yn IN ('Y','N')) -> --check phai SAI.

Chay:  python tests/test_build_core_line_minutes_pha.py   (tu thu muc Backend). Khong goi Groq / MES.
Container tam `sun_test_<ngau nhien>` (docker rm -f -v dung ten do); thu muc tam mkdtemp xoa qua dung bien do.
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

from _fact_base import ENV_KEYS, IMAGE, Env, docker_ok, logs_of, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
LM = "fact_line_work_minutes"
CORE55 = "core_55_line_minutes.sql"
DIFF = "lech phep tinh lai doc lap"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)
    else:
        print("ok  ", name)


def lm_errs(e):
    return [x for x in e if LM in x]


def sql_dir(tmp, name, pairs, fname=CORE55):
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
    tmp = tempfile.mkdtemp(prefix="sun_test_bclmp_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q, ins = E.q, E.ins
        E.seed_base()
        ins("t_md_process", process_id=11, line_id=1, i_code="P2", name="p2", final_yn="N", i_state="RUNNING")
        ins("t_md_line", line_id=2, part_id=1, i_code="라인2", i_name="l2", i_state="RUNNING")
        ins("t_md_process", process_id=20, line_id=2, i_code="공정A", name="q1", final_yn="Y", i_state="HIDDEN")
        ins("t_md_process", process_id=21, line_id=2, i_code="공정Z", name="q9", final_yn="Y", i_state="DELETED")

        def cal(cid, pid, d, sh_, st, et, wt, **kw):
            base = dict(i_work_calendar_summary_id=cid, process_id=pid, work_date=d, i_shift_code=sh_,
                        i_type="D045001", start_time=st, end_time=et, work_time=wt, rest_time=0, over_time=0,
                        i_state="RUNNING")
            base.update(kw)
            ins("t_work_calendar_summary" if False else "t_md_work_calendar_summary", **base)

        # line 1: cham nhau 10:00 (khong chong); process 11 trung gio (khong tinh)
        cal(40001, 10, "2026-09-17", "D001001", "06:00", "10:00", 14400)
        cal(40002, 10, "2026-09-17", "D001001", "10:00", "14:00", 14400)
        cal(40003, 11, "2026-09-17", "D001001", "06:00", "14:00", 28800)
        # doan sai (am) phu len doan hop le -> KHONG la chong (chi xet doan hop le)
        cal(40004, 10, "2026-09-17", "D001002", "14:00", "22:00", -43200)
        cal(40005, 10, "2026-09-17", "D001002", "15:00", "16:00", 3600)
        # ca chi co doan sai -> khong dong
        cal(40006, 10, "2026-09-17", "D001003", "22:00", "06:00", -100)
        # start = end, 0 phut + mot doan 1 gio
        cal(40007, 10, "2026-09-18", "D001001", "08:00", "08:00", 0)
        cal(40008, 10, "2026-09-18", "D001001", "09:00", "10:00", 3600)
        # hai doan 00:00-00:00 86400 -> 2880 phut, over_24h, chong
        cal(40009, 10, "2026-09-19", "D001001", "00:00", "00:00", 86400)
        cal(40010, 10, "2026-09-19", "D001001", "00:00", "00:00", 86400)
        # ca chi co doan hop le 0 phut
        cal(40011, 10, "2026-09-20", "D001001", "06:00", "06:30", 0)
        # 31/12 -> 01/01 qua nua dem, hai ngay khac nhau: khong chong cheo ngay
        cal(40012, 10, "2025-12-31", "D001003", "22:00", "06:00", 28800)
        cal(40013, 10, "2026-01-01", "D001003", "22:00", "06:00", 28800)
        # 86401 sai -> khong dong; 86400 hop le
        cal(40014, 10, "2026-09-21", "D001001", "06:00", "07:00", 86401)
        cal(40015, 10, "2026-09-21", "D001002", "00:00", "00:00", 86400)
        # qua nua dem: 00:30-01:30 nam trong 22:00-02:00 (chi thay khi so tren vong 24 gio)
        cal(40016, 10, "2026-09-22", "D001003", "22:00", "02:00", 14400)
        cal(40017, 10, "2026-09-22", "D001003", "00:30", "01:30", 3600)
        # line 2: process final HIDDEN (van tinh), process final DELETED co lich (khong tinh)
        cal(40020, 20, "2026-09-17", "D001001", "06:00", "10:00", 14400)
        cal(40021, 21, "2026-09-17", "D001001", "06:00", "18:00", 43200)

        def rows():
            return lr.psql("SELECT coalesce(string_agg(concat_ws(':', line_id, date, shift, final_process_id, "
                           "round(minutes)::int, segments, invalid_segments, overlap::text, over_24h::text), ',' "
                           "ORDER BY line_id, date, shift), '') FROM mes_core.%s" % LM, db)[0]

        bc.build_db(db, "FAC01")
        st = {}
        e, lg = logs_of(lambda: bc.check_db(db, "FAC01", st))
        r = rows()
        print("  rows:", r)
        exp = {
            "1:2025-12-31:D001003:10:480:1:0:false:false",
            "1:2026-01-01:D001003:10:480:1:0:false:false",
            "1:2026-09-17:D001001:10:480:2:0:false:false",
            "1:2026-09-17:D001002:10:60:1:1:false:false",
            "1:2026-09-19:D001001:10:2880:2:0:true:true",
            "1:2026-09-20:D001001:10:0:1:0:false:false",
            "1:2026-09-21:D001002:10:1440:1:0:false:false",
            "1:2026-09-22:D001003:10:300:2:0:true:false",
            "2:2026-09-17:D001001:20:240:1:0:false:false",
        }
        got = set(r.split(","))
        check("P ban that: cac dong du kien %s" % sorted(exp - got), exp <= got)
        check("P ca chi doan sai / 86401 khong co dong",
              not any(x.startswith("1:2026-09-17:D001003") or x.startswith("1:2026-09-21:D001001") for x in got))
        p4 = [x for x in got if x.startswith("1:2026-09-18:D001001")]
        check("P start=end 0 phut + 09-10: 60 phut, 2 doan %s" % p4,
              len(p4) == 1 and p4[0].startswith("1:2026-09-18:D001001:10:60:2:0:"))
        # Ghi nhan (khong tinh la loi): raw 20/09 co 0 doan start = end; core va --check nhat quan
        print("  GHI NHAN doan start=end 0 giay + 09:00-10:00 -> overlap = %s" % (p4[0].split(":")[-2] if p4 else "?"))
        check("P --check sach %s" % e, e == [])
        check("P ma tieng Han giu nguyen",
              q("SELECT line_code || '|' || final_process_code FROM mes_core.%s WHERE line_id = 2" % LM)
              == ["라인2|공정A"])

        # final_yn thuong / NULL -> line 1 khong co process final -> SAI (kho khong doan)
        for v in ("'y'", "NULL", "' Y'"):
            q("UPDATE public.t_md_process SET final_yn = %s WHERE process_id = 10" % v)
            bc.build_db(db, "FAC01")
            e = bc.check_db(db, "FAC01")
            check("P final_yn=%s -> SAI 'L01(1): 0' %s" % (v, lm_errs(e)),
                  any("khong co dung 1 process final" in x and "L01(1): 0" in x for x in e))
        q("UPDATE public.t_md_process SET final_yn = 'Y' WHERE process_id = 10")
        # i_state NOT NULL trong fixture -> khong co ca i_state NULL

        # Dot bien core_55 -> --check phai SAI
        muts = [
            # B03v3: chong gio / hop le tren so da sua (fixed_*)
            ("m1_ov_sai", [("AND a.fixed_is_valid AND b.fixed_is_valid", "")]),
            ("m2_cham", [("WHERE a.fixed_start_at < b.fixed_end_at AND b.fixed_start_at < a.fixed_end_at",
                          "WHERE a.fixed_start_at <= b.fixed_end_at AND b.fixed_start_at <= a.fixed_end_at")]),
            ("m3_having", [("HAVING count(*) FILTER (WHERE g.fixed_is_valid) > 0", "")]),
            ("m4_deleted", [("WHERE p.final_yn = 'Y' AND p.i_state <> 'DELETED'", "WHERE p.final_yn = 'Y'")]),
            ("m5_final", [("p.final_yn = 'Y'", "p.final_yn IN ('Y', 'N')")]),
            ("m6_24h", [("> 1440 AS over_24h", ">= 1440 AS over_24h")]),
            # B03v3: truc ngay san xuat o core_50 — bo "+1 ngay khi bat dau truoc 06:00" -> 00:30-01:30 roi khoi 22:00-02:00
            ("m7_ngay", [("+ CASE WHEN c0.vs < time '06:00' THEN interval '1 day' ELSE interval '0' END", "")],
             "core_50_calendar.sql"),
        ]
        for name, pairs, *fname in muts:
            d = sql_dir(tmp, name, pairs, *fname)
            try:
                bc.build_db(db, "FAC01", sql_dir=d)
                e = bc.check_db(db, "FAC01")
            except Exception as ex:  # build that bai cung la bi chan
                e = ["build loi: %s" % ex]
            check("dot bien %s -> --check SAI %s" % (name, [x[:200] for x in e]), e != [])
        bc.build_db(db, "FAC01")
        check("dung lai ban that -> sach", bc.check_db(db, "FAC01") == [])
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
