# -*- coding: utf-8 -*-
"""Nen chung cua hai bo ca hong fact (B03z): test_build_core_fact_hong.py va test_build_core_fact_hong_k.py
(B20d: them _lm, _ij va cac bo khac dung chung).

Ma thuan: import khong chay gi, khong doi bien moi truong, khong tao container. Moi bo tu goi
start_db() trong khoi try/finally cua minh va tu `docker rm -f -v` dung ten container do.
Tach ra vi bo fact hong mot file mat ~30 phut (moi lan --check ~9 giay); hai file chay song song trong
run_all, moi file mot container rieng. Moi bo phai het duoi nguong CANH BAO cua nhom (60% han); ngưỡng hiện hành
xem run_all.TIMEOUTS (B05r: check_db mot phien psql, han nhom lai 25 phut).
"""
import logging
import os
import secrets
import shlex
import subprocess
import time

from app.dw import build_core as bc
from app.dw import load_raw as lr

IMAGE = "dthausdockerhub/aichatbox:sun-postgres"
ENV_KEYS = ("DW_PG_EXEC", "DW_PG_USER")
FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "raw_dim_schema.sql")
DB = "raw_tms_20260918"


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


class _LogCap(logging.Handler):
    def __init__(self):
        super().__init__(logging.INFO)
        self.msgs = []

    def emit(self, record):
        self.msgs.append(record.getMessage())


def logs_of(fn):
    """Chay fn(), tra (ket qua, cac dong log INFO+ cua build_core). Cac bo dat root CRITICAL de log khong ngap man
    hinh -> phai mo muc INFO rieng cho logger build_core va tat lan truyen (khong in ra stdout) trong luc bat."""
    h, lg = _LogCap(), bc.log
    old = (lg.level, lg.propagate)
    lg.addHandler(h)
    lg.setLevel(logging.INFO)
    lg.propagate = False
    try:
        out = fn()
    finally:
        lg.removeHandler(h)
        lg.setLevel(old[0])
        lg.propagate = old[1]
    return out, h.msgs


def restore_env(saved):
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


_COLS = {}


def insert(db, table, factory, **vals):
    """INSERT mot dong: cot khong dua vao ma NOT NULL thi lay gia tri gia (ma nha may = `factory`)."""
    key = (db, table)
    if key not in _COLS:
        _COLS[key] = lr.psql("SELECT column_name || '|' || data_type || '|' || is_nullable FROM "
                             "information_schema.columns WHERE table_schema='public' AND table_name=%s "
                             "ORDER BY ordinal_position" % lr._lit(table), db)
    names, values = [], []
    for row in _COLS[key]:
        c, typ, nullable = row.split("|")
        if c in vals:
            v = vals[c]
            v = "NULL" if v is None else (lr._lit(v) if isinstance(v, str) else str(v))
        elif c == "i_factory_code" or c.endswith("factory_code"):
            v = lr._lit(factory)
        elif nullable == "YES":
            continue
        elif typ in ("character varying", "text"):
            v = "'x'"
        elif typ.startswith("timestamp"):
            v = "now()"
        elif typ == "boolean":
            v = "false"
        else:
            v = "0"
        names.append(c)
        values.append(v)
    lr.psql("INSERT INTO public.%s (%s) VALUES (%s)" % (lr._q(table), ", ".join(names), ", ".join(values)), db)


def wait_pg_ready(ask, need=3, tries=240, pause=1.0):
    """Hoi `ask()` -> ("ok" | "err" | "dead", stderr) toi khi `need` lan OK LIEN TIEP; True neu dat trong `tries` lan
    hoi. "dead" (container da dung / chet) -> False NGAY: hoi tiep chi ton 4 phut ma khong bao gio len.

    Vi sao khong tin mot lan OK: entrypoint cua image Postgres chay server TAM de initdb, tat no, roi moi khoi dong
    server that. Mot lan OK co the roi dung server tam, lenh ke tiep gap "the database system is shutting down" /
    "starting up" (24/09, may tai ~20: 13 bo HONG gia cung luc). Loi giua chung dat lai bo dem."""
    run = 0
    for _ in range(tries):
        state, _err = ask()
        if state == "dead":
            return False
        run = run + 1 if state == "ok" else 0
        if run >= need:
            return True
        time.sleep(pause)
    return False


def _ask_container(cname):
    # Container da thoat (vd thieu POSTGRES_PASSWORD) / bi stop / khong ton tai -> "dead", ngung cho ngay
    st = sh(["docker", "inspect", "-f", "{{.State.Running}}", cname])
    if st.returncode != 0 or st.stdout.strip() != "true":
        return ("dead", (st.stdout + st.stderr).strip())
    # TCP chi mo o server THAT (server tam cua initdb chi nghe unix socket); SELECT 1 qua socket nhu lr.psql se dung
    if sh(["docker", "exec", cname, "pg_isready", "-h", "127.0.0.1", "-U", "sun_dw"]).returncode != 0:
        return ("err", "pg_isready")
    r = sh(["docker", "exec", cname, "psql", "-U", "sun_dw", "-d", "sun_dw", "-XAtqc", "SELECT 1"])
    return ("ok", "") if r.returncode == 0 and r.stdout.strip() == "1" else ("err", r.stderr.strip())


def wait_container(cname, need=3, tries=240):
    """Cho container Postgres tam `cname` san sang that (xem wait_pg_ready). Toi da ~4-8 phut khi may tai nang."""
    return wait_pg_ready(lambda: _ask_container(cname), need=need, tries=tries)


def start_db(cname, check):
    """Chay container tam `cname`, tao DB raw TMS va nap fixture. Tra True neu san sang. Nguoi goi da luu bien
    moi truong (ENV_KEYS) va se `docker rm -f -v cname` trong finally."""
    r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
            "-e", "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw", IMAGE])
    if r.returncode != 0:
        check("docker run: " + r.stderr.strip(), False)
        return False
    if not wait_container(cname):
        check("postgres trong %s khong san sang" % cname, False)
        return False
    os.environ.update({"DW_PG_EXEC": "docker exec -i " + cname, "DW_PG_USER": "sun_dw"})
    lr.psql("CREATE DATABASE %s" % DB)
    with open(FIXTURE, "r", encoding="utf-8") as f:
        schema = f.read()
    r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", DB, "-X", "-q", "-v", "ON_ERROR_STOP=1",
            "-f", "-"], input=schema, stdin=None)
    check("nap fixture: %s" % r.stderr.strip()[-300:], r.returncode == 0)
    return r.returncode == 0

def start_dbs(cname, check, dbs):
    """Chay container tam `cname`, nap fixture cho MOI DB trong `dbs` (3 bo b03z/golive/stock: dj + tm).
    Giu dung thu tu ban cu: docker run -> wait_container -> sleep(2) -> dat bien moi truong (ENV_KEYS)
    -> CREATE DATABASE + nap fixture tung DB, check 'nap fixture <db>: ...'. Tra False CHI khi docker run /
    wait_container hong (bo goi return, finally van `docker rm -f -v`); loi nap fixture chi ghi qua check
    roi van tra True de bo goi chay tiep nhu cu (ban cu khong return sau check nap fixture)."""
    r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
            "-e", "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw", IMAGE])
    if r.returncode != 0:
        check("docker run: " + r.stderr.strip(), False)
        return False
    if not wait_container(cname):
        check("postgres trong %s khong san sang" % cname, False)
        return False
    time.sleep(2)
    os.environ.update({"DW_PG_EXEC": "docker exec -i " + cname, "DW_PG_USER": "sun_dw"})
    with open(FIXTURE, "r", encoding="utf-8") as f:
        schema = f.read()
    for db in dbs:
        lr.psql("CREATE DATABASE %s" % db)
        r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", db, "-X", "-q", "-v", "ON_ERROR_STOP=1",
                "-f", "-"], input=schema, stdin=None)
        check("nap fixture %s: %s" % (db, r.stderr.strip()[-300:]), r.returncode == 0)
    return True


class Env:
    """Cac lenh ngan dung khap noi trong hai bo, gan voi DB raw TMS va thu muc khoa `tmp` (mkdtemp cua bo)."""

    def __init__(self, tmp):
        self.db = DB
        self.tmp = tmp

    def q(self, s):
        return lr.psql(s, self.db)

    def ins(self, table, **kw):
        insert(self.db, table, "FAC01", **kw)

    def run(self, *a):
        return bc.main(["--dest", self.tmp, "--source", "TMS"] + list(a))

    def chk(self):
        return bc.main(["--check", "--source", "TMS"])

    def errs(self):
        return bc.check_db(self.db, "FAC01")

    def n(self, t):
        return int(self.q("SELECT count(*) FROM mes_core.%s" % t)[0])

    def qty(self):
        return self.q("SELECT coalesce(sum(qty)::text, '<NULL>') FROM mes_core.fact_production_scan")[0]

    def only_core(self):
        return self.q("SELECT string_agg(nspname, ',') FROM pg_namespace WHERE nspname LIKE 'mes_core%'") == ["mes_core"]

    def scan(self, sid, **kw):
        base = dict(i_scan_id=sid, i_prod_order_id=500, workstation_id=100, final_yn="Y", i_state="RUNNING",
                    i_scan_date="2026-09-17", i_scan_time="2026-09-17 10:00", scan_type="SERIAL",
                    i_serial_qty=1, i_shift="D001001")
        base.update(kw)
        self.ins("t_production_scan", **base)

    def lo(self, lid, **kw):
        base = dict(loss_time_id=lid, loss_date="2026-09-17", loss_start_time="2026-09-17 08:00",
                    loss_end_time="2026-09-17 08:30", loss_time=1800, loss_type="D031001",
                    shift="D001001", input_type="MANUAL", reason="may dung", i_state="RUNNING")
        base.update(kw)
        self.ins("t_loss_time", **base)

    def seed_base(self):
        """Du lieu co ban: 1 line / 1 process / 1 workstation, model M1 qua bom 42, PO 500 3 luot quet."""
        ins = self.ins
        ins("t_md_line", line_id=1, part_id=1, i_code="L01", i_name="l1", i_state="RUNNING")
        # B03v: line co lich phai co dung mot process cuoi (final_yn = 'Y') — nhu raw that 20/09
        ins("t_md_process", process_id=10, line_id=1, i_code="P1", name="p1", final_yn="Y", i_state="RUNNING")
        ins("t_md_work_station", workstation_id=100, process_id=10, i_code="W1", i_name="w1", i_state="RUNNING")
        ins("t_md_material_master", i_material_master_id=40, i_code="M1", i_name="m1", i_state="RUNNING")
        ins("t_md_bom", i_bom_id=42, material_parent_code_id=40)
        ins("t_md_production_order", i_prod_order_id=500, i_prod_order_no="PO1", line_id=1, model_id=42,
            i_plan_date="2026-09-17", i_prod_status="D019003", i_po_type="D020001", i_plan_qty=10,
            i_actual_qty=3, i_state="RUNNING")
        # Danh muc ca phai co tu dau: tu B03d, ma ca khong tra duoc trong danh muc cung bi gom ve ca 1,
        # nen danh muc rong = moi luot quet mat ca
        ins("t_md_shift_info", i_shift_info_id=1, i_code="D001001", i_state="RUNNING")
        for sid in (1001, 1002, 1003):
            self.scan(sid)


def late_exec(pg_exec, mark, secs, argv_glob, sql_grep=None):
    """DW_PG_EXEC boc bang sh trong container (B20e): lenh co argv khop `argv_glob` (glob cua `case`, vd
    *application_name=sun_build_core_*) va — neu co `sql_grep` — kich ban stdin chua chuoi do: doc HET stdin vao
    <mark>.sql, ngu `secs` giay roi moi chay psql, ghi stderr ra <mark>.err va ma thoat ra <mark>.rc. Client
    (docker exec) het gio va bi giet trong luc sh con ngu -> tai hien "psql ket noi SAU lan pg_terminate_backend".
    Lenh khac chay thang (exec). File nam trong /tmp cua container tam, mat cung container."""
    cond = "grep -qF %s %s.sql" % (shlex.quote(sql_grep), mark) if sql_grep else "true"
    wrap = ('case "$*" in {g}) cat > {m}.sql; if {c}; then sleep {s}; "$@" < {m}.sql > /dev/null 2> {m}.err; '
            'echo $? > {m}.rc; exit 0; fi; exec "$@" < {m}.sql;; esac; exec "$@"').format(g=argv_glob, m=mark, c=cond,
                                                                                      s=secs)
    return pg_exec + " sh -c " + shlex.quote(wrap) + " sh"


def wait_mark(cname, mark, secs):
    """(ma thoat, stderr) cua lenh boc boi late_exec, cho toi `secs` giay; (None, '') neu chua chay xong."""
    end = time.time() + secs
    while time.time() < end:
        r = sh(["docker", "exec", cname, "cat", mark + ".rc"])
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip(), sh(["docker", "exec", cname, "cat", mark + ".err"]).stdout
        time.sleep(0.5)
    return None, ""


class Clock:
    """Dong ho theo khoi: giay, so ca, so lan dung (build_db), so lan check_db. install() boc bc.build_db /
    bc.check_db (bc.build / bc.check goi qua ten trong module -> dem ca lan di qua main())."""

    def __init__(self, first):
        self.rows = {}
        self.name, self.t = first, time.time()

    def blk(self, name):
        now = time.time()
        self.rows.setdefault(self.name, [0.0, 0, 0, 0])[0] += now - self.t
        self.name, self.t = name, now

    def count(self, i):
        self.rows.setdefault(self.name, [0.0, 0, 0, 0])[i] += 1

    def install(self):
        real_b, real_c = bc.build_db, bc.check_db

        def build_db(*a, **kw):
            self.count(2)
            return real_b(*a, **kw)

        def check_db(*a, **kw):
            self.count(3)
            return real_c(*a, **kw)
        bc.build_db, bc.check_db = build_db, check_db

    def show(self):
        self.blk(None)
        print("%-8s %7s %5s %6s %9s" % ("khoi", "giay", "ca", "dung", "check_db"))
        for k, (s, c, b, d) in self.rows.items():
            if k is not None:
                print("%-8s %7.1f %5d %6d %9d" % (k, s, c, b, d))
