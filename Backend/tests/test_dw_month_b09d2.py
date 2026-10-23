# -*- coding: utf-8 -*-
"""B09d2 — lenh SX theo thang lich da dong doc tu core.facts_daily_po (+ B09d1a: mot loi goi _read_dw).

Luat chu SP 01/10 (nhu B09d1): khoang [from, to] doc kho khi MOI thang lich trong khoang da dong; vat sang thang mo
-> ca khoang di API. H3: token dung nha may la du.

Chay `ApiDataAdapter.execute` / Planner THAT; chi thay mes_gateway.request (kiem token + duong API) va dw_reader._run
(kho gia: comment ban sao / dong facts_daily_po):
  (a) SQL_PO_RANGE: hang so trong ALL_SQL, chi core.facts_daily_po, tham so $, gop dung cot; po_range Decimal ->
      float, NaN / Infinity / chu -> DwUnavailable, NULL -> 0
  (b) 7 dieu kien du -> kho: 0 luot MES du lieu, 1 luot kiem token, ma goc, ban ghi phang co poCount, khong tactTime,
      ghi chu khoang ngay + ngay ban sao; DJVN; thang 12 -> 01 (vat nam)
  (c) planner: so lenh = tong po_count (khong phai so dong), avgTactTime None (khong 0), ty le dat tu tong (K03),
      thang suy tu planDate, nhanh line + nhanh nhieu chieu
  (d) duong API: khong token / MES TEST / thang mo / vat sang thang mo / tung tham so pham vi / prodStatus /
      group_by la hoac kem prodStatus, processType / kho loi, rong, NaN / token bi tu choi / template ngoai danh sach
  (e) so duong API giu nguyen tung o (cung du lieu gia, so voi so tinh tay theo cong thuc cu)
  (f) ranh gio VN/UTC cua thang (calendar_range_closed voi gio truyen vao)
  (g) B09d1a: _dw_checked chi con mot loi goi self._read_dw(code, month, read, period)
Chay:  python tests/test_dw_month_b09d2.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw.
"""
import contextlib
import ast
import asyncio
import inspect
import io
import json
import os
import re
import sys
import textwrap
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import yaml  # noqa: E402

from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.dw import gio_vn  # noqa: E402  (B61: 'hom nay' cua app la ngay VN)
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
TOKEN = "tokB09d2-Nguoi-Hoi-7c3e"
VN = timezone(timedelta(hours=7))
PROD_TMS = "http://172.17.0.1:19083"
PROD_DJVN = "http://172.17.0.1:19084"
TEST_FAC = "http://113.test:9082"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "DJVN": PROD_DJVN, "DJVN1_PROD": PROD_DJVN, "FAC01": TEST_FAC,
         "DJVN1": TEST_FAC}
PO_PATH = "/productionOrder/search"


def api_po(pid, line, model, d, plan, actual, defect, tact, status="COMPLETE"):
    r = {"id": pid, "poId": "PO%d" % pid, "planDate": d, "line": {"code": line, "name": "Ten " + line},
         "modelId": {"parentCode": {"code": model, "name": "Ten " + model}},
         "planQty": plan, "actualQty": actual, "defectQty": defect, "prodStatus": {"code": status, "name": status}}
    if tact is not None:
        r["tactTime"] = tact
    return r


# Ban ghi API gia: L1 3 lenh (mot lenh thieu tactTime -> cong thuc cu tinh 0 va van chia 3), L2 1 lenh
API_ROWS = [api_po(1, "L1", "M1", "2026-08-03", 100, 90, 2, 30),
            api_po(2, "L1", "M2", "2026-08-10", 50, 50, 0, 60),
            api_po(3, "L1", "M1", "2026-08-20", 10, 5, 1, None),
            api_po(4, "L2", "M1", "2026-08-21", 40, 44, 3, 20)]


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
        return mes_gateway.CachedResponse(200, json.dumps({"data": API_ROWS}))


def prow(d, line, model, n, plan, actual, defect, tact_sum=0, tact_n=0):
    # B09d4b: SQL_PO_RANGE tra them tact_sum / tact_po_count; mac dinh 0 / 0 = nhom khong lenh nao co tact (giu dung
    # y nghia dong gia cu truoc B09d4b, khi kho chua co tact)
    return {"plan_date": d, "line_code": line, "model_code": model, "po_count": n,
            "plan_qty": Decimal(str(plan)), "actual_qty": Decimal(str(actual)), "defect_qty": Decimal(str(defect)),
            "tact_sum": Decimal(str(tact_sum)), "tact_po_count": tact_n}


# Dong kho gia TMS 08: L1 = 3 + 2 + 1 = 6 lenh (3 dong), ke hoach 300 + 200 + 100, thuc te 270 + 210 + 60;
# L2 = 4 lenh. Nhieu lenh moi dong -> dem dong (4) la sai, dung la 10.
DW_ROWS = [prow(date(2026, 8, 3), "L1", "M1", 3, 300, 270, 4),
           prow(date(2026, 8, 3), "L1", "M2", 2, 200, 210, 1),
           prow(date(2026, 8, 31), "L1", "M1", 1, 100, 60, 0),
           prow(date(2026, 8, 31), "L2", "M1", 4, 400, 380, 5)]
# Dong gia cho khoang vat nam 12/2025 -> 01/2026: moi thang mot dong (cong do phu kho cua vong sua 1)
YEAR_ROWS = [prow(date(2025, 12, 31), "L1", "M1", 2, 200, 190, 1),
             prow(date(2026, 1, 1), "L1", "M1", 1, 100, 100, 0)]


class Kho:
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
            elif sql == dw_reader.SQL_PO_RANGE:
                out.append(list(self.rows))
            else:
                out.append([])
        return out

    def po_calls(self):
        return [a for s, a in self.calls if s == dw_reader.SQL_PO_RANGE]


MES = Mes()
KHO = Kho()
REAL = {"request": mes_gateway.request, "_run": dw_reader._run}


def env():
    os.environ["DW_READ_ENABLED"] = "true"
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READER_PASSWORD"] = "Pw!b09d2#x"
    os.environ.pop("DW_READ_TIMEOUT_S", None)
    os.environ.pop("MES_FACTORY_DEFAULT_PARAMS", None)
    os.environ["EXTERNAL_API_TOKEN"] = "svc-token-b09d2"
    os.environ.pop("MES_API_TOKEN", None)
    os.environ["MES_FACTORY_BASE_URLS"] = json.dumps(BASES)
    os.environ["EXTERNAL_API_BASE_URL"] = "http://khong-duoc-dung:1"
    os.environ["EXTERNAL_API_PREFIX"] = "/api/rest/v1"


def splan(tid, group_by, factory="TMS", frm="2026-08-01", to="2026-08-31", token=TOKEN, extra=None):
    f = {"factoryCode": factory, "from": frm, "to": to}
    f.update(extra or {})
    p = {"entity": "production", "action": "statistic", "group_by": group_by, "filters": f, "metrics": None,
         "template_id": tid}
    if token is not None:
        p["auth"] = {"mes_token": token}
    return QueryBuilder().build(p)


# BAI 54 v3 — ly do khai o file nay: run() goi thang ApiDataAdapter().execute, ca 'khong token' = che do dich vu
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
    """(rows, luot kiem token, luot MES lay du lieu, luot doc lenh tu kho, ghi chu)."""
    ss._token_cache.clear()
    MES.reset(check_code)
    KHO.reset(**kho)
    data_notes.begin()
    try:
        rows = _chay_dich_vu(maa.ApiDataAdapter().execute(p))
    except Exception as e:  # noqa: BLE001
        rows = e
    return rows, MES.checks, MES.fetches, KHO.po_calls(), data_notes.snapshot()["notes"]


def respond(p, rows):
    return Planner(None, None, maa.ApiDataAdapter())._response_phase(rows, p)


# ---------------------------------------------------------------- (a) SQL + po_range
def case_sql():
    s = dw_reader.SQL_PO_RANGE
    check("(a) trong ALL_SQL, cau cu van con", s in dw_reader.ALL_SQL and all(x in dw_reader.ALL_SQL for x in (
        dw_reader.SQL_CLOSED_PERIOD, dw_reader.SQL_STOCK_MONTH, dw_reader.SQL_SNAPSHOT, dw_reader.SQL_STOCK_PERIOD,
        dw_reader.SQL_DEFECT_RANGE)))
    rels = re.findall(r"\b(?:FROM|JOIN)\s+([A-Za-z_][\w.]*)", s, re.I)
    check("(a) chi doc core.facts_daily_po %r" % rels, rels == ["core.facts_daily_po"])
    check("(a) chi SELECT, khong ';', khong ghep chuoi",
          s.lstrip().upper().startswith("SELECT") and ";" not in s and "%" not in s and "{" not in s)
    check("(a) tham so $1 $2 $3", "factory = $1" in s and "plan_date BETWEEN $2 AND $3" in s)
    check("(a) gop ngay/line/model, cong po_count (khong count(*))",
          "GROUP BY plan_date, line_code, model_code" in s and "sum(po_count)" in s and "count(" not in s.lower()
          and all("sum(%s)" % c in s for c in ("plan_qty", "actual_qty", "defect_qty")))
    check("(a) khong loc trang thai (API khong loc khi khong co prodStatus)", "status" not in s)

    KHO.reset()
    got = _chay_dich_vu(dw_reader.po_range("FAC01", date(2026, 8, 1), date(2026, 8, 31)))
    check("(a) po_range: ma goc + date %r" % (KHO.po_calls(),),
          KHO.po_calls() == [("FAC01", date(2026, 8, 1), date(2026, 8, 31))])
    r0 = got["rows"][0]
    check("(a) po_range Decimal -> float, ngay ISO, ban sao 02/09 %r" % r0,
          got["snapshot"] == "02/09" and r0["plan_date"] == "2026-08-03" and r0["po_count"] == 3.0
          and isinstance(r0["plan_qty"], float) and r0["actual_qty"] == 270.0 and r0["defect_qty"] == 4.0)
    for col in ("po_count", "plan_qty", "actual_qty", "defect_qty"):
        for bad in (Decimal("NaN"), Decimal("Infinity"), float("-inf"), "abc"):
            KHO.reset(rows=[dict(DW_ROWS[0], **{col: bad})])
            try:
                _chay_dich_vu(dw_reader.po_range("FAC01", date(2026, 8, 1), date(2026, 8, 31)))
                ok = False
            except dw_reader.DwUnavailable:
                ok = True
            check("(a) %s %r -> DwUnavailable" % (col, bad), ok)
    KHO.reset(rows=[dict(DW_ROWS[0], defect_qty=None, line_code=None, model_code=None)])
    got = _chay_dich_vu(dw_reader.po_range("FAC01", date(2026, 8, 1), date(2026, 8, 31)))
    check("(a) NULL -> 0 / ''", got["rows"][0]["defect_qty"] == 0.0 and got["rows"][0]["line_code"] == ""
          and got["rows"][0]["model_code"] == "")


# ---------------------------------------------------------------- (b) duong kho
def case_dw_path():
    p = splan("prod.stat.line", "line")
    rows, checks, fetches, pcalls, notes = run(p)
    check("(b) tra 4 ban ghi kho %r" % (rows if not isinstance(rows, list) else len(rows),),
          isinstance(rows, list) and len(rows) == 4)
    check("(b) 0 luot MES lay du lieu %r" % fetches, fetches == [])
    check("(b) 1 luot kiem token qua base PROD, ma goc FAC01",
          len(checks) == 1 and checks[0][0].startswith(PROD_TMS) and checks[0][1].get("factoryCode") == "FAC01")
    check("(b) kho doc bang ma goc + khoang ngay", pcalls == [("FAC01", date(2026, 8, 1), date(2026, 8, 31))])
    r0 = rows[0] if isinstance(rows, list) and rows else {}
    check("(b) ban ghi phang planDate/lineCode/modelCode/planQty/actualQty/defectQty/poCount %r" % r0,
          r0 == {"planDate": "2026-08-03", "lineCode": "L1", "modelCode": "M1", "planQty": 300.0,
                 "actualQty": 270.0, "defectQty": 4.0, "poCount": 3.0, "tactSum": 0.0, "tactCount": 0.0})
    check("(b) khong co tactTime trong ban ghi kho", isinstance(rows, list) and all("tactTime" not in r for r in rows))
    check("(b) danh dau nguon kho", p.get("dw_source") == "sun_core")
    vi = notes[0][0] if notes else ""
    en = notes[0][1] if notes else ""
    check("(b) ghi chu: khoang ngay + ban sao %r" % vi,
          len(notes) == 1 and "từ 01/08/2026 đến 31/08/2026" in vi and "ngày lịch" in vi
          and "kho bản sao 02/09" in vi and "FAC01" in vi and "tact" in vi)
    check("(b) ghi chu tieng Anh %r" % en, "from 01/08/2026 to 31/08/2026" in en and "copy of 02/09" in en)

    for tid in sorted(maa.DW_PO_TEMPLATES):
        tpl_gb = TPLS[tid].get("group_by")
        rows, checks, fetches, pcalls, _ = run(splan(tid, tpl_gb))
        check("(b) %s (group_by %r) -> kho, 0 luot du lieu" % (tid, tpl_gb),
              isinstance(rows, list) and len(rows) == 4 and fetches == [] and len(pcalls) == 1)

    rows, checks, fetches, pcalls, notes = run(splan("prod.stat.line", "line", factory="DJVN"), snap="raw_djvn_20260902")
    check("(b) DJVN -> kho ma goc DJVN1, base DJVN %r" % (pcalls,),
          isinstance(rows, list) and fetches == [] and pcalls and pcalls[0][0] == "DJVN1"
          and len(checks) == 1 and checks[0][0].startswith(PROD_DJVN))
    check("(b) DJVN: kho doc comment schema core_djvn",
          any(s == dw_reader.SQL_SNAPSHOT and a == ("core_djvn",) for s, a in KHO.calls))
    rows, _, fetches, pcalls, _ = run(splan("prod.stat.line", "line", factory="FAC01_PROD"))
    check("(b) FAC01_PROD -> kho ma goc FAC01", isinstance(rows, list) and fetches == [] and pcalls
          and pcalls[0][0] == "FAC01")

    # Thang 12 -> 01 (vat nam): ban sao 01/02/2026 du dong ca hai thang
    # Vong sua 1: kho phai co dong o MOI thang trong khoang (do phu) -> dong gia o ca 12/2025 va 01/2026
    rows, _, fetches, pcalls, notes = run(splan("prod.stat.line", "line", frm="2025-12-31", to="2026-01-01"),
                                          snap="raw_tms_20260201", rows=YEAR_ROWS)
    check("(b) 31/12/2025..01/01/2026 + ban sao 01/02 -> kho %r" % (pcalls,),
          isinstance(rows, list) and fetches == [] and pcalls == [("FAC01", date(2025, 12, 31), date(2026, 1, 1))])
    check("(b) ... ghi chu khoang vat nam", notes and "từ 31/12/2025 đến 01/01/2026" in notes[0][0])
    rows, _, fetches, pcalls, _ = run(splan("prod.stat.line", "line", frm="2025-12-31", to="2026-01-01"),
                                      snap="raw_tms_20260131")
    check("(b) ... ban sao 31/01 (thang 01 chua du) -> API", len(fetches) == 1 and not pcalls)


# ---------------------------------------------------------------- (c) planner
def by(rows, *keys):
    return {tuple(r.get(k) for k in keys): r for r in rows}


def case_planner():
    p = splan("prod.stat.line", "line")
    rows, *_ = run(p)
    out = by(respond(p, rows)["data"], "lineCode")
    l1, l2 = out.get(("L1",)) or {}, out.get(("L2",)) or {}
    check("(c) line: so lenh = tong po_count (6, 4), khong phai so dong (3, 1) %r" % (
        (l1.get("orderCount"), l2.get("orderCount")),), l1.get("orderCount") == 6 and l2.get("orderCount") == 4)
    check("(c) line: so lenh la so nguyen", isinstance(l1.get("orderCount"), int))
    check("(c) line: tong ke hoach / thuc te / loi", l1.get("totalPlanQty") == 600.0
          and l1.get("totalActualQty") == 540.0 and l1.get("totalDefectQty") == 5.0)
    check("(c) line: avgTactTime None (khong 0) %r" % l1.get("avgTactTime"),
          "avgTactTime" in l1 and l1["avgTactTime"] is None and l2.get("avgTactTime", 0) is None)

    # K03: ty le dat ke hoach tinh tu TONG (540/600), khong trung binh % tung dong
    p = splan("prod.achievement.line", "line")
    rows, *_ = run(p)
    out = by(respond(p, rows)["data"], "lineCode")
    check("(c) K03 ty le dat L1 = 540/600 = 90.0 %r" % (out.get(("L1",), {}).get("plan_attainment_percent"),),
          out.get(("L1",), {}).get("plan_attainment_percent") == 90.0
          and out.get(("L2",), {}).get("plan_attainment_percent") == 95.0)

    # Nhieu chieu: line x model, model, thang x line
    p = splan("prod.stat.line.model", ["line", "model"])
    rows, *_ = run(p)
    out = by(respond(p, rows)["data"], "lineCode", "modelCode")
    check("(c) line x model gop tong %r" % sorted(out),
          set(out) == {("L1", "M1"), ("L1", "M2"), ("L2", "M1")} and out[("L1", "M1")]["totalPlanQty"] == 400.0
          and out[("L1", "M1")]["totalActualQty"] == 330.0)
    check("(c) line x model avgTactTime None %r" % [r.get("avgTactTime") for r in out.values()],
          all("avgTactTime" in r and r["avgTactTime"] is None for r in out.values()))
    check("(c) line x model khong ro khoa noi bo", all(not any(str(k).startswith("__") for k in r)
                                                        for r in out.values()))
    p = splan("prod.stat.model", ["model"])
    rows, *_ = run(p)
    out = by(respond(p, rows)["data"], "modelCode")
    check("(c) model M1 = 300 + 100 + 400 %r" % (out.get(("M1",), {}).get("totalPlanQty"),),
          out.get(("M1",), {}).get("totalPlanQty") == 800.0 and out.get(("M2",), {}).get("totalActualQty") == 210.0)
    p = splan("prod.stat.month.line", ["month", "line"])
    rows, *_ = run(p)
    out = by(respond(p, rows)["data"], "month", "lineCode")
    check("(c) thang suy tu planDate: 2026-08 x L1 / L2 %r" % sorted(out),
          set(out) == {("2026-08", "L1"), ("2026-08", "L2")} and out[("2026-08", "L1")]["totalPlanQty"] == 600.0)
    p = splan("prod.achievement.month.line", ["month", "line"])
    rows, *_ = run(p)
    out = by(respond(p, rows)["data"], "month", "lineCode")
    check("(c) ty le dat thang x line tu tong %r" % (out.get(("2026-08", "L1"), {}).get("plan_attainment_percent"),),
          out.get(("2026-08", "L1"), {}).get("plan_attainment_percent") == 90.0)

    # prod.achievement.month voi group_by dang danh sach -> gop theo thang (dang chuoi "month" thi planner tra dong
    # tho ca o duong API — hanh vi cu, ghi trong bao cao B09d2)
    p = splan("prod.achievement.month", ["month"])
    rows, _, fetches, *_ = run(p)
    out = by(respond(p, rows)["data"], "month")
    check("(c) achievement.month [month]: 1 dong 2026-08, ty le dat 920/1000 = 92.0 %r" % sorted(out),
          fetches == [] and set(out) == {("2026-08",)} and out[("2026-08",)]["plan_attainment_percent"] == 92.0
          and out[("2026-08",)]["avgTactTime"] is None)

    # Vat nam: thang tach dung 2025-12 / 2026-01
    rows = [{"planDate": "2025-12-31", "lineCode": "L1", "modelCode": "M1", "planQty": 10.0, "actualQty": 5.0,
             "defectQty": 0.0, "poCount": 2.0},
            {"planDate": "2026-01-01", "lineCode": "L1", "modelCode": "M1", "planQty": 20.0, "actualQty": 20.0,
             "defectQty": 0.0, "poCount": 1.0}]
    out = by(respond({"group_by": ["month", "line"]}, rows)["data"], "month", "lineCode")
    check("(c) thang 31/12 vs 01/01 tach dung %r" % sorted(out),
          set(out) == {("2025-12", "L1"), ("2026-01", "L1")} and out[("2025-12", "L1")]["totalPlanQty"] == 10.0)

    # Dong kho poCount 0 (nhom khong lenh) -> cong 0, khong thanh 1
    out = by(respond({"group_by": "line"}, [dict(rows[0], poCount=0.0)])["data"], "lineCode")
    check("(c) poCount 0 -> so lenh 0", out.get(("L1",), {}).get("orderCount") == 0)


# ---------------------------------------------------------------- (d) duong API
def case_api_paths():
    def api(name, p, check_code=200, expect_checks=None, expect_db=None, **kho):
        rows, checks, fetches, pcalls, notes = run(p, check_code=check_code, **kho)
        check("(d) %s -> duong API (1 luot du lieu) %r" % (name, rows if not isinstance(rows, list) else ""),
              isinstance(rows, list) and len(fetches) == 1 and PO_PATH in fetches[0][0])
        check("(d) %s -> khong so kho, khong ghi chu kho" % name,
              isinstance(rows, list) and all("poCount" not in r for r in rows)
              and not any("kho bản sao" in n[0] for n in notes) and not p.get("dw_source"))
        if expect_checks is not None:
            check("(d) %s -> %d luot kiem token (co %d)" % (name, expect_checks, len(checks)),
                  len(checks) == expect_checks)
        if expect_db is not None:
            check("(d) %s -> %s doc lenh tu kho" % (name, "co" if expect_db else "khong"), bool(pcalls) == expect_db)
        return rows

    tid, gb = "prod.stat.line", "line"
    api("khong token", splan(tid, gb, token=None), expect_checks=0, expect_db=False)
    api("token rong", splan(tid, gb, token="  "), expect_checks=0, expect_db=False)
    api("FAC01 (MES TEST)", splan(tid, gb, factory="FAC01"), expect_checks=0, expect_db=False)
    api("DJVN1 (MES TEST)", splan(tid, gb, factory="DJVN1"), expect_checks=0, expect_db=False)
    api("thang mo (2099-01)", splan(tid, gb, frm="2099-01-01", to="2099-01-31"), expect_checks=0, expect_db=False)
    api("thang hien tai chua qua", splan(tid, gb, frm=gio_vn.hom_nay().replace(day=1).isoformat(),
                                         to=gio_vn.hom_nay().isoformat()), expect_checks=0, expect_db=False)
    api("ban sao chua qua cuoi thang (08 + ban sao 31/08)", splan(tid, gb), snap="raw_tms_20260831",
        expect_db=False)
    api("thieu comment ban sao", splan(tid, gb), snap=None, expect_db=False)
    api("vat sang thang mo (08..09, ban sao 30/09)", splan(tid, gb, to="2026-09-05"), snap="raw_tms_20260930",
        expect_db=False)
    api("kho loi DwUnavailable", splan(tid, gb), fail=True)
    api("kho 0 dong", splan(tid, gb), rows=[], expect_db=True)
    api("kho NaN", splan(tid, gb), rows=[dict(DW_ROWS[0], plan_qty=Decimal("NaN"))], expect_db=True)
    api("token bi tu choi (601)", splan(tid, gb), check_code=601, expect_checks=1)
    api("kiem token 500", splan(tid, gb), check_code=500, expect_checks=1)
    for k, v in (("linePks", "FAC01-1"), ("modelId", "M1"), ("prodStatus", "COMPLETE"), ("processType", "ASSY"),
                 ("plantPks", "FAC01-6"), ("teamPks", "T1"), ("groupPks", "G1"), ("processPks", "P1")):
        api("tham so pham vi %s" % k, splan("prod.stat.line.model", ["line", "model"], extra={k: v}),
            expect_checks=0, expect_db=False)
    os.environ["MES_FACTORY_DEFAULT_PARAMS"] = json.dumps({"TMS": {"factoryPks": "FAC01-6", "linePks": "FAC01-2"}})
    try:
        api("linePks mac dinh nha may", splan(tid, gb), expect_checks=0, expect_db=False)
    finally:
        os.environ.pop("MES_FACTORY_DEFAULT_PARAMS", None)
    api("group_by kem prodStatus", splan("prod.stat.month.line", ["month", "line", "prodStatus"]),
        expect_checks=0, expect_db=False)
    api("group_by kem processType", splan("prod.stat.line.model", ["line", "processType"]), expect_checks=0,
        expect_db=False)
    api("group_by la (shift)", splan(tid, ["shift"]), expect_checks=0, expect_db=False)
    api("group_by date (kho khong mo theo ngay)", splan(tid, ["date"]), expect_checks=0, expect_db=False)
    pn = splan(tid, None)
    pn["group_by"] = None  # QueryBuilder dien group_by tu template -> xoa tay de thu ke hoach khong chieu nhom
    api("khong group_by", pn, expect_checks=0, expect_db=False)
    pq = splan(tid, gb)
    pq["action"] = "query"
    api("action query (liet ke lenh)", pq, expect_checks=0, expect_db=False)
    api("thieu from/to", splan(tid, gb, frm="", to=""), expect_checks=0, expect_db=False)
    api("from > to", splan(tid, gb, frm="2026-08-31", to="2026-08-01"), expect_checks=0, expect_db=False)
    api("template ngoai danh sach (prod.stat.month.line.status)",
        splan("prod.stat.month.line.status", ["month", "line", "prodStatus"]), expect_checks=0, expect_db=False)
    os.environ["DW_READ_ENABLED"] = "false"
    try:
        api("tat DW_READ_ENABLED", splan(tid, gb), expect_checks=0, expect_db=False)
    finally:
        os.environ["DW_READ_ENABLED"] = "true"


# ---------------------------------------------------------------- (e) so API giu nguyen
def case_api_numbers():
    p = splan("prod.stat.line", "line", token=None)
    rows, _, fetches, _, _ = run(p)
    out = by(respond(p, rows)["data"], "lineCode")
    l1, l2 = out.get(("L1",)) or {}, out.get(("L2",)) or {}
    # So lenh theo khoa lenh. B09d4b (doi co chu dich): tact = tong / so lenh CO tact, lenh thieu tact khong vao mau:
    # (30 + 60) / 2 = 45 (cong thuc cu tinh lenh thieu tact = 0 -> 30, keo trung binh xuong)
    check("(e) API line L1: 3 lenh, 160 / 145 / 3, tact 45.0 %r" % {k: l1.get(k) for k in (
        "orderCount", "totalPlanQty", "totalActualQty", "totalDefectQty", "avgTactTime")},
          l1.get("orderCount") == 3 and l1.get("totalPlanQty") == 160.0 and l1.get("totalActualQty") == 145.0
          and l1.get("totalDefectQty") == 3.0 and l1.get("avgTactTime") == 45.0)
    check("(e) API line L2: 1 lenh, tact 20.0, ten line tu API", l2.get("orderCount") == 1
          and l2.get("avgTactTime") == 20.0 and l2.get("lineName") == "Ten L2")
    check("(e) API line: trang thai van dem", l1.get("productionStatusCodes") == ["COMPLETE"])
    # Lenh trung khoa (API tra lap) van chi tinh mot lan
    dup = respond({"group_by": "line"}, API_ROWS + [API_ROWS[0]])["data"]
    check("(e) API lenh lap khoa -> khu trung nhu cu",
          by(dup, "lineCode")[("L1",)]["orderCount"] == 3 and by(dup, "lineCode")[("L1",)]["avgTactTime"] == 45.0)
    # Ban ghi khong co khoa lenh -> nhanh dem theo dong (cu): L1 3 dong, tact (30 + 60) / 2 (B09d4b)
    nokey = [{k: v for k, v in r.items() if k != "poId"} for r in API_ROWS]
    l1 = by(respond({"group_by": "line"}, nokey)["data"], "lineCode")[("L1",)]
    check("(e) API khong khoa lenh -> 3 lenh, tact 45.0 %r" % l1, l1["orderCount"] == 3 and l1["avgTactTime"] == 45.0
          and l1["totalPlanQty"] == 160.0)

    p = splan("prod.stat.line.model", ["line", "model"], token=None)
    rows, *_ = run(p)
    out = by(respond(p, rows)["data"], "lineCode", "modelCode")
    # Nhieu chieu: B09d4b tact = tong / so lenh co tact: L1 x M1 = 30 / 1 = 30 (cu: (30 + 0) / 2 = 15)
    check("(e) API line x model L1/M1: ke hoach 110, tact 30.0 %r" % (out.get(("L1", "M1")),),
          out.get(("L1", "M1"), {}).get("totalPlanQty") == 110.0 and out[("L1", "M1")]["avgTactTime"] == 30.0
          and out[("L1", "M2")]["avgTactTime"] == 60.0 and out[("L2", "M1")]["avgTactTime"] == 20.0)
    check("(e) API line x model: ten model tu API", out[("L1", "M1")].get("modelName") == "Ten M1")
    check("(e) API line x model: khong ro khoa noi bo", all(not any(str(k).startswith("__") for k in r)
                                                             for r in out.values()))
    p = splan("prod.achievement.line", "line", token=None)
    rows, *_ = run(p)
    out = by(respond(p, rows)["data"], "lineCode")
    check("(e) API ty le dat L2 = 44/40 = 110.0", out.get(("L2",), {}).get("plan_attainment_percent") == 110.0)
    # Dong tron API + kho (khong xay ra o duong that, chi de khoa phep tinh): tact chi chia so lenh API
    mix = API_ROWS + [{"planDate": "2026-08-03", "lineCode": "L2", "modelCode": "M1", "planQty": 1.0,
                       "actualQty": 1.0, "defectQty": 0.0, "poCount": 5.0}]
    l2 = by(respond({"group_by": "line"}, mix)["data"], "lineCode")[("L2",)]
    check("(e) tron: so lenh 1 + 5, tact chi tu lenh API %r" % l2, l2["orderCount"] == 6 and l2["avgTactTime"] == 20.0)


# ---------------------------------------------------------------- (f) ranh gio VN/UTC
def case_tz():
    rng = dw_reader.calendar_range_closed
    KHO.reset(snap="raw_tms_20261001")
    # 30/09 17:30 UTC = 01/10 00:30 VN -> thang 9 da qua
    got = _chay_dich_vu(rng("FAC01", date(2026, 9, 1), date(2026, 9, 30), datetime(2026, 9, 30, 17, 30,
                                                                                  tzinfo=timezone.utc)))
    check("(f) 30/09 17:30 UTC (= 01/10 00:30 VN) -> thang 9 dong", got is not None and got["snapshot"] == "01/10")
    got = _chay_dich_vu(rng("FAC01", date(2026, 9, 1), date(2026, 9, 30), datetime(2026, 9, 30, 16, 59,
                                                                                  tzinfo=timezone.utc)))
    check("(f) 30/09 16:59 UTC (= 23:59 VN) -> thang 9 con mo", got is None)
    got = _chay_dich_vu(rng("FAC01", date(2025, 12, 31), date(2026, 1, 1), datetime(2026, 2, 1, 0, 0, tzinfo=VN)))
    check("(f) 31/12..01/01 + ban sao 01/10 + gio 01/02 VN -> dong", got is not None and got["months"] == [
        "2025-12", "2026-01"])
    got = _chay_dich_vu(rng("FAC01", date(2025, 12, 31), date(2026, 1, 1),
                          datetime(2026, 1, 31, 16, 59, tzinfo=timezone.utc)))
    check("(f) 31/01 16:59 UTC (= 23:59 VN) -> thang 01 con mo", got is None)


# ---------------------------------------------------------------- whitelist / ban ghi khop template
def case_whitelist():
    wl = maa.DW_PO_TEMPLATES
    check("(b) danh sach dung 7 template ke hoach", wl == {
        "prod.stat.line", "prod.stat.line.model", "prod.stat.model", "prod.stat.month.line",
        "prod.achievement.line", "prod.achievement.month", "prod.achievement.month.line"})
    for tid in sorted(wl):
        t = TPLS.get(tid) or {}
        gb = t.get("group_by")
        gb = [gb] if isinstance(gb, str) else list(gb or [])
        check("(b) %s: nguon /productionOrder/search, group_by %r trong %r" % (tid, gb, sorted(maa.DW_PO_DIMS)),
              t.get("endpoint") == PO_PATH and t.get("action") == "statistic" and gb
              and all(g in maa.DW_PO_DIMS for g in gb))
    check("(b) prodStatus / processType / linePks / modelId la tham so pham vi",
          all(k in maa.DW_PO_SCOPE_PARAMS for k in ("prodStatus", "processType", "linePks", "modelId")))


# ---------------------------------------------------------------- (g) B09d1a
def case_one_call():
    src = textwrap.dedent(inspect.getsource(ss.SupplyService._dw_checked))
    calls = [n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.func.attr == "_read_dw"]
    check("(g) _dw_checked chi con mot loi goi _read_dw (co %d)" % len(calls), len(calls) == 1)
    if calls:
        args = [ast.unparse(a) for a in calls[0].args]
        check("(g) ... dung self._read_dw(code, month, read, period) %r" % args,
              args == ["code", "month", "read", "period"] and ast.unparse(calls[0].func) == "self._read_dw")
    seen = []

    async def rd(code, month, read=None, period=None):
        seen.append((code, month, read, period))
        return None

    async def tok(factory, token, month):
        return True

    svc = ss.SupplyService()
    svc._read_dw, svc._token_ok = rd, tok
    _chay_dich_vu(svc._dw_checked({"auth": {"mes_token": TOKEN}}, "DJVN", "2026-08"))
    check("(g) mac dinh: ma goc DJVN1, read/period None %r" % seen, seen == [("DJVN1", "2026-08", None, None)])


TPLS = {}


def main():
    TPLS.update({t["id"]: t for t in yaml.safe_load(open(os.path.join(
        os.path.dirname(__file__), "..", "app", "config", "templates.yaml"), encoding="utf-8"))["templates"]})
    mes_gateway.request = MES.request
    dw_reader._run = KHO.run
    try:
        env()
        case_sql()
        case_whitelist()
        case_dw_path()
        case_planner()
        case_api_paths()
        case_api_numbers()
        case_tz()
        case_one_call()
    finally:
        mes_gateway.request = REAL["request"]
        dw_reader._run = REAL["_run"]
        for k, v in SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
