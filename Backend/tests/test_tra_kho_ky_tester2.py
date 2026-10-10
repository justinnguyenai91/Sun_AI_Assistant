# -*- coding: utf-8 -*-
"""B10s2b2a tester vong 2: kiem_ky theo cau truc (_kiem_chan_tren). 0 Groq / MES / sun_dw / Redis.
Chay: python tests/test_tra_kho_ky_tester2.py (tu Backend)."""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
for _k, _v in {"BACKEND": "groq", "API_KEYS": "khoa-thu-b10s2b2a", "RATE_LIMIT": "100000",
               "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
               "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co",
               "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
               "DW_READER_PASSWORD": "Pw!b10s2b2a#x"}.items():
    os.environ.setdefault(_k, _v)
os.environ["TRA_KHO_CHAT"] = "1"
from app.adapters import tra_kho_llm as L  # noqa: E402

bad = 0
n_ca = 0
H = "2026-08"
T = "SELECT SUM(qty) AS t FROM core.facts_daily_output "
F = "SELECT SUM(closing_qty) FROM core.fact_stock_month "
INP = "core.facts_daily_input"


def ky(sql):
    """Duong that: kiem_cau_llm roi kiem_ky voi bang cua no. Tra (guard_tu_choi, ly_ky)."""
    kq, ly = L.kiem_cau_llm(sql)
    if not kq:
        return True, ly
    try:
        return False, L.kiem_ky(sql, H, list(kq.bang))
    except Exception as e:  # kiem_ky khong duoc nem
        return False, "EXC " + repr(e)


def check(ten, sql, chan):
    global bad, n_ca
    n_ca += 1
    g, ly = ky(sql)
    bi_chan = g or bool(ly)
    if ly.startswith("EXC"):
        bad += 1
        print("HONG", ten, ly)
    elif bi_chan != chan:
        bad += 1
        print("HONG", ten, "mong", "chan" if chan else "qua", "->", (ly or "qua")[:100])


QUA = [
    ("hang AND", T + "WHERE factory_code='FAC01' AND date <= '2026-08-31'"),
    ("nhieu thang dong", T + "WHERE date BETWEEN '2026-01-01' AND '2026-08-31' AND factory_code='FAC01'"),
    ("group by month", "SELECT to_char(date,'YYYY-MM') m, SUM(qty) FROM core.facts_daily_output WHERE date <= '2026-08-31' GROUP BY 1 ORDER BY 1"),
    ("alias f.date", "SELECT SUM(f.qty) FROM core.facts_daily_output f WHERE f.date <= '2026-08-31'"),
    ("alias AS f.date <", "SELECT SUM(f.qty) FROM core.facts_daily_output AS f WHERE f.date < '2026-09-01'"),
    ("IN thang dong", T + "WHERE to_char(date,'YYYY-MM') IN ('2026-07','2026-08')"),
    ("month BETWEEN", T + "WHERE to_char(date,'YYYY-MM') BETWEEN '2026-01' AND '2026-08'"),
    ("hoa thuong lan", "select sum(qty) from core.facts_daily_output where DATE<='2026-08-31'"),
    ("xuong dong/tab", "SELECT SUM(qty)\nFROM core.facts_daily_output\nWHERE\tdate\n<=\n'2026-08-31'"),
    ("chan trong ngoac", T + "WHERE (date <= '2026-08-31')"),
    ("ngoac AND", T + "WHERE (date <= '2026-08-31' AND qty>0)"),
    ("HAVING them + WHERE co chan", "SELECT factory_code, SUM(qty) s FROM core.facts_daily_output WHERE date<='2026-08-31' GROUP BY 1 HAVING SUM(qty)>0"),
    ("CTE co chan", "WITH a AS (SELECT date, qty FROM core.facts_daily_output WHERE date<='2026-08-31') SELECT SUM(qty) FROM a"),
    ("truy van con co chan", "SELECT x.q FROM (SELECT date, SUM(qty) q FROM core.facts_daily_output WHERE date<='2026-08-31' GROUP BY 1) x"),
    ("chu thich -- chua OR", T + "WHERE date<='2026-08-31' -- OR hay"),
    ("chu thich /* */ chua or not", T + "WHERE date<='2026-08-31' /* or not */"),
    ("literal ' OR '", T + "WHERE date<='2026-08-31' AND shift = 'A OR B'"),
    ("moc dao", T + "WHERE '2026-08-31' >= date"),
    ("DATE literal dong", T + "WHERE date <= DATE '2026-08-31'"),
    ("cast dong", T + "WHERE date <= CAST('2026-08-31' AS date)"),
]
CHAN = [
    ("HAVING co chan, WHERE khong", "SELECT date, SUM(qty) FROM core.facts_daily_output GROUP BY date HAVING date <= '2026-08-31'"),
    ("CTE khong loc, ngoai loc", "WITH a AS (SELECT date, qty FROM core.facts_daily_output) SELECT SUM(qty) FROM a WHERE date<='2026-08-31'"),
    ("IN co mot phan tu mo (thang)", T + "WHERE to_char(date,'YYYY-MM') IN ('2026-07','2026-09')"),
    ("IN co mot phan tu mo (ngay)", T + "WHERE date IN ('2026-08-31','2026-09-01')"),
    ("BETWEEN can tren mo", T + "WHERE date BETWEEN '2026-01-01' AND '2026-09-30'"),
    ("BETWEEN dao", T + "WHERE date BETWEEN '2026-09-30' AND '2026-01-01'"),
    ("ngoac OR", T + "WHERE (date <= '2026-08-31' OR qty>0)"),
    ("or viet thuong", T + "WHERE date <= '2026-08-31' or qty>0"),
    ("OR toan khổ", T + "WHERE date <= '2026-08-31' ＯＲ qty>0"),
    ("moc toan khổ", T + "WHERE date <= '２０２６-09-30'"),
    ("NBSP quanh toan tu", T + "WHERE date <= '2026-09-30'"),
    ("zero-width trong moc", T + "WHERE date <= '2026-09​-30'"),
    ("alias f.date mo", "SELECT SUM(f.qty) FROM core.facts_daily_output f WHERE f.date <= '2026-09-30'"),
    ("chi chan duoi", T + "WHERE date >= '2026-01-01'"),
    ("NOT BETWEEN", T + "WHERE date NOT BETWEEN '2026-09-01' AND '2026-12-31'"),
    ("NOT IN", T + "WHERE date NOT IN ('2026-09-01')"),
    ("AND (OR) sau chan", T + "WHERE date <= '2026-08-31' AND (qty>0 OR qty<-1)"),
    ("CASE co OR trong SELECT", "SELECT CASE WHEN qty>0 OR qty<0 THEN 1 END FROM core.facts_daily_output WHERE date<='2026-08-31'"),
    ("= ngay mo", T + "WHERE date = '2026-09-01'"),
    ("dao mo", T + "WHERE '2026-09-01' >= date"),
    ("DATE literal mo", T + "WHERE date <= DATE '2026-09-30'"),
    ("::date mo", T + "WHERE date <= '2026-09-30'::date"),
    ("cast mo", T + "WHERE date <= CAST('2026-09-30' AS date)"),
    ("khong WHERE", T + "GROUP BY 1"),
    ("fact schema trich dan", 'SELECT SUM(qty) FROM "core"."facts_daily_output" WHERE qty>0'),
    ("fact khong schema", "SELECT SUM(qty) FROM facts_daily_output WHERE qty>0"),
    ("fact CORE hoa", "SELECT SUM(qty) FROM CORE.FACTS_DAILY_OUTPUT WHERE qty>0"),
    ("JOIN 2 fact, 1 ben chan", "SELECT SUM(a.qty) FROM core.facts_daily_output a JOIN %s b ON a.date=b.date WHERE a.date<='2026-08-31'" % INP),
    ("JOIN 2 fact, chan trong ON", "SELECT SUM(a.qty) FROM core.facts_daily_output a JOIN %s b ON a.date=b.date AND b.date<='2026-08-31' WHERE a.date<='2026-08-31'" % INP),
    ("noi bang dau phay", "SELECT SUM(a.qty) FROM core.facts_daily_output a, %s b WHERE a.date<='2026-08-31' AND b.qty>0" % INP),
    ("IN (SELECT fact khac) khong chan", "SELECT SUM(qty) FROM core.facts_daily_output WHERE date<='2026-08-31' AND factory_code IN (SELECT factory_code FROM %s)" % INP),
    ("UNION ALL hai tang", T + "WHERE date<='2026-08-31' UNION ALL " + T + "WHERE date>='2026-09-01'"),
    ("EXCEPT", T + "WHERE date<='2026-08-31' EXCEPT " + T + "WHERE date='2026-01-01'"),
    ("window khong chan tren", "SELECT SUM(qty) OVER () FROM core.facts_daily_output WHERE date>='2026-01-01'"),
    ("<> o SELECT list", "SELECT (qty <> 0) FROM core.facts_daily_output WHERE date<='2026-08-31'"),
]
for ten, s in QUA:
    check("qua: " + ten, s, False)
for ten, s in CHAN:
    check("chan: " + ten, s, True)

# kiem_ky khong nem voi dau vao hong
for ten, s, han, b in [("sql None", None, H, []), ("sql so", 5, H, []), ("han None", T + "WHERE date<='2026-08-31'", None, []),
                       ("han toan khổ", T + "WHERE date<='2026-08-31'", "２０２６-08", []),
                       ("han 2026-13", T + "WHERE date<='2026-08-31'", "2026-13", []),
                       ("bang None", T + "WHERE date<='2026-08-31'", H, None),
                       ("ngoac mo", T + "WHERE (date<='2026-08-31'", H, [])]:
    n_ca += 1
    try:
        L.kiem_ky(s, han, b)
    except Exception as e:
        bad += 1
        print("HONG nem", ten, repr(e))

print("%d ca, %d hong" % (n_ca, bad))
print("%s — %d loi" % ("DAT" if not bad else "CO LOI", bad))
sys.exit(1 if bad else 0)
