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
Chay:  python tests/test_b09c2b1_pha.py   (tu thu muc Backend).
"""
import asyncio
import io
import json
import os
import sys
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

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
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


def run(p, kho_rows=None, period=PERIOD, kho_fail=None, check_code=200, api_rows=None):
    ss._token_cache.clear()
    dw_reader._period_cache.clear()
    Kho.rows, Kho.period, Kho.fail, Kho.sqls, Kho.args = kho_rows or [], period, kho_fail, [], []
    MES.reset(check_code, api_rows)
    data_notes.begin()
    try:
        out = asyncio.run(ss.SupplyService().execute(p))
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
    for fac in ("FAC01", "DJVN1", "FAC01_TEST", "FAC01_CLOUD", "DJVN1_TEST", "XYZ", ""):
        out, _ = run(plan(factory=fac), kho_rows=KHO, api_rows=API)
        no_kho("routing %r + token" % fac, out)
        check("(G) routing %r: 0 lan kiem token MES prod (%s)" % (fac, MES.checks), not MES.checks)
        check("(G) routing %r: ra bang API" % fac, by(out, "A1") is not None)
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
    soft("(N) -0.0004 lam tron -> khong hien '-0.0' (%r)" % (json.dumps(k1, ensure_ascii=False),),
          k1 is not None and "-0.0" not in json.dumps(k1))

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
    out, _ = run(plan(), kho_rows=[krow("K1", closing_qty=1, current_qty=1), krow("K1", closing_qty=2, current_qty=2)])
    soft("(K) kho tra trung ma (hai ky cung end_utc) -> khong ra hai dong cung ma (%d dong)" % len(out or []),
          isinstance(out, list) and len([r for r in out if r["Mã vật tư"] == "K1"]) == 1)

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
    out, _ = run(plan(), kho_rows=[dict(krow("K1"), closing_qty=Decimal("NaN"))], api_rows=API)
    soft("(D) closing_qty NaN -> khong lo NaN ra bang (%r)" % out,
          isinstance(out, list) and not any(isinstance(v, float) and v != v for r in out for v in r.values()))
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
    print("INFO (M) ky mo closingQty mot phan: A2 Ton cuoi ky = %r (currentQty 9), ghi chu: %s"
          % (a2 and a2["Tồn cuối kỳ"], notes))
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
