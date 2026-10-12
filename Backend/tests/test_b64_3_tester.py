# -*- coding: utf-8 -*-
"""B64-3 — sun-tester: ca ep hai chieu cho kiem_khop_ky (mong doi tinh tay tu ky, khong chep dau ra). 0 Groq / MES / kho.
  CHAN NHAM: SQL dung ky phai qua.  LOT: SQL lech ky phai bi chan.  Cau khong ky -> thieu_ky 0 LLM.  ReDoS < 1 s.
Chay:  python tests/test_b64_3_tester.py   (tu thu muc Backend)
"""
import asyncio
import io
import os
import sys
import time
from datetime import date, datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
for _k, _v in {"BACKEND": "groq", "API_KEYS": "khoa-thu-b64-3t", "RATE_LIMIT": "100000",
               "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
               "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co",
               "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
               "DW_READER_PASSWORD": "Pw!b64-3t#x"}.items():
    os.environ.setdefault(_k, _v)
os.environ["TRA_KHO_CHAT"] = "1"

from app.adapters import data_notes, dw_reader  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import tra_kho_llm as L  # noqa: E402
from app.adapters import tra_kho_service as tks  # noqa: E402

bad = 0
n_ca = 0


def check(ten, ok, ct=""):
    global bad, n_ca
    n_ca += 1
    if not ok:
        bad += 1
        print("HONG", ten, str(ct)[:200])


F = "SELECT SUM(qty) AS t FROM core.facts_daily_output WHERE "
M = "SELECT month, SUM(closing_qty) AS t FROM core.fact_stock_month WHERE "
D = "date >= '2026-09-01' AND date <= '2026-09-30'"
T9 = ("2026-09-01", "2026-09-30")
CHUA = "SELECT SUM(a.qty) AS t FROM core.facts_daily_output a JOIN core.dim_org d ON a.line_code = d.line_code WHERE "


def cte2(a_den, b_tu):
    return ("WITH a AS (SELECT SUM(qty) AS q FROM core.facts_daily_output WHERE date >= '2026-09-01' AND date < '%s'), "
            "b AS (SELECT SUM(qty) AS q FROM core.facts_daily_output WHERE date >= '%s' AND date <= '2026-09-30') "
            "SELECT a.q, b.q FROM a, b" % (a_den, b_tu))


# (ten, sql, ky)  — mong doi tinh tay
QUA = [
    ("xuong dong + hoa/thuong lan lon", "SeLeCt SuM(qty) aS t\nFrOm core.facts_daily_output\nWhErE\n\tDATE >= '2026-09-01'\r\n"
     "AnD date <= '2026-09-30'", T9),
    ("JOIN dim, bound o WHERE", CHUA + "a.date >= '2026-09-01' AND a.date <= '2026-09-30'", T9),
    ("ngoac OR chi tren cot khac", F + "(" + D + ") AND (line_code = 'A' OR line_code = 'B')", T9),
    ("31/12 -> 01/01 > va <=", F + "date > '2025-12-30' AND date <= '2026-01-01'", ("2025-12-31", "2026-01-01")),
    ("31/12 -> 01/01 >= va < +1", F + "date >= '2025-12-31' AND date < '2026-01-02'", ("2025-12-31", "2026-01-01")),
    ("thang 12 < 01/01 nam sau", F + "date >= '2026-12-01' AND date < '2027-01-01'", ("2026-12-01", "2026-12-31")),
    ("2/2028 < 01/03", F + "date >= '2028-02-01' AND date < '2028-03-01'", ("2028-02-01", "2028-02-29")),
    ("1 ngay >= < +1", F + "date >= '2026-09-30' AND date < '2026-10-01'", ("2026-09-30", "2026-09-30")),
    ("bang thang GROUP BY 3 thang", M + "scope = 'warehouse' AND month >= '2026-07' AND month <= '2026-09' GROUP BY month",
     ("2026-07-01", "2026-09-30")),
    ("bang thang month_start >= < 3 thang", M + "month_start >= DATE '2026-07-01' AND month_start < DATE '2026-10-01' "
     "GROUP BY month", ("2026-07-01", "2026-09-30")),
    ("bang thang vat nam < 01/02", M + "month_start >= DATE '2025-12-01' AND month_start < DATE '2026-02-01' GROUP BY month",
     ("2025-12-01", "2026-01-31")),
    ("UNION hai fact khac nhau, ca hai dung ky", F + D + " UNION SELECT SUM(qty) AS t FROM core.fact_defect WHERE " + D, T9),
    ("UNION cung fact hai nhanh, ca hai dung ky", F + D + " UNION ALL " + F + D, T9),
    ("CTE dung ky dung 2 lan", "WITH a AS (SELECT SUM(qty) AS q FROM core.facts_daily_output WHERE " + D + ") SELECT x.q, y.q FROM a x, a y", T9),
    ("CTE bao CTE: mot fact + SELECT ngoai", "WITH a AS (SELECT line_code, SUM(qty) AS q FROM core.facts_daily_output WHERE "
     + D + " GROUP BY line_code) SELECT * FROM a", T9),
    ("chu thich khong che dieu kien", F + "date >= '2026-09-01' -- dau\n AND date <= '2026-09-30' /* cuoi */", T9),
]
CHAN = [
    ("JOIN ON mocngay lech, WHERE dung", "SELECT SUM(a.qty) AS t FROM core.facts_daily_output a JOIN core.fact_defect b "
     "ON b.date = '2026-08-01' WHERE a.date >= '2026-09-01' AND a.date <= '2026-09-30'", T9),
    ("OR mo rong ky", F + D + " OR date >= '2026-08-01'", T9),
    ("OR cot khac ngoai ngoac", F + D + " OR line_code = 'A'", T9),
    ("hai ngay roi bang OR", F + "date = '2026-09-01' OR date = '2026-09-30'", T9),
    ("NOT thu hep ky", F + D + " AND NOT (date >= '2026-09-10')", T9),
    ("<> loai 1 ngay giua ky", F + D + " AND date <> '2026-09-15'", T9),
    ("chu thich che dau tren", F + "date >= '2026-09-01' /* AND date <= '2026-09-30' */", T9),
    ("-- che dau tren", F + "date >= '2026-09-01'\n-- AND date <= '2026-09-30'", T9),
    ("moc nam trong chuoi so sanh cot khac", F + "date >= '2026-09-01' AND line_code = 'date <= 2026-09-30'", T9),
    ("hoan vi nam 2062", F + "date >= '2062-09-01' AND date <= '2062-09-30'", T9),
    ("31/12-01/01 thieu ngay cuoi (< 01/01)", F + "date >= '2025-12-31' AND date < '2026-01-01'", ("2025-12-31", "2026-01-01")),
    ("31/12-01/01 thieu ngay dau (> 31/12)", F + "date > '2025-12-31' AND date <= '2026-01-01'", ("2025-12-31", "2026-01-01")),
    ("12/2026 cuoi ky < 01/01/2026 (sai nam)", F + "date >= '2026-12-01' AND date < '2026-01-01'", ("2026-12-01", "2026-12-31")),
    ("29/02 nam 2027 khong ton tai", F + "date >= '2027-02-01' AND date <= '2027-02-29'", ("2027-02-01", "2027-02-28")),
    ("ky 1 ngay mo rong sang hom truoc", F + "date >= '2026-09-29' AND date <= '2026-09-30'", ("2026-09-30", "2026-09-30")),
    ("2026-9-1 thieu so 0 dau", F + "date >= '2026-9-1' AND date <= '2026-09-30'", T9),
    ("2026-9-30 thieu so 0 cuoi", F + "date >= '2026-09-01' AND date <= '2026-9-30'", T9),
    ("to_date", F + "date >= to_date('2026-09-01', 'YYYY-MM-DD') AND date <= '2026-09-30'", T9),
    ("EXTRACT", F + "EXTRACT(MONTH FROM date) = 9", T9),
    ("now()", F + "date >= '2026-09-01' AND date <= now()", T9),
    ("CURRENT_DATE", F + "date >= '2026-09-01' AND date <= CURRENT_DATE", T9),
    ("interval", F + "date >= '2026-09-01' AND date < DATE '2026-09-01' + interval '1 month'", T9),
    ("make_date", F + "date >= make_date(2026, 9, 1) AND date <= '2026-09-30'", T9),
    ("HAVING mo moc ngoai ky", F + D + " GROUP BY line_code HAVING MAX(date) <= '2026-12-31'", T9),
    ("truy van con fact khac ky", F + D + " AND line_code IN (SELECT line_code FROM core.fact_defect WHERE "
     "date >= '2026-08-01' AND date <= '2026-08-31')", T9),
    ("truy van con fact khong loc ky", F + D + " AND line_code IN (SELECT line_code FROM core.fact_defect WHERE qty > 0)", T9),
    ("fact thu hai o JOIN khong loc ky", "SELECT SUM(a.qty) AS t FROM core.facts_daily_output a JOIN core.fact_defect b "
     "ON a.line_code = b.line_code WHERE a.date >= '2026-09-01' AND a.date <= '2026-09-30'", T9),
    ("CTE bao CTE lech them 1 ngay", "WITH a AS (SELECT 1 AS x FROM core.facts_daily_output WHERE " + D + ") SELECT SUM(qty) "
     "AS t FROM core.facts_daily_output WHERE date >= '2026-08-31' AND date <= '2026-09-30'", T9),
    ("bang thang thieu thang cuoi", M + "month >= '2026-07' AND month <= '2026-08' GROUP BY month", ("2026-07-01", "2026-09-30")),
    ("bang thang vat nam thieu thang 1", M + "month_start >= DATE '2025-12-01' AND month_start < DATE '2026-01-01'",
     ("2025-12-01", "2026-01-31")),
    ("bang thang lech nam", M + "month = '2025-09'", T9),
    ("bang thang EXTRACT", M + "EXTRACT(MONTH FROM month_start) = 9", T9),
    ("rong", "", T9),
    ("kho tach (dau nhay hong)", F + "date >= '2026-09-01 AND date <= '2026-09-30'", T9),
    # --- LO da biet (coder bao 'kiem moi lan doc, min=tu, max=den'): chan thieu/hep ngay trong tung nhanh
    ("CTE hai nua co ho 15/09 (a<15, b>=16)", cte2("2026-09-15", "2026-09-16"), T9),
    ("UNION nhanh hai thieu ngay dau (09-02)", F + D + " UNION " + F + "date >= '2026-09-02' AND date <= '2026-09-30'", T9),
    ("UNION nhanh hai thieu ngay cuoi (09-29)", F + D + " UNION ALL " + F + "date >= '2026-09-01' AND date <= '2026-09-29'", T9),
    # --- vong 2: luat moi, moi lan doc tu phu tron ky
    ("CTE hai nua sat nhau (<16 / >=16): theo luat moi chan", cte2("2026-09-16", "2026-09-16"), T9),
    ("UNION nhanh hai them AND date <> ngay giua", F + D + " UNION " + F + D + " AND date <> '2026-09-10'", T9),
    ("UNION nhanh hai them OR cot khac", F + D + " UNION " + F + D + " OR line_code = 'A'", T9),
    ("WHERE ngoai thu hep CTE dung ky", "WITH a AS (SELECT date, qty FROM core.facts_daily_output WHERE " + D + ") "
     "SELECT SUM(qty) AS t FROM a WHERE date >= '2026-09-05'", T9),
    ("truy van con FROM thu hep", "SELECT SUM(qty) AS t FROM (SELECT date, qty FROM core.facts_daily_output WHERE " + D + ") x "
     "WHERE x.date <= '2026-09-20'", T9),
    ("UNION nhanh hai rong hon ky", F + D + " UNION " + F + "date >= '2026-08-31' AND date <= '2026-09-30'", T9),
    ("UNION nhanh hai dung ky + nhanh ba lech", F + D + " UNION " + F + D + " UNION " + F + "date >= '2026-09-01' AND date <= '2026-09-29'", T9),
    ("bang thang UNION nhanh thieu thang 9", M + "month >= '2026-07' AND month <= '2026-09' UNION " + M + "month >= '2026-07' AND month <= '2026-08'", ("2026-07-01", "2026-09-30")),
    ("bang thang thua thang 10", M + "month >= '2026-07' AND month <= '2026-10' GROUP BY month", ("2026-07-01", "2026-09-30")),
    ("bang thang AND month <> 2026-08", M + "month >= '2026-07' AND month <= '2026-09' AND month <> '2026-08'", ("2026-07-01", "2026-09-30")),
]
for ten, sql, ky in QUA:
    ly = L.kiem_khop_ky(sql, ky[0], ky[1])
    check("QUA %s" % ten, ly == "", ly)
for ten, sql, ky in CHAN:
    try:
        ly = L.kiem_khop_ky(sql, ky[0], ky[1])
    except Exception as e:  # noqa: BLE001
        ly = "NEM"
        check("CHAN %s: khong nem" % ten, False, repr(e))
    check("CHAN %s" % ten, isinstance(ly, str) and ly != "", "LOT: SQL lech ky van qua")

# ky object date, ky hong
check("QUA ky la date object", L.kiem_khop_ky(F + D, date(2026, 9, 1), date(2026, 9, 30)) == "")
check("CHAN ky '2026-9-1' thieu so 0", L.kiem_khop_ky(F + D, "2026-9-1", "2026-09-30") != "")
check("CHAN ky None", L.kiem_khop_ky(F + D, None, None) != "")

# ReDoS: chuoi dai
for ten, sql in (("OR long nhau 50k", F + "(date >= '2026-09-01' OR " * 3000 + "1=1"),
                 ("a' lap 50k", F + "'" * 50000),
                 ("so sanh 50k", F + "date >= '2026-09-01' " + "AND date <= '2026-09-30' " * 3000),
                 ("ngoac 20k", F + "(" * 20000 + D + ")" * 20000),
                 ("chu thich /* lap", F + "/* " * 20000 + D)):
    t0 = time.perf_counter()
    try:
        ly = L.kiem_khop_ky(sql, *T9)
    except Exception as e:  # noqa: BLE001
        ly = "NEM %r" % e
    dt = time.perf_counter() - t0
    check("ReDoS %s < 1 s (%.2f)" % (ten, dt), dt < 1.0)
    check("ReDoS %s khong nem" % ten, not str(ly).startswith("NEM"), ly)

# Cau khong ky -> thieu_ky, 0 LLM (qua tks.chay)
dw_reader.enabled = lambda: True


class Svc:
    async def _token_ok(self, f, t, m):
        return True


async def _snap(code):
    return date(2026, 10, 1)


ss.get_supply_service = lambda: Svc()
dw_reader.snapshot_date = _snap
tks._bay_gio = lambda: datetime(2026, 10, 12, 10, 0, tzinfo=tks._VN)
GOI = []
REAL = L.sinh_va_chay


async def fake(c, f, **kw):
    GOI.append(kw)
    return {"ok": True, "cot": ["t"], "dong": [[1]], "so_dong": 1, "bang": ["core.facts_daily_output"],
            "co_the_bi_cat": False, "giai_thich": ""}


def chay(f):
    GOI.clear()
    L.sinh_va_chay = fake
    data_notes.begin()
    try:
        asyncio.run(tks.chay({"adapter": "tra_kho", "raw_query": "x", "filters": f, "auth": {"mes_token": "tokOK"}}))
        return "rows"
    except tks.TraKhoTraLoi as e:
        return "tc:" + str(e.ly_do or "")
    except Exception as e:  # noqa: BLE001
        return "nem:" + type(e).__name__
    finally:
        L.sinh_va_chay = REAL


for ten, f in (("khong from/to", {"factoryCode": "TMS"}), ("chi from", {"factoryCode": "TMS", "from": "2026-09-01"}),
               ("from/to rong", {"factoryCode": "TMS", "from": "", "to": ""}),
               ("from sau to", {"factoryCode": "TMS", "from": "2026-09-30", "to": "2026-09-01"}),
               ("ngay vo ly", {"factoryCode": "TMS", "from": "2026-02-30", "to": "2026-03-01"})):
    k = chay(f)
    check("service %s -> thieu_ky, 0 sinh (%s)" % (ten, k), k == "tc:thieu_ky" and not GOI, GOI)
k = chay({"factoryCode": "TMS", "from": "2025-12-31", "to": "2026-01-01"})
check("service ranh gioi 31/12-01/01 truyen dung d0/d1 (%s)" % k, k == "rows" and GOI
      and GOI[0].get("tu_ngay") == date(2025, 12, 31) and GOI[0].get("den_ngay") == date(2026, 1, 1), GOI)

# ---- vong 3: duong thu hep ky khac cot ngay (tinh tay: thuc te mat ngay nao thi ky bi thu hep) ----
_FA = "core.facts_daily_output"
_AL = "WITH a AS (SELECT date AS d, qty FROM " + _FA + " WHERE " + D + ") "
V3_CHAN = [
    ("bi danh d + so sanh voi truy van con MIN (mat ngay dau)", _AL + "SELECT SUM(qty) FROM a WHERE d > (SELECT MIN(d) FROM a)"),
    ("bi danh d + NOT IN truy van con (mat ngay co qty=0)", _AL + "SELECT SUM(qty) FROM a WHERE d NOT IN (SELECT d FROM a WHERE qty = 0)"),
    ("CTE to_char(date,'DD') AS dd roi WHERE dd > '05' (mat 5 ngay dau)",
     "WITH a AS (SELECT to_char(date,'DD') AS dd, qty FROM " + _FA + " WHERE " + D + ") SELECT SUM(qty) FROM a WHERE dd > '05'"),
    ("ROW_NUMBER() OVER (ORDER BY date) roi rn > 5 (mat 5 ngay dau)",
     "WITH a AS (SELECT qty, ROW_NUMBER() OVER (ORDER BY date) rn FROM " + _FA + " WHERE " + D + ") SELECT SUM(qty) FROM a WHERE rn > 5"),
    ("ROW_NUMBER() OVER (ORDER BY date DESC) rn <= 7 (chi 7 ngay cuoi)",
     "WITH a AS (SELECT date, qty, ROW_NUMBER() OVER (ORDER BY date DESC) rn FROM " + _FA + " WHERE " + D + ") SELECT SUM(qty) FROM a WHERE rn <= 7"),
    ("truy van con ORDER BY date LIMIT 100 roi SUM (cat ngay)",
     "SELECT SUM(qty) FROM (SELECT qty FROM " + _FA + " WHERE " + D + " ORDER BY date LIMIT 100) x"),
]
V3_QUA = [
    ("GROUP BY bi danh d", _AL + "SELECT d, SUM(qty) FROM a GROUP BY d ORDER BY d"),
    ("window SUM OVER (ORDER BY date) o SELECT", "SELECT date, SUM(qty) OVER (ORDER BY date) FROM " + _FA + " WHERE " + D),
    ("DISTINCT ON + ORDER BY date DESC", "SELECT DISTINCT ON (line_code) line_code, date, qty FROM " + _FA + " WHERE " + D + " ORDER BY line_code, date DESC"),
    ("COUNT(DISTINCT date)", "SELECT COUNT(DISTINCT date) FROM " + _FA + " WHERE " + D),
    ("top 5 line GROUP BY + LIMIT 5", "SELECT line_code, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY line_code ORDER BY q DESC LIMIT 5"),
]
for ten, sq in V3_CHAN:
    check("v3 CHAN: " + ten, bool(L.kiem_khop_ky(sq, *T9)), sq[:120])
for ten, sq in V3_QUA:
    check("v3 QUA: " + ten, L.kiem_khop_ky(sq, *T9) == "", L.kiem_khop_ky(sq, *T9)[:120])
_sq = "SELECT CASE WHEN date < '2026-09-16' THEN 'dau' ELSE 'cuoi' END k, SUM(qty) FROM " + _FA + " WHERE " + D + " GROUP BY 1"
print("GHI-CHU (khong tinh HONG): CASE nhan 2 nua ky ->", "chan" if L.kiem_khop_ky(_sq, *T9) else "qua")
_t = time.time()
L.kiem_khop_ky("SELECT SUM(qty) FROM " + _FA + " WHERE " + D + " AND " + "(" * 1800, *T9)
L.kiem_khop_ky("SELECT " + ",".join(["CASE WHEN date>1 THEN ("] * 100), *T9)
check("v3 ReDoS < 1 s", time.time() - _t < 1.0, time.time() - _t)

# ---- vong 4: luat _lop_ngoai_loc (mong doi tinh tay: thuc te mat ngay / dong nao thi ky bi thu hep) ----
_A4 = ("WITH a AS (SELECT date AS d, line_code, qty, ROW_NUMBER() OVER (PARTITION BY line_code ORDER BY date) rn FROM "
       + _FA + " WHERE " + D + ") ")
_DF = D.replace(" AND ", " AND f.")
_CTE2 = ("WITH a AS (SELECT line_code, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY line_code), "
         "b AS (SELECT line_code, SUM(qty) q2 FROM core.fact_defect WHERE " + D + " GROUP BY line_code) ")
V4_CHAN = [
    ("NATURAL JOIN voi VALUES (giu dung 1 ngay 05)", _A4 + "SELECT SUM(qty) FROM a NATURAL JOIN (VALUES ('2026-09-05'::date)) v(d)"),
    ("INNER JOIN VALUES ON", _A4 + "SELECT SUM(qty) FROM a JOIN (VALUES (DATE '2026-09-05')) v(d) ON v.d = a.d"),
    ("FROM a, VALUES + WHERE rn>5 (mat 5 dong dau moi line)", _A4 + "SELECT SUM(qty) FROM a, (VALUES (1)) v(x) WHERE rn > 5"),
    ("CROSS JOIN LATERAL co LIMIT 1 (chi 1 dong)",
     "SELECT SUM(x.qty) FROM (SELECT 1) s CROSS JOIN LATERAL (SELECT qty FROM " + _FA + " WHERE " + D + " ORDER BY date LIMIT 1) x"),
    ("LIMIT 3 o tang thu 3", "SELECT SUM(q) FROM (SELECT q FROM (SELECT q FROM (SELECT qty q FROM " + _FA + " WHERE " + D
     + ") x1) x2 LIMIT 3) x3"),
    ("LIMIT sau cung trong lan doc fact long 3 tang", "SELECT SUM(q) FROM (SELECT q FROM (SELECT q FROM (SELECT qty q FROM "
     + _FA + " WHERE " + D + " LIMIT 3) x1) x2) x3"),
    ("ngoac thua quanh dieu kien rn", _A4 + "SELECT SUM(qty) FROM a WHERE (((rn > 5)))"),
    ("chu thich /* */ va -- chen giua FROM a ... WHERE", _A4 + "SELECT SUM(qty) FROM a /* x */ -- y\n WHERE /* z */ rn > 5"),
    ("wHeRe viet lan", _A4 + "SELECT SUM(qty) FrOm a wHeRe rn > 5"),
    ("fact + CTE o ngoai cung, loc bang WHERE", _A4 + "SELECT SUM(f.qty) FROM " + _FA + " f, a WHERE f." + _DF),
    ("fact JOIN CTE ON (chi giu ngay co rn=1)", _A4 + "SELECT SUM(f.qty) FROM " + _FA + " f JOIN a ON a.rn = 1 AND a.d = f.date WHERE f." + _DF),
    ("SELECT con vo huong co WHERE trong danh sach cot", _A4 + "SELECT (SELECT SUM(qty) FROM a WHERE rn > 5) AS t"),
    ("HAVING ngoai CTE", _A4 + "SELECT line_code, SUM(qty) FROM a GROUP BY line_code HAVING MIN(rn) > 1 AND SUM(qty) > 0"),
    # LOT that su: kiem tra cac duong cat ngay khong qua WHERE/ON/LIMIT (tinh tay: moi ca deu mat ngay)
    ("FILTER (WHERE rn > 5) tren CTE (mat 5 ngay dau moi line)", _A4 + "SELECT SUM(qty) FILTER (WHERE rn > 5) FROM a"),
    ("SUM(CASE WHEN rn > 5 ...) tren CTE (mat 5 ngay dau)", _A4 + "SELECT SUM(CASE WHEN rn > 5 THEN qty END) FROM a"),
    ("DISTINCT ON (line_code) ORDER BY date DESC trong CTE (moi line chi 1 ngay cuoi)",
     "WITH a AS (SELECT DISTINCT ON (line_code) line_code, qty FROM " + _FA + " WHERE " + D
     + " ORDER BY line_code, date DESC) SELECT SUM(qty) FROM a"),
    ("NATURAL JOIN hai CTE (b chi giu line co loi: inner join cat dong)",
     "WITH a AS (SELECT line_code, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY line_code), "
     "b AS (SELECT line_code FROM core.fact_defect WHERE " + D + " AND qty > 0 GROUP BY line_code) "
     "SELECT SUM(q) FROM a NATURAL JOIN b"),
]
V4_QUA = [
    ("top-N LIMIT o ngoai cung", _A4 + "SELECT line_code, SUM(qty) q FROM a GROUP BY line_code ORDER BY q DESC LIMIT 5"),
    ("FETCH FIRST o ngoai cung", _A4 + "SELECT line_code FROM a ORDER BY line_code FETCH FIRST 3 ROWS ONLY"),
    ("OFFSET o ngoai cung", _A4 + "SELECT line_code FROM a ORDER BY line_code OFFSET 2"),
    ("window o ngoai cung", _A4 + "SELECT line_code, SUM(qty) OVER (ORDER BY d) FROM a"),
    ("GROUP BY bi danh d", _A4 + "SELECT d, SUM(qty) FROM a GROUP BY d ORDER BY d"),
    ("UNION ALL hai fact cung ky", "SELECT SUM(qty) FROM " + _FA + " WHERE " + D + " UNION ALL SELECT SUM(qty) FROM core.fact_defect WHERE " + D),
    ("tu khoa WHERE trong chuoi '...' khong tinh", _A4 + "SELECT 'WHERE x' AS t, SUM(qty) FROM a"),
    ("truy van con FROM + GROUP BY ngoai", "SELECT line_code, SUM(q) FROM (SELECT line_code, SUM(qty) q FROM " + _FA + " WHERE " + D
     + " GROUP BY line_code) x GROUP BY line_code"),
    ("SELECT con trong danh sach cot khong WHERE", _A4 + "SELECT (SELECT SUM(qty) FROM a) AS t"),
    ("FILTER (WHERE qty > 0) tren chinh lan doc fact (khong cham ky)", "SELECT SUM(qty) FILTER (WHERE qty > 0) FROM " + _FA + " WHERE " + D),
    ("JOIN dim ON o lan doc core (nguon core)", CHUA + "a.date >= '2026-09-01' AND a.date <= '2026-09-30'"),
    ("hai CTE cross join khong ON (FROM a, b)", _CTE2 + "SELECT a.q, b.q2 FROM a, b"),
]
for ten, sq in V4_CHAN:
    check("v4 CHAN: " + ten, bool(L.kiem_khop_ky(sq, *T9)), sq[:140])
for ten, sq in V4_QUA:
    check("v4 QUA: " + ten, L.kiem_khop_ky(sq, *T9) == "", L.kiem_khop_ky(sq, *T9)[:120])
# TABLESAMPLE: chan o lop guard (kiem_cau_llm), khong phai kiem_khop_ky
check("v4 CHAN: TABLESAMPLE (guard)", L.kiem_cau_llm("SELECT SUM(qty) FROM " + _FA + " TABLESAMPLE SYSTEM (10) WHERE " + D)[0] is None)
# GHI-CHU (khong tinh HONG): rui ro chan qua tay / lot chua dong
for ten, sq in (
        ("JOIN hai CTE bang ON line_code (ty le loi/san luong theo line)", _CTE2 + "SELECT a.line_code, b.q2 / a.q FROM a JOIN b ON a.line_code = b.line_code"),
        ("JOIN hai CTE bang USING (line_code)", _CTE2 + "SELECT line_code FROM a JOIN b USING (line_code)"),
        ("EXCEPT giua hai lan doc fact, nhanh sau them qty = 0 (mat ngay co dong qty=0)",
         "SELECT date FROM " + _FA + " WHERE " + D + " EXCEPT SELECT date FROM " + _FA + " WHERE " + D + " AND qty = 0"),
        ("INTERSECT giua hai lan doc fact, nhanh sau them qty > 0",
         "SELECT date FROM " + _FA + " WHERE " + D + " INTERSECT SELECT date FROM " + _FA + " WHERE " + D + " AND qty > 0")):
    print("GHI-CHU v4 (khong tinh HONG):", ten, "->", "chan" if L.kiem_khop_ky(sq, *T9) else "qua")
# hieu nang / ReDoS: moi ca < 1 s
_PERF = [
    "SELECT SUM(x) FROM " + "(SELECT x FROM " * 300 + "(SELECT qty x FROM " + _FA + " WHERE " + D + ") z" + ") z" * 300,
    _A4 + "SELECT SUM(qty) FROM a" + ", a" * 1500,
    _A4 + "SELECT SUM(qty) FROM a" + " /* c */" * 3000 + " WHERE rn > 5",
    _A4 + "SELECT SUM(qty) FROM a WHERE " + "(" * 1500 + "rn > 5" + ")" * 1500,
    _A4 + "SELECT " + ", ".join("(SELECT 1 FROM a WHERE rn = %d)" % i for i in range(400)),
    "SELECT 1 " + "LIMIT 1 " * 2000,
    _A4 + "SELECT SUM(qty) FROM a " + "JOIN a ON TRUE " * 400,
    "SELECT " + "'WHERE' || " * 3000 + "'x' FROM " + _FA + " WHERE " + D,
]
for i, sq in enumerate(_PERF):
    _t = time.time()
    L.kiem_khop_ky(sq, *T9)
    _dt = time.time() - _t
    check("v4 hieu nang ca %d < 1 s (%.3f s)" % (i, _dt), _dt < 1.0, _dt)

print("%d ca" % n_ca)
print("%s — %d loi" % ("DAT" if not bad else "HONG", bad))
sys.exit(1 if bad else 0)
