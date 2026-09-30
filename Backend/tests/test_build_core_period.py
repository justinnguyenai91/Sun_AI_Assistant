# -*- coding: utf-8 -*-
"""B09a (chu SP 30/09): dim_period — ky dong so tu t_period_closing + t_md_period_closing.

Ca: (s) tinh: dim_period trong DIM_TABLES (khong DIM_SOURCE), phep tinh lai doc lap khong dung PERIOD_FILTER /
period_filter, core_12 khong loc id; (a) FAC01 (INVENTORY id 1): chi ky DONE khong DELETED, gio VN = UTC + 7, --check
sach; (b) DJVN1 (INVENTORY id 5): loai lay tu join (id, nha may), ky 2026-05 bi moc go-live cat va duoc dem; (c) dot bien
build (loc id=1, bo DONE, bo DELETED, bo moc go-live, bo +7 gio) -> --check SAI; (d) sua tay core (trung khoa, thang sai
dang, start >= end, mat loai) -> --check SAI; (e) ky khong lien nhau chi log, khong SAI.

Chay:  python tests/test_build_core_period.py   (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do. Khong dung toi sun_dw, sun_postgres
hay _data. Nen chung o _fact_base.py.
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

from _fact_base import DB, ENV_KEYS, FIXTURE, docker_ok, insert, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
DJ = "raw_djvn_20260918"
TYPES = ("INVENTORY", "PRODUCTION", "PURCHASE", "MATERIAL")


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def perr(errs):
    return [x for x in errs if "dim_period" in x]


# --------------------------------------------------------------------------- (s) tinh, khong can docker
check("(s) dim_period trong DIM_TABLES / ALL_TABLES, khong trong DIM_SOURCE",
      bc.PERIOD_TABLE == "dim_period" and "dim_period" in bc.DIM_TABLES and "dim_period" in bc.ALL_TABLES
      and "dim_period" not in bc.DIM_SOURCE)
check("(s) FAC01 khong moc -> period_filter = PERIOD_FILTER", bc.period_filter("FAC01") == bc.PERIOD_FILTER)
check("(s) DJVN1 period_filter cat thang < 2026-06 %s" % bc.period_filter("DJVN1"),
      "p.month < '2026-06'" in bc.period_filter("DJVN1") and bc.MONTH_RX in bc.period_filter("DJVN1"))
check("(s) PERIOD_FILTER loc DONE va DELETED", "p.status = 'DONE'" in bc.PERIOD_FILTER
      and "p.i_state <> 'DELETED'" in bc.PERIOD_FILTER)
_names = set(bc._period_keys_sql.__code__.co_names) | set(bc._check_period.__code__.co_names)
check("(s) kiem doc lap khong dung PERIOD_FILTER / period_filter / STATE_LIVE",
      not {"PERIOD_FILTER", "period_filter", "STATE_LIVE"} & _names)
with open(os.path.join(bc.SQL_DIR, "core_12_period.sql"), encoding="utf-8") as _f:
    _sql = _f.read()
_code = "\n".join(ln.split("--", 1)[0] for ln in _sql.splitlines())
check("(s) core_12 noi loai theo (id, nha may), khong loc id, LEFT JOIN, WHERE :period_filter",
      "m.i_factory_code = p.i_period_closing_item_factory_code" in _code and "= 1" not in _code
      and "= 5" not in _code and "LEFT JOIN public.t_md_period_closing" in _code and "WHERE :period_filter" in _code)
_ks = bc._period_keys_sql("DJVN1")
check("(s) phep doc lap: gio VN bang AT TIME ZONE, moc viet tay", "Asia/Ho_Chi_Minh" in _ks
      and "interval" not in _ks and "'2026-06'" in _ks)


def seed_md(db, fac, first):
    for i, ty in enumerate(TYPES):
        insert(db, "t_md_period_closing", fac, i_period_closing_item_id=first + i, i_item=ty, i_rank=i + 1,
               i_type=ty, i_state="RUNNING")


def pc(db, fac, pid, item, month, start, end, status="DONE", state="RUNNING", run=1):
    insert(db, "t_period_closing", fac, period_closing_id=pid, i_period_closing_item_id=item, month=month,
           start_time=start, process_time=end, status=status, i_state=state, number_of_run=run,
           i_type="KHONG_DUNG", item="x", process="RE-RUN")


def ids(db):
    return lr.psql("SELECT coalesce(string_agg(src_id::text, ',' ORDER BY src_id), '') FROM mes_core.dim_period", db)[0]


def sql_mutant(old, new, db, fac):
    """Dung lai tu ban sao SQL da thay `old` -> `new` trong core_12, tra loi dim_period cua --check."""
    sd = tempfile.mkdtemp(prefix="sun_test_b09a_sql_")
    try:
        sub = os.path.join(sd, "sql")
        shutil.copytree(bc.SQL_DIR, sub)
        p = os.path.join(sub, "core_12_period.sql")
        with open(p, encoding="utf-8") as f:
            s = f.read()
        check("(c) tim thay chuoi dot bien %r" % old, old in s)
        with open(p, "w", encoding="utf-8") as f:
            f.write(s.replace(old, new))
        bc.build_db(db, fac, sql_dir=sub)
        return perr(bc.check_db(db, fac))
    finally:
        shutil.rmtree(sd, ignore_errors=True)


def clean(db, fac, tag):
    bc.build_db(db, fac)
    e = perr(bc.check_db(db, fac))
    check("%s dung lai that -> sach %s" % (tag, e), not e)


def main():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        # ---- FAC01: INVENTORY id 1
        seed_md(DB, "FAC01", 1)
        pc(DB, "FAC01", 101, 1, "2026-06", "2026-05-30 15:11:35", "2026-06-30 09:11:01")
        pc(DB, "FAC01", 102, 1, "2026-07", "2026-06-30 09:11:01", "2026-07-31 09:03:54", run=2)
        pc(DB, "FAC01", 103, 2, "2026-07", "2026-06-30 09:00:00", "2026-07-31 08:00:00")
        pc(DB, "FAC01", 104, 1, "2026-08", "2026-07-31 09:03:54", "2026-08-29 07:00:00", state="DELETED")
        pc(DB, "FAC01", 105, 1, "2026-08", "2026-07-31 09:03:54", "2026-08-29 08:00:00", status="RUNNING")
        pc(DB, "FAC01", 106, 1, "2026-08", "2026-07-31 09:03:54", "2026-08-30 07:44:39")
        bc.build_db(DB, "FAC01")
        check("(a) FAC01 chi ky DONE khong DELETED: %s" % ids(DB), ids(DB) == "101,102,103,106")
        r = lr.psql("SELECT closing_type || '|' || month || '|' || start_utc || '|' || end_utc || '|' || start_vn "
                    "|| '|' || end_vn || '|' || number_of_run FROM mes_core.dim_period WHERE src_id = 102", DB)
        check("(a) dong 102: loai INVENTORY, gio VN = UTC + 7 %s" % r,
              r == ["INVENTORY|2026-07|2026-06-30 09:11:01|2026-07-31 09:03:54|2026-06-30 16:11:01|"
                    "2026-07-31 16:03:54|2"])
        check("(a) 103 loai PRODUCTION (tu danh muc, khong tu i_type cua ky)",
              lr.psql("SELECT closing_type FROM mes_core.dim_period WHERE src_id = 103", DB) == ["PRODUCTION"])
        st = {}
        e = bc.check_db(DB, "FAC01", st)
        check("(a) --check FAC01 sach %s" % e, not e)
        check("(a) stats INVENTORY 3 ky 2026-06..2026-08 %s" % st.get("period_by_type"),
              (st.get("period_by_type") or {}).get("INVENTORY") == (3, "2026-06", "2026-08")
              and st.get("period_rows") == 4 and st.get("period_key_diff") == (0, 0)
              and st.get("period_gaps") == [] and st.get("period_before_go_live") == {})

        # ---- DJVN1: INVENTORY id 5, ky 2026-05 truoc moc
        lr.psql("CREATE DATABASE %s" % DJ)
        with open(FIXTURE, "r", encoding="utf-8") as f:
            schema = f.read()
        r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", DJ, "-X", "-q", "-v", "ON_ERROR_STOP=1",
                "-f", "-"], input=schema, stdin=None)
        check("(b) nap fixture DJVN: %s" % r.stderr.strip()[-300:], r.returncode == 0)
        seed_md(DJ, "DJVN1", 5)
        pc(DJ, "DJVN1", 201, 5, "2026-05", "2026-05-01 00:00:00", "2026-05-31 06:46:40", run=9)
        pc(DJ, "DJVN1", 202, 5, "2026-06", "2026-05-31 06:46:40", "2026-06-30 13:48:17")
        pc(DJ, "DJVN1", 203, 5, "2026-07", "2026-06-30 13:48:17", "2026-07-31 10:17:17")
        pc(DJ, "DJVN1", 204, 6, "2026-06", "2026-05-31 06:00:00", "2026-06-30 13:00:00")
        bc.build_db(DJ, "DJVN1")
        check("(b) DJVN1 bo 2026-05 (moc go-live): %s" % ids(DJ), ids(DJ) == "202,203,204")
        check("(b) id 5 la INVENTORY, id 6 la PRODUCTION",
              lr.psql("SELECT string_agg(src_id || ':' || closing_type, ',' ORDER BY src_id) FROM mes_core.dim_period",
                      DJ) == ["202:INVENTORY,203:INVENTORY,204:PRODUCTION"])
        st = {}
        e = bc.check_db(DJ, "DJVN1", st)
        check("(b) --check DJVN1 khong loi dim_period %s" % perr(e), not perr(e))
        check("(b) dem 1 ky bi moc cat (2026-05) %s" % st.get("period_before_go_live"),
              st.get("period_before_go_live") == {"2026-05": 1})
        check("(b) INVENTORY DJVN 2 ky %s" % st.get("period_by_type"),
              (st.get("period_by_type") or {}).get("INVENTORY") == (2, "2026-06", "2026-07"))

        # ---- (c) dot bien build
        real_filter, real_pf = bc.PERIOD_FILTER, bc.period_filter
        try:
            # c1: lay INVENTORY bang id=1 (dung cho TMS, sai cho DJVN id 5)
            bc.PERIOD_FILTER = real_filter + " AND p.i_period_closing_item_id = 1"
            bc.build_db(DJ, "DJVN1")
            e = perr(bc.check_db(DJ, "DJVN1"))
            check("(c1) loc ky theo id=1 -> DJVN mat ca 3 ky, --check SAI %s" % e,
                  any("lech phep tinh lai doc lap" in x and "3 dong chi co o raw" in x for x in e))
            bc.PERIOD_FILTER = real_filter
            e = sql_mutant("AND m.i_factory_code = p.i_period_closing_item_factory_code",
                           "AND m.i_factory_code = p.i_period_closing_item_factory_code AND m.i_period_closing_item_id = 1",
                           DJ, "DJVN1")
            check("(c1b) noi loai chi voi id=1 -> DJVN mat loai, --check SAI %s" % e,
                  any("khong noi duoc loai" in x and "3 ky" in x for x in e)
                  and any("lech phep tinh lai doc lap" in x for x in e))
            # c2: bo loc DONE -> 105 (RUNNING) vao core
            bc.PERIOD_FILTER = "p.i_state <> 'DELETED'"
            bc.build_db(DB, "FAC01")
            e = perr(bc.check_db(DB, "FAC01"))
            check("(c2) bo loc DONE -> --check SAI (105 chi o core, trung 2026-08) %s" % e,
                  any("1 dong chi co o core (105:" in x for x in e) and any("trung" in x for x in e))
            # c3: bo loc DELETED -> 104 vao core
            bc.PERIOD_FILTER = "p.status = 'DONE'"
            bc.build_db(DB, "FAC01")
            e = perr(bc.check_db(DB, "FAC01"))
            check("(c3) bo loc DELETED -> --check SAI (104 chi o core) %s" % e,
                  any("1 dong chi co o core (104:" in x for x in e))
            bc.PERIOD_FILTER = real_filter
            # c4: bo cat go-live -> 201 vao core DJVN
            bc.period_filter = lambda factory: bc.PERIOD_FILTER
            bc.build_db(DJ, "DJVN1")
            e = perr(bc.check_db(DJ, "DJVN1"))
            check("(c4) bo cat go-live -> --check SAI (201 chi o core) %s" % e,
                  any("1 dong chi co o core (201:" in x for x in e))
        finally:
            bc.PERIOD_FILTER, bc.period_filter = real_filter, real_pf
        clean(DJ, "DJVN1", "(c)")
        # c5: bo +7 gio -> gio VN sai
        e = sql_mutant("p.start_time + interval '7 hours'", "p.start_time", DB, "FAC01")
        check("(c5) start_vn khong cong 7 gio -> --check SAI %s" % e,
              any("4 dong chi co o core" in x for x in e))
        clean(DB, "FAC01", "(c5)")

        # ---- (d) sua tay core
        q = lambda s: lr.psql(s, DB)  # noqa: E731
        q("INSERT INTO mes_core.dim_period SELECT * FROM mes_core.dim_period WHERE src_id = 102")
        e = perr(bc.check_db(DB, "FAC01"))
        check("(d1) nhan doi dong -> trung (factory, loai, thang) + lech %s" % e,
              any("trung (factory, closing_type, month): 1 nhom (INVENTORY:2026-07 x2)" in x for x in e)
              and any("1 dong chi co o core" in x for x in e))
        clean(DB, "FAC01", "(d1)")
        q("UPDATE mes_core.dim_period SET month = '2026-7' WHERE src_id = 102")
        e = perr(bc.check_db(DB, "FAC01"))
        check("(d2) month '2026-7' -> SAI MONTH_RX %s" % e, any("1 ky month sai dang YYYY-MM (src_id 102)" in x for x in e))
        clean(DB, "FAC01", "(d2)")
        q("UPDATE mes_core.dim_period SET end_utc = start_utc WHERE src_id = 101")
        e = perr(bc.check_db(DB, "FAC01"))
        check("(d3) end_utc = start_utc -> SAI %s" % e, any("start_utc >= end_utc (src_id 101)" in x for x in e))
        clean(DB, "FAC01", "(d3)")
        q("UPDATE mes_core.dim_period SET closing_type = NULL WHERE src_id = 103")
        e = perr(bc.check_db(DB, "FAC01"))
        check("(d4) mat loai -> SAI %s" % e, any("khong noi duoc loai ky t_md_period_closing (src_id 103)" in x for x in e))
        clean(DB, "FAC01", "(d4)")
        # d5: kieu cot sai -> bao kieu, khong vang loi psql
        q("ALTER TABLE mes_core.dim_period ALTER COLUMN end_utc TYPE text")
        try:
            e = perr(bc.check_db(DB, "FAC01"))
        except bc.CoreError as ex:
            e = ["VANG LOI %s" % str(ex)[-200:]]
        check("(d5) end_utc thanh text -> bao kieu %s" % e, any("dim_period.end_utc kieu text" in x for x in e))
        clean(DB, "FAC01", "(d5)")

        # ---- (e) ky khong lien nhau: so MES -> chi log
        lr.psql("UPDATE public.t_period_closing SET start_time = '2026-07-01 00:00:00' WHERE period_closing_id = 203", DJ)
        # MATERIAL (Actual Costing, id 8) chong ky nhu DJVN that 29/09: ky 06 dong 08-07, ky 07 mo tu 07-23 -> binh
        # thuong (chu SP 30/09), khong duoc dem la dut ky
        pc(DJ, "DJVN1", 205, 8, "2026-06", "2026-05-31 08:16:24", "2026-08-07 07:19:01")
        pc(DJ, "DJVN1", 206, 8, "2026-07", "2026-07-23 08:11:10", "2026-08-13 02:16:44")
        bc.build_db(DJ, "DJVN1")
        st = {}
        e = perr(bc.check_db(DJ, "DJVN1", st))
        check("(e) ky khong lien nhau -> khong SAI, chi dem %s / %s" % (e, st.get("period_gaps")),
              not e and st.get("period_gaps") == ["INVENTORY:2026-06->2026-07"])
        check("(e) MATERIAL chong ky khong bi do dut ky %s" % st.get("period_gaps"),
              (st.get("period_by_type") or {}).get("MATERIAL") == (2, "2026-06", "2026-07")
              and not any(g.startswith("MATERIAL:") for g in st.get("period_gaps") or []))
    finally:
        sh(["docker", "rm", "-f", "-v", cname])
        restore_env(saved)


if docker_ok():
    main()
else:
    check("docker / image %s khong co" % "sun-postgres", False)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
