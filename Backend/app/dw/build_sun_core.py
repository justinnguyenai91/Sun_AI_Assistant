# -*- coding: utf-8 -*-
"""B03g — DB `sun_core` gop hai nha may: mot cau SQL hoi duoc ca TMS lan DJVN.

  python -m app.dw.build_sun_core            # dung lai sun_core tu mes_core cua DB raw moi nhat moi nguon
  python -m app.dw.build_sun_core --check    # kiem: so dong khop nguon, factory dung hang so, quyen sun_reader

Trong sun_core: schema core_tms / core_djvn = ban sao nguyen mes_core cua tung nguon (`pg_dump -n mes_core`), schema
core = view `core.<bang>` UNION ALL hai ben, cot factory la HANG SO cua tung nhanh ('FAC01' / 'DJVN1', lay tu
lr.LIVE). Hang so chu khong lay cot factory co san: gap `WHERE factory = 'DJVN1'` planner thay nhanh TMS la
'FAC01' = 'DJVN1' -> bo nguyen nhanh; lay cot co san thi quet ca hai (do EXPLAIN, BACKLOG B03g). Id hai nha may
trung nhau nhieu (120.229 luot quet, 690 PO...) -> khoa chung la (factory, id).

B06 (G10.1): core.kg_node / core.kg_edge la graph danh muc cua hai nha may (view nhu moi bang). Khoa nut la
(factory, node_type, node_id): moi buoc di theo canh phai kem `e.factory = <nha may>` — id hai nha may trung nen thieu
dieu kien do se nhay sang cay cua nha may kia. --check do mot lan di KG_WALK_STEPS buoc (WITH RECURSIVE, hai chieu) tu
nut nhieu canh nhat moi nha may, bang role sun_reader, EXPLAIN ANALYZE phai duoi KG_WALK_MAX_MS.

B30c: sun_core con chua du lieu may (schema eq/eq_tms/eq_djvn, do load_eq nap) — build() khong dong toi (chi DROP
core/core_tms/core_djvn), --check khong coi chung la schema la va kiem quyen sun_reader tren chung; noi dung do
load_eq --check kiem.

Chay trong container sun_dw san co: pg_dump | psql chay BEN TRONG container (du lieu khong qua may chu). Dung chung
khoa load_raw.lock. Ban cu (core, core_tms, core_djvn) chi bi thay trong MOT transaction cuoi; loi o bat ky buoc
nao truoc do thi view cu van doc duoc, schema tam de lai se duoc don o lan dung sau.

Doc lap voi app.settings (giong load_raw / build_core).
"""
import argparse
import datetime
import json
import logging
import math
import numbers
import os
import re
import secrets
import shlex
import subprocess
import sys
import time
from decimal import Decimal

from app.dw import build_core as bc
from app.dw import drive_fetch
from app.dw import load_raw as lr

log = logging.getLogger("build_sun_core")

# Ten hang (khai bao o build_core vi --check cua build_core cung can biet). DROP chi bao gio chay trong CORE_DB.
CORE_DB = bc.SUN_CORE_DB
VIEW = bc.SUN_CORE_VIEW
SRC = bc.SUN_CORE_SRC
# Ten schema nam trong dump (mes_core) va ban dung do dang cua moi nguon: la schema tam duy nhat duoc don
DUMP_SCHEMA = bc.SCHEMA
NEW = {src: s + "_new" for src, s in SRC.items()}
TMP_SCHEMAS = (DUMP_SCHEMA,) + tuple(NEW.values())
FACTORY_COL = "factory"
APP_PREFIX = "sun_build_sun_core_"
# B06: cau hoi "nhieu buoc" (line -> PO -> model -> vat tu con -> NCC) can toi 4 buoc; chat cho moi cau tra loi vai
# giay nen mot lan di graph phai duoi 1 giay ngay ca tu nut nhieu canh nhat
KG_WALK_STEPS = 4
KG_WALK_MAX_MS = 1000.0
# B40e: nua nguong van con cho du tru; cham toi day la graph dang day dan (nhieu canh su kien moi ngay) -> bao som
# bang WARNING de kip loc ngay / chan loai nut truoc khi --check bat dau SAI
KG_WALK_WARN_MS = 500.0
# B42: so nut trung tam in vao dong KG_QUALITY (bao cao dem). Dau dong co dinh: job_dem tim dung chuoi nay trong log
KG_QUALITY_TOP = 15
KG_QUALITY_TAG = "KG_QUALITY:"
# Tran so buoc walk_sql nhan: cao hon nhieu KG_WALK_STEPS (test di 10 buoc qua vong BOM) nhung chan so khong lo lam
# cau WITH RECURSIVE chay toi statement_timeout
KG_WALK_MAX_STEPS = 50
BIGINT_MIN, BIGINT_MAX = -(2 ** 63), 2 ** 63 - 1
# ASCII tuong minh: \d cua re nhan ca chu so Unicode ("４２", "١٢") ma int() doi duoc -> ma nut la lot vao SQL
_INT_STR = re.compile(r"^\s*-?[0-9]+\s*$", re.ASCII)

# Noi vao cuoi transaction doi ban, sau khi tao view, truoc COMMIT (nhu GRANT_TAIL cua build_core): khong co khoang
# view moi da hien ma chua cap quyen. Schema core/core_tms/core_djvn tao lai moi lan -> GRANT lai tuong minh moi lan,
# khong ALTER DEFAULT PRIVILEGES, khong GRANT cap DB. public cua sun_core de trong; van thu quyen PUBLIC/sun_reader
# phong khi ai tao bang o do. REASSIGN truoc: chu doi tuong co moi quyen bat ke GRANT. SELECT tren core_tms/core_djvn
# la bat buoc: view security_invoker kiem quyen cua NGUOI DOC tren bang nguon.
GRANT_TAIL = ("\n-- >>> B03g quyen {r}\n"
              "REASSIGN OWNED BY {r} TO CURRENT_USER;\n"
              "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, {r};\n"
              "REVOKE ALL ON SCHEMA public FROM PUBLIC, {r};\n"
              # B27d: large object khong thuoc schema nao -> REVOKE bang/schema o tren khong cham toi
              "DO $$ DECLARE r record; BEGIN\n"
              "  FOR r IN SELECT oid FROM pg_largeobject_metadata WHERE lomacl IS NOT NULL LOOP\n"
              "    EXECUTE format('REVOKE SELECT, UPDATE ON LARGE OBJECT %s FROM PUBLIC, {r}', r.oid);\n"
              "  END LOOP;\n"
              "END $$;\n"
              "GRANT USAGE ON SCHEMA {s} TO {r};\n"
              "GRANT SELECT ON ALL TABLES IN SCHEMA {s} TO {r};\n"
              .format(r=bc.READER_ROLE, s=", ".join(bc.SUN_CORE_SCHEMAS)))


class CoreError(bc.CoreError):
    """Loi dung/kiem sun_core."""


def _q(ident: str) -> str:
    try:
        return lr._q(ident)
    except lr.LoadError as e:
        raise CoreError(str(e))


# ----------------------------------------------------------------------------- goi Postgres
def _kill(app: str) -> None:
    # pg_stat_activity la cua ca cum: giet ca pg_dump (o DB raw) lan psql (o sun_core) cua lan dung nay. B20e: giet
    # LAP nhu build_core (phien ket noi sau lan giet dau, phien thoat cham) — dung chung bc._kill_build
    bc._kill_build(app, "postgres")


def _run(args: list, app: str, what: str, input_text=None) -> str:
    """Chay mot lenh trong container (lr._exec_prefix). Het DW_BUILD_TIMEOUT thi giet phien theo application_name:
    giet `docker exec` phia client KHONG dung tien trinh trong container, phien do van co the COMMIT."""
    timeout = lr.env_int("DW_BUILD_TIMEOUT", bc.DEFAULT_BUILD_TIMEOUT)
    try:
        p = subprocess.run(lr._exec_prefix() + args, input=input_text if input_text is not None else "",
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill(app)
        raise CoreError("%s qua %ds (DW_BUILD_TIMEOUT) — da huy, sun_core cu giu nguyen" % (what, timeout))
    except (OSError, lr.LoadError) as e:
        raise CoreError("khong chay duoc %s: %s" % (what, e))
    if p.returncode != 0:
        raise CoreError("%s thoat %d: %s" % (what, p.returncode, (p.stderr or "").strip()[-lr.STDERR_KEEP:]))
    return p.stdout or ""


def _script(sql: str, what: str) -> str:
    """Kich ban SQL trong CORE_DB, MOT transaction, lock_timeout/statement_timeout nhu build_core: mot phien dang doc
    view cu se lam DROP SCHEMA cho mai va moi nguoi doc moi xep hang sau no.

    B20e: han cuoi trong kich ban nhu build_core (bc.deadline_guards — xem bc._psql_script): psql trong container ket
    noi SAU lan giet (docker exec cham) tu dung o khoi dau, phien song qua lan giet khong COMMIT duoc sau han.
    Ong dump (pg_dump | psql -1) khong co han cuoi: dump muon chi COMMIT schema tam `mes_core` trong CORE_DB, lan
    dung sau don (cleanup) hoac vap "schema da co" va bao loi — khong bao gio doi ban core/core_tms/core_djvn."""
    timeout = lr.env_int("DW_BUILD_TIMEOUT", bc.DEFAULT_BUILD_TIMEOUT)
    app = APP_PREFIX + secrets.token_hex(6)
    head = "BEGIN;\nSET LOCAL lock_timeout = '%s';\nSET LOCAL statement_timeout = '%ds';\n" % (bc.lock_timeout(), timeout)
    args = ["psql", "-U", lr._pg_user(), "-d", "dbname=%s application_name=%s" % (CORE_DB, app), "-X", "-q",
            "-v", "ON_ERROR_STOP=1", "-f", "-"]
    first, last = bc.deadline_guards(timeout)
    return _run(args, app, what, head + first + sql + "\n" + last + "COMMIT;\n")


def _psql(sql: str, db: str = CORE_DB) -> list:
    return bc._psql(sql, db)


def ensure_db() -> None:
    if not lr.psql("SELECT 1 FROM pg_database WHERE datname = %s" % lr._lit(CORE_DB)):
        lr.psql("CREATE DATABASE %s" % _q(CORE_DB))
        log.info("tao DB %s", CORE_DB)


def cleanup() -> None:
    """Don schema tam cua lan dung truoc bi chet giua chung. CHI trong CORE_DB, chi ten hang TMP_SCHEMAS."""
    _script("".join("DROP SCHEMA IF EXISTS %s CASCADE;\n" % _q(s) for s in TMP_SCHEMAS), "don schema tam")


def dump(src: str, db: str) -> None:
    """pg_dump mes_core cua `db` vao CORE_DB roi doi ten thanh core_<nguon>_new.

    Chay ca ong `pg_dump | psql` BEN TRONG container: 2,7 GB khong qua docker exec ra may chu. pipefail: pg_dump chet
    giua chung thi psql van nhan EOF va COMMIT phan da doc -> phai lay ma loi cua ca ong. -O -x: khong mang chu so
    huu va GRANT cua DB raw sang (quyen o sun_core chi do GRANT_TAIL cap). --lock-wait-timeout nhu lock_timeout cua
    build_core. Dump tu dat statement_timeout = 0 -> tong thoi gian chan bang DW_BUILD_TIMEOUT phia Python."""
    bc.guard_db(db)
    if lr.parse_raw(db)[0] != src.lower():
        raise CoreError("tu choi dump %s cho nguon %s" % (db, src))
    app = APP_PREFIX + secrets.token_hex(6)
    user = shlex.quote(lr._pg_user())
    cmd = ("set -o pipefail; PGAPPNAME=%s pg_dump -U %s -n %s -O -x --lock-wait-timeout=%s -d %s | "
           "PGAPPNAME=%s psql -U %s -d %s -X -q -v ON_ERROR_STOP=1 -1"
           % (app, user, DUMP_SCHEMA, shlex.quote(bc.lock_timeout()), db, app, user, CORE_DB))
    _run(["sh", "-c", cmd], app, "dump %s.%s" % (db, DUMP_SCHEMA))
    _script("ALTER SCHEMA %s RENAME TO %s;\n" % (_q(DUMP_SCHEMA), _q(NEW[src])), "doi ten %s" % NEW[src])


def columns(schema: str) -> dict:
    """{bang: [(cot, kieu)]} theo thu tu cot, chi bang thuong (relkind r) cua `schema` trong CORE_DB."""
    out = {}
    for r in _psql("SELECT c.relname || '|' || a.attname || '|' || format_type(a.atttypid, a.atttypmod) FROM pg_class c "
                   "JOIN pg_namespace n ON n.oid = c.relnamespace JOIN pg_attribute a ON a.attrelid = c.oid "
                   "WHERE n.nspname = %s AND c.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped "
                   "ORDER BY c.relname, a.attnum" % lr._lit(schema)):
        t, c, typ = r.split("|", 2)
        out.setdefault(t, []).append((c, typ))
    return out


def compare(schemas: dict) -> tuple:
    """(loi, cot cua nguon dau). Moi nguon phai co DUNG ALL_TABLES; (ten, kieu) cot tung bang giong het giua cac
    nguon — view UNION ALL theo ten cot, lech kieu thi Postgres tu ep (hoac loi) am tham."""
    errs, cols = [], {}
    for src, s in schemas.items():
        cols[src] = columns(s)
        have = set(cols[src])
        for t in sorted(set(bc.ALL_TABLES) - have):
            errs.append("%s thieu bang %s" % (s, t))
        for t in sorted(have - set(bc.ALL_TABLES)):
            errs.append("%s co bang la %s" % (s, t))
    first, *rest = list(schemas)
    for other in rest:
        a, b = cols[first], cols[other]
        for t in bc.ALL_TABLES:
            if t not in a or t not in b:
                continue
            da, db_ = dict(a[t]), dict(b[t])
            for c in sorted(set(da) | set(db_)):
                if da.get(c) != db_.get(c):
                    errs.append("cot lech %s.%s: %s %s / %s %s" % (t, c, first, da.get(c, "khong co"), other,
                                                                   db_.get(c, "khong co")))
    return errs, cols[first]


def view_sql(cols: dict, schema: str = VIEW) -> str:
    """CREATE VIEW <schema>.<bang> cho moi bang ALL_TABLES co trong `cols`: factory = hang so cua nhanh, cot con lai
    theo TEN. `schema` khac VIEW chi dung cho --check (dung ban mong doi trong transaction ROLLBACK roi so)."""
    parts = ["CREATE SCHEMA %s;\n" % _q(schema)]
    for t in bc.ALL_TABLES:
        if t not in cols:
            continue
        rest = "".join(", " + _q(c) for c, _ in cols[t] if c != FACTORY_COL)
        branches = ["SELECT %s::text AS %s%s FROM %s.%s" % (lr._lit(lr.LIVE[src]), FACTORY_COL, rest, _q(s), _q(t))
                    for src, s in SRC.items()]
        parts.append("CREATE VIEW %s.%s WITH (security_invoker = true) AS\n%s;\n"
                     % (_q(schema), _q(t), "\nUNION ALL\n".join(branches)))
    return "".join(parts)


def swap_sql(dbs: dict, cols: dict) -> str:
    sql = "".join("DROP SCHEMA IF EXISTS %s CASCADE;\n" % _q(s) for s in bc.SUN_CORE_SCHEMAS)
    for src, s in SRC.items():
        sql += "ALTER SCHEMA %s RENAME TO %s;\n" % (_q(NEW[src]), _q(s))
        # Nguon cua ban sao: --check so voi DB raw moi nhat, lech thi sun_core da cu
        sql += "COMMENT ON SCHEMA %s IS %s;\n" % (_q(s), lr._lit(dbs[src]))
    return sql + view_sql(cols) + GRANT_TAIL


# ----------------------------------------------------------------------------- dung
def build() -> dict:
    """Dung lai sun_core. Tra {nguon: DB raw}, loi thi CoreError (ban cu giu nguyen)."""
    names = lr.list_dbs()
    dbs = {}
    for src in SRC:
        db = lr.newest_db(names, src)
        if not db:
            raise CoreError("%s: khong co DB raw nao — khong dung sun_core (can du hai nguon)" % src)
        dbs[src] = bc.guard_db(db)
    # Role truoc: GRANT_TAIL tro toi role, thieu role thi ca transaction doi ban ROLLBACK
    bc.ensure_reader()
    ensure_db()
    cleanup()
    for src, db in dbs.items():
        t0 = time.time()
        dump(src, db)
        log.info("%s: dump %s.%s -> %s.%s %.0f s", src, db, DUMP_SCHEMA, CORE_DB, NEW[src], time.time() - t0)
    errs, cols = compare(NEW)
    # Quan he/ham/policy la trong ban sao (vd view SECURITY DEFINER ai do dat vao mes_core) -> khong doi ban
    errs += bc._check_core_objects(CORE_DB, schemas=tuple(NEW.values()))
    if errs:
        raise CoreError("khong doi ban sun_core: %s" % bc._few(errs, 20))
    t0 = time.time()
    _script(swap_sql(dbs, cols), "doi ban sun_core")
    log.info("doi ban + tao view %s.* %.1f s", VIEW, time.time() - t0)
    return dbs


# ----------------------------------------------------------------------------- kiem
def _node_id(v) -> int:
    """Ma nut -> int trong khoang bigint, hoac CoreError. Danh sach loai nhan la dong (khong 'thu int() xem sao'):
    int() cat im lang float/Decimal/Fraction le (1.5 -> 1 = di nham nut) va nhan chuoi "4_2", "+5", chu so Unicode."""
    def bad() -> CoreError:
        # Chi repr khi that su bao loi: gia tri hop le ma __repr__ hong (lop con int) khong duoc lam hong duong di.
        # repr la ma cua nguoi goi -> nem gi cung duoc (ValueError int > 4300 chu so, TypeError, RuntimeError...)
        # va khong duoc lot ra thay CoreError
        try:
            shown = repr(v)[:80]
        except Exception:  # noqa: BLE001
            shown = "<%s>" % type(v).__name__
        return CoreError("ma nut khong phai so nguyen bigint: %s" % shown)

    if isinstance(v, bool):  # bool la con cua int (True -> 1)
        raise bad()
    if isinstance(v, numbers.Integral):
        n = int(v)
    elif isinstance(v, float):
        if not (math.isfinite(v) and v.is_integer()):
            raise bad()
        n = int(v)
    elif isinstance(v, Decimal):
        # is_finite truoc: so sanh sNaN nem loi. adjusted() > 18 (>= 10**19, ngoai bigint) chan TRUOC
        # to_integral_value/int(): Decimal('1E+10000000') lam int() dung so 10 trieu chu so, treo CPU
        if not v.is_finite():
            raise bad()
        if v.is_zero():
            n = 0  # 0E+10000000 van la 0; adjusted() cua no lon gia
        else:
            if v.adjusted() > 18 or v != v.to_integral_value():
                raise bad()
            n = int(v)
    elif isinstance(v, str):
        if not _INT_STR.match(v):
            raise bad()
        # int() nem ValueError tu 4300 chu so, dem CA so 0 dau -> bo dau va 0 dau truoc roi moi int() phan co nghia
        # (bigint toi da 19 chu so). Regex da chan '--5' nen toi da mot dau '-'
        t = v.strip()
        neg = t.startswith("-")
        d = t.lstrip("-").lstrip("0") or "0"
        if len(d) > 19:
            raise bad()
        n = -int(d) if neg else int(d)
    else:  # Fraction, list, None...
        raise bad()
    if not BIGINT_MIN <= n <= BIGINT_MAX:
        raise bad()
    return n


def _shown(v) -> str:
    # repr() cua doi tuong la co the nem loi bat ky -> thong bao loi khong duoc tu no lam hong (nhu _node_id)
    try:
        return repr(v)[:80]
    except Exception:  # noqa: BLE001
        return "<%s>" % type(v).__name__


def _walk_date(v, name: str) -> datetime.date:
    """Ngay loc cua walk_sql: CHI dung kieu datetime.date. datetime la lop con cua date (isinstance van dung) nhung
    mang gio -> cat ve ngay la doan y nguoi goi; str thi phai tu parse. Lop con khac cung khong: isoformat() cua no
    di thang vao SQL, ghi de duoc thanh chuoi bat ky."""
    if type(v) is not datetime.date:
        raise CoreError("%s phai la datetime.date: %s" % (name, _shown(v)))
    return v


def walk_sql(factory: str, node_type: str, node_id: int, steps: int = KG_WALK_STEPS, *, on_date=None, date_from=None,
             date_to=None, stop_types=None) -> str:
    """Cac nut (node_type:node_id) di toi duoc tu mot nut trong `steps` buoc theo core.kg_edge, CA HAI chieu, trong MOT
    nha may (ke ca nut dau). UNION (khong ALL) tren (loai, id, buoc): moi nut chi mo rong mot lan moi buoc, vong trong
    graph khong lam no. Moi buoc la hai lan tra index (src_type, src_id) / (dst_type, dst_id); factory la hang so cua
    nhanh view nen planner bo han nhanh nha may kia.

    B40e: on_date (mot ngay) HOAC date_from + date_to (ca hai): chi di canh co [first_date, last_date] giao khoang ngay.
    Moc NULL = khong gioi han phia do (canh danh muc 'chua' khong last_date, bom_con khong first_date van di duoc).
    stop_types: nut loai nay van co trong ket qua nhung khong lan tiep (vat tu noi toi hang nghin PO / NCC); nut dau
    luon lan. Khong truyen gi -> SQL giong het tung byte ban truoc B40e."""
    if factory not in lr.LIVE.values():
        raise CoreError("ma nha may la: %r" % (factory,))
    if not isinstance(node_type, str):
        raise CoreError("loai nut khong phai chuoi: %r" % (node_type,))
    # steps di thang vao SQL: bool (True -> 1) hay so am/le deu la loi goi, khong doan y
    if isinstance(steps, bool) or not isinstance(steps, int) or not 0 <= steps <= KG_WALK_MAX_STEPS:
        raise CoreError("so buoc phai la so nguyen 0..%d: %r" % (KG_WALK_MAX_STEPS, steps))
    node_id = _node_id(node_id)
    f = lr._lit(factory)
    d0 = d1 = None
    if on_date is not None:
        # Hai cach noi ngay cung luc -> khong biet nguoi goi muon cai nao
        if date_from is not None or date_to is not None:
            raise CoreError("on_date khong dung chung voi date_from / date_to")
        d0 = d1 = _walk_date(on_date, "on_date")
    elif date_from is not None or date_to is not None:
        # Mot dau khoang bo trong thuong la quen truyen, khong phai "tu dau thoi gian" -> bat truyen du
        if date_from is None or date_to is None:
            raise CoreError("can ca date_from lan date_to (%s, %s)" % (_shown(date_from), _shown(date_to)))
        d0, d1 = _walk_date(date_from, "date_from"), _walk_date(date_to, "date_to")
        if d0 > d1:
            raise CoreError("date_from %s sau date_to %s" % (d0, d1))
    edge = ""
    if d0 is not None:
        edge = (" AND (e.first_date IS NULL OR e.first_date <= DATE '%s') AND (e.last_date IS NULL OR e.last_date >= "
                "DATE '%s')" % (d1.isoformat(), d0.isoformat()))
    stop = ""
    if stop_types is not None:
        # str cung lap duoc (tung ky tu) -> "material" thanh m, a, t... ; chi nhan tuple / list / set
        if not isinstance(stop_types, (tuple, list, set, frozenset)) or not stop_types:
            raise CoreError("stop_types phai la tuple/list loai nut, khong rong: %s" % _shown(stop_types))
        # type is str: lop con cua str ghi de __eq__ thi `in KG_NODE_TYPES` dung voi gia tri bat ky
        bad = [x for x in stop_types if type(x) is not str or x not in bc.KG_NODE_TYPES]
        if bad:
            raise CoreError("stop_types co loai nut la: %s (hop le: %s)" % (", ".join(_shown(x) for x in bad),
                                                                            ", ".join(bc.KG_NODE_TYPES)))
        # sorted: cung tap loai -> cung chuoi SQL (set khong co thu tu)
        stop = " AND (w.d = 0 OR w.t NOT IN (%s))" % ", ".join(lr._lit(x) for x in sorted(set(stop_types)))
    # MHM-P2b1: rel cay KG ma walk khong di (B kg.rel.<vai>.di_walk: false, vd phan_loai: may cung loai o line khac khong
    # phai bang chung). Sinh tu B (bc.KG_WALK_BO_REL); rong -> SQL giong het tung byte ban truoc.
    if bc.KG_WALK_BO_REL:
        edge += " AND e.rel NOT IN (%s)" % ", ".join(lr._lit(x) for x in bc.KG_WALK_BO_REL)
    # Ngoac quanh so: `::` lien ket chat hon dau tru mot ngoi, -9223372036854775808::bigint la -(9223372036854775808::bigint)
    # -> tran bigint o dung gia tri nho nhat
    return ("WITH RECURSIVE w(t, i, d) AS (SELECT {t}::text, ({i})::bigint, 0 UNION "
            "SELECT n.t, n.i, w.d + 1 FROM w CROSS JOIN LATERAL ("
            "SELECT e.dst_type AS t, e.dst_id AS i FROM {v}.kg_edge e WHERE e.factory = {f} AND e.src_type = w.t "
            "AND e.src_id = w.i{g} UNION ALL "
            "SELECT e.src_type, e.src_id FROM {v}.kg_edge e WHERE e.factory = {f} AND e.dst_type = w.t "
            "AND e.dst_id = w.i{g}) n WHERE w.d < {s}{p}) "
            "SELECT DISTINCT t || ':' || i FROM w"
            .format(t=lr._lit(node_type), i=int(node_id), v=_q(VIEW), f=f, s=int(steps), g=edge, p=stop))


def _reader(sql: str, what: str) -> str:
    """Chay `sql` trong CORE_DB bang role sun_reader (nhu chatbot doc), qua stdin. Het gio chung DW_BUILD_TIMEOUT."""
    app = APP_PREFIX + secrets.token_hex(6)
    args = ["psql", "-U", bc.READER_ROLE, "-d", "dbname=%s application_name=%s" % (CORE_DB, app), "-X", "-q", "-A",
            "-t", "-v", "ON_ERROR_STOP=1", "-f", "-"]
    return _run(args, app, what, "SET statement_timeout = '%s';\n%s;\n" % (bc.CHECK_STATEMENT_TIMEOUT, sql))


def _check_walk(stats) -> list:
    """B06: moi nha may, tu nut nhieu canh nhat (vao + ra), di KG_WALK_STEPS buoc bang sun_reader: EXPLAIN ANALYZE
    Execution Time phai < KG_WALK_MAX_MS. Dem nut di toi truoc (cung la lan lam nong cache: do lan lanh la do dia, khong
    phai do graph). stats['kg_walk'] = {nha may: (nut dau, so nut toi, ms)}."""
    errs, out, out_d = [], {}, {}
    for fac in lr.LIVE.values():
        hub = _psql("WITH x AS (SELECT src_type AS t, src_id AS i FROM {v}.kg_edge WHERE factory = {f} UNION ALL "
                    "SELECT dst_type, dst_id FROM {v}.kg_edge WHERE factory = {f}) SELECT t || '|' || i FROM x "
                    "GROUP BY t, i ORDER BY count(*) DESC, t, i LIMIT 1".format(v=_q(VIEW), f=lr._lit(fac)))
        if not hub:
            errs.append("%s.kg_edge khong co canh nao cua %s" % (VIEW, fac))
            continue
        t, i = hub[0].split("|")
        sql = walk_sql(fac, t, int(i))
        try:
            n = int(_reader("SELECT count(*) FROM (%s) x" % sql, "dem nut di %d buoc" % KG_WALK_STEPS).strip())
            plan = _reader("EXPLAIN (ANALYZE, TIMING OFF) " + sql, "do %d buoc" % KG_WALK_STEPS)
        except bc.CoreError as e:
            errs.append("di %d buoc tu %s %s:%s bang %s: %s" % (KG_WALK_STEPS, fac, t, i, bc.READER_ROLE, str(e)[-300:]))
            continue
        ms = None
        for ln in plan.splitlines():
            if ln.strip().startswith("Execution Time:"):
                ms = float(ln.split(":", 1)[1].split()[0])
        if ms is None:
            errs.append("khong doc duoc Execution Time khi di %d buoc (%s)" % (KG_WALK_STEPS, fac))
            continue
        out[fac] = ("%s:%s" % (t, i), n, ms)
        log.info("%s: di %d buoc tu %s:%s (nut nhieu canh nhat) -> %d nut, %.1f ms", fac, KG_WALK_STEPS, t, i, n, ms)
        dated = _walk_dated(fac, t, int(i))
        if dated:
            out_d[fac] = dated
        if ms >= KG_WALK_MAX_MS:
            errs.append("di %d buoc tu %s %s:%s mat %.1f ms >= %.0f ms" % (KG_WALK_STEPS, fac, t, i, ms, KG_WALK_MAX_MS))
        elif ms >= KG_WALK_WARN_MS:
            # Chua SAI: chi bao som de kip loc ngay / stop_types truoc khi cham KG_WALK_MAX_MS
            log.warning("%s: di %d buoc tu %s:%s mat %.1f ms >= %.0f ms (nguong canh bao, SAI tu %.0f ms)", fac,
                        KG_WALK_STEPS, t, i, ms, KG_WALK_WARN_MS, KG_WALK_MAX_MS)
    stats["kg_walk"] = out
    stats["kg_walk_date"] = out_d
    return errs


def _walk_dated(fac: str, t: str, i: int):
    """B40f(3): do them walk co on_date (kieu G10b/G11 se goi) tu cung nut, ngay = first_date muon nhat cua canh su kien
    cham nut do (cach do tay B40e 29/09). Chi ghi log, KHONG SAI: nguong SAI van dat tren walk khong loc (truong hop xau
    nhat); con so nay de thay walk loc ngay co giu duoi 100 ms khi graph day dan. -> (ngay, so nut, ms) hoac None."""
    try:
        d = _psql("SELECT coalesce(max(first_date)::text, '') FROM {v}.kg_edge WHERE factory = {f} AND time_kind = "
                  "'su_kien' AND ((src_type = {t} AND src_id = {i}) OR (dst_type = {t} AND dst_id = {i}))"
                  .format(v=_q(VIEW), f=lr._lit(fac), t=lr._lit(t), i=int(i)))
        d = d[0].strip() if d else ""
        if not d:
            log.info("%s: %s:%s khong co canh su kien nao -> khong do walk loc ngay", fac, t, i)
            return None
        sql = walk_sql(fac, t, i, on_date=datetime.date.fromisoformat(d))
        n = int(_reader("SELECT count(*) FROM (%s) x" % sql, "dem nut di %d buoc ngay %s" % (KG_WALK_STEPS, d)).strip())
        plan = _reader("EXPLAIN (ANALYZE, TIMING OFF) " + sql, "do %d buoc ngay %s" % (KG_WALK_STEPS, d))
    except (bc.CoreError, ValueError) as e:
        log.warning("%s: khong do duoc walk loc ngay tu %s:%s: %s", fac, t, i, str(e)[-300:])
        return None
    ms = None
    for ln in plan.splitlines():
        if ln.strip().startswith("Execution Time:"):
            ms = float(ln.split(":", 1)[1].split()[0])
    if ms is None:
        log.warning("%s: khong doc duoc Execution Time cua walk loc ngay %s", fac, d)
        return None
    log.info("%s: di %d buoc tu %s:%s on_date %s -> %d nut, %.1f ms", fac, KG_WALK_STEPS, t, i, d, n, ms)
    return d, n, ms


def _check_objects() -> list:
    """Quan he/ham/policy/event trigger cua CORE_DB: core_* chi 29 bang + clean_text, core chi 29 view
    security_invoker, public rong, khong schema nao khac (ke ca schema tam de lai cua lan dung loi).
    B30c: eq/eq_tms/eq_djvn (du lieu may, load_eq) khong phai schema la; noi dung cua chung do load_eq --check kiem."""
    errs = bc._check_core_objects(CORE_DB, schemas=tuple(SRC.values()), views=(VIEW,))
    for s in _psql("SELECT nspname FROM pg_namespace WHERE nspname NOT IN (%s, 'public', 'information_schema') "
                   "AND nspname !~ '^pg_' ORDER BY 1" % bc._lits(bc.SUN_CORE_SCHEMAS + bc.EQ_SCHEMAS)):
        errs.append("schema la %s trong %s" % (s, CORE_DB))
    for r in _psql("SELECT relname || ' (' || relkind::text || ')' FROM pg_class WHERE relnamespace = "
                   "'public'::regnamespace AND relkind IN ('r', 'v', 'm', 'p', 'f', 'S') ORDER BY 1"):
        errs.append("quan he la public.%s trong %s" % (r, CORE_DB))
    for r in _psql("SELECT proname || '(' || oidvectortypes(proargtypes) || ')' FROM pg_proc WHERE pronamespace = "
                   "'public'::regnamespace ORDER BY 1"):
        errs.append("ham la public.%s trong %s" % (r, CORE_DB))
    return errs


VIEW_EXPECT = "core_kiem"


def _check_view_defs() -> list:
    """View core.<bang> phai DUNG la ban build() se sinh tu cot hien tai cua core_tms: dem dong theo factory khong bat
    view sai NOI DUNG cung so dong (NULL::numeric AS qty, them cot 'Nguyen' AS hr — tester B03g). Dung ban mong doi vao
    schema VIEW_EXPECT trong MOT transaction ROLLBACK (khong de lai gi), so pg_get_viewdef (md5, dinh nghia nhieu dong)
    va (ten, kieu) cot theo thu tu voi view that — ca hai doc trong CUNG phien nen search_path giong nhau."""
    cols = {t: c for t, c in columns(SRC["TMS"]).items() if t in bc.ALL_TABLES}
    if not cols:
        return []  # thieu bang core_tms da duoc compare() bao
    sel = []
    for t in cols:
        for s in (VIEW_EXPECT, VIEW):
            sel.append("SELECT %s || '|' || %s || '|' || coalesce((SELECT md5(pg_get_viewdef(c.oid)) || '|' || "
                       "(SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY "
                       "a.attnum) FROM pg_attribute a WHERE a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped) "
                       "FROM pg_class c WHERE c.relkind = 'v' AND c.relname = %s AND c.relnamespace = (SELECT oid FROM "
                       "pg_namespace WHERE nspname = %s)), '-|khong co view')"
                       % (lr._lit(s), lr._lit(t), lr._lit(t), lr._lit(s)))
    app = APP_PREFIX + secrets.token_hex(6)
    args = ["psql", "-U", lr._pg_user(), "-d", "dbname=%s application_name=%s" % (CORE_DB, app), "-X", "-q", "-A", "-t",
            "-v", "ON_ERROR_STOP=1", "-f", "-"]
    try:
        # view_sql trong try: ten cot la ("I_Phone " them vao ca hai ben — B03g2) lam _q tu choi; phai thanh MOT loi
        # trong danh sach chu khong nem ra ngoai lam mat cac loi khac (vd cot cam) cua check_errs
        sql = ("BEGIN;\nSET LOCAL lock_timeout = '%s';\nSET LOCAL statement_timeout = '%s';\n%s%s;\nROLLBACK;\n"
               % (bc.CHECK_LOCK_TIMEOUT, bc.CHECK_STATEMENT_TIMEOUT, view_sql(cols, VIEW_EXPECT),
                  "\nUNION ALL ".join(sel)))
        out = _run(args, app, "dung view mong doi", sql)
    except bc.CoreError as e:
        return ["khong so duoc dinh nghia view %s: %s" % (VIEW, str(e)[-300:])]
    got = {}
    for ln in out.splitlines():
        if ln.count("|") >= 3:
            s, t, md5, cl = ln.split("|", 3)
            got[(s, t)] = (md5, cl)
    errs = []
    for t in cols:
        exp, act = got.get((VIEW_EXPECT, t)), got.get((VIEW, t))
        if not exp or not act:
            errs.append("khong doc duoc dinh nghia view %s.%s" % (VIEW, t))
        elif act[1] != exp[1]:
            errs.append("view %s.%s sai cot: co [%s], dung ra [%s]" % (VIEW, t, act[1], exp[1]))
        elif act[0] != exp[0]:
            errs.append("view %s.%s sai dinh nghia (khac ban build_sun_core sinh ra) — dung lai" % (VIEW, t))
    return errs


def _check_forbidden(schemas) -> list:
    """Cot cam (build_core.FORBIDDEN_COLUMNS + FORBIDDEN_BY_TABLE) trong ban sao core_*. Truoc B03g2 chi dua vao
    build_core --check cua nguon; nhung cung mot cot cam co mat o CA HAI ben thi compare() khong thay lech va view
    core.* se phat no cho sun_reader. So ten sau strip().lower() nhu build_core (cot ngoac kep "I_Phone ")."""
    errs = []
    for s in schemas:
        for t, cols in sorted(columns(s).items()):
            for c, _ in cols:
                name = c.strip().lower()
                if name in bc.FORBIDDEN_COLUMNS or name in bc.FORBIDDEN_BY_TABLE.get(t, ()):
                    errs.append("cot cam %s.%s.%s" % (s, t, c))
    return errs


def _counts(db: str, schema: str, tables, factory=None) -> dict:
    """{bang: (so dong, so dong factory khac `factory`)} bang MOT cau (moi lan goi la mot docker exec; 19 bang x hai
    DB x hai nguon goi rieng thi --check cham gap chuc lan). `tables` = {bang: co cot factory khong}."""
    parts = []
    for t, has_f in tables.items():
        odd = ("count(*) FILTER (WHERE %s IS DISTINCT FROM %s)" % (_q(FACTORY_COL), lr._lit(factory))
               if factory and has_f else "0")
        parts.append("SELECT %s || '|' || count(*) || '|' || %s FROM %s.%s" % (lr._lit(t), odd, _q(schema), _q(t)))
    if not parts:
        return {}
    out = {}
    for r in _psql("\nUNION ALL ".join(parts), db):
        t, n, odd = r.split("|")
        out[t] = (int(n), int(odd))
    return out


def check_errs(stats=None) -> list:
    """Danh sach loi cua sun_core (rong = dat). `stats` nhan {bang: {nha may: so dong}}. B05r: moi cau vao CORE_DB
    di chung mot phien psql (bc._check_session); cau vao DB raw (_counts), sun_reader (_reader) va kich ban
    ROLLBACK cua _check_view_defs van la tien trinh rieng."""
    with bc._check_session(CORE_DB):
        return _check_errs_all(stats)


def _check_errs_all(stats=None) -> list:
    stats = {} if stats is None else stats
    names = lr.list_dbs()
    if CORE_DB not in names:
        return ["chua co DB %s" % CORE_DB]
    errs = _check_objects()
    # B30c: schema eq_* chi co khi load_eq da chay it nhat mot lan -> chi dua schema DANG CO vao danh sach doc duoc
    # (has_schema_privilege tren schema khong ton tai la loi, va sun_core moi dung chua co eq la hop le)
    eq = tuple(_psql("SELECT nspname FROM pg_namespace WHERE nspname IN (%s) ORDER BY 1" % bc._lits(bc.EQ_SCHEMAS)))
    errs += bc._check_reader(CORE_DB, schemas=bc.SUN_CORE_SCHEMAS + eq)
    cerrs, _ = compare(SRC)
    errs += cerrs
    errs += _check_forbidden(SRC.values())
    errs += _check_view_defs()
    comments = dict(r.split("|", 1) for r in _psql(
        "SELECT nspname || '|' || coalesce(obj_description(oid, 'pg_namespace'), '') FROM pg_namespace "
        "WHERE nspname IN (%s)" % bc._lits(SRC.values())))
    want = {}
    for src, s in SRC.items():
        raw = lr.newest_db(names, src)
        if not raw:
            errs.append("%s: khong co DB raw nao" % src)
            continue
        if s not in comments:
            errs.append("thieu schema %s" % s)
            continue
        if comments[s] != raw:
            errs.append("%s dung tu %r, DB raw moi nhat la %s — sun_core da cu, dung lai" % (s, comments[s], raw))
        fac = lr.LIVE[src]
        tables = {t: any(c == FACTORY_COL for c, _ in cols) for t, cols in columns(s).items() if t in bc.ALL_TABLES}
        try:
            got = _counts(CORE_DB, s, tables, fac)
            src_n = _counts(raw, DUMP_SCHEMA, {t: False for t in tables})
        except bc.CoreError as e:
            errs.append("dem %s / %s.%s: %s" % (s, raw, DUMP_SCHEMA, str(e)[-300:]))
            continue
        for t in tables:
            n, odd = got[t]
            want.setdefault(t, {})[fac] = n
            if n != src_n[t][0]:
                errs.append("so dong lech %s.%s = %d, %s.%s.%s = %d" % (s, t, n, raw, DUMP_SCHEMA, t, src_n[t][0]))
            if odd:
                errs.append("%s.%s co %d dong factory khac %s (view ghi hang so %s cho ca bang)"
                            % (s, t, odd, fac, fac))
    # View: moi nha may dung so dong cua bang nguon cua no -> bat view ghi sai hang so / tro nham nhanh
    views = [t for t in _psql("SELECT relname FROM pg_class WHERE relkind = 'v' AND relnamespace = "
                              "(SELECT oid FROM pg_namespace WHERE nspname = %s)" % lr._lit(VIEW)) if t in bc.ALL_TABLES]
    for t in bc.ALL_TABLES:
        if t not in views:
            errs.append("thieu view %s.%s" % (VIEW, t))
    got = {}
    if views:
        f = _q(FACTORY_COL)
        try:
            for r in _psql("\nUNION ALL ".join("SELECT %s || '|' || %s || '|' || count(*) FROM %s.%s GROUP BY %s"
                                               % (lr._lit(t), f, _q(VIEW), _q(t), f) for t in views)):
                t, fac, cnt = r.split("|")
                got.setdefault(t, {})[fac] = int(cnt)
        except bc.CoreError as e:
            errs.append("doc view %s.*: %s" % (VIEW, str(e)[-300:]))
            views = []
    for t in views:
        g = got.get(t, {})
        stats[t] = g
        exp = {k: v for k, v in want.get(t, {}).items() if v}
        if g != exp:
            errs.append("view %s.%s theo factory %s, bang nguon %s" % (VIEW, t, g, exp))
    # Thieu view kg_edge da la loi "thieu view" o tren
    if bc.KG_EDGE_TABLE in views:
        errs += _check_walk(stats)
        if bc.KG_NODE_TABLE in views:
            q = kg_quality()
            if q is not None:
                stats["kg_quality"] = q
    return errs


def kg_quality() -> dict:
    """B42: so do chat luong graph tren view core.kg_node / core.kg_edge (ca hai nha may), cho bao cao dem so voi dem
    truoc. Chi do, KHONG SAI: graph thua / mo coi la tinh trang du lieu MES, khong phai loi dung kho; tut so do thi
    job_dem canh bao. Loi doc view -> WARNING + None (bao cao ghi "khong co so do"), khong lam --check SAI vi mot
    phep do.
      nut      {nha may: {loai: so nut}}
      canh     {nha may: {rel: [so canh, so canh co first_date hoac last_date]}}
      mo_coi   {nha may: {loai: [so nut, so nut khong co canh nao (ca vao lan ra)]}}
      trung_tam [[nha may, loai, id, bac, ma], ...] KG_QUALITY_TOP nut nhieu dong kg_edge cham nhat (canh muc ngay la
               mot dong moi ngay/ca -> bac do muc "dong canh", cung cach do tay 27/09)
      bom      {nha may: [so nut vat tu, so vat tu la cha hoac con trong it nhat mot canh bom_con]}"""
    v, e, n = _q(VIEW), _q(bc.KG_EDGE_TABLE), _q(bc.KG_NODE_TABLE)
    out = {"nut": {}, "canh": {}, "mo_coi": {}, "trung_tam": [], "bom": {}}
    try:
        for r in _psql("SELECT concat_ws('|', 'n', factory, node_type, count(*)) FROM {v}.{n} GROUP BY factory, "
                       "node_type UNION ALL SELECT concat_ws('|', 'e', factory, rel, count(*), count(*) FILTER (WHERE "
                       "first_date IS NOT NULL OR last_date IS NOT NULL)) FROM {v}.{e} GROUP BY factory, rel"
                       .format(v=v, n=n, e=e)):
            k, fac, name, cnt = r.split("|", 3)
            if k == "n":
                out["nut"].setdefault(fac, {})[name] = int(cnt)
            else:
                a, b = cnt.split("|")
                out["canh"].setdefault(fac, {})[name] = [int(a), int(b)]
        # UNION (khong ALL): nut chi can co MOT canh la het mo coi; ghep theo (factory, loai, id) vi id hai nha may
        # trung nhau
        for r in _psql("WITH d AS (SELECT factory, src_type AS t, src_id AS i FROM {v}.{e} UNION SELECT factory, "
                       "dst_type, dst_id FROM {v}.{e}) SELECT concat_ws('|', x.factory, x.node_type, count(*), "
                       "count(*) FILTER (WHERE d.i IS NULL)) FROM {v}.{n} x LEFT JOIN d ON d.factory = x.factory AND "
                       "d.t = x.node_type AND d.i = x.node_id GROUP BY x.factory, x.node_type".format(v=v, n=n, e=e)):
            fac, t, a, b = r.split("|")
            out["mo_coi"].setdefault(fac, {})[t] = [int(a), int(b)]
        # Ma de cuoi (co the chua '|'); min(code): nut trung (node_type, node_id) da la loi --check cua build_core
        for r in _psql("WITH x AS (SELECT factory AS f, src_type AS t, src_id AS i FROM {v}.{e} UNION ALL SELECT "
                       "factory, dst_type, dst_id FROM {v}.{e}), g AS (SELECT f, t, i, count(*) AS b FROM x GROUP BY "
                       "f, t, i ORDER BY b DESC, f, t, i LIMIT {k}) SELECT concat_ws('|', g.f, g.t, g.i, g.b, "
                       "coalesce((SELECT min(y.code) FROM {v}.{n} y WHERE y.factory = g.f AND y.node_type = g.t AND "
                       "y.node_id = g.i), '')) FROM g ORDER BY g.b DESC, g.f, g.t, g.i"
                       .format(v=v, n=n, e=e, k=int(KG_QUALITY_TOP))):
            fac, t, i, b, code = r.split("|", 4)
            out["trung_tam"].append([fac, t, int(i), int(b), code])
        for r in _psql("WITH b AS (SELECT factory, src_id AS i FROM {v}.{e} WHERE rel = 'bom_con' UNION SELECT "
                       "factory, dst_id FROM {v}.{e} WHERE rel = 'bom_con') SELECT concat_ws('|', x.factory, count(*), "
                       "count(b.i)) FROM {v}.{n} x LEFT JOIN b ON b.factory = x.factory AND b.i = x.node_id "
                       "WHERE x.node_type = 'material' GROUP BY x.factory".format(v=v, n=n, e=e)):
            fac, a, b = r.split("|")
            out["bom"][fac] = [int(a), int(b)]
    except (bc.CoreError, ValueError) as ex:
        log.warning("khong do duoc chat luong graph: %s", str(ex)[-300:])
        return None
    return out


def check() -> bool:
    stats = {}
    try:
        errs = check_errs(stats)
    except (bc.CoreError, lr.LoadError) as e:
        errs = [str(e)]
    for e in errs:
        log.error("%s: %s", CORE_DB, e)
    for t in bc.ALL_TABLES:
        if t in stats:
            v = stats[t]
            log.info("%s.%s.%s: %s, tong %d", CORE_DB, VIEW, t, ", ".join("%s %d" % kv for kv in sorted(v.items())),
                     sum(v.values()))
    for fac, (start, n, ms) in sorted((stats.get("kg_walk") or {}).items()):
        log.info("%s: %s di %d buoc tu %s: %d nut, %.1f ms (nguong %.0f ms)", CORE_DB, fac, KG_WALK_STEPS, start, n, ms,
                 KG_WALK_MAX_MS)
    for fac, (d, n, ms) in sorted((stats.get("kg_walk_date") or {}).items()):
        log.info("%s: %s di %d buoc loc on_date %s: %d nut, %.1f ms", CORE_DB, fac, KG_WALK_STEPS, d, n, ms)
    log.info("%s: %s", CORE_DB, "DAT" if not errs else "SAI (%d loi)" % len(errs))
    # B42: mot dong JSON cuoi check(), job_dem doc lai gan vao ban ghi buoc va bao cao dem (khong co view kg_* ->
    # khong in)
    if stats.get("kg_quality") is not None:
        log.info("%s %s", KG_QUALITY_TAG, json.dumps(stats["kg_quality"], ensure_ascii=False, sort_keys=True,
                                                     separators=(",", ":")))
    return not errs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Dung DB sun_core gop mes_core cua hai nha may")
    ap.add_argument("--dest", default=None, help="thu muc chua load_raw.lock (mac dinh giong drive_fetch/load_raw)")
    ap.add_argument("--check", action="store_true", help="chi kiem sun_core, khong dung")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(asctime)s %(levelname)s %(message)s")
    if a.check:
        try:
            ok = check()
        except (bc.CoreError, lr.LoadError, OSError) as e:
            log.error("%s", e)
            ok = False
        log.info("KIEM: %s", "DAT" if ok else "SAI")
        return 0 if ok else 1

    dest = a.dest or drive_fetch.default_dest()
    os.makedirs(dest, exist_ok=True)
    token = lr.acquire_lock(dest)
    if not token:
        log.error("load_raw.lock dang bi giu (dang nap mes_raw / dung mes_core) — khong dung sun_core")
        return 1
    t0 = time.time()
    try:
        dbs = build()
    except (bc.CoreError, lr.LoadError, OSError) as e:
        log.error("%s (sun_core cu giu nguyen)", e)
        return 1
    finally:
        lr.release_lock(dest, token)
    log.info("KET QUA: DU %s, %.0f s", dbs, time.time() - t0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
