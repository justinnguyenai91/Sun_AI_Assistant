# -*- coding: utf-8 -*-
"""B03v: fact_line_work_minutes — mau so OEE LINE = lich cua process cuoi (final_yn = 'Y'), mot dong moi (line, ngay,
ca). Luat chu san pham 21/09 (docs/kho-du-lieu-MES.md muc 7): KHONG cong lich moi process cua line.

Ca: (a) line 3 process x 2 doan -> dung tong process cuoi, khong x3; (b) doan is_valid = false khong vao phut;
(c) ca co lich line ma process cuoi khong co doan hop le -> khong dong, --check chi dem; (d) 2 process final cung co
lich / 0 process final -> SAI; (e) doan chong gio -> overlap, khong gop (ke ca qua nua dem); (f) DJVN truoc
2026-06-01 bi cat, bang nam trong GO_LIVE_CUT; (g) dot bien SQL / sua tay core -> --check SAI; (s) ca tinh: khong ai
cong fact_work_calendar theo line ngoai core_50/core_55.

Chay:  python tests/test_build_core_line_minutes.py   (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung
bien do. Khong dung toi sun_dw, sun_postgres hay _data. Nen chung o _fact_base.py.
"""
import ast
import glob
import io
import logging
import os
import re
import secrets
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import (ENV_KEYS, FIXTURE, IMAGE, Clock, Env, docker_ok, insert, logs_of, restore_env, sh,  # noqa: E402
                        start_db)

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
CLOCK = Clock("nen")
CLOCK.install()
blk = CLOCK.blk
n_checks = 0
DJ = "raw_djvn_20260918"
LM = "fact_line_work_minutes"
CORE55 = "core_55_line_minutes.sql"
APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
DIFF = "lech phep tinh lai doc lap"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    CLOCK.count(1)
    if not cond:
        fails += 1
        print("SAI ", name)


def lm_errs(e):
    return [x for x in e if LM in x]


# --------------------------------------------------------------------------- (s) ca tinh, khong can docker
_GROUP_LINE = re.compile(r"group\s+by\s+[\w.\"]*line", re.I)
_SUM_MIN = re.compile(r"sum\(\s*[\w.\"]*minutes", re.I)


def cal_by_line(text):
    """Mot doan SQL cong lich process theo line: GROUP BY ...line... cung voi fact_work_calendar hoac sum(...minutes)."""
    return bool(_GROUP_LINE.search(text)) and ("fact_work_calendar" in text.lower() or bool(_SUM_MIN.search(text)))


def py_strings(path):
    """Moi hang chuoi trong file .py (chuoi ghep lien ke da la mot hang; f-string ghep cac phan hang)."""
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            out.append("".join(v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str)))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            out.append(node.value)
    return out


def static_hits():
    hits = []
    for p in sorted(glob.glob(os.path.join(APP, "**", "*.py"), recursive=True)):
        for s in py_strings(p):
            if cal_by_line(s):
                hits.append("%s: %s" % (os.path.relpath(p, APP), " ".join(s.split())[:120]))
    for p in sorted(glob.glob(os.path.join(APP, "**", "*.sql"), recursive=True)):
        if os.path.basename(p) in ("core_50_calendar.sql", CORE55):
            continue
        with open(p, encoding="utf-8") as fh:
            for stmt in fh.read().split(";"):
                if cal_by_line(stmt):
                    hits.append("%s: %s" % (os.path.relpath(p, APP), " ".join(stmt.split())[:120]))
    return hits


blk("(s)")
check("(s) bo nhan dien bat cong lich theo line",
      cal_by_line("SELECT line_id, sum(minutes) FROM mes_core.fact_work_calendar WHERE is_valid GROUP BY line_id")
      and cal_by_line("SELECT c.line_code, sum(c.minutes) FROM %s.%s c GROUP BY c.line_code")
      and not cal_by_line("SELECT line_id, sum(minutes) FROM mes_core.fact_line_work_minutes")
      and not cal_by_line("SELECT process_id, sum(minutes) FROM mes_core.fact_work_calendar GROUP BY process_id"))
_hits = static_hits()
check("(s) khong ai cong fact_work_calendar theo line ngoai core_50/core_55 %s" % _hits, _hits == [])
check("(s) quet thay build_core va core_55 (khong quet rong)",
      os.path.exists(os.path.join(APP, "dw", "sql", CORE55))
      and any(cal_by_line(s) is False and "fact_line_work_minutes" in s for s in py_strings(bc.__file__)))
check("(s) hang so / nhom moc go-live / bang",
      bc.LINE_MIN_TABLE == LM and LM in bc.FACT_TABLES and LM in bc.ALL_TABLES and LM not in bc.FACT_SOURCE
      and LM in bc.GO_LIVE_CUT and LM not in bc.GO_LIVE_OWN
      and bc.FACT_NOT_NULL[LM] == ("line_id", "date", "shift", "final_process_id", "minutes", "rest_minutes", "segments",
                                   "invalid_segments", "overlap", "over_24h", "fixed_segments",
                                   "night_scan_no_calendar")
      and bc.EXPECTED_TYPES[LM + ".minutes"] == {"numeric"} and bc.EXPECTED_TYPES[LM + ".overlap"] == {"boolean"})
_code55 = "\n".join(ln.split("--", 1)[0] for ln in open(os.path.join(bc.SQL_DIR, CORE55), encoding="utf-8").read()
                    .lower().splitlines())
_c55 = re.sub(r"\s+", " ", _code55)
# B03v3: phut / chong gio tren SO DA SUA (fixed_*), tong tho giu rieng; khong dung moc tho start_at/end_at cua MES
check("(s) core_55: nguon fact_work_calendar, process final con song cung nha may, chi doan hop le (da sua) vao phut",
      "from mes_core_new.fact_work_calendar c" in _c55
      and "where p.final_yn = 'y' and p.i_state <> 'deleted' and p.i_factory_code = :'factory'" in _c55
      and "sum(g.fixed_minutes) filter (where g.fixed_is_valid) as minutes" in _c55
      and "sum(g.minutes) filter (where g.is_valid) as raw_minutes" in _c55
      and "having count(*) filter (where g.fixed_is_valid) > 0" in _c55
      and "i_rank" not in _c55 and not re.search(r"(?<!fixed_)(start_at|end_at)", _c55))
check("(s) core_55: khoa gom co process (khong chon ho khi 2 process final)",
      "group by g.line_id, g.date, g.shift, g.process_id" in _c55 and not re.search(r"\b(max|min)\(g\.process_id", _c55))
_kc = bc._line_min_keys_sql.__code__
check("(s) --check doc lap khong dung fact_filter / CAL_FILTER / FACT_DATE / core_55 %s" % (_kc.co_names,),
      not {"fact_filter", "_fact_go_live", "go_live_cond", "CAL_FILTER", "FACT_SOURCE", "STATE_LIVE", "FACT_DATE",
           "load_sql", "SQL_DIR", "CAL_TABLE"} & set(_kc.co_names)
      and not any("core_5" in c or "cal_filter" in c.lower() or "fact_work_calendar" in c
                  for c in _kc.co_consts if isinstance(c, str) and c != bc._line_min_keys_sql.__doc__)
      and "FROM public.t_md_work_calendar_summary WHERE i_state NOT IN ('DELETED')" in bc._line_min_keys_sql("FAC01")
      and "x.d >= DATE '2026-06-01'" in bc._line_min_keys_sql("DJVN1") and "x.d >=" not in bc._line_min_keys_sql("FAC01"))


def sql_dir(tmp, name, pairs, fname=CORE55):
    """Chep moi core_*.sql vao thu muc con cua `tmp` (mkdtemp cua bo), thay tung cap (a, b) trong `fname` (mac dinh
    core_55; B03v3: so da sua tinh o core_50)."""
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
    tmp = tempfile.mkdtemp(prefix="sun_test_bclm_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check) or not load_djvn(cname):
            return
        E = Env(tmp)
        db = E.db
        q, ins, errs = E.q, E.ins, E.errs
        E.seed_base()
        # Line 1: 3 process (10 = seed, 11, 12 = FINAL) + 13 final DELETED (khong duoc tinh). Line 2: 20 FINAL, 21.
        q("UPDATE public.t_md_process SET final_yn = 'N' WHERE process_id = 10")
        ins("t_md_process", process_id=11, line_id=1, i_code="P2", name="p2", final_yn="N", i_state="RUNNING")
        ins("t_md_process", process_id=12, line_id=1, i_code="P3", name="p3", final_yn="Y", i_state="RUNNING")
        ins("t_md_process", process_id=13, line_id=1, i_code="P9", name="p9 cu", final_yn="Y", i_state="DELETED")
        ins("t_md_line", line_id=2, part_id=1, i_code="L02", i_name="l2", i_state="RUNNING")
        ins("t_md_process", process_id=20, line_id=2, i_code="Q1", name="q1", final_yn="Y", i_state="RUNNING")
        ins("t_md_process", process_id=21, line_id=2, i_code="Q2", name="q2", final_yn="N", i_state="RUNNING")

        def cal(cid, pid, st, et, wt, rt=0, dbx=db, fac="FAC01", **kw):
            base = dict(i_work_calendar_summary_id=cid, process_id=pid, work_date="2026-09-17", i_shift_code="D001001",
                        i_type="D045001", start_time=st, end_time=et, work_time=wt, rest_time=rt, over_time=0,
                        i_state="RUNNING")
            base.update(kw)
            insert(dbx, "t_md_work_calendar_summary", fac, **base)
        # (a) line 1 17/09 ca 1: moi process 2 doan; process cuoi 12 = 240 + 200 = 440 phut (cong ca 3 = 1.340)
        for pid, cid, w2 in ((10, 30001, 12600), (11, 30003, 12600), (12, 30005, 12000)):
            cal(cid, pid, "06:00", "10:30", 14400, 1800)
            cal(cid + 1, pid, "10:30", "14:00", w2)
        # (b) doan sai (am) cua process cuoi cung ca -> invalid_segments 1, khong vao phut; doan DELETED khong vao gi ca
        cal(30007, 12, "14:00", "18:00", -43200)
        cal(30008, 12, "14:00", "15:00", 3600, i_state="DELETED")
        # (c) ca 2: chi process 10, 11 co lich; ca 3: process cuoi chi co doan sai -> hai ca khong co dong
        cal(30010, 10, "14:00", "22:00", 27000, i_shift_code="D001002")
        cal(30011, 11, "14:00", "22:00", 27000, i_shift_code="D001002")
        cal(30012, 10, "22:00", "06:00", 27000, i_shift_code="D001003")
        cal(30013, 12, "22:00", "06:00", -43200, i_shift_code="D001003")
        # (e) line 2: qua nua dem chong (00:30-01:30 nam trong 22:00-02:00), qua nua dem cham nhau (khong chong),
        # trong ngay chong; 3 doan 10 gio = 1.800 phut > 1440
        cal(30020, 20, "22:00", "02:00", 14400, i_shift_code="D001003")
        cal(30021, 20, "00:30", "01:30", 3600, i_shift_code="D001003")
        cal(30022, 21, "22:00", "02:00", 14400, i_shift_code="D001003")
        cal(30023, 20, "23:00", "03:30", 14400, 1800)
        cal(30024, 20, "03:30", "07:30", 14400)
        cal(30025, 20, "08:00", "12:00", 14400, work_date="2026-09-18")
        cal(30026, 20, "11:00", "13:00", 7200, work_date="2026-09-18")
        for i, (st, et) in enumerate((("00:00", "10:00"), ("10:00", "20:00"), ("20:00", "06:00"))):
            cal(30027 + i, 20, st, et, 36000, work_date="2026-09-18", i_shift_code="D001002")

        def rows(dbx=db):
            return lr.psql("SELECT coalesce(string_agg(concat_ws(':', line_id, date, shift, final_process_id, "
                           "round(minutes)::int, segments, invalid_segments, overlap::text, over_24h::text), ',' "
                           "ORDER BY line_id, date, shift), '') FROM mes_core.%s" % LM, dbx)[0]
        good = ("1:2026-09-17:D001001:12:440:2:1:false:false,2:2026-09-17:D001001:20:480:2:0:false:false,"
                "2:2026-09-17:D001003:20:300:2:0:true:false,2:2026-09-18:D001001:20:360:2:0:true:false,"
                "2:2026-09-18:D001002:20:1800:3:0:true:true")

        blk("(a)")
        bc.build_db(db, "FAC01")
        st = {}
        e, lg = logs_of(lambda: bc.check_db(db, "FAC01", st))
        check("(a) ban that: dung tong process cuoi, khong cong 3 process %s" % rows(), rows() == good)
        check("(a) ban that: --check sach %s" % e, e == [])
        allp = q("SELECT round(sum(minutes))::int FROM mes_core.fact_work_calendar WHERE is_valid AND line_id = 1 "
                 "AND date = '2026-09-17' AND shift = 'D001001'")
        check("(a) cong ca 3 process se ra 1340 (x3,05), bang giu 440 %s" % allp, allp == ["1340"])
        check("(a) ma process cuoi / line / phut nghi",
              q("SELECT line_code || ':' || final_process_code || ':' || round(rest_minutes)::int FROM mes_core.%s "
                "WHERE line_id = 1" % LM) == ["L01:P3:30"])
        # (c) hai ca line 1 thieu lich process cuoi: chi dem + log, khong SAI; (e) ca chong gio / qua ngay chi dem
        check("(c)(e) --check dem ca thieu / chong / qua ngay %s" % {k: v for k, v in st.items() if k.startswith("line_min")},
              st.get("line_min_missing") == 2 and st.get("line_min_overlap") == 3 and st.get("line_min_over_24h") == 1
              and st.get("line_min_key_diff") == (0, 0) and st.get("line_min_multi_final") == []
              and st.get("line_min_invalid_shifts") == 1)
        check("(c) log ca thieu lich process cuoi kem so phut process cuoi %s" % [x for x in lg if "process cuoi" in x],
              any("2 ca co lich hop le cua line ma process cuoi khong co doan hop le" in x
                  and "L01 2026-09-17 D001002 (process cuoi: khong co doan" in x
                  and "L01 2026-09-17 D001003 (process cuoi: -720.0 phut" in x for x in lg))
        check("(e) log qua 1440 phut %s" % [x for x in lg if "1440" in x],
              any("1 ca cong qua 1440 phut" in x and "L02 2026-09-18 D001002 1800.0" in x for x in lg))

        # (d) 2 process final cung co lich: kho khong chon ho -> khoa trung + line co 2 final -> SAI
        blk("(d)")
        q("UPDATE public.t_md_process SET final_yn = 'Y' WHERE process_id = 11")
        bc.build_db(db, "FAC01")
        e = errs()
        check("(d) 2 process final -> SAI %s" % lm_errs(e),
              any("fact_line_work_minutes trung (line_id, date, shift): 1 dong thua" in x for x in e)
              and any("khong co dung 1 process final" in x and "L01(1): 2" in x for x in e))
        # 0 process final (chi con process DELETED 13) -> line co lich ma khong co mau so -> SAI
        q("UPDATE public.t_md_process SET final_yn = 'N' WHERE process_id IN (11, 12)")
        bc.build_db(db, "FAC01")
        e = errs()
        check("(d) 0 process final song (13 DELETED khong tinh) -> SAI %s" % lm_errs(e),
              any("khong co dung 1 process final" in x and "L01(1): 0" in x for x in e)
              and "1:2026-09-17" not in rows())
        q("UPDATE public.t_md_process SET final_yn = 'Y' WHERE process_id = 12")
        bc.build_db(db, "FAC01")
        check("(d) tra lai 1 process final -> sach", errs() == [] and rows() == good)

        # (g) dot bien SQL: cong moi process cua line (process nao cung gan vao process cuoi) -> line 1 thanh 1340
        blk("(g)")
        d = sql_dir(tmp, "g1", [("JOIN f ON f.process_id = c.process_id AND f.line_id = c.line_id",
                                 "JOIN f ON f.line_id = c.line_id"),
                                ("c.shift, c.process_id, c.process_code,", "c.shift, f.process_id, c.process_code,")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = errs()
        check("(g1) cong moi process -> 1340 phut, SAI %s / %s" % (rows(), lm_errs(e)),
              "1:2026-09-17:D001001:12:1340:6:1:" in rows()
              and any(DIFF in x and "1:L01:2026-09-17:D001001:12:P1:1340.000000" in x for x in lm_errs(e)))
        # bo loc is_valid o phut: doan am -720 phut lot vao
        d = sql_dir(tmp, "g2", [("sum(g.fixed_minutes) FILTER (WHERE g.fixed_is_valid) AS minutes",
                                 "sum(g.fixed_minutes) AS minutes")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = errs()
        check("(g2) bo loc is_valid -> SAI %s / %s" % (rows(), lm_errs(e)),
              "1:2026-09-17:D001001:12:-280:" in rows()
              and any(DIFF in x and "1 dong chi co o core (1:L01:2026-09-17:D001001:12:P3:-280.000000" in x
                      for x in lm_errs(e)))
        # (e) qua nua dem khong cong 24 gio: 22:00-02:00 thanh doan am, khong con thay 00:30-01:30 nam trong. B03v3: moc
        # doan (fixed_end_at) tinh o core_50
        d = sql_dir(tmp, "g3", [("\n                 + CASE WHEN c7.end_time <= c7.start_time THEN interval '1 day' "
                                 "ELSE interval '0' END", "")], fname="core_50_calendar.sql")
        bc.build_db(db, "FAC01", sql_dir=d)
        e = errs()
        check("(g3) bo xu ly qua nua dem -> overlap sai, SAI %s / %s" % (rows(), lm_errs(e)),
              "2:2026-09-17:D001003:20:300:2:0:false:false" in rows()
              and any(DIFF in x and "(2:L02:2026-09-17:D001003:20:Q1:300.000000:0.000000:2:0:false:false" in x
                      for x in lm_errs(e)))
        # gop doan chong gio (vi pham luat 5): giu mot doan moi gio bat dau -> doan 08:00-10:00 chong len 08:00-12:00
        # bi nuot, mat 120 phut -> phep doc lap bat
        d = sql_dir(tmp, "g4", [("    FROM mes_core_new.fact_work_calendar c\n",
                                 "    FROM (SELECT DISTINCT ON (process_id, date, shift, start_time) src_id, line_id, line_code, "
                                 "date, shift, process_id, process_code, minutes, rest_minutes, is_valid, start_time, end_time, "
                                 "fixed_minutes, fixed_rest_minutes, fixed_is_valid, fixed_start_at, fixed_end_at, fix_rule, "
                                 "excluded FROM mes_core_new.fact_work_calendar "
                                 "ORDER BY process_id, date, shift, start_time, src_id) c\n")])
        cal(30031, 20, "08:00", "10:00", 7200, work_date="2026-09-18")
        bc.build_db(db, "FAC01", sql_dir=d)
        e = errs()
        check("(g4) gop doan chung gio bat dau -> mat 120 phut, SAI %s / %s" % (rows(), lm_errs(e)),
              "2:2026-09-18:D001001:20:360:2:0:true:false" in rows()
              and any(DIFF in x and "(2:L02:2026-09-18:D001001:20:Q1:480.000000:0.000000:3:0:true:false" in x
                      for x in lm_errs(e)))
        bc.build_db(db, "FAC01")
        check("(g4) ban that giu ca 3 doan (khong gop) %s" % rows(),
              "2:2026-09-18:D001001:20:480:3:0:true:false" in rows() and errs() == [])
        q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id = 30031")
        bc.build_db(db, "FAC01")
        check("(g) dung lai ban that -> sach", errs() == [] and rows() == good)
        # sua tay core: xoa mot dong / sua phut / sua co
        q("DELETE FROM mes_core.%s WHERE line_id = 2 AND date = '2026-09-17' AND shift = 'D001001'" % LM)
        e = errs()
        check("(g5) xoa tay 1 dong -> SAI %s" % lm_errs(e),
              any(DIFF in x and "0 dong chi co o core; 1 dong chi co o raw (2:L02:2026-09-17:D001001:20:Q1:480.000000" in x
                  for x in lm_errs(e)))
        bc.build_db(db, "FAC01")
        q("UPDATE mes_core.%s SET minutes = minutes + 1 WHERE line_id = 1" % LM)
        e = errs()
        check("(g6) sua tay minutes -> SAI %s" % lm_errs(e),
              any(DIFF in x and "1 dong chi co o core (1:L01:2026-09-17:D001001:12:P3:441.000000" in x for x in lm_errs(e)))
        bc.build_db(db, "FAC01")
        q("UPDATE mes_core.%s SET overlap = false WHERE overlap" % LM)
        e = errs()
        check("(g7) sua tay co overlap -> SAI %s" % lm_errs(e),
              any(DIFF in x and "3 dong chi co o core" in x and "3 dong chi co o raw" in x for x in lm_errs(e)))
        bc.build_db(db, "FAC01")
        q("INSERT INTO mes_core.%s SELECT * FROM mes_core.%s WHERE line_id = 1" % (LM, LM))
        e = errs()
        check("(g8) chen trung khoa -> SAI %s" % lm_errs(e),
              any("trung (line_id, date, shift): 1 dong thua" in x for x in e)
              and any(DIFF in x and "1 dong chi co o core" in x for x in lm_errs(e)))
        bc.build_db(db, "FAC01")
        check("(g) dung lai ban that -> sach", errs() == [] and rows() == good)

        # (e2) doan thieu start_time/end_time: khong xet chong o ca core lan phep doc lap (tsrange(NULL, NULL) la khoang
        # vo han — tester B03v: phep doc lap tung coi hai doan thieu gio la chong nhau)
        blk("(e2)")
        cal(30040, 20, None, None, 3600, work_date="2026-09-19")
        cal(30041, 20, None, None, 3600, work_date="2026-09-19")
        bc.build_db(db, "FAC01")
        e = errs()
        check("(e2) thieu gio -> overlap false, --check sach %s / %s" % (rows(), e),
              "2:2026-09-19:D001001:20:120:2:0:false:false" in rows() and e == [])
        q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id IN (30040, 30041)")

        # (f) DJVN: lich 31/05 bi cat theo moc go-live cua fact_work_calendar, bang nay thua huong
        blk("(f)")
        insert(DJ, "t_md_line", "DJVN1", line_id=1, part_id=1, i_code="L01", i_name="l1", i_state="RUNNING")
        insert(DJ, "t_md_process", "DJVN1", process_id=12, line_id=1, i_code="P3", name="p3", final_yn="Y",
               i_state="RUNNING")
        cal(31000, 12, "06:00", "10:00", 14400, dbx=DJ, fac="DJVN1", work_date="2026-05-31")
        cal(31001, 12, "06:00", "10:00", 14400, dbx=DJ, fac="DJVN1", work_date="2026-06-01")
        bc.build_db(DJ, "DJVN1")
        e = bc.check_db(DJ, "DJVN1")
        check("(f) DJVN ban that: bo 31/05, giu 01/06, --check sach %s %s" % (rows(DJ), lm_errs(e)),
              rows(DJ) == "1:2026-06-01:D001001:12:240:1:0:false:false" and lm_errs(e) == []
              and not any("go-live" in x for x in e))
        # Sua tay chen dong 31/05: phep kiem moc chung (GO_LIVE_CUT, chi can cot date) va phep doc lap cung bat
        lr.psql("INSERT INTO mes_core.%s SELECT factory, line_id, line_code, DATE '2026-05-31', shift, final_process_id, "
                "final_process_code, minutes, rest_minutes, segments, invalid_segments, overlap, over_24h, raw_minutes, "
                "fixed_segments, night_scan_no_calendar "
                "FROM mes_core.%s" % (LM, LM), DJ)
        e = bc.check_db(DJ, "DJVN1")
        check("(f) dong truoc moc trong core -> SAI ca moc lan doc lap %s" % lm_errs(e),
              any("fact_line_work_minutes con 1 dong ngay truoc moc go-live 2026-06-01" in x for x in e)
              and any(DIFF in x and "(1:L01:2026-05-31:D001001:12:P3:240.000000" in x for x in lm_errs(e)))
        # Chung minh nhom: dua bang sang GO_LIVE_OWN thi phep kiem moc chung KHONG con thay dong do
        cut, own = bc.GO_LIVE_CUT, dict(bc.GO_LIVE_OWN)
        bc.GO_LIVE_CUT = tuple(t for t in cut if t != LM)
        bc.GO_LIVE_OWN[LM] = "thu"
        try:
            e2 = bc.check_db(DJ, "DJVN1")
        finally:
            bc.GO_LIVE_CUT = cut
            bc.GO_LIVE_OWN.clear()
            bc.GO_LIVE_OWN.update(own)
        check("(f) GO_LIVE_OWN thi mat phep kiem moc -> GO_LIVE_CUT la nhom dung %s" % e2,
              not any("fact_line_work_minutes con" in x for x in e2))
        # Bo moc o fact_work_calendar khi dung -> 31/05 lot vao ca hai bang
        _ff = bc.fact_filter
        bc.fact_filter = lambda t, f: bc._fact_base(t) if t == "fact_work_calendar" else _ff(t, f)
        try:
            bc.build_db(DJ, "DJVN1")
        finally:
            bc.fact_filter = _ff
        e = bc.check_db(DJ, "DJVN1")
        check("(f) bo moc go-live lich -> SAI %s" % lm_errs(e),
              any("fact_line_work_minutes con 1 dong ngay truoc moc" in x for x in e)
              and any(DIFF in x and "(1:L01:2026-05-31:D001001:12:P3:240.000000" in x for x in lm_errs(e)))
        bc.build_db(DJ, "DJVN1")
        check("(f) dung lai ban that -> sach", lm_errs(bc.check_db(DJ, "DJVN1")) == []
              and rows(DJ) == "1:2026-06-01:D001001:12:240:1:0:false:false")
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
