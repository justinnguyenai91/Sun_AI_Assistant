# -*- coding: utf-8 -*-
"""B09a — ca co tinh lam hong cua sun-tester (dim_period, load_raw hai bang ky dong so).

Phan 1 (fixture, container tam): process_time NULL, hai dong cung thang khac loai, md thieu loai / khong co dong md,
ranh gioi gio UTC 16:59:59 / 17:00:00 (qua ngay / qua thang VN), ranh gioi nam 31/12 -> 01/01, thang dau go-live DJVN
(2026-06 giu, 2026-05 cat, '2026-5' / NULL di qua cho --check bat), ky tro sang loai cua nha may khac.
Phan 2 (chi khi co backup that, mount CHI DOC vao container tam): load_raw.run chi hai bang B09a tu dump DJVN
(bo 112 dong FAC01), tables_sig: cung chu ky -> da_co, doi chu ky -> nap lai; dung dim_period tu raw that.

Chay:  python tests/test_b09a_tester.py   (tu thu muc Backend). Khong goi Groq / MES. Khong dung sun_dw / _data (chi
mount thu muc backup read-only vao container tam). Thu muc tam bang tempfile.mkdtemp, xoa dung bien do.
"""
import io
import json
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

from _fact_base import DB, ENV_KEYS, FIXTURE, IMAGE, docker_ok, insert, restore_env, sh, start_db, wait_container  # noqa: E402,E501

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
DJ = "raw_djvn_20260918"
TYPES = ("INVENTORY", "PRODUCTION", "PURCHASE", "MATERIAL")
BACKUPS = os.getenv("SUN_TEST_BACKUPS", "").strip() or "/home/sun_agent/sun/_data/backups"  # chi doc (mount :ro)
DJ_FILE = "DJVN_backup_2026-09-29_2230.sql"
B09A = ["t_period_closing", "t_md_period_closing"]


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    print(("OK   " if cond else "SAI  ") + name)
    if not cond:
        fails += 1


def perr(errs):
    return [x for x in errs if "dim_period" in x]


def seed_md(db, fac, first):
    for i, ty in enumerate(TYPES):
        insert(db, "t_md_period_closing", fac, i_period_closing_item_id=first + i, i_item=ty, i_rank=i + 1,
               i_type=ty, i_state="RUNNING")


def pc(db, fac, pid, item, month, start, end, status="DONE", state="RUNNING", run=1, item_fac=None):
    kw = dict(period_closing_id=pid, i_period_closing_item_id=item, month=month, start_time=start,
              process_time=end, status=status, i_state=state, number_of_run=run)
    if item_fac is not None:
        kw["i_period_closing_item_factory_code"] = item_fac
    insert(db, "t_period_closing", fac, **kw)


def q(db, s):
    return lr.psql(s, db)


def row(db, pid):
    return q(db, "SELECT coalesce(closing_type,'<NULL>') || '|' || coalesce(month,'<NULL>') || '|' || "
                 "coalesce(start_utc::text,'<NULL>') || '|' || coalesce(end_utc::text,'<NULL>') || '|' || "
                 "coalesce(start_vn::text,'<NULL>') || '|' || coalesce(end_vn::text,'<NULL>') "
                 "FROM mes_core.dim_period WHERE src_id = %d" % pid)


def reset(db):
    q(db, "TRUNCATE public.t_period_closing, public.t_md_period_closing")


def part1(cname):
    # ---------------------------------------------------------------- FAC01
    seed_md(DB, "FAC01", 1)
    # 1. process_time NULL tren ky DONE -> phai o lai core (khong mat am tham) va --check SAI ranh gioi
    pc(DB, "FAC01", 301, 1, "2026-06", "2026-05-30 09:00:00", None)
    bc.build_db(DB, "FAC01")
    check("(t1) ky DONE process_time NULL van o core %s" % row(DB, 301),
          row(DB, 301) == ["INVENTORY|2026-06|2026-05-30 09:00:00|<NULL>|2026-05-30 16:00:00|<NULL>"])
    e = perr(bc.check_db(DB, "FAC01"))
    check("(t1) --check SAI thieu ranh gioi, KHONG lech doc lap %s" % e,
          any("thieu ranh gioi" in x and "301" in x for x in e) and not any("lech phep tinh lai" in x for x in e))
    # 1b. start_time NULL
    reset(DB)
    seed_md(DB, "FAC01", 1)
    pc(DB, "FAC01", 302, 1, "2026-06", None, "2026-06-30 09:00:00")
    bc.build_db(DB, "FAC01")
    e = perr(bc.check_db(DB, "FAC01"))
    check("(t1b) start_time NULL -> SAI thieu ranh gioi %s" % e, any("thieu ranh gioi" in x and "302" in x for x in e))

    # 2. hai dong cung thang khac loai -> ca hai giu, khong 'trung'
    reset(DB)
    seed_md(DB, "FAC01", 1)
    for pid, it in ((311, 1), (312, 2), (313, 3), (314, 4)):
        pc(DB, "FAC01", pid, it, "2026-07", "2026-06-30 09:00:00", "2026-07-31 09:00:00")
    bc.build_db(DB, "FAC01")
    st = {}
    e = perr(bc.check_db(DB, "FAC01", st))
    check("(t2) 4 loai cung 2026-07 -> 4 dong, --check sach %s %s" % (e, st.get("period_by_type")),
          not e and st.get("period_rows") == 4 and all((st.get("period_by_type") or {}).get(t, (0,))[0] == 1
                                                       for t in TYPES))
    # 2b. hai dong DONE cung thang CUNG loai (dong lai lan 2 ma MES khong xoa dong cu) -> SAI trung
    pc(DB, "FAC01", 315, 1, "2026-07", "2026-06-30 09:00:00", "2026-07-31 10:00:00", run=2)
    bc.build_db(DB, "FAC01")
    e = perr(bc.check_db(DB, "FAC01"))
    check("(t2b) hai ky DONE INVENTORY 2026-07 -> SAI trung %s" % e,
          any("trung (factory, closing_type, month): 1 nhom (INVENTORY:2026-07 x2)" in x for x in e))

    # 3. md thieu loai
    reset(DB)
    seed_md(DB, "FAC01", 1)
    q(DB, "UPDATE public.t_md_period_closing SET i_type = NULL WHERE i_period_closing_item_id = 2")
    pc(DB, "FAC01", 321, 2, "2026-07", "2026-06-30 09:00:00", "2026-07-31 09:00:00")
    bc.build_db(DB, "FAC01")
    e = perr(bc.check_db(DB, "FAC01"))
    check("(t3) md i_type NULL -> SAI khong noi duoc loai %s" % e,
          any("khong noi duoc loai" in x and "321" in x for x in e))
    # 3b. ky tro id khong co trong md
    pc(DB, "FAC01", 322, 99, "2026-07", "2026-06-30 09:00:00", "2026-07-31 09:00:00")
    bc.build_db(DB, "FAC01")
    e = perr(bc.check_db(DB, "FAC01"))
    check("(t3b) ky tro id 99 khong co md -> van o core, SAI %s" % e,
          row(DB, 322) and any("khong noi duoc loai" in x and "322" in x for x in e))
    # 3c. md trong rong
    q(DB, "TRUNCATE public.t_md_period_closing")
    bc.build_db(DB, "FAC01")
    e = perr(bc.check_db(DB, "FAC01"))
    check("(t3c) md rong -> SAI ca 2 ky %s" % e, any("2 ky khong noi duoc loai" in x for x in e))
    # 3d. ky tro loai cua nha may KHAC (id 1 nhung item_factory DJVN1) -> khong lay nham INVENTORY cua FAC01
    reset(DB)
    seed_md(DB, "FAC01", 1)
    pc(DB, "FAC01", 323, 1, "2026-07", "2026-06-30 09:00:00", "2026-07-31 09:00:00", item_fac="DJVN1")
    bc.build_db(DB, "FAC01")
    e = perr(bc.check_db(DB, "FAC01"))
    check("(t3d) item_factory khac -> closing_type NULL + SAI %s %s" % (row(DB, 323), e),
          row(DB, 323)[0].startswith("<NULL>|") and any("khong noi duoc loai" in x for x in e))
    # 3e. md bang trong + t_period_closing trong -> dim_period 0 dong, --check sach
    reset(DB)
    bc.build_db(DB, "FAC01")
    st = {}
    e = perr(bc.check_db(DB, "FAC01", st))
    check("(t3e) hai bang trong -> 0 ky, --check sach %s" % e, not e and st.get("period_rows") == 0)

    # 4. ranh gioi gio UTC 16:59:59 / 17:00:00
    seed_md(DB, "FAC01", 1)
    pc(DB, "FAC01", 331, 1, "2026-06", "2026-05-31 16:59:59", "2026-06-30 17:00:00")
    pc(DB, "FAC01", 332, 1, "2026-07", "2026-06-30 17:00:00", "2026-07-31 16:59:59")
    pc(DB, "FAC01", 333, 1, "2026-12", "2026-11-30 17:00:00", "2026-12-31 17:00:00")
    pc(DB, "FAC01", 334, 1, "2027-01", "2026-12-31 17:00:00", "2027-01-31 16:59:59.999")
    bc.build_db(DB, "FAC01")
    check("(t4) 16:59:59 -> 23:59:59 cung ngay; 17:00 -> 00:00 hom sau (qua thang) %s" % row(DB, 331),
          row(DB, 331) == ["INVENTORY|2026-06|2026-05-31 16:59:59|2026-06-30 17:00:00|2026-05-31 23:59:59|"
                           "2026-07-01 00:00:00"])
    check("(t4) 332 %s" % row(DB, 332),
          row(DB, 332) == ["INVENTORY|2026-07|2026-06-30 17:00:00|2026-07-31 16:59:59|2026-07-01 00:00:00|"
                           "2026-07-31 23:59:59"])
    check("(t4) 31/12 17:00 UTC -> 01/01 nam sau gio VN %s" % row(DB, 333),
          row(DB, 333) == ["INVENTORY|2026-12|2026-11-30 17:00:00|2026-12-31 17:00:00|2026-12-01 00:00:00|"
                           "2027-01-01 00:00:00"])
    check("(t4) mili giay giu nguyen %s" % row(DB, 334), row(DB, 334) and row(DB, 334)[0].endswith("23:59:59.999"))
    st = {}
    e = perr(bc.check_db(DB, "FAC01", st))
    check("(t4) --check sach, ky lien nhau qua nam (2026-12 -> 2027-01 khong phai gap) %s %s"
          % (e, st.get("period_gaps")),
          not e and st.get("period_gaps") == ["INVENTORY:2026-07->2026-12"])

    # ---------------------------------------------------------------- DJVN1: thang dau go-live
    lr.psql("CREATE DATABASE %s" % DJ)
    with open(FIXTURE, "r", encoding="utf-8") as f:
        schema = f.read()
    r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", DJ, "-X", "-q", "-v", "ON_ERROR_STOP=1",
            "-f", "-"], input=schema, stdin=None)
    check("(t5) nap fixture DJVN", r.returncode == 0)
    seed_md(DJ, "DJVN1", 5)
    pc(DJ, "DJVN1", 501, 5, "2026-05", "2026-04-30 17:00:00", "2026-05-31 16:59:59")   # truoc moc -> cat
    pc(DJ, "DJVN1", 502, 5, "2026-06", "2026-05-31 16:59:59", "2026-06-30 17:00:00")   # thang dau -> giu
    pc(DJ, "DJVN1", 503, 6, "2025-12", "2025-11-30 17:00:00", "2025-12-31 17:00:00")   # nam truoc -> cat
    pc(DJ, "DJVN1", 504, 7, "2026-06", "2026-05-31 00:00:00", "2026-06-30 00:00:00")
    bc.build_db(DJ, "DJVN1")
    ids = q(DJ, "SELECT coalesce(string_agg(src_id::text, ',' ORDER BY src_id), '') FROM mes_core.dim_period")[0]
    check("(t5) DJVN giu 2026-06 (502, 504), cat 2026-05 va 2025-12: %s" % ids, ids == "502,504")
    st = {}
    e = perr(bc.check_db(DJ, "DJVN1", st))
    check("(t5) --check sach, dem cat %s %s" % (e, st.get("period_before_go_live")),
          not e and st.get("period_before_go_live") == {"2025-12": 1, "2026-05": 1})
    # thang sai dang / NULL truoc moc: khong bi moc nuot -> --check bat
    pc(DJ, "DJVN1", 505, 5, "2026-5", "2026-04-30 17:00:00", "2026-05-31 16:00:00")
    pc(DJ, "DJVN1", 506, 6, None, "2026-04-30 17:00:00", "2026-05-31 16:00:00")
    bc.build_db(DJ, "DJVN1")
    e = perr(bc.check_db(DJ, "DJVN1"))
    check("(t5b) month '2026-5' va NULL o lai core -> SAI MONTH_RX, khong lech doc lap %s" % e,
          any("2 ky month sai dang" in x for x in e) and not any("lech phep tinh lai" in x for x in e))
    # ky TMS lot vao DB DJVN (loc nha may cua load_raw hong) -> --check phai bat
    q(DJ, "DELETE FROM public.t_period_closing WHERE period_closing_id IN (505, 506)")
    seed_md(DJ, "FAC01", 1)
    pc(DJ, "FAC01", 507, 1, "2026-07", "2026-06-30 09:00:00", "2026-07-31 09:00:00")
    bc.build_db(DJ, "DJVN1")
    e = perr(bc.check_db(DJ, "DJVN1"))
    check("(t5c) dong FAC01 trong DB DJVN -> --check SAI (chi co o core) %s" % e,
          any("chi co o core (507:" in x for x in e))


def part2():
    if not os.path.isfile(os.path.join(BACKUPS, DJ_FILE)):
        check("(p2) khong co %s — bo qua phan dump that" % DJ_FILE, True)
        return
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b09a_dest_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS + ("DW_BACKUP_DIR_IN_PG",)}
    try:
        r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
                "-e", "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw",
                "-v", BACKUPS + ":/backups:ro", IMAGE])
        if r.returncode != 0 or not wait_container(cname):
            check("(p2) container tam: " + r.stderr.strip(), False)
            return
        os.environ.update({"DW_PG_EXEC": "docker exec -i " + cname, "DW_PG_USER": "sun_dw",
                           "DW_BACKUP_DIR_IN_PG": "/backups"})
        with open(os.path.join(BACKUPS, "drive_manifest.json"), encoding="utf-8") as f:
            ent = json.load(f)["files"]["DJVN"]
        check("(p2) drive_manifest DJVN = %s" % ent.get("name"), ent.get("name") == DJ_FILE)
        with open(os.path.join(tmp, "drive_manifest.json"), "w", encoding="utf-8") as f:
            json.dump({"files": {"DJVN": ent}}, f)
        db = lr.db_name("DJVN", DJ_FILE)
        # Gia lap DB raw cu (nap truoc B09a, chu ky cu) cung file
        lr.psql("CREATE DATABASE %s" % db)
        old_sig = lr.tables_sig(["t_md_factory"])
        with open(os.path.join(tmp, lr.LOAD_MANIFEST_NAME), "w", encoding="utf-8") as f:
            json.dump({"dbs": {db: {"source": "DJVN", "file": DJ_FILE, "id": ent["id"], "status": "ok",
                                    "tables_sig": old_sig, "toc_tables": ["t_md_factory"]}}}, f)
        res = lr.run(tmp, sources=("DJVN",), tables=tuple(B09A), keep=3)
        check("(p2) chu ky lech -> nap lai %s" % res, res.get("ok") and res.get("reloaded") == [db]
              and res["sources"].get("DJVN") == "nap_xong")
        n = q(db, "SELECT (SELECT count(*) FROM public.t_period_closing) || '|' || (SELECT count(*) FROM "
                  "public.t_period_closing WHERE i_factory_code <> 'DJVN1') || '|' || (SELECT count(*) FROM "
                  "public.t_md_period_closing) || '|' || (SELECT count(*) FROM public.t_md_period_closing "
                  "WHERE i_factory_code <> 'DJVN1')")
        check("(p2) sau loc: 16 ky DJVN1, 0 FAC01 (dump 112 dong FAC01 bi bo), md 4 dong DJVN1 %s" % n,
              n == ["16|0|4|0"])
        res = lr.run(tmp, sources=("DJVN",), tables=tuple(B09A), keep=3)
        check("(p2) chay lai cung chu ky -> da_co, khong nap lai %s" % res,
              res["sources"].get("DJVN") == "da_co" and not res.get("reloaded"))
        # --check load_raw voi CORE_TABLES day du -> SAI vi chu ky cu (raw chi co 2 bang)
        check("(p2) load_raw.check theo CORE_TABLES bao chu ky lech", lr.check(tmp, sources=("DJVN",)) is False)
        # Dung dim_period tu raw that: them cac bang khac tu fixture (bo 2 CREATE cua B09a)
        with open(FIXTURE, "r", encoding="utf-8") as f:
            schema = f.read()
        for t in B09A:
            i = schema.index("CREATE TABLE public.%s (" % t)
            schema = schema[:i] + schema[schema.index(");", i) + 2:]
        r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", db, "-X", "-q", "-v",
                "ON_ERROR_STOP=1", "-f", "-"], input=schema, stdin=None)
        check("(p2) nap fixture phan con lai: %s" % r.stderr.strip()[-200:], r.returncode == 0)
        bc.build_db(db, "DJVN1")
        st = {}
        e = perr(bc.check_db(db, "DJVN1", st))
        by = st.get("period_by_type") or {}
        check("(p2) dump DJVN that: 12 ky, INVENTORY 3 (2026-06..2026-08), cat 4 ky 2026-05, --check sach %s %s %s"
              % (e, by, st.get("period_before_go_live")),
              not e and st.get("period_rows") == 12 and by.get("INVENTORY") == (3, "2026-06", "2026-08")
              and st.get("period_before_go_live") == {"2026-05": 4})
        print("  gaps:", st.get("period_gaps"))
    finally:
        sh(["docker", "rm", "-f", "-v", cname])
        restore_env({k: v for k, v in saved.items() if k in ENV_KEYS})
        if saved.get("DW_BACKUP_DIR_IN_PG") is None:
            os.environ.pop("DW_BACKUP_DIR_IN_PG", None)
        else:
            os.environ["DW_BACKUP_DIR_IN_PG"] = saved["DW_BACKUP_DIR_IN_PG"]
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if start_db(cname, check):
            part1(cname)
    finally:
        sh(["docker", "rm", "-f", "-v", cname])
        restore_env(saved)
    if "--dump" in sys.argv:
        part2()


if docker_ok():
    main()
else:
    check("docker / image khong co", False)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
