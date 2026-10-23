# -*- coding: utf-8 -*-
"""B10d — kiem thu doc lap: co pha dieu kien "chi routing key production doc kho".

Chay `execute` / `_token_ok` that; chi thay mes_gateway.request va dw_reader.closed_period / stock_month.
  (1) routing key co khoang trang / chu thuong / tron hoa-thuong
  (2) thieu factoryCode -> ThieuNhaMay (B10g: hoi lai, khong mac dinh FAC01 = MES test), 0 luot MES, khong doc kho
  (3) ma la / gan giong ma prod / ky tu Cyrillic / rong
  (4) TMS nhung MES_FACTORY_BASE_URLS khong co TMS (hoac JSON hong): KHONG duoc kiem token voi base mac dinh
      (EXTERNAL_API_BASE_URL = MES test) roi tra so kho production
  (5) token dat o FAC01_PROD: TMS (cung tunnel) kiem lai 1 lan, khong vo; khong mo DJVN
  (6) DJVN / DJVN1_PROD doc kho bang DJVN1, khong bao gio FAC01
Khong goi Groq / MES / sun_dw.
"""
import contextlib
import asyncio
import io
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters.errors import ThieuNhaMay  # noqa: E402

fails = 0
total = 0


# BAI 54 v3 — ly do khai o file nay: goi thang adapter / dw_reader / service (khong qua /analyze, file khong co ca /analyze), plan khong token = che do dich vu, token trong plan van thang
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


ENV_KEYS = ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READER_PASSWORD", "DW_READ_TIMEOUT_S",
            "MES_FACTORY_BASE_URLS", "MES_FACTORY_DEFAULT_PARAMS", "EXTERNAL_API_BASE_URL", "EXTERNAL_API_PREFIX")
SAVED = {k: os.environ.get(k) for k in ENV_KEYS}
TOKEN = "tokKiemThu-B10d-55"

PROD_TMS = "http://172.17.0.1:19083"
PROD_DJVN = "http://172.17.0.1:19084"
TEST_FAC = "http://113.test:9082"
TEST_DJVN = "http://113.test:9083"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "DJVN": PROD_DJVN, "DJVN1_PROD": PROD_DJVN,
         "FAC01": TEST_FAC, "FAC01_TEST": TEST_FAC, "FAC01_CLOUD": TEST_FAC,
         "DJVN1": TEST_DJVN, "DJVN1_TEST": TEST_DJVN, "DJVN1_CLOUD": TEST_DJVN}
ROW_OK = {"material": {"code": "M1", "name": "m1"}, "currentQty": 1}


class Mes:
    def __init__(self):
        self.reset()

    def reset(self, code=200):
        self.code = code
        self.checks = []
        self.fetches = []

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        if url.endswith(ss.TOKEN_CHECK_PATH) and (params or {}).get("size") == 1:
            self.checks.append((url, dict(params or {})))
            body = json.dumps({"data": [ROW_OK]} if self.code == 200 else {"statusCode": "x"})
            return mes_gateway.CachedResponse(self.code, body)
        self.fetches.append(url)
        return mes_gateway.CachedResponse(200, json.dumps(
            {"data": [{"material": {"code": "API1", "name": "tu api"}, "currentQty": 5}]}))


class Kho:
    asked = []

    @staticmethod
    async def closed_period(factory, month):
        Kho.asked.append(("ky", factory, month))
        return {"start_vn": datetime(2026, 11, 30, 16, 0), "end_vn": datetime(2026, 12, 31, 16, 0)}

    @staticmethod
    async def stock_month(factory, month):
        Kho.asked.append(("ton", factory, month))
        return {"rows": [{"material_code": "K", "material_name": "Kho", "scope": "warehouse", "unit": "PCS",
                          "closing_qty": 3.0}], "snapshot": "01/01"}


MES = Mes()
REAL = {"request": mes_gateway.request, "closed_period": dw_reader.closed_period,
        "stock_month": dw_reader.stock_month}


def env(bases=BASES, external=TEST_FAC):
    os.environ["DW_READ_ENABLED"] = "true"
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READER_PASSWORD"] = "Pw!kt"
    os.environ.pop("DW_READ_TIMEOUT_S", None)
    os.environ.pop("MES_FACTORY_DEFAULT_PARAMS", None)
    if bases is None:
        os.environ.pop("MES_FACTORY_BASE_URLS", None)
    elif isinstance(bases, str):
        os.environ["MES_FACTORY_BASE_URLS"] = bases
    else:
        os.environ["MES_FACTORY_BASE_URLS"] = json.dumps(bases)
    os.environ["EXTERNAL_API_BASE_URL"] = external
    os.environ["EXTERNAL_API_PREFIX"] = "/api/rest/v1"


def plan(factory="__none__", month_from="2026-12-01", token=TOKEN):
    f = {"from": month_from}
    if factory != "__none__":
        f["factoryCode"] = factory
    return {"filters": f, "fixed_params": {"view": "stock"}, "raw_query": "tồn kho tháng 12",
            "auth": {"mes_token": token}}


def run(p, code=200, clear=True):
    if clear:
        ss._token_cache.clear()
    MES.reset(code)
    Kho.asked = []
    data_notes.begin()
    try:
        rows = _chay_dich_vu(ss.SupplyService().execute(p))
    except Exception as e:  # noqa: BLE001
        rows = e
    return rows, MES.checks, MES.fetches, Kho.asked


def from_dw(rows):
    return isinstance(rows, list) and any(r.get("Mã vật tư") == "K" for r in rows)


def case_spaces():
    env()
    for key, code, base in ((" tms ", "FAC01", PROD_TMS), ("Tms", "FAC01", PROD_TMS),
                            ("\tdjvn1_prod\n", "DJVN1", PROD_DJVN), ("fac01_PROD", "FAC01", PROD_TMS)):
        rows, chk, fet, asked = run(plan(key))
        check("(1) %r -> 1 lan kiem qua %s (%s)" % (key, base, [c[0] for c in chk]),
              len(chk) == 1 and chk[0][0].startswith(base))
        check("(1) %r -> factoryCode gui MES = %s" % (key, code), chk and chk[0][1].get("factoryCode") == code)
        check("(1) %r -> doc kho bang %s (%s)" % (key, code, asked),
              asked and all(a[1] == code for a in asked))
        check("(1) %r -> bang tu kho, 0 _fetch" % key, from_dw(rows) and not fet)
        check("(1) %r -> khoa cache viet hoa, khong khoang trang (%s)" % (key, [k[1] for k in ss._token_cache]),
              [k[1] for k in ss._token_cache] == [key.strip().upper()])
    # test key viet thuong / co khoang trang -> van la test
    for key in (" fac01 ", "Djvn1_Cloud", "fac01_test"):
        rows, chk, fet, asked = run(plan(key))
        check("(1) %r (test) -> 0 kiem token, 0 doc kho, 3 _fetch" % key, not chk and not asked and len(fet) == 3)


def case_missing():
    env()
    for p in (plan(), plan(""), plan(None)):
        rows, chk, fet, asked = run(p)
        # B10g: truoc day mac dinh FAC01 (MES test) -> API; nay phai hoi lai nha may, khong goi MES nao
        check("(2) thieu factoryCode %r -> ThieuNhaMay: 0 kiem, 0 kho, 0 API (%r,%d,%s,%d)"
              % (p["filters"].get("factoryCode", "<khong co>"), type(rows).__name__, len(chk), asked, len(fet)),
              isinstance(rows, ThieuNhaMay) and not chk and not asked and not fet)


def case_strange():
    env()
    for key in ("FAC02", "TMS2", "TMS_PROD", "DJVN1_PRODX", "DJVN_PROD", "PROD", "ТМS", "T M S", "tms;drop",
                "-1", "0", "토큰", "Nhà máy TMS"):
        rows, chk, fet, asked = run(plan(key))
        check("(3) ma la %r -> 0 kiem token, 0 doc kho (%d, %s)" % (key, len(chk), asked), not chk and not asked)
        out = _chay_dich_vu(ss.SupplyService()._token_ok(key, TOKEN, "2026-12"))
        check("(3) _token_ok(%r) -> False, khong cache" % key, out is False and not ss._token_cache)
    # factoryCode khong phai chuoi (so / list) = thieu nha may (B10g): ThieuNhaMay, khong doc kho, 0 luot MES
    for key in (123, ["TMS"]):
        rows, chk, fet, asked = run(plan(key))
        check("(3) factoryCode %r -> ThieuNhaMay, khong doc kho, 0 MES (%r)" % (key, type(rows).__name__),
              isinstance(rows, ThieuNhaMay) and not asked and not chk and not fet)


def case_missing_url():
    """TMS khong co trong MES_FACTORY_BASE_URLS -> _url roi ve EXTERNAL_API_BASE_URL (tren prod = MES TEST 9082).
    Neu van kiem token o do roi tra so kho production thi token MES test mo duoc so production — dung loi B10d sua."""
    no_tms = {k: v for k, v in BASES.items() if k not in ("TMS",)}
    for label, bases in (("thieu khoa TMS", no_tms), ("MES_FACTORY_BASE_URLS JSON hong", "{khong phai json"),
                         ("MES_FACTORY_BASE_URLS khong dat", None)):
        env(bases=bases, external=TEST_FAC)
        rows, chk, fet, asked = run(plan("TMS"))
        test_checked = [c[0] for c in chk if not c[0].startswith(PROD_TMS)]
        check("(4) %s: khong kiem token voi base khong phai production (%s)" % (label, test_checked),
              not test_checked)
        check("(4) %s: khong tra so kho production khi chua kiem token voi MES production" % label,
              not from_dw(rows) or (chk and all(c[0].startswith(PROD_TMS) for c in chk)))


def case_cache_prod_alias():
    env()
    ss._token_cache.clear()
    rows, chk, _, _ = run(plan("FAC01_PROD"), clear=False)
    check("(5) FAC01_PROD dat -> doc kho", from_dw(rows) and len(chk) == 1)
    rows, chk, fet, asked = run(plan("TMS"), clear=False)
    check("(5) TMS sau FAC01_PROD: kiem lai 1 lan (khoa rieng) va doc kho (%d)" % len(chk),
          len(chk) == 1 and chk[0][0].startswith(PROD_TMS) and from_dw(rows))
    rows, chk, fet, asked = run(plan("TMS"), code=403, clear=False)
    check("(5) TMS lan hai trong 10 phut: 0 luot MES du MES gio tra 403", not chk and from_dw(rows))
    rows, chk, fet, asked = run(plan("DJVN1_PROD"), code=403, clear=False)
    check("(5) dat o FAC01_PROD/TMS khong mo DJVN1_PROD: kiem lai, bi tu choi (%r)" % type(rows).__name__,
          len(chk) == 1 and isinstance(rows, ss.MesAuthError))
    rows, chk, fet, asked = run(plan("FAC01"), clear=False)
    check("(5) dat o TMS -> FAC01 (test) van di API, 0 kiem, 0 kho", not chk and not asked and len(fet) == 3)


def case_djvn():
    env()
    for key in ("DJVN", "DJVN1_PROD", "djvn"):
        rows, chk, fet, asked = run(plan(key))
        check("(6) %s -> kho DJVN1 (%s)" % (key, asked), asked and {a[1] for a in asked} == {"DJVN1"})
        check("(6) %s -> kiem qua tunnel 19084, factoryCode DJVN1" % key,
              len(chk) == 1 and chk[0][0].startswith(PROD_DJVN) and chk[0][1].get("factoryCode") == "DJVN1")
        # B10g: routing_key_bat_buoc chuan hoa strip().upper() -> "djvn" thanh "DJVN"
        check("(6) %s -> cot factoryCode = routing key viet hoa" % key,
              from_dw(rows) and all(r.get("factoryCode") == key.strip().upper() for r in rows))
        notes = [w for w in data_notes.warnings(True, False) if "closing_qty" in w]
        check("(6) %s -> ghi chu 'kho DJVN1 (MES production)'" % key,
              notes and "Nguồn: kho DJVN1 (MES production)" in notes[0])
    # ranh gioi nam: thang 12 -> thang 1, ma prod
    rows, chk, fet, asked = run(plan("DJVN", month_from="2027-01-01"))
    check("(6) DJVN thang 01/2027 -> hoi kho thang 2027-01", asked and all(a[2] == "2027-01" for a in asked))


def main():
    mes_gateway.request = MES.request
    dw_reader.closed_period = Kho.closed_period
    dw_reader.stock_month = Kho.stock_month
    try:
        case_spaces()
        case_missing()
        case_strange()
        case_missing_url()
        case_cache_prod_alias()
        case_djvn()
    finally:
        mes_gateway.request = REAL["request"]
        dw_reader.closed_period = REAL["closed_period"]
        dw_reader.stock_month = REAL["stock_month"]
        ss._token_cache.clear()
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
