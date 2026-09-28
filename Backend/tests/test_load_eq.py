# -*- coding: utf-8 -*-
"""B30c — nap t_equipment_raw_data vao sun_core (schema eq_tms/eq_djvn, view eq.thong_so): load_eq.

(a) Phan thuan: thang/phan vung, cua so (go-live, thang mo), dong COPY, bieu thuc SQL khong co dau \\, ten bang dung do.
(b) Docker (container tam sun_test_<ngau nhien>, pg_dump -Fc TRONG container): DB nguon co bang cha phan vung RANGE
    (interface_date varchar, nhu dump that) 2025_10..2026_10 BO 2025_12, lan FAC01/DJVN1/FAC02/TEST, dong DJVN truoc
    go-live, gio UTC qua nua dem VN, gia tri so/chu/chu so Unicode, serial nhan + ma khach.
    Nap -> dung cua so / cot suy ra / view / quyen; --check SAI khi: xoa 1 dong, chen dong nha may khac, dong truoc
    go-live, DROP mot thang, thang ngoai cua so, value_num sai, view khong security_invoker, GRANT INSERT cho reader,
    bang/ham la trong eq_*, manifest cu hon raw moi nhat ma khong cho_file, thoi_gian_vn lech ngay.
    Ca nap: doi ten cot nguon -> HONG, ban cu nguyen; bang dung do cua lan bi giet -> lan sau don; van tay thang dong doi
    -> chi nap lai thang do; TMS 13 thang co FAC01 -> giu 12 moi nhat, DROP thang roi (bang la trong eq_* khong bi dong);
    file vang -> cho_file ma 0.

Thu muc mkdtemp (xoa qua dung bien do). Khong dung sun_dw, _data, MES, Groq.
Chay: python tests/test_load_eq.py (tu thu muc Backend).
"""
import io
import json
import logging
import os
import secrets
import shutil
import subprocess
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import drive_fetch as df  # noqa: E402
from app.dw import load_eq as le  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0
IMAGE = "dthausdockerhub/aichatbox:sun-postgres"
ENV_KEYS = ("DW_PG_EXEC", "DW_PG_USER", "DW_BACKUP_DIR_IN_PG", bc.READER_PW_ENV)


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def restore_env(saved):
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


# Moi lenh lot ra ngoai o phan thuan roi vao container KHONG ton tai, khong bao gio vao sun_dw
_SAVED = {k: os.environ.get(k) for k in ENV_KEYS}
os.environ["DW_PG_EXEC"] = "docker exec -i sun_test_khong_ton_tai_" + secrets.token_hex(4)

# --------------------------------------------------------------------------- (a) phan thuan
check("month_of", le.month_of("t_equipment_raw_data_2026_09") == "2026-09")
for bad in ("t_equipment_raw_data_2026_13", "t_equipment_raw_data_2026_9", "t_equipment_raw_data", "x_2026_09",
            "t_equipment_raw_data_2026_09_x", "t_equipment_raw_data_202６_09"):
    check("month_of tu choi %r" % bad, le.month_of(bad) is None)
check("part_name / month_of_part", le.part_name("2026-09") == "p_2026_09" and le.month_of_part("p_2026_09") == "2026-09"
      and le.month_of_part("p_2026_09_nap") is None and le.month_of_part("p_2026_13") is None)
check("next/prev month qua nam", le.next_month("2025-12") == "2026-01" and le.prev_month("2026-01") == "2025-12"
      and le.next_month("2026-09") == "2026-10" and le.prev_month("2026-10") == "2026-09")
check("bounds", le.bounds("2025-12") == ("2025-12-01", "2026-01-01"))
TOC = ("385; 1259 17027 TABLE public t_equipment_raw_data root\n"
       "418; 1259 17190 TABLE public t_equipment_raw_data_2026_01 root\n"
       "417; 1259 17185 TABLE public t_equipment_raw_data_2025_11 root\n"
       "9; 0 0 TABLE DATA public t_equipment_raw_data_2026_02 root\n"
       "420; 1259 17200 TABLE public t_equipment_raw_data_2026_09 root\n"
       "421; 1259 17205 TABLE public t_equipment_raw_data_history_2026_08 root\n")
check("toc_months: chi bang thang, moi nhat truoc (%s)" % le.toc_months(TOC),
      le.toc_months(TOC) == ["2026-09", "2026-01", "2025-11"])
check("candidates: bo truoc go-live", le.candidates(["2026-03", "2026-06", "2026-09", "2026-05"], "2026-06")
      == ["2026-09", "2026-06"])
check("candidates: khong go-live", le.candidates(["2025-10", "2026-01"], None) == ["2026-01", "2025-10"])
check("is_open: thang file + thang truoc + tuong lai", le.is_open("2026-09", "2026-09") and le.is_open("2026-08", "2026-09")
      and le.is_open("2026-10", "2026-09") and not le.is_open("2026-07", "2026-09")
      and le.is_open("2025-12", "2026-01") and not le.is_open("2025-11", "2026-01"))
check("backup_month", le.backup_month("DJVN_backup_2026-09-27_2230.sql") == "2026-09"
      and le.backup_month("readme.sql") is None)
check("go_live DJVN 2026-06, TMS khong", le.go_live("DJVN") == "2026-06" and le.go_live("TMS") is None)
hdr = "COPY public.t_equipment_raw_data_2026_09 (%s) FROM stdin;\n" % ", ".join(le.SRC_COL_NAMES)
check("parse_copy: dung bang", le.parse_copy(hdr, "t_equipment_raw_data_2026_09") == list(le.SRC_COL_NAMES))
check("parse_copy: bang khac -> None", le.parse_copy(hdr, "t_equipment_raw_data_2026_08") is None)
check("22 cot nguon, khong trung", len(le.SRC_COLS) == 22 and len(set(le.SRC_COL_NAMES)) == 22)
for name, s in (("value_num", le.value_num_sql("v")), ("serial_nhan", le.serial_nhan_sql("DJVN", "s")),
                ("NUM_RX", le.NUM_RX)):
    check("%s khong co dau \\ (di qua psql/JSON nguyen ven)" % name, "\\" not in s)
check("serial_nhan TMS giu nguyen", le.serial_nhan_sql("TMS", "s") == "s")
# Ma nhan khop mau dai dung SERIAL_LEN: left() cat dung phan regex khop
import re  # noqa: E402
_m = re.match(le.SERIAL_RX["DJVN"], "DJVN1S0008420605GB03-085-0001260907103612EB1D1G2YAA")
check("SERIAL_LEN = do dai phan khop mau DJVN", _m is not None and len(_m.group(0)) == le.SERIAL_LEN["DJVN"])
check("EQ_NAP_RX: bang dung do", all(bc.EQ_NAP_RX.fullmatch(x) for x in ("_nap_raw", "p_2026_09_nap"))
      and not any(bc.EQ_NAP_RX.fullmatch(x) for x in ("p_2026_09", "thong_so", "_nap_raw_x", "p_2026_09_nap2")))
check("_eq_staging chi trong eq_tms/eq_djvn", bc._eq_staging("eq_tms._nap_raw") and bc._eq_staging("eq_djvn.p_2026_09_nap")
      and not bc._eq_staging("core_tms._nap_raw") and not bc._eq_staging("eq._nap_raw")
      and not bc._eq_staging("eq_tms.p_2026_09"))
try:
    le._qual("core_tms", "thong_so")
    check("_qual phai tu choi core_tms", False)
except le.LoadError:
    pass
t = tempfile.mkdtemp(prefix="sun_test_eq_")
try:
    check("last_state: chua co manifest -> None", le.last_state(t, "DJVN") is None)
    with open(os.path.join(t, le.MANIFEST_NAME), "w") as f:
        f.write("{hong")
    check("last_state: manifest hong -> None", le.last_state(t, "DJVN") is None)
    with open(os.path.join(t, le.MANIFEST_NAME), "w") as f:
        json.dump({"last_run": {"sources": {"DJVN": "nap_xong", "TMS": "cho_file"}}}, f)
    check("last_state doc last_run", le.last_state(t, "DJVN") == "nap_xong" and le.last_state(t, "TMS") == "cho_file")
finally:
    shutil.rmtree(t, ignore_errors=True)
check("OK_STATES cho don_dep", set(le.OK_STATES) == {"nap_xong", "da_co", "cho_file"})


# --------------------------------------------------------------------------- (b) Docker
def sh(args, **kw):
    kw.setdefault("stdin", subprocess.DEVNULL)
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


def docker_ok():
    try:
        if sh(["docker", "version", "--format", "{{.Server.Version}}"], timeout=20).returncode != 0:
            return False
        return sh(["docker", "image", "inspect", IMAGE], timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


DDL = ("CREATE TABLE public.t_equipment_raw_data (i_equipment_raw_data_id bigint NOT NULL, i_factory_code varchar(255) "
       "NOT NULL, i_dte_log_i timestamp NOT NULL, i_dte_log_u timestamp NOT NULL, i_usr_log_i varchar(255) NOT NULL, "
       "i_usr_log_u varchar(255) NOT NULL, i_version integer NOT NULL, i_state varchar(255) NOT NULL, interface_date "
       "varchar(255) NOT NULL, interface_time timestamp, parameter varchar(255), serial_no varchar(255), value "
       "varchar(255), i_equipment_id bigint, equipment_id_factory_code varchar(255), material_id bigint, "
       "material_factory_code varchar(255), workstation_id bigint, work_station_factory_code varchar(255), "
       "production_order_no varchar(255), production_order_pk_factorycode varchar(255), production_order_pk_id bigint, "
       "PRIMARY KEY (i_equipment_raw_data_id, i_factory_code, interface_date)) PARTITION BY RANGE (interface_date);\n")
MONTHS = ["2025_10", "2025_11"] + ["2026_%02d" % m for m in range(1, 11)]  # BO 2025_12 nhu dump that
S_OK = "DJVN1S0008420605GB03-085-0001260907103612"
S_KHACH = S_OK + "EB1D1G2YAA-02126254000598555285980"
S_LA = "DJVN1UNKNOWN0404FS02-079-0001260903061126"
_ID = [0]


def row(fac, day, utc, value="1", serial=S_OK, state="RUNNING", param="p"):
    _ID[0] += 1

    def lit(v):
        return "NULL" if v is None else "'%s'" % v.replace("'", "''")
    return ("(%d, %s, now(), now(), 'ADMIN', 'ADMIN', 0, %s, %s, %s, %s, %s, %s, 7, %s, 8, %s, 9, %s, 'PO1', %s, 1)"
            % (_ID[0], lit(fac), lit(state), lit(day), lit(utc), lit(param), lit(serial), lit(value), lit(fac),
               lit(fac), lit(fac), lit(fac)))


ROWS = [
    # DJVN1 chay thu truoc go-live (03-05) -> khong vao kho
    row("DJVN1", "2026-03-10", "2026-03-10 02:00:00"), row("DJVN1", "2026-03-11", "2026-03-11 02:00:00"),
    row("DJVN1", "2026-05-20", "2026-05-20 02:00:00"),
    row("DJVN1", "2026-06-02", "2026-06-02 01:00:00", "10"), row("DJVN1", "2026-06-02", "2026-06-02 01:00:01", "11"),
    row("DJVN1", "2026-06-03", "2026-06-03 01:00:00", "12"),
    row("DJVN1", "2026-07-15", "2026-07-15 03:00:00", "5"),
    row("DJVN1", "2026-07-15", "2026-07-15 03:00:00", "6", state="DELETED"),
    # 20:00 UTC 30/08 = 03:00 VN 31/08 -> interface_date la ngay VN
    row("DJVN1", "2026-08-31", "2026-08-30 20:00:00", "7"),
    row("DJVN1", "2026-09-07", "2026-09-07 03:36:12", "25.621"),
    row("DJVN1", "2026-09-07", "2026-09-07 03:36:12", " 12.5 ", S_KHACH),
    row("DJVN1", "2026-09-07", "2026-09-07 03:36:12", "1e5", S_LA),
    row("DJVN1", "2026-09-07", "2026-09-07 03:36:12", "１２", None),
    row("DJVN1", "2026-09-07", "2026-09-07 03:36:12", "Left=1.976,0.303"),
    row("DJVN1", "2026-09-07", "2026-09-07 03:36:12", None),
    row("DJVN1", "2026-09-07", "2026-09-07 03:36:12", "-3"),
    row("DJVN1", "2026-09-07", "2026-09-07 03:36:12", "+.5"),
    row("DJVN1", "2026-09-07", "2026-09-07 03:36:12", "7."),
    row("DJVN1", "2026-09-07", "2026-09-07 03:36:12", "1" * 120),
    # Ban chep cu / nha may khac trong CUNG dump
    row("FAC02", "2026-09-07", "2026-09-07 03:00:00"), row("TEST", "2026-08-01", "2026-08-01 03:00:00"),
]
TMS_MONTHS = ["2025-10", "2025-11"] + ["2026-%02d" % m for m in range(1, 10)]  # 11 thang co FAC01
ROWS += [row("FAC01", m + "-15", m + "-15 05:00:00", "3.5", "TMS-SERIAL-" + m) for m in TMS_MONTHS]
ROWS += [row("FAC01", "2026-09-16", "2026-09-16 05:00:00", "4", "TMS-2")]
N_DJVN = {"2026-06": 3, "2026-07": 2, "2026-08": 1, "2026-09": 10, "2026-10": 0}
DJVN_FILE = "DJVN_backup_2026-09-27_2230.sql"
TMS_FILE = "TMS_backup_2026-09-26_2210.sql"


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_eq_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw", "-e",
                "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw", IMAGE])
        if r.returncode != 0:
            check("docker run: " + r.stderr.strip(), False)
            return
        from _fact_base import wait_container
        if not wait_container(cname):
            check("postgres trong %s khong san sang" % cname, False)
            return
        os.environ.update({"DW_PG_EXEC": "docker exec -i " + cname, "DW_PG_USER": "sun_dw",
                           "DW_BACKUP_DIR_IN_PG": "/backups"})
        os.environ.pop(bc.READER_PW_ENV, None)
        sh(["docker", "exec", cname, "mkdir", "-p", "/backups"])

        def psql(sql, db="sun_core"):
            return lr.psql(sql, db)

        def reader(sql):
            r = sh(["docker", "exec", "-i", cname, "psql", "-U", bc.READER_ROLE, "-d", "sun_core", "-X", "-q", "-A",
                    "-t", "-v", "ON_ERROR_STOP=1", "-f", "-"], input=sql, stdin=None)
            return r.returncode, r.stdout.strip(), r.stderr.strip()

        def dump(db, name):
            r = sh(["docker", "exec", cname, "pg_dump", "-U", "sun_dw", "-Fc", "-d", db, "-f", "/backups/" + name])
            check("pg_dump %s: %s" % (name, r.stderr.strip()[-200:]), r.returncode == 0)

        def manifest(files):
            with open(os.path.join(tmp, df.MANIFEST_NAME), "w", encoding="utf-8") as fh:
                json.dump({"files": {s: {"name": nm, "id": "id-" + nm, "complete": True} for s, nm in files.items()}},
                          fh)

        def em():
            return le.read_manifest(tmp)

        def run(*a):
            return le.main(["--dest", tmp] + list(a))

        def errs(sources=("TMS", "DJVN")):
            return le.check_errs(tmp, sources)

        def oid(p):
            return psql("SELECT %s::regclass::oid" % lr._lit(p))[0]

        def view(fac):
            return psql("SELECT to_char(ngay_vn, 'YYYY-MM') || '|' || count(*) FROM eq.thong_so WHERE factory = %s "
                        "GROUP BY to_char(ngay_vn, 'YYYY-MM') ORDER BY 1" % lr._lit(fac))

        lr.psql("CREATE DATABASE src")
        lr.psql(DDL + "".join("CREATE TABLE public.t_equipment_raw_data_%s PARTITION OF public.t_equipment_raw_data "
                              "FOR VALUES FROM ('%s-01') TO ('%s-01');\n"
                              % (m, m.replace("_", "-"), le.next_month(m.replace("_", "-"))) for m in MONTHS)
                + "INSERT INTO public.t_equipment_raw_data VALUES %s;" % ", ".join(ROWS), "src")
        dump("src", DJVN_FILE)
        dump("src", TMS_FILE)
        # DB raw gia (chi ten) cho kiem "eq cu hon raw moi nhat"
        lr.psql("CREATE DATABASE raw_djvn_20260927")
        lr.psql("CREATE DATABASE raw_tms_20260926")
        manifest({"TMS": TMS_FILE, "DJVN": DJVN_FILE})

        # ---- nap lan dau
        check("nap lan dau -> 0", run() == 0)
        m = em()
        check("last_run: ca hai nap_xong (%s)" % m.get("last_run"), m["last_run"]["sources"] == {"TMS": "nap_xong",
                                                                                                   "DJVN": "nap_xong"})
        check("DJVN: cua so 2026-06..09, bo 03-05 chay thu (%s)" % m["sources"]["DJVN"]["window"],
              m["sources"]["DJVN"]["window"] == ["2026-06", "2026-07", "2026-08", "2026-09"])
        check("TMS: 11 thang co FAC01, bo 2026-10 rong (%s)" % m["sources"]["TMS"]["window"],
              m["sources"]["TMS"]["window"] == TMS_MONTHS)
        check("DJVN: so dong giu moi thang (ca DELETED) %s" % {k: v["kept"] for k, v in m["sources"]["DJVN"]["months"].items()},
              {k: v["kept"] for k, v in m["sources"]["DJVN"]["months"].items()} == N_DJVN)
        check("DJVN: van tay la sha256 + so dong ca nha may khac (2026-09: 13 dong dump)",
              m["sources"]["DJVN"]["months"]["2026-09"]["rows"] == 13
              and len(m["sources"]["DJVN"]["months"]["2026-09"]["sha256"]) == 64)
        check("view DJVN1: bo DELETED, dung thang (%s)" % view("DJVN1"),
              view("DJVN1") == ["2026-06|3", "2026-07|1", "2026-08|1", "2026-09|10"])
        check("view FAC01: 12 dong 11 thang", sum(int(x.split("|")[1]) for x in view("FAC01")) == 12)
        check("khong nha may la trong view", psql("SELECT count(*) FROM eq.thong_so WHERE factory NOT IN ('FAC01', "
                                                  "'DJVN1')") == ["0"])
        vals = dict(psql("SELECT value || '|' || coalesce(value_num::text, 'NULL') FROM eq_djvn.thong_so WHERE "
                         "value IS NOT NULL AND ngay_vn = '2026-09-07'")[i].rsplit("|", 1) for i in range(9))
        check("value_num: so ASCII -> so, con lai NULL (%s)" % vals,
              vals.get("25.621") == "25.621" and vals.get(" 12.5 ") == "12.5" and vals.get("1e5") == "NULL"
              and vals.get("１２") == "NULL" and vals.get("Left=1.976,0.303") == "NULL" and vals.get("-3") == "-3"
              and vals.get("+.5") == "0.5" and vals.get("7.") == "7" and vals.get("1" * 120) == "NULL")
        sn = psql("SELECT coalesce(serial_no, 'NULL') || '|' || coalesce(serial_nhan, 'NULL') FROM eq_djvn.thong_so "
                  "WHERE ngay_vn = '2026-09-07'")
        check("serial_nhan: cat tien to ma nhan, khong khop / NULL giu nguyen; serial_no giu goc",
              "%s|%s" % (S_KHACH, S_OK) in sn and "%s|%s" % (S_OK, S_OK) in sn and "%s|%s" % (S_LA, S_LA) in sn
              and "NULL|NULL" in sn)
        check("serial_nhan TMS giu nguyen", psql("SELECT count(*) FROM eq_tms.thong_so WHERE serial_nhan IS DISTINCT "
                                                 "FROM serial_no") == ["0"])
        check("thoi_gian_vn: 20:00 UTC 30/08 -> 03:00 31/08 VN",
              psql("SELECT thoi_gian_vn::text FROM eq_djvn.thong_so WHERE ngay_vn = '2026-08-31'") == ["2026-08-31 03:00:00"])
        e = errs()
        check("--check sau nap -> DAT %s" % e, e == [])
        check("--check qua main -> 0", run("--check") == 0)
        rc, out, err = reader("SELECT factory || '|' || count(*) FROM eq.thong_so GROUP BY factory ORDER BY 1;")
        check("sun_reader doc eq.thong_so (%s %s)" % (out, err), rc == 0 and out.splitlines() == ["DJVN1|15", "FAC01|12"])
        rc, out, err = reader("INSERT INTO eq_djvn.thong_so (id, i_factory_code, ngay_vn) VALUES (1, 'DJVN1', "
                              "'2026-09-01');")
        check("sun_reader KHONG ghi duoc eq_djvn (%s)" % err, rc != 0)
        rc, out, err = reader("SELECT count(*) FROM eq_djvn._nap_raw;")
        check("bang tam da bo sau nap", rc != 0 and "does not exist" in err)
        oids = {p: oid("eq_djvn." + p) for p in ("p_2026_06", "p_2026_07", "p_2026_08", "p_2026_09")}

        # ---- chay lai cung file -> da_co, khong dong gi
        check("chay lai cung file -> 0", run() == 0)
        check("chay lai -> da_co ca hai", em()["last_run"]["sources"] == {"TMS": "da_co", "DJVN": "da_co"})
        check("da_co khong thay phan vung", all(oid("eq_djvn." + p) == o for p, o in oids.items()))

        # ---- --check bat sai lech; sua bang nap lai (--force) hoac tay
        def pha(name, bad_sql, want, fix=("--force",), fix_sql=None):
            psql(bad_sql)
            e = errs()
            check("%s -> --check bao %r: %s" % (name, want, e), any(want in x for x in e))
            if fix_sql:
                psql(fix_sql)
            else:
                check("%s -> nap lai 0" % name, run(*fix) == 0)
            e = errs()
            check("%s -> sua xong DAT %s" % (name, e), e == [])

        pha("xoa 1 dong", "DELETE FROM eq_djvn.thong_so WHERE ngay_vn = '2026-06-03'",
            "DJVN: so dong thang 2026-06 = 2, manifest 3")
        pha("chen dong nha may khac", "INSERT INTO eq_djvn.thong_so (id, i_factory_code, ngay_vn, i_state) VALUES "
            "(99, 'FAC01', '2026-09-01', 'RUNNING')", "DJVN: 1 dong sai nha_may")
        pha("dong truoc go-live", "CREATE TABLE eq_djvn.p_2026_05 (LIKE eq_djvn.thong_so); ALTER TABLE eq_djvn.thong_so "
            "ATTACH PARTITION eq_djvn.p_2026_05 FOR VALUES FROM ('2026-05-01') TO ('2026-06-01'); INSERT INTO "
            "eq_djvn.thong_so (id, i_factory_code, ngay_vn, i_state) VALUES (98, 'DJVN1', '2026-05-20', 'RUNNING')",
            "DJVN: 1 dong sai truoc_go_live")
        check("nap lai da DROP thang 2026-05 ngoai cua so", psql("SELECT to_regclass('eq_djvn.p_2026_05') IS NULL")
              == ["t"])
        # DROP mot thang: lan chay THUONG (khong --force) cung phai thay cua so lech manifest -> nap lai
        pha("DROP mot thang", "ALTER TABLE eq_djvn.thong_so DETACH PARTITION eq_djvn.p_2026_07; DROP TABLE "
            "eq_djvn.p_2026_07", "DJVN: thieu thang 2026-07", fix=())
        pha("thang ngoai cua so", "CREATE TABLE eq_djvn.p_2026_04 (LIKE eq_djvn.thong_so); ALTER TABLE "
            "eq_djvn.thong_so ATTACH PARTITION eq_djvn.p_2026_04 FOR VALUES FROM ('2026-04-01') TO ('2026-05-01')",
            "DJVN: thang 2026-04 ngoai cua so")
        pha("value_num sai", "UPDATE eq_djvn.thong_so SET value_num = 1 WHERE value = '1e5'",
            "DJVN: 1 dong sai value_num")
        pha("serial_nhan sai", "UPDATE eq_djvn.thong_so SET serial_nhan = serial_no WHERE serial_no = %s"
            % lr._lit(S_KHACH), "DJVN: 1 dong sai serial_nhan")
        pha("thoi_gian_vn lech ngay", "UPDATE eq_djvn.thong_so SET thoi_gian_vn = thoi_gian_vn + interval '1 day' "
            "WHERE ngay_vn = '2026-08-31'", "DJVN: 1 dong sai lech_ngay")
        pha("view khong security_invoker", "ALTER VIEW eq.thong_so SET (security_invoker = false)",
            "view eq.thong_so khong security_invoker", fix=())
        pha("view sai dinh nghia", "CREATE OR REPLACE VIEW eq.thong_so WITH (security_invoker = true) AS SELECT "
            "'FAC01'::text AS factory, serial_no, serial_nhan, parameter, value, value_num, thoi_gian_vn, ngay_vn, "
            "equipment_id, workstation_id, material_id, production_order_no, i_state FROM eq_tms.thong_so UNION ALL "
            "SELECT 'DJVN1'::text, serial_no, serial_nhan, parameter, value, value_num, thoi_gian_vn, ngay_vn, "
            "equipment_id, workstation_id, material_id, production_order_no, i_state FROM eq_djvn.thong_so",
            "view eq.thong_so sai dinh nghia", fix=())
        pha("GRANT INSERT cho reader", "GRANT INSERT ON eq_djvn.thong_so TO sun_reader",
            "role sun_reader GHI duoc eq_djvn.thong_so", fix=())
        pha("GRANT UPDATE phan vung", "GRANT UPDATE ON eq_tms.p_2026_01 TO sun_reader",
            "role sun_reader GHI duoc eq_tms.p_2026_01", fix=())
        pha("bang la trong eq_tms", "CREATE TABLE eq_tms.ghi_chu (a int)", "quan he la eq_tms.ghi_chu (r)",
            fix_sql="DROP TABLE eq_tms.ghi_chu")
        pha("view la trong eq", "CREATE VIEW eq.v_la AS SELECT 1 AS a", "quan he la eq.v_la (v)",
            fix_sql="DROP VIEW eq.v_la")
        pha("ham la trong eq", "CREATE FUNCTION eq.f() RETURNS int LANGUAGE sql AS 'SELECT 1'", "ham la eq.f",
            fix_sql="DROP FUNCTION eq.f()")
        pha("bang tam de lai", "CREATE TABLE eq_djvn._nap_raw (a int)", "quan he la eq_djvn._nap_raw (r)",
            fix_sql="DROP TABLE eq_djvn._nap_raw")
        # Manifest cu hon DB raw moi nhat: SAI; last_run bao cho_file -> chi CANH BAO
        lr.psql("CREATE DATABASE raw_djvn_20261001")
        e = errs()
        check("eq cu hon raw moi nhat -> SAI %s" % e, any("cu hon DB raw moi nhat raw_djvn_20261001" in x for x in e))
        mm = em()
        mm["last_run"]["sources"]["DJVN"] = "cho_file"
        le.write_manifest(tmp, mm)
        e = errs()
        check("eq cu hon raw nhung cho_file -> DAT %s" % e, e == [])
        lr.psql("DROP DATABASE raw_djvn_20261001")
        check("khong con view la sau khi so (eq_kiem)", psql("SELECT count(*) FROM pg_namespace WHERE nspname = "
                                                             "'eq_kiem'") == ["0"])

        # ---- bang dung do cua lan bi giet: lan sau don; bang la trong eq_* khong bi dong toi
        psql("CREATE UNLOGGED TABLE eq_djvn._nap_raw (a int); CREATE TABLE eq_djvn.p_2026_09_nap (a int); "
             "CREATE TABLE eq_tms.p_2026_01_nap (a int); CREATE TABLE eq_tms.ghi_chu (a int)")
        check("co bang dung do + bang la -> nap 0", run() == 0)
        left = psql("SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname LIKE 'eq%' AND c.relkind = 'r' AND c.relname !~ '^p_[0-9]{4}_[0-9]{2}$' ORDER BY 1")
        check("don bang dung do, giu bang la eq_tms.ghi_chu (%s)" % left, left == ["eq_tms.ghi_chu"])
        psql("DROP TABLE eq_tms.ghi_chu")
        check("sau don -> DAT %s" % errs(), errs() == [])

        # ---- van tay thang dong doi -> chi nap lai thang do (+ hai thang mo)
        lr.psql("CREATE DATABASE src3 TEMPLATE src")
        lr.psql("UPDATE public.t_equipment_raw_data SET value = '5.5' WHERE interface_date = '2026-07-15' AND "
                "value = '5'", "src3")
        dump("src3", "DJVN_backup_2026-09-28_2230.sql")
        manifest({"TMS": TMS_FILE, "DJVN": "DJVN_backup_2026-09-28_2230.sql"})
        oids = {p: oid("eq_djvn." + p) for p in ("p_2026_06", "p_2026_07", "p_2026_08", "p_2026_09")}
        check("van tay doi -> nap 0", run("--source", "DJVN") == 0)
        mo = em()["sources"]["DJVN"]["months"]
        check("chi 07 (van tay doi) + 08/09 (thang mo) nap lai, 06 giu (%s)" % {k: v["nap"] for k, v in mo.items()},
              {k: v["nap"] for k, v in mo.items()} == {"2026-06": False, "2026-07": True, "2026-08": True,
                                                       "2026-09": True, "2026-10": True})
        check("p_2026_06 giu nguyen oid, p_2026_07 thay", oid("eq_djvn.p_2026_06") == oids["p_2026_06"]
              and oid("eq_djvn.p_2026_07") != oids["p_2026_07"])
        check("gia tri moi vao kho", psql("SELECT count(*) FROM eq.thong_so WHERE value = '5.5'") == ["1"])
        check("sau nap van tay -> DAT %s" % errs(), errs() == [])

        # ---- doi ten cot nguon -> HONG, ban cu nguyen
        lr.psql("CREATE DATABASE src2 TEMPLATE src")
        lr.psql("ALTER TABLE public.t_equipment_raw_data RENAME COLUMN value TO gia_tri", "src2")
        dump("src2", "DJVN_backup_2026-09-29_2230.sql")
        manifest({"TMS": TMS_FILE, "DJVN": "DJVN_backup_2026-09-29_2230.sql"})
        before = view("DJVN1"), oid("eq_djvn.p_2026_06"), oid("eq_djvn.p_2026_09")
        check("cot nguon doi ten -> ma 1", run("--source", "DJVN") == 1)
        m = em()
        check("cot doi ten -> last_run loi, manifest giu ban 09-28 + last_error (%s)"
              % str(m["sources"]["DJVN"].get("last_error"))[:200],
              m["last_run"]["sources"]["DJVN"] == "loi" and m["sources"]["DJVN"]["file"] ==
              "DJVN_backup_2026-09-28_2230.sql" and "cot nguon" in str(m["sources"]["DJVN"].get("last_error")))
        check("cot doi ten -> ban cu nguyen (view, oid)", (view("DJVN1"), oid("eq_djvn.p_2026_06"),
                                                          oid("eq_djvn.p_2026_09")) == before)
        check("cot doi ten -> khong de lai bang dung do", psql("SELECT count(*) FROM pg_class c JOIN pg_namespace n ON "
                                                                "n.oid = c.relnamespace WHERE n.nspname LIKE 'eq%%' AND "
                                                                "c.relname LIKE '%%_nap%%'") == ["0"])
        check("cot doi ten -> --check van DAT tren ban cu %s" % errs(), errs() == [])
        manifest({"TMS": TMS_FILE, "DJVN": "DJVN_backup_2026-09-28_2230.sql"})

        # ---- file vang -> cho_file, ma 0, CANH BAO
        manifest({"TMS": "TMS_backup_2026-10-20_2210.sql", "DJVN": "DJVN_backup_2026-09-28_2230.sql"})
        lines = []
        h = logging.Handler()
        h.emit = lambda rec: lines.append(rec.getMessage())
        le.log.addHandler(h)
        old_lv = le.log.level
        le.log.setLevel(logging.INFO)
        le.log.propagate = False
        try:
            rc = run()
        finally:
            le.log.removeHandler(h)
            le.log.setLevel(old_lv)
            le.log.propagate = True
        check("file vang -> ma 0", rc == 0)
        check("file vang -> TMS cho_file, DJVN da_co (%s)" % em()["last_run"]["sources"],
              em()["last_run"]["sources"] == {"TMS": "cho_file", "DJVN": "da_co"})
        check("file vang -> KET QUA co CANH BAO (%s)" % [x for x in lines if "KET QUA" in x],
              any("KET QUA: DU" in x and "CANH BAO" in x and "TMS_backup_2026-10-20_2210.sql" in x for x in lines))
        check("file vang -> TMS giu ban cu 11 thang", len(le.partitions("eq_tms")) == 11)
        check("file vang -> --check DAT %s" % errs(), errs() == [])
        # Nguon khong co trong drive_manifest -> bo_qua, ma 1
        manifest({"DJVN": "DJVN_backup_2026-09-28_2230.sql"})
        check("TMS thieu trong drive_manifest -> ma 1", run() == 1)
        check("-> bo_qua", em()["last_run"]["sources"]["TMS"] == "bo_qua")

        # ---- TMS 13 thang co FAC01 -> giu 12 moi nhat, DROP thang roi
        lr.psql("CREATE DATABASE src4 TEMPLATE src")
        lr.psql("CREATE TABLE public.t_equipment_raw_data_2026_11 PARTITION OF public.t_equipment_raw_data FOR VALUES "
                "FROM ('2026-11-01') TO ('2026-12-01'); INSERT INTO public.t_equipment_raw_data VALUES %s, %s"
                % (row("FAC01", "2026-10-05", "2026-10-05 01:00:00"), row("FAC01", "2026-11-01", "2026-11-01 01:00:00")),
                "src4")
        dump("src4", "TMS_backup_2026-11-02_2210.sql")
        manifest({"TMS": "TMS_backup_2026-11-02_2210.sql", "DJVN": "DJVN_backup_2026-09-28_2230.sql"})
        psql("CREATE TABLE eq_tms.p_2025_10_x (a int)")
        # Thang dong bi sua tay (mat 1 dong): lan nap file moi tu nap lai thang do du van tay nguon khong doi
        psql("DELETE FROM eq_tms.thong_so WHERE ngay_vn = '2026-03-15'")
        o26 = oid("eq_tms.p_2026_05")
        check("TMS 13 thang -> nap 0", run("--source", "TMS") == 0)
        m = em()["sources"]["TMS"]
        want = TMS_MONTHS[1:] + ["2026-10", "2026-11"]
        check("TMS giu 12 thang moi nhat (%s)" % m["window"], m["window"] == want and len(want) == 12)
        check("TMS DROP 2025-10 (%s)" % m.get("dropped"), m.get("dropped") == ["2025-10"]
              and psql("SELECT to_regclass('eq_tms.p_2025_10') IS NULL") == ["t"])
        check("thang dong van tay khong doi -> giu (oid p_2026_05)", oid("eq_tms.p_2026_05") == o26
              and m["months"]["2026-05"]["nap"] is False and m["months"]["2026-11"]["nap"] is True)
        check("thang dong bi xoa dong trong kho -> nap lai thang do (%s)" % m["months"]["2026-03"],
              m["months"]["2026-03"]["nap"] is True and m["months"]["2026-03"]["kept"] == 1)
        check("bang la eq_tms.p_2025_10_x khong bi DROP", psql("SELECT to_regclass('eq_tms.p_2025_10_x') IS NOT NULL")
              == ["t"])
        psql("DROP TABLE eq_tms.p_2025_10_x")
        lr.psql("CREATE DATABASE raw_tms_20261102")
        check("sau cuon chieu -> DAT %s" % errs(), errs() == [])
        check("tong FAC01 trong view = 12 thang", len(view("FAC01")) == 12)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_SAVED)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
