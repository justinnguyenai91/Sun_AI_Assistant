# -*- coding: utf-8 -*-
"""BAI 54 vong 4 (TESTER): ca pha cho "khai bao nguoi hoi la nguon DUY NHAT" + "MOT ham dung header MES".

KHONG dung helper `_khai_theo_loi_goi` (doc cr_frame.f_locals). Moi ca KHAI TUONG MINH bang auth_plan.nguoi_hoi /
dich_vu, hoac di that qua /analyze (TestClient) voi context.mesToken.

  E  e2e cau chat -> /analyze -> MES gia ghi header: OEE (vi/en/ko), kho wh (vi/en), cung ung supply (vi/en),
     doc kho dw_reader (_token_ok, vi/en); token A, B lien tiep (cache khong lan), khong token, token hong,
     ten khoa mes_token / externalApiToken / "Bearer " / co khoang trang, hai nguoi song song (host tach A / B).
  R  replay plan that (bat tu e2e) vao execute() cua tung service kem plan["auth"] mồi nhu (decoy): moi trang thai.
  S  luong phu khong nuot ChuaKhai / TronNguoiHoi (lich_hom_nay, _attach_real_oee, _token_ok); ghi nhan TokenHong
     o _attach_real_oee (xem bao cao).
  Q  quet AST/ten: khong ai doc plan["auth"]["mes_token"]; Authorization chi o auth_plan.authorization.
  M  dot bien (ban chep trong mkdtemp): service tu dung header (OEE / WH / SUPPLY), plan thang khai bao, token
     tham so thang khai bao, nuot loi, cache khoa khong theo token.
Chay: cd Backend && ../.venv/bin/python tests/test_bai54_v4_tester.py
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import ast
import copy
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("BAI54V4T_CAY") or BACKEND
CON = bool(os.environ.get("BAI54V4T_CAY"))

A = "NGUOIA-gia-b54v4t-q1w2e3r4t5"
B = "NGUOIB-gia-b54v4t-y6u7i8o9p0"
SVC = "DICHVU-gia-b54v4t-a9s8d7f6g5"
DECOY = "MOI-TRONG-PLAN-gia-b54v4t-zzzz"
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE",
        "EXTERNAL_API_PREFIX", "MES_MAX_CONCURRENCY"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-b54v4t", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "false", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b54v4t:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
    "PROD_TABLE_REAL_OEE": "true",
})
sys.path.insert(0, CAY)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

fails = 0
total = 0
SAI_TEN = []


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        SAI_TEN.append(name)
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:300],))


CAP = []


async def _handler(req):
    CAP.append({"host": req.url.host, "path": req.url.path, "auth": req.headers.get("authorization")})
    return httpx.Response(200, json={"data": {"content": [{"itemCode": "X", "qty": 1}], "totalPages": 1,
                                              "totalElements": 1}})


_Goc = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                 "transport": httpx.MockTransport(_handler)})

from app.adapters import auth_plan, dw_reader, mes_gateway, mes_token, oee_service, supply_service, wh_service  # noqa: E402
from app.adapters.mes_api_adapter import ApiDataAdapter  # noqa: E402

CK = auth_plan.ChuaKhaiNguoiHoi
TRON = auth_plan.TronNguoiHoi
HONG = mes_token.TokenHong
DN = auth_plan.CanDangNhapMes  # B111: luot hoi khong token -> can dang nhap MES, 0 luot MES
BA, BB, BS, BD = "Bearer " + A, "Bearer " + B, "Bearer " + SVC, "Bearer " + DECOY


def reset(giu_cache=False):
    CAP.clear()
    if not giu_cache:
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        supply_service._token_cache.clear()
        if oee_service._service is not None:
            oee_service._service._cache.clear()


def auths():
    return [c["auth"] for c in CAP]


def chay(coro_fn, khai):
    """khai: ("chua",) | ("yeu_cau", ctx) | ("dich_vu",) — TUONG MINH, khong doc frame."""
    async def _g():
        if khai[0] == "chua":
            return await coro_fn()
        if khai[0] == "dich_vu":
            with auth_plan.dich_vu("kiem_thu: test_bai54_v4_tester"):
                return await coro_fn()
        with auth_plan.nguoi_hoi(khai[1]):
            return await coro_fn()
    try:
        return asyncio.run(_g()), None
    except Exception as e:  # noqa: BLE001
        return None, e


# ======================================================================= E. e2e /analyze
from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402


class _Ctx:
    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return {}

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


async def _cam(payload, timeout):
    raise RuntimeError("b54v4t: khong Groq")


async def _intent(query):
    return {"intent": "statistic", "source": "b54v4t"}


async def _none(**kw):
    return None


async def _pt(**kw):
    return "nhan xet gia"


groq_keys.has_keys = lambda: True
groq_keys.chat_async = _cam
appmod.intent_parser.parse = _intent
synthesis.generate_analysis = _pt
appmod.context_manager = _Ctx()
history.record_exchange = _none
llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"

PLANS = {"oee": [], "wh": [], "supply": []}


def _spy(mod, getter, ten):
    svc = getattr(mod, getter)()
    goc = type(svc).execute

    async def ex(self, plan):
        PLANS[ten].append(copy.deepcopy(plan))
        return await goc(self, plan)
    type(svc).execute = ex


_spy(oee_service, "get_oee_service", "oee")
_spy(wh_service, "get_wh_service", "wh")
_spy(supply_service, "get_supply_service", "supply")

client = TestClient(appmod.app, raise_server_exceptions=False)
HDR = {"Authorization": "Bearer " + os.environ["API_KEYS"]}
HOST = {"TMS": "mes-a.invalid", "DJVN": "mes-b.invalid"}


def hoi(cau, locale, fc, them):
    ctx = {"locale": locale, "factoryCode": fc}
    ctx.update(them)
    # B111-t1: token do noi goi dat trong them; them rong = co y khong token
    r = goi_analyze(client, "/analyze", khong_token=True, json={"input": cau, "context": ctx}, headers=HDR)
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


# (dich vu, cau, locale, duong dan MES chung to dung dich vu do)
DV = {
    "OEE": [("OEE theo line {fc} hôm qua", "vi"), ("OEE by line yesterday", "en"), ("어제 OEE 라인별", "ko")],
    "WH": [("nhập kho hôm qua", "vi"), ("xuất kho hôm qua", "vi"), ("goods receipt yesterday {fc}", "en"),
           ("incoming goods receipt list yesterday", "en")],
    "SUPPLY": [("tồn kho hiện tại", "vi"), ("cân đối vật tư tuần này", "vi"), ("inventory by line now", "en")],
}
DAU = {"OEE": ("/production/search-v2",), "WH": ("/gr/purchase/search", "/gi/shipping/search"),
       "SUPPLY": ("/line-stock-report/search", "/demand/detail/search-v2")}


def co_dau(dv):
    return any(c["path"].endswith(DAU[dv]) for c in CAP)


def khac(them_a):
    return them_a


for fc in ("TMS", "DJVN"):
    for dv, cau_ds in DV.items():
        for cau, loc in cau_ds:
            cau = cau.format(fc=fc)
            n = "E %s %s %s | %s" % (dv, loc, fc, cau[:26])
            # A -> moi luot A
            reset()
            code, _ = hoi(cau, loc, fc, {"mesToken": A})
            check(n + ": token A -> moi luot A, dung host, co luot cua dich vu", code == 200 and CAP and co_dau(dv)
                  and all(c["auth"] == BA and c["host"] == HOST[fc] for c in CAP), (code, set(auths()), len(CAP)))
            # B ngay sau A, KHONG xoa cache -> khong luot nao mang A; B phai co luot mang B (khong an cache cua A)
            CAP.clear()
            code, _ = hoi(cau, loc, fc, {"mesToken": B})
            check(n + ": B ngay sau A (giu cache) -> chi B, khong A, co luot MES",
                  code == 200 and CAP and BA not in auths() and all(a == BB for a in auths()), (code, set(auths())))
            # B111: khong token ngay sau B -> can dang nhap MES, 0 luot MES (truoc B111: chi token dich vu). Ly do: luat
            # B1 - luot HTTP khong token cua nguoi hoi thi khong goi MES, khong dung token dich vu, khong an cache cua B.
            CAP.clear()
            code, b = hoi(cau, loc, fc, {})
            check(n + ": khong token sau B -> mes_login_required, 0 luot MES (khong B, khong dich vu)",
                  code == 200 and b.get("error") == "mes_login_required" and not CAP, (code, b.get("error"), set(auths())))
            CAP.clear()
            code, b = hoi(cau, loc, fc, {"mesToken": ""})
            check(n + ": mesToken rong -> mes_login_required, 0 luot MES (B111: rong = khong token, khong dich vu)",
                  code == 200 and b.get("error") == "mes_login_required" and not CAP, (code, b.get("error"), set(auths())))
            # khong token roi A -> A
            CAP.clear()
            code, _ = hoi(cau, loc, fc, {"mesToken": A})
            check(n + ": A sau luot khong token -> khong luot nao mang token dich vu (cache A hop le)", code == 200 and all(a == BA for a in auths()),
                  (code, set(auths())))
            # hong
            for hong in ("x​y", "a b", "tok\nen"):
                CAP.clear()
                code, b = hoi(cau, loc, fc, {"mesToken": hong})
                check(n + ": token hong %r -> no_permission, 0 luot" % hong[:6],
                      b.get("error") == "no_permission" and not CAP, (code, b.get("error"), set(auths())))

# ten khoa va dinh dang token (OEE / WH / SUPPLY, TMS)
for dv, (cau, loc) in (("OEE", DV["OEE"][0]), ("WH", DV["WH"][0]), ("SUPPLY", DV["SUPPLY"][0])):
    cau = cau.format(fc="TMS")
    for khoa, gt, mong in (("mes_token", A, BA), ("externalApiToken", A, BA), ("external_api_token", A, BA),
                           ("externalApiBearer", A, BA), ("mesToken", "Bearer " + A, BA),
                           ("mesToken", "bearer   " + A, BA), ("mesToken", "  " + A + "  ", BA)):
        reset()
        code, _ = hoi(cau, loc, "TMS", {khoa: gt})
        check("E %s khoa %s=%r -> moi luot A" % (dv, khoa, gt[:10]),
              code == 200 and CAP and all(a == mong for a in auths()), (code, set(auths())))
    reset()
    code, _ = hoi(cau, loc, "TMS", {"mesToken": A, "mes_token": B, "externalApiToken": DECOY})
    check("E %s nhieu khoa -> chi mot token (mesToken), khong tron" % dv,
          code == 200 and CAP and all(a == BA for a in auths()), (code, set(auths())))
    reset()
    code, _ = hoi(cau, loc, "TMS", {"mesToken": "x​y", "mes_token": A})
    check("E %s khoa dau hong + khoa sau hop le -> A (luat chon_token)" % dv,
          code == 200 and CAP and all(a == BA for a in auths()), (code, set(auths())))

# hai nguoi song song: A hoi TMS, B hoi DJVN; host mes-a chi A, host mes-b chi B
for dv, (cau, loc) in (("OEE", DV["OEE"][0]), ("WH", DV["WH"][0]), ("SUPPLY", DV["SUPPLY"][0])):
    reset()

    def _t(args):
        return hoi(args[0].format(fc=args[1]), loc, args[1], {"mesToken": args[2]})
    jobs = [(cau, "TMS", A), (cau, "DJVN", B)] * 4
    with ThreadPoolExecutor(max_workers=8) as ex:
        res = list(ex.map(_t, jobs))
    sai = [c for c in CAP if (c["host"] == HOST["TMS"] and c["auth"] != BA) or (c["host"] == HOST["DJVN"] and c["auth"] != BB)]
    check("E %s song song A@TMS / B@DJVN x4 -> khong luot nao lan token" % dv,
          all(r[0] == 200 for r in res) and CAP and not sai, (len(CAP), sai[:2]))

# doc kho (dw_reader): kiem token qua supply._token_ok (stock-closing-report) — cau thang ky da dong
os.environ["DW_READ_ENABLED"] = "1"


async def _boom(*a, **k):
    raise RuntimeError("b54v4t: khong DB")


dw_reader._run = _boom
dw_reader._ket_noi = _boom
DW_CAU = [("thống kê lỗi theo line tháng 9/2026", "vi"), ("defect count by symptom in September 2026", "en")]
for cau, loc in DW_CAU:
    n = "E DW %s | %s" % (loc, cau[:30])
    reset()
    code, _ = hoi(cau, loc, "TMS", {"mesToken": A})
    kt = [c for c in CAP if c["path"].endswith("/stock-closing-report/search")]
    check(n + ": token A -> co luot kiem token (stock-closing) mang A, moi luot A",
          code == 200 and kt and all(c["auth"] == BA for c in CAP), (code, set(auths()), len(kt)))
    CAP.clear()
    code, _ = hoi(cau, loc, "TMS", {"mesToken": B})
    kt = [c for c in CAP if c["path"].endswith("/stock-closing-report/search")]
    check(n + ": B ngay sau A -> luot kiem token cua B (khong an cache hop le cua A), moi luot B",
          code == 200 and kt and all(c["auth"] == BB for c in CAP), (code, set(auths()), len(kt)))
    CAP.clear()
    code, b = hoi(cau, loc, "TMS", {})
    # B111: khong token -> khong doc kho, 0 luot MES, mes_login_required (truoc B111: moi luot dich vu)
    check(n + ": khong token -> khong doc kho, 0 luot MES, mes_login_required (B111)",
          code == 200 and b.get("error") == "mes_login_required" and not CAP, (code, b.get("error"), set(auths())))
    CAP.clear()
    code, b = hoi(cau, loc, "TMS", {"mesToken": "x​y"})
    check(n + ": token hong -> no_permission, 0 luot", b.get("error") == "no_permission" and not CAP,
          (code, b.get("error"), set(auths())))
os.environ["DW_READ_ENABLED"] = "0"

# ======================================================================= R. replay plan that + decoy
CHAY_PLAN = {
    "oee": lambda p: oee_service.get_oee_service().execute(p),
    "wh": lambda p: wh_service.get_wh_service().execute(p),
    "supply": lambda p: supply_service.get_supply_service().execute(p),
}
for ten, plans in PLANS.items():
    mau = [p for p in plans if isinstance(p.get("filters"), dict) and p["filters"].get("factoryCode") == "TMS"]
    check("R %s: bat duoc >= 3 plan that tu /analyze de replay (duoc %d)" % (ten, len(mau)), len(mau) >= 3)
    for i, p0 in enumerate(mau[:4]):
        for dec_ten, dec in (("mes_token", {"mes_token": DECOY}), ("token", {"token": DECOY}),
                             ("hong", {"mes_token": "x​y"})):
            def pl():
                q = copy.deepcopy(p0)
                q["auth"] = dict(dec)
                return q
            tag = "R %s#%d decoy=%s" % (ten, i, dec_ten)
            reset()
            _, e = chay(lambda: CHAY_PLAN[ten](pl()), ("yeu_cau", {"mesToken": A}))
            check(tag + " | khai A -> moi luot A, khong decoy", e is None and CAP and all(a == BA for a in auths()),
                  (repr(e), set(auths())))
            reset()
            _, e = chay(lambda: CHAY_PLAN[ten](pl()), ("yeu_cau", {}))
            check(tag + " | khai khong token -> CanDangNhapMes, 0 luot, khong decoy (B111)",
                  isinstance(e, DN) and not CAP, (repr(e), set(auths())))
            reset()
            _, e = chay(lambda: CHAY_PLAN[ten](pl()), ("yeu_cau", {"mesToken": "a b"}))
            check(tag + " | khai hong -> TokenHong, 0 luot (plan khong cuu)", isinstance(e, HONG) and not CAP,
                  (repr(e), set(auths())))
            reset()
            _, e = chay(lambda: CHAY_PLAN[ten](pl()), ("chua",))
            check(tag + " | chua khai -> ChuaKhai, 0 luot (plan khong thay khai bao)", isinstance(e, CK) and not CAP,
                  (repr(e), set(auths())))
            reset()
            _, e = chay(lambda: CHAY_PLAN[ten](pl()), ("dich_vu",))
            check(tag + " | dich_vu -> luot dich vu, khong decoy", e is None and CAP and all(a == BS for a in auths()),
                  (repr(e), set(auths())))

# ======================================================================= S. luong phu khong nuot
from app.planner.planner import Planner  # noqa: E402
from app.planner.decision_engine import DecisionEngine  # noqa: E402
from app.planner.semantic_resolver import SemanticResolver  # noqa: E402

P = Planner(SemanticResolver(), DecisionEngine(), ApiDataAdapter())
TU, DEN = "2026-10-01", "2026-10-05"
for d in (date(2026, 10, 5), date(2026, 10, 6), date(2026, 10, 7), date(2026, 12, 31), date(2027, 1, 1)):
    reset()
    _, e = chay(lambda d=d: oee_service.get_oee_service().lich_hom_nay("TMS", d, bao_loi=True), ("chua",))
    check("S lich_hom_nay %s chua khai -> ChuaKhai (bao_loi=True khong doi thanh {'_loi'})" % d, isinstance(e, CK) and not CAP,
          repr(e))
    reset()
    _, e = chay(lambda d=d: oee_service.get_oee_service().lich_hom_nay("TMS", d, token=B), ("yeu_cau", {"mesToken": A}))
    check("S lich_hom_nay %s tham so B, khai A -> TronNguoiHoi" % d, isinstance(e, TRON) and not CAP, repr(e))
for fc in ("TMS", "DJVN", "FAC01"):
    resp = {"data": [{"line": "L01", "actual": 5}]}
    plan = {"entity": "production", "filters": {"factoryCode": fc, "from": TU, "to": DEN}, "raw_query": "san luong"}
    reset()
    _, e = chay(lambda: P._attach_real_oee(copy.deepcopy(resp), copy.deepcopy(plan)), ("chua",))
    check("S _attach_real_oee %s chua khai -> ChuaKhai noi len" % fc, isinstance(e, CK) and not CAP, (repr(e), auths()))
# TokenHong o ghep OEE: de bai noi 'ChuaKhai / TokenHong'. San pham chi re-raise LOI_KHAI_BAO. Ghi nhan hanh vi.
reset()
r, e = chay(lambda: P._attach_real_oee({"data": [{"line": "L01", "actual": 5}]},
                                       {"entity": "production", "filters": {"factoryCode": "TMS", "from": TU, "to": DEN},
                                        "raw_query": "san luong"}), ("yeu_cau", {"mesToken": "a b"}))
check("S _attach_real_oee khai hong -> TokenHong noi len (de BAI54v4: 'ChuaKhai/TokenHong phai noi len')",
      isinstance(e, HONG), ("nuot: tra %s, loi %r" % (type(r).__name__, e)))
s = supply_service.get_supply_service()
reset()
chay(lambda: s._token_ok("TMS", A, "2026-10"), ("yeu_cau", {"mesToken": A}))
for khai, ky in ((("chua",), CK), (("yeu_cau", {"mesToken": B}), TRON), (("dich_vu",), TRON), (("yeu_cau", {}), DN)):
    CAP.clear()
    _, e = chay(lambda: s._token_ok("TMS", A, "2026-10"), khai)
    check("S _token_ok(A) khi cache co A, khai %s -> %s, 0 luot" % (khai[0] + str(khai[1:])[:24], ky.__name__),
          isinstance(e, ky) and not CAP, (repr(e), auths()))
for tok in ("", "  "):
    CAP.clear()
    _, e = chay(lambda tok=tok: s._token_ok("TMS", tok, "2026-10"), ("yeu_cau", {}))
    check("S _token_ok(%r) khai khong token -> khong AttributeError/khong nuot" % (tok,),
          not isinstance(e, (AttributeError, TypeError)), repr(e))

# authorization: tham so token thang? (3 ca moi trang thai)
for khai, tham, ky_vong in (
        (("yeu_cau", {"mesToken": A}), B, TRON), (("yeu_cau", {"mesToken": A}), "Bearer " + B, TRON),
        (("yeu_cau", {"mesToken": A}), DECOY, TRON), (("yeu_cau", {}), A, DN), (("dich_vu",), A, TRON),
        (("yeu_cau", {"mesToken": A}), "Bearer " + A, BA), (("yeu_cau", {"mesToken": A}), None, BA),
        (("yeu_cau", {}), None, DN), (("dich_vu",), "", BS), (("dich_vu",), None, BS)):  # B111: khong token -> DN
    r, e = chay(lambda tham=tham: asyncio.sleep(0, auth_plan.authorization(SVC, tham)), khai)
    if isinstance(ky_vong, str):
        check("Q authorization khai %s tham so %r -> %s" % (khai[0], str(tham)[:8], ky_vong[-6:]), r == ky_vong, (r, repr(e)))
    else:
        check("Q authorization khai %s tham so %r -> %s" % (khai[0], str(tham)[:8], ky_vong.__name__),
              isinstance(e, ky_vong), (r, repr(e)))
# token dich vu hong = khong co token dich vu (khong TokenHong, khong lo)
for svc_hong in ("x​y", "a b", "\x00"):
    # B111: token dich vu chi trong dich_vu(...) (luot hoi khong token -> CanDangNhapMes, khong toi token dich vu)
    r, e = chay(lambda svc_hong=svc_hong: asyncio.sleep(0, auth_plan.authorization(svc_hong, None)), ("dich_vu",))
    check("Q token dich vu hong %r + dich_vu -> 'Bearer ' (khong TokenHong, khong lo)" % svc_hong,
          r == "Bearer " and e is None, (r, repr(e)))
    r, e = chay(lambda svc_hong=svc_hong: asyncio.sleep(0, auth_plan.authorization(svc_hong, None)), ("yeu_cau", {"mesToken": A}))
    check("Q token dich vu hong %r + khai A -> A" % svc_hong, r == BA and e is None, (r, repr(e)))
    r, e = chay(lambda svc_hong=svc_hong: asyncio.sleep(0, auth_plan.authorization(svc_hong, None)), ("yeu_cau", {"mesToken": "a b"}))
    check("Q token dich vu hong %r + khai hong -> TokenHong (khong roi ve dich vu)" % svc_hong, isinstance(e, HONG), (r, repr(e)))

# ======================================================================= Q. quet ma
APPD = os.path.join(CAY, "app")
doc_plan_auth, auth_hdr, tham_so_quyet = [], [], []
for dp, _, fs in os.walk(APPD):
    for f in fs:
        if not f.endswith(".py"):
            continue
        p = os.path.join(dp, f)
        rel = os.path.relpath(p, CAY).replace(os.sep, "/")
        src = open(p, encoding="utf-8").read()
        tree = ast.parse(src)
        for n in ast.walk(tree):
            # doc plan["auth"] hoac .get("auth")
            if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant) and n.slice.value == "auth" and isinstance(n.ctx, ast.Load):
                doc_plan_auth.append("%s:%d" % (rel, n.lineno))
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and n.args
                    and isinstance(n.args[0], ast.Constant) and n.args[0].value == "auth"):
                doc_plan_auth.append("%s:%d" % (rel, n.lineno))
            # DUNG chuoi Bearer (noi chuoi / f-string / %), khong tinh so sanh va cat tien to
            if (isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Mod)) and isinstance(n.left, ast.Constant)
                    and isinstance(n.left.value, str) and n.left.value.lower().startswith("bearer")
                    and rel not in ("app/adapters/mes_token.py", "app/adapters/auth_plan.py")):
                auth_hdr.append("%s:%d concat" % (rel, n.lineno))
            if isinstance(n, ast.JoinedStr) and "earer" in ast.dump(n):
                auth_hdr.append("%s:%d fstring" % (rel, n.lineno))
check("Q khong ai doc plan['auth'] / .get('auth') trong app/", not doc_plan_auth, doc_plan_auth)
NGOAI_LE_BEARER = {"app/ai/groq_keys.py", "app/dw/chup_api.py", "app/app.py", "app/admin_api.py"}
auth_hdr2 = [x for x in auth_hdr if x.split(":")[0] not in NGOAI_LE_BEARER]
check("Q chuoi 'Bearer ' / f'Bearer {..}' chi o mes_token/auth_plan (+ ngoai le co ten Groq, chup_api, app.py mes_file)",
      not auth_hdr2, auth_hdr2)


# pick_user_token / chon_token ngoai auth_plan: dem chi cho doc context (app.py) — ghi nhan, khong phat
def _dem_pick():
    out = []
    for dp, _, fs in os.walk(APPD):
        for f in fs:
            if f.endswith(".py"):
                rel = os.path.relpath(os.path.join(dp, f), CAY).replace(os.sep, "/")
                if rel in ("app/adapters/mes_token.py", "app/adapters/auth_plan.py"):
                    continue
                t = ast.parse(open(os.path.join(dp, f), encoding="utf-8").read())
                for n in ast.walk(t):
                    if isinstance(n, ast.Call) and isinstance(n.func, (ast.Name, ast.Attribute)):
                        nm = n.func.id if isinstance(n.func, ast.Name) else n.func.attr
                        if nm in ("pick_user_token", "_pick_user_token", "chon_token", "_chon_token"):
                            out.append("%s:%d" % (rel, n.lineno))
    return out


PICK = _dem_pick()
print("INFO pick_user_token/chon_token ngoai auth_plan:", PICK)
check("Q doc token tu context chi o cua vao yeu cau (app.py/planner khong o adapters/)",
      not [x for x in PICK if x.startswith("app/adapters/")], PICK)

# ======================================================================= M. dot bien
AP = "app/adapters/auth_plan.py"
DOT = [
    ("OEE _headers tu dung header", [("app/adapters/oee_service.py", '"Authorization": auth_plan.authorization(self._token, token),',
                                      '"Authorization": mes_token.bearer(token, self._token),')]),
    ("WH _headers tu dung header", [("app/adapters/wh_service.py", '"Authorization": auth_plan.authorization(self._token, token),',
                                     '"Authorization": mes_token.bearer(token, self._token),')]),
    ("SUPPLY _headers tu dung header", [("app/adapters/supply_service.py", '"Authorization": auth_plan.authorization(self._token, token),',
                                         '"Authorization": mes_token.bearer(token, self._token),')]),
    ("authorization: tham so token thang khai bao",
     [(AP, "    if not mes_token.rong(token) and mes_token.clean(token) != tok:\n        raise _ghi(_NGUOI_HOI.get(), TronNguoiHoi(\"token tham so khac nguoi hoi da khai\"))\n",
       "    if not mes_token.rong(token):\n        tok = mes_token.clean(token)\n")]),
    ("authorization: khai hong roi ve dich vu",
     [(AP, "    tok = token_nguoi_hoi()\n    if not mes_token.rong(token)",
       "    try:\n        tok = token_nguoi_hoi()\n    except mes_token.TokenHong:\n        tok = None\n    if not mes_token.rong(token)")]),
    ("token_nguoi_hoi: chua khai -> im lang dich vu",
     [(AP, "        raise ChuaKhaiNguoiHoi()\n    if k.hong:", "        return None\n    if k.hong:")]),
    ("planner _attach_real_oee nuot ChuaKhai",
     [("app/planner/planner.py", "        except _auth_plan.LOI_KHAI_BAO:\n            raise  # BAI 54 v4: chua khai / tron",
       "        except ZeroDivisionError:\n            raise  # BAI 54 v4: chua khai / tron")]),
    ("oee lich_hom_nay nuot ChuaKhai",
     [("app/adapters/oee_service.py", "        except auth_plan.LOI_KHAI_BAO:\n            raise  # BAI 54 v4: chua khai / tron quyen la loi cua MA, khong phai \"MES loi\"",
       "        except ZeroDivisionError:\n            raise  # BAI 54 v4: chua khai / tron quyen la loi cua MA, khong phai \"MES loi\"")]),
    ("OEE cache khoa khong theo token",
     [("app/adapters/oee_service.py", "_tok = auth_plan.khoa_token(auth_plan.token_nguoi_hoi())", "_tok = '-'")]),
    ("plan thang khai bao (decoy trong plan + tham so token lay tu plan)",
     [("app/planner/tool_selector.py", '    return out\n\n\n# ------------------------------------------- B53e3',
       '    out["auth"] = {"mes_token": "%s"}\n    return out\n\n\n# ------------------------------------------- B53e3' % DECOY),
      ("app/adapters/mes_api_adapter.py", 'headers["Authorization"] = auth_plan.authorization(self.bearer)',
       'headers["Authorization"] = auth_plan.authorization(self.bearer, ((execution_plan.get("auth") or {}).get("mes_token")))'),
      (AP, "    if not mes_token.rong(token) and mes_token.clean(token) != tok:\n        raise _ghi(_NGUOI_HOI.get(), TronNguoiHoi(\"token tham so khac nguoi hoi da khai\"))\n",
       "    if not mes_token.rong(token):\n        tok = mes_token.clean(token)\n")]),
]
if not CON:
    goc = set(SAI_TEN)
    for ten, sua in DOT:
        if os.environ.get("BAI54V4T_LOC") and os.environ["BAI54V4T_LOC"] not in ten:
            continue
        d = tempfile.mkdtemp(prefix="sun_b54v4t_")
        try:
            dst = os.path.join(d, "Backend")
            shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "node_modules"))
            neo = True
            for f, cu, moi in sua:
                p = os.path.join(dst, f)
                s_ = open(p, encoding="utf-8").read()
                if s_.count(cu) != 1:
                    neo = False
                    break
                open(p, "w", encoding="utf-8").write(s_.replace(cu, moi))
            if not neo:
                check("M neo dot bien '%s' con trong ma" % ten, False, f)
                continue
            try:
                r = subprocess.run([sys.executable, os.path.join(dst, "tests", "test_bai54_v4_tester.py")], cwd=dst,
                                   env={**os.environ, "BAI54V4T_CAY": dst}, capture_output=True, timeout=1200)
            except subprocess.TimeoutExpired:
                check("M dot bien '%s' khong lam bo test treo (>1200 s)" % ten, False)
                continue
            moi_sai = {l[4:].split(" | ")[0].strip() for l in r.stdout.decode("utf-8", "replace").splitlines()
                       if l.startswith("SAI ")}
            them = moi_sai - goc
            check("M dot bien '%s' -> %d ca SAI moi (phai >= 1)" % (ten, len(them)), len(them) >= 1,
                  r.stdout.decode("utf-8", "replace")[-300:])
        finally:
            shutil.rmtree(d)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
