# -*- coding: utf-8 -*-
"""B09d1 — nen thang lich da dong + loi thanh pham MANUAL theo thang lich doc tu core.facts_daily_defect.

Luat chu SP 01/10: thang lich M da dong <=> gio VN >= ngay 1 thang M+1 VA ngay ban sao kho >= ngay 1 thang M+1.
Khoang [from, to] doc kho khi MOI thang trong khoang da dong; vat sang thang mo -> ca khoang di API.

Chay `ApiDataAdapter.execute` / Planner THAT; chi thay mes_gateway.request (kiem token + duong API),
dw_reader._run (kho gia: tra comment ban sao / dong loi) va _enrich_defect_with_line_info (dem so lan goi):
  (a) month_closed: ranh gioi 30/09 23:59, 01/10 00:00 + ban sao 30/09, 02/10 + ban sao 01/10, thieu comment
  (b) SQL_DEFECT_RANGE: hang so trong ALL_SQL, chi core.*, tham so $, MANUAL + product, NaN/Infinity -> DwUnavailable
  (c) thang dong + token + TMS: 0 luot MES du lieu, 1 luot kiem token, khong enrich, ma goc FAC01, ghi chu nguon
  (d) planner gop dung tong theo line x trieu chung / theo trieu chung tu dong kho gia
  (e) danh sach trang: template provides defect_percent KHONG lot vao; field ban ghi khop dimension_fields
  (f) duong ve API: khong token / FAC01 test / thang mo / ban sao chua qua cuoi thang / vat thang / DwUnavailable /
      token bi tu choi / kho 0 dong / tham so pham vi / tat DW / template ngoai danh sach
  (g) _dw_checked(period=...) — mot loi goi _read_dw(code, month, read, period) (B09d1a)
Chay:  python tests/test_dw_month_b09d1.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw.
"""
import contextlib
import asyncio
import io
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import yaml  # noqa: E402

from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
from app.planner.query_builder import QueryBuilder  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


ENV_KEYS = ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READER_PASSWORD", "DW_READ_TIMEOUT_S", "MES_FACTORY_BASE_URLS",
            "MES_FACTORY_DEFAULT_PARAMS", "EXTERNAL_API_BASE_URL", "EXTERNAL_API_PREFIX", "EXTERNAL_API_TOKEN",
            "MES_API_TOKEN")
SAVED = {k: os.environ.get(k) for k in ENV_KEYS}
TOKEN = "tokB09d1-Nguoi-Hoi-51ab"
VN = timezone(timedelta(hours=7))
PROD_TMS = "http://172.17.0.1:19083"
TEST_FAC = "http://113.test:9082"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "DJVN": "http://172.17.0.1:19084", "FAC01": TEST_FAC}
DEFECT_PATH = "/process-defect/search-v2"


class Mes:
    def __init__(self):
        self.reset()

    def reset(self, check_code=200):
        self.check_code = check_code
        self.checks = []
        self.fetches = []

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        if url.endswith(ss.TOKEN_CHECK_PATH) and (params or {}).get("size") == 1:
            self.checks.append((url, dict(params or {})))
            body = json.dumps({"data": [{"material": {"code": "M1"}, "currentQty": 1}]}
                              if self.check_code == 200 else {"statusCode": "x"})
            return mes_gateway.CachedResponse(self.check_code, body)
        self.fetches.append((url, dict(params or {})))
        # Danh sach tran (khong boc "data"): chi nhanh nay cua adapter goi _enrich_defect_with_line_info
        return mes_gateway.CachedResponse(200, json.dumps([
            {"processDefect": {"defectDate": "2026-08-03", "defectQty": 99,
                               "defectSymptomDetail": {"code": "API", "name": "tu api"},
                               "workStation": {"process": {"line": {"code": "APIL"}}}}}]))


class Kho:
    """dw_reader._run gia: ghi cau SQL + tham so; tra comment ban sao / dong loi theo cau."""

    def __init__(self):
        self.reset()

    def reset(self, snap="raw_tms_20260902", rows=None, fail=False):
        self.snap = snap
        self.rows = DW_ROWS if rows is None else rows
        self.fail = fail
        self.calls = []

    async def run(self, *queries):
        out = []
        for sql, args in queries:
            if sql not in dw_reader.ALL_SQL:
                raise dw_reader.DwUnavailable("cau SQL khong nam trong danh sach hang so")
            self.calls.append((sql, args))
            if self.fail:
                raise dw_reader.DwUnavailable("ConnectionRefusedError: gia")
            if sql == dw_reader.SQL_SNAPSHOT:
                out.append([(self.snap,)])
            elif sql == dw_reader.SQL_DEFECT_RANGE:
                out.append(list(self.rows))
            else:
                out.append([])
        return out

    def defect_calls(self):
        return [a for s, a in self.calls if s == dw_reader.SQL_DEFECT_RANGE]


def drow(d, line, model, sym, name, qty):
    return {"date": d, "line_code": line, "model_code": model, "symptom_code": sym, "symptom_name": name,
            "qty": Decimal(str(qty))}


# Dong kho gia (TMS 08): MO01 S1 = 5 + 7, MO01 S2 = 3, CA01 S1 = 2; S1 tong 14, S2 tong 3
DW_ROWS = [drow(date(2026, 8, 3), "MO01", "MDL1", "S1", "Tray xuoc", 5),
           drow(date(2026, 8, 20), "MO01", "MDL2", "S1", "Tray xuoc", 7),
           drow(date(2026, 8, 20), "MO01", "MDL1", "S2", "Lech tam", 3),
           drow(date(2026, 8, 31), "CA01", "MDL1", "S1", "Tray xuoc", 2)]

MES = Mes()
KHO = Kho()
ENRICH = []


async def fake_enrich(self, plan, rows, headers):
    ENRICH.append(plan.get("template_id"))


REAL = {"request": mes_gateway.request, "_run": dw_reader._run,
        "enrich": maa.ApiDataAdapter._enrich_defect_with_line_info}


def env():
    os.environ["DW_READ_ENABLED"] = "true"
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READER_PASSWORD"] = "Pw!b09d1#x"
    os.environ.pop("DW_READ_TIMEOUT_S", None)
    os.environ.pop("MES_FACTORY_DEFAULT_PARAMS", None)
    # Token dich vu (request khong mang token nguoi hoi van goi MES duoc) — khong bao gio mo kho
    os.environ["EXTERNAL_API_TOKEN"] = "svc-token-b09d1"
    os.environ.pop("MES_API_TOKEN", None)
    os.environ["MES_FACTORY_BASE_URLS"] = json.dumps(BASES)
    os.environ["EXTERNAL_API_BASE_URL"] = "http://khong-duoc-dung:1"
    os.environ["EXTERNAL_API_PREFIX"] = "/api/rest/v1"


def splan(tid, group_by, factory="TMS", frm="2026-08-01", to="2026-08-31", token=TOKEN, extra=None):
    """Ke hoach cua mot buoc (nhu planner._data_phase dung cho template tinh)."""
    f = {"factoryCode": factory, "from": frm, "to": to}
    f.update(extra or {})
    p = {"entity": "defect", "action": "statistic", "group_by": group_by, "filters": f, "metrics": None,
         "template_id": tid}
    if token is not None:
        p["auth"] = {"mes_token": token}
    return QueryBuilder().build(p)


# BAI 54 v3 — ly do khai o file nay: run() / ca cache goi thang ApiDataAdapter().execute, ca 'khong token' = che do dich vu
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


def run(p, check_code=200, **kho):
    """Tra (rows, so lan kiem token, cac lan MES lay du lieu, cac lan doc loi tu kho, ghi chu)."""
    ss._token_cache.clear()
    MES.reset(check_code)
    KHO.reset(**kho)
    ENRICH.clear()
    data_notes.begin()
    try:
        rows = _chay_dich_vu(maa.ApiDataAdapter().execute(p))
    except Exception as e:  # noqa: BLE001
        rows = e
    return rows, MES.checks, MES.fetches, KHO.defect_calls(), data_notes.snapshot()["notes"]


def case_month_closed():
    mc = dw_reader.month_closed
    check("(a) 30/09 23:59 VN, ban sao 01/10 -> thang 9 con mo",
          not mc("2026-09", datetime(2026, 9, 30, 23, 59, tzinfo=VN), date(2026, 10, 1)))
    check("(a) 01/10 00:00 VN + ban sao 30/09 -> thang 9 con mo (ban sao chua qua cuoi thang)",
          not mc("2026-09", datetime(2026, 10, 1, 0, 0, tzinfo=VN), date(2026, 9, 30)))
    check("(a) 01/10 00:00 VN + ban sao 01/10 -> dong",
          mc("2026-09", datetime(2026, 10, 1, 0, 0, tzinfo=VN), date(2026, 10, 1)))
    check("(a) 02/10 + ban sao 01/10 -> thang 9 dong",
          mc("2026-09", datetime(2026, 10, 2, 8, 0, tzinfo=VN), date(2026, 10, 1)))
    # 30/09 17:30 UTC = 01/10 00:30 VN: phai tinh theo gio VN, khong theo gio may (113 chay UTC)
    check("(a) 30/09 17:30 UTC = 01/10 00:30 VN -> da qua thang 9",
          mc("2026-09", datetime(2026, 9, 30, 17, 30, tzinfo=timezone.utc), date(2026, 10, 1)))
    check("(a) 30/09 16:59 UTC = 30/09 23:59 VN -> chua qua",
          not mc("2026-09", datetime(2026, 9, 30, 16, 59, tzinfo=timezone.utc), date(2026, 10, 1)))
    check("(a) thieu ngay ban sao -> mo", not mc("2026-08", datetime(2026, 10, 2, tzinfo=VN), None))
    check("(a) thang 12 -> can ban sao >= 01/01 nam sau",
          mc("2026-12", datetime(2027, 1, 2, tzinfo=VN), date(2027, 1, 1))
          and not mc("2026-12", datetime(2027, 1, 2, tzinfo=VN), date(2026, 12, 31)))
    check("(a) thang hong -> mo", not mc("2026-13", datetime(2027, 1, 2, tzinfo=VN), date(2027, 1, 1))
          and not mc("tháng 8", datetime(2027, 1, 2, tzinfo=VN), date(2027, 1, 1)))
    check("(a) _snapshot_date doc ten raw", dw_reader._snapshot_date("raw_tms_20261001") == date(2026, 10, 1))
    check("(a) _snapshot_date comment hong / rong / ngay sai -> None",
          dw_reader._snapshot_date("") is None and dw_reader._snapshot_date(None) is None
          and dw_reader._snapshot_date("raw_tms_20260931") is None and dw_reader._snapshot_date("raw_tms") is None)
    check("(a) months_between vat nam", dw_reader.months_between(date(2025, 11, 15), date(2026, 2, 1))
          == ["2025-11", "2025-12", "2026-01", "2026-02"])

    # calendar_month_closed / calendar_range_closed doc comment qua SQL_SNAPSHOT (kho gia)
    now = datetime(2026, 10, 2, 9, 0, tzinfo=VN)
    KHO.reset(snap="raw_tms_20261001")
    check("(a) calendar_month_closed 09 + ban sao 01/10 -> dong",
          _chay_dich_vu(dw_reader.calendar_month_closed("FAC01", "2026-09", now)) is True)
    check("(a) ... doc dung schema core_tms", KHO.calls and KHO.calls[0] == (dw_reader.SQL_SNAPSHOT, ("core_tms",)))
    KHO.reset(snap=None)
    check("(a) calendar_month_closed thieu comment -> mo",
          _chay_dich_vu(dw_reader.calendar_month_closed("FAC01", "2026-08", now)) is False)
    KHO.reset(snap="raw_tms_20260930")
    check("(a) range 08..09 + ban sao 30/09 -> None (vat sang thang mo)",
          _chay_dich_vu(dw_reader.calendar_range_closed("FAC01", date(2026, 8, 1), date(2026, 9, 3), now)) is None)
    got = _chay_dich_vu(dw_reader.calendar_range_closed("FAC01", date(2026, 8, 1), date(2026, 8, 31), now))
    check("(a) range 08 + ban sao 30/09 -> ky ngay lich, snapshot 30/09 %r" % (got,),
          got and got["start_vn"] == date(2026, 8, 1) and got["end_vn"] == date(2026, 8, 31)
          and got["snapshot"] == "30/09" and got["months"] == ["2026-08"])
    check("(a) range nguoc -> None",
          _chay_dich_vu(dw_reader.calendar_range_closed("FAC01", date(2026, 8, 31), date(2026, 8, 1), now)) is None)
    KHO.reset()
    check("(a) ma la -> khong doc kho, mo",
          _chay_dich_vu(dw_reader.calendar_month_closed("XYZ9", "2026-08", now)) is False and not KHO.calls)


def case_sql():
    s = dw_reader.SQL_DEFECT_RANGE
    check("(b) trong ALL_SQL, cau cu van con", s in dw_reader.ALL_SQL and all(x in dw_reader.ALL_SQL for x in (
        dw_reader.SQL_CLOSED_PERIOD, dw_reader.SQL_STOCK_MONTH, dw_reader.SQL_SNAPSHOT, dw_reader.SQL_STOCK_PERIOD)))
    rels = re.findall(r"\b(?:FROM|JOIN)\s+([A-Za-z_][\w.]*)", s, re.I)
    check("(b) chi quan he core.* %r" % rels, rels and all(r.startswith("core.") for r in rels))
    check("(b) doc facts_daily_defect", "core.facts_daily_defect" in s)
    check("(b) chi SELECT, khong ';'", s.lstrip().upper().startswith("SELECT") and ";" not in s)
    check("(b) chi loi thanh pham MANUAL (AUTO khong lot vao so)",
          "d.level = 'product'" in s and "d.input_type = 'MANUAL'" in s and "AUTO" not in s)
    check("(b) tham so $1 $2 $3, khong ghep chuoi",
          "d.factory = $1" in s and "BETWEEN $2 AND $3" in s and "%" not in s and "{" not in s)
    check("(b) gop theo ngay/line/model/trieu chung",
          "GROUP BY d.date, d.line_code, d.model_code, d.symptom_code" in s and "sum(d.qty)" in s)
    # Danh muc lap ma (dong DELETED + RUNNING): max theo chu cai co luc ra ten dong da xoa -> phai uu tien dong khong
    # DELETED roi id moi nhat, ca ten trieu chung lan ten vat tu (fact_stock_period).
    for nm, q, col, idc in (("trieu chung", s, "symptom_name", "symptom_id"),
                            ("vat tu", dw_reader.SQL_STOCK_PERIOD, "material_name", "material_id")):
        check("(b) ten %s uu tien dong khong DELETED, id moi nhat (khong max)" % nm,
              "max(%s)" % col not in q and "state IS DISTINCT FROM 'DELETED' DESC" in q and "%s DESC" % idc in q)

    KHO.reset(snap="raw_tms_20260902")
    got = _chay_dich_vu(dw_reader.defect_range("FAC01", date(2026, 8, 1), date(2026, 8, 31)))
    args = KHO.defect_calls()
    check("(b) defect_range: ma goc + date (khong phai chuoi) %r" % (args,),
          args == [("FAC01", date(2026, 8, 1), date(2026, 8, 31))])
    check("(b) defect_range doi Decimal -> float, ngay -> ISO, ban sao 02/09",
          got["snapshot"] == "02/09" and got["rows"][0]["qty"] == 5.0 and isinstance(got["rows"][0]["qty"], float)
          and got["rows"][0]["date"] == "2026-08-03" and got["rows"][0]["symptom_name"] == "Tray xuoc")
    for bad in (Decimal("NaN"), Decimal("Infinity"), float("-inf"), "abc"):
        KHO.reset(rows=[dict(DW_ROWS[0], qty=bad)])
        try:
            _chay_dich_vu(dw_reader.defect_range("FAC01", date(2026, 8, 1), date(2026, 8, 31)))
            ok = False
        except dw_reader.DwUnavailable:
            ok = True
        check("(b) qty %r -> DwUnavailable" % (bad,), ok)
    KHO.reset(rows=[dict(DW_ROWS[0], qty=None, line_code=None, symptom_name=None)])
    got = _chay_dich_vu(dw_reader.defect_range("FAC01", date(2026, 8, 1), date(2026, 8, 31)))
    check("(b) qty NULL -> 0, cot NULL -> ''", got["rows"][0]["qty"] == 0.0 and got["rows"][0]["line_code"] == ""
          and got["rows"][0]["symptom_name"] == "")


def case_dw_path():
    p = splan("quality.defect.symptom.line", ["line", "symptom"])
    rows, checks, fetches, dcalls, notes = run(p)
    check("(c) tra ban ghi kho: %r" % (rows if not isinstance(rows, list) else len(rows),),
          isinstance(rows, list) and len(rows) == 4)
    check("(c) 0 luot MES lay du lieu %r" % fetches, fetches == [])
    check("(c) dung 1 luot kiem token /stock-closing-report qua base PROD",
          len(checks) == 1 and checks[0][0].startswith(PROD_TMS) and checks[0][1].get("factoryCode") == "FAC01"
          and checks[0][1].get("month") == "2026-08")
    check("(c) khong goi enrich %r" % ENRICH, ENRICH == [])
    check("(c) kho doc bang ma goc FAC01 + khoang ngay", dcalls == [("FAC01", date(2026, 8, 1), date(2026, 8, 31))])
    r0 = rows[0] if isinstance(rows, list) and rows else {}
    check("(c) ban ghi phang: defectDate/lineCode/modelCode/symptom/defectQty %r" % r0,
          r0.get("defectDate") == "2026-08-03" and r0.get("lineCode") == "MO01" and r0.get("modelCode") == "MDL1"
          and r0.get("symptom") == "S1" and r0.get("defectQty") == 5.0)
    check("(c) danh dau nguon kho tren ke hoach", p.get("dw_source") == "sun_core")
    vi = notes[0][0] if notes else ""
    en = notes[0][1] if notes else ""
    check("(c) ghi chu: khoang ngay lich + kho ban sao dd/mm %r" % vi,
          len(notes) == 1 and "từ 01/08/2026 đến 31/08/2026" in vi and "ngày lịch" in vi
          and "kho bản sao 02/09" in vi and "FAC01" in vi and "MANUAL" in vi)
    check("(c) ghi chu tieng Anh %r" % en, "from 01/08/2026 to 31/08/2026" in en and "copy of 02/09" in en)

    # Cache token am: cau thu hai 0 luot MES
    MES.reset()
    KHO.reset()
    data_notes.begin()
    rows2 = _chay_dich_vu(maa.ApiDataAdapter().execute(splan("quality.defect.symptom.line", ["line", "symptom"])))
    check("(c) cache token am -> 0 luot MES", MES.checks == [] and MES.fetches == [] and len(rows2) == 4)

    # raw (buoc cua quality.process_defect.symptom), routing FAC01_PROD
    rows, checks, fetches, dcalls, _ = run(splan("quality.process_defect.raw", ["symptom"], factory="FAC01_PROD"))
    check("(c) raw / FAC01_PROD -> kho, ma goc FAC01, 0 luot du lieu",
          isinstance(rows, list) and len(rows) == 4 and fetches == [] and dcalls and dcalls[0][0] == "FAC01")


def case_planner():
    async def go(gb):
        ss._token_cache.clear()
        MES.reset()
        KHO.reset()
        ENRICH.clear()
        data_notes.begin()
        plan = QueryBuilder().build({"entity": "defect", "action": "statistic", "group_by": gb, "metrics": None,
                                     "filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-31"},
                                     "auth": {"mes_token": TOKEN}})
        pl = Planner(None, None, maa.ApiDataAdapter())
        # BAI 54: token nguoi hoi di theo ngu canh yeu cau (cua vao app._analyze_chinh), khong chep vao plan con
        from app.adapters import auth_plan
        _t = auth_plan.gan_nguoi_hoi({"mesToken": TOKEN})
        try:
            data = await pl._data_phase(plan)
        finally:
            auth_plan.ha_nguoi_hoi(_t)
        return plan, pl._response_phase(data, plan)

    plan, resp = asyncio.run(go(["line", "symptom"]))
    got = {(r.get("line"), r.get("symptom")): r.get("defect_count") for r in resp.get("data") or []}
    check("(d) line x trieu chung: template tinh kpi.defect.symptom.line", plan.get("template_id") ==
          "kpi.defect.symptom.line")
    check("(d) line x trieu chung gop dung tong %r" % got, got == {
        ("MO01", "S1 - Tray xuoc"): 12.0, ("MO01", "S2 - Lech tam"): 3.0, ("CA01", "S1 - Tray xuoc"): 2.0})
    check("(d) ... 0 luot MES du lieu, khong enrich", MES.fetches == [] and ENRICH == [])

    plan, resp = asyncio.run(go(["symptom"]))
    got = {r.get("symptom"): r.get("defect_count") for r in resp.get("data") or []}
    check("(d) trieu chung: template tinh quality.process_defect.symptom",
          plan.get("template_id") == "quality.process_defect.symptom")
    check("(d) trieu chung gop dung tong %r" % got, got == {"S1 - Tray xuoc": 14.0, "S2 - Lech tam": 3.0})
    check("(d) ... 0 luot MES du lieu", MES.fetches == [])


def case_whitelist():
    doc = yaml.safe_load(open(os.path.join(os.path.dirname(__file__), "..", "app", "config", "templates.yaml"),
                              encoding="utf-8"))
    tpls = {t["id"]: t for t in doc["templates"]}
    wl = maa.DW_DEFECT_TEMPLATES
    pct = sorted(i for i, t in tpls.items() if "defect_percent" in (t.get("provides") or []))
    check("(e) co template provides defect_percent de kiem %r" % pct, len(pct) >= 4)
    check("(e) KHONG template nao co defect_percent trong danh sach trang %r" % sorted(wl & set(pct)),
          not (wl & set(pct)))
    for tid in ("quality.defect_rate.line", "quality.defect_rate.month.line", "quality.defect_rate.model",
                "quality.defect.symptom.pareto"):
        check("(e) %s ngoai danh sach" % tid, tid not in wl)
    rec_paths = {"date": ("defectDate",), "line": ("lineCode",), "model": ("modelCode",),
                 "symptom": ("symptom", "processDefect.defectSymptomDetail.code")}
    for tid in sorted(wl):
        t = tpls.get(tid)
        check("(e) %s ton tai, nguon /process-defect, khong phai template tinh" % tid,
              t is not None and t.get("endpoint") == DEFECT_PATH and t.get("type") != "computed"
              and t.get("entity") == "defect")
        if not t:
            continue
        check("(e) %s measure doc defectQty" % tid, "defectQty" in (t.get("measure") or {}).get("field", []))
        dims = t.get("dimension_fields") or {}
        gb = t.get("group_by") or []
        need = (["date"] + ([gb] if isinstance(gb, str) else list(gb))) if gb else ["date", "line", "model",
                                                                                     "symptom"]
        for dim in need:
            check("(e) %s chieu %s khop field ban ghi kho" % (tid, dim),
                  any(pth in (dims.get(dim) or []) for pth in rec_paths[dim]))
    # Template tinh co buoc nam trong danh sach phai tu no khong co defect_percent
    for tid, t in tpls.items():
        steps = [s.get("template_id") for s in t.get("steps") or []]
        if any(s in wl for s in steps):
            check("(e) template tinh %s (buoc trong danh sach) khong provides defect_percent" % tid,
                  "defect_percent" not in (t.get("provides") or []))
    # Ke hoach tinh cua cau "loi theo line" (decision_engine -> defect_percent) lay buoc loi tu template ngoai
    sub = QueryBuilder().build({"entity": "defect", "action": "statistic", "group_by": ["line"],
                                "metrics": ["defect_count"], "filters": {}})
    check("(e) buoc defect_count theo line = %s (ngoai danh sach)" % sub.get("template_id"),
          sub.get("template_id") not in wl)


def case_api_paths():
    def api(name, p, check_code=200, expect_checks=None, expect_db=None, **kho):
        rows, checks, fetches, dcalls, notes = run(p, check_code=check_code, **kho)
        check("(f) %s -> duong API (1 luot du lieu) %r" % (name, rows if not isinstance(rows, list) else ""),
              isinstance(rows, list) and len(fetches) == 1 and fetches[0][0].endswith(DEFECT_PATH))
        check("(f) %s -> khong so kho, khong ghi chu kho" % name,
              isinstance(rows, list) and all(r.get("defectQty") is None for r in rows)
              and not any("kho bản sao" in n[0] for n in notes) and not p.get("dw_source"))
        if expect_checks is not None:
            check("(f) %s -> %d luot kiem token (co %d)" % (name, expect_checks, len(checks)),
                  len(checks) == expect_checks)
        if expect_db is not None:
            check("(f) %s -> %s doc loi tu kho" % (name, "co" if expect_db else "khong"), bool(dcalls) == expect_db)
        return rows

    gb = ["line", "symptom"]
    tid = "quality.defect.symptom.line"
    api("khong token", splan(tid, gb, token=None), expect_checks=0, expect_db=False)
    api("token rong", splan(tid, gb, token="  "), expect_checks=0, expect_db=False)
    api("FAC01 (MES test)", splan(tid, gb, factory="FAC01"), expect_checks=0, expect_db=False)
    api("thang mo (2099-01)", splan(tid, gb, frm="2099-01-01", to="2099-01-31"), expect_checks=0, expect_db=False)
    if KHO.calls:
        check("(f) thang mo theo dong ho -> khong mo ket noi kho %r" % KHO.calls, False)
    api("ban sao chua qua cuoi thang (08 + ban sao 31/08)", splan(tid, gb), snap="raw_tms_20260831",
        expect_db=False)
    api("thieu comment ban sao", splan(tid, gb), snap=None, expect_db=False)
    api("vat sang thang mo (08..09, ban sao 30/09)", splan(tid, gb, to="2026-09-05"), snap="raw_tms_20260930",
        expect_db=False)
    api("kho loi DwUnavailable", splan(tid, gb), fail=True)
    api("token bi tu choi (601) khi kiem", splan(tid, gb), check_code=601, expect_checks=1)
    api("kiem token 500", splan(tid, gb), check_code=500, expect_checks=1)
    api("kho 0 dong", splan(tid, gb), rows=[], expect_db=True)
    api("tham so pham vi linePks", splan(tid, gb, extra={"linePks": "FAC01-1"}), expect_checks=0, expect_db=False)
    os.environ["MES_FACTORY_DEFAULT_PARAMS"] = json.dumps({"TMS": {"factoryPks": "FAC01-6", "linePks": "FAC01-2"}})
    try:
        api("linePks mac dinh nha may", splan(tid, gb), expect_checks=0, expect_db=False)
    finally:
        os.environ.pop("MES_FACTORY_DEFAULT_PARAMS", None)
    api("chieu nhom kho khong co (shift)", splan("quality.process_defect.raw", ["shift"]), expect_checks=0,
        expect_db=False)
    api("khong chieu nhom (liet ke)", splan("quality.process_defect.raw", None), expect_checks=0, expect_db=False)
    pq = splan("quality.process_defect.raw", ["symptom"])
    pq["action"] = "query"
    api("action query", pq, expect_checks=0, expect_db=False)
    api("thieu from/to", splan(tid, gb, frm="", to=""), expect_checks=0, expect_db=False)
    api("from > to", splan(tid, gb, frm="2026-08-31", to="2026-08-01"), expect_checks=0, expect_db=False)
    api("template provides defect_percent (defect_rate.line)", splan("quality.defect_rate.line", "line"),
        expect_checks=0, expect_db=False)
    os.environ["DW_READ_ENABLED"] = "false"
    try:
        api("tat DW_READ_ENABLED", splan(tid, gb), expect_checks=0, expect_db=False)
    finally:
        os.environ["DW_READ_ENABLED"] = "true"
    # Duong API van enrich nhu cu (template co line)
    run(splan(tid, gb, token=None))
    check("(f) duong API van goi enrich nhu cu %r" % ENRICH, ENRICH == [tid])


def case_dw_checked_compat():
    svc = ss.SupplyService()
    seen = []

    async def old_read_dw(code, month, read="thieu", period="thieu"):  # B09d1a: nhan them read/period
        seen.append((code, month, read, period))
        return {"start_vn": 1, "end_vn": 2}, {"rows": [1]}

    async def tok_ok(factory, token, month):
        return True

    svc._read_dw = old_read_dw
    svc._token_ok = tok_ok
    plan = {"auth": {"mes_token": TOKEN}}
    got = _chay_dich_vu(svc._dw_checked(plan, "TMS", "2026-08"))
    # Mac dinh: ma goc (khong phai routing key) va read/period = None de _read_dw tu chon ham mac dinh
    check("(g) _dw_checked mac dinh goi _read_dw(code, month, None, None) %r" % seen, got and got[0] == "FAC01"
          and seen == [("FAC01", "2026-08", None, None)])

    # period truyen qua toi _read_dw that (staticmethod)
    svc2 = ss.SupplyService()
    svc2._token_ok = tok_ok
    calls = []

    async def per(code, month):
        calls.append(("ky", code, month))
        return {"start_vn": date(2026, 8, 1), "end_vn": date(2026, 8, 31)}

    async def rd(code, month):
        calls.append(("doc", code, month))
        return {"rows": ["x"], "snapshot": "02/09"}

    got = _chay_dich_vu(svc2._dw_checked(plan, "TMS", "2026-08", rd, per))
    check("(g) period + read di qua _read_dw %r" % calls,
          got and got[1]["end_vn"] == date(2026, 8, 31) and calls == [("ky", "FAC01", "2026-08"),
                                                                       ("doc", "FAC01", "2026-08")])

    async def per_none(code, month):
        return None

    calls.clear()
    got = _chay_dich_vu(svc2._dw_checked(plan, "TMS", "2026-08", rd, per_none))
    check("(g) period None -> None, khong doc", got is None and calls == [])


def main():
    mes_gateway.request = MES.request
    dw_reader._run = KHO.run
    maa.ApiDataAdapter._enrich_defect_with_line_info = fake_enrich
    try:
        env()
        case_month_closed()
        case_sql()
        case_dw_path()
        case_planner()
        case_whitelist()
        case_api_paths()
        case_dw_checked_compat()
    finally:
        mes_gateway.request = REAL["request"]
        dw_reader._run = REAL["_run"]
        maa.ApiDataAdapter._enrich_defect_with_line_info = REAL["enrich"]
        for k, v in SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
