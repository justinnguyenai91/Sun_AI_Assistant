"""BAI 54 vong 5 (TESTER, 24/10): cham lai "ai hoi chi tu khai bao" sau coder v5 (40f661bf).

  E  e2e cau chat -> /analyze -> MES gia ghi header: OEE (vi/en/ko) / kho co loai (vi/en/ko) / cung ung (vi/en) x TMS, DJVN:
  E809: cau kho co loai mang pham_vi loai_nhap (mua -> PURCHASE); cau kho KHONG loai ghim o cuoi E: hoi lai wh_hoi_loai, 0 luot MES.
     token A -> moi luot A dung host; B ngay sau A -> chi B; hong -> 200 no_permission (KHONG 500), 0 luot.
  F  fuzz token la (list, so, "Bearer", ZWSP, NUL, surrogate le, 5000 ky tu...) qua /analyze: khong 500, khong lo token.
  X  loi khai bao lot toi handler ngoai cung cua /analyze: TokenHong phai ra no_permission nhu duong planner (khong
     500); chua khai / tron (loi cua MA) la 500 internal_error co dinh, khong lo chi tiet.
  H  4 handler duong kho (oee _load_dw / _load_dw_oee, mes_api_adapter _defect_from_dw / _po_from_dw): loi khai bao
     tu _dw_checked phai noi len (khong lui duong API im lang).
  G  cho cung loai: planner._learn_line_names_if_needed va app tra-kho lan 2 khong duoc nuot loi khai bao.
  Q  quet AST: execute(...) trong try co except rong ma khong de LOI_KHAI_BAO noi len (ngoai le co ten: _warm);
     hang "Authorization" chi o auth_plan (+ ngoai le co ten); tham so token chi lam kenh kiem.
  M  dot bien (ban chep trong mkdtemp): san pham + neo cua bo nay.
Chay: cd Backend && ../.venv/bin/python tests/test_bai54_v5_tester.py     (BAI54V5T_LOC=<chu> chi chay dot bien khop)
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
CAY = os.environ.get("BAI54V5T_CAY") or BACKEND
CON = bool(os.environ.get("BAI54V5T_CAY"))

A = "NGUOIA-gia-b54v5t-q1w2e3r4t5"
B = "NGUOIB-gia-b54v5t-y6u7i8o9p0"
SVC = "DICHVU-gia-b54v5t-a9s8d7f6g5"
DECOY = "MOI-TRONG-PLAN-gia-b54v5t-zzzz"
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE",
        "EXTERNAL_API_PREFIX", "MES_MAX_CONCURRENCY"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-b54v5t", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b54v5t:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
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
            with auth_plan.dich_vu("kiem_thu: test_bai54_v5_tester"):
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
    raise RuntimeError("b54v5t: khong Groq")




async def _none(**kw):
    return None


async def _pt(**kw):
    return "nhan xet gia"


groq_keys.has_keys = lambda: True
groq_keys.chat_async = _cam
# E158: phieu dung dang prod cho cac cau du lieu cua bo (bo chon gia dung chung _ticket.selector_reply).
import _fake_selector as _fs54v5t  # noqa: E402
import _ticket as _tk54v5t  # noqa: E402


def _reply54v5t(q):
    # E809: _ticket.selector_reply has no Korean receipt branch, so a Korean
    # receipt question would get no ticket at all. Answer it here, mirroring
    # the other Korean branches (tool + yesterday frame; the factory comes
    # from the request context, as for the Korean OEE question). The receipt
    # type itself is NOT carried here: it comes from the question wording via
    # the ontology phrase fallback (hieu_cau._pham_vi: mua -> PURCHASE).
    if isinstance(q, str) and "\uad6c\ub9e4" in q and "\uc785\uace0" in q:
        return _tk54v5t.ticket("nhap_kho", tf=_tk54v5t.yesterday("\uc5b4\uc81c"))
    # E677 (a): a ticket time frame whose verbatim words do not occur in the question is invented,
    # not what the real selector would emit (prompt rule: time words are copied verbatim from the
    # question). "ton kho hien tai" states no calendar period (SP E430: stock with no period is
    # CURRENT stock), so the blanket today() frame _ticket.selector_reply attaches to every
    # "ton kho" question is dropped to khong_co; every other reply passes through unchanged.
    r = _tk54v5t.selector_reply(q)
    if isinstance(r, dict) and isinstance(q, str):
        tf = r.get("thoi_gian")
        if isinstance(tf, dict):
            nv = tf.get("nguyen_van") or ""
            if nv and nv not in q:
                r = dict(r)
                r["thoi_gian"] = _tk54v5t.time_frame()
    return r


_fs54v5t.install(_reply54v5t)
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


def _co_loai_nhap(plan):
    """True when a wh plan carries the receipt type, either as the planner's
    _scope (loai_nhap PURCHASE) or as the ticket/plan pham_vi (ontology key
    mua, E759 fixtures)."""
    def _tim(o):
        if isinstance(o, dict):
            _s = o.get("_scope")
            if isinstance(_s, dict) and _s.get("loai_nhap") == "PURCHASE":
                return True
            _pv = o.get("pham_vi")
            if isinstance(_pv, dict):
                _ln = _pv.get("loai_nhap")
                if isinstance(_ln, dict) and _ln.get("gia_tri") == "mua":
                    return True
            return any(_tim(v) for v in o.values())
        if isinstance(o, list):
            return any(_tim(v) for v in o)
        return False
    return _tim(plan)



# ======================================================================= E. e2e (rut gon so voi v4_tester)
DV5 = {
    "OEE": [("OEE theo line {fc} hôm qua", "vi"), ("OEE by line yesterday", "en"), ("어제 OEE 라인별", "ko")],
    # E809 (GS E555/E312-A1): the bare receipt questions asked back (wh_hoi_loai,
    # 0 MES turns) instead of reaching MES, so the WH questions carry their
    # receipt type: vi 'mua hang', en 'purchase', ko '\uad6c\ub9e4' (ontology
    # pham_vi loai_nhap phrases, mua -> PURCHASE). Bare 'mua' alone is NOT an
    # ontology phrase, so the vi question states 'mua hang' in full.
    "WH": [("nhập kho mua hàng hôm qua", "vi"), ("purchase goods receipt yesterday {fc}", "en"),
           ("\uc5b4\uc81c \uad6c\ub9e4 \uc785\uace0", "ko")],
    "SUPPLY": [("tồn kho hiện tại", "vi"), ("inventory by line now", "en")],
}
HONG_MAU = ["x​y", "a b", "tok\nen"]
for fc in ("TMS", "DJVN"):
    for dv, cau_ds in DV5.items():
        for cau, loc in cau_ds:
            cau = cau.format(fc=fc)
            n = "E %s %s %s | %s" % (dv, loc, fc, cau[:22])
            reset()
            code, _ = hoi(cau, loc, fc, {"mesToken": A})
            check(n + ": token A -> moi luot A, dung host, co luot cua dich vu",
                  code == 200 and CAP and co_dau(dv) and all(c["auth"] == BA and c["host"] == HOST[fc] for c in CAP),
                  (code, set(auths()), len(CAP)))
            if dv == "WH":
                # E809 (GS E555/E312-A1, mau E759): the typed question must carry
                # pham_vi loai_nhap (ontology mua) into the wh plan, so the
                # planner turns it into _scope loai_nhap PURCHASE.
                check(n + ": plan/phieu mang pham_vi loai_nhap mua -> PURCHASE",
                      _co_loai_nhap(PLANS["wh"][-1]) if PLANS["wh"] else False,
                      repr(PLANS["wh"][-1])[:300] if PLANS["wh"] else "khong co plan wh")
            CAP.clear()
            code, _ = hoi(cau, loc, fc, {"mesToken": B})
            check(n + ": B ngay sau A (giu cache) -> chi B", code == 200 and CAP and all(a == BB for a in auths()),
                  (code, set(auths())))
            for h in HONG_MAU:
                CAP.clear()
                code, b = hoi(cau, loc, fc, {"mesToken": h})
                check(n + ": token hong %r -> 200 no_permission (KHONG 500), 0 luot, khong lo token" % h[:6],
                      code == 200 and b.get("error") == "no_permission" and not CAP and h not in json.dumps(b, ensure_ascii=False),
                      (code, b.get("error"), set(auths())))
            reset()
            code, _ = hoi(cau, loc, fc, {"mesToken": A})
            check(n + ": A ngay sau luot hong -> lai chay bang A (hong khong dau cache)",
                  code == 200 and CAP and all(a == BA for a in auths()), (code, set(auths())))

# E809 pin (GS E555/E312-A1, mau E759): a bare receipt question states no
# receipt type, so /analyze asks back (wh_hoi_loai) before any MES fetch,
# even though MES would answer 200. One pinned case; the typed questions
# above are the ones that must reach MES.
reset()
_code_g, _b_g = hoi("nhập kho hôm qua", "vi", "TMS", {"mesToken": A})
check("E759 gate nhap kho khong loai: HTTP 200", _code_g == 200, (_code_g, _b_g.get("error")))
check("E759 gate nhap kho khong loai: hoi lai loai (wh_hoi_loai)",
      "Chưa rõ loại nhập / xuất kho" in str(_b_g.get("chat_text") or ""), str(_b_g.get("chat_text") or "")[:200])
check("E759 gate nhap kho khong loai: khong goi MES", not CAP, [(c["host"], c["path"]) for c in CAP])

# ======================================================================= F. fuzz token la
LA = [("Bearer", "Bearer"), ("Bearer ", "Bearer "), ("bearer  ", "bearer  "), ("blank", "   "), ("int", 12345), ("zero", 0),
      ("true", True), ("list", ["a", "b"]), ("dict", {"k": "v"}), ("none", None), ("nul", "ab\x00cd"),
      ("surrogate", "ab\ud800cd"), ("dai", "T" * 5000), ("unicode", "tökén-ñ"), ("tab", "ab\tcd"), ("float", 1.5)]
for ten, gt in LA:
    for dv, (cau, loc) in (("OEE", DV5["OEE"][0]), ("WH", DV5["WH"][0]), ("SUPPLY", DV5["SUPPLY"][0])):
        cau = cau.format(fc="TMS")
        for khoa in ("mesToken", "externalApiToken"):
            reset()
            try:
                code, b = hoi(cau, loc, "TMS", {khoa: gt})
            except Exception as e:  # noqa: BLE001
                check("F %s %s %s: client khong nem" % (ten, dv, khoa), False, repr(e))
                continue
            txt = json.dumps(b, ensure_ascii=False, default=str)
            ok_auth = all(a in (BS, "Bearer ", None) or (isinstance(gt, str) and a == "Bearer " + gt) for a in auths())
            lo = isinstance(gt, str) and len(gt) > 3 and gt.strip() and gt in txt
            check("F %s %s %s: khong 500 / internal_error, khong lo token, header chi la dich vu" % (ten, dv, khoa),
                  code != 500 and b.get("error") != "internal_error" and not lo and ok_auth,
                  (code, b.get("error"), set(auths())))

# ======================================================================= X. handler ngoai cung /analyze
CAU_X = {"_nhip_cho_bang": "sản lượng theo line TMS hôm qua", "_phep_tinh_cho_bang": "sản lượng theo line TMS hôm qua",
         "_kiem_ma_go": "OEE theo line TMS hôm qua"}
for nm, cau in CAU_X.items():
    goc = getattr(appmod, nm)
    for ten, exc in (("TokenHong", HONG()), ("ChuaKhai", CK()), ("Tron", TRON("x"))):
        async def _ex(*a, _e=exc, **k):
            raise _e
        setattr(appmod, nm, _ex)
        reset()
        code, b = hoi(cau, "vi", "TMS", {"mesToken": A})
        if ten == "TokenHong":
            # cung loi do di qua Planner.execute -> _tra_loi_mes_auth -> 200 no_permission; handler ngoai cung phai
            # cho CUNG ket qua (loi cua nguoi dung gui token hong khong phai loi cua ma).
            check("X %s: TokenHong lot toi handler ngoai cung -> no_permission nhu duong planner, KHONG 500" % nm,
                  code != 500 and b.get("error") == "no_permission", (code, b.get("error")))
        else:
            txt = json.dumps(b, ensure_ascii=False)
            check("X %s: %s (loi cua MA) -> 500 internal_error co dinh, khong lo ten lop / token" % (nm, ten),
                  code == 500 and b.get("error") == "internal_error" and "Khai" not in txt and "Tron" not in txt and A not in txt,
                  (code, b.get("error")))
    setattr(appmod, nm, goc)
from app.planner import planner as plmod  # noqa: E402
goc_ex = plmod.Planner.execute
for ten, exc, mong in (("TokenHong", HONG(), "no_permission"), ("ChuaKhai", CK(), "internal_error"),
                       ("Tron", TRON("x"), "internal_error")):
    async def _ex2(self, *a, _e=exc, **k):
        raise _e
    plmod.Planner.execute = _ex2
    reset()
    code, b = hoi("OEE theo line TMS hôm qua", "vi", "TMS", {"mesToken": A})
    check("X Planner.execute nem %s -> %s (doi chung)" % (ten, mong), b.get("error") == mong and (code == 500) == (mong == "internal_error"),
          (code, b.get("error")))
plmod.Planner.execute = goc_ex

# ======================================================================= H. 4 handler duong kho
os.environ["DW_READ_ENABLED"] = "1"
from app.adapters import mes_api_adapter as maa  # noqa: E402
GOI = {}


def _dat_dw_checked(exc):
    async def f(self, *a, **k):
        GOI["n"] = GOI.get("n", 0) + 1
        if exc is not None:
            raise exc
        return None
    supply_service.SupplyService._dw_checked = f


_dw_goc = supply_service.SupplyService._dw_checked
_pl_oee = {"filters": {"factoryCode": "TMS"}}
_tid_d = sorted(maa.DW_DEFECT_TEMPLATES)[0]
_tid_p = sorted(maa.DW_PO_TEMPLATES)[0]
_ep_d = {"template_id": _tid_d, "action": "statistic", "group_by": ["line"], "filters": {"factoryCode": "TMS"}}
_ep_p = {"template_id": _tid_p, "action": "statistic", "group_by": ["line"], "filters": {"factoryCode": "TMS"}}
_ef = {"from": "2026-08-01", "to": "2026-08-31"}
HAND = {
    "oee._load_dw": lambda: oee_service.get_oee_service()._load_dw(_pl_oee, "TMS", "2026-08-01", "2026-08-31", "loss_line", []),
    "oee._load_dw_oee": lambda: oee_service.get_oee_service()._load_dw_oee(_pl_oee, "TMS", "2026-08-01", "2026-08-31", []),
    "api._defect_from_dw": lambda: ApiDataAdapter()._defect_from_dw(_ep_d, _ef),
    "api._po_from_dw": lambda: ApiDataAdapter()._po_from_dw(_ep_p, _ef),
}
for ten, fn in HAND.items():
    for ky, exc in (("TokenHong", HONG()), ("ChuaKhai", CK()), ("Tron", TRON("x"))):
        GOI.clear()
        _dat_dw_checked(exc)
        _, e = chay(fn, ("yeu_cau", {"mesToken": A}))
        check("H %s: _dw_checked nem %s -> noi len (khong lui duong API im lang)" % (ten, ky),
              GOI.get("n") == 1 and isinstance(e, type(exc)), (GOI, repr(e)))
    # doi chung: MES that tu choi (MesAuthError thuong) van lui ve API = None
    GOI.clear()
    _dat_dw_checked(maa.MesAuthError("/x", "401", status=401) if hasattr(maa, "MesAuthError") else
                    __import__("app.adapters.errors", fromlist=["x"]).MesAuthError("/x", "401", status=401))
    r, e = chay(fn, ("yeu_cau", {"mesToken": A}))
    check("H %s: MES tu choi 401 that van lui ve API (None), khong nem" % ten, GOI.get("n") == 1 and r is None and e is None,
          (GOI, r, repr(e)))
supply_service.SupplyService._dw_checked = _dw_goc
os.environ["DW_READ_ENABLED"] = "0"

# ======================================================================= G. cho cung loai nuot loi khai bao
P5 = plmod.Planner.__new__(plmod.Planner)


class _DA:
    async def execute(self, plan):
        auth_plan.token_nguoi_hoi()
        return [{"lineName": "L1", "lineCode": "L01"}]


P5.data_adapter = _DA()
for khai, ky in ((("yeu_cau", {"mesToken": "a b"}), HONG), (("chua",), CK)):
    _, e = chay(lambda: P5._learn_line_names_if_needed([{"x": 1}], {"filters": {"factoryCode": "TMS", "lineName": "zzzzline"}}), khai)
    check("G planner._learn_line_names_if_needed khai %s -> %s noi len (khong nuot thanh 'khong hoc duoc ten line')" % (khai[0], ky.__name__),
          isinstance(e, ky), repr(e))


# ======================================================================= A. authorization: tham so chi la kenh kiem
for khai, tham, ky_vong in (
        (("yeu_cau", {"mesToken": A}), B, TRON), (("yeu_cau", {"mesToken": A}), "Bearer " + B, TRON),
        # B111: khai khong token (luot hoi) -> CanDangNhapMes (truoc B111: TRON / BS = token dich vu)
        (("yeu_cau", {}), A, auth_plan.CanDangNhapMes), (("dich_vu",), A, TRON),
        (("yeu_cau", {"mesToken": A}), "Bearer " + A, BA), (("yeu_cau", {"mesToken": A}), None, BA),
        (("yeu_cau", {}), None, auth_plan.CanDangNhapMes), (("dich_vu",), "", BS), (("dich_vu",), None, BS), (("yeu_cau", {"mesToken": "a b"}), None, HONG),
        (("yeu_cau", {"mesToken": "a b"}), A, HONG), (("chua",), None, CK), (("chua",), A, CK)):
    r, e = chay(lambda tham=tham: asyncio.sleep(0, auth_plan.authorization(SVC, tham)), khai)
    if isinstance(ky_vong, str):
        check("A authorization khai %s tham so %r -> %s" % (khai[0], str(tham)[:8], ky_vong[-6:]), r == ky_vong, (r, repr(e)))
    else:
        check("A authorization khai %s tham so %r -> %s" % (khai[0], str(tham)[:8], ky_vong.__name__), isinstance(e, ky_vong), (r, repr(e)))

# supply._dw_checked that (khong thay the): khai hong -> TokenHong, 0 luot, KHONG None (lui API im lang)
os.environ["DW_READ_ENABLED"] = "1"
_sv = supply_service.get_supply_service()


async def _rd(*a, **k):
    return []
for khai, ky in ((("yeu_cau", {"mesToken": "a b"}), HONG), (("chua",), CK)):
    reset()
    r, e = chay(lambda: _sv._dw_checked({"filters": {"factoryCode": "TMS"}}, "TMS", "2026-08", _rd, _rd), khai)
    check("A supply._dw_checked khai %s -> %s noi len (khong None = lui duong API im lang), 0 luot" % (khai[0], ky.__name__),
          isinstance(e, ky) and not CAP, (r, repr(e), auths()))
os.environ["DW_READ_ENABLED"] = "0"

# ======================================================================= Q. quet AST (luat chung, khong theo danh sach dong)
APPD = os.path.join(CAY, "app")


def _py():
    for dp, _, fs in os.walk(APPD):
        for f in fs:
            if f.endswith(".py"):
                p = os.path.join(dp, f)
                yield os.path.relpath(p, CAY).replace(os.sep, "/"), p


def _ham_chua(tree):
    out = {}
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for c in ast.walk(fn):
                out[id(c)] = fn.name
    return out


NGOAI_LE_Q1 = {("app/planner/planner.py", "_warm")}
q1 = []
for rel, p in _py():
    if rel.startswith(("app/history", "app/models", "app/planner/context_manager", "app/api/")):
        continue
    t = ast.parse(open(p, encoding="utf-8").read())
    hc = _ham_chua(t)
    for n in ast.walk(t):
        if not isinstance(n, ast.Try):
            continue
        hit = [ast.unparse(c.func) for b in n.body for c in ast.walk(b)
               if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "execute"
               and any(k in ast.unparse(c.func.value) for k in ("planner", "data_adapter", "service", "svc", "adapter"))]
        if not hit or (rel, hc.get(id(n))) in NGOAI_LE_Q1:
            continue
        da = False
        for h in n.handlers:
            ty = ast.unparse(h.type) if h.type is not None else "bare"
            if "LOI_KHAI_BAO" in ty:
                da = True
                continue
            if da or not any(k in ty for k in ("Exception", "bare", "MesAuthError", "RuntimeError", "ValueError")):
                continue
            if any(isinstance(s, ast.Raise) and s.exc is None for s in h.body):
                continue
            if any((isinstance(x, ast.Name) and x.id == "LOI_KHAI_BAO") or (isinstance(x, ast.Attribute) and x.attr == "LOI_KHAI_BAO")
                   for x in ast.walk(h)):
                continue
            q1.append("%s:%d except %s <- %s" % (rel, h.lineno, ty[:30], hit[0]))
check("Q1 moi try bao quanh execute(planner/adapter/service) co except rong de LOI_KHAI_BAO noi len truoc (ngoai le: _warm)",
      not q1, q1)

NGOAI_LE_Q2 = {"app/ai/groq_keys.py", "app/dw/chup_api.py", "app/app.py", "app/admin_api.py", "app/security.py",
               "app/adapters/mes_token.py", "app/adapters/auth_plan.py", "app/response_blocks.py",
               "app/adapters/views_service.py", "app/dw/danh_muc_man_hinh.py",
               "app/adapters/oee_service.py", "app/adapters/wh_service.py", "app/adapters/supply_service.py",
               "app/adapters/mes_api_adapter.py"}  # 4 service: xem Q2b
q2 = []
for rel, p in _py():
    if rel in NGOAI_LE_Q2:
        continue
    for n in ast.walk(ast.parse(open(p, encoding="utf-8").read())):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.lower().strip() in ("authorization", "bearer"):
            q2.append("%s:%d %r" % (rel, n.lineno, n.value))
# nhung file con lai chi duoc goi auth_plan.authorization(...) lam gia tri: moi hang 'Authorization' phai la khoa dict
# ma gia tri la auth_plan.authorization(...)
q2b = []
for rel in ("app/adapters/oee_service.py", "app/adapters/wh_service.py", "app/adapters/supply_service.py", "app/adapters/mes_api_adapter.py"):
    for n in ast.walk(ast.parse(open(os.path.join(CAY, rel), encoding="utf-8").read())):
        if isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values):
                if isinstance(k, ast.Constant) and k.value == "Authorization":
                    if not (isinstance(v, ast.Call) and ast.unparse(v.func) == "auth_plan.authorization"):
                        q2b.append("%s:%d" % (rel, n.lineno))
        if isinstance(n, ast.Assign):
            for tg in n.targets:
                if (isinstance(tg, ast.Subscript) and isinstance(tg.slice, ast.Constant) and tg.slice.value == "Authorization"
                        and not (isinstance(n.value, ast.Call) and ast.unparse(n.value.func) == "auth_plan.authorization")):
                    q2b.append("%s:%d" % (rel, n.lineno))
check("Q2 hang 'Authorization'/'Bearer' ngoai ngoai le co ten (Groq, chup_api, /files, admin, FE nhan 'bearer') = 0", not q2, q2)
check("Q2b Authorization o 4 service luon = auth_plan.authorization(...)", not q2b, q2b)

# Q3: tham so token (token/tok/mes_token) trong adapters + planner chi duoc dung lam doi so truyen xuong (khong if/not/bool/hash)
q3 = []
TOKP = {"token", "mes_token", "user_token", "_mes_user_token", "access_token"}
for rel, p in _py():
    if not rel.startswith(("app/adapters/", "app/planner/")) or rel in ("app/adapters/auth_plan.py", "app/adapters/mes_token.py"):
        continue
    t = ast.parse(open(p, encoding="utf-8").read())
    par = {}
    for n in ast.walk(t):
        for c in ast.iter_child_nodes(n):
            par[id(c)] = n
    for fn in ast.walk(t):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        ps = {a.arg for a in fn.args.args + fn.args.kwonlyargs} & TOKP
        for n in ast.walk(fn):
            if isinstance(n, ast.Name) and n.id in ps and isinstance(n.ctx, ast.Load):
                pr = par.get(id(n))
                ok = (isinstance(pr, ast.Call) and n in pr.args) or isinstance(pr, ast.keyword)
                if not ok or (isinstance(pr, ast.Call) and ast.unparse(pr.func) in ("bool", "len", "str", "hash", "bool")):
                    q3.append("%s:%d %s" % (rel, n.lineno, fn.name))
check("Q3 tham so token chi dung de truyen xuong (khong quyet nhanh / khoa / kiem rong theo tham so)",
      not [x for x in q3 if "tool_selector" not in x], q3)

# ======================================================================= M. dot bien
AP = "app/adapters/auth_plan.py"
DOT = [
    ("M1 OEE tu dung header (mes_token.bearer)", [("app/adapters/oee_service.py", "auth_plan.authorization(self._token, token),", "mes_token.bearer(token, self._token),")]),
    ("M2 authorization: tham so thang khai bao",
     # BAI 54 v7: Tron ghi tren khai bao (_ghi) -> neo theo dong moi
     [(AP, "    if not mes_token.rong(token) and mes_token.clean(token) != tok:\n        raise _ghi(_NGUOI_HOI.get(), "
           "TronNguoiHoi(\"token tham so khac nguoi hoi da khai\"))\n",
       "    if not mes_token.rong(token):\n        tok = mes_token.clean(token)\n")]),
    ("M3 bo TokenHong khoi LOI_KHAI_BAO", [(AP, "LOI_KHAI_BAO = (ChuaKhaiNguoiHoi, TronNguoiHoi, _mt.TokenHong, CanDangNhapMes)",
                                       "LOI_KHAI_BAO = (ChuaKhaiNguoiHoi, TronNguoiHoi, CanDangNhapMes)")]),
    ("M4 _load_dw bo raise LOI_KHAI_BAO", [("app/adapters/oee_service.py",
        "            res = await get_supply_service()._dw_checked(plan, routing, d_to.strftime(\"%Y-%m\"), read, period)\n        except auth_plan.LOI_KHAI_BAO:\n            raise",
        "            res = await get_supply_service()._dw_checked(plan, routing, d_to.strftime(\"%Y-%m\"), read, period)\n        except ZeroDivisionError:\n            raise")]),
    ("M5 supply _dw_checked nuot TokenHong", [("app/adapters/supply_service.py", "        token = auth_plan.token_nguoi_hoi() or \"\"\n",
                                              "        token = auth_plan.token_va_hong()[0] or \"\"\n")]),
    ("M6 handler ngoai cung: TokenHong 500 -> doi ve 200 (neo cua bo nay phai do khi bo handler)", []),
]
DOT = [d for d in DOT if d[1]]
if not CON:
    goc = set(SAI_TEN)
    for ten, sua in DOT:
        if os.environ.get("BAI54V5T_LOC") and os.environ["BAI54V5T_LOC"] not in ten:
            continue
        d = tempfile.mkdtemp(prefix="sun_b54v5t_")
        try:
            dst = os.path.join(d, "Backend")
            shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "node_modules"))
            neo = True
            for f, cu, moi in sua:
                pf = os.path.join(dst, f)
                s_ = open(pf, encoding="utf-8").read()
                if s_.count(cu) != (2 if ten.startswith('M4') else 1):
                    neo = False
                    break
                open(pf, "w", encoding="utf-8").write(s_.replace(cu, moi))
            if not neo:
                check("%s: neo con trong ma" % ten, False, f)
                continue
            try:
                r = subprocess.run([sys.executable, os.path.join(dst, "tests", "test_bai54_v5_tester.py")], cwd=dst,
                                   env={**os.environ, "BAI54V5T_CAY": dst}, capture_output=True, timeout=1500)
            except subprocess.TimeoutExpired:
                check("%s: khong treo (>1500 s)" % ten, False)
                continue
            moi_sai = {l[4:].split(" | ")[0].strip() for l in r.stdout.decode("utf-8", "replace").splitlines() if l.startswith("SAI ")}
            them = moi_sai - goc
            check("%s -> %d ca SAI moi (phai >= 1)" % (ten, len(them)), len(them) >= 1, r.stdout.decode("utf-8", "replace")[-300:])
        finally:
            shutil.rmtree(d)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
