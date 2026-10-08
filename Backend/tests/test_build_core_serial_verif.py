# -*- coding: utf-8 -*-
"""B10b-0c (chu SP H17=a 08/10, luat H16): t_serial_label_verification + _scan (TMS) -> mes_core.fact_serial_verification
-> core.*.

Ca: (s) tinh: hai bang trong CORE_TABLES (loc nha may), fact trong FACT_SOURCE / GO_LIVE_CUT / FACT_NOT_NULL, cot cam,
core_96 loc bang :sv_filter mot lan va khong lay cot *_factory_code / i_usr_log_* / i_version / i_dte_log_u, phep dem
doc lap (_sv_scan_raw_sql) khong dung SV_FILTER / FACT_DATE / fact_filter;
(a) TMS: RUNNING / HIDDEN / gia tri la giu, DELETED va DELETE bo, co / khong construction, co / khong scan, scan rong ca
hai cot, scan mo coi, scan cua dong da xoa, cot nha may lech -> --check sach, so log dung; DJVN 0 dong -> bang rong,
sach; view core.* co factory, sun_reader doc view duoc, doc raw bi tu choi;
(b) hong: state NULL (DDL doi) -> SAI NOT NULL; scan nhan dong (raw khong PK) -> SAI trung src_id; dot bien core_96 (noi
scan sai khoa, bo loc) va SV_FILTER cua lan dung -> SAI; DJVN moc go-live cat dong 31/05; dump thieu bang -> lan dung
hong on ao, ban cu giu.

Chay:  python tests/test_build_core_serial_verif.py   (tu thu muc Backend). Khong goi Groq / MES.
Container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung bien do.
"""
import io
import logging
import os
import re
import secrets
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import build_sun_core as bsc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import DB, IMAGE, docker_ok, insert, logs_of, restore_env, sh  # noqa: E402
from _sun_core_base import DJVN, SAVED_KEYS, Hoi, start  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
SV = "fact_serial_verification"
V, S, C = "t_serial_label_verification", "t_serial_label_verification_scan", "t_serial_label_construction"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def errs_of(e, t=SV):
    return [x for x in e if x.startswith(t)]


def sql_code(name):
    with open(os.path.join(bc.SQL_DIR, name), encoding="utf-8") as f:
        return re.sub(r"\s+", " ", "\n".join(ln.split("--", 1)[0] for ln in f.read().lower().splitlines()))


# --------------------------------------------------------------------------- (s) tinh
check("(s) hai bang trong CORE_TABLES, loc nha may (khong NO_FACTORY_FILTER)",
      {V, S, C} <= set(lr.CORE_TABLES) and not {V, S, C} & lr.NO_FACTORY_FILTER)
check("(s) fact trong FACT_SOURCE (bi danh v), GO_LIVE_CUT, FACT_TABLES truoc kg",
      bc.SV_TABLE == SV and bc.FACT_SOURCE[SV] == (V, "v") and SV in bc.GO_LIVE_CUT and SV not in bc.GO_LIVE_OWN
      and SV in bc.FACT_TABLES and bc.ALL_TABLES[-2:] == ("kg_node", "kg_edge"))
check("(s) bo DELETED va DELETE, NULL giu (de NOT NULL bao)",
      bc.SV_FILTER == "coalesce(v.i_state, '') NOT IN ('DELETED', 'DELETE')"
      and bc.fact_filter(SV, "FAC01") == bc.SV_FILTER
      and bc.fact_filter(SV, "DJVN1") == bc.SV_FILTER + " AND ((v.i_dte_log_i + interval '7 hours')::date IS NULL OR "
      "(v.i_dte_log_i + interval '7 hours')::date >= DATE '2026-06-01')")
check("(s) NOT NULL khoa / state / loai / ngay; cot cam nguoi ghi",
      bc.FACT_NOT_NULL[SV] == ("src_id", "state", "verification_type", "date")
      and bc.FORBIDDEN_BY_TABLE[SV] == frozenset({"i_usr_log_i", "i_usr_log_u"}))
_sv = sql_code("core_96_serial_verification.sql")
check("(s) core_96 loc :sv_filter dung mot lan, LEFT JOIN hai bang con theo (id, nha may)",
      _sv.count(":sv_filter") == 1 and "where :sv_filter;" in _sv
      and "left join public.t_serial_label_construction c on c.serial_label_verification_id = "
          "v.serial_label_verification_id and c.i_factory_code = v.i_factory_code" in _sv
      and "left join public.t_serial_label_verification_scan s on s.serial_label_verification_id = "
          "v.serial_label_verification_id and s.i_factory_code = v.i_factory_code" in _sv)
check("(s) core_96 khong lay cot nguoi ghi / phien ban / *_factory_code, scan_time giu nguyen",
      not any(x in _sv for x in ("i_usr_log", "i_version", "i_dte_log_u") + bc.SV_FC_COLS)
      and "s.scan_time from" in _sv and "v.i_dte_log_i as logged_at" in _sv)
_rc = bc._sv_scan_raw_sql.__code__
check("(s) phep dem scan doc lap khong dung SV_FILTER / FACT_DATE / fact_filter / core_96 %s" % (_rc.co_names,),
      not {"SV_FILTER", "FACT_DATE", "fact_filter", "_fact_base", "_fact_go_live", "go_live_cond", "FACT_SOURCE"}
      & set(_rc.co_names) and not any("core_96" in str(c) or "sv_filter" in str(c) for c in _rc.co_consts
                                     if c != bc._sv_scan_raw_sql.__doc__))
check("(s) phep dem doc lap co moc tay cho DJVN, TMS khong moc",
      "DATE '2026-06-01'" in bc._sv_scan_raw_sql("DJVN1") and "DATE" not in bc._sv_scan_raw_sql("FAC01"))


# --------------------------------------------------------------------------- (a)/(b) docker
def ver(vid, state="RUNNING", db=DB, fac="FAC01", **kw):
    base = dict(serial_label_verification_id=vid, i_state=state, serial_label_verification_type="SERIAL",
                i_dte_log_i="2026-09-30 18:00", i_dte_log_u="2026-09-30 18:00", plan_qty=1.5, actual_qty=1,
                serial_label_id=700 + vid, i_material_master_id=40, workstation_id=100)
    base.update(kw)
    insert(db, V, fac, **base)


def scan(vid, no, t="2026-09-30 18:00:05", db=DB, fac="FAC01"):
    insert(db, S, fac, serial_label_verification_id=vid, serial_label_no=no, scan_time=t)


def seed():
    # 1: cha (construction X) co scan; 2: con cua 1, co scan; 3: HIDDEN khong scan; 4: DELETED co scan (bo, scan cua
    # dong xoa); 5: DELETE (bo); 6: state la (giu, log); 7: scan rong ca hai cot (core coi nhu khong scan); 8: nhan tro
    # nha may khac (log); scan 99 mo coi.
    ver(1)
    insert(DB, C, "FAC01", serial_label_verification_id=1, construction_type="X")
    scan(1, "SN1")
    ver(2, serial_label_construction_id=1)
    scan(2, "SN2")
    ver(3, "HIDDEN")
    ver(4, "DELETED")
    scan(4, "SN4")
    ver(5, "DELETE")
    ver(6, "WEIRD")
    ver(7)
    scan(7, None, None)
    ver(8, serial_label_factory_code="DJVN1")
    scan(99, "SN99")


def rows(db=DB):
    return sorted(lr.psql("SELECT src_id || ':' || state || ':' || coalesce(construction_type, '-') || ':' "
                          "|| coalesce(parent_id::text, '-') || ':' || coalesce(scanned_no, '-') || ':' || date "
                          "|| ':' || plan_qty FROM mes_core.%s" % SV, db), key=lambda x: int(x.split(":")[0]))


def sql_mutant(tmp, name, a, b):
    d = os.path.join(tmp, "sql_" + name)
    shutil.copytree(bc.SQL_DIR, d)
    p = os.path.join(d, "core_96_serial_verification.sql")
    with open(p, encoding="utf-8") as f:
        s = f.read()
    check("(b) dot bien %s: tim thay %r" % (name, a), a in s)
    with open(p, "w", encoding="utf-8") as f:
        f.write(s.replace(a, b))
    return d


def main():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b10b0c_")
    saved = {k: os.environ.get(k) for k in SAVED_KEYS}
    try:
        if start(cname, tmp, check) is None:
            return
        H = Hoi(cname, tmp)
        # ---- (a) DJVN: bang co nhung 0 dong -> core rong, --check sach
        check("(a) DJVN 0 dong -> bang core rong", lr.psql("SELECT count(*) FROM mes_core.%s" % SV, DJVN) == ["0"])
        e = bc.check_db(DJVN, "DJVN1")
        check("(a) DJVN --check sach %s" % e, e == [])
        # ---- (a) TMS
        seed()
        bc.build_db(DB, "FAC01")
        got = rows()
        check("(a) giu 1 2 3 (HIDDEN) 6 (state la) 7 8; bo 4 DELETED, 5 DELETE; cha / scan / ngay VN (+7) / numeric %s"
              % got, got == ["1:RUNNING:X:-:SN1:2026-10-01:1.5", "2:RUNNING:-:1:SN2:2026-10-01:1.5",
                             "3:HIDDEN:-:-:-:2026-10-01:1.5", "6:WEIRD:-:-:-:2026-10-01:1.5",
                             "7:RUNNING:-:-:-:2026-10-01:1.5", "8:RUNNING:-:-:-:2026-10-01:1.5"])
        check("(a) scan_time / logged_at giu nguyen nhu raw",
              lr.psql("SELECT scan_time || '|' || logged_at FROM mes_core.%s WHERE src_id = 1" % SV, DB)
              == ["2026-09-30 18:00:05|2026-09-30 18:00:00"])
        st = {}
        e, lg = logs_of(lambda: bc.check_db(DB, "FAC01", st))
        check("(a) TMS --check sach %s" % e, e == [])
        check("(a) so log: scan 2/2, mo coi 1, cua dong xoa 1, rong 1, nhan lech nha may 1, state la %s" % {
              k: v for k, v in st.items() if k.startswith("sv_")},
              st.get("sv_rows") == 6 and st.get("sv_scan") == (2, 2) and st.get("sv_scan_orphan") == 1
              and st.get("sv_scan_dead") == 1 and st.get("sv_scan_empty") == 1 and st.get("sv_construction") == 1
              and st.get("sv_fc_diff") == {"serial_label_factory_code": 1}
              and st.get("sv_state") == {"RUNNING": 4, "HIDDEN": 1, "WEIRD": 1})
        check("(a) log canh bao state la va scan mo coi %s" % [x for x in lg if SV in x or S in x],
              any("WEIRD 1" in x for x in lg) and any("1 dong mo coi" in x for x in lg))
        # ---- (a) sun_core: view core.* co factory; sun_reader doc view, khong doc raw
        check("(a) dung sun_core -> 0", H.run() == 0)
        check("(a) core.%s theo factory %s" % (SV, H.by_factory(SV)), H.by_factory(SV) == ["FAC01|6"])
        cols = H.core("SELECT string_agg(column_name, ',' ORDER BY ordinal_position) FROM information_schema.columns "
                      "WHERE table_schema = 'core' AND table_name = %s" % lr._lit(SV))
        check("(a) view core co factory, khong cot nguoi ghi %s" % cols,
              cols and cols[0].startswith("factory,src_id,") and "i_usr_log" not in cols[0])
        rc, out, err = H.reader("SELECT count(*) FROM core.%s WHERE factory = 'FAC01';" % SV)
        check("(a) sun_reader doc view %r %r" % (out, err), rc == 0 and out == "6")
        rc, out, err = H.reader("SELECT count(*) FROM public.%s;" % V, DB)
        check("(a) sun_reader doc raw bi tu choi %r" % err, rc != 0 and "permission denied" in err)
        check("(a) sun_core --check sach", H.errs() == [])

        # ---- (b) state NULL (DDL MES doi) -> giu, NOT NULL bao on ao
        lr.psql("ALTER TABLE public.%s ALTER COLUMN i_state DROP NOT NULL" % V, DB)
        ver(9, None)
        bc.build_db(DB, "FAC01")
        e = bc.check_db(DB, "FAC01")
        check("(b) state NULL -> giu va SAI NOT NULL %s" % errs_of(e),
              any("%s.state NULL 1 dong" % SV in x for x in e) and not any("dong !=" in x for x in errs_of(e)))
        lr.psql("DELETE FROM public.%s WHERE serial_label_verification_id = 9" % V, DB)
        # ---- (b) scan nhan dong (raw khong giu PK) -> trung src_id
        scan(2, "SN2b")
        bc.build_db(DB, "FAC01")
        e = bc.check_db(DB, "FAC01")
        check("(b) scan nhan dong -> SAI trung src_id %s" % errs_of(e), any("trung src_id: 1 dong thua" in x for x in e))
        lr.psql("DELETE FROM public.%s WHERE serial_label_no = 'SN2b'" % S, DB)
        # ---- (b) dot bien core_96
        bc.build_db(DB, "FAC01", sql_dir=sql_mutant(
            tmp, "noi_cha", "ON s.serial_label_verification_id = v.serial_label_verification_id",
            "ON s.serial_label_verification_id = v.serial_label_construction_id"))
        e = bc.check_db(DB, "FAC01")
        check("(b) core_96 noi scan theo id cha -> SAI dem scan %s" % errs_of(e),
              any("dong co scan != 2 luot scan" in x for x in errs_of(e)))
        bc.build_db(DB, "FAC01", sql_dir=sql_mutant(tmp, "bo_loc", "WHERE :sv_filter;", "WHERE true;"))
        e = bc.check_db(DB, "FAC01")
        check("(b) core_96 bo loc -> SAI so dong %s" % errs_of(e), any("8 dong != %s 6 dong" % V in x for x in e))
        keep = bc.SV_FILTER
        bc.SV_FILTER = "v.i_state <> 'DELETED'"
        try:
            bc.build_db(DB, "FAC01")
        finally:
            bc.SV_FILTER = keep
        e = bc.check_db(DB, "FAC01")
        check("(b) lan dung chi bo DELETED (sot DELETE) -> SAI so dong %s" % errs_of(e),
              any("7 dong != %s 6 dong" % V in x for x in e))
        bc.build_db(DB, "FAC01")
        check("(b) dung lai that -> sach", bc.check_db(DB, "FAC01") == [])
        # ---- (b) DJVN moc go-live: 31/05 VN bi cat, 01/06 VN giu (i_dte_log_i UTC 31/05 17:00 = 01/06 VN)
        ver(1, db=DJVN, fac="DJVN1", i_dte_log_i="2026-05-31 10:00")
        ver(2, db=DJVN, fac="DJVN1", i_dte_log_i="2026-05-31 17:00")
        scan(1, "DJ1", db=DJVN, fac="DJVN1")
        scan(2, "DJ2", db=DJVN, fac="DJVN1")
        bc.build_db(DJVN, "DJVN1")
        st = {}
        e = bc.check_db(DJVN, "DJVN1", st)
        check("(b) DJVN moc go-live: giu dong 2 (01/06 VN), --check sach, scan 1/1 %s %s" % (e, st.get("sv_scan")),
              e == [] and lr.psql("SELECT src_id || ':' || date FROM mes_core.%s" % SV, DJVN) == ["2:2026-06-01"]
              and st.get("sv_scan") == (1, 1)
              and st.get("fact_before_go_live", {}).get("%s/%s" % (SV, V)) == {"2026-05": 1})
        # ---- (b) dump thieu bang -> lan dung hong on ao, ban cu giu nguyen
        before = rows()
        lr.psql("DROP TABLE public.%s" % S, DB)
        try:
            bc.build_db(DB, "FAC01")
            check("(b) thieu bang scan phai CoreError", False)
        except bc.CoreError as ex:
            check("(b) thieu bang scan -> CoreError neu ten bang %s" % str(ex)[-200:], S in str(ex))
        check("(b) sau loi ban cu giu nguyen", rows() == before)
        check("(b) sau loi chi con mes_core",
              lr.psql("SELECT string_agg(nspname, ',') FROM pg_namespace WHERE nspname LIKE 'mes_core%'", DB)
              == ["mes_core"])
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


_ENV0 = {k: os.environ.get(k) for k in SAVED_KEYS}
if docker_ok():
    main()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_ENV0)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
