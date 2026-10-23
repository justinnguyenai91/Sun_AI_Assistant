# -*- coding: utf-8 -*-
"""B64-3 — moc ky trong SQL tra_kho khop hai dau ky ke hoach (from / to). 0 Groq / MES / sun_dw / Redis.

  (a) kiem_khop_ky: dung ky (bang ngay / bang thang, hoa / thuong / xuong dong / chu thich, DATE '..' / '..'::date /
      CAST, BETWEEN, >= / < dau thang sau, date_trunc / to_char tron thang, truy van con, CASE trong
      ky, ky 1 ngay, ky le, nhieu thang, vat nam, 29/02) -> qua; lech 1 ngay moi dau, lech nam, thieu dau duoi / tren,
      hai dieu kien chong, date_trunc / '2026-09' ky le, EXTRACT / date_part / to_date / current_date, IN thieu /
      thua / ho, literal ngoai ky, co gio, cot gio, dd/mm/yyyy, CTE ho cuoi, CTE chia nua ky (B64-3 v2: moi lan doc tu phu
      ca ky), truy van con khong loc ky, UNION nhanh
      lech, cot thang tren bang ngay -> chan. Ky hong / SQL rong / qua dai -> chan; 50k ky tu < 1 s.
  (b) sinh_va_chay: prompt co ky (khong "Hom nay"); lech -> LLM sua 1 lan kem ky da hieu; con lech -> ky_lech, 0 kho;
      vuot_ky van truoc; ky hong -> ky_lech 0 LLM; khoa cache theo ky; cache SQL khac ky khong chay; bang thang ky le
      -> theo_thang.
  (c) tra_kho_service: truyen d0 / d1; ky_lech -> hoi lai kem ky da hieu; theo_thang -> ghi chu; thieu ky -> 0 sinh.

Chay:  python tests/test_tra_kho_khop_ky.py   (tu thu muc Backend)
"""
import contextlib
import asyncio
import inspect
import io
import json
import os
import sys
import time
from datetime import date, datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
for _k, _v in {"BACKEND": "groq", "API_KEYS": "khoa-thu-b64-3", "RATE_LIMIT": "100000",
               "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
               "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co",
               "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
               "DW_READER_PASSWORD": "Pw!b64-3#x"}.items():
    os.environ.setdefault(_k, _v)
os.environ["TRA_KHO_CHAT"] = "1"

from app.adapters import data_notes, dw_reader, tra_kho  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import tra_kho_llm as L  # noqa: E402
from app.adapters import tra_kho_service as tks  # noqa: E402
from app.adapters.errors import ThieuNhaMay  # noqa: E402
from app.ai import groq_keys  # noqa: E402

bad = 0
n_ca = 0


# BAI 54 v3 — ly do khai o file nay: goi thang tra_kho_llm.sinh_va_chay / tra_kho_service.chay, khong qua /analyze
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
        print("HONG", ten, ct)


# ============================================================================ (a) kiem_khop_ky
F = "SELECT SUM(qty) AS t FROM core.facts_daily_output WHERE "
FD = "SELECT SUM(qty) AS t FROM core.fact_defect WHERE "
ST = "SELECT scope, SUM(closing_qty) AS t FROM core.fact_stock_month WHERE scope = 'warehouse' AND "
T9 = ("2026-09-01", "2026-09-30")
LE = ("2026-09-05", "2026-09-20")
HAI = ("2026-08-05", "2026-09-20")
T78 = ("2026-07-01", "2026-08-31")
CTE = ("WITH a AS (SELECT SUM(qty) AS q1 FROM core.facts_daily_output WHERE date >= '2026-09-01' AND date <= '%s'), "
       "b AS (SELECT SUM(qty) AS q2 FROM core.facts_daily_output WHERE date >= '%s' AND date <= '%s') "
       "SELECT q1, q2 FROM a, b")

DUNG = [  # (ten, sql, (tu, den))
    ("bang ngay >= / <=", F + "date >= '2026-09-01' AND date <= '2026-09-30'", T9),
    ("thuong + xuong dong + chu thich",
     "select sum(qty) as t\nfrom core.facts_daily_output -- ky thang 9\nwhere date >= '2026-09-01'\n"
     "  and /* dau tren */ date <= '2026-09-30'", T9),
    ("HOA toan bo", "SELECT SUM(QTY) AS T FROM CORE.FACTS_DAILY_OUTPUT WHERE DATE >= '2026-09-01' AND DATE <= "
     "'2026-09-30'", T9),
    ("BETWEEN DATE '..' AND '..'::date", F + "date BETWEEN DATE '2026-09-01' AND '2026-09-30'::date", T9),
    (">= / < dau thang sau", F + "date >= '2026-09-01' AND date < '2026-10-01'", T9),
    ("> ngay truoc / <=", F + "date > '2026-08-31' AND date <= '2026-09-30'", T9),
    ("dao ve CAST('..' AS date) <= date", F + "CAST('2026-09-01' AS date) <= date AND '2026-09-30' >= date", T9),
    ("ngoac bao", F + "(date >= '2026-09-01') AND ((date <= '2026-09-30'))", T9),
    ("date::date", F + "date::date >= '2026-09-01' AND date::date <= '2026-09-30'", T9),
    ("date_trunc month tron thang", F + "date_trunc('month', date) = '2026-09-01'", T9),
    ("date_trunc day", F + "date_trunc('day', date) >= '2026-09-05' AND date_trunc('day', date) <= '2026-09-20'", LE),
    ("to_char YYYY-MM tron thang", F + "to_char(date, 'YYYY-MM') = '2026-09'", T9),
    ("to_char YYYY-MM-DD ky le", F + "to_char(date, 'YYYY-MM-DD') BETWEEN '2026-09-05' AND '2026-09-20'", LE),
    ("ky le >= / <=", F + "date >= '2026-09-05' AND date <= '2026-09-20'", LE),
    ("IN ngay lien", F + "date IN ('2026-09-05', '2026-09-06', '2026-09-07')", ("2026-09-05", "2026-09-07")),
    ("ky 1 ngay =", F + "date = '2026-09-30'", ("2026-09-30", "2026-09-30")),
    ("ky 1 ngay BETWEEN", F + "date BETWEEN '2026-09-30' AND '2026-09-30'", ("2026-09-30", "2026-09-30")),
    ("29/02 mot ngay", F + "date = '2028-02-29'", ("2028-02-29", "2028-02-29")),
    ("thang 2 nam nhuan < 01/03", F + "date >= '2028-02-01' AND date < '2028-03-01'", ("2028-02-01", "2028-02-29")),
    ("thang 2 nam nhuan <= 29/02", F + "date >= '2028-02-01' AND date <= '2028-02-29'", ("2028-02-01", "2028-02-29")),
    ("vat nam", F + "date >= '2025-12-15' AND date <= '2026-01-10'", ("2025-12-15", "2026-01-10")),
    ("vat nam < 01/01 thang sau", F + "date >= '2025-12-01' AND date < '2026-02-01'", ("2025-12-01", "2026-01-31")),
    ("nhieu thang GROUP BY to_char",
     "SELECT to_char(date, 'YYYY-MM') AS thang, SUM(rows) AS luot FROM core.facts_daily_output WHERE "
     "date >= '2026-07-01' AND date < '2026-09-01' GROUP BY 1 ORDER BY 1", T78),
    ("truy van con dim + bound", "SELECT line_code, SUM(qty) AS t FROM core.facts_daily_output WHERE date >= "
     "'2026-09-01' AND date <= '2026-09-30' AND line_code IN (SELECT line_code FROM core.dim_org WHERE state = 'Y') "
     "GROUP BY line_code", T9),
    ("truy van con fact cung ky", "SELECT SUM(qty) AS t FROM core.facts_daily_output WHERE date >= '2026-09-01' AND "
     "date <= '2026-09-30' AND line_code IN (SELECT line_code FROM core.facts_daily_defect WHERE date >= "
     "'2026-09-01' AND date <= '2026-09-30')", T9),
    # B64-3 v3: cot ky o SELECT / GROUP BY / ORDER BY / PARTITION BY / DISTINCT ON / THEN khong loc dong -> qua
    ("CTE dung ky + ngoai GROUP BY/ORDER BY date", "WITH a AS (SELECT date, qty FROM core.facts_daily_output WHERE "
     "date >= '2026-09-01' AND date <= '2026-09-30') SELECT date, SUM(qty) AS t FROM a GROUP BY date ORDER BY date", T9),
    ("truy van con dung ky + ngoai chon x.date", "SELECT x.date, x.qty FROM (SELECT date, qty FROM "
     "core.facts_daily_output WHERE date >= '2026-09-01' AND date <= '2026-09-30') x ORDER BY x.date", T9),
    ("PARTITION BY / DISTINCT ON date", "SELECT DISTINCT ON (date) date, SUM(qty) OVER (PARTITION BY date ORDER BY "
     "date) AS t FROM core.facts_daily_output WHERE date >= '2026-09-01' AND date <= '2026-09-30'", T9),
    ("CASE..END truoc cot date o SELECT", "SELECT CASE WHEN qty > 0 THEN 'co' ELSE 'khong' END AS c, date, "
     "CASE WHEN qty > 0 THEN date END AS d FROM core.facts_daily_output WHERE date >= '2026-09-01' AND "
     "date <= '2026-09-30'", T9),
    ("IS NOT NULL them", F + "date >= '2026-09-01' AND date <= '2026-09-30' AND date IS NOT NULL", T9),
    ("plan_date bang lenh", "SELECT SUM(plan_qty) AS t FROM core.fact_production_order WHERE plan_date >= "
     "'2026-09-01' AND plan_date <= '2026-09-30'", T9),
    ("fact_defect + dieu kien khac", FD + "level = 'product' AND date >= '2026-09-01' AND date <= '2026-09-30'", T9),
    ("UNION hai nhanh cung ky", F + "date >= '2026-09-01' AND date <= '2026-09-30' UNION ALL " + F
     + "date >= '2026-09-01' AND date <= '2026-09-30'", T9),
    ("cot ngoac kep \"date\"", F + "\"date\" >= '2026-09-01' AND \"date\" <= '2026-09-30'", T9),
    # bang thang
    ("thang IN du (ky le)", ST + "month IN ('2026-08', '2026-09') GROUP BY scope", HAI),
    ("thang = tron thang", ST + "month = '2026-09' GROUP BY scope", T9),
    ("thang = ky le trong 1 thang", ST + "month = '2026-09' GROUP BY scope", LE),
    ("month_start = DATE 01", ST + "month_start = DATE '2026-09-01' GROUP BY scope", T9),
    ("thang BETWEEN", ST + "month BETWEEN '2026-08' AND '2026-09' GROUP BY scope", ("2026-08-01", "2026-09-30")),
    ("thang >= / <=", ST + "month >= '2026-08' AND month <= '2026-09' GROUP BY scope", HAI),
    ("thang vat nam", ST + "month IN ('2025-12', '2026-01') GROUP BY scope", ("2025-12-20", "2026-01-05")),
    ("chi dim (khong fact)", "SELECT line_code FROM core.dim_org WHERE state = 'Y'", T9),
    # B64-3 v4: lop ngoai CTE / truy van con duoc gop, sap, cat top-N o SELECT ngoai cung, window o SELECT
    ("CTE + ngoai GROUP BY ORDER BY LIMIT top-N", "WITH a AS (SELECT line_code, qty FROM core.facts_daily_output "
     "WHERE date >= '2026-09-01' AND date <= '2026-09-30') SELECT line_code, SUM(qty) AS t FROM a GROUP BY "
     "line_code ORDER BY t DESC LIMIT 5", T9),
    ("truy van con + window o SELECT ngoai", "SELECT line_code, q, RANK() OVER (ORDER BY q DESC) AS r FROM (SELECT "
     "line_code, SUM(qty) AS q FROM core.facts_daily_output WHERE date >= '2026-09-01' AND date <= '2026-09-30' "
     "GROUP BY line_code) x ORDER BY r FETCH FIRST 3 ROWS ONLY", T9),
    ("DISTINCT ON ngoai truy van con", "SELECT DISTINCT ON (line_code) line_code, date, q FROM (SELECT line_code, "
     "date, SUM(qty) AS q FROM core.facts_daily_output WHERE date >= '2026-09-01' AND date <= '2026-09-30' GROUP BY "
     "line_code, date) x ORDER BY line_code, q DESC", T9),
    ("ky la date object", F + "date >= '2026-09-01' AND date <= '2026-09-30'", (date(2026, 9, 1), date(2026, 9, 30))),
]

CHAN = [  # (ten, sql, (tu, den))
    ("lech 1 ngay dau duoi (muon)", F + "date >= '2026-09-02' AND date <= '2026-09-30'", T9),
    ("lech 1 ngay dau duoi (som)", F + "date >= '2026-08-31' AND date <= '2026-09-30'", T9),
    ("lech 1 ngay dau tren (som)", F + "date >= '2026-09-01' AND date <= '2026-09-29'", T9),
    ("lech 1 ngay dau tren (muon)", F + "date >= '2026-09-01' AND date <= '2026-10-01'", T9),
    ("< ngay cuoi (thieu ngay cuoi)", F + "date >= '2026-09-01' AND date < '2026-09-30'", T9),
    ("> ngay dau (thieu ngay dau)", F + "date > '2026-09-01' AND date <= '2026-09-30'", T9),
    ("lech nam", F + "date >= '2025-09-01' AND date <= '2025-09-30'", T9),
    ("lech nam dau tren", F + "date >= '2026-09-01' AND date <= '2027-09-30'", T9),
    ("thieu dau duoi", F + "date <= '2026-09-30'", T9),
    ("thieu dau tren", F + "date >= '2026-09-01'", T9),
    ("khong WHERE", "SELECT SUM(qty) AS t FROM core.facts_daily_output", T9),
    ("WHERE khong ky", F + "line_code = 'RA01'", T9),
    ("chong: hai dau duoi (thu hep)", F + "date >= '2026-09-01' AND date >= '2026-09-05' AND date <= '2026-09-30'", T9),
    ("chong: dau duoi thua ngoai ky", F + "date >= '2026-08-01' AND date >= '2026-09-01' AND date <= '2026-09-30'", T9),
    ("chong: hai dau tren", F + "date >= '2026-09-01' AND date <= '2026-09-30' AND date < '2026-09-15'", T9),
    ("BETWEEN dao", F + "date BETWEEN '2026-09-30' AND '2026-09-01'", T9),
    ("BETWEEN lech", F + "date BETWEEN '2026-09-01' AND '2026-10-01'", T9),
    ("date_trunc month ky le", F + "date_trunc('month', date) = '2026-09-01'", LE),
    ("date_trunc month ngay 05", F + "date_trunc('month', date) = '2026-09-05'", T9),
    ("date_trunc week", F + "date_trunc('week', date) >= '2026-08-31' AND date <= '2026-09-30'", T9),
    ("to_char '2026-09' ky le", F + "to_char(date, 'YYYY-MM') = '2026-09'", LE),
    ("to_char YYYYMM", F + "to_char(date, 'YYYYMM') = '202609'", T9),
    ("EXTRACT", F + "EXTRACT(MONTH FROM date) = 9 AND EXTRACT(YEAR FROM date) = 2026", T9),
    ("EXTRACT them vao bound dung", F + "date >= '2026-09-01' AND date <= '2026-09-30' AND extract(dow from date) = 1",
     T9),
    ("date_part", F + "date_part('year', date) = 2026 AND date >= '2026-09-01' AND date <= '2026-09-30'", T9),
    ("to_date", F + "date >= to_date('01/09/2026', 'DD/MM/YYYY') AND date <= '2026-09-30'", T9),
    ("to_date literal ISO", F + "date >= to_date('2026-09-01', 'YYYY-MM-DD') AND date <= '2026-09-30'", T9),
    ("current_date", F + "date >= '2026-09-01' AND date <= current_date", T9),
    ("interval", F + "date >= '2026-09-01' AND date < DATE '2026-09-01' + interval '1 month'", T9),
    ("literal co gio", F + "date >= '2026-09-01' AND date <= '2026-09-30 23:59:59'", T9),
    ("dd/mm/yyyy", F + "date >= '01/09/2026' AND date <= '2026-09-30'", T9),
    ("ngay vo ly 31/09", F + "date >= '2026-09-01' AND date <= '2026-09-31'", T9),
    ("IN ngay ho", F + "date IN ('2026-09-05', '2026-09-07')", ("2026-09-05", "2026-09-07")),
    ("CASE literal ngoai ky", "SELECT SUM(CASE WHEN date <= '2026-10-15' THEN qty END) AS x FROM "
     "core.facts_daily_output WHERE date >= '2026-09-01' AND date <= '2026-09-30'", T9),
    ("SELECT literal ngoai ky", "SELECT '2026-08-31' AS moc, SUM(qty) AS t FROM core.facts_daily_output WHERE "
     "date >= '2026-09-01' AND date <= '2026-09-30'", T9),
    ("cot gio defect_time", FD + "date >= '2026-09-01' AND date <= '2026-09-30' AND defect_time >= "
     "'2026-09-05'", T9),
    ("dieu kien cot ky la", F + "date >= '2026-09-01' AND date <= '2026-09-30' AND date IN (SELECT date FROM "
     "core.dim_org)", T9),
    ("CTE ho cuoi ky", CTE % ("2026-09-15", "2026-09-16", "2026-09-29"), T9),
    # B64-3 v2 SIET LUAT (khong phai noi): truoc day CTE hai nua sat nhau duoc qua nho ghep min/max cac lan doc;
    # cach ghep do lot nhanh UNION hep va CTE ho 1 ngay. Nay MOI lan doc phai tu phu ca ky -> chia nua bi chan.
    ("CTE hai nua ky sat nhau (siet luat B64-3 v2)", CTE % ("2026-09-15", "2026-09-16", "2026-09-30"), T9),
    ("UNION nhanh hai hep 1 ngay dau", F + "date >= '2026-09-01' AND date <= '2026-09-30' UNION ALL " + F
     + "date >= '2026-09-02' AND date <= '2026-09-30'", T9),
    ("CTE bang thang chia thang", "WITH a AS (SELECT SUM(closing_qty) AS q FROM core.fact_stock_month WHERE "
     "month IN ('2026-08')), b AS (SELECT SUM(closing_qty) AS q FROM core.fact_stock_month WHERE month IN "
     "('2026-09')) SELECT a.q, b.q FROM a, b", HAI),
    ("CTE nua sau ngoai ky", CTE % ("2026-09-15", "2026-09-16", "2026-10-15"), T9),
    ("truy van con fact khong loc ky", F + "date >= '2026-09-01' AND date <= '2026-09-30' AND line_code IN "
     "(SELECT line_code FROM core.facts_daily_defect WHERE qty > 0)", T9),
    ("truy van con fact lech ky", F + "date >= '2026-09-01' AND date <= '2026-09-30' AND line_code IN "
     "(SELECT line_code FROM core.facts_daily_defect WHERE date >= '2026-08-01' AND date <= '2026-08-31')", T9),
    ("UNION nhanh lech", F + "date >= '2026-09-01' AND date <= '2026-09-30' UNION ALL " + F
     + "date >= '2025-09-01' AND date <= '2025-09-30'", T9),
    ("cot month tren bang ngay", F + "month = '2026-09'", T9),
    ("cot date tren bang thang", ST + "date >= '2026-09-01' AND date <= '2026-09-30' GROUP BY scope", T9),
    # bang thang
    ("thang IN thieu (ky le 2 thang)", ST + "month IN ('2026-09') GROUP BY scope", HAI),
    ("thang IN thua", ST + "month IN ('2026-07', '2026-08', '2026-09') GROUP BY scope", HAI),
    ("thang IN ho", ST + "month IN ('2026-07', '2026-09') GROUP BY scope", ("2026-07-01", "2026-09-30")),
    ("thang lech nam", ST + "month = '2025-09' GROUP BY scope", T9),
    ("thang thieu dau tren", ST + "month >= '2026-08' GROUP BY scope", HAI),
    ("month_start ngay 05", ST + "month_start = DATE '2026-09-05' GROUP BY scope", T9),
    ("month dang ngay", ST + "month = '2026-09-01' GROUP BY scope", T9),
    ("thang khong WHERE ky", ST + "unit = 'PCS' GROUP BY scope", T9),
    # ky hong
    ("ky None", F + "date >= '2026-09-01' AND date <= '2026-09-30'", (None, None)),
    ("ky dao", F + "date >= '2026-09-01' AND date <= '2026-09-30'", ("2026-09-30", "2026-09-01")),
    ("ky ngay vo ly", F + "date >= '2026-09-01' AND date <= '2026-09-30'", ("2026-09-01", "2026-09-31")),
    ("ky chu so toan khổ", F + "date >= '2026-09-01' AND date <= '2026-09-30'", ("２０２６-09-01", "2026-09-30")),
    ("ky datetime", F + "date >= '2026-09-01' AND date <= '2026-09-30'", (datetime(2026, 9, 1), "2026-09-30")),
    ("ky so", F + "date >= '2026-09-01' AND date <= '2026-09-30'", (20260901, 20260930)),
    ("ky thieu so 0", F + "date >= '2026-09-01' AND date <= '2026-09-30'", ("2026-9-1", "2026-09-30")),
    ("moc 9999-12-31 > (tran date)", F + "date > '9999-12-31' AND date <= '2026-09-30'", T9),
    ("moc 0001-01-01 < (san date)", F + "date >= '2026-09-01' AND date < '0001-01-01'", T9),
    ("ky 9999-12-31", F + "date >= '9999-12-31' AND date <= '9999-12-31'", ("9999-12-30", "9999-12-31")),
    ("sql None", None, T9),
    ("sql rong", "   ", T9),
    ("sql khong tach duoc", F + "date >= '2026-09-01 AND date <= '2026-09-30'", T9),
    # B64-3 v3 (SIET LUAT, khong phai noi): moc / dieu kien ky chi nam trong WHERE cua chinh lan doc fact.
    # Truoc la QUA ("literal trong ky"): SUM(CASE WHEN date <= ..) thu hep ky ngay trong SELECT, khong phan biet
    # duoc voi cot phu "nua dau" -> chan; LLM sua bang GROUP BY date / hai lan doc rieng.
    ("CASE literal trong ky", "SELECT SUM(CASE WHEN date <= '2026-09-15' THEN qty ELSE 0 END) AS nua_dau, SUM(qty) "
     "AS ca_ky FROM core.facts_daily_output WHERE date >= '2026-09-01' AND date <= '2026-09-30'", T9),
    ("CASE nhan thang (bang thang)", "SELECT CASE WHEN month = '2026-09' THEN 'thang 9' ELSE 'khac' END AS nhan, "
     "SUM(closing_qty) AS t FROM core.fact_stock_month WHERE month = '2026-09' GROUP BY 1", T9),
    ("literal nhan o SELECT", "SELECT '2026-09-15' AS moc, SUM(qty) AS t FROM core.facts_daily_output WHERE "
     "date >= '2026-09-01' AND date <= '2026-09-30'", T9),
    ("WHERE ngoai CTE thu hep", "WITH a AS (SELECT date, qty FROM core.facts_daily_output WHERE date >= '2026-09-01' "
     "AND date <= '2026-09-30') SELECT SUM(qty) FROM a WHERE date >= '2026-09-05'", T9),
    ("WHERE ngoai truy van con thu hep", "SELECT SUM(qty) FROM (SELECT date, qty FROM core.facts_daily_output WHERE "
     "date >= '2026-09-01' AND date <= '2026-09-30') x WHERE x.date <= '2026-09-20'", T9),
    ("WHERE ngoai CTE: date = truy van con", "WITH a AS (SELECT date, qty FROM core.facts_daily_output WHERE "
     "date >= '2026-09-01' AND date <= '2026-09-30') SELECT SUM(qty) FROM a WHERE date = (SELECT MAX(date) FROM a)", T9),
    ("WHERE ngoai CTE: so 2 cot ky", "WITH a AS (SELECT date, plan_date, qty FROM core.facts_daily_output WHERE "
     "date >= '2026-09-01' AND date <= '2026-09-30') SELECT SUM(qty) FROM a WHERE date > plan_date", T9),
    ("HAVING ngoai thu hep", "SELECT date, SUM(qty) FROM core.facts_daily_output WHERE date >= '2026-09-01' AND "
     "date <= '2026-09-30' GROUP BY date HAVING MIN(date) >= '2026-09-10'", T9),
    ("HAVING cot ky khong literal", "SELECT line_code, SUM(qty) FROM core.facts_daily_output WHERE date >= "
     "'2026-09-01' AND date <= '2026-09-30' GROUP BY line_code HAVING MAX(date) > MIN(date)", T9),
    ("JOIN ON hai CTE theo date", "WITH a AS (SELECT date, qty FROM core.facts_daily_output WHERE date >= "
     "'2026-09-01' AND date <= '2026-09-30'), b AS (SELECT date, qty FROM core.facts_daily_defect WHERE date >= "
     "'2026-09-01' AND date <= '2026-09-30') SELECT SUM(a.qty) FROM a JOIN b ON a.date = b.date", T9),
    ("JOIN USING (date) hai CTE", "WITH a AS (SELECT date, qty FROM core.facts_daily_output WHERE date >= "
     "'2026-09-01' AND date <= '2026-09-30'), b AS (SELECT date FROM core.facts_daily_defect WHERE date >= "
     "'2026-09-01' AND date <= '2026-09-30') SELECT SUM(a.qty) FROM a JOIN b USING (date)", T9),
    ("FILTER (WHERE date..)", "SELECT SUM(qty) FILTER (WHERE date > '2026-09-10') AS t FROM core.facts_daily_output "
     "WHERE date >= '2026-09-01' AND date <= '2026-09-30'", T9),
    ("WHERE ngoai bang thang thu hep", "WITH a AS (SELECT month, closing_qty FROM core.fact_stock_month WHERE month IN "
     "('2026-08', '2026-09')) SELECT SUM(closing_qty) FROM a WHERE month = '2026-09'", HAI),
    ("WHERE ngoai CTE cot ky ngoac kep", "WITH a AS (SELECT date, qty FROM core.facts_daily_output WHERE date >= "
     "'2026-09-01' AND date <= '2026-09-30') SELECT SUM(qty) FROM a WHERE (\"date\") IS NOT NULL", T9),
    # B64-3 v4 luat 1: lop doc tu CTE / truy van con co WHERE / HAVING / ON / USING -> chan bat ke cot (bi danh,
    # cot dan xuat, so thu tu dong deu thu hep ky ma khong theo doi duoc)
    ("WHERE ngoai CTE cot khong phai ky", "WITH a AS (SELECT date, qty FROM core.facts_daily_output WHERE date >= "
     "'2026-09-01' AND date <= '2026-09-30') SELECT SUM(qty) FROM a WHERE qty > 0", T9),
    ("HAVING ngoai CTE", "WITH a AS (SELECT line_code, qty FROM core.facts_daily_output WHERE date >= '2026-09-01' "
     "AND date <= '2026-09-30') SELECT line_code, SUM(qty) FROM a GROUP BY line_code HAVING SUM(qty) > 0", T9),
    ("JOIN truy van con ON cot khac", "SELECT SUM(x.q) FROM (SELECT line_code, qty AS q FROM core.facts_daily_output "
     "WHERE date >= '2026-09-01' AND date <= '2026-09-30') x JOIN (SELECT line_code FROM core.facts_daily_defect "
     "WHERE date >= '2026-09-01' AND date <= '2026-09-30') y ON x.line_code = y.line_code", T9),
    ("WHERE ngoai CTE viet HOA + chu thich", "WITH a AS (SELECT date AS d, qty FROM core.facts_daily_output WHERE "
     "date >= '2026-09-01' AND date <= '2026-09-30') SELECT SUM(qty) FROM a -- x\n wHeRe d <> d", T9),
    # luat 2: LIMIT / OFFSET / FETCH khong o tang ngoai cung
    ("LIMIT trong CTE", "WITH a AS (SELECT qty FROM core.facts_daily_output WHERE date >= '2026-09-01' AND "
     "date <= '2026-09-30' ORDER BY qty DESC LIMIT 10) SELECT SUM(qty) FROM a", T9),
    ("OFFSET trong truy van con", "SELECT SUM(qty) FROM (SELECT qty FROM core.facts_daily_output WHERE date >= "
     "'2026-09-01' AND date <= '2026-09-30' ORDER BY date OFFSET 3) x", T9),
    ("FETCH FIRST trong truy van con", "SELECT SUM(qty) FROM (SELECT qty FROM core.facts_daily_output WHERE date >= "
     "'2026-09-01' AND date <= '2026-09-30' ORDER BY date FETCH FIRST 5 ROWS ONLY) x", T9),
    ("LIMIT trong nhanh UNION co ngoac", "(SELECT qty FROM core.facts_daily_output WHERE date >= '2026-09-01' AND "
     "date <= '2026-09-30' ORDER BY date LIMIT 3) UNION ALL (SELECT qty FROM core.facts_daily_output WHERE date >= "
     "'2026-09-01' AND date <= '2026-09-30')", T9),
]

for ten, sql, ky in DUNG:
    ly = L.kiem_khop_ky(sql, ky[0], ky[1])
    check("(a) dung %s -> qua" % ten, ly == "", ly)
for ten, sql, ky in CHAN:
    try:
        ly = L.kiem_khop_ky(sql, ky[0], ky[1])
    except Exception as e:  # noqa: BLE001 — khong bao gio nem
        ly = None
        check("(a) chan %s -> khong nem" % ten, False, "%s %s" % (type(e).__name__, e))
    check("(a) chan %s -> tu choi" % ten, isinstance(ly, str) and ly != "", ly)

# Ly do tu choi ghi ky da hieu de LLM sua dung mot lan
ly = L.kiem_khop_ky(F + "date >= '2026-09-02' AND date <= '2026-09-30'", "2026-09-01", "2026-09-30")
check("(a) ly do ghi ky da hieu + mau loc", "2026-09-01" in ly and "date >= '2026-09-01'" in ly
      and "month IN ('2026-09')" in ly, ly)
# Bang truyen tu kq.bang (khong core.) cung phai nhan ra fact
check("(a) bang truyen vao", L.kiem_khop_ky(F + "date <= '2026-09-30'", *T9, ["facts_daily_output"]) != "")

# Chuoi dai: 50k ky tu va cau ~4k sat tran -> < 1 s
for ten, sql in (("50k khoang trang", F + "date >= '2026-09-01' AND date <= '2026-09-30'" + " " * 50000),
                 ("50k IN", F + "line_code IN (" + ", ".join("'L%05d'" % i for i in range(5000)) + ")"),
                 ("50k ngoac", F + "(" * 25000 + "date >= '2026-09-01'" + ")" * 25000),
                 ("~3.9k IN sat tran", F + "date >= '2026-09-01' AND date <= '2026-09-30' AND line_code IN ("
                  + ", ".join("'L%03d'" % i for i in range(480)) + ")"),
                 # B64-3 v3: moi cot ky di nguoc tim menh de -> O(n^2); ~600 cot date o SELECT sat tran
                 ("~3.9k cot date o SELECT", "SELECT " + ", ".join(["date"] * 600) + " FROM core.facts_daily_output "
                  "WHERE date >= '2026-09-01' AND date <= '2026-09-30'"),
                 # B64-3 v4: moi SELECT quet tang cua no -> O(so SELECT x n); ~250 truy van con o SELECT sat tran
                 ("~3.9k truy van con o SELECT", "SELECT " + ", ".join(["(SELECT 1)"] * 250)
                  + " FROM core.facts_daily_output WHERE date >= '2026-09-01' AND date <= '2026-09-30'")):
    t0 = time.perf_counter()
    ly = L.kiem_khop_ky(sql, *T9)
    dt = time.perf_counter() - t0
    check("(a) %s < 1 s (%.3f s)" % (ten, dt), dt < 1.0)
    if len(sql) > 4000:
        check("(a) %s -> tu choi" % ten, ly != "", ly)
    else:
        check("(a) %s -> qua" % ten, ly == "", ly)

# ---------------------------------------------------------------- B64-3 v5: danh sach trang theo lop
# Mong doi tinh tay: CHAN = cau co the cat ngay / dong ma khong qua WHERE cua lan doc bang, hoac dung thu ngoai danh
# sach trang cua lop; QUA = loc chi o lan doc bang, lop tren chi gop / JOIN CTE da gop theo khoa nhom.
_D9 = "date >= '2026-09-01' AND date <= '2026-09-30'"
_P9 = "plan_date >= '2026-09-01' AND plan_date <= '2026-09-30'"
_FO = "core.facts_daily_output"
_A = "WITH a AS (SELECT line_code, SUM(qty) AS q FROM " + _FO + " WHERE " + _D9 + " GROUP BY line_code) "
_AB = ("WITH a AS (SELECT line_code, SUM(qty) AS q FROM " + _FO + " WHERE " + _D9 + " GROUP BY line_code), "
       "b AS (SELECT line_code, SUM(qty) AS q2 FROM core.fact_defect WHERE " + _D9 + " GROUP BY line_code) ")
_R = "WITH a AS (SELECT date AS d, line_code, qty FROM " + _FO + " WHERE " + _D9 + ") "  # CTE chua gop
_VD = L._VI_DU_TY_LE % ("2026-09-01", "2026-09-30", "2026-09-01", "2026-09-30")
V5_QUA = [
    ("vi du prompt: ty le san luong / ke hoach theo line (JOIN 2 CTE da gop)", _VD),
    ("ty le loi / san luong JOIN ON line_code", _AB + "SELECT a.line_code, b.q2 / NULLIF(a.q, 0) AS tl FROM a JOIN b "
     "ON a.line_code = b.line_code"),
    ("ty le loi / san luong JOIN USING (line_code)", _AB + "SELECT line_code, ROUND(q2 * 100.0 / q, 2) AS tl FROM a "
     "JOIN b USING (line_code)"),
    ("LEFT JOIN 2 CTE GROUP BY 1 (vi tri)", "WITH a AS (SELECT line_code, SUM(qty) AS q FROM " + _FO + " WHERE " + _D9
     + " GROUP BY 1), b AS (SELECT line_code AS lc, SUM(qty) AS q2 FROM core.fact_defect WHERE " + _D9 + " GROUP BY 1) "
     "SELECT a.line_code, COALESCE(b.q2, 0) AS q2 FROM a LEFT JOIN b ON a.line_code = b.lc"),
    ("JOIN 2 truy van con da gop", "SELECT x.line_code, x.q, y.q2 FROM (SELECT line_code, SUM(qty) AS q FROM " + _FO
     + " WHERE " + _D9 + " GROUP BY line_code) x JOIN (SELECT line_code, SUM(qty) AS q2 FROM core.fact_defect WHERE "
     + _D9 + " GROUP BY line_code) y ON x.line_code = y.line_code"),
    ("lop tren gop + ORDER BY, ngoai cung window + LIMIT", _R + "SELECT line_code, SUM(qty) AS t, RANK() OVER (ORDER BY "
     "SUM(qty) DESC) AS r FROM a GROUP BY line_code ORDER BY r LIMIT 5"),
    ("DISTINCT ON o ngoai cung doc CTE", _R + "SELECT DISTINCT ON (line_code) line_code, d, qty FROM a ORDER BY "
     "line_code, d DESC"),
    ("CTE UNION ALL hai lan doc fact roi gop", "WITH a AS (SELECT line_code, qty FROM " + _FO + " WHERE " + _D9
     + " UNION ALL SELECT line_code, qty FROM core.fact_defect WHERE " + _D9 + ") SELECT SUM(qty) AS t FROM a"),
    ("FILTER + CASE o lan doc bang trong CTE", "WITH a AS (SELECT line_code, SUM(qty) FILTER (WHERE qty > 0) AS q, "
     "SUM(CASE WHEN line_code = 'A' THEN qty ELSE 0 END) AS qa FROM " + _FO + " WHERE " + _D9 + " GROUP BY line_code) "
     "SELECT SUM(q) AS t, SUM(qa) AS ta FROM a"),
    ("khong FROM: chia hai truy van con vo huong", "SELECT (SELECT SUM(qty) FROM " + _FO + " WHERE " + _D9
     + ") / NULLIF((SELECT SUM(qty) FROM core.fact_defect WHERE " + _D9 + "), 0) AS tl"),
    ("tu khoa CASE / WHERE / JOIN trong chuoi o lop tren", _A + "SELECT 'CASE WHEN x > 1 WHERE a, b JOIN' AS ghi_chu, "
     "SUM(q) AS s FROM a"),
    ("CTE doc CTE, ca hai chi gop",_R + ", b AS (SELECT line_code, SUM(qty) AS q FROM a GROUP BY line_code) "
     "SELECT AVG(q) AS tb FROM b"),
]
V5_CHAN = [
    # 4 ca LOT tester vong 4
    ("FILTER (WHERE q > 5) o lop tren", _R + "SELECT SUM(qty) FILTER (WHERE qty > 5) FROM a"),
    ("SUM(CASE ..) o lop tren", _R + "SELECT SUM(CASE WHEN qty > 5 THEN qty END) FROM a"),
    ("DISTINCT ON trong CTE (lan doc fact)", "WITH a AS (SELECT DISTINCT ON (line_code) line_code, qty FROM " + _FO
     + " WHERE " + _D9 + " ORDER BY line_code, date DESC) SELECT SUM(qty) FROM a"),
    ("NATURAL JOIN hai CTE da gop", _AB + "SELECT SUM(q) FROM a NATURAL JOIN b"),
    # loc tro hinh bang so sanh / ham ngoai danh sach
    ("so sanh trong bieu thuc lop tren (qty > 5)::int", _R + "SELECT SUM(qty * (qty > 5)::int) FROM a"),
    ("ham ngoai danh sach o lop tren (sign)", _R + "SELECT SUM(qty * sign(qty - 5)) FROM a"),
    ("window trong CTE", "WITH a AS (SELECT qty, ROW_NUMBER() OVER (ORDER BY date) AS rn FROM " + _FO + " WHERE " + _D9
     + ") SELECT SUM(qty) FROM a"),
    ("WHERE lop tren cot khong ky", _R + "SELECT SUM(qty) FROM a WHERE qty > 0"),
    ("HAVING lop tren", _A + "SELECT line_code, SUM(q) FROM a GROUP BY line_code HAVING SUM(q) > 0"),
    ("JOIN dau phay 2 CTE", _AB + "SELECT a.q, b.q2 FROM a, b"),
    ("CROSS JOIN 2 CTE", _AB + "SELECT a.q, b.q2 FROM a CROSS JOIN b"),
    ("JOIN phia chua gop", _R + ", b AS (SELECT line_code, SUM(qty) AS q2 FROM core.fact_defect WHERE " + _D9
     + " GROUP BY line_code) SELECT SUM(a.qty) FROM a JOIN b ON a.line_code = b.line_code"),
    ("JOIN khoa thieu cot nhom (nhan dong)", "WITH a AS (SELECT line_code, model_code, SUM(qty) AS q FROM " + _FO
     + " WHERE " + _D9 + " GROUP BY line_code, model_code), b AS (SELECT line_code, SUM(qty) AS q2 FROM core.fact_defect "
     "WHERE " + _D9 + " GROUP BY line_code) SELECT SUM(b.q2) FROM a JOIN b ON a.line_code = b.line_code"),
    ("ON them dieu kien loc", _AB + "SELECT SUM(a.q) FROM a JOIN b ON a.line_code = b.line_code AND b.q2 > 0"),
    ("ON cot khong bi danh", _AB + "SELECT SUM(a.q) FROM a JOIN b ON line_code = line_code"),
    ("JOIN khong ON", _AB + "SELECT SUM(a.q) FROM a JOIN b"),
    ("fact JOIN CTE (tron nguon)", _A + "SELECT SUM(f.qty) FROM " + _FO + " f JOIN a ON a.line_code = f.line_code "
     "WHERE f." + _D9.replace(" AND ", " AND f.")),
    ("VALUES lam nguon", _A + "SELECT SUM(q) FROM a JOIN (VALUES ('A')) v(lc) ON a.line_code = v.lc"),
    ("LATERAL", _A + "SELECT SUM(x.q) FROM a, LATERAL (SELECT q FROM a) x"),
    ("UNION giua hai lop doc CTE", _A + "SELECT SUM(q) FROM a UNION ALL SELECT MAX(q) FROM a"),
    ("EXCEPT hai lan doc fact", "SELECT date FROM " + _FO + " WHERE " + _D9 + " EXCEPT SELECT date FROM " + _FO
     + " WHERE " + _D9 + " AND qty = 0"),
    ("INTERSECT hai lan doc fact", "SELECT date FROM " + _FO + " WHERE " + _D9 + " INTERSECT SELECT date FROM " + _FO
     + " WHERE " + _D9 + " AND qty > 0"),
    ("WITH RECURSIVE", "WITH RECURSIVE a AS (SELECT SUM(qty) AS q FROM " + _FO + " WHERE " + _D9 + ") SELECT q FROM a"),
    ("LIMIT trong truy van con lop tren", "SELECT SUM(q) FROM (SELECT q FROM (SELECT line_code, SUM(qty) AS q FROM "
     + _FO + " WHERE " + _D9 + " GROUP BY line_code) x ORDER BY q DESC LIMIT 3) y"),
    ("DISTINCT ON lop tren khong ngoai cung", _R + ", b AS (SELECT DISTINCT ON (line_code) line_code, qty FROM a "
     "ORDER BY line_code, d DESC) SELECT SUM(qty) FROM b"),
    ("OVER lop tren khong ngoai cung", _R + ", b AS (SELECT qty, ROW_NUMBER() OVER (ORDER BY d) AS rn FROM a) "
     "SELECT SUM(qty) FROM b"),
    ("IN truy van con o lop tren", _R + "SELECT SUM(qty) FROM a WHERE line_code IN (SELECT line_code FROM a)"),
    ("viet thuong + chu thich: case", _R + "select sum(/* x */ case -- y\n when qty > 5 then qty end) from a"),
]
for ten, sq in V5_QUA:
    ly = L.kiem_khop_ky(sq, *T9)
    check("(a) v5 QUA %s" % ten, ly == "", ly)
for ten, sq in V5_CHAN:
    try:
        ly = L.kiem_khop_ky(sq, *T9)
    except Exception as e:  # noqa: BLE001
        ly = "NEM %r" % e
        check("(a) v5 CHAN %s -> khong nem" % ten, False, ly)
    check("(a) v5 CHAN %s" % ten, isinstance(ly, str) and ly != "", "LOT: " + sq[:120])
# Vi du prompt va JOIN CTE da gop qua ca cong luat bang (kiem_cau_llm) + kiem_ky; JOIN chua gop / sai khoa van bi cam
kq, ly = L.kiem_cau_llm(_VD)
check("(a) v5 vi du prompt qua kiem_cau_llm", kq is not None, ly)
check("(a) v5 vi du prompt qua kiem_ky", kq is not None and L.kiem_ky(_VD, "2026-09", list(kq.bang)) == "")
for ten, sq in V5_CHAN:
    if "JOIN" in ten and ("phay" in ten or "chua gop" in ten or "nhan dong" in ten or "CROSS" in ten):
        check("(a) v5 kiem_cau_llm van cam JOIN fact: %s" % ten, L.kiem_cau_llm(sq)[0] is None)
check("(a) v5 kiem_cau_llm cam JOIN fact + dim", L.kiem_cau_llm(
    "SELECT SUM(a.qty) AS t FROM " + _FO + " a JOIN core.dim_org d ON a.line_code = d.line_code WHERE a." + _D9)[0] is None)
m = L._build_messages("q", "FAC01", None, "2026-10-12", "2026-09", "2026-09-01", "2026-09-30")[1]["content"]
check("(a) v5 prompt co vi du ty le theo line dung ky", _VD in m and "LIMIT, OFFSET, OVER, DISTINCT ON" in m, m[-400:])
m = L._build_messages("100% san luong %s?", "FAC01", None, "2026-10-12", "2026-09", "2026-09-01", "2026-09-30")
check("(a) v5 prompt cau hoi co dau %% khong vo", "100% san luong %s?" in m[1]["content"])
# B64-3 v6: khoa JOIN quy ve bieu thuc goc (bi danh / GROUP BY so thu tu) va phai BANG DUNG tap cot GROUP BY moi ben;
# cot ky lam khoa giua hai CTE gop theo chinh no -> qua; ten GROUP BY trung cot dau vao uu tien cot (luat Postgres)
_FD = "core.fact_defect"


def _cte(ten, chon, nhom, bang=_FO, loc=_D9):
    return "%s AS (SELECT %s FROM %s WHERE %s GROUP BY %s)" % (ten, chon, bang, loc, nhom)


_P9 = "plan_date >= '2026-09-01' AND plan_date <= '2026-09-30'"
V6_QUA = [
    ("bi danh d, GROUP BY d", "WITH " + _cte("a", "date AS d, SUM(qty) q", "d") + ", " + _cte("b", "date AS d, SUM(qty) q2", "d", _FD)
     + " SELECT a.d, a.q, b.q2 FROM a JOIN b ON a.d = b.d"),
    ("GROUP BY 1", "WITH " + _cte("a", "date AS d, SUM(qty) q", "1") + ", " + _cte("b", "date d, SUM(qty) q2", "1", _FD)
     + " SELECT a.d FROM a JOIN b ON a.d = b.d"),
    ("USING (l) bi danh line", "WITH " + _cte("a", "line_code AS l, SUM(qty) q", "line_code") + ", "
     + _cte("b", "line_code AS l, SUM(qty) q2", "l", _FD) + " SELECT l, q, q2 FROM a JOIN b USING (l)"),
    ("khoa dao thu tu date + line", "WITH " + _cte("a", "date AS d, line_code, SUM(qty) q", "date, line_code") + ", "
     + _cte("b", "line_code, date AS d, SUM(qty) q2", "2, 1", _FD)
     + " SELECT a.d FROM a JOIN b ON a.line_code = b.line_code AND a.d = b.d"),
    ("ngay san luong JOIN plan_date ke hoach", "WITH " + _cte("a", "date AS d, SUM(qty) q", "date") + ", "
     + _cte("b", "plan_date AS d, SUM(plan_qty) k", "plan_date", "core.facts_daily_po", _P9)
     + " SELECT a.d, a.q, b.k FROM a JOIN b ON a.d = b.d"),
    ("ba CTE JOIN ON date", "WITH " + _cte("a", "date, SUM(qty) q", "date") + ", " + _cte("b", "date, SUM(qty) q2", "date", _FD)
     + ", " + _cte("c", "date, COUNT(*) n", "date", _FD) + " SELECT a.date FROM a JOIN b ON a.date = b.date JOIN c ON a.date = c.date"),
    ("HOA + chu thich", "WITH " + _cte("a", "DATE AS D, SUM(qty) q", "DATE") + ", " + _cte("b", "date AS d, SUM(qty) q2", "date", _FD)
     + " SELECT A.D FROM a JOIN b ON /* k */ A.D = B.D"),
]
V6_CHAN = [
    ("1 AS date GROUP BY date (nhom theo cot date that)", "WITH " + _cte("a", "1 AS date, SUM(qty) q", "date") + ", "
     + _cte("b", "1 AS date, SUM(qty) q2", "date", _FD) + " SELECT SUM(a.q) FROM a JOIN b ON a.date = b.date"),
    ("line_code AS date GROUP BY date, line_code", "WITH " + _cte("a", "line_code AS date, line_code, SUM(qty) q", "date, line_code")
     + ", " + _cte("b", "line_code AS date, line_code, SUM(qty) q2", "date, line_code", _FD)
     + " SELECT SUM(a.q) FROM a JOIN b ON a.date = b.date AND a.line_code = b.line_code"),
    ("MAX(line_code) AS date GROUP BY date", "WITH " + _cte("a", "MAX(line_code) AS date, SUM(qty) q", "date") + ", "
     + _cte("b", "MAX(line_code) AS date, SUM(qty) q2", "date", _FD) + " SELECT SUM(a.q) FROM a JOIN b USING (date)"),
    ("khoa thua cot gop a.q = b.q2", "WITH " + _cte("a", "date AS d, SUM(qty) q", "date") + ", " + _cte("b", "date AS d, SUM(qty) q2", "date", _FD)
     + " SELECT a.d FROM a JOIN b ON a.d = b.d AND a.q = b.q2"),
    ("ON date, b nhom date + line (nhan dong)", "WITH " + _cte("a", "date, SUM(qty) q", "date") + ", "
     + _cte("b", "date, line_code, SUM(qty) q2", "date, line_code", _FD) + " SELECT SUM(a.q) FROM a JOIN b ON a.date = b.date"),
    ("ON a.date < b.date", "WITH " + _cte("a", "date, SUM(qty) q", "date") + ", " + _cte("b", "date, SUM(qty) q2", "date", _FD)
     + " SELECT SUM(a.q) FROM a JOIN b ON a.date < b.date"),
    ("ON a.date = b.date + 0", "WITH " + _cte("a", "date, SUM(qty) q", "date") + ", " + _cte("b", "date, SUM(qty) q2", "date", _FD)
     + " SELECT SUM(a.q) FROM a JOIN b ON a.date = b.date + 0"),
    ("ON them moc ngay", "WITH " + _cte("a", "date, SUM(qty) q", "date") + ", " + _cte("b", "date, SUM(qty) q2", "date", _FD)
     + " SELECT SUM(a.q) FROM a JOIN b ON a.date = b.date AND a.date >= '2026-09-05'"),
    ("ON a.date = b.date khi a khong nhom theo date", "WITH " + _cte("a", "line_code, MIN(date) AS date, SUM(qty) q", "line_code")
     + ", " + _cte("b", "date, SUM(qty) q2", "date", _FD) + " SELECT SUM(a.q) FROM a JOIN b ON a.date = b.date"),
    ("bi danh trung ten d", "WITH " + _cte("a", "date AS d, line_code AS d, SUM(qty) q", "date, line_code") + ", "
     + _cte("b", "date AS d, SUM(qty) q2", "date", _FD) + " SELECT SUM(a.q) FROM a JOIN b ON a.d = b.d"),
    ("nguon * khong biet cot vao + bi danh che cot", "WITH x AS (SELECT * FROM " + _FO + " WHERE " + _D9 + "), "
     "a AS (SELECT 1 AS date, SUM(qty) q FROM x GROUP BY date), " + _cte("b", "date, SUM(qty) q2", "date", _FD)
     + " SELECT SUM(a.q) FROM a JOIN b ON a.date = b.date"),
    ("ON tren cot ky dung cot khong khoa (a.date = b.d2)", "WITH " + _cte("a", "date, SUM(qty) q", "date") + ", "
     + _cte("b", "date AS d2, MAX(date) AS date, SUM(qty) q2", "d2", _FD) + " SELECT SUM(a.q) FROM a JOIN b ON a.date = b.date"),
]
for ten, sq in V6_QUA:
    ly = L.kiem_khop_ky(sq, *T9)
    check("(a) v6 QUA %s" % ten, ly == "", ly)
for ten, sq in V6_CHAN:
    try:
        ly = L.kiem_khop_ky(sq, *T9)
    except Exception as e:  # noqa: BLE001
        ly = "NEM %r" % e
        check("(a) v6 CHAN %s -> khong nem" % ten, False, ly)
    check("(a) v6 CHAN %s" % ten, isinstance(ly, str) and ly != "", "LOT: " + sq[:160])
# Hieu nang danh sach trang: cau 4-10k ky tu (goi thang _danh_sach_trang vi kiem_khop_ky cat o 4000)
for ten, sq in (
        ("40 CTE JOIN chuoi", "WITH " + ", ".join("c%d AS (SELECT line_code, SUM(qty) AS q%d FROM %s WHERE %s GROUP BY "
                                                    "line_code)" % (i, i, _FO, _D9) for i in range(40))
         + " SELECT c0.line_code FROM c0 " + " ".join("JOIN c%d ON c0.line_code = c%d.line_code" % (i, i)
                                                      for i in range(1, 40))),
        ("ON 400 ve AND", _AB + "SELECT SUM(a.q) FROM a JOIN b ON " + " AND ".join(["a.line_code = b.line_code"] * 400)),
        ("GROUP BY 300 bieu thuc + JOIN", "WITH a AS (SELECT " + ", ".join("qty + %d AS x%d" % (i, i) for i in range(300))
         + " FROM " + _FO + " WHERE " + _D9 + " GROUP BY " + ", ".join("qty + %d" % i for i in range(300))
         + ") SELECT 1 FROM a x JOIN a y ON x.x0 = y.x0"),
        ("1500 ham long", _R + "SELECT " + "round(" * 1500 + "qty" + ")" * 1500 + " FROM a"),
        ("UNION 150 nhanh", " UNION ALL ".join(["SELECT SUM(qty) FROM " + _FO + " WHERE " + _D9] * 150)),
        ("400 truy van con long", "SELECT SUM(x) FROM " + "(SELECT x FROM " * 400 + "(SELECT qty x FROM " + _FO
         + " WHERE " + _D9 + ") z" + ") z" * 400)):
    toks = L.guard._tach(sq)
    sau, _, _ = L._ngoac(toks)
    t0 = time.perf_counter()
    try:
        L._danh_sach_trang(toks, sau)
        loi = ""
    except Exception as e:  # noqa: BLE001
        loi = repr(e)
    dt = time.perf_counter() - t0
    check("(a) v5 hieu nang %s (%d ky tu) < 1 s (%.3f s)" % (ten, len(sq), dt), dt < 1.0, dt)
    check("(a) v5 hieu nang %s khong nem" % ten, not loi, loi)


# ============================================================================ (b) sinh_va_chay
class LLM:
    def __init__(self, sqls):
        self.sqls, self.payloads = list(sqls), []

    async def __call__(self, payload, timeout):
        self.payloads.append(payload)
        if not self.sqls:
            raise AssertionError("LLM gia bi goi qua so luot")
        return {"choices": [{"message": {"content": json.dumps({"sql": self.sqls.pop(0), "giai_thich": "mo ta"})}}]}


KHO = []
CACHE = {}


async def _kho(sql, factory):
    KHO.append(sql)
    return {"ok": True, "cot": ["t"], "dong": [[777]], "so_dong": 1, "bang": ["core.x"], "co_the_bi_cat": False}


async def _cg(key):
    CACHE.setdefault("_get", []).append(key)
    return CACHE.get(key)


async def _cs(key, val):
    CACHE[key] = val


REAL_B = (groq_keys.chat_async, groq_keys.has_keys, tra_kho.chay, L._cache_get, L._cache_set)


def sinh(sqls, ky=T9, han="2099-12", cau="San luong thang 9/2026?", giu_cache=False):
    llm = LLM(sqls)
    KHO.clear()
    if not giu_cache:
        CACHE.clear()
    groq_keys.chat_async, groq_keys.has_keys, tra_kho.chay = llm, (lambda: True), _kho
    L._cache_get, L._cache_set = _cg, _cs
    try:
        r = _chay_dich_vu(L.sinh_va_chay(cau, "FAC01", han, ky[0], ky[1]))
    except Exception as e:  # noqa: BLE001
        r = {"ok": False, "ly_do": "NEM %s %s" % (type(e).__name__, e)}
    finally:
        groq_keys.chat_async, groq_keys.has_keys, tra_kho.chay, L._cache_get, L._cache_set = REAL_B
    return r, llm


OK9 = F + "date >= '2026-09-01' AND date <= '2026-09-30'"
STB = "SELECT scope, unit, SUM(closing_qty) AS ton FROM core.fact_stock_month WHERE "
LECH9 = F + "date >= '2026-09-01' AND date <= '2026-09-29'"

sig = inspect.signature(L.sinh_va_chay)
check("(b) tu_ngay / den_ngay bat buoc", all(sig.parameters[p].default is inspect.Parameter.empty
                                            for p in ("tu_ngay", "den_ngay")))
try:
    _chay_dich_vu(L.sinh_va_chay("q", "FAC01", "2026-09"))
    loi = ""
except TypeError as e:
    loi = str(e)
check("(b) thieu ky -> TypeError", "tu_ngay" in loi, loi)

r, llm = sinh([OK9])
check("(b) dung ky -> ok, 1 LLM, 1 kho", r.get("ok") and len(llm.payloads) == 1 and KHO == [OK9], r)
u = llm.payloads[0]["messages"][1]["content"]
check("(b) prompt co ky + mau loc, khong 'Hôm nay'",
      "Kỳ đã tính" in u and "date >= '2026-09-01' AND date <= '2026-09-30'" in u and "month IN ('2026-09')" in u
      and "Hôm nay" not in u, u[-300:])
r, llm = sinh([OK9], ky=HAI)
u = llm.payloads[0]["messages"][1]["content"]
check("(b) prompt ky 2 thang: IN du thang", "month IN ('2026-08', '2026-09')" in u, u[-200:])

r, llm = sinh([LECH9, OK9])
check("(b) lech lan 1 -> sua 1 lan -> ok (%s)" % r.get("ly_do"), r.get("ok") and r.get("lan_sua") == 1
      and len(llm.payloads) == 2 and KHO == [OK9])
sua = llm.payloads[1]["messages"][-1]["content"] if len(llm.payloads) == 2 else ""
check("(b) luot sua ghi ky da hieu", "2026-09-01" in sua and "2026-09-30" in sua, sua)

r, llm = sinh([LECH9, F + "date >= '2025-09-01' AND date <= '2025-09-30'"])
check("(b) lech 2 lan -> ky_lech, 0 kho", not r.get("ok") and r.get("ky_lech") is True and not KHO
      and len(llm.payloads) == 2 and not r.get("vuot_ky"), r)

r, llm = sinh([F + "date >= '2026-09-01' AND date <= '2026-10-31'"], han="2026-09")
check("(b) vuot thang dong -> vuot_ky truoc ky_lech, 1 LLM, 0 kho", r.get("vuot_ky") is True and not r.get("ky_lech")
      and len(llm.payloads) == 1 and not KHO, r)

for ky in ((None, "2026-09-30"), ("", ""), ("2026-09-30", "2026-09-01"), ("2026-02-30", "2026-03-01"),
           (datetime(2026, 9, 1, 3), "2026-09-30"), ("2026-09-01T00:00", "2026-09-30"), (20260901, 20260930),
           (" 2026-09-01", "2026-09-30"), ("2026-09-01\xa0", "2026-09-30"), ("2026-09-01\u200b", "2026-09-30")):
    r, llm = sinh([OK9], ky=ky)
    check("(b) ky hong %r -> ky_lech, 0 LLM, 0 kho" % (ky,), not r.get("ok") and r.get("ky_lech") is True
          and r.get("so_lan_goi_llm") == 0 and not llm.payloads and not KHO, r)

r, llm = sinh([F + "date >= '9999-12-01' AND date <= '9999-12-31'"], ky=("9999-12-01", "9999-12-31"))
check("(b) ky thang 12/9999 -> khong nem", r.get("ok") is True and "NEM" not in str(r.get("ly_do")), r)
r, llm = sinh([STB + "month = '9999-12' GROUP BY scope, unit"], ky=("9999-12-05", "9999-12-31"))
check("(b) bang thang 12/9999 ky le -> khong nem, theo_thang", r.get("ok") is True and r.get("theo_thang") is True, r)

# Khoa cache theo ky
k = [L._khoa_cache("c", "FAC01", "2026-10-12", a, b) for a, b in (T9, LE, ("2026-08-01", "2026-08-31"))]
check("(b) khoa cache khac theo ky", len(set(k)) == 3)
r, llm = sinh([OK9])
r2, llm2 = sinh([], giu_cache=True)
check("(b) cache cung ky -> tu_cache, 0 LLM", r2.get("ok") and r2.get("tu_cache") and not llm2.payloads
      and KHO == [OK9], r2)
r3, llm3 = sinh([F + "date >= '2026-08-01' AND date <= '2026-08-31'"], ky=("2026-08-01", "2026-08-31"),
                giu_cache=True)
check("(b) cache ky khac -> khoa khac, LLM viet moi", r3.get("ok") and not r3.get("tu_cache")
      and len(llm3.payloads) == 1 and KHO == [F + "date >= '2026-08-01' AND date <= '2026-08-31'"], r3)
# Cache hong / cu: SQL nho mot ky khac nam duoi khoa ky nay -> khong chay, LLM viet lai
CACHE.clear()
CACHE[L._khoa_cache("San luong thang 9/2026?", "FAC01", datetime.now(L._VN).date().isoformat(), *T9)] = {
    "sql": F + "date >= '2026-08-01' AND date <= '2026-08-31'", "giai_thich": ""}
r4, llm4 = sinh([OK9], giu_cache=True)
check("(b) cache SQL ky khac -> khong chay SQL cu, chay SQL moi", r4.get("ok") and not r4.get("tu_cache")
      and len(llm4.payloads) == 1 and KHO == [OK9], (r4, KHO))

# Bang thang
# Luat bang thang (kiem_cau_llm): nhieu thang thi GROUP BY month va chon month
STM = ("SELECT month, scope, unit, SUM(closing_qty) AS ton FROM core.fact_stock_month WHERE month IN ('2026-08', "
       "'2026-09') GROUP BY month, scope, unit")
r, _ = sinh([STM], ky=HAI)
check("(b) bang thang ky le -> ok + theo_thang", r.get("ok") and r.get("theo_thang") is True, r)
r, _ = sinh([STB + "month = '2026-09' GROUP BY scope, unit"], ky=T9)
check("(b) bang thang tron thang -> khong theo_thang", r.get("ok") and "theo_thang" not in r, r)
r, _ = sinh([OK9], ky=T9)
check("(b) bang ngay -> khong theo_thang", r.get("ok") and "theo_thang" not in r, r)

# ============================================================================ (c) tra_kho_service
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


def sv(frm, to, kq):
    GOI.clear()

    async def fake(c, f, **kw):
        GOI.append(kw)
        return dict(kq)
    L.sinh_va_chay = fake
    f = {"factoryCode": "TMS"}
    if frm is not None:
        f["from"] = frm
    if to is not None:
        f["to"] = to
    data_notes.begin()
    try:
        rows = _chay_dich_vu(tks.chay({"adapter": "tra_kho", "raw_query": "x", "filters": f,
                                     "auth": {"mes_token": "tokOK"}}))
        return "rows", rows, data_notes.snapshot().get("notes") or []
    except ThieuNhaMay:
        return "hoi_nha_may", None, []
    except tks.TraKhoVeDuongCu as e:
        return "cu:" + e.ly_do, e, []
    except tks.TraKhoTraLoi as e:
        return "tc:" + str(e.ly_do or ""), e, []
    except Exception as e:  # noqa: BLE001
        return "nem:" + type(e).__name__, e, []


OK_KQ = {"ok": True, "cot": ["t"], "dong": [[5]], "so_dong": 1, "bang": ["core.facts_daily_output"],
         "co_the_bi_cat": False, "giai_thich": ""}
REAL_SINH = L.sinh_va_chay
try:
    k, v, _ = sv("2026-09-05", "2026-09-20", OK_KQ)
    check("(c) service truyen d0 / d1 (%s)" % GOI, k == "rows" and GOI and GOI[0].get("tu_ngay") == date(2026, 9, 5)
          and GOI[0].get("den_ngay") == date(2026, 9, 20) and GOI[0].get("han_thang") == "2026-09")
    k, v, _ = sv("2026-09-05", "2026-09-20", {"ok": False, "ly_do": "lech", "ky_lech": True})
    check("(c) ky_lech -> hoi lai ky (%s)" % k, k == "tc:ky_lech")
    check("(c) ky_lech: ghi ky da hieu", k == "tc:ky_lech" and "05/09/2026" in v.vi and "20/09/2026" in v.vi
          and "05/09/2026" in v.en, getattr(v, "vi", v))
    k, v, notes = sv("2026-08-05", "2026-09-20", dict(OK_KQ, bang=["core.fact_stock_month"], theo_thang=True))
    check("(c) theo_thang -> ghi chu so theo thang", k == "rows" and any("theo tháng" in json.dumps(n, ensure_ascii=False)
                                                                        for n in notes), notes)
    k, v, notes = sv("2026-09-01", "2026-09-30", OK_KQ)
    check("(c) khong theo_thang -> khong ghi chu thang", k == "rows" and not any(
        "theo tháng" in json.dumps(n, ensure_ascii=False) for n in notes), notes)
    for ten, a, b in (("thieu ca hai", None, None), ("thieu den", "2026-09-01", None), ("dao", "2026-09-30", "2026-09-01")):
        k, v, _ = sv(a, b, OK_KQ)
        check("(c) cau khong ky %s -> thieu_ky, 0 sinh (%s)" % (ten, k), k == "tc:thieu_ky" and not GOI)
finally:
    L.sinh_va_chay = REAL_SINH

print("%d ca" % n_ca)
print("%s — %d loi" % ("DAT" if not bad else "HONG", bad))
sys.exit(1 if bad else 0)
