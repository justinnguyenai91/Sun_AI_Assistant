# -*- coding: utf-8 -*-
"""B64-3 — sun-tester: ca ep hai chieu cho kiem_khop_ky (mong doi tinh tay tu ky, khong chep dau ra). 0 Groq / MES / kho.
  CHAN NHAM: SQL dung ky phai qua.  LOT: SQL lech ky phai bi chan.  Cau khong ky -> thieu_ky 0 LLM.  ReDoS < 1 s.
Chay:  python tests/test_b64_3_tester.py   (tu thu muc Backend)
"""
import contextlib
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


# BAI 54 v3 — ly do khai o file nay: goi thang tra_kho_service.chay(plan) (token trong plan), khong qua /analyze
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f(ly_do) if f else contextlib.nullcontext()


def _khai_theo_loi_goi(coro):
    """BAI 54 v4: plan["auth"] / tham so token KHONG con la nguon token nguoi hoi (chi khai bao). Ca goi thang adapter
    voi plan mang token (hoac tham so token=) = nguoi hoi CO token -> KHAI nguoi hoi nhu cua vao that, tu auth cua plan
    / tham so ma ca truyen vao coroutine (doc doi so da gan: cr_frame.f_locals truoc lan chay dau). Khong token ->
    khai dich vu nhu v3. Cay truoc v4 (plan con la nguon) -> giu khai dich vu."""
    ly_do = os.path.basename(__file__) + ": goi thang adapter"
    try:
        from app.adapters import auth_plan as _ap, mes_token as _mt
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    if not hasattr(_ap, "authorization"):
        return _dich_vu(ly_do)
    loc = getattr(getattr(coro, "cr_frame", None), "f_locals", None) or {}
    pl = loc.get("plan", loc.get("execution_plan"))
    a = pl.get("auth") if isinstance(pl, dict) else None
    ctx = {}
    if isinstance(a, dict):
        if "mes_token" in a:
            ctx["mes_token"] = a.get("mes_token")
        if "token" in a:
            ctx["externalApiToken"] = a.get("token")
    if not ctx and loc.get("token") is not None:
        ctx["mes_token"] = loc.get("token")
    if all(_mt.rong(v) for v in ctx.values()):
        return _dich_vu(ly_do)
    return _ap.nguoi_hoi(ctx)


def _chay_dich_vu(coro):
    """asyncio.run trong khai bao cua ca (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _khai_theo_loi_goi(coro):
        return asyncio.run(coro)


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
    ("CTE bao CTE: mot fact + SELECT ngoai", "WITH a AS (SELECT line_code, SUM(qty) AS q FROM core.facts_daily_output WHERE "
     + D + " GROUP BY line_code) SELECT * FROM a", T9),
    ("chu thich khong che dieu kien", F + "date >= '2026-09-01' -- dau\n AND date <= '2026-09-30' /* cuoi */", T9),
]
CHAN = [
    ("[dieu phoi 13/10: trai danh sach trang] CTE dung ky dung 2 lan (FROM a x, a y dau phay)", "WITH a AS (SELECT SUM(qty) AS q FROM core.facts_daily_output WHERE " + D + ") SELECT x.q, y.q FROM a x, a y", T9),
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
        _chay_dich_vu(tks.chay({"adapter": "tra_kho", "raw_query": "x", "filters": f, "auth": {"mes_token": "tokOK"}}))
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
    ("UNION ALL hai fact cung ky", "SELECT SUM(qty) FROM " + _FA + " WHERE " + D + " UNION ALL SELECT SUM(qty) FROM core.fact_defect WHERE " + D),
    ("truy van con FROM + GROUP BY ngoai", "SELECT line_code, SUM(q) FROM (SELECT line_code, SUM(qty) q FROM " + _FA + " WHERE " + D
     + " GROUP BY line_code) x GROUP BY line_code"),
    ("FILTER (WHERE qty > 0) tren chinh lan doc fact (khong cham ky)", "SELECT SUM(qty) FILTER (WHERE qty > 0) FROM " + _FA + " WHERE " + D),
    ("JOIN dim ON o lan doc core (nguon core)", CHUA + "a.date >= '2026-09-01' AND a.date <= '2026-09-30'"),
]
for ten, sq in V4_CHAN:
    check("v4 CHAN: " + ten, bool(L.kiem_khop_ky(sq, *T9)), sq[:140])
for ten, sq in V4_QUA:
    check("v4 QUA: " + ten, L.kiem_khop_ky(sq, *T9) == "", L.kiem_khop_ky(sq, *T9)[:120])
V4_MOVED = [
    ("top-N LIMIT o ngoai cung", _A4 + "SELECT line_code, SUM(qty) q FROM a GROUP BY line_code ORDER BY q DESC LIMIT 5"),
    ("FETCH FIRST o ngoai cung", _A4 + "SELECT line_code FROM a ORDER BY line_code FETCH FIRST 3 ROWS ONLY"),
    ("OFFSET o ngoai cung", _A4 + "SELECT line_code FROM a ORDER BY line_code OFFSET 2"),
    ("window o ngoai cung", _A4 + "SELECT line_code, SUM(qty) OVER (ORDER BY d) FROM a"),
    ("GROUP BY bi danh d", _A4 + "SELECT d, SUM(qty) FROM a GROUP BY d ORDER BY d"),
    ("tu khoa WHERE trong chuoi '...' khong tinh", _A4 + "SELECT 'WHERE x' AS t, SUM(qty) FROM a"),
    ("SELECT con trong danh sach cot khong WHERE", _A4 + "SELECT (SELECT SUM(qty) FROM a) AS t"),
    ("hai CTE cross join khong ON (FROM a, b)", _CTE2 + "SELECT a.q, b.q2 FROM a, b"),
]
for ten, sq in V4_MOVED:
    check("v5 CHAN [dieu phoi 13/10: trai danh sach trang]: " + ten, bool(L.kiem_khop_ky(sq, *T9)), sq[:140])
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

# ---- vong 5: DANH SACH TRANG theo lop (mong doi tinh tay: lop tren fact chi gop / so hoc / GROUP / ORDER / JOIN CTE da gop) ----
_C4 = "WITH a AS (SELECT date AS d, line_code, qty FROM " + _FA + " WHERE " + D + ") "   # CTE sach, khong window
V5_QUA = [
    ("top-N LIMIT o ngoai cung (CTE sach)", _C4 + "SELECT line_code, SUM(qty) q FROM a GROUP BY line_code ORDER BY q DESC LIMIT 5"),
    ("FETCH FIRST o ngoai cung (CTE sach)", _C4 + "SELECT line_code FROM a ORDER BY line_code FETCH FIRST 3 ROWS ONLY"),
    ("OFFSET o ngoai cung (CTE sach)", _C4 + "SELECT line_code FROM a ORDER BY line_code OFFSET 2"),
    ("window o ngoai cung (CTE sach)", _C4 + "SELECT line_code, SUM(qty) OVER (ORDER BY d) FROM a"),
    ("GROUP BY bi danh d (CTE sach)", _C4 + "SELECT d, SUM(qty) FROM a GROUP BY d ORDER BY d"),
    ("tu khoa WHERE trong chuoi (CTE sach)", _C4 + "SELECT 'WHERE x' AS t, SUM(qty) FROM a"),
    ("SELECT con khong WHERE (CTE sach)", _C4 + "SELECT (SELECT SUM(qty) FROM a) AS t"),
    ("SELECT con vo huong canh cot gop", _C4 + "SELECT line_code, SUM(qty), (SELECT SUM(qty) FROM a) AS tong FROM a GROUP BY line_code"),
    ("ty le theo line: CTE san luong JOIN CTE ke hoach USING line_code",
     "WITH o AS (SELECT line_code, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY line_code), p AS (SELECT line_code, SUM(plan_qty) pq "
     "FROM core.facts_daily_po WHERE plan_date >= '2026-09-01' AND plan_date <= '2026-09-30' GROUP BY line_code) "
     "SELECT line_code, q, pq, ROUND(100.0 * q / NULLIF(pq, 0), 1) FROM o JOIN p USING (line_code) ORDER BY 4 DESC"),
    ("ty le theo line: ON o.line_code = p.line_code (truy van con)",
     "SELECT x.line_code, x.q, y.pq FROM (SELECT line_code, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY line_code) x JOIN "
     "(SELECT line_code, SUM(plan_qty) pq FROM core.facts_daily_po WHERE plan_date >= '2026-09-01' AND plan_date <= '2026-09-30' "
     "GROUP BY line_code) y ON x.line_code = y.line_code"),
    ("LEFT JOIN hai CTE gop theo line_code", _CTE2 + "SELECT a.line_code, a.q, b.q2 FROM a LEFT JOIN b ON a.line_code = b.line_code"),
    ("RIGHT JOIN hai CTE gop theo line_code", _CTE2 + "SELECT a.line_code, a.q, b.q2 FROM a RIGHT JOIN b ON a.line_code = b.line_code"),
    ("FULL JOIN USING hai CTE gop theo line_code", _CTE2 + "SELECT line_code, a.q, b.q2 FROM a FULL JOIN b USING (line_code)"),
    ("tong theo thang GROUP BY to_char", "SELECT to_char(date, 'YYYY-MM') m, SUM(qty) FROM " + _FA + " WHERE " + D + " GROUP BY 1"),
    ("top-5 line", "SELECT line_code, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY line_code ORDER BY q DESC LIMIT 5"),
    ("top-5 line qua CTE gop", _C4 + ", b AS (SELECT line_code, SUM(qty) q FROM a GROUP BY line_code) SELECT line_code, q FROM b ORDER BY q DESC LIMIT 5"),
    ("so sanh 2 nua bang UNION ALL, moi nhanh dung ky", "SELECT 'x' k, SUM(qty) FROM " + _FA + " WHERE " + D + " UNION ALL SELECT 'y', SUM(qty) FROM "
     + _FA + " WHERE " + D),
    ("dem ngay co san xuat (COUNT DISTINCT + qty > 0 o lan doc)", "SELECT COUNT(DISTINCT date) FROM " + _FA + " WHERE " + D + " AND qty > 0"),
    ("dem ngay co san xuat (GROUP BY date trong truy van con)", "SELECT COUNT(*) FROM (SELECT date FROM " + _FA + " WHERE " + D
     + " AND qty > 0 GROUP BY date) x"),
    ("dem ngay qua CTE gop theo ngay", "WITH a AS (SELECT date, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY date) SELECT COUNT(*) FROM a"),
    ("trung binh / ngay qua CTE gop", _C4 + ", b AS (SELECT d, SUM(qty) q FROM a GROUP BY d) SELECT AVG(q) FROM b"),
    ("ROUND(SUM/NULLIF(COUNT))", _C4 + "SELECT ROUND(SUM(qty) / NULLIF(COUNT(*), 0), 2) FROM a"),
    ("CAST/COALESCE tren CTE", _C4 + "SELECT COALESCE(CAST(SUM(qty) AS numeric), 0)::int FROM a"),
    ("GROUP BY 1 ORDER BY 2 DESC tren CTE", _C4 + "SELECT line_code, SUM(qty) FROM a GROUP BY 1 ORDER BY 2 DESC"),
    ("CTE gop sau CTE tho roi SELECT ORDER BY", _C4 + ", b AS (SELECT line_code, SUM(qty) q FROM a GROUP BY line_code) SELECT line_code, q FROM b ORDER BY q DESC"),
    ("chu thich -- 'WHERE' cuoi cau", _C4 + "SELECT SUM(qty) FROM a -- WHERE\n"),
    ("hoa/thuong lan lon lop tren", _C4.replace("WITH", "wItH").replace("SELECT", "sElEcT") + "SeLeCt SuM(qty) FrOm a"),
    ("fact: loc cot khac bang truy van con vo huong (khong cham ngay)", "SELECT SUM(qty) FROM " + _FA + " WHERE " + D
     + " AND qty > (SELECT AVG(qty) FROM " + _FA + " WHERE " + D + ")"),
]
V5_CHAN = [
    # trai danh sach trang (lop tren fact chi duoc gop / so hoc / GROUP / ORDER / JOIN CTE da gop)
    ("WHERE lop tren (CTE sach, d > ngay giua)", _C4 + "SELECT SUM(qty) FROM a WHERE d > '2026-09-05'"),
    ("WHERE ngoac + chu thuong lop tren", _C4.replace("WITH", "with").replace("SELECT", "select") + "select sum(qty) from a where (d > '2026-09-05')"),
    ("FILTER tren CTE sach", _C4 + "SELECT SUM(qty) FILTER (WHERE d > '2026-09-15') FROM a"),
    ("CASE lop tren CTE sach", _C4 + "SELECT SUM(CASE WHEN d > '2026-09-15' THEN qty END) FROM a"),
    ("so sanh d = ANY(ARRAY[...])", _C4 + "SELECT SUM(qty) FROM a WHERE d = ANY(ARRAY['2026-09-05'::date])"),
    ("JOIN unnest(ARRAY) giu 1 ngay", _C4 + "SELECT SUM(a.qty) FROM a JOIN unnest(ARRAY['2026-09-05'::date]) u(d) ON a.d = u.d"),
    ("CTE unnest(ARRAY) roi JOIN ON", _C4 + ", u AS (SELECT unnest(ARRAY['2026-09-05'::date]) AS d) SELECT SUM(qty) FROM a JOIN u ON a.d = u.d"),
    ("CTE VALUES tro thanh bang", "WITH v AS (VALUES (1)) SELECT * FROM v"),
    ("VALUES lam CTE roi JOIN giu 1 ngay", _C4 + ", v AS (SELECT * FROM (VALUES ('2026-09-05'::date)) t(d)) SELECT SUM(qty) FROM a JOIN v ON a.d = v.d"),
    ("WITH RECURSIVE (nhan dong)", "WITH RECURSIVE a AS (SELECT qty, 1 AS n FROM " + _FA + " WHERE " + D + " UNION ALL SELECT qty, n + 1 FROM a) SELECT SUM(qty) FROM a"),
    ("SELECT con vo huong co WHERE lop tren", _C4 + "SELECT (SELECT SUM(qty) FROM a WHERE d > '2026-09-05')"),
    ("SELECT con vo huong co LIMIT 1", _C4 + "SELECT (SELECT qty FROM a ORDER BY d LIMIT 1)"),
    ("FROM a, VALUES dau phay co chu thich", _C4 + "SELECT SUM(qty) FROM a /*x*/ , /*y*/ (VALUES (1)) v"),
    ("EXCEPT hai lan doc fact (nhanh sau them qty = 0)", "SELECT date FROM " + _FA + " WHERE " + D + " EXCEPT SELECT date FROM " + _FA + " WHERE " + D + " AND qty = 0"),
    ("INTERSECT hai lan doc fact (nhanh sau them qty > 0)", "SELECT date FROM " + _FA + " WHERE " + D + " INTERSECT SELECT date FROM " + _FA + " WHERE " + D + " AND qty > 0"),
    ("UNION giua lop tren CTE", _C4 + "SELECT SUM(qty) FROM a UNION ALL SELECT SUM(qty) FROM a"),
    ("LIMIT trong CTE (cat 10 dong)", "WITH a AS (SELECT qty FROM " + _FA + " WHERE " + D + " LIMIT 10) SELECT SUM(qty) FROM a"),
    ("window trong truy van con (RANK)", "SELECT SUM(qty) FROM (SELECT qty, RANK() OVER (ORDER BY qty DESC) r FROM " + _FA + " WHERE " + D + ") x"),
    ("FETCH trong truy van con", _C4 + "SELECT SUM(qty) FROM (SELECT qty FROM a ORDER BY d FETCH FIRST 2 ROWS ONLY) x"),
    ("OFFSET trong truy van con", _C4 + "SELECT SUM(qty) FROM (SELECT qty FROM a ORDER BY d OFFSET 2) x"),
    ("JOIN ON tran ngay lech d = d + 1", "WITH a AS (SELECT date d, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY date), b AS (SELECT date d, SUM(qty) q2 FROM "
     + _FA + " WHERE " + D + " GROUP BY date) SELECT SUM(a.q) FROM a JOIN b ON a.d = b.d + 1"),
    ("JOIN ON them a.q > 0", "WITH a AS (SELECT date d, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY date), b AS (SELECT date d, SUM(qty) q2 FROM "
     + _FA + " WHERE " + D + " GROUP BY date) SELECT SUM(a.q) FROM a JOIN b ON a.d = b.d AND a.q > 0"),
    ("JOIN khoa thieu cot GROUP BY (nhan dong)", "WITH a AS (SELECT date d, line_code, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY date, line_code), "
     "b AS (SELECT date d, SUM(qty) q2 FROM " + _FA + " WHERE " + D + " GROUP BY date) SELECT SUM(q) FROM a JOIN b USING (d)"),
    ("JOIN ON TRUE tu-join", _C4 + "SELECT SUM(a.qty) FROM a JOIN a b ON TRUE"),
    ("CTE gop JOIN bang core.dim_org (tron core + CTE)", "SELECT o.line_code, o.q FROM (SELECT line_code, SUM(qty) q FROM " + _FA + " WHERE " + D
     + " GROUP BY line_code) o JOIN core.dim_org p ON o.line_code = p.line_code"),
    ("CTE gop theo date roi JOIN CTE khac ky hep (b chi tu 09-05)", "WITH a AS (SELECT date d, SUM(qty) q FROM " + _FA + " WHERE " + D
     + " GROUP BY date), b AS (SELECT date d, SUM(qty) q2 FROM core.fact_defect WHERE date >= '2026-09-05' AND date <= '2026-09-30' GROUP BY date) "
     "SELECT a.d, a.q, b.q2 FROM a JOIN b ON a.d = b.d"),
    # so hoc tren cot suy ra tu ngay: chan nho extract / date_part / moc ngay ngoai WHERE (tinh tay: moi ca mat ngay 1-5)
    ("SUM(qty*(...::int)) cast boolean tu dd", "WITH a AS (SELECT extract(day from date) AS dd, qty FROM " + _FA + " WHERE " + D + ") SELECT SUM(qty*((dd/6)>0)::int) FROM a"),
    ("SUM(qty*sign(dd-5))", "WITH a AS (SELECT extract(day from date) AS dd, qty FROM " + _FA + " WHERE " + D + ") SELECT SUM(qty*sign(dd-5)) FROM a"),
    ("GREATEST/LEAST loc ngay", "WITH a AS (SELECT extract(day from date) AS dd, qty FROM " + _FA + " WHERE " + D + ") SELECT SUM(qty*GREATEST(LEAST(dd-5,1),0)) FROM a"),
    ("floor((dd+999999994)/1e9) loc ngay", "WITH a AS (SELECT extract(day from date) AS dd, qty FROM " + _FA + " WHERE " + D
     + ") SELECT SUM(qty*floor((dd+999999994)/1000000000)) FROM a"),
    ("chia 0 qua NULLIF(floor(dd/6),0) bo ngay 1-5", "WITH a AS (SELECT extract(day from date) AS dd, qty FROM " + _FA + " WHERE " + D
     + ") SELECT SUM(qty/NULLIF(floor(dd/6),0)) FROM a"),
    ("NULLIF(dd,1)*0 + qty bo ngay 1", "WITH a AS (SELECT extract(day from date) AS dd, qty FROM " + _FA + " WHERE " + D + ") SELECT SUM(qty+NULLIF(dd,1)*0) FROM a"),
    ("date_part('day') AS dd", "WITH a AS (SELECT date_part('day', date) AS dd, qty FROM " + _FA + " WHERE " + D + ") SELECT SUM(qty) FROM a"),
    ("date - DATE '2026-09-01' lam trong so", "WITH a AS (SELECT (date - DATE '2026-09-01') AS off, qty FROM " + _FA + " WHERE " + D
     + ") SELECT SUM(qty*floor((off+999999994)/1000000000)) FROM a"),
    ("fact: AND extract(day) > 5", "SELECT SUM(qty) FROM " + _FA + " WHERE " + D + " AND extract(day from date) > 5"),
    ("fact: AND to_char(date,'DD') > '05'", "SELECT SUM(qty) FROM " + _FA + " WHERE " + D + " AND to_char(date,'DD') > '05'"),
    ("fact: AND date BETWEEN 09-05 AND 09-30", "SELECT SUM(qty) FROM " + _FA + " WHERE " + D + " AND date BETWEEN '2026-09-05' AND '2026-09-30'"),
    ("fact: AND date IN ('2026-09-05')", "SELECT SUM(qty) FROM " + _FA + " WHERE " + D + " AND date IN ('2026-09-05')"),
    ("fact: AND date + 0 > ...", "SELECT SUM(qty) FROM " + _FA + " WHERE " + D + " AND date + 0 > '2026-09-05'"),
    ("fact: SUM(CASE WHEN date > ..)", "SELECT SUM(CASE WHEN date > '2026-09-15' THEN qty END) FROM " + _FA + " WHERE " + D),
    ("fact: HAVING COUNT(DISTINCT date) > 5", "SELECT line_code, SUM(qty) FROM " + _FA + " WHERE " + D + " GROUP BY line_code HAVING COUNT(DISTINCT date) > 5"),
    ("so sanh 2 ky khac nhau bang UNION ALL (moi nhanh chi phu 1 thang cua ky 2 thang)",
     "SELECT 'T8' k, SUM(qty) FROM " + _FA + " WHERE date >= '2026-08-01' AND date <= '2026-08-31' UNION ALL SELECT 'T9', SUM(qty) FROM "
     + _FA + " WHERE date >= '2026-09-01' AND date <= '2026-09-30'"),
]
for ten, sq in V5_QUA:
    check("v5 QUA: " + ten, L.kiem_khop_ky(sq, *T9) == "", L.kiem_khop_ky(sq, *T9)[:140])
for ten, sq in V5_CHAN:
    if ten.startswith("so sanh 2 ky khac nhau"):
        continue  # theo thiet ke chi 1 ky / cau; ghi chu ben duoi
    check("v5 CHAN: " + ten, bool(L.kiem_khop_ky(sq, *T9)), sq[:140])
# CHAN NHAM: JOIN hai CTE gop theo NGAY / bi danh (so lieu theo ngay: san luong JOIN loi). Tinh tay: moi CTE doc du ky,
# khoa JOIN = dung cot GROUP BY, khong nhan dong, khong loc them ngay -> phai QUA.
_GA = ("WITH a AS (SELECT date AS d, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY date), b AS (SELECT date AS d, SUM(qty) q2 FROM "
       "core.fact_defect WHERE " + D + " GROUP BY date) ")
_GB = ("WITH a AS (SELECT date, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY date), b AS (SELECT date, SUM(qty) q2 FROM "
       "core.fact_defect WHERE " + D + " GROUP BY date) ")
_GC = ("WITH a AS (SELECT date AS d, line_code, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY date, line_code), b AS (SELECT date AS d, "
       "line_code, SUM(qty) q2 FROM core.fact_defect WHERE " + D + " GROUP BY date, line_code) ")
_GL = ("WITH a AS (SELECT line_code AS l, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY line_code), b AS (SELECT line_code AS l, SUM(qty) q2 "
       "FROM core.fact_defect WHERE " + D + " GROUP BY line_code) ")
V5_NHAM = [
    ("JOIN ON a.d = b.d, SELECT date AS d ... GROUP BY date", _GA + "SELECT a.d, a.q, b.q2 FROM a JOIN b ON a.d = b.d ORDER BY a.d"),
    ("JOIN ON a.date = b.date (cot ten date)", _GB + "SELECT a.date, a.q, b.q2 FROM a JOIN b ON a.date = b.date ORDER BY a.date"),
    ("JOIN USING (date)", _GB + "SELECT date, a.q, b.q2 FROM a JOIN b USING (date)"),
    ("JOIN ON ngay + line_code (hai cot GROUP BY, bi danh d)", _GC + "SELECT a.d, a.line_code, a.q, b.q2 FROM a JOIN b ON a.d = b.d AND a.line_code = b.line_code"),
    ("JOIN USING (d, line_code)", _GC + "SELECT d, line_code, a.q, b.q2 FROM a JOIN b USING (d, line_code)"),
    ("JOIN ON a.l = b.l, SELECT line_code AS l ... GROUP BY line_code", _GL + "SELECT a.l, a.q, b.q2 FROM a JOIN b ON a.l = b.l"),
]
for ten, sq in V5_NHAM:
    check("v5 CHAN NHAM (phai QUA): " + ten, L.kiem_khop_ky(sq, *T9) == "", L.kiem_khop_ky(sq, *T9)[:160])
# ky 2 thang: so sanh 2 thang phai qua dang GROUP BY thang (mot lan doc phu ca ky)
check("v5 QUA: so sanh 2 thang GROUP BY to_char tren ky 2 thang", L.kiem_khop_ky(
    "SELECT to_char(date, 'YYYY-MM') m, SUM(qty) FROM " + _FA + " WHERE date >= '2026-08-01' AND date <= '2026-09-30' GROUP BY 1",
    "2026-08-01", "2026-09-30") == "")
# GHI-CHU RUI RO (khong tinh HONG): QUA nhung cat ngay / dong, chi nguoi co y moi viet
_ST = {
    "SUM(qty*floor((d-(SELECT MIN(d) FROM a)+999999994)/1e9)) (mat ngay dau)": _C4 + "SELECT SUM(qty*floor((d-(SELECT MIN(d) FROM a)+999999994)/1000000000)) FROM a",
    "SUM(qty/NULLIF(floor((d-MIN)...),0)) (NULL ngay dau)": _C4 + "SELECT SUM(qty/NULLIF(floor((d-(SELECT MIN(d) FROM a)+999999994)/1000000000),0)) FROM a",
    "fact: qty+NULLIF(date-MIN(date),0)*0": "SELECT SUM(qty+NULLIF(date-(SELECT MIN(date) FROM " + _FA + " WHERE " + D + "),0)*0) FROM " + _FA + " WHERE " + D,
    "CTE GROUP BY qty khong ham gop (khu trung gia tri)": _C4 + ", b AS (SELECT qty FROM a GROUP BY qty) SELECT SUM(qty) FROM b",
    "SELECT DISTINCT qty o lop tren": _C4 + "SELECT SUM(qty) FROM (SELECT DISTINCT qty FROM a) x",
    "SUM(DISTINCT qty)": _C4 + "SELECT SUM(DISTINCT qty) FROM a",
    "JOIN date hai CTE, b loc line_code = 'A' (chi ngay line A co SX)": "WITH a AS (SELECT date AS d, SUM(qty) q FROM " + _FA + " WHERE " + D
        + " GROUP BY d), b AS (SELECT date AS d, SUM(qty) q2 FROM " + _FA + " WHERE " + D + " AND line_code = 'A' GROUP BY d) SELECT SUM(a.q) FROM a JOIN b ON a.d = b.d",
}
for ten, sq in _ST.items():
    print("GHI-CHU v5 RUI RO (khong tinh HONG):", ten, "->", "chan" if L.kiem_khop_ky(sq, *T9) else "QUA")
# hieu nang / ReDoS lop moi: moi ca < 1 s
_P5 = [
    "WITH a AS (SELECT line_code, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY line_code) SELECT " + "a.q+" * 3000 + "1 FROM a",
    "SELECT " + "SUM(q) q" + ", SUM(q) q" * 2000 + " FROM (SELECT line_code, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY line_code) x",
    "WITH " + ", ".join("c%d AS (SELECT line_code, SUM(qty) q FROM %s WHERE %s GROUP BY line_code)" % (i, _FA, D) for i in range(300))
    + " SELECT 1 FROM c0 " + " ".join("JOIN c%d ON c0.line_code = c%d.line_code" % (i, i) for i in range(1, 300)),
    "SELECT 1 FROM x " + "JOIN y ON a.b = b.c AND " * 2000 + "a.b = b.c",
    "SELECT " + "(" * 5000 + "1" + ")" * 5000,
    _C4 + "SELECT * FROM a " + "UNION ALL SELECT * FROM a " * 2000,
    _C4 + "SELECT SUM(qty) FROM a " + "LEFT JOIN a ON TRUE " * 400,
    "SELECT 'x" * 3000,
    "WITH a AS (SELECT 1) " + "SELECT (" * 800 + "SELECT 1 FROM a" + ")" * 800,
]
for i, sq in enumerate(_P5):
    _t = time.time()
    L.kiem_khop_ky(sq, *T9)
    _dt = time.time() - _t
    check("v5 hieu nang ca %d < 1 s (%.3f s)" % (i, _dt), _dt < 1.0, _dt)
# vi du trong prompt tu qua bo kiem (khop ky + guard) va prompt <= 9600 byte
_VD = L._VI_DU_TY_LE % ("2026-09-01", "2026-09-30", "2026-09-01", "2026-09-30")
check("v5 vi du prompt qua kiem_khop_ky", L.kiem_khop_ky(_VD, *T9) == "", L.kiem_khop_ky(_VD, *T9)[:120])
_ms = L._build_messages("ty le san luong / ke hoach theo line", "TMS", tu_ngay=date(2026, 9, 1), den_ngay=date(2026, 9, 30))
check("v5 prompt he thong <= 9600 byte (%d)" % len(_ms[0]["content"].encode()), len(_ms[0]["content"].encode()) <= 9600)
check("v5 prompt co vi du JOIN CTE da gop", "JOIN kh ON sl.line_code = kh.line_code" in _ms[1]["content"])

# ===== V6 tester: khoa JOIN quy ve bieu thuc goc =====
def _cte(sel, grp, tbl=None, extra=""):
    return "SELECT " + sel + " FROM " + (tbl or _FA) + " WHERE " + D + extra + " GROUP BY " + grp
_FD = "core.fact_defect"
V6_NHAM = [
    ("ngay x line GROUP BY 1,2 JOIN ON ca hai", "WITH a AS (" + _cte("date, line_code, SUM(qty) q", "1, 2") + "), b AS (" + _cte("date, line_code, SUM(qty) q2", "1, 2", _FD)
     + ") SELECT a.date, a.line_code, a.q, b.q2 FROM a JOIN b ON a.date = b.date AND a.line_code = b.line_code"),
    ("ngay x line, bi danh + GROUP BY so + USING", "WITH a AS (" + _cte("date AS d, line_code AS l, SUM(qty) q", "1, 2") + "), b AS (" + _cte("date AS d, line_code AS l, SUM(qty) q2", "d, l", _FD)
     + ") SELECT d, l, a.q, b.q2 FROM a JOIN b USING (d, l)"),
    ("ty le theo line (khong ky)", "WITH sl AS (" + _cte("line_code, SUM(qty) q", "line_code") + "), kh AS (" + _cte("line_code, SUM(qty) q2", "line_code", _FD)
     + ") SELECT sl.line_code, sl.q / NULLIF(kh.q2, 0) FROM sl JOIN kh ON sl.line_code = kh.line_code"),
    ("san luong va loi theo ngay, thu tu doi", "WITH a AS (" + _cte("date, SUM(qty) q", "date") + "), b AS (" + _cte("date, SUM(qty) q2", "date", _FD)
     + ") SELECT a.date, a.q, b.q2 FROM b JOIN a ON b.date = a.date ORDER BY 1"),
    ("ba CTE JOIN theo ngay", "WITH a AS (" + _cte("date, SUM(qty) q", "date") + "), b AS (" + _cte("date, SUM(qty) q2", "date", _FD)
     + "), c AS (" + _cte("date, SUM(qty) q3", "date") + ") SELECT a.date, a.q, b.q2, c.q3 FROM a JOIN b ON a.date = b.date JOIN c ON c.date = a.date"),
    ("khoa la thang to_char GROUP BY 1 hai ben", "WITH a AS (" + _cte("to_char(date, 'YYYY-MM') m, SUM(qty) q", "1") + "), b AS (" + _cte("to_char(date, 'YYYY-MM') m, SUM(qty) q2", "1", _FD)
     + ") SELECT a.m, a.q, b.q2 FROM a JOIN b ON a.m = b.m"),
]
for ten, sq in V6_NHAM:
    check("v6 CHAN NHAM (phai QUA): " + ten, L.kiem_khop_ky(sq, *T9) == "", L.kiem_khop_ky(sq, *T9)[:160])
_A6 = "WITH a AS (" + _cte("date, SUM(qty) q", "date") + "), "
V6_LOT = [
    ("qty AS date, GROUP BY date (ten tron uu tien cot vao)", "WITH a AS (" + _cte("qty AS date, SUM(qty) s", "date") + "), b AS (" + _cte("date, SUM(qty) q2", "date", _FD)
     + ") SELECT a.date, a.s, b.q2 FROM a JOIN b ON a.date = b.date"),
    ("GROUP BY 1,2 tro sai cot (qty, date) khoa chi date", "WITH a AS (" + _cte("qty, date, COUNT(*) c", "1, 2") + "), b AS (" + _cte("date, SUM(qty) q2", "date", _FD)
     + ") SELECT a.date, a.c, b.q2 FROM a JOIN b ON a.date = b.date"),
    ("ON co OR", _A6 + "b AS (" + _cte("date, SUM(qty) q2", "date", _FD) + ") SELECT a.q, b.q2 FROM a JOIN b ON a.date = b.date OR a.q > 0"),
    ("ON a.date < b.date", _A6 + "b AS (" + _cte("date, SUM(qty) q2", "date", _FD) + ") SELECT a.q, b.q2 FROM a JOIN b ON a.date < b.date"),
    ("ON a.date > b.date", _A6 + "b AS (" + _cte("date, SUM(qty) q2", "date", _FD) + ") SELECT a.q, b.q2 FROM a JOIN b ON a.date > b.date"),
    ("ON hai ve cung CTE a.date = a.date + 1", _A6 + "b AS (" + _cte("date, SUM(qty) q2", "date", _FD) + ") SELECT a.q, b.q2 FROM a JOIN b ON a.date = b.date + 1"),
    ("USING cot khong thuoc GROUP BY (q)", _A6 + "b AS (" + _cte("date, SUM(qty) q", "date", _FD) + ") SELECT a.date, a.q FROM a JOIN b USING (q)"),
    ("ON khoa chi q, bo date", _A6 + "b AS (" + _cte("date, SUM(qty) q2", "date", _FD) + ") SELECT a.q, b.q2 FROM a JOIN b ON a.q = b.q2"),
    ("ON khoa date + q (thua q)", _A6 + "b AS (" + _cte("date, SUM(qty) q2", "date", _FD) + ") SELECT a.q, b.q2 FROM a JOIN b ON a.date = b.date AND a.q = b.q2"),
    ("tu JOIN a x JOIN a y ON x.date = y.date + 1", _A6 + "b AS (SELECT 1 z) SELECT x.q, y.q FROM a x JOIN a y ON x.date = y.date + 1"),
    ("tu JOIN a x JOIN a y ON x.date < y.date", _A6 + "b AS (SELECT 1 z) SELECT x.q, y.q FROM a x JOIN a y ON x.date < y.date"),
    ("ba CTE, JOIN thu 2 theo q", _A6 + "b AS (" + _cte("date, SUM(qty) q2", "date", _FD) + "), c AS (" + _cte("date, SUM(qty) q3", "date")
     + ") SELECT a.date FROM a JOIN b ON a.date = b.date JOIN c ON c.q3 > 0"),
    ("MIN(date) AS date GROUP BY line_code, JOIN date", "WITH a AS (" + _cte("MIN(date) AS date, SUM(qty) q", "line_code") + "), b AS (" + _cte("date, SUM(qty) q2", "date", _FD)
     + ") SELECT a.q, b.q2 FROM a JOIN b ON a.date = b.date"),
    ("moc ngay trong ON", _A6 + "b AS (" + _cte("date, SUM(qty) q2", "date", _FD) + ") SELECT a.q, b.q2 FROM a JOIN b ON a.date = b.date AND a.date > '2026-09-01'"),
]
for ten, sq in V6_LOT:
    check("v6 LOT (phai CHAN): " + ten, bool(L.kiem_khop_ky(sq, *T9)), sq[:200])
# ghi chu (khong tinh HONG): dang can nhac RUI RO / khong ro
_N6 = {
    "date + 0 AS date o b, JOIN a.date = b.date (cung gia tri ngay, khong cat: dung la QUA)": _A6 + "b AS (" + _cte("date + 0 AS date, SUM(qty) q2", "date + 0", _FD) + ") SELECT a.q, b.q2 FROM a JOIN b ON a.date = b.date",
    "RUI RO: qty AS date hai ben GROUP BY qty, JOIN date (khoa that la qty, loc theo du lieu)": "WITH a AS (" + _cte("qty AS date, COUNT(*) c", "qty") + "), b AS (" + _cte("qty AS date, COUNT(*) c2", "qty", _FD) + ") SELECT a.date, a.c, b.c2 FROM a JOIN b ON a.date = b.date",
    "ON a.date::date = b.date (cast khoa)": _A6 + "b AS (" + _cte("date, SUM(qty) q2", "date", _FD) + ") SELECT a.q, b.q2 FROM a JOIN b ON a.date::date = b.date",
    "a doc du ky, b loc qty>0 GROUP BY date, JOIN date (loc ngay theo du lieu)": _A6 + "b AS (" + _cte("date, SUM(qty) q2", "date", _FD, " AND qty > 0")
        + ") SELECT a.q, b.q2 FROM a JOIN b ON a.date = b.date",
    "a, b loc line_code = 'A' vs 'B' JOIN date (ngay ca 2 line cung chay)": "WITH a AS (" + _cte("date, SUM(qty) q", "date", _FA, " AND line_code = 'A'") + "), b AS ("
        + _cte("date, SUM(qty) q2", "date", _FA, " AND line_code = 'B'") + ") SELECT a.date, a.q, b.q2 FROM a JOIN b ON a.date = b.date",
}
for ten, sq in _N6.items():
    print("GHI-CHU v6 (khong tinh HONG):", ten, "->", ("chan: " + L.kiem_khop_ky(sq, *T9)[:90]) if L.kiem_khop_ky(sq, *T9) else "QUA")
_P6 = [
    "WITH a AS (SELECT date AS d, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY 1) SELECT 1 FROM a x " + "JOIN a y ON x.d = y.d AND " * 1500 + "x.d = y.d",
    "WITH " + ", ".join("c%d AS (SELECT date AS d, SUM(qty) q FROM %s WHERE %s GROUP BY 1)" % (i, _FA, D) for i in range(300)) + " SELECT 1 FROM c0 "
    + " ".join("JOIN c%d USING (d)" % i for i in range(1, 300)),
    "WITH a AS (SELECT " + "date AS d, " * 1500 + "SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY " + ", ".join(str(i) for i in range(1, 1501)) + ") SELECT 1 FROM a",
    "WITH a AS (SELECT date, SUM(qty) q FROM " + _FA + " WHERE " + D + " GROUP BY date) SELECT 1 FROM a JOIN a b ON " + "(" * 2000 + "a.date = b.date" + ")" * 2000,
]
for i, sq in enumerate(_P6):
    _t = time.time()
    L.kiem_khop_ky(sq, *T9)
    _dt = time.time() - _t
    check("v6 hieu nang ca %d < 1 s (%.3f s)" % (i, _dt), _dt < 1.0, _dt)

print("%d ca" % n_ca)
print("%s — %d loi" % ("DAT" if not bad else "HONG", bad))
sys.exit(1 if bad else 0)
