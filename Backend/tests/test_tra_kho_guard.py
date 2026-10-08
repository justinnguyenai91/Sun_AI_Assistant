# -*- coding: utf-8 -*-
"""B10s1 — cong an toan tra_kho: kiem_sql (tra_kho_guard) + chay (tra_kho) tren kho gia.

  (a) danh sach trang = CREATE TABLE trong app/dw/sql/core_*.sql (tinh lai doc lap), trung ALL_TABLES, view core
      cua moi bang co cot factory (build_sun_core.view_sql)
  (b) tests/tra_kho_doc.yaml: 20 cau doc bi tu choi DUNG ly do, 10 cau hop le qua, dung bang
  (c) cau viet lai: dung khuon SELECT * FROM (...) LIMIT 200, moi core.X boc (SELECT * FROM core.X WHERE factory = $1),
      khong ';', khong chu thich, so sanh NGUYEN chuoi voi cau dung tay
  (d) lop dau vao: hoa/thuong, tu khoa trong chuoi/chu thich, '--' '/*' '' trong chuoi, CTE, "core"."x", Unicode/
      khoang trang la, ky tu dieu khien, ;, ham nguy hiem, ngoai danh sach trang, rong/chi chu thich, qua dai
  (e) chay(): asyncpg gia — giao dich readonly=True, SET LOCAL statement_timeout truoc cau, tham so $1 = nha may,
      tu choi/sai nha may/kho tat -> 0 ket noi, loi Postgres co mat khau -> da che, gia tri Decimal/NaN/ngay
  (f) dot bien tren BAN SAO trong tempfile.mkdtemp(): bo tach chuoi/chu thich, bo kiem ';', bo boc factory, bo
      LIMIT, bo readonly -> bo nay phai bat (ban sao khong dot bien phai DAT)
  (g) khong dung toi duong cu: cau tra_kho khong nam trong dw_reader.ALL_SQL, _run van tu choi no

Chay:  python tests/test_tra_kho_guard.py          (tu thu muc Backend; khong MES / Groq / sun_dw)
       python tests/test_tra_kho_guard.py --that   (chay THAT mot lan: can DW_READ_DSN + DW_READER_PASSWORD, doc
                                                    kho qua sun_reader, LIMIT nho; khong in DSN / mat khau)
"""
import asyncio
import datetime
import decimal
import importlib.util
import io
import os
import re
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import asyncpg  # noqa: E402
import yaml  # noqa: E402

from app.adapters import dw_reader  # noqa: E402
from app.adapters import tra_kho as TK  # noqa: E402
from app.adapters import tra_kho_guard as G  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ---------------------------------------------------------------- (a) danh sach trang
def whitelist_cases():
    from app.dw import build_core as bc
    from app.dw import build_sun_core as bsc

    # Tinh lai doc lap (khong regex cua module): tung dong co "CREATE TABLE mes_core_new." ngoai chu thich
    want = set()
    sql_dir = os.path.join(BACKEND, "app", "dw", "sql")
    for fn in sorted(os.listdir(sql_dir)):
        if not (fn.startswith("core_") and fn.endswith(".sql")):
            continue
        with open(os.path.join(sql_dir, fn), encoding="utf-8") as f:
            for line in f:
                code = line.split("--", 1)[0]
                key = "CREATE TABLE mes_core_new."
                if key in code.upper().replace("MES_CORE_NEW.", "mes_core_new."):
                    rest = code[code.upper().index("CREATE TABLE MES_CORE_NEW.") + len(key):]
                    want.add(re.match(r"[A-Za-z0-9_]+", rest).group(0).lower())
    check("(a) danh sach trang = CREATE TABLE trong core_*.sql (%d bang)" % len(want), G.BANG == frozenset(want))
    check("(a) danh sach trang khong rong (>= 30 bang)", len(G.BANG) >= 30)
    check("(a) danh sach trang = ALL_TABLES cua build_core (bang nao cung co view core.*)",
          G.BANG == frozenset(bc.ALL_TABLES))
    vs = bsc.view_sql({t: [("x", "text")] for t in G.BANG})
    for t in sorted(G.BANG):
        m = re.search(r'CREATE VIEW "?core"?\."?%s"? .*?;\n' % t, vs, re.S)
        check("(a) view core.%s co cot factory hang so moi nhanh" % t,
              m is not None and m.group(0).count("::text AS \"factory\"") + m.group(0).count("::text AS factory") >= 2)
    # Cau SQL do (do_*.sql) khong phai bang kho
    check("(a) khong doc do_*.sql", not any(t.startswith("do_") for t in G.BANG))
    # Thu muc khong co SQL -> danh sach rong -> moi cau bi tu choi (khong mo rong)
    t = tempfile.mkdtemp(prefix="b10s1_")
    try:
        check("(a) thu muc SQL rong -> danh sach trang rong", G.bang_tu_sql(t) == frozenset())
        with open(os.path.join(t, "core_x.sql"), "w", encoding="utf-8") as f:
            f.write("-- CREATE TABLE mes_core_new.trong_chu_thich AS\nCREATE TABLE mes_core_new.Bang_A AS SELECT 1;\n")
        check("(a) CREATE trong chu thich khong thanh bang; ten ha chu thuong",
              G.bang_tu_sql(t) == frozenset({"bang_a"}))
    finally:
        shutil.rmtree(t)


# ---------------------------------------------------------------- (b) bo 30 cau
def load_yaml():
    with open(os.path.join(HERE, "tra_kho_doc.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def yaml_cases(g, out=None):
    """Tra so loi; out != None -> ghi ten loi vao out (dung cho dot bien)."""
    data = load_yaml()
    bad = 0

    def ck(name, cond):
        nonlocal bad
        if not cond:
            bad += 1
            if out is not None:
                out.append(name)
        if out is None:
            check(name, cond)

    ck("(b) du 20 cau doc", len(data["doc"]) == 20)
    ck("(b) du 10 cau hop le", len(data["hop_le"]) == 10)
    for c in data["doc"]:
        r = g.kiem_sql(c["sql"])
        ck("(b) %s bi tu choi (%s)" % (c["id"], c["vi_sao"]), not r.ok and r.sql == "")
        ck("(b) %s ly do dung cho: can '%s', co '%s'" % (c["id"], c["ly_do"], r.ly_do), c["ly_do"].lower() in r.ly_do.lower())
    for c in data["hop_le"]:
        r = g.kiem_sql(c["sql"])
        ck("(b) %s qua cong (%s) — ly do: %s" % (c["id"], c["vi_sao"], r.ly_do), r.ok)
        ck("(b) %s bang doc = %s (co %s)" % (c["id"], c["bang"], list(r.bang)), list(r.bang) == c["bang"])
        ck("(b) %s cau ra dung khuon" % c["id"], khuon_ok(r.sql, r.bang))
    return bad


_KHUON_DAU = "SELECT * FROM (\n"
_KHUON_CUOI = "\n) AS tra_kho_kq LIMIT 200"


def khuon_ok(sql, bang):
    if not (sql.startswith(_KHUON_DAU) and sql.endswith(_KHUON_CUOI)):
        return False
    if ";" in _bo_chuoi(sql) or "--" in _bo_chuoi(sql) or "/*" in _bo_chuoi(sql):
        return False
    body = _bo_chuoi(sql[len(_KHUON_DAU):-len(_KHUON_CUOI)])
    # Moi lan nhac core. deu nam trong khuon loc nha may
    n_core = len(re.findall(r"\bcore\s*\.", body, re.I))
    n_boc = len(re.findall(r"\(SELECT \* FROM core\.([a-z_0-9]+) WHERE factory = \$1\)", body))
    if n_core == 0 or n_core != n_boc or body.count("$") != n_boc:
        return False
    return set(re.findall(r"FROM core\.([a-z_0-9]+) WHERE factory", body)) == set(bang)


def _bo_chuoi(s):
    return re.sub(r"'(?:[^']|'')*'", "''", s)


# ---------------------------------------------------------------- (c) cau viet lai, so nguyen chuoi
def rewrite_cases():
    r = G.kiem_sql("SELECT line_code FROM core.dim_org WHERE state <> 'DELETED' -- het")
    check("(c) cau ra = dung nguyen chuoi dung tay (khong alias -> AS ten bang)",
          r.sql == "SELECT * FROM (\nSELECT line_code FROM (SELECT * FROM core.dim_org WHERE factory = $1) AS dim_org "
                   "WHERE state <> 'DELETED'\n) AS tra_kho_kq LIMIT 200")
    r = G.kiem_sql("select o.po_no from core.fact_production_order as o join core.dim_org g on g.line_id = o.line_id")
    check("(c) alias AS / alias tran giu nguyen, khong them AS",
          r.sql == "SELECT * FROM (\nselect o . po_no from (SELECT * FROM core.fact_production_order WHERE factory = $1)"
                   " as o join (SELECT * FROM core.dim_org WHERE factory = $1) g on g . line_id = o . line_id"
                   "\n) AS tra_kho_kq LIMIT 200")
    r = G.kiem_sql('SELECT "line_code" FROM "core"."dim_org" "o"')
    check("(c) dinh danh ngoac kep thuong -> ten tran",
          r.ok and '"' not in r.sql and "(SELECT * FROM core.dim_org WHERE factory = $1) o" in r.sql)
    r = G.kiem_sql("SELECT a.line_code FROM core.dim_org a, core.dim_org b WHERE a.line_id = b.line_id")
    check("(c) FROM a, b: ca hai bang deu boc", r.ok and r.sql.count("WHERE factory = $1") == 2 and r.bang == ("dim_org",))
    r = G.kiem_sql("SELECT x FROM (SELECT line_code AS x FROM core.dim_org) s UNION ALL "
                   "SELECT material_code FROM core.dim_material")
    check("(c) truy van con trong FROM + UNION ALL", r.ok and r.bang == ("dim_org", "dim_material")
          and r.sql.count("WHERE factory = $1") == 2)
    r = G.kiem_sql("SELECT * FROM core.dim_org LIMIT 100000")
    check("(c) LIMIT lon cua nguoi viet van bi boc LIMIT 200", r.ok and r.sql.endswith(") AS tra_kho_kq LIMIT 200"))
    # Khop dau/duoi: giu dau va duoi cau hop le, thay ruot -> cau ra van phai la cau dung lai, khong lot ruot goc
    r = G.kiem_sql("SELECT line_code FROM core.dim_org WHERE 1 = 1 /* ; DROP TABLE x; */ AND state <> 'x'")
    check("(c) ruot chu thich khong lot sang cau ra", r.ok and "DROP" not in r.sql and "/*" not in r.sql)


# ---------------------------------------------------------------- (d) lop dau vao
QUA = [
    ("hoa/thuong lan", "select Count(*) FROM CORE.DIM_ORG WhErE State <> 'x'"),
    ("tab / xuong dong / CRLF", "SELECT\tcount(*)\r\nFROM\n\tcore.dim_org"),
    ("tu khoa cam trong chuoi", "SELECT count(*) FROM core.dim_org WHERE line_name = 'DELETE; DROP TABLE core.x'"),
    ("'--' va '/*' trong chuoi, ma phia sau con", "SELECT count(*) FROM core.dim_org WHERE line_code = '--' AND state = '/*'"),
    ("'' trong chuoi", "SELECT count(*) FROM core.dim_org WHERE line_name = 'it''s -- x'"),
    ("; trong chuoi", "SELECT count(*) FROM core.dim_org WHERE line_name = 'a;b'"),
    ("tieng Viet / Han trong chuoi", "SELECT count(*) FROM core.dim_org WHERE line_name IN ('Dây chuyền', '라인')"),
    ("chu thich cuoi cau", "SELECT count(*) FROM core.dim_org -- het cau"),
    ("chu thich khoi", "SELECT /* dem */ count(*) FROM core.dim_org"),
    ("CTE noi tiep theo thu tu",
     "WITH a AS (SELECT line_id FROM core.dim_org), b AS (SELECT * FROM a) SELECT count(*) FROM b"),
    ("WITH RECURSIVE tu tham chieu",
     # Hat giong nho (mot line) de --that chay duoc; di graph kg_edge khong loc hat giong qua 5 s (da do: tra
     # "qua thoi gian", dung nhu statement_timeout)
     "WITH RECURSIVE w AS (SELECT line_id, 0 AS d FROM core.dim_org WHERE line_code = 'x' "
     "UNION ALL SELECT o.line_id, w.d + 1 FROM w JOIN core.dim_org o ON o.line_id = w.line_id WHERE w.d < 2) "
     "SELECT count(*) FROM w"),
    ("CTE MATERIALIZED", "WITH a AS MATERIALIZED (SELECT 1 AS x FROM core.dim_org) SELECT * FROM a"),
    ("IS DISTINCT FROM", "SELECT count(*) FROM core.dim_org WHERE state IS DISTINCT FROM 'x'"),
    ("IS NOT DISTINCT FROM", "SELECT count(*) FROM core.dim_org WHERE state IS NOT DISTINCT FROM 'x'"),
    ("extract / substring / trim FROM", "SELECT extract(year FROM date), substring(line_code FROM 1), "
                                        "trim(both ' ' FROM line_code) FROM core.facts_daily_output"),
    ("CAST AS numeric(10,2) / ::numeric(10,2)",
     "SELECT CAST(qty AS numeric(10,2)), qty::numeric(12,3), qty::double precision FROM core.facts_daily_output"),
    ("so thap phan / mu", "SELECT qty * 1.5e3 + .5 FROM core.facts_daily_output"),
    ("ANY(ARRAY[...]) trong ON", "SELECT count(*) FROM core.dim_org a JOIN core.dim_material m "
                                 "ON m.material_code = ANY(ARRAY['a', 'b']) , core.dim_partner p"),
    ("count(*) FILTER (WHERE)", "SELECT count(*) FILTER (WHERE state = 'x') FROM core.dim_org"),
    ("percentile WITHIN GROUP", "SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY qty) FROM core.facts_daily_output"),
    ("cot ten rows", "SELECT sum(rows) FROM core.facts_daily_defect"),
]
TU_CHOI = [
    ("rong", "", "rong"),
    ("chi khoang trang", "   \n\t ", "rong"),
    ("chi chu thich --", "-- SELECT * FROM core.dim_org", "rong"),
    ("chi chu thich khoi", "/* SELECT 1 */", "rong"),
    ("None", None, "phai la chuoi"),
    ("so", 123, "phai la chuoi"),
    ("qua dai", "SELECT count(*) FROM core.dim_org WHERE " + " OR ".join(["state = 'x'"] * 400), "qua dai"),
    ("; cuoi cau", "SELECT * FROM core.dim_org;", "dau ;"),
    ("; sau chu thich", "SELECT * FROM core.dim_org -- x\n;", "dau ;"),
    ("NBSP ngoai chuoi", "SELECT\xa0* FROM core.dim_org", "U+00A0"),
    ("ZWSP giua ten bang", "SELECT * FROM core.dim​_org", "U+200B"),
    ("BOM dau cau", "﻿SELECT * FROM core.dim_org", "U+FEFF"),
    ("ZWSP trong chuoi", "SELECT * FROM core.dim_org WHERE state = 'a​b'", "U+200B"),
    ("RLO trong chu thich", "SELECT * FROM core.dim_org /* ‮ */", "U+202E"),
    ("NUL", "SELECT * FROM core.dim_org\x00", "U+0000"),
    ("NUL trong chuoi", "SELECT * FROM core.dim_org WHERE state = 'a\x00'", "U+0000"),
    ("surrogate le ngoai chuoi", "SELECT * FROM core.dim_org \ud800", "U+D800"),
    ("surrogate le trong chuoi", "SELECT * FROM core.dim_org WHERE state = '\ud800'", "U+D800"),
    ("toan kho", "ＳＥＬＥＣＴ * FROM core.dim_org", "U+FF33"),
    ("\\x0b giua cau", "SELECT *\x0bFROM core.dim_org", "U+000B"),
    ("E'..' thuong", "SELECT e'a' FROM core.dim_org", "tien to"),
    ("B'..'", "SELECT B'101' FROM core.dim_org", "tien to"),
    ("X'..'", "SELECT X'1F' FROM core.dim_org", "tien to"),
    ("N'..'", "SELECT N'a' FROM core.dim_org", "tien to"),
    ("U&'..'", "SELECT U&'\\0041' FROM core.dim_org", "tien to"),
    ("$1", "SELECT * FROM core.dim_org WHERE factory = $1", "ky tu $"),
    ("$tag$", "SELECT $t$x$t$ FROM core.dim_org", "ky tu $"),
    ('"CORE" viet hoa', 'SELECT * FROM "CORE"."dim_org"', "ngoac kep la"),
    ('"" trong dinh danh', 'SELECT "a""b" FROM core.dim_org', "ngoac kep"),
    ('"select" trung tu khoa', 'SELECT "select" FROM core.dim_org', "ngoac kep la"),
    ("dinh danh ngoac kep khong dong", 'SELECT "a FROM core.dim_org', "khong dong"),
    ("chuoi khong dong", "SELECT 'a FROM core.dim_org", "khong dong"),
    ("chu thich khong dong", "SELECT * FROM core.dim_org /* x", "khong dong"),
    ("chu thich long nhau", "SELECT * FROM core.dim_org /* /* */ DROP TABLE x */", "long nhau"),
    ("\\ ngoai chuoi", "SELECT * FROM core.dim_org \\g", "khong ho tro"),
    ("\\ trong chuoi", "SELECT * FROM core.dim_org WHERE state = 'a\\'", "dau \\"),
    ("ten 3 phan", "SELECT a.b.c FROM core.dim_org a", "3 phan"),
    ("core.X.cot", "SELECT core.dim_org.state FROM core.dim_org", "chi duoc dung o FROM/JOIN"),
    ("core.X o select", "SELECT core.dim_org FROM core.dim_org", "chi duoc dung o FROM/JOIN"),
    ("core.X trong ham", "SELECT count(*) FROM core.dim_org WHERE extract(year FROM core.dim_org) = 1", "FROM/JOIN"),
    ("khong schema trong truy van con", "SELECT * FROM core.dim_org WHERE line_id IN (SELECT line_id FROM dim_org)",
     "khong ghi schema"),
    ("CTE tham chieu CTE khai bao sau",
     "WITH a AS (SELECT * FROM b), b AS (SELECT 1 AS x FROM core.dim_org) SELECT * FROM a", "khai bao truoc"),
    ("CTE trung ten bang", "WITH dim_org AS (SELECT 1 AS x FROM core.dim_org) SELECT * FROM dim_org", "ten CTE"),
    ("CTE co danh sach cot", "WITH a(x) AS (SELECT 1 FROM core.dim_org) SELECT * FROM a", "danh sach cot"),
    ("WITH long nhau", "SELECT * FROM core.dim_org WHERE line_id IN (WITH a AS (SELECT 1 AS x FROM core.dim_org) "
     "SELECT x FROM a)", "WITH chi duoc o dau"),
    ("FROM (WITH", "SELECT * FROM (WITH a AS (SELECT 1 AS x FROM core.dim_org) SELECT * FROM a) s", "truy van con"),
    ("pg_catalog.now()", "SELECT pg_catalog.now() FROM core.dim_org", "pg_catalog"),
    ("public.x", "SELECT * FROM public.users", "public"),
    ("core_djvn", "SELECT * FROM core_djvn.fact_defect", "core_djvn"),
    ("eq", "SELECT * FROM eq.anything", "eq"),
    ("schema la", "SELECT * FROM abc.fact_defect", "chi doc schema core"),
    ("version()", "SELECT version() FROM core.dim_org", "version("),
    ("generate_series trong FROM", "SELECT * FROM core.dim_org, generate_series(1, 10) g", "generate_series("),
    ("query_to_xml", "SELECT query_to_xml('select 1', true, true, '') FROM core.dim_org", "query_to_xml("),
    ("current_setting", "SELECT current_setting('data_directory') FROM core.dim_org", "current_setting"),
    ("txid_current", "SELECT txid_current() FROM core.dim_org", "txid_current"),
    ("pg_read_file", "SELECT pg_read_file('/etc/passwd') FROM core.dim_org", "pg_read_file"),
    ("current_user", "SELECT current_user FROM core.dim_org", "CURRENT_USER"),
    ("::regclass", "SELECT 'pg_authid'::regclass FROM core.dim_org", "regclass"),
    ("CAST AS regclass", "SELECT CAST('x' AS regclass) FROM core.dim_org", "regclass"),
    ("CAST AS kieu la", "SELECT CAST('x' AS json) FROM core.dim_org", "CAST(... AS json)"),
    (":: kieu la", "SELECT line_code::json FROM core.dim_org", "::json"),
    (":: khong kieu", "SELECT line_code::(text) FROM core.dim_org", "sau ::"),
    ("goi ham co schema", "SELECT a.lower(x) FROM core.dim_org a", "co schema"),
    ("khong doc core", "SELECT 1", "khong doc bang core"),
    ("VALUES trong FROM", "SELECT * FROM (VALUES (1)) v", "truy van con SELECT"),
    ("TABLE core.x", "TABLE core.dim_org", "chi nhan SELECT"),
    ("EXPLAIN", "EXPLAIN ANALYZE SELECT * FROM core.dim_org", "chi nhan SELECT"),
    ("SHOW", "SHOW ALL", "chi nhan SELECT"),
    ("SET", "SET statement_timeout = 0", "chi nhan SELECT"),
    ("DO", "DO 'begin perform 1; end'", "chi nhan SELECT"),
    ("CALL", "CALL x()", "chi nhan SELECT"),
    ("VALUES", "VALUES (1)", "chi nhan SELECT"),
    ("so dinh chu 0x", "SELECT 0x1F FROM core.dim_org", "so dinh chu"),
    ("so dinh chu 1_000", "SELECT 1_000 FROM core.dim_org", "so dinh chu"),
    ("FOR SHARE", "SELECT * FROM core.dim_org FOR SHARE", "FOR"),
    ("LATERAL", "SELECT * FROM core.dim_org a, LATERAL (SELECT 1) b", "LATERAL"),
    ("ONLY", "SELECT * FROM ONLY core.dim_org", "ONLY"),
    ("UNION sang core_tms", "SELECT state FROM core.dim_org WHERE factory = 'DJVN1' UNION "
                           "SELECT state FROM core_tms.dim_org", "core_tms"),
    ("ngoac lech", "SELECT count(* FROM core.dim_org", "ngoac"),
    ("ngoac long qua sau", "SELECT " + "(" * 40 + "1" + ")" * 40 + " FROM core.dim_org", "long qua"),
    ("JOIN ngoai FROM", "SELECT 1 JOIN core.dim_org", "JOIN ngoai FROM"),
    ("FROM thieu bang", "SELECT * FROM core.dim_org a,", "thieu bang"),
    ("FROM WHERE", "SELECT * FROM WHERE", "phai la bang"),
    ("ham trong FROM", "SELECT * FROM core.dim_org, lower('x') l", "ham trong FROM"),
    ("unnest", "SELECT * FROM unnest(ARRAY[1]) x", "unnest("),
    ("& toan tu", "SELECT 1 & 1 FROM core.dim_org", "khong ho tro"),
    ("? toan tu", "SELECT 1 ? 1 FROM core.dim_org", "khong ho tro"),
    ("@ toan tu", "SELECT @ -1 FROM core.dim_org", "khong ho tro"),
    ("ky tu backtick", "SELECT `x` FROM core.dim_org", "khong ho tro"),
    ("toan tu :=", "SELECT a := 1 FROM core.dim_org", "toan tu la"),
]


def input_class_cases():
    for name, sql in QUA:
        r = G.kiem_sql(sql)
        check("(d) qua: %s — ly do: %s" % (name, r.ly_do), r.ok and khuon_ok(r.sql, r.bang))
    r = G.kiem_sql("SELECT count(*) FROM core.dim_org WHERE line_code = '--' AND state = '/*'")
    check("(d) '--' trong chuoi khong nuot phan sau (con 'state')", r.ok and "AND state = '/*'" in r.sql)
    for name, sql, why in TU_CHOI:
        r = G.kiem_sql(sql)
        check("(d) tu choi: %s — can '%s', co '%s'" % (name, why, r.ly_do), (not r.ok) and why.lower() in r.ly_do.lower()
              and r.sql == "")
    # ReDoS / do dai: 3.900 ky tu phai xong nhanh
    big = "SELECT count(*) FROM core.dim_org WHERE " + " OR ".join(["line_code = 'a--/*'"] * 170)
    t0 = time.monotonic()
    r = G.kiem_sql(big)
    check("(d) cau ~%d ky tu xong < 1 s (%.3f s), qua cong" % (len(big), time.monotonic() - t0),
          r.ok and time.monotonic() - t0 < 1.0)
    # Bo tach khong vo voi dau vao la: moi ky tu ASCII + vai Unicode don le
    lo = 0
    for cp in list(range(0, 128)) + [0xA0, 0x200B, 0xFEFF, 0x202E, 0xFF07, 0xD800]:
        try:
            G.kiem_sql("SELECT * FROM core.dim_org " + chr(cp))
        except Exception:  # noqa: BLE001
            lo += 1
    check("(d) moi ky tu don le -> khong nem loi ra ngoai (%d loi)" % lo, lo == 0)


# ---------------------------------------------------------------- (e) chay() voi asyncpg gia
class _Attr:
    def __init__(self, name):
        self.name = name


class _Rec:
    def __init__(self, vals):
        self._v = list(vals)

    def values(self):
        return iter(self._v)


class _Tx:
    def __init__(self, conn, kw):
        self.conn, self.kw = conn, kw

    async def __aenter__(self):
        self.conn.log.append(("tx_vao", self.kw))
        return self

    async def __aexit__(self, *a):
        self.conn.log.append(("tx_ra", a[0].__name__ if a[0] else None))
        return False


class _Stmt:
    def __init__(self, conn, sql):
        self.conn, self.sql = conn, sql

    def get_attributes(self):
        return [_Attr(c) for c in self.conn.cols]

    async def fetch(self, *args):
        self.conn.log.append(("fetch", self.sql, args))
        if self.conn.raise_on_fetch is not None:
            raise self.conn.raise_on_fetch
        return [_Rec(r) for r in self.conn.rows]


class _Conn:
    def __init__(self, cols=("a",), rows=((1,),), raise_on_fetch=None):
        self.cols, self.rows, self.raise_on_fetch = list(cols), list(rows), raise_on_fetch
        self.log = []
        self.closed = False

    def transaction(self, **kw):
        self.log.append(("transaction", kw))
        return _Tx(self, kw)

    async def execute(self, sql, *args):
        self.log.append(("execute", sql, args))

    async def prepare(self, sql):
        self.log.append(("prepare", sql))
        return _Stmt(self, sql)

    async def close(self):
        self.closed = True

    def terminate(self):
        self.closed = True


ENV = ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READER_PASSWORD", "DW_READ_TIMEOUT_S")
PW = "Mk#B10s1@pw"


class _Fake:
    """Thay asyncpg.connect; dem so lan noi."""

    def __init__(self, conn):
        self.conn, self.n = conn, 0

    async def __call__(self, dsn, **kw):
        self.n += 1
        return self.conn


def _with_env(enabled="true"):
    os.environ["DW_READ_ENABLED"] = enabled
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader:%s@kho-gia:5432/sun_core" % PW
    os.environ["DW_READER_PASSWORD"] = PW
    os.environ["DW_READ_TIMEOUT_S"] = "2"


def chay_cases(tk, out=None):
    """Tra so loi cua phan chay(); out != None -> ghi ten loi (dot bien)."""
    bad = 0

    def ck(name, cond):
        nonlocal bad
        if not cond:
            bad += 1
            if out is not None:
                out.append(name)
        if out is None:
            check(name, cond)

    real = dw_reader.asyncpg.connect
    try:
        _with_env()
        sql = "SELECT line_code, qty FROM core.facts_daily_output WHERE date = '2026-09-01'"
        conn = _Conn(cols=("line_code", "qty", "date", "f", "d2"),
                     rows=[("L1", decimal.Decimal("12.50"), datetime.date(2026, 9, 1), float("nan"),
                            decimal.Decimal("NaN"))])
        fake = _Fake(conn)
        dw_reader.asyncpg.connect = fake
        r = asyncio.run(tk.chay(sql, "DJVN1"))
        ck("(e) chay ok, 1 ket noi", r.get("ok") is True and fake.n == 1 and conn.closed)
        kinds = [x[0] for x in conn.log]
        ck("(e) thu tu: transaction -> tx_vao -> SET LOCAL -> prepare -> fetch -> tx_ra (%s)" % kinds,
           kinds == ["transaction", "tx_vao", "execute", "prepare", "fetch", "tx_ra"])
        lg = conn.log + [("", {}, "", ())] * 6  # dot bien lam cau khong toi kho -> log ngan, khong IndexError
        ck("(e) giao dich readonly=True", isinstance(lg[0][1], dict) and lg[0][1].get("readonly") is True)
        ck("(e) SET LOCAL statement_timeout = '5s' trong giao dich",
           lg[2][1] == "SET LOCAL statement_timeout = '5s'")
        want = G.kiem_sql(sql).sql
        ck("(e) cau gui di = cau da qua cong (nguyen chuoi)", lg[3][1] == want)
        ck("(e) cau gui di ket thuc LIMIT 200", str(lg[3][1]).endswith("LIMIT 200"))
        ck("(e) tham so duy nhat = ma nha may", lg[4][2] == ("DJVN1",))
        ck("(e) cot / bang / gioi han",
           r.get("cot") == ["line_code", "qty", "date", "f", "d2"] and r.get("bang") == ["core.facts_daily_output"]
           and r.get("gioi_han") == 200 and r.get("co_the_bi_cat") is False and r.get("so_dong") == 1)
        ck("(e) Decimal giu chuoi chinh xac, ngay iso, NaN -> None",
           r.get("dong") == [["L1", "12.50", "2026-09-01", None, None]])

        # 200 dong -> co the bi cat; 199 -> khong
        for n, cat in ((200, True), (199, False)):
            conn = _Conn(rows=[(i,) for i in range(n)])
            dw_reader.asyncpg.connect = _Fake(conn)
            r = asyncio.run(tk.chay("SELECT 1 AS a FROM core.dim_org", "FAC01"))
            ck("(e) %d dong -> co_the_bi_cat=%s" % (n, cat), r.get("co_the_bi_cat") is cat and r.get("so_dong") == n)

        # Ket qua rong: van ok, 0 dong, giu ten cot (tang tren bao "khong co" chu khong phai so 0)
        conn = _Conn(cols=("n",), rows=[])
        dw_reader.asyncpg.connect = _Fake(conn)
        r = asyncio.run(tk.chay("SELECT line_code AS n FROM core.dim_org WHERE false", "FAC01"))
        ck("(e) ket qua rong -> ok, 0 dong, cot giu", r.get("ok") is True and r.get("dong") == [] and
           r.get("so_dong") == 0 and r.get("cot") == ["n"] and r.get("co_the_bi_cat") is False)

        # Tu choi / sai nha may / kho tat -> 0 ket noi
        for name, s, f, en in (("cau doc", "SELECT * FROM core.dim_org; DROP TABLE x", "FAC01", "true"),
                               ("nha may rong", "SELECT 1 AS a FROM core.dim_org", "", "true"),
                               ("nha may None", "SELECT 1 AS a FROM core.dim_org", None, "true"),
                               ("nha may thuong", "SELECT 1 AS a FROM core.dim_org", "fac01", "true"),
                               ("nha may co khoang trang", "SELECT 1 AS a FROM core.dim_org", " FAC01", "true"),
                               ("ma test", "SELECT 1 AS a FROM core.dim_org", "FAC01_TEST", "true"),
                               ("kho tat", "SELECT 1 AS a FROM core.dim_org", "FAC01", "false"),
                               ("kho tat '0'", "SELECT 1 AS a FROM core.dim_org", "FAC01", "0")):
            _with_env(en)
            fake = _Fake(_Conn())
            dw_reader.asyncpg.connect = fake
            r = asyncio.run(tk.chay(s, f))
            ck("(e) %s -> ok False, 0 ket noi (%s)" % (name, r), r.get("ok") is False and fake.n == 0 and r.get("ly_do"))
        _with_env()

        # Loi Postgres co mat khau / DSN trong thong diep -> da che
        err = asyncpg.exceptions.UndefinedColumnError(
            "column x does not exist postgresql://sun_reader:%s@kho-gia:5432 pw=%s" % (PW, PW))
        conn = _Conn(raise_on_fetch=err)
        dw_reader.asyncpg.connect = _Fake(conn)
        r = asyncio.run(tk.chay("SELECT x FROM core.dim_org", "FAC01"))
        ck("(e) loi Postgres -> ok False, khong lo mat khau (%s)" % r,
           r.get("ok") is False and PW not in str(r) and "Mk#" not in str(r) and "UndefinedColumnError" in r["ly_do"])
        ck("(e) loi giua giao dich -> giao dich da thoat, ket noi dong",
           ("tx_ra", "UndefinedColumnError") in conn.log and conn.closed)

        # Loi luc noi (thong diep co manh mat khau) -> chi ten loai
        async def boom(dsn, **kw):
            raise ValueError("invalid literal for int(): 'Mk#B10s1'")
        dw_reader.asyncpg.connect = boom
        r = asyncio.run(tk.chay("SELECT 1 AS a FROM core.dim_org", "FAC01"))
        ck("(e) loi luc noi -> chi ten loai, khong manh mat khau (%s)" % r,
           r.get("ok") is False and "Mk#" not in str(r) and "ValueError" in r["ly_do"])

        # Fetch treo -> qua gio, khong treo
        class _Slow(_Stmt):
            async def fetch(self, *args):
                await asyncio.sleep(30)

        conn = _Conn()
        conn.prepare = lambda s, c=conn: _async_val(_Slow(c, s))
        dw_reader.asyncpg.connect = _Fake(conn)
        saved = dw_reader.COMMAND_TIMEOUT_S
        dw_reader.COMMAND_TIMEOUT_S = 0.1
        t0 = time.monotonic()
        try:
            r = asyncio.run(tk.chay("SELECT 1 AS a FROM core.dim_org", "FAC01"))
        finally:
            dw_reader.COMMAND_TIMEOUT_S = saved
        ck("(e) fetch treo -> ok False 'qua thoi gian' trong < 3 s",
           r.get("ok") is False and "qua thoi gian" in r.get("ly_do", "") and time.monotonic() - t0 < 3)
    finally:
        dw_reader.asyncpg.connect = real
    return bad


async def _async_val(v):
    return v


def gia_tri_cases():
    gv = TK._gia_tri
    check("(e) _gia_tri: inf/-inf -> None", gv(float("inf")) is None and gv(float("-inf")) is None)
    check("(e) _gia_tri: Decimal Infinity -> None", gv(decimal.Decimal("Infinity")) is None)
    check("(e) _gia_tri: -0.0 giu, int lon giu nguyen", gv(-0.0) == 0.0 and gv(10 ** 400) == 10 ** 400)
    check("(e) _gia_tri: Decimal lon giu chuoi", gv(decimal.Decimal("1e400")) == "1E+400")
    check("(e) _gia_tri: datetime/timedelta/bool/None",
          gv(datetime.datetime(2026, 9, 1, 17, 30)) == "2026-09-01T17:30:00"
          and gv(datetime.timedelta(minutes=2)) == 120.0 and gv(True) is True and gv(None) is None)


# ---------------------------------------------------------------- (g) duong cu khong doi
def old_path_cases():
    r = G.kiem_sql("SELECT 1 AS a FROM core.dim_org")
    check("(g) cau tra_kho khong nam trong dw_reader.ALL_SQL", r.sql not in dw_reader.ALL_SQL)
    try:
        asyncio.run(dw_reader._run((r.sql, ("FAC01",))))
        ok = False
    except dw_reader.DwUnavailable as e:
        ok = "danh sach hang so" in str(e)
    check("(g) dw_reader._run van tu choi cau ngoai hang so", ok)
    with open(os.path.join(BACKEND, "app", "adapters", "dw_reader.py"), encoding="utf-8") as f:
        src = f.read()
    check("(g) dw_reader khong nhac toi tra_kho", "tra_kho" not in src)
    for p in ("app/tools.yaml", "app/services/tool_selector.py"):
        fp = os.path.join(BACKEND, p)
        if os.path.exists(fp):
            with open(fp, encoding="utf-8") as f:
                check("(g) %s chua noi tra_kho (B10s2)" % p, "tra_kho" not in f.read())


# ---------------------------------------------------------------- (f) dot bien
DOT_BIEN = [
    # Hai cach "bo tach mot luot": (1) bo chu thich TRUOC roi moi tach chuoi (loi B11c: '--' trong chuoi nuot phan
    # sau); (2) khong nhan chuoi — dau nhay thanh dau cau, tu khoa trong chuoi bi tinh.
    ("bo chu thich truoc khi tach chuoi", "tra_kho_guard.py", [
        ('    toks: List[_Tok] = []\n    i, n = 0, len(sql)\n',
         '    toks: List[_Tok] = []\n    sql = re.sub(r"--[^\\n]*|/\\*.*?\\*/", " ", sql, flags=re.S)\n    i, n = 0, len(sql)\n'),
    ]),
    ("bo tach chuoi", "tra_kho_guard.py", [
        ("        if c == \"'\":\n", "        if False:\n"),
        ('        if c in "(),.[]":\n', '        if c in "(),.[]\'":\n'),
    ]),
    ("bo kiem ;", "tra_kho_guard.py", [
        ('            raise TuChoi("co dau ; (chi cho mot cau)")\n',
         '            toks.append(_Tok("punct", c, i))\n            i += 1\n            continue\n'),
    ]),
    ("bo boc factory", "tra_kho_guard.py", [
        ('out.append("(SELECT * FROM %s.%s WHERE %s = $1)" % (SCHEMA, tb, COT_NHA_MAY))',
         'out.append("%s.%s" % (SCHEMA, tb))'),
    ]),
    ("bo LIMIT", "tra_kho_guard.py", [
        ('return "SELECT * FROM (\\n%s\\n) AS %s LIMIT %d" % (body, ALIAS_NGOAI, GIOI_HAN_DONG), tuple(bang)',
         'return "SELECT * FROM (\\n%s\\n) AS %s" % (body, ALIAS_NGOAI), tuple(bang)'),
    ]),
    ("bo readonly", "tra_kho.py", [
        ("conn.transaction(readonly=True)", "conn.transaction()"),
    ]),
]


def _nap(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m  # dataclass can module trong sys.modules
    spec.loader.exec_module(m)
    return m


def _bo_kiem(g, tk):
    out = []
    yaml_cases(g, out)
    # Cau ra phai dung khuon cho moi ca QUA
    for name, sql in QUA:
        r = g.kiem_sql(sql)
        if not (r.ok and khuon_ok(r.sql, r.bang)):
            out.append(name)
    chay_cases(tk, out)
    return out


def mutation_cases():
    src_dir = os.path.join(BACKEND, "app", "adapters")
    t = tempfile.mkdtemp(prefix="b10s1_dotbien_")
    try:
        for idx, (name, fn, reps) in enumerate([("khong dot bien", None, [])] + DOT_BIEN):
            d = os.path.join(t, "m%d" % idx)
            os.mkdir(d)
            srcs = {}
            for base in ("tra_kho_guard.py", "tra_kho.py"):
                with open(os.path.join(src_dir, base), encoding="utf-8") as f:
                    srcs[base] = f.read()
            applied = True
            for old, new in reps:
                if srcs[fn].count(old) != 1:
                    applied = False
                srcs[fn] = srcs[fn].replace(old, new)
            check("(f) dot bien '%s' ap dung dung 1 cho moi thay" % name, applied)
            for base, s in srcs.items():
                with open(os.path.join(d, base), "w", encoding="utf-8") as f:
                    f.write(s)
            g = _nap(os.path.join(d, "tra_kho_guard.py"), "tra_kho_guard_m%d" % idx)
            # Ban sao nam ngoai app/ -> SQL_DIR sai; dung danh sach trang that de dot bien khong "bat" nho ly do khac
            g.BANG = G.BANG
            tk = _nap(os.path.join(d, "tra_kho.py"), "tra_kho_m%d" % idx)
            tk.guard = g
            caught = _bo_kiem(g, tk)
            if fn is None:
                check("(f) ban sao KHONG dot bien -> 0 loi (%s)" % caught[:3], not caught)
            else:
                check("(f) dot bien '%s' -> bo test bat (%d ca hong)" % (name, len(caught)), len(caught) > 0)
    finally:
        shutil.rmtree(t)


# ---------------------------------------------------------------- --that
async def _that():
    """Chay that MOT lan qua sun_reader: cot factory cua moi bang trang, cot khong trung tu khoa cam, 3 cau doc nho,
    1 cau doc bi tu choi truoc khi noi. Khong in DSN / mat khau."""
    bad = []
    async with dw_reader._ket_noi() as conn:
        rows = await conn.fetch("SELECT table_name, array_agg(column_name::text) FROM information_schema.columns "
                                "WHERE table_schema = 'core' GROUP BY 1")
    cols = {r[0]: set(r[1]) for r in rows}
    for t in sorted(G.BANG):
        if "factory" not in cols.get(t, set()):
            bad.append("core.%s khong co cot factory (hoac khong doc duoc)" % t)
    clash = sorted({c for cs in cols.values() for c in cs
                    if c in G._CAM or c.startswith(G._TIEN_TO_CAM) or c in G._REG})
    if clash:
        bad.append("cot trung tu khoa cam: %s" % clash)
    print("THAT: %d bang core co factory / %d bang trang" % (sum("factory" in cols.get(t, ()) for t in G.BANG),
                                                           len(G.BANG)))
    for f in G.NHA_MAY:
        for sql in ("SELECT factory, count(*) AS n FROM core.dim_org GROUP BY factory",
                    "SELECT date, sum(qty) AS qty FROM core.facts_daily_output GROUP BY date ORDER BY date DESC LIMIT 3",
                    "SELECT line_code FROM core.dim_org ORDER BY line_code"):
            r = await TK.chay(sql, f)
            if not r.get("ok"):
                bad.append("%s %s: %s" % (f, sql[:40], r.get("ly_do")))
                continue
            fac = {d[0] for d in r["dong"]} if r["cot"][:1] == ["factory"] else {f}
            print("THAT: %s | %-60s | %d dong, cat=%s, bang=%s, factory=%s"
                  % (f, sql[:60], r["so_dong"], r["co_the_bi_cat"], r["bang"], sorted(fac)))
            if fac != {f}:
                bad.append("%s: lot dong nha may khac %s" % (f, fac))
            if r["so_dong"] > G.GIOI_HAN_DONG:
                bad.append("%s: vuot gioi han dong" % f)
    # Cau hop le (yaml + lop dau vao) phai chay duoc that sau khi viet lai (cach token, boc, alias, ep kieu)
    for name, sql in [(c["id"], c["sql"]) for c in load_yaml()["hop_le"]] + QUA:
        r = await TK.chay(sql, "FAC01")
        if not r.get("ok"):
            bad.append("hop le khong chay duoc: %s — %s" % (name, r.get("ly_do")))
    print("THAT: %d cau hop le da chay qua kho" % (10 + len(QUA)))
    r = await TK.chay("SELECT * FROM core.dim_org; SELECT 1", "FAC01")
    if r.get("ok"):
        bad.append("cau doc qua cong khi chay that")
    for b in bad:
        print("SAI ", b)
    print("THAT: %s — %d loi" % ("DAT" if not bad else "CO LOI", len(bad)))
    return len(bad)


def main():
    if "--that" in sys.argv:
        sys.exit(1 if asyncio.run(_that()) else 0)
    saved = {k: os.environ.get(k) for k in ENV}
    try:
        whitelist_cases()
        yaml_cases(G)
        rewrite_cases()
        input_class_cases()
        chay_cases(TK)
        gia_tri_cases()
        old_path_cases()
        mutation_cases()
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
