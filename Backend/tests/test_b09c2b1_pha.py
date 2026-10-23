# -*- coding: utf-8 -*-
"""B09c2b1 — ca pha cua sun-tester (nhap/xuat/ton ky X).

Thay mes_gateway.request va asyncpg.connect (khong goi MES / Groq / sun_dw). Nhom:
  (G) gating: token TEST / routing test / token rong / sai / khong phai ASCII / ma la -> KHONG doc kho
  (R) regex _stock_inout qua execute (cau viet hoa) va truc tiep
  (P) cot Chenh lech: o rat nho, am, chi mot dong, +/- triet tieu khi gop nhan
  (N) so am, lam tron 3 chu so, -0.0
  (S) start_known NULL / tron
  (K) hai ky cung thang: kho tra trung ma vat tu
  (D) DwUnavailable / TimeoutError / loi la o stock_period -> roi ve API
  (M) thang ranh gioi 12 -> 01, ky mo co closingQty mot phan
  (C) hop dong cot: STOCK_PERIOD_COLS, STOCK_PERIOD_NUM, nhan bang
B09c2b3 bien cac ca "NEN SUA SAU" thanh ca chan va them: (R) NXT / "nhap xuat kho" + ontology -> view=stock,
(K) trung ma cong don, (N) khong "-0.0", (D) NaN/Infinity -> API, (M) ky mo chot mot phan, (E) giai thich
Chenh lech o API ky dong, (H) auth khong phai dict, (U) NFC o cua vao _analyze_impl.
Chay:  python tests/test_b09c2b1_pha.py   (tu thu muc Backend).
"""
import contextlib
import ast
import asyncio
import io
import json
import logging
import math
import os
import sys
import unicodedata
from datetime import datetime
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402
from app.dw import check_api  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def soft(name, cond):
    """Loi nho, khong chan B09c2b1 (NEN SUA SAU): in ra, khong tinh vao loi."""
    if not cond:
        print("NEN SUA SAU ", name)


ENV = ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READER_PASSWORD", "DW_READ_TIMEOUT_S", "MES_FACTORY_BASE_URLS")
SAVED = {k: os.environ.get(k) for k in ENV}
BASES = {k: "http://mes-prod.gia" for k in ("TMS", "FAC01_PROD", "DJVN", "DJVN1_PROD")}
BASES.update({k: "http://mes-test.gia" for k in ("FAC01", "DJVN1", "FAC01_TEST", "FAC01_CLOUD", "DJVN1_TEST")})
TOKEN = "tokPha-b09c2b1"


class _Log(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.records = []

    def emit(self, record):
        self.records.append(record)


LOG = _Log()
logging.getLogger(ss.__name__).addHandler(LOG)


def _nfc_at_entry():
    """B09c2b3 (g): khong import app.app (can ca bo env luc import) — doc AST: trong _analyze_impl, cau lenh
    ngay sau `user_input = body.get("input")` va kiem rong phai gan lai user_input = unicodedata.normalize("NFC")."""
    src = open(os.path.join(os.path.dirname(__file__), "..", "app", "app.py"), encoding="utf-8").read()
    fn = next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.AsyncFunctionDef) and n.name == "_analyze_impl")
    body = next(n for n in fn.body if isinstance(n, ast.Try)).body
    seen_read = False
    for st in body:
        seg = ast.get_source_segment(src, st) or ""
        if not seen_read:
            seen_read = 'user_input = body.get("input")' in seg
            continue
        if "user_input" in seg and 'normalize("NFC", user_input)' in seg:
            return True
        # Moi cau lenh khac dung user_input truoc khi chuan hoa = chuan hoa qua muon
        if "user_input" in seg and not seg.startswith("if not user_input"):
            return False
    return False


def krow(code, name="", known=True, **kw):
    r = {"material_code": code, "material_name": name, "start_known": known}
    for c in dw_reader.STOCK_PERIOD_NUM:
        v = kw.get(c, 0)
        r[c] = None if v is None else Decimal(str(v))
    return r


PERIOD = [{"start_utc": datetime(2026, 7, 31, 9, 3, 54), "end_utc": datetime(2026, 8, 31, 9, 0, 0),
           "start_vn": datetime(2026, 7, 31, 16, 3, 54), "end_vn": datetime(2026, 8, 31, 16, 0, 0)}]


class Kho:
    period = PERIOD
    rows = []
    fail = None
    sqls = []
    args = []


class Conn:
    async def fetch(self, sql, *args):
        Kho.sqls.append(sql)
        Kho.args.append(args)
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


async def fake_connect(dsn, **kw):
    if Kho.fail:
        raise Kho.fail
    return Conn()


def lab(code, name="", **kw):
    r = {"material": {"code": code, "name": name} if code is not None else None, "labelNo": "L-%s" % code}
    for c in check_api.STOCK_PERIOD_COLS:
        r[c] = kw.get(c, 0.0)
    return r


class Mes:
    def reset(self, check_code=200, api_rows=None):
        self.check_code = check_code
        self.api_rows = api_rows or []
        self.checks = []
        self.fetches = []
        self.auths = []

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        self.auths.append(str((headers or {}).get("Authorization") or ""))
        if (params or {}).get("size") == 1:
            self.checks.append(url)
            if self.check_code != 200:
                return mes_gateway.CachedResponse(self.check_code, json.dumps({"statusCode": "unauthorized"}))
            return mes_gateway.CachedResponse(200, json.dumps(
                {"data": [{"material": {"code": "X", "name": "x"}, "currentQty": 1}]}))
        path = url.split("/api/rest/v1", 1)[-1]
        self.fetches.append(path)
        if path == "/stock-closing-report/search":
            return mes_gateway.CachedResponse(200, json.dumps({"data": self.api_rows}))
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


MES = Mes()
REAL_CONNECT = dw_reader.asyncpg.connect
REAL_REQUEST = mes_gateway.request
REAL_STOCK_PERIOD = dw_reader.stock_period


def env():
    os.environ["DW_READ_ENABLED"] = "true"
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READER_PASSWORD"] = "Pw!pha"
    os.environ["MES_FACTORY_BASE_URLS"] = json.dumps(BASES)
    os.environ.pop("DW_READ_TIMEOUT_S", None)


def plan(raw="nhập xuất tồn kho tháng 8/2026", factory="TMS", token=TOKEN, month="2026-08", auth=None):
    p = {"filters": {"factoryCode": factory, "from": month + "-01", "to": month + "-28"},
         "fixed_params": {"view": "stock"}, "raw_query": raw}
    if auth is not None:
        p["auth"] = auth
    elif token is not None:
        p["auth"] = {"mes_token": token}
    return p


# BAI 54 v3 — ly do khai o file nay: goi thang SupplyService().execute, plan khong token = che do dich vu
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


def run(p, kho_rows=None, period=PERIOD, kho_fail=None, check_code=200, api_rows=None):
    ss._token_cache.clear()
    dw_reader._period_cache.clear()
    Kho.rows, Kho.period, Kho.fail, Kho.sqls, Kho.args = kho_rows or [], period, kho_fail, [], []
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


KHO = [krow("K1", "Vat tu 1", gr_to_wh=10, current_qty=10, closing_qty=10)]
API = [lab("A1", "Api 1", grToWH=5, currentQty=5, closingQty=5)]


def no_kho(tag, out):
    check("(G) %s: khong doc fact_stock_period (%s)" % (tag, Kho.sqls),
          not any("fact_stock_period" in s for s in Kho.sqls))
    check("(G) %s: khong co so kho trong bang (%r)" % (tag, out), by(out, "K1") is None)


def main():
    env()
    S = ss.SupplyService

    # ------------------------------------------------------------ (G) gating
    for fac in ("FAC01", "DJVN1", "FAC01_TEST", "FAC01_CLOUD", "DJVN1_TEST", "XYZ"):
        out, _ = run(plan(factory=fac), kho_rows=KHO, api_rows=API)
        no_kho("routing %r + token" % fac, out)
        check("(G) routing %r: 0 lan kiem token MES prod (%s)" % (fac, MES.checks), not MES.checks)
        check("(G) routing %r: ra bang API" % fac, by(out, "A1") is not None)
    # B10g: routing rong khong con mac dinh FAC01 (MES test) -> ThieuNhaMay de app hoi lai; 0 kho, 0 luot MES
    from app.adapters.errors import ThieuNhaMay
    try:
        out, _ = run(plan(factory=""), kho_rows=KHO, api_rows=API)
    except ThieuNhaMay as e:
        out = e
    check("(G) routing '' -> ThieuNhaMay (%r)" % type(out).__name__, isinstance(out, ThieuNhaMay))
    check("(G) routing '': 0 doc kho, 0 luot MES (%s, %s)" % (Kho.sqls, MES.auths),
          not Kho.sqls and not MES.checks and not MES.fetches and not MES.auths)
    for tag, auth in (("token rong", {"mes_token": ""}), ("chi 'Bearer '", {"mes_token": "Bearer "}),
                      ("khoang trang", {"mes_token": "   "}), ("token so", {"mes_token": 12345}),
                      ("token unicode", {"mes_token": "tôken-có-dấu"}),
                      ("auth None", None)):
        p = plan(auth=auth) if auth is not None else plan(token=None)
        out, _ = run(p, kho_rows=KHO, api_rows=API)
        no_kho(tag, out)
        check("(G) %s: 0 kiem token" % tag, not MES.checks)
    for code in (401, 403):
        out, _ = run(plan(), kho_rows=KHO, api_rows=API, check_code=code)
        check("(G) token sai %d -> MesAuthError, khong so kho (%r)" % (code, out), isinstance(out, MesAuthError))
    for code in (500, 502, 404):
        out, _ = run(plan(), kho_rows=KHO, api_rows=API, check_code=code)
        check("(G) kiem token %d -> khong tra so kho (%r)" % (code, out), by(out, "K1") is None)
    # routing viet thuong / DJVN prod -> doc kho dung ma goc
    out, _ = run(plan(factory="djvn"), kho_rows=KHO)
    check("(G) 'djvn' prod -> doc kho ma DJVN1 (%s)" % Kho.args,
          by(out, "K1") is not None and any(a[:1] == ("DJVN1",) for a in Kho.args if a))
    out, _ = run(plan(factory="FAC01_PROD"), kho_rows=KHO)
    check("(G) FAC01_PROD -> doc kho FAC01", by(out, "K1") is not None and ("FAC01", "2026-08") in Kho.args)

    # ------------------------------------------------------------ (R) regex
    for q in ("NHẬP XUẤT TỒN KHO THÁNG 8/2026", "Báo cáo Nhập, Xuất, Tồn tháng 8", "XUẤT-NHẬP-TỒN T8",
              "Biến Động Tồn Kho tháng 8"):
        out, _ = run(plan(raw=q, token=None), api_rows=API)
        a1 = by(out, "A1")
        check("(R) execute %r -> bang nhap/xuat/ton (%r)" % (q, a1), a1 is not None and "Nhập kho" in a1)
    for q in ("nhập xuất tồn", "xuất nhập tồn", "biến động tồn kho", "bien dong cua ton kho t8",
              "nhập xuất tồn kho tháng 12/2026", "nhập xuất tồn kho từ 31/12 đến 01/01"):
        check("(R) nhan %r" % q, S._stock_inout(q))
    for q in ("nhập kho tháng 8", "xuất kho", "xuất kho tháng 8 còn tồn bao nhiêu", "tồn kho tháng 8",
              "nhập kho, xuất kho tháng 8", "", "tồn kho sau khi nhập hàng", "biến động giá tháng 8",
              "stock in out august", "입출고 8월"):
        check("(R) khong nhan %r" % q, not S._stock_inout(q))
    for q in ("nhập kho tháng 8", "xuất kho tháng 8"):
        out, _ = run(plan(raw=q, token=None), api_rows=API)
        check("(R) execute %r -> bang ton cu 3 bao cao (%s)" % (q, MES.fetches), len(MES.fetches) == 3)
    # B09c2b3 (a): viet tat NXT va "nhap xuat kho" (khong chu ton)
    for q in ("NXT tháng 8/2026", "nxt t8", "báo cáo NXT", "nhập xuất kho tháng 8", "xuất nhập kho tháng 8",
              "Nhập/Xuất kho T8", "NHẬP XUẤT KHO THÁNG 8", "xuất, nhập kho tháng 8"):
        check("(R) B09c2b3 nhan %r" % q, S._stock_inout(q))
    for q in ("nhập kho, xuất kho tháng 8", "nhập kho tháng 8", "xuất kho", "mã NXT01 tháng 8", "nxtx",
              "xuất kho cho line, nhập kho lại"):
        check("(R) B09c2b3 khong nhan %r" % q, not S._stock_inout(q))
    for q in ("NXT tháng 8/2026", "nhập xuất kho tháng 8/2026"):
        out, _ = run(plan(raw=q, token=None), api_rows=API)
        a1 = by(out, "A1")
        check("(R) B09c2b3 execute %r -> bang nhap/xuat/ton, 1 bao cao (%s)" % (q, MES.fetches),
              a1 is not None and "Nhập kho" in a1 and len(MES.fetches) == 1)
    # Ontology: cau phai toi duoc view=stock (inventory -> supply.stock.default), khong chi regex o adapter
    from app.planner.decision_engine import DecisionEngine
    from app.planner.domain_registry import get_registry
    reg = get_registry()
    for q in ("NXT tháng 8/2026", "nxt tháng 8/2026", "nhập xuất kho tháng 8/2026", "xuất nhập kho tháng 8/2026",
              "nhập xuất tồn kho tháng 8/2026"):
        d = DecisionEngine().decide({"raw_query": q, "params": {"from": "2026-08-01", "to": "2026-08-31",
                                                                "factoryCode": "TMS"}})
        check("(R) B09c2b3 ontology %r -> inventory, view=stock (%s %s)" % (q, d.get("entity"), d.get("fixed_params")),
              reg.priority_entity(q) == "inventory" and d.get("entity") == "inventory"
              and (d.get("fixed_params") or {}).get("view") == "stock")
    for q, ent in (("nhập kho tháng 8/2026", "goods_receipt"), ("xuất kho tháng 8/2026", "goods_issue")):
        check("(R) B09c2b3 ontology %r van la %s (%s)" % (q, ent, reg.canonical_entity(q)),
              reg.canonical_entity(q) == ent and reg.priority_entity(q) is None)

    # ------------------------------------------------------------ (P) cot Chenh lech
    out, _ = run(plan(), kho_rows=[krow("K1", closing_qty=5, current_qty=5, gap_qty=0.0004)])
    check("(P) gap 0.0004 (lam tron = 0) -> an cot (%r)" % out, out and "Chênh lệch" not in out[0])
    out, notes = run(plan(), kho_rows=[krow("K1", closing_qty=5, current_qty=5.5, gap_qty=-0.5),
                                       krow("K2", closing_qty=1, current_qty=1)])
    check("(P) gap am -0.5 -> hien cot o MOI dong (%r)" % out,
          out and all("Chênh lệch" in r for r in out) and by(out, "K1")["Chênh lệch"] == -0.5
          and by(out, "K2")["Chênh lệch"] == 0)
    check("(P) co gap -> ghi chu giai thich", "Chênh lệch" in notes)
    out, _ = run(plan(token=None), api_rows=[lab("A1", closingQty=5, currentQty=2, gap=3),
                                              lab("A1", closingQty=0, currentQty=3, gap=-3)])
    check("(P) API gap +3/-3 cung vat tu -> gop 0 -> an cot (%r)" % out, out and "Chênh lệch" not in out[0])
    out, _ = run(plan(token=None), api_rows=[lab("A1", closingQty=5, currentQty=5, gap=None)])
    check("(P) API gap null -> an cot, khong loi", out and "Chênh lệch" not in out[0])
    out, _ = run(plan(token=None), api_rows=[lab("A1", closingQty=5, currentQty=5, gap="abc")])
    check("(P) API gap chuoi hong -> 0, khong loi", out and "Chênh lệch" not in out[0])

    # ------------------------------------------------------------ (N) so am / lam tron
    out, _ = run(plan(), kho_rows=[krow("K1", gi_to_line=-3, except_gr=-12, closing_qty=-2, current_qty=-2),
                                   krow("K2", closing_qty=4, current_qty=4)])
    k1 = by(out, "K1")
    check("(N) xuat am / nhap khac am / ton am giu nguyen (%r)" % k1,
          k1 and k1["Xuất cho line"] == -3 and k1["Nhập khác"] == -12 and k1["Tồn cuối kỳ"] == -2)
    check("(N) ton am xep cuoi", out and out[-1]["Mã vật tư"] == "K1")
    out, _ = run(plan(), kho_rows=[krow("K1", gr_to_wh="1234567.12351", closing_qty="0.33333333",
                                        current_qty="0.33333333", month_start_qty="2.0005")])
    k1 = by(out, "K1")
    check("(N) lam tron 3 chu so kho (%r)" % k1,
          k1 and k1["Nhập kho"] == 1234567.124 and k1["Tồn cuối kỳ"] == 0.333)
    out, _ = run(plan(token=None), api_rows=[lab("A1", grToWH=0.1, closingQty=0.1, currentQty=0.1),
                                              lab("A1", grToWH=0.2, closingQty=0.2, currentQty=0.2),
                                              lab("A1", grToWH=0.7, closingQty=0.7, currentQty=0.7)])
    a1 = by(out, "A1")
    check("(N) API gop 0.1+0.2+0.7 -> 1.0 (%r)" % a1, a1 and a1["Nhập kho"] == 1.0 and a1["Tồn cuối kỳ"] == 1.0)
    out, _ = run(plan(), kho_rows=[krow("K1", closing_qty="-0.0004", current_qty="-0.0004", gi_to_line="-0.0001")])
    k1 = by(out, "K1")
    check("(N) B09c2b3 (c) -0.0004 lam tron -> khong hien '-0.0' (%r)" % (json.dumps(k1, ensure_ascii=False),),
          k1 is not None and "-0.0" not in json.dumps(k1) and k1["Tồn cuối kỳ"] == 0.0)
    out, _ = run(plan(token=None), api_rows=[lab("A1", grToWH=-0.0002, closingQty=-0.0003, currentQty=-0.0003)])
    a1 = by(out, "A1")
    check("(N) B09c2b3 (c) API -0.0003 -> khong '-0.0' (%r)" % (a1,), a1 is not None and "-0.0" not in json.dumps(a1))

    # ------------------------------------------------------------ (S) start_known
    out, notes = run(plan(), kho_rows=[krow("K1", known=None, closing_qty=1, current_qty=1),
                                       krow("K2", known=True, closing_qty=2, current_qty=2),
                                       krow("K3", known=False, closing_qty=3, current_qty=3)])
    check("(S) NULL + false -> 2 vat tu khong ton dau ky (%s)" % notes, "2 vật tư" in notes)
    out, notes = run(plan(), kho_rows=[krow("", known=False, closing_qty=1, current_qty=1),
                                       krow("K2", known=True, closing_qty=2, current_qty=2)])
    check("(S) dong ma rong (bi bo) khong duoc dem vao canh bao (%s)" % notes, "không có tồn đầu kỳ" not in notes)

    # ------------------------------------------------------------ (K) hai ky cung thang
    period2 = PERIOD + [{"start_utc": datetime(2026, 8, 15), "end_utc": datetime(2026, 8, 20),
                         "start_vn": datetime(2026, 8, 15, 7), "end_vn": datetime(2026, 8, 20, 7)}]
    out, notes = run(plan(), period=period2, kho_rows=KHO)
    check("(K) hai ky dim_period -> lay dong dau (ORDER BY end DESC) (%s)" % notes, "31/08/2026 16:00" in notes)
    sql = dw_reader.SQL_STOCK_PERIOD
    check("(K) SQL chi lay ky ket thuc muon nhat", "max(end_utc)" in sql and "p.end_utc =" in sql)
    LOG.records.clear()
    out, notes = run(plan(), kho_rows=[krow("K1", "Vat tu 1", closing_qty=1, current_qty=1, gr_to_wh=4),
                                       krow("K1", "Vat tu 1", closing_qty=2, current_qty=2, gr_to_wh=6,
                                            known=False),
                                       krow("K2", closing_qty=5, current_qty=5)])
    k1 = by(out, "K1")
    check("(K) B09c2b3 (b) kho tra trung ma -> mot dong K1 (%d dong)" % len(out or []),
          isinstance(out, list) and len([r for r in out if r["Mã vật tư"] == "K1"]) == 1 and len(out) == 2)
    check("(K) B09c2b3 (b) trung ma -> cong don cac cot so (%r)" % k1,
          k1 is not None and k1["Tồn cuối kỳ"] == 3 and k1["Nhập kho"] == 10 and k1["Tên vật tư"] == "Vat tu 1")
    check("(K) B09c2b3 (b) ghi chu 'du lieu ky trung, da cong' (%s)" % notes,
          "dữ liệu kỳ trùng, đã cộng" in notes and "1 vật tư" in notes)
    check("(K) B09c2b3 (b) dem ton dau ky theo vat tu, khong theo dong (%s)" % notes,
          "cho 1 vật tư" in notes)
    check("(K) B09c2b3 (b) log WARNING trung ma (%s)" % [r.getMessage() for r in LOG.records],
          any(r.levelname == "WARNING" and "trung dong" in r.getMessage() and "K1" in r.getMessage()
              for r in LOG.records))
    out, notes = run(plan(), kho_rows=KHO)
    check("(K) B09c2b3 (b) khong trung -> khong ghi chu trung (%s)" % notes, "kỳ trùng" not in notes)

    # ------------------------------------------------------------ (D) DwUnavailable / loi la
    for tag, exc in (("DwUnavailable", dw_reader.DwUnavailable("x")), ("TimeoutError", asyncio.TimeoutError()),
                     ("RuntimeError", RuntimeError("bug")), ("KeyError", KeyError("closing_qty"))):
        async def boom(f, m, exc=exc):
            raise exc
        dw_reader.stock_period = boom
        try:
            out, _ = run(plan(), kho_rows=KHO, api_rows=API)
        finally:
            dw_reader.stock_period = REAL_STOCK_PERIOD
        check("(D) stock_period nem %s -> API (%r)" % (tag, out), by(out, "A1") is not None and by(out, "K1") is None)
    for tag, bad in (("NaN", Decimal("NaN")), ("Infinity", Decimal("Infinity")), ("-Infinity", Decimal("-Infinity"))):
        out, _ = run(plan(), kho_rows=[KHO[0], dict(krow("K2"), closing_qty=bad)], api_rows=API)
        check("(D) B09c2b3 (d) closing_qty %s -> roi ve API, khong so kho (%r)" % (tag, out),
              by(out, "A1") is not None and by(out, "K1") is None
              and not any(isinstance(v, float) and not math.isfinite(v) for r in out for v in r.values()))

        async def _one(bad=bad):
            Kho.rows, Kho.period, Kho.fail = [dict(krow("K2"), gr_to_wh=bad)], PERIOD, None
            return await dw_reader.stock_period("FAC01", "2026-08")
        try:
            asyncio.run(_one())
            raised = False
        except dw_reader.DwUnavailable:
            raised = True
        check("(D) B09c2b3 (d) stock_period gr_to_wh %s -> DwUnavailable" % tag, raised)
    out, _ = run(plan(), kho_rows=[krow("", closing_qty=1)], api_rows=API)
    check("(D) kho chi co ma rong -> API", by(out, "A1") is not None)

    # ------------------------------------------------------------ (M) thang ranh gioi / ky mo
    for m in ("2026-12", "2027-01"):
        out, notes = run(plan(token=None, month=m, raw="nhập xuất tồn tháng %s" % m), api_rows=API)
        check("(M) %s goi API month=%s" % (m, m), by(out, "A1") is not None)
    out, notes = run(plan(token=None, month="2027-01"), api_rows=API)
    check("(M) thang tuong lai 2027-01 -> ghi chua chot (%s)" % notes, "chưa chốt" in notes)
    out, notes = run(plan(token=None, month="2025-12"), api_rows=API)
    check("(M) 2025-12 da chot -> khong ghi chua chot (%s)" % notes, "chưa chốt" not in notes)
    mixed = [lab("A1", closingQty=5, currentQty=5), lab("A2", closingQty=0, currentQty=9)]
    out, notes = run(plan(token=None, month="2026-10"), api_rows=mixed)
    a2 = by(out, "A2")
    check("(M) B09c2b3 (f) ky mo closingQty mot phan: khong doi so (A2 Ton cuoi ky = %r)" % (a2 and a2["Tồn cuối kỳ"]),
          a2 is not None and a2["Tồn cuối kỳ"] == 0 and by(out, "A1")["Tồn cuối kỳ"] == 5)
    check("(M) B09c2b3 (f) ghi chu 'Ton cuoi ky 0 o dong chua chot = MES chua chot' (%s)" % notes,
          "Tồn cuối kỳ 0 ở dòng chưa chốt = MES chưa chốt" in notes and "1 vật tư" in notes)
    out, notes = run(plan(token=None, month="2026-10"), api_rows=[lab("A1", closingQty=5, currentQty=5)])
    check("(M) B09c2b3 (f) ky mo da chot het -> khong ghi chu chot mot phan (%s)" % notes,
          "dòng chưa chốt" not in notes)
    out, notes = run(plan(token=None, month="2025-12"), api_rows=mixed)
    check("(M) B09c2b3 (f) ky dong -> khong ghi chu ky mo (%s)" % notes, "dòng chưa chốt" not in notes)

    # ------------------------------------------------------------ (E) B09c2b3 (e) giai thich Chenh lech o API ky dong
    out, notes = run(plan(token=None, month="2025-12"),
                     api_rows=[lab("A1", closingQty=5, currentQty=4, gap=1), lab("A2", closingQty=3, currentQty=3)])
    check("(E) API ky dong co gap -> hien cot (%r)" % out, out and all("Chênh lệch" in r for r in out))
    check("(E) API ky dong co gap -> ghi chu giai thich nhu duong kho (%s)" % notes,
          "Cột Chênh lệch = tồn chốt − tồn tính theo nhập/xuất" in notes)
    out, notes = run(plan(token=None, month="2025-12"), api_rows=[lab("A1", closingQty=5, currentQty=5)])
    check("(E) API ky dong khong gap -> khong giai thich (%s)" % notes, "Chênh lệch" not in notes)

    # ------------------------------------------------------------ (H) B09c2b3 (h) auth la chuoi
    for tag, auth in (("chuoi", "tokChuoi-b09c2b3"), ("list", ["tokList-b09c2b3"]), ("so", 7)):
        try:
            out, _ = run(plan(auth=auth), kho_rows=KHO, api_rows=API)
        except AttributeError as e:
            out = e
        check("(H) auth %s -> khong AttributeError, ra bang API (%r)" % (tag, out),
              isinstance(out, list) and by(out, "A1") is not None)
        no_kho("auth %s" % tag, out)
        check("(H) auth %s -> 0 kiem token, khong gui chuoi auth lam token (%s)" % (tag, MES.auths),
              not MES.checks and MES.auths and not any("b09c2b3" in a for a in MES.auths))

    # ------------------------------------------------------------ (U) B09c2b3 (g) NFC o cua vao
    nfd = unicodedata.normalize("NFD", "nhập xuất tồn kho tháng 8/2026")
    check("(U) chuoi NFD khac NFC (tien de ca thu)", nfd != unicodedata.normalize("NFC", nfd))
    check("(U) NFD truot regex -> ly do phai chuan hoa", not S._stock_inout(nfd))
    check("(U) sau NFC -> nhan", S._stock_inout(unicodedata.normalize("NFC", nfd)))
    check("(U) _analyze_impl chuan hoa NFC user_input ngay sau khi doc body", _nfc_at_entry())
    out, _ = run(plan(token=None), api_rows=[lab(None, closingQty=5), lab("", closingQty=5)])
    check("(M) API material null / ma rong -> bo, bang rong (%r)" % out, out == [])

    # ------------------------------------------------------------ (C) hop dong cot
    check("(C) STOCK_PERIOD_NUM == gia tri STOCK_PERIOD_COLS (cung thu tu)",
          tuple(check_api.STOCK_PERIOD_COLS.values()) == dw_reader.STOCK_PERIOD_NUM)
    check("(C) SQL_STOCK_PERIOD chon du 10 cot", all("p.%s" % c in dw_reader.SQL_STOCK_PERIOD
                                                     for c in dw_reader.STOCK_PERIOD_NUM))
    labels = [l for _a, _k, l in S._inout_cols()]
    check("(C) 9 nhan khong trung (%s)" % labels, len(set(labels)) == 9)


try:
    dw_reader.asyncpg.connect = fake_connect
    mes_gateway.request = MES.request
    main()
finally:
    dw_reader.asyncpg.connect = REAL_CONNECT
    mes_gateway.request = REAL_REQUEST
    dw_reader.stock_period = REAL_STOCK_PERIOD
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

print("%d/%d ca dung" % (total - fails, total))
print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
