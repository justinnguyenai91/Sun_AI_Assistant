# -*- coding: utf-8 -*-
"""KHOAN-TON-KHONG-HOI-KY-V1 (M4): ton kho khong neu ky -> ton HIEN TAI, khong hoi ky.

Loi prod 2842faa7: 'ton kho vat tu TMS tren line va o nha cung cap' (mot luot,
phien moi, vi) -> Sun hoi lai ky. Ton kho la anh chup tai mot thoi diem
(tools.yaml ton_kho contract) -> khong neu ky = ton hien tai, khong duoc hoi.

Sua: entity inventory vao _PERIOD_OPTIONAL_ENTITIES (app.py) + dong moc
khong from/to ghi ca ngay dd/mm (khung_tra_loi.py, GS E367).
V2: _ensure_time_range bo qua inventory (decision_engine.py) de /analyze
ton khong ky hien dung moc 'hien tai luc HH:MM ngay dd/mm' thay vi khung
thang mo; ky neu ro (thang 9) giu nguyen.

Test qua DUONG DAY DU POST /analyze voi MES gia (khong IDS): bo chon that
(Groq gia tra plan) -> cong _needs_period_question that -> planner that ->
SupplyService that -> MES gia (mes_gateway.request gia) -> khung that.

PHAT HIEN DO DUOC (2026-11-16, ghi trong CAN-S2, khong sua test cho hop):
- Sau cong, planner mac dinh ky thieu thanh thang-toi-nay
  (decision_engine._ensure_time_range, inventory nam trong
  _TIME_BASED_ENTITIES) -> khung /analyze la ky mo '01/mm/yyyy - dd/mm/yyyy,
  tinh den HH:MM ngay dd/mm - ky dang mo', KHONG phai nhanh khong from/to
  'hien tai luc HH:MM ngay dd/mm' cua dong_khung. DA SUA o V2 (CAN-S2 muc 1):
  _ensure_time_range bo qua inventory; phan_c duoi day kiem moc hien tai
  that qua /analyze, phan_d dot bien bo nhanh bo qua -> khung thang tro lai.
- Bo chon tu suy ky tu CAU (kiem_khung), bo args from/to va khung.thoi_gian
  cua plan script: ky ro phai nam trong cau ('thang 9'), khong script duoc.
  Ngay khong ton tai ('ngay 30 thang 2') bi kep ve thang (thang 2), khong ra
  hoi_lai; khong co cau luot dau nao lam bo chon ra time_result.hoi_lai /
  khung khong_ro cho ton (parser giai duoc hoac ra khong_co; 'bay gio' ra
  hom nay). 'hoi_lai van hoi' chi chung minh duoc o muc cong (phan_a).
- Khung /analyze ton khong co nhan chi so ('**Ton kho**' vang): inventory
  khong co trong ca 3 bang nhan o app.py (_EVENT/_DATA_ENTITY_LABELS,
  _KHUNG_NHAN_RIENG) nen _khung_tu_ke_hoach truyen cs=None vao dong_khung.
  Co san tu truoc, ngoai pham vi M4 (them 1 dong nhan) -> CAN-S2.

Lop dau vao: vi/en/ko ton khong ky (co/khong 'vat tu', co/khong ten nha may,
1 nguon / nhieu nguon line+NCC); ton co ky neu ro trong cau ('thang 9');
san luong khong ky (doi chung: van hoi); nhap_kho khong ky (van hoi);
cau tiep noi co ky luu (nhu cu). Dot bien: bo phan sua -> ca ton khong ky
phai DO (lai hoi ky).

Chay: python tests/test_ton_khong_ky.py (tu thu muc Backend).
0 Groq / MES / Redis / DB that.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import json
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

API_KEY = "khoa-thu-ton-khong-ky"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-ton-kk-gia", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://ton:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import groq_keys, khung_tra_loi as K, llm_router, synthesis  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

USER_TOK = "token-mes-test-ton-kk-gia"
TODAY = te.today_vn()
DDMM = TODAY.strftime("%d/%m")
MONTH = TODAY.strftime("%Y-%m")
TODAY_ISO = TODAY.isoformat()

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))

# ------------------------------------------------------------------ MES gia
class Mes:
    def __init__(self):
        self.reset()

    def reset(self):
        self.calls = []  # (kenh, month) — kenh: wh / line / sup / khac
        self.status = 200

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        if str(url).endswith("/stock-closing-report/search"):
            self.calls.append(("wh", (params or {}).get("month")))
            rows = [{"material": {"code": "M1", "name": "Vat tu M1"}, "currentQty": 10},
                    {"material": {"code": "M2", "name": "Vat tu M2"}, "currentQty": 5}]
        elif str(url).endswith("/line-stock-report/search"):
            self.calls.append(("line", (params or {}).get("month")))
            rows = [{"material": {"code": "M1", "name": "Vat tu M1"}, "currentQty": 4},
                    {"material": {"code": "M2", "name": "Vat tu M2"}, "currentQty": 0}]
        elif str(url).endswith("/supplier-stock-report/search"):
            self.calls.append(("sup", (params or {}).get("month")))
            rows = [{"material": {"code": "M1", "name": "Vat tu M1"}, "currentQty": 6},
                    {"material": {"code": "M2", "name": "Vat tu M2"}, "currentQty": 3}]
        else:
            self.calls.append(("khac:" + str(url), None))
            rows = []
        return mes_gateway.CachedResponse(200, json.dumps({"data": rows}))


MES = Mes()


class Groq:
    plan = None

    @staticmethod
    async def chat_async(payload, timeout):
        msgs = payload.get("messages") or []
        sys_msg = str(((msgs[0] or {}).get("content") if msgs else "") or "")
        if "bo dinh tuyen" in sys_msg:
            return {"choices": [{"message": {"content": json.dumps(Groq.plan)}}]}
        raise RuntimeError("ton-khong-ky: chi duoc goi LLM chon cong cu")


class Ctx:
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

    async def recent_turns(self, *a, **kw):
        return []


async def fake_intent(query):
    return {"intent": "statistic", "source": "ton-khong-ky"}


async def fake_record(**kw):
    return None


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


async def fake_analysis(**kw):
    return "nhan xet gia"


REAL = {
    "request": mes_gateway.request, "has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async,
    "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse, "analysis": synthesis.generate_analysis,
    "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
}


def install():
    mes_gateway.request = MES.request
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    llm_router.route_llm = fake_route


def restore():
    mes_gateway.request = REAL["request"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
    synthesis.generate_analysis = REAL["analysis"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]


client = TestClient(appmod.app, raise_server_exceptions=False)

# Khung /analyze ton khong ky (V2): _ensure_time_range bo qua inventory nen
# plan khong co from/to -> dong_khung chay nhanh khong from/to 'hien tai luc
# HH:MM ngay dd/mm' (vi) / 'current, as of HH:MM on dd/mm' (en) /
# 'hien tai, dd/mm HH:MM co ban' (ko). HIEN_TAI = moc hien tai do; MTD/OPEN
# chi con dung lam kiem am (khung thang mo khong duoc quay lai). Dong_khung
# ghi dd/mm khong nam o nhanh nay, nen regex khong chap '/yyyy'.
HIEN_TAI = {
    "vi": re.compile(r"hiện tại lúc \d{2}:\d{2} ngày " + re.escape(DDMM)),
    "en": re.compile(r"current, as of \d{2}:\d{2} on " + re.escape(DDMM)),
    "ko": re.compile(re.escape("현재, " + DDMM + " ") + r"\d{2}:\d{2} 기준"), 
}
MTD = "01/" + TODAY.strftime("%m/%Y") + " – " + TODAY.strftime("%d/%m/%Y")
OPEN = {"vi": "kỳ đang mở", "en": "period still open", "ko": "진행 중인 기간"}

_ask_n = [0]


def ask(text, plan, locale="vi", factory="TMS", saved=None):
    """POST /analyze day du voi plan da script cho bo chon. Tra (code, body)."""
    _ask_n[0] += 1
    Groq.plan = plan
    Ctx.saved = dict(saved or {})
    MES.reset()
    ctx = {"locale": locale, "session_id": "ton-kk-%d" % _ask_n[0], "mesToken": USER_TOK}
    if factory:
        ctx["factoryCode"] = factory
    r = goi_analyze(client, "/analyze", json={"input": text, "context": ctx},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


def is_clarify(body):
    return (body.get("decision") or {}).get("mode") == "clarify" or bool(body.get("needs_period"))


def first_para(txt):
    return (txt or "").split("\n\n")[0]


def rows_of(body):
    return ((body.get("planner_result") or {}).get("data")) or []


def _khung_that(tool, tg, text):
    """GS E579 (E300): the real frame -- ticket_adapter.to_legacy_obj on an
    LLM-shaped ticket, then hieu_cau.kiem_khung on that legacy obj; the
    ticket's thoi_gian nguyen_van is in the question's own language."""
    from app.planner import ticket_adapter as _ta
    from app.planner.hieu_cau import kiem_khung as _kk
    obj = _ta.to_legacy_obj({"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": ["x"], "thoi_gian": tg})
    return _kk(obj, text, {}) or {}


def plan_ton(frm=None, to=None, khong_ro=False):
    p = {"kind": "data", "tool": "ton_kho", "entity": "inventory", "args": {"factory": "TMS"},
         "khung": _khung_that("ton_kho", {"kieu": "khong_co"}, "tồn kho")}
    if frm and to:
        p["args"]["from"] = frm
        p["args"]["to"] = to
        p["time_result"] = {"from": frm, "to": to}
    if khong_ro:
        p["time_result"] = {"hoi_lai": "khong_ro"}
        p["khung"] = {"thoi_gian": {"kieu": "khong_ro"}}
    return p


def plan_khac(tool, entity):
    return {"kind": "data", "tool": tool, "entity": entity, "args": {"factory": "TMS"},
            "khung": _khung_that(tool, {"kieu": "khong_co"}, "cau hoi du lieu")}


def plan_ton_ky9():
    # GS E579 (E300): for the stated-period case the fake LLM returns a real
    # ticket (the selector rebuilds the frame from the ticket's thoi_gian
    # through kiem_khung and drops a scripted plan's khung/args), carrying
    # the September span in the question's own words.
    return {"loai_cau": "du_lieu", "cong_cu": "ton_kho", "chi_so": [],
            "thoi_gian": {"kieu": "ngay_ten", "nguyen_van": "tháng 9", "thang_nguyen_van": "tháng 9"}}


# ------------------------------------------------------------------ A. cong truc tiep
def phan_a():
    q = appmod._needs_period_question
    base = {"kind": "data", "entity": "inventory", "args": {}}
    check("A ton khong ky -> khong hoi", q(dict(base), {}, time_result={}) is False)
    check("A ton hoi_lai -> van hoi", q(dict(base), {}, time_result={"hoi_lai": "khong_ro"}) is True)
    check("A ton co from/to -> khong hoi",
          q({"kind": "data", "entity": "inventory", "args": {"from": "2026-09-01", "to": "2026-09-30"}},
            {}, time_result={}) is False)
    for ent in ("production", "defect", "oee", "goods_receipt", "goods_issue", "material_coverage"):
        check("A %s khong ky -> van hoi" % ent,
              q({"kind": "data", "entity": ent, "args": {}}, {}, time_result={}) is True)
    check("A ton khung khong_ro -> van hoi",
          q({"kind": "data", "entity": "inventory", "args": {},
             "khung": {"thoi_gian": {"kieu": "khong_ro"}}}, {}, time_result={}) is True)
    # V2: _ensure_time_range bo qua inventory, truc tiep o muc don vi.
    from app.planner import decision_engine as DE
    from app.dw import gio_vn
    p_inv = DE._ensure_time_range({"entity": "inventory", "filters": {"factoryCode": "TMS"}})
    check("A _ensure ton khong ky -> khong gan from/to/time_defaulted",
          "from" not in p_inv.get("filters", {}) and "to" not in p_inv.get("filters", {})
          and "time_defaulted" not in p_inv, p_inv)
    p_inv_ky = DE._ensure_time_range({"entity": "inventory", "filters": {"factoryCode": "TMS",
                                       "from": "2026-09-01", "to": "2026-09-30"}})
    check("A _ensure ton co ky -> giu nguyen",
          p_inv_ky["filters"]["from"] == "2026-09-01" and p_inv_ky["filters"]["to"] == "2026-09-30"
          and "time_defaulted" not in p_inv_ky, p_inv_ky)
    dau, hn = gio_vn.ky_mac_dinh()
    p_sx = DE._ensure_time_range({"entity": "production", "filters": {"factoryCode": "TMS"}})
    check("A _ensure san luong khong ky -> van mac dinh thang-toi-nay",
          p_sx["filters"].get("from") == dau.isoformat() and p_sx["filters"].get("to") == hn.isoformat()
          and p_sx.get("time_defaulted") == {"from": dau.isoformat(), "to": hn.isoformat()}, p_sx)


# ------------------------------------------------------------------ B. dong moc (GS E367)
def phan_b():
    from datetime import datetime
    luc = datetime(2026, 10, 21, 21, 37)
    check("B khung vi co ngay",
          K.dong_khung("tồn kho", "TMS", None, None, "vi", now=luc) == "**Tồn kho** · TMS · hiện tại lúc 21:37 ngày 21/10")
    check("B khung en co ngay",
          K.dong_khung("tồn kho", "TMS", None, None, "en", now=luc) == "**Tồn kho** · TMS · current, as of 21:37 on 21/10")
    check("B khung ko co ngay",
          K.dong_khung("tồn kho", "TMS", None, None, "ko", now=luc) == "**Tồn kho** · TMS · 현재, 21/10 21:37 기준")
    check("B khung co ky giu nguyen",
          "tháng này 01/10/2026 – 31/10/2026" in K.dong_khung("OEE", "DJVN", "2026-10-01", "2026-10-31", "vi", now=luc))


# ------------------------------------------------------------------ C. /analyze day du
def phan_c():
    def khung_ok(body, loc):
        # Khung /analyze ton KHONG co nhan chi so: inventory vang mat trong ca
        # 3 bang nhan o app.py (_EVENT/_DATA_ENTITY_LABELS, _KHUNG_NHAN_RIENG)
        # nen _khung_tu_ke_hoach truyen cs=None vao dong_khung (co san, CAN-S2
        # muc 2, KHONG lam vong nay). Chi kiem: ten nha may + moc hien tai
        # that, va KHONG con khoang thang-toi-nay / nhan ky mo (V2).
        p1 = first_para(str(body.get("chat_text") or ""))
        return ("TMS" in p1 and bool(HIEN_TAI[loc].search(p1))
                and MTD not in p1 and OPEN[loc] not in p1)

    def thang_mes():
        return sorted({m for _k, m in MES.calls if _k in ("wh", "line", "sup")})

    # C1: nguyen van prod — vi, co 'vat tu', co TMS, nhieu nguon line+NCC
    code, b = ask("tồn kho vật tư TMS trên line và ở nhà cung cấp", plan_ton())
    check("C1 200", code == 200, (code, b.get("error")))
    check("C1 khong hoi ky", not is_clarify(b), b.get("decision"))
    check("C1 khung moc hien tai", khung_ok(b, "vi"), first_para(str(b.get("chat_text") or ""))[:200])
    check("C1 MES doc thang hien tai", thang_mes() == [MONTH], MES.calls)
    r1 = [r for r in rows_of(b) if r.get("material_code") == "M1"]
    check("C1 bang co M1 line 4 + NCC 6", len(r1) == 1 and r1[0].get("line_stock_qty") == 4
          and r1[0].get("supplier_stock_qty") == 6, rows_of(b))

    # C2: bo 'vat tu'
    code, b = ask("tồn kho TMS trên line và ở nhà cung cấp", plan_ton())
    check("C2 bo 'vat tu' -> khong hoi ky", code == 200 and not is_clarify(b), (code, b.get("decision")))
    check("C2 khung moc hien tai", khung_ok(b, "vi"), first_para(str(b.get("chat_text") or ""))[:200])

    # C3: 1 nguon (chi tren line), khong neu ten nha may trong cau
    code, b = ask("tồn kho trên line", plan_ton())
    check("C3 1 nguon -> khong hoi ky", code == 200 and not is_clarify(b), (code, b.get("decision")))
    check("C3 khung moc hien tai", khung_ok(b, "vi"), first_para(str(b.get("chat_text") or ""))[:200])
    r3 = [r for r in rows_of(b) if r.get("material_code") == "M1"]
    check("C3 bang co M1 line 4", len(r3) == 1 and r3[0].get("line_stock_qty") == 4, rows_of(b))

    # C4: en
    code, b = ask("inventory stock at TMS on the line and at the supplier", plan_ton(), locale="en")
    check("C4 en -> khong hoi ky", code == 200 and not is_clarify(b), (code, b.get("decision")))
    check("C4 khung en moc hien tai", khung_ok(b, "en"), first_para(str(b.get("chat_text") or ""))[:200])

    # C5: ko
    code, b = ask("TMS 라인 및 공급업체 재고", plan_ton(), locale="ko")
    check("C5 ko -> khong hoi ky", code == 200 and not is_clarify(b), (code, b.get("decision")))
    check("C5 khung ko moc hien tai", khung_ok(b, "ko"), first_para(str(b.get("chat_text") or ""))[:200])

    # C6: ton co ky neu ro TRONG CAU -> duong ton chot ky nhu cu. Ky phai nam
    # trong cau ('thang 9'): bo chon tu suy ky tu cau, bo args from/to script
    # (plan_ton('2026-09-01', '2026-09-30') bi bo, khung ra ky mac dinh).
    code, b = ask("tồn kho TMS tháng 9", plan_ton_ky9())
    check("C6 co ky -> khong hoi ky", code == 200 and not is_clarify(b), (code, b.get("decision")))
    check("C6 khung la ky thang 9", "01/09/2026 – 30/09/2026" in first_para(str(b.get("chat_text") or "")),
          first_para(str(b.get("chat_text") or ""))[:200])
    check("C6 khung khong phai moc hien tai", not HIEN_TAI["vi"].search(first_para(str(b.get("chat_text") or ""))),
          first_para(str(b.get("chat_text") or ""))[:200])
    check("C6 MES doc thang 9", thang_mes() == ["2026-09"], MES.calls)

    # C7: BO o muc /analyze (ly do o docstring): khong co cau luot dau nao lam
    # bo chon ra time_result.hoi_lai / khung khong_ro cho ton; ngay khong ton
    # tai ('ngay 30 thang 2') bi parser kep ve thang 2 roi tra loi binh thuong.
    # 'hoi_lai van hoi' duoc pin o muc cong (phan_a: 'A ton hoi_lai -> van hoi',
    # 'A ton khung khong_ro -> van hoi').

    # C8: san luong khong ky (doi chung) -> VAN hoi ky nhu cu
    code, b = ask("sản lượng TMS", plan_khac("san_luong", "production"))
    check("C8 san luong khong ky -> van hoi ky", code == 200 and is_clarify(b) and b.get("needs_period") is True,
          (code, b.get("decision"), b.get("needs_period")))

    # C9: nhap_kho khong ky (doi chung) -> VAN hoi ky nhu cu (nhap/xuat la theo ky)
    code, b = ask("nhập kho TMS", plan_khac("nhap_kho", "goods_receipt"))
    check("C9 nhap_kho khong ky -> van hoi ky", code == 200 and is_clarify(b) and b.get("needs_period") is True,
          (code, b.get("decision"), b.get("needs_period")))

    # C10: cau tiep noi, ky da luu trong phien -> ke thua ky nhu cu
    saved = {"factory_code": "TMS", "last_entity": "inventory",
             "last_time_from": TODAY_ISO, "last_time_to": TODAY_ISO}
    code, b = ask("tồn kho thì sao", plan_ton(), saved=saved)
    check("C10 tiep noi co ky luu -> khong hoi ky", code == 200 and not is_clarify(b), (code, b.get("decision")))
    check("C10 khung la ky hom nay da luu",
          "hôm nay" in first_para(str(b.get("chat_text") or ""))
          and TODAY.strftime("%d/%m/%Y") in first_para(str(b.get("chat_text") or "")),
          first_para(str(b.get("chat_text") or ""))[:200])


# ------------------------------------------------------------------ D. dot bien
def phan_d():
    """Bo phan sua (inventory ra khoi set) -> ca ton khong ky phai DO."""
    goc = set(appmod._PERIOD_OPTIONAL_ENTITIES)
    try:
        appmod._PERIOD_OPTIONAL_ENTITIES = goc - {"inventory"}
        code, b = ask("tồn kho vật tư TMS trên line và ở nhà cung cấp", plan_ton())
        check("D bo mien -> ton khong ky lai hoi ky", code == 200 and is_clarify(b), (code, b.get("decision")))
        code, b = ask("inventory stock at TMS on the line and at the supplier", plan_ton(), locale="en")
        check("D bo mien (en) -> ton khong ky lai hoi ky", code == 200 and is_clarify(b), (code, b.get("decision")))
    finally:
        appmod._PERIOD_OPTIONAL_ENTITIES = goc
    code, b = ask("tồn kho vật tư TMS trên line và ở nhà cung cấp", plan_ton())
    check("D khoi phuc mien -> ton khong ky lai khong hoi", code == 200 and not is_clarify(b), (code, b.get("decision")))
    # Dot bien V2: bo nhanh bo qua (khoi phuc _ensure_time_range cu: mac dinh
    # thang-toi-nay cho inventory) -> khung thang mo tro lai, khong con moc
    # hien tai; khoi phuc ham goc -> moc hien tai tro lai.
    from app.planner import decision_engine as DE
    goc_ensure = DE._ensure_time_range

    def ensure_cu(plan):
        ent = str(plan.get("entity") or "")
        if ent not in DE._TIME_BASED_ENTITIES:
            return plan
        fs = plan.get("filters") or {}
        if fs.get("from") and fs.get("to"):
            return plan
        from app.dw import gio_vn as _gv
        d_from, d_to = _gv.ky_mac_dinh()
        fs["from"] = d_from.isoformat()
        fs["to"] = d_to.isoformat()
        plan["filters"] = fs
        plan["time_defaulted"] = {"from": fs["from"], "to": fs["to"]}
        return plan
    try:
        DE._ensure_time_range = ensure_cu
        code, b = ask("tồn kho vật tư TMS trên line và ở nhà cung cấp", plan_ton())
        p1 = first_para(str(b.get("chat_text") or ""))
        check("D bo nhanh bo qua -> khung thang tro lai",
              code == 200 and not is_clarify(b) and MTD in p1 and OPEN["vi"] in p1
              and not HIEN_TAI["vi"].search(p1), p1[:200])
    finally:
        DE._ensure_time_range = goc_ensure
    code, b = ask("tồn kho vật tư TMS trên line và ở nhà cung cấp", plan_ton())
    check("D khoi phuc nhanh bo qua -> khung moc hien tai",
          code == 200 and not is_clarify(b) and bool(HIEN_TAI["vi"].search(first_para(str(b.get("chat_text") or "")))),
          first_para(str(b.get("chat_text") or ""))[:200])


try:
    install()
    phan_a()
    phan_b()
    phan_c()
    phan_d()
finally:
    restore()
    for _k, _v in SAVED.items():
        if _v is None:
            os.environ.pop(_k, None)
        else:
            os.environ[_k] = _v

print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)

