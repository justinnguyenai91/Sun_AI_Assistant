# -*- coding: utf-8 -*-
"""Ca co tinh lam hong fact_line_workforce (B27c): nguoi truc theo line x ngay, chi so dem, khong cot nguoi.
Moi ca: lam hong (SQL ban sao / hang so / sua tay core) -> --check phai SAI dung loi; dung lai ban that -> sach.

Chay:  python tests/test_build_core_workforce_hong.py   (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung
bien do. Khong dung toi sun_dw, sun_postgres hay _data. Nen chung o _fact_base.py.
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

from _fact_base import (ENV_KEYS, FIXTURE, IMAGE, Clock, Env, docker_ok, insert, logs_of, restore_env, sh,  # noqa: E402
                        start_db)

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
CLOCK = Clock("nen")
CLOCK.install()
blk = CLOCK.blk
n_checks = 0
DJ = "raw_djvn_20260918"
WF = "fact_line_workforce"
CORE97 = "core_97_workforce.sql"
EMP_NULL_LOG = "%d / %d dong raw qua bo loc co i_hr_employee_id NULL"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    CLOCK.count(1)
    if not cond:
        fails += 1
        print("SAI ", name)


def wf_errs(e):
    return [x for x in e if WF in x]


def sql_dir(tmp, name, pairs):
    """Chep moi core_*.sql vao thu muc con cua `tmp` (mkdtemp cua bo), thay tung cap (a, b) trong core_97."""
    d = os.path.join(tmp, "sql_" + name)
    os.makedirs(d)
    for f in bc.sql_files():
        shutil.copy(f, d)
    p = os.path.join(d, CORE97)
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
    tmp = tempfile.mkdtemp(prefix="sun_test_bcw_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check) or not load_djvn(cname):
            return
        E = Env(tmp)
        db = E.db
        q, ins, errs = E.q, E.ins, E.errs
        E.seed_base()
        ins("t_md_line", line_id=2, part_id=1, i_code="L02", i_name="l2", i_state="RUNNING")

        def wf(wid, dbx=db, fac="FAC01", **kw):
            base = dict(i_daily_workforce_info_id=wid, i_work_date="2026-09-17", i_line_id=1, i_line_code=fac,
                        i_shift="D001004", i_hr_employee_id=700, i_employee_info_code="NV700", i_job="lap rap",
                        process_id=10, i_state="RUNNING")
            base.update(kw)
            insert(dbx, "t_md_daily_workforce_info", fac, **base)
        # Nguoi 700 hai ca 12h o line 1 (2 dong, 1 nguoi) VA cung ngay o line 2; 701 o line 1; 702 DELETED o line 1
        wf(20000)
        wf(20001, i_shift="D001005")
        wf(20002, i_hr_employee_id=701, i_employee_info_code="NV701")
        wf(20003, i_line_id=2)
        wf(20004, i_hr_employee_id=702, i_employee_info_code="NV702", i_state="DELETED")
        rows = lambda dbx=db: lr.psql("SELECT coalesce(string_agg(concat_ws(':', line_id, line_code, date, headcount, "  # noqa: E731
                                      "src_rows), ',' ORDER BY line_id, date), '') FROM mes_core.%s" % WF, dbx)[0]
        good = "1:L01:2026-09-17:2:3,2:L02:2026-09-17:1:1"

        blk("(w0)")
        bc.build_db(db, "FAC01")
        e = errs()
        check("(w0) ban that: line x ngay, DISTINCT nguoi, bo DELETED %s" % rows(), rows() == good)
        check("(w0) ban that: --check sach %s" % e, e == [])

        # (w1) bo loc DELETED o CA lan dung LAN phep dem chung cua --check (hang so WF_FILTER hong): sum(src_rows)
        # van khop so dong qua bo loc -> chi phep tinh lai doc lap bat duoc
        blk("(w1)")
        keep = bc.WF_FILTER
        bc.WF_FILTER = "w.i_daily_workforce_info_id IS NOT NULL"
        try:
            bc.build_db(db, "FAC01")
            e = errs()
        finally:
            bc.WF_FILTER = keep
        check("(w1) bo loc DELETED -> doc lap bat (line 1: 3 nguoi / 4 dong) %s" % e,
              any("lech phep tinh lai doc lap" in x and "1 dong chi co o core (1:L01:2026-09-17:3:4:D001004,D001005)" in x for x in wf_errs(e))
              and not any("sum(src_rows)" in x for x in e))
        bc.build_db(db, "FAC01")
        check("(w1) dung lai ban that -> sach", errs() == [] and rows() == good)

        # (w2) dem dong thay vi DISTINCT nguoi: nguoi 700 hai ca -> line 1 thanh 3 "nguoi"
        blk("(w2)")
        d = sql_dir(tmp, "w2", [("count(DISTINCT w.i_hr_employee_id) AS headcount", "count(w.i_hr_employee_id) AS headcount")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = errs()
        check("(w2) dem dong thay DISTINCT -> SAI %s" % e,
              any("lech phep tinh lai doc lap" in x and "(1:L01:2026-09-17:3:3:D001004,D001005)" in x and "(1:L01:2026-09-17:2:3:D001004,D001005)" in x
                  for x in wf_errs(e)))
        bc.build_db(db, "FAC01")
        check("(w2) dung lai ban that -> sach", errs() == [] and rows() == good)

        # (w3) t_md_line trung khoa (raw mat khoa chinh): ban that gom danh muc truoc -> khong nhan dong; noi thang
        # danh muc -> src_rows gap doi ma headcount (DISTINCT) van dung
        blk("(w3)")
        ins("t_md_line", line_id=1, part_id=1, i_code="L01", i_name="l1 lap", i_state="RUNNING")
        bc.build_db(db, "FAC01")
        e = errs()
        check("(w3) danh muc trung, ban that -> nguoi truc khong nhan dong %s / %s" % (rows(), wf_errs(e)),
              rows() == good and wf_errs(e) == [])
        d = sql_dir(tmp, "w3", [("(SELECT line_id, i_factory_code, min(i_code) AS i_code\n"
                                 "           FROM public.t_md_line GROUP BY line_id, i_factory_code) ln", "public.t_md_line ln")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = errs()
        check("(w3) noi thang danh muc trung -> src_rows gap doi, SAI %s" % wf_errs(e),
              any("sum(src_rows) 7 != t_md_daily_workforce_info 4" in x for x in e)
              and any("lech phep tinh lai doc lap" in x and "(1:L01:2026-09-17:2:6:D001004,D001005)" in x for x in wf_errs(e)))
        q("DELETE FROM public.t_md_line WHERE line_id = 1 AND i_name = 'l1 lap'")
        bc.build_db(db, "FAC01")
        check("(w3) bo dong danh muc lap, dung lai -> sach", errs() == [] and rows() == good)

        # (w4) cot ma nguoi lot vao core (ten goc va ten da doi)
        blk("(w4)")
        d = sql_dir(tmp, "w4", [("count(*)                        AS src_rows,",
                                 "count(*) AS src_rows, min(w.i_employee_info_code) AS i_employee_info_code, "
                                 "min(w.i_hr_employee_id) AS employee_id, min(w.i_job) AS \"I_Job \",")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = errs()
        check("(w4) cot ma nguoi / cong viec trong core -> cot cam %s" % e,
              any(x.startswith("cot cam") and "fact_line_workforce.employee_id" in x
                  and "fact_line_workforce.i_employee_info_code" in x and "fact_line_workforce.I_Job " in x for x in e))
        bc.build_db(db, "FAC01")
        check("(w4) dung lai ban that -> sach", errs() == [])
        # (w4b) tester B27c vong 1 (t9): danh tinh nguoi ghi dong (i_usr_log_i / i_usr_log_u) lot vao core
        d = sql_dir(tmp, "w4b", [("count(*)                        AS src_rows,",
                                  "count(*) AS src_rows, min(w.i_usr_log_i) AS i_usr_log_i, "
                                  "min(w.i_usr_log_u) AS i_usr_log_u,")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = errs()
        check("(w4b) i_usr_log_i/u trong core -> cot cam %s" % e,
              any(x.startswith("cot cam") and "fact_line_workforce.i_usr_log_i" in x
                  and "fact_line_workforce.i_usr_log_u" in x for x in e))
        bc.build_db(db, "FAC01")
        check("(w4b) dung lai ban that -> sach", errs() == [])

        # (w5) sua tay core: headcount / src_rows, va chen trung khoa
        blk("(w5)")
        q("UPDATE mes_core.%s SET headcount = headcount + 1 WHERE line_id = 1" % WF)
        q("UPDATE mes_core.%s SET src_rows = 5 WHERE line_id = 2" % WF)
        e = errs()
        check("(w5) sua tay headcount / src_rows -> SAI %s" % wf_errs(e),
              any("lech phep tinh lai doc lap" in x and "2 dong chi co o core" in x and "2 dong chi co o raw" in x
                  for x in wf_errs(e))
              and any("sum(src_rows) 8 != t_md_daily_workforce_info 4" in x for x in e))
        bc.build_db(db, "FAC01")
        q("INSERT INTO mes_core.%s SELECT * FROM mes_core.%s WHERE line_id = 2" % (WF, WF))
        e = errs()
        check("(w5) chen trung (line_id, date) -> SAI %s" % wf_errs(e),
              any("fact_line_workforce trung (line_id, date): 1 dong thua" in x for x in e)
              and any("lech phep tinh lai doc lap" in x and "1 dong chi co o core" in x for x in wf_errs(e)))
        bc.build_db(db, "FAC01")
        check("(w5) dung lai ban that -> sach", errs() == [] and rows() == good)

        # (w6) DJVN: bo moc go-live o lan dung (--check van dung fact_filter that) -> dong 31/05 lot vao core
        blk("(w6)")
        insert(DJ, "t_md_line", "DJVN1", line_id=1, part_id=1, i_code="L01", i_name="l1", i_state="RUNNING")
        wf(21000, DJ, "DJVN1", i_work_date="2026-05-31")
        wf(21001, DJ, "DJVN1", i_work_date="2026-06-01")
        wf(21002, DJ, "DJVN1", i_work_date="2026-06-01", i_hr_employee_id=701)
        bc.build_db(DJ, "DJVN1")
        st = {}
        e = bc.check_db(DJ, "DJVN1", st)
        check("(w6) DJVN ban that: bo 31/05, giu 01/06, --check sach, dem dong bo %s %s" % (rows(DJ), wf_errs(e)),
              rows(DJ) == "1:L01:2026-06-01:2:2" and wf_errs(e) == []
              and (st.get("fact_before_go_live") or {}).get("fact_line_workforce/t_md_daily_workforce_info") == {"2026-05": 1})
        _ff = bc.fact_filter
        bc.fact_filter = lambda t, f: bc._fact_base(t) if t == WF else _ff(t, f)
        try:
            bc.build_db(DJ, "DJVN1")
        finally:
            bc.fact_filter = _ff
        e = bc.check_db(DJ, "DJVN1")
        check("(w6) bo moc go-live -> SAI %s" % wf_errs(e),
              any("fact_line_workforce con 1 dong ngay truoc moc" in x for x in e)
              and any("sum(src_rows) 3 != t_md_daily_workforce_info 2" in x for x in e)
              and any("lech phep tinh lai doc lap" in x and "(1:L01:2026-05-31:1:1:D001004)" in x for x in wf_errs(e)))
        bc.build_db(DJ, "DJVN1")
        check("(w6) dung lai ban that -> sach", wf_errs(bc.check_db(DJ, "DJVN1")) == [] and rows(DJ) == "1:L01:2026-06-01:2:2")

        # (w7) nguoi truc hai line cung ngay phai dem o CA HAI line: giu mot dong moi (nguoi, ngay) -> line 2 mat nguoi
        blk("(w7)")
        check("(w7) ban that: nguoi 700 dem o line 1 va line 2", rows() == good)
        d = sql_dir(tmp, "w7", [("FROM public.t_md_daily_workforce_info w\n",
                                 "FROM (SELECT DISTINCT ON (i_hr_employee_id, i_work_date, i_state) * "
                                 "FROM public.t_md_daily_workforce_info ORDER BY i_hr_employee_id, i_work_date, i_state, "
                                 "i_line_id, i_daily_workforce_info_id) w\n")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = errs()
        check("(w7) mot nguoi chi dem mot line -> line 2 mat, SAI %s / %s" % (rows(), wf_errs(e)),
              "2:L02" not in rows()
              and any("lech phep tinh lai doc lap" in x and "chi co o raw (1:L01:2026-09-17:2:3:D001004,D001005, 2:L02:2026-09-17:1:1:D001004)" in x
                      for x in wf_errs(e)))
        bc.build_db(db, "FAC01")
        check("(w7) dung lai ban that -> sach", errs() == [] and rows() == good)

        # (w8) tester B27c vong 1 (t10): ma nguoi lot qua GIA TRI cot shifts (ten cot hop le) -> phep doc lap so shifts
        blk("(w8)")
        d = sql_dir(tmp, "w8", [("string_agg(DISTINCT w.i_shift, ',' ORDER BY w.i_shift)",
                                 "string_agg(DISTINCT w.i_employee_info_code, ',' ORDER BY w.i_employee_info_code)")])
        bc.build_db(db, "FAC01", sql_dir=d)
        leak = q("SELECT shifts FROM mes_core.%s WHERE line_id = 1" % WF)
        e = errs()
        check("(w8) shifts chua ma nguoi %s -> SAI %s" % (leak, wf_errs(e)),
              leak == ["NV700,NV701"]
              and any("lech phep tinh lai doc lap" in x and "chi co o core (1:L01:2026-09-17:2:3:NV700,NV701, " in x
                      for x in wf_errs(e)))
        bc.build_db(db, "FAC01")
        check("(w8) dung lai ban that -> sach", errs() == [] and rows() == good)
        # sua tay mot ca trong core cung phai bi bat
        q("UPDATE mes_core.%s SET shifts = 'D001004' WHERE line_id = 1" % WF)
        e = errs()
        check("(w8) sua tay shifts -> SAI %s" % wf_errs(e),
              any("lech phep tinh lai doc lap" in x and "(1:L01:2026-09-17:2:3:D001004)" in x for x in wf_errs(e)))
        bc.build_db(db, "FAC01")

        # (w9) tester B27c vong 1 (t12): line_code sai — SQL lay hang so / sua tay core
        blk("(w9)")
        d = sql_dir(tmp, "w9", [("min(ln.i_code)                  AS line_code", "'SAI'::varchar AS line_code")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = errs()
        check("(w9) line_code 'SAI' trong SQL -> SAI %s" % wf_errs(e),
              any("lech phep tinh lai doc lap" in x and "2 dong chi co o core" in x and "(1:SAI:2026-09-17" in x
                  for x in wf_errs(e)))
        bc.build_db(db, "FAC01")
        check("(w9) dung lai ban that -> sach", errs() == [] and rows() == good)
        q("UPDATE mes_core.%s SET line_code = 'L01' WHERE line_id = 2" % WF)
        e = errs()
        check("(w9) sua tay line_code line 2 -> SAI %s" % wf_errs(e),
              any("lech phep tinh lai doc lap" in x and "(2:L01:2026-09-17:1:1:D001004)" in x for x in wf_errs(e)))
        bc.build_db(db, "FAC01")
        check("(w9) dung lai ban that -> sach", errs() == [] and rows() == good)

        # (w10) B27e: dong nguoi truc thieu i_hr_employee_id -> count(DISTINCT) bo qua, headcount thap di am tham. Hai
        # ben cung bo nen --check van sach; chi LOG so dong (ca sach in 0). Dong DELETED thieu nguoi khong duoc dem.
        blk("(w10)")
        st = {}
        e, lg = logs_of(lambda: bc.check_db(db, "FAC01", st))
        check("(w10) sach -> log 0 dong thieu nguoi %s" % [x for x in lg if "i_hr_employee_id" in x],
              any(EMP_NULL_LOG % (0, 4) in x for x in lg) and st.get("wf_employee_null") == (0, 4))
        wf(20005, i_hr_employee_id=None, i_employee_info_code=None)
        wf(20006, i_hr_employee_id=None, i_employee_info_code=None, i_state="DELETED")
        bc.build_db(db, "FAC01")
        st = {}
        e, lg = logs_of(lambda: bc.check_db(db, "FAC01", st))
        check("(w10) 1 dong thieu nguoi -> log 1/5, headcount khong doi, khong SAI %s / %s / %s"
              % (rows(), wf_errs(e), [x for x in lg if "i_hr_employee_id" in x]),
              rows() == "1:L01:2026-09-17:2:4,2:L02:2026-09-17:1:1" and wf_errs(e) == []
              and any(EMP_NULL_LOG % (1, 5) in x for x in lg) and st.get("wf_employee_null") == (1, 5))
        q("DELETE FROM public.t_md_daily_workforce_info WHERE i_daily_workforce_info_id IN (20005, 20006)")
        bc.build_db(db, "FAC01")
        check("(w10) bo dong thieu nguoi, dung lai -> sach", errs() == [] and rows() == good)

        # (w11) tester B27e: nguoi NULL o line x ngay chi co minh no (headcount 0, src_rows 1, doc lap khop); bang raw
        # qua loc rong (0 / 0, khong vang loi); DJVN: dong NULL truoc moc 31/05 KHONG dem, 01/06 dem.
        blk("(w11)")
        wf(20007, i_line_id=2, i_work_date="2026-09-18", i_hr_employee_id=None, i_employee_info_code=None)
        bc.build_db(db, "FAC01")
        st = {}
        e, lg = logs_of(lambda: bc.check_db(db, "FAC01", st))
        check("(w11) line x ngay chi co nguoi NULL -> 0 nguoi / 1 dong, log 1/5, khong SAI %s / %s / %s"
              % (rows(), wf_errs(e), [x for x in lg if "i_hr_employee_id" in x]),
              rows() == good + ",2:L02:2026-09-18:0:1" and wf_errs(e) == []
              and any(EMP_NULL_LOG % (1, 5) in x for x in lg) and st.get("wf_employee_null") == (1, 5))
        q("DELETE FROM public.t_md_daily_workforce_info WHERE i_daily_workforce_info_id = 20007")
        q("UPDATE public.t_md_daily_workforce_info SET i_state = 'DELETED' WHERE i_daily_workforce_info_id IN "
          "(20000, 20001, 20002, 20003)")
        bc.build_db(db, "FAC01")
        st = {}
        try:
            e, lg = logs_of(lambda: bc.check_db(db, "FAC01", st))
            boom = None
        except Exception as ex:  # noqa: BLE001
            e, lg, boom = [], [], ex
        check("(w11) raw qua loc rong -> log 0 / 0, khong vang loi %s / %s / %s"
              % (boom, wf_errs(e), [x for x in lg if "i_hr_employee_id" in x]),
              boom is None and any(EMP_NULL_LOG % (0, 0) in x for x in lg) and st.get("wf_employee_null") == (0, 0))
        q("UPDATE public.t_md_daily_workforce_info SET i_state = 'RUNNING' WHERE i_daily_workforce_info_id IN "
          "(20000, 20001, 20002, 20003)")
        bc.build_db(db, "FAC01")
        check("(w11) FAC01 dung lai -> sach", errs() == [] and rows() == good)
        wf(21003, DJ, "DJVN1", i_work_date="2026-05-31", i_hr_employee_id=None, i_employee_info_code=None)
        bc.build_db(DJ, "DJVN1")
        st = {}
        e, lg = logs_of(lambda: bc.check_db(DJ, "DJVN1", st))
        check("(w11) DJVN NULL truoc moc 31/05 -> log 0/2 %s / %s" % (wf_errs(e), [x for x in lg if "i_hr_employee_id" in x]),
              wf_errs(e) == [] and any(EMP_NULL_LOG % (0, 2) in x for x in lg) and st.get("wf_employee_null") == (0, 2))
        wf(21004, DJ, "DJVN1", i_work_date="2026-06-01", i_hr_employee_id=None, i_employee_info_code=None)
        bc.build_db(DJ, "DJVN1")
        st = {}
        e, lg = logs_of(lambda: bc.check_db(DJ, "DJVN1", st))
        check("(w11) DJVN NULL 01/06 -> log 1/3, headcount 2 %s / %s / %s"
              % (rows(DJ), wf_errs(e), [x for x in lg if "i_hr_employee_id" in x]),
              rows(DJ) == "1:L01:2026-06-01:2:3" and wf_errs(e) == []
              and any(EMP_NULL_LOG % (1, 3) in x for x in lg) and st.get("wf_employee_null") == (1, 3))
        lr.psql("DELETE FROM public.t_md_daily_workforce_info WHERE i_daily_workforce_info_id IN (21003, 21004)", DJ)
        bc.build_db(DJ, "DJVN1")
        check("(w11) DJVN dung lai -> sach", wf_errs(bc.check_db(DJ, "DJVN1")) == [] and rows(DJ) == "1:L01:2026-06-01:2:2")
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
