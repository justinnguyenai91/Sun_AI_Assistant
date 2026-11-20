# -*- coding: utf-8 -*-
"""B10g — thieu ma nha may thi HOI LAI (luat cung 6), khong lui ve FAC01 = MES TEST.

Phu: routing_key_bat_buoc (lop dau vao: thieu khoa / None / "" / "  " / 0 / [] / {} / so / bool), 4 dich vu
(wh / oee / supply / views) x lop thieu -> ThieuNhaMay va 0 luot HTTP; ma hop le ("TMS", " tms ", "DJVN",
"FAC01_CLOUD") di dung base; oee factoryCode chi o plan; mes_api_adapter._resolve_base_url (rong -> raise, ma
co nhung chua cau hinh -> lui nhu cu, viec B10e); chat /analyze THAT qua planner THAT -> 200 needs_factory,
khong doan TMS, khong traceback.
E158: muc 4 chay voi TOOL_SCHEMA_ENABLED=true; bo chon gia phat PHIEU (san_luong /
ton_kho, ky thang 9/2026, chia line, nha may chi tu request context) thay vi duong
khong phieu da bo.
Chay:  python tests/test_b10g_nha_may.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw / Redis / DB.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import contextlib
import asyncio
import io
import json
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import _fake_selector as fs  # noqa: E402  (needs Backend on sys.path: imports app.ai)
import _ticket as tk  # noqa: E402
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

PROD_TMS = "http://172.17.0.1:19083"
PROD_DJVN = "http://172.17.0.1:19084"
TEST_FAC = "http://113.test:9082"
TEST_DJVN = "http://113.test:9083"
FALLBACK = "http://khong-duoc-dung:1"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "DJVN": PROD_DJVN, "DJVN1_PROD": PROD_DJVN,
         "FAC01": TEST_FAC, "FAC01_TEST": TEST_FAC, "FAC01_CLOUD": TEST_FAC,
         "DJVN1": TEST_DJVN, "DJVN1_TEST": TEST_DJVN, "DJVN1_CLOUD": TEST_DJVN}
API_KEY = "khoa-thu-b10g"

ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps(BASES), "EXTERNAL_API_BASE_URL": FALLBACK,
    "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tok-dich-vu-b10g",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b10g:x@127.0.0.1:1/khong_co",
}
POP = ("MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN", "MES_FACTORY_API_CODES")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.adapters import oee_service, supply_service, views_service, wh_service  # noqa: E402
from app.adapters.errors import ThieuNhaMay  # noqa: E402
from app.adapters.mes_api_adapter import ApiDataAdapter  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.planner.factory_registry import routing_key_bat_buoc  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


class Mes:
    """Gia mes_gateway.request: ghi URL, tra 200 rong. Moi lan goi = 1 luot HTTP MES."""

    def __init__(self):
        self.urls = []

    async def request(self, method, url, *a, **kw):
        self.urls.append(url)
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


MES = Mes()
REAL_REQ = mes_gateway.request
mes_gateway.request = MES.request

THIEU = [("thieu khoa", None, False), ("None", None, True), ("rong", "", True), ("khoang trang", "   ", True),
         ("so 0", 0, True), ("list rong", [], True), ("dict rong", {}, True), ("tab xuong dong", "\t\n", True),
         ("NBSP", "\xa0　", True), ("so 5", 5, True), ("True", True, True), ("list co chuoi", ["TMS"], True)]
HOP_LE = [("TMS", PROD_TMS), (" tms ", PROD_TMS), ("DJVN", PROD_DJVN), ("FAC01_CLOUD", TEST_FAC)]


# BAI 54 v3 — ly do khai o file nay: goi thang execute cua wh/oee/supply/views de kiem dinh tuyen nha may, khong token = che do dich vu
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _chay_dich_vu(coro):
    """asyncio.run trong khai dich vu (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _dich_vu(os.path.basename(__file__) + ": goi thang adapter"):
        return asyncio.run(coro)


def run(coro):
    return _chay_dich_vu(coro)


# ------------------------------------------------------------------ 1. routing_key_bat_buoc
for ten, v, _ in THIEU:
    try:
        routing_key_bat_buoc(v)
        check("1 %s -> ThieuNhaMay" % ten, False)
    except ThieuNhaMay:
        check("1 %s -> ThieuNhaMay" % ten, True)
try:
    routing_key_bat_buoc()
    check("1 khong ung vien -> ThieuNhaMay", False)
except ThieuNhaMay:
    check("1 khong ung vien -> ThieuNhaMay", True)
check("1 ' tms ' -> TMS", routing_key_bat_buoc(" tms ") == "TMS")
check("1 bo qua None/''/0 lay ung vien sau", routing_key_bat_buoc(None, "", 0, " djvn") == "DJVN")
check("1 ung vien dau thang", routing_key_bat_buoc("FAC01_CLOUD", "TMS") == "FAC01_CLOUD")
check("1 ThieuNhaMay khong phai lop con MesAuthError (app bat rieng)",
      not issubclass(ThieuNhaMay, __import__("app.adapters.errors", fromlist=["x"]).MesAuthError))


# ------------------------------------------------------------------ 2. 4 dich vu
def svc_plan(adapter, fc_val, co_khoa, thang):
    f = {"from": "2026-%02d-01" % thang, "to": "2026-%02d-28" % thang}
    if adapter == "wh":
        # E759: a gr plan must carry its receipt scope type (GS E555/E312-A1:
        # wh_service asks back before any MES fetch when it is missing), the
        # same fixture fix as test_b93c_tester; the factory checks above the
        # gate are unaffected (a missing factory still raises ThieuNhaMay).
        f["_scope"] = {"loai_nhap": "PURCHASE"}
    if co_khoa:
        f["factoryCode"] = fc_val
    view = {"wh": "gr", "oee": "oee", "supply": "stock", "views": "inbound"}[adapter]
    return {"adapter": adapter, "filters": f, "fixed_params": {"view": view}, "group_by": ["line"],
            "raw_query": "b10g kiem tra"}


def fresh(adapter):
    # Moi lan mot instance moi: khong cache noi bo nao che mat luot HTTP (hoac che mat viec raise)
    if adapter == "wh":
        return wh_service.WhService()
    if adapter == "oee":
        return oee_service.OeeService()
    if adapter == "supply":
        return supply_service.SupplyService()
    supply_service._service = supply_service.SupplyService()
    return views_service.ViewsService()


thang = 0
for adapter in ("wh", "oee", "supply", "views"):
    for ten, v, co_khoa in THIEU:
        MES.urls = []
        thang = thang % 12 + 1
        try:
            run(fresh(adapter).execute(svc_plan(adapter, v, co_khoa, thang)))
            check("2 %s %s -> ThieuNhaMay (khong raise)" % (adapter, ten), False)
        except ThieuNhaMay:
            check("2 %s %s -> ThieuNhaMay" % (adapter, ten), True)
        except Exception as e:  # noqa: BLE001
            check("2 %s %s -> ThieuNhaMay (lai %s: %s)" % (adapter, ten, type(e).__name__, e), False)
        check("2 %s %s 0 luot HTTP (%s)" % (adapter, ten, MES.urls), MES.urls == [])
    for fc, base in HOP_LE:
        MES.urls = []
        thang = thang % 12 + 1
        try:
            run(fresh(adapter).execute(svc_plan(adapter, fc, True, thang)))
            loi = None
        except ThieuNhaMay as e:
            loi = e
        except Exception:  # noqa: BLE001 — du lieu rong co the lam dich vu dung som; chi xet dinh tuyen
            loi = None
        check("2 %s %r khong ThieuNhaMay (%s)" % (adapter, fc, loi), loi is None)
        check("2 %s %r goi MES dung base %s (%s)" % (adapter, fc, base, MES.urls[:2]),
              bool(MES.urls) and all(u.startswith(base + "/") for u in MES.urls))

# oee: factoryCode chi o plan (khong trong filters) -> van dung; filters thang plan
MES.urls = []
p = svc_plan("oee", None, False, 3)
p["factoryCode"] = "DJVN"
try:
    run(oee_service.OeeService().execute(p))
    loi = None
except ThieuNhaMay as e:
    loi = e
except Exception:  # noqa: BLE001
    loi = None
check("2 oee factoryCode chi o plan -> chay (%s)" % loi, loi is None)
check("2 oee factoryCode chi o plan -> base DJVN (%s)" % MES.urls[:2],
      bool(MES.urls) and all(u.startswith(PROD_DJVN + "/") for u in MES.urls))
MES.urls = []
p = svc_plan("oee", "FAC01_CLOUD", True, 4)
p["factoryCode"] = "TMS"
try:
    run(oee_service.OeeService().execute(p))
except Exception:  # noqa: BLE001
    pass
check("2 oee filters thang plan (%s)" % MES.urls[:2],
      bool(MES.urls) and all(u.startswith(TEST_FAC + "/") for u in MES.urls))
MES.urls = []
p = svc_plan("oee", "  ", True, 5)
p["factoryCode"] = "tms"
try:
    run(oee_service.OeeService().execute(p))
except Exception:  # noqa: BLE001
    pass
check("2 oee filters trang -> lay plan TMS (%s)" % MES.urls[:2],
      bool(MES.urls) and all(u.startswith(PROD_TMS + "/") for u in MES.urls))

# ------------------------------------------------------------------ 3. _resolve_base_url
ad = ApiDataAdapter()
for ten, v, co_khoa in THIEU:
    plan = {"filters": ({"factoryCode": v} if co_khoa else {}), "params": {}}
    try:
        got = ad._resolve_base_url(plan)
        check("3 %s -> ThieuNhaMay (lai %s)" % (ten, got), False)
    except ThieuNhaMay:
        check("3 %s -> ThieuNhaMay" % ten, True)
for plan in ({}, {"filters": None}, {"filters": []}, {"filters": "TMS"}, {"filters": [{}], "params": [{}]}):
    try:
        ad._resolve_base_url(plan)
        check("3 plan %r -> ThieuNhaMay" % (plan,), False)
    except ThieuNhaMay:
        check("3 plan %r -> ThieuNhaMay" % (plan,), True)
for fc, base in HOP_LE:
    check("3 %r -> %s" % (fc, base), ad._resolve_base_url({"filters": {"factoryCode": fc}}) == base)
check("3 factoryCode o params", ad._resolve_base_url({"filters": {}, "params": {"factoryCode": "DJVN"}}) == PROD_DJVN)
check("3 factoryCode o plan", ad._resolve_base_url({"factoryCode": "FAC01_CLOUD"}) == TEST_FAC)
check("3 filters la list dict", ad._resolve_base_url({"filters": [{"factoryCode": "TMS"}]}) == PROD_TMS)
# Ma co nhung chua cau hinh: giu hanh vi cu (viec B10e), khong doi o B10g
check("3 ma la chua cau hinh -> lui nhu cu (B10e)",
      ad._resolve_base_url({"filters": {"factoryCode": "XYZ9"}}) == FALLBACK)


# ------------------------------------------------------------------ 4. chat /analyze qua planner THAT
class Ctx:
    """Bo nho phien gia. merge KHONG chen _saved_context -> guard thay nha may trong phien (get_context) nhung
    semantic resolver khong. E158: tren duong phieu, app giai nha may phien vao ke hoach (xem 4b) —
    khong con ke hoach toi tang du lieu ma thieu factoryCode khi phien da co nha may."""
    saved = {}

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return dict(Ctx.saved)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


class Groq:
    calls = 0

    @staticmethod
    async def chat_async(payload, timeout):
        Groq.calls += 1
        raise RuntimeError("b10g: khong duoc goi Groq")


TICKET_FACTORY = ""  # factory the selector fills from the request context only


def _ticket_for(q):
    """The ticket a correct selector emits for the section-4 questions: the
    data tool with the September 2026 frame and the line split. The factory
    comes only from the request context (TICKET_FACTORY, set by ask()); the
    saved session factory must NOT leak into the ticket — that is what 4b
    checks."""
    period = (tk.named_day("September 2026", month="September", year="2026")
              if "September" in q else
              tk.named_day("tháng 9/2026", month="tháng 9", year="2026"))
    tool = "ton_kho" if "tồn kho" in q else "san_luong"
    return tk.ticket(tool, factory=TICKET_FACTORY, tf=period, group_by=["line"])




async def fake_record(**kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


ROUTE = []


def fake_route(messages, *a, **kw):
    ROUTE.append(messages)
    return "TRA LOI GIA"


class LogCap(logging.Handler):
    def __init__(self):
        super().__init__(logging.INFO)
        self.lines = []

    def emit(self, record):
        try:
            self.lines.append(record.getMessage())
        except Exception:
            self.lines.append(str(record.msg))


CAP = LogCap()
PLANS = []
REAL = {"has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async,         "analysis": synthesis.generate_analysis, "ctx": appmod.context_manager, "record": history.record_exchange,
        "route": llm_router.route_llm, "data_phase": appmod.planner._data_phase}


async def spy_data_phase(execution_plan):
    PLANS.append(json.loads(json.dumps(execution_plan, default=str)))
    return await REAL["data_phase"](execution_plan)


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    fs.install(_ticket_for)  # E158: the selector answers with a ticket, never with a legacy plan
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    llm_router.route_llm = fake_route
    appmod.planner._data_phase = spy_data_phase   # chi ghi lai ke hoach roi goi ham THAT
    logging.getLogger().addHandler(CAP)
    logging.getLogger().setLevel(logging.INFO)


def restore():
    mes_gateway.request = REAL_REQ
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    synthesis.generate_analysis = REAL["analysis"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    try:
        del appmod.planner._data_phase   # bo thuoc tinh instance -> ve phuong thuc lop
    except AttributeError:
        pass
    logging.getLogger().removeHandler(CAP)
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(text, ctx_extra=None, saved=None, locale="vi"):
    global TICKET_FACTORY
    TICKET_FACTORY = str((ctx_extra or {}).get("factoryCode") or "")
    MES.urls = []
    PLANS.clear()
    CAP.lines = []
    Ctx.saved = dict(saved or {})
    ctx = {"locale": locale, "session_id": "b10g"}
    ctx.update(ctx_extra or {})
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", **(ctx or {})}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:
        body = {}
    return r.status_code, body


HOI_VI = appmod._hoi_nha_may("vi")
HOI_EN = appmod._hoi_nha_may("en")

try:
    install()
    # 4a. Guard cu (khong nha may o dau ca) van hoi bang cung cau chu
    code, body = ask("sản lượng theo line tháng 9/2026")
    check("4a HTTP 200 (%s)" % code, code == 200)
    check("4a needs_factory True (%s)" % body.get("needs_factory"), body.get("needs_factory") is True)
    check("4a cau hoi nha may chung", body.get("chat_text") == HOI_VI)
    check("4a 0 luot HTTP (%s)" % MES.urls, MES.urls == [])
    check("4a cau chu guard cu giu nguyen",
          HOI_VI.startswith("Bạn muốn xem dữ liệu nhà máy nào?\n• **TMS** hoặc **DJVN**")
          and "FAC01_CLOUD" in HOI_VI and HOI_EN.startswith("Which factory should I query?"))

    # 4b. E158 change (cu -> moi, ly do): the session DOES carry a factory
    # (TMS) here, and on the ticket path the app resolves it into the plan —
    # the no-ticket path lost it, so the old test asked again and the B10g
    # net caught the factory-less plan. The user now gets TMS data instead
    # of being asked again; nothing is guessed (the factory is the session's
    # own). The B10g net itself is untouched; it is simply no longer
    # reachable through /analyze when the session carries a factory.
    for q in ("sản lượng theo line tháng 9/2026", "tồn kho tháng 9/2026"):
        code, body = ask(q, saved={"factory_code": "TMS"})
        check("4b %r HTTP 200 (%s)" % (q, code), code == 200)
        check("4b %r khong needs_factory (%s)" % (q, body.get("needs_factory")),
              not body.get("needs_factory"))
        check("4b %r tra loi du lieu nha may TMS, ky 09/2026 (%s)" % (q, body.get("chat_text")),
              "TMS" in (body.get("chat_text") or "") and "09/2026" in (body.get("chat_text") or ""))
        check("4b %r di qua planner THAT (%d ke hoach)" % (q, len(PLANS)), len(PLANS) >= 1)
        check("4b %r ke hoach co factoryCode TMS (%s)" % (q, [p.get("filters") for p in PLANS]),
              bool(PLANS) and all(isinstance(p.get("filters"), dict)
                                  and p["filters"].get("factoryCode") == "TMS" for p in PLANS))
        check("4b %r goi MES base TMS (%s)" % (q, MES.urls[:2]),
              bool(MES.urls) and all(u.startswith(PROD_TMS + "/") for u in MES.urls))
        check("4b %r khong traceback" % q, "Traceback" not in json.dumps(body, ensure_ascii=False))
        check("4b %r 0 luot Groq (%d)" % (q, Groq.calls), Groq.calls == 0)

    # 4c. tieng Anh: cung khoi, ban en, dung nha may phien TMS
    code, body = ask("production by line in September 2026", saved={"factory_code": "TMS"}, locale="en")
    check("4c HTTP 200 en (%s)" % code, code == 200)
    check("4c en khong needs_factory, tra loi TMS (%s)" % body.get("chat_text"),
          not body.get("needs_factory") and "TMS" in (body.get("chat_text") or ""))

    # 4d. Co nha may that -> khong hoi, goi MES base TMS (khong duoc lui ve FAC01 / fallback)
    code, body = ask("sản lượng theo line tháng 9/2026", ctx_extra={"factoryCode": "TMS"})
    check("4d HTTP 200 (%s)" % code, code == 200)
    check("4d khong needs_factory (%s)" % body.get("needs_factory"), not body.get("needs_factory"))
    check("4d goi MES base TMS (%s)" % MES.urls[:2],
          bool(MES.urls) and all(u.startswith(PROD_TMS + "/") for u in MES.urls))
finally:
    restore()

print("%s — %d loi (%d kiem)" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
