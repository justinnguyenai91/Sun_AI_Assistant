# -*- coding: utf-8 -*-
"""B09c2b1 — "nhap xuat ton (kho) thang X": ky INVENTORY da dong doc kho (fact_stock_period), con lai API.

Chay `execute` THAT (khong stub _token_ok / _dw_checked / _fetch); chi thay mes_gateway.request va asyncpg.connect:
  (a) nhan dien cau: "nhap xuat ton", "xuat nhap ton", "bien dong ton"; "nhap kho" / "xuat kho" / "ton kho" thi khong
  (b) ky dong + token hop le + routing production -> so kho, 0 luot lay du lieu MES (chi 1 lan kiem token)
  (c) cot bang dung thu tu; Chenh lech chi hien khi co o khac 0; RETURN am giu nguyen; start_known false -> ghi chu
  (d) ky mo / khong token / MES TEST / kho loi / kho tat / kho rong -> API /stock-closing-report, gop theo material.code
  (e) API: ky da chot -> closingQty (+ gap khi khac 0); closingQty rong -> currentQty, ghi "ky chua chot"
  (f) "ton kho thang 8" giu bang cu (3 bao cao ton / fact_stock_month), khong dong vao fact_stock_period
  (g) token bi tu choi -> MesAuthError, khong tra so kho
Chay:  python tests/test_supply_inout.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw.
"""
import contextlib
import asyncio
import io
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402
from app.dw import check_api  # noqa: E402

fails = 0
total = 0


# BAI 54 v3 — ly do khai o file nay: run() goi thang SupplyService().execute, plan khong token = che do dich vu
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


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


ENV = ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READER_PASSWORD", "DW_READ_TIMEOUT_S", "MES_FACTORY_BASE_URLS")
SAVED = {k: os.environ.get(k) for k in ENV}
PROD_BASES = json.dumps({k: "http://mes-prod.gia" for k in ("TMS", "FAC01_PROD", "DJVN", "DJVN1_PROD")})
TOKEN = "tokB09c2b1-nguoi-hoi"
COLS = ["Mã vật tư", "Tên vật tư", "Tồn đầu kỳ", "Nhập kho", "Nhập khác", "Điều chỉnh tăng", "Xuất cho line",
        "Xuất khác", "Điều chỉnh giảm", "Tồn cuối kỳ"]


# ------------------------------------------------------------------ kho gia
def krow(code, name="", known=True, **kw):
    r = {"material_code": code, "material_name": name, "start_known": known}
    for c in dw_reader.STOCK_PERIOD_NUM:
        r[c] = Decimal(str(kw.get(c, 0)))
    return r


PERIOD = [{"start_utc": datetime(2026, 7, 31, 9, 3, 54), "end_utc": datetime(2026, 8, 31, 9, 0, 0),
           "start_vn": datetime(2026, 7, 31, 16, 3, 54), "end_vn": datetime(2026, 8, 31, 16, 0, 0)}]


class Kho:
    period = PERIOD
    rows = []
    fail = None
    sqls = []

    async def connect(self, dsn, **kw):
        if Kho.fail:
            raise Kho.fail
        return Conn()


class Conn:
    async def fetch(self, sql, *args):
        Kho.sqls.append(sql)
        if "core.dim_period" in sql:
            return list(Kho.period)
        if "core.fact_stock_period" in sql:
            return list(Kho.rows)
        if "core.fact_stock_month" in sql:
            return [{"material_code": "KM", "material_name": "ton thang", "scope": "warehouse", "unit": "PCS",
                     "closing_qty": 7}]
        return [("raw_tms_20260930",)]

    async def close(self):
        pass


REAL_CONNECT = dw_reader.asyncpg.connect
dw_reader.asyncpg.connect = Kho().connect


# ------------------------------------------------------------------ MES gia
def lab(code, name="", **kw):
    """Mot dong /stock-closing-report (theo NHAN)."""
    r = {"material": {"code": code, "name": name}, "labelNo": "L-" + code}
    for c in check_api.STOCK_PERIOD_COLS:
        r[c] = kw.get(c, 0.0)
    return r


class Mes:
    def reset(self, check_code=200, api_rows=None):
        self.check_code = check_code
        self.api_rows = api_rows or []
        self.checks = []
        self.fetches = []  # (path, params)

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        if (params or {}).get("size") == 1:
            self.checks.append(url)
            if self.check_code != 200:
                return mes_gateway.CachedResponse(self.check_code, json.dumps({"statusCode": "unauthorized"}))
            return mes_gateway.CachedResponse(200, json.dumps(
                {"data": [{"material": {"code": "X", "name": "x"}, "currentQty": 1}]}))
        path = url.split("/api/rest/v1", 1)[-1]
        self.fetches.append((path, dict(params or {})))
        if path == "/stock-closing-report/search":
            return mes_gateway.CachedResponse(200, json.dumps({"data": self.api_rows}))
        return mes_gateway.CachedResponse(200, json.dumps(
            {"data": [{"material": {"code": "API1", "name": "tu api"}, "currentQty": 5}]}))


MES = Mes()
REAL_REQUEST = mes_gateway.request
mes_gateway.request = MES.request


def env(enabled="true"):
    os.environ["DW_READ_ENABLED"] = enabled
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READER_PASSWORD"] = "Pw!b09c2b1"
    os.environ["MES_FACTORY_BASE_URLS"] = PROD_BASES
    os.environ.pop("DW_READ_TIMEOUT_S", None)


def plan(raw="nhập xuất tồn kho tháng 8/2026", factory="TMS", token=TOKEN, month="2026-08"):
    p = {"filters": {"factoryCode": factory, "from": month + "-01", "to": month + "-28"},
         "fixed_params": {"view": "stock"}, "raw_query": raw}
    if token is not None:
        p["auth"] = {"mes_token": token}
    return p


def run(p, kho_rows=None, period=PERIOD, kho_fail=None, check_code=200, api_rows=None):
    ss._token_cache.clear()
    dw_reader._period_cache.clear()
    Kho.rows, Kho.period, Kho.fail, Kho.sqls = kho_rows or [], period, kho_fail, []
    MES.reset(check_code, api_rows)
    data_notes.begin()
    try:
        out = _chay_dich_vu(ss.SupplyService().execute(p))
    except MesAuthError as e:
        out = e
    notes = " | ".join(vi for vi, _en in data_notes.snapshot()["notes"])
    return out, notes


def by(rows, code):
    for r in rows if isinstance(rows, list) else []:
        if r.get("Mã vật tư") == code:
            return r
    return None


def data_fetches():
    return [p for p, _q in MES.fetches]


KHO = [krow("K1", "Vat tu 1", month_start_qty=300, gr_to_wh=1050, except_gi=700, current_qty=650, closing_qty=650),
       krow("K2", "Vat tu 2", month_start_qty=10, except_gr=-12, gi_to_line=5, adj_increase=1, adj_decrease=2,
            current_qty=-8, closing_qty=34, gap_qty=42)]
API = [lab("A1", "Api 1", monthStartQty=1, grToWH=10, giToLine=4, currentQty=7, closingQty=7),
       lab("A1", "Api 1", grToWH=5, exceptGI=1, currentQty=4, closingQty=4),
       lab("A2", "Api 2", exceptGR=-3, currentQty=-3, closingQty=0, gap=3)]


def main():
    env()
    S = ss.SupplyService

    # (a) nhan dien cau
    for q in ("nhập xuất tồn kho tháng 8/2026", "nhap xuat ton thang 8", "xuất nhập tồn tháng 8",
              "nhập - xuất - tồn tháng 8", "nhập/xuất/tồn kho t8", "biến động tồn kho tháng 8", "bien dong ton t8"):
        check("(a) nhan: %r" % q, S._stock_inout(q))
    for q in ("nhập kho tháng 8", "xuất kho tháng 8", "tồn kho tháng 8/2026", "tồn trên line tháng 8",
              "nhập kho và tồn kho tháng 8", "xuất hàng tháng 8"):
        check("(a) khong nhan: %r" % q, not S._stock_inout(q))

    # (b)(c) ky dong + token + production -> kho
    out, notes = run(plan(), kho_rows=KHO)
    check("(b) tra bang tu kho (%r)" % (out,), by(out, "K1") is not None and by(out, "A1") is None)
    check("(b) 1 lan kiem token, 0 luot lay du lieu MES (%s)" % MES.fetches, len(MES.checks) == 1 and not MES.fetches)
    check("(b) doc fact_stock_period, khong doc fact_stock_month",
          any("fact_stock_period" in s for s in Kho.sqls) and not any("fact_stock_month" in s for s in Kho.sqls))
    k1, k2 = by(out, "K1"), by(out, "K2")
    if k1 and k2:
        check("(c) cot dung thu tu + Chenh lech + factoryCode (%s)" % list(k1),
              list(k1) == COLS + ["Chênh lệch", "factoryCode"])
        check("(c) so K1 dung", (k1["Tồn đầu kỳ"], k1["Nhập kho"], k1["Xuất khác"], k1["Tồn cuối kỳ"])
              == (300, 1050, 700, 650) and k1["Tên vật tư"] == "Vat tu 1")
        check("(c) Ton cuoi ky = closing_qty (khong phai current_qty) %r" % k2["Tồn cuối kỳ"], k2["Tồn cuối kỳ"] == 34)
        check("(c) Chenh lech = gap_qty", k2["Chênh lệch"] == 42 and k1["Chênh lệch"] == 0)
        check("(c) RETURN am giu nguyen (Nhap khac -12)", k2["Nhập khác"] == -12)
        check("(c) dieu chinh tang/giam", k2["Điều chỉnh tăng"] == 1 and k2["Điều chỉnh giảm"] == 2)
        check("(c) factoryCode = routing key", k1["factoryCode"] == "TMS")
        check("(c) sap Ton cuoi ky giam dan", out[0]["Mã vật tư"] == "K1")
    check("(c) ghi chu ky da dong + nguon kho + ban sao (%s)" % notes,
          "kỳ kho đã đóng" in notes and "kho FAC01" in notes and "30/09" in notes and "31/08/2026 16:00" in notes)
    check("(c) co gap -> ghi chu giai thich Chenh lech", "Chênh lệch" in notes)
    check("(c) start_known true -> khong ghi thieu ton dau ky", "không có tồn đầu kỳ" not in notes)

    # gap toan 0 -> an cot
    kho0 = [krow("K1", "Vat tu 1", gr_to_wh=5, current_qty=5, closing_qty=5)]
    out, notes = run(plan(), kho_rows=kho0)
    check("(c) gap toan 0 -> khong cot Chenh lech (%s)" % (list(out[0]) if out else out,),
          out and list(out[0]) == COLS + ["factoryCode"])
    check("(c) gap toan 0 -> ghi chu khong nhac Chenh lech", "Chênh lệch" not in notes)

    # start_known false
    out, notes = run(plan(), kho_rows=[krow("K1", known=False, gr_to_wh=5, current_qty=5, closing_qty=5),
                                       krow("K3", known=False, closing_qty=1, current_qty=1)])
    check("(c) start_known false -> ghi 'khong co ton dau ky trong kho' (%s)" % notes,
          "không có tồn đầu kỳ trong kho" in notes and "2 vật tư" in notes)

    # (d) duong API
    def api_case(tag, p, **kw):
        out, notes = run(p, api_rows=API, **kw)
        check("(d) %s -> bang tu API (%r)" % (tag, out), by(out, "A1") is not None and by(out, "K1") is None)
        check("(d) %s -> dung 1 bao cao /stock-closing-report (%s)" % (tag, MES.fetches),
              data_fetches() == ["/stock-closing-report/search"] and MES.fetches[0][1].get("month") == p[
                  "filters"]["from"][:7])
        return out, notes

    out, _ = api_case("ky mo (kho khong co ky dong)", plan(), kho_rows=KHO, period=[])
    check("(d) ky mo: van kiem token song song (1)", len(MES.checks) == 1)
    api_case("khong token", plan(token=None), kho_rows=KHO)
    check("(d) khong token: 0 kiem token", not MES.checks)
    api_case("MES TEST FAC01", plan(factory="FAC01"), kho_rows=KHO)
    check("(d) FAC01: 0 kiem token, 0 noi kho", not MES.checks and not Kho.sqls)
    api_case("kho loi ket noi", plan(), kho_rows=KHO, kho_fail=OSError("hong"))
    api_case("kho fact_stock_period rong", plan(), kho_rows=[])
    api_case("kho so hong", plan(), kho_rows=[dict(krow("K1"), closing_qty="x")])
    env("false")
    api_case("DW_READ_ENABLED=false", plan(), kho_rows=KHO)
    check("(d) kho tat: 0 kiem token", not MES.checks)
    env()

    # (e) API ky da chot: gop theo vat tu, closingQty, gap hien khi khac 0
    out, notes = run(plan(token=None), api_rows=API)
    a1, a2 = by(out, "A1"), by(out, "A2")
    check("(e) gop 2 nhan cung vat tu A1 (%r)" % (a1,), a1 and a1["Nhập kho"] == 15 and a1["Tồn cuối kỳ"] == 11
          and a1["Xuất cho line"] == 4 and a1["Xuất khác"] == 1 and a1["Tên vật tư"] == "Api 1")
    check("(e) A2 RETURN am giu nguyen, Ton cuoi ky = closingQty 0, gap 3", a2 and a2["Nhập khác"] == -3
          and a2["Tồn cuối kỳ"] == 0 and a2["Chênh lệch"] == 3)
    check("(e) cot API giong cot kho", a1 and list(a1) == COLS + ["Chênh lệch", "factoryCode"])
    check("(e) ghi chu nguon API + ton chot (%s)" % notes, "API MES" in notes and "closingQty" in notes
          and "chưa chốt" not in notes)
    api_nogap = [lab("A1", "Api 1", grToWH=5, currentQty=5, closingQty=5)]
    out, _ = run(plan(token=None), api_rows=api_nogap)
    check("(e) API gap 0 -> khong cot Chenh lech", out and "Chênh lệch" not in out[0])

    # API ky chua chot: closingQty rong -> currentQty
    api_open = [lab("A1", "Api 1", monthStartQty=2, grToWH=10, giToLine=3, currentQty=9, closingQty=0, gap=-9),
                lab("A2", "Api 2", grToWH=1, currentQty=1, closingQty=None, gap=None)]
    out, notes = run(plan(token=None, raw="nhập xuất tồn tháng 10/2026", month="2026-10"), api_rows=api_open)
    a1 = by(out, "A1")
    check("(e) ky mo: Ton cuoi ky = currentQty (%r)" % (a1,), a1 and a1["Tồn cuối kỳ"] == 9 and by(out, "A2")[
        "Tồn cuối kỳ"] == 1)
    check("(e) ky mo: khong cot Chenh lech (gap vo nghia khi chua chot)", a1 and "Chênh lệch" not in a1)
    check("(e) ky mo: ghi 'chua chot' + 'ton hien tai' (%s)" % notes, "chưa chốt" in notes and "tồn hiện tại" in notes)
    # thang hien tai ma MES co closingQty -> van dung closingQty, ghi chua chot
    cur = datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m")
    out, notes = run(plan(token=None, month=cur), api_rows=[lab("A1", grToWH=5, currentQty=5, closingQty=4, gap=-1)])
    check("(e) thang hien tai co closingQty -> dung closingQty", by(out, "A1") and by(out, "A1")["Tồn cuối kỳ"] == 4)
    check("(e) thang hien tai -> ghi chua chot (%s)" % notes, "chưa chốt" in notes)
    out, notes = run(plan(token=None), api_rows=[])
    check("(e) API rong -> bang rong, khong loi", out == [])

    # (f) ton kho thang 8 giu bang cu
    out, _ = run(plan(raw="tồn kho tháng 8/2026"), kho_rows=KHO)
    check("(f) ton kho + token + ky dong -> bang ton chot cu (fact_stock_month) %r" % (out,),
          by(out, "KM") is not None and "Tồn kho" in by(out, "KM") and "Nhập kho" not in by(out, "KM"))
    check("(f) ton kho khong doc fact_stock_period", not any("fact_stock_period" in s for s in Kho.sqls))
    out, _ = run(plan(raw="tồn kho tháng 8/2026", token=None), api_rows=API)
    check("(f) ton kho khong token -> 3 bao cao ton nhu cu (%s)" % data_fetches(),
          sorted(data_fetches()) == sorted(["/stock-closing-report/search", "/line-stock-report/search",
                                            "/supplier-stock-report/search"]))
    check("(f) ton kho khong token -> cot cu", out and "Tồn tại nhà máy" in out[0] and "Nhập kho" not in out[0])
    out, _ = run(plan(raw="nhập kho tháng 8/2026", token=None), api_rows=API)
    check("(f) 'nhap kho' -> bang ton cu", len(data_fetches()) == 3)

    # (g) token bi tu choi
    out, _ = run(plan(), kho_rows=KHO, check_code=401)
    check("(g) 401 -> MesAuthError, khong so kho", isinstance(out, MesAuthError))

    # cot dung chung check_api.STOCK_PERIOD_COLS
    cols = S._inout_cols()
    check("(h) cot API/kho lay tu check_api.STOCK_PERIOD_COLS",
          all(check_api.STOCK_PERIOD_COLS[a] == k for a, k, _l in cols) and len(cols) == 9
          and [l for _a, _k, l in cols] == COLS[2:] + ["Chênh lệch"])


try:
    main()
finally:
    dw_reader.asyncpg.connect = REAL_CONNECT
    mes_gateway.request = REAL_REQUEST
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

print("%d/%d ca dung" % (total - fails, total))
print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
