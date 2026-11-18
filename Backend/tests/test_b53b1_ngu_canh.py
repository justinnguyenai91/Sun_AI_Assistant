# -*- coding: utf-8 -*-
"""B53b1 — ngu canh hoi thoai tat dinh (0 luot LLM quyet dinh cac thu sau):

A. tool_selector.reconcile_with_text keeps the LLM ticket's line code
   (1B.5/GS E509: code never reads the raw question for it).
B. group_by (chia_theo, e.g. month next to line) comes from the LLM ticket,
   not from comparison words in the question (H03.3, ticket source).
C. Cau cho ky trong Redis (H13.2): hoi lai ky -> luu cau goc; luot sau chi co ky -> ghep, xoa khoa; Redis tat -> nhu cu.
D. decision.filters {factoryCode, from, to} (+ entity) cho hoi lai ten goi (H05.1) va hoi ve bang cu (H03.2).
E. Dot bien: bo tung dong sua -> bo test phai bat. E1/E1b retired:
   1B.5/E509 code never reads the raw question (_ma_line_chu_va_so and
   _ky_tu_an_canh_ma have no caller in app/).

Chay:  python tests/test_b53b1_ngu_canh.py   (tu thu muc Backend). Khong goi Groq / MES / Redis / DB that.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import io
import json
import logging
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b53b1"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB53b1-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b53b1:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import context_manager as cm_mod  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def rec(text, gb=None, ctx=None, tool="san_luong", line=None, factory="TMS"):
    """reconcile_with_text on a fake LLM ticket (1B.5/GS E509): line, factory
    and group_by are ticket fields. The raw question text is NOT their
    source; it only supplies the period frame / saved-context period."""
    t = ts.tool_by_name(tool)
    args = {"factory": factory}
    if gb is not None:
        args["group_by"] = list(gb)
    if line:
        args["line"] = line
    plan = {"kind": "data", "tool": tool, "entity": t["entity"], "args": args}
    return ts.reconcile_with_text(plan, text, ctx or {})["args"]


# Ky tu vo hinh (Cf) / U+FFFD / Cc chen trong hoac dinh lien ma: viet bang chr() — khong dan ky tu that (quy tac 8)
ZWNJ, SHY, WJ, FFFD, LRM, ZWJ, BOM = (chr(0x200C), chr(0x00AD), chr(0x2060), chr(0xFFFD), chr(0x200E),
                                      chr(0x200D), chr(0xFEFF))
CF_MA = ("line MO0" + ZWNJ + "1", "line M" + SHY + "O01", "line MO01" + WJ, "line MO" + FFFD + "01",
         "line MO01" + LRM + " nhé", "line MO0" + ZWJ + "1", "line" + BOM + "MO01", "line MO" + chr(0) + "01")

T78 = {"last_time_from": "2026-07-01", "last_time_to": "2026-08-31", "last_entity": "production"}
T8 = {"last_time_from": "2026-08-01", "last_time_to": "2026-08-31", "last_entity": "production"}


# ============================================================================ A. line tu cau
def phan_a():
    # 1B.5/GS E509: the ticket (not the question) carries line/factory.
    a = rec("riêng line MO01 thì sao?", ["line"], T78, line="MO01")
    check("A1 phieu line MO01 -> line=MO01 (%s)" % a, a.get("line") == "MO01")
    check("A1 giu ky ke thua T7-T8", (a.get("from"), a.get("to")) == ("2026-07-01", "2026-08-31"))
    a = rec("riêng line MO01 thì sao?", ["line"], T78, line="MO01")
    check("A2 phieu line MO01 -> giu MO01 (%s)" % a.get("line"), a.get("line") == "MO01")
    # A3 retired: 1B.5/E509 code never reads the raw question (lowercase
    # normalisation was a text-extraction mechanism).
    # A4 retired: 1B.5/E509 code never reads the raw question (NBSP handling
    # was a text-extraction mechanism).
    a = rec("line SH01 DJVN tháng 8/2026", ["line"], line="SH01", factory="DJVN")
    check("A5 phieu DJVN + line SH01 (%s)" % a, a.get("factory") == "DJVN" and a.get("line") == "SH01")

    # A6: ticket carries no line -> reconcile invents none from the text.
    # Retired from this loop (text-extraction mechanisms, 1B.5/E509):
    # 'line SHAFT' / 'line 8' / 'line 2' (letters+digits rule), 2-code
    # questions, ZWSP/Cf-contaminated codes, fullwidth codes, 'ſ01'/'K01'.
    for q in ("line nào giảm nhiều nhất?", "sản lượng theo line", "", "   "):
        a = rec(q, ["line"], T78)
        check("A6 phieu khong line -> khong dat line: %r (%s)" % (q, a.get("line")), not a.get("line"))
    # Ticket carries no line (LLM saw 2 codes, filled none) -> keep none.
    a = rec("line FC01 và FC02 tháng 8/2026", ["line"])
    check("A7 phieu khong line (2 ma) -> bo line (%s)" % a.get("line"), not a.get("line"))
    # Cau khong neu ma: giu line LLM (khong doi hanh vi cu)
    a = rec("sản lượng tháng 8/2026", ["line"], line="CA01")
    check("A8 cau khong neu ma -> giu line LLM (%s)" % a.get("line"), a.get("line") == "CA01")
    # FC01 + "3 ngay" la so luong, khong phai ma thu hai
    a = rec("line FC01 và 3 ngày gần đây", ["line"])
    check("A9 'FC01 va 3 ngay' -> FC01 (%s)" % a.get("line"), a.get("line") == "FC01")
    # E300 (E312/E554): hoi_sau selection is ticket-first; the same
    # expectations now run on hand tickets through _rule_tool_params
    # (the frame names the lines; the text is only the varying input).
    def _hs_a(items):
        return {"kind": "data", "tool": "hoi_sau", "entity": "root_cause", "args": {},
                "khung": {"chi_so": ["defect_count"],
                          "doi_tuong": [{"loai": "line", "nguyen_van": v} for v in items]}}
    p = ts._rule_tool_params(_hs_a(("FC01", "FC02")), "vì sao lỗi line FC01 và FC02 tháng 9/2026 tăng?", {})
    check("A10 hoi_sau 2 ma -> missing line + 2 lua chon (%s)" % p,
          p and p.get("missing") == ["line"] and p.get("line_options") == ["FC01", "FC02"])
    p = ts._rule_tool_params(_hs_a(("FC01",)), "vì sao lỗi line FC01 tháng 9/2026 tăng?", {})
    check("A11 hoi_sau 1 ma -> line FC01", p and p["args"].get("line") == "FC01")
    p = ts._rule_tool_params(_hs_a(("3",)), "vì sao lỗi line 3 tháng 9/2026 tăng?", {})
    check("A12 hoi_sau 'line 3' van nhan (ma so thu tu, hanh vi cu)", p and p["args"].get("line") == "3")
    # ke hoach khong phai data / text rong: khong dung
    plan = {"kind": "about_result"}
    check("A13 kind about_result -> nguyen ven", ts.reconcile_with_text(plan, "line MO01", {}) == {"kind": "about_result"})
    # ReDoS: chuoi dai
    for q in ("line " + "a1" * 1000, "line FC01" + " và FC0" * 300, "line " * 400, "riêng line MO01" + "\xa0" * 2000):
        t0 = time.process_time()
        rec(q, ["line"], T78)
        dt = time.process_time() - t0
        check("A14 ReDoS %d ky tu < 0.5 s (%.3f)" % (len(q), dt), dt < 0.5)
    # Ma nam sau ky tu 2000: khong xet (cat truoc khi do)
    a = rec("x" * 2000 + " line MO01", ["line"], T78)
    check("A15 ma sau 2000 ky tu -> khong dat (%s)" % a.get("line"), not a.get("line"))


# ============================================================================ B. chieu thang
def phan_b():
    a = rec("line nào giảm nhiều nhất?", ["line", "month"], T78)
    check("B1 phieu [line, month] + ky T7-T8 (%s)" % a.get("group_by"), a.get("group_by") == ["line", "month"])
    a = rec("line nào giảm nhiều nhất?", ["line"], T8)
    check("B2 chi T8 -> [line] (%s)" % a.get("group_by"), a.get("group_by") == ["line"])
    a = rec("line nào giảm nhiều nhất?", ["line", "month"], dict(T78, last_group_by=["line"]))
    check("B3 phieu [line, month] + ky T7-T8 (%s)" % a.get("group_by"),
          a.get("group_by") == ["line", "month"])
    a = rec("line nào cao nhất?", ["line"], T78)
    check("B4 khong co tu tang/giam -> [line] (%s)" % a.get("group_by"), a.get("group_by") == ["line"])
    for q in ("line nào tăng mạnh nhất?", "line nào chênh lệch lớn nhất?", "line nao giam nhieu nhat",
              "which line dropped the most?", "LINE NÀO GIẢM?"):
        a = rec(q, ["line", "month"], T78)
        check("B5 phieu [line, month] %r (%s)" % (q, a.get("group_by")), a.get("group_by") == ["line", "month"])
    a = rec("tầng 2 line nào cao nhất?", ["line"], T78)
    check("B6 'tang' (tầng) khong tinh (%s)" % a.get("group_by"), a.get("group_by") == ["line"])
    a = rec("line nào giảm nhiều nhất quý 3/2026?", ["line", "month"],
            {"last_time_from": "2026-07-01", "last_time_to": "2026-09-30"})
    check("B7 phieu [line, month] + ky Q3 (%s)" % a, a.get("group_by") == ["line", "month"])
    a = rec("line nào giảm nhiều nhất?", ["line", "model"], T78)
    check("B8 da du 2 chieu -> khong them (%s)" % a.get("group_by"), a.get("group_by") == ["line", "model"])
    a = rec("model nào giảm nhiều nhất?", ["model"], T78)
    check("B9 khong co line -> khong them (%s)" % a.get("group_by"), a.get("group_by") == ["model"])
    a = rec("line nào giảm nhiều nhất?", ["line"], {"last_time_from": "Invalid Date", "last_time_to": "2026-08-31"})
    check("B10 ky hong -> khong them (%s)" % a.get("group_by"), a.get("group_by") == ["line"])
    a = rec("line nào giảm nhiều nhất?", ["line", "month"], {"last_time_from": "2025-12-01", "last_time_to": "2026-01-31"})
    check("B11 phieu [line, month] + ky T12-T1 (%s)" % a.get("group_by"), a.get("group_by") == ["line", "month"])
    a = rec("loại lỗi nào tăng nhiều nhất theo line?", ["line", "symptom"], T78, tool="loi")
    check("B12 phieu [line, symptom] (%s)" % a.get("group_by"),
          a.get("group_by") == ["line", "symptom"])
    check("B13 _so_thang", (ts._so_thang("2026-07-01", "2026-08-31"), ts._so_thang("2026-08-01", "2026-08-31"),
                             ts._so_thang("2026-08-31", "2026-07-01"), ts._so_thang(None, None),
                             ts._so_thang("2025-12-31", "2026-01-01")) == (2, 1, 0, 0, 2))
    q = "line nào giảm " + "giảm " * 400
    t0 = time.process_time()
    rec(q, ["line"], T78)
    check("B14 ReDoS cau dai < 0.5 s", time.process_time() - t0 < 0.5)


# ============================================================================ C/D. qua /analyze
class FakeCache:
    def __init__(self):
        self.store, self.ttl, self.log = {}, {}, []

    async def get(self, key):
        self.log.append(("get", key))
        return self.store.get(key)

    async def set(self, key, value, ttl=3600):
        self.log.append(("set", key))
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))
        self.ttl[key] = ttl

    async def delete(self, key):
        self.log.append(("del", key))
        self.store.pop(key, None)


class Ctx:
    saved = {}
    users = []
    # 1B.5: seeded HISTORY turns for the selector window (recent_turns); the
    # app reads the ask_back turn from here, the LLM answers it.
    turns = []

    async def recent_turns(self, session_id, user_id=None, limit=3, exclude_request_id=None):
        # The base fake has no recent_turns at all: the app treats an
        # unreadable window (AttributeError -> no "history" key) differently
        # from a readable-but-empty one (the rewriter falls to chat, so
        # D10-D12 lose their saved-context filters). Only answer while turns
        # are seeded (C2/C5); otherwise raise like the base fake.
        if not Ctx.turns:
            raise AttributeError("recent_turns")
        if int(limit) <= 0:
            return []
        return list(Ctx.turns)[-int(limit):]

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        if kw.get("role") == "user":
            Ctx.users.append(kw.get("content"))

    async def get_context(self, session_id):
        return dict(Ctx.saved)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


class Groq:
    plan = None
    asked = []

    @staticmethod
    async def chat_async(payload, timeout):
        msgs = payload.get("messages") or []
        if msgs and "CONG CU:" in str(msgs[0].get("content")) and Groq.plan is not None:
            Groq.asked.append(str(msgs[-1].get("content")))
            return {"choices": [{"message": {"content": json.dumps(Groq.plan)}}]}
        raise RuntimeError("b53b1: khong goi LLM ngoai chon cong cu")


async def fake_request(method, url, **kw):
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


async def fake_intent(query):
    return {"intent": "statistic", "source": "b53b1"}


async def fake_none(*a, **kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
        "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
        "analysis": synthesis.generate_analysis, "request": mes_gateway.request,
        "stale": cm_mod.CONTEXT_STALE_HOURS}


def cache_gia(on=True):
    if on:
        RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete
    else:
        RC.get, RC.set, RC.delete = REAL["get"], REAL["set"], REAL["delete"]


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    appmod.context_manager = Ctx()
    history.record_exchange = fake_none
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    mes_gateway.request = fake_request
    cache_gia(True)


def restore():
    cache_gia(False)
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    synthesis.generate_analysis = REAL["analysis"]
    mes_gateway.request = REAL["request"]
    cm_mod.CONTEXT_STALE_HOURS = REAL["stale"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


client = TestClient(appmod.app, raise_server_exceptions=False)
SID = "b53b1-phien"


def ask(text, plan, saved=None, factory="TMS", sid=SID, extra=None):
    Groq.plan, Groq.asked = plan, []
    # ket qua chon cong cu da nho (toolsel:*) se bo qua LLM -> xoa de dem duoc cau LLM nhan
    for k in [k for k in FC.store if k.startswith("toolsel:")]:
        FC.store.pop(k, None)
    Ctx.saved, Ctx.users = dict(saved or {}), []
    ctx = {"locale": "vi", "session_id": sid}
    if factory:
        ctx["factoryCode"] = factory
    ctx.update(extra or {})
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", **(ctx or {})}}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


P_SL_LINE = {"kind": "data", "tool": "san_luong", "args": {"group_by": ["line"]}}
KEY = "cho_ky:" + SID


def _cau_cho(raw):
    """B102b v2: khoa cho_ky luu JSON {cau, thieu}; khoa dang cu la chuoi tron."""
    try:
        return json.loads(raw)["cau"] if isinstance(raw, str) and raw.startswith("{") else (raw or "")
    except Exception:
        return ""


# 1B.5: the pending question now lives in the selector HISTORY window, not in
# a Redis key. A seeded ask_back turn (question + answer query_type ask_back)
# is the full fake ticket for the merge cases below.
ASK_BACK_TURN = {"question": "sản lượng theo line",
                 "answer": {"query_type": "ask_back", "entity": None,
                            "execution_plan": None, "result_rows": None}}


def phan_c():
    # C1. H13.1 hoi lai ky -> hoi lai, khong luu khoa Redis nua (1B.5)
    FC.store.clear()
    cm_mod.CONTEXT_STALE_HOURS = 8.0
    code, body = ask("sản lượng theo line", P_SL_LINE)
    check("C1 needs_period (%s %s)" % (code, body.get("needs_period")), code == 200 and body.get("needs_period") is True)
    # retired: 1B.5 removed _cho_ky_luu (C1 luu cau cho + TTL 8 gio: the pending
    # question is no longer written to Redis; the ask_back turn lives in HISTORY).
    # C2. H13.2 "thang 8/2026" -> selector HISTORY answers the ask_back turn (1B.5)
    Ctx.turns = [ASK_BACK_TURN]
    try:
        code, body = ask("tháng 8/2026", P_SL_LINE)
    finally:
        Ctx.turns = []
    check("C2 HISTORY carries the ask_back turn (%s)" % Groq.asked,
          len(Groq.asked) == 1 and "sản lượng theo line" in Groq.asked[0]
          and "type=ask_back" in Groq.asked[0])
    check("C2 lich su luu cau goc 'tháng 8/2026' (%s)" % Ctx.users, Ctx.users[:1] == ["tháng 8/2026"])
    check("C2 khong hoi lai ky nua", code == 200 and not body.get("needs_period"))
    # C3. luot sau chi co ky nhung KHONG con cau cho -> nhu cu
    code, body = ask("tháng 9/2026", P_SL_LINE)
    check("C3 khong cau cho -> cau nguyen ban (%s)" % Groq.asked,
          len(Groq.asked) == 1 and Groq.asked[0].endswith("CAU HOI: tháng 9/2026"))
    # C4. doi chu de -> khong ghep (luot sau 'thang 9' khong ghep cau cu)
    code, body = ask("lỗi theo line tháng 8/2026", {"kind": "data", "tool": "loi", "args": {"group_by": ["line"]}})
    check("C4 cau co noi dung khac -> khong ghep (%s)" % Groq.asked,
          Groq.asked and Groq.asked[0].endswith("CAU HOI: lỗi theo line tháng 8/2026"))
    # retired: 1B.5 removed _cho_ky_ghep (C4 khoa bi xoa khi doi chu de: no Redis
    # key is written or deleted any more; the topic change is visible in HISTORY).
    # C5. ky co dau cau, NBSP, tieng Anh, tieng Han -> van hieu ky, khong hoi lai
    Ctx.turns = [ASK_BACK_TURN]
    try:
        for ans in ("tháng 8/2026.", "  tháng\xa08/2026 ?", "August 2026", "2026\ub144 8\uc6d4",
                    "\u200btháng 8/2026\ufeff"):
            code, body = ask(ans, P_SL_LINE)
            check("C5 %r -> HISTORY ask_back + no ask_back (%s)" % (ans, Groq.asked),
                  Groq.asked and "type=ask_back" in Groq.asked[0]
                  and code == 200 and not body.get("needs_period"))
    finally:
        Ctx.turns = []
    # C6. Redis tat (cache that, REDIS_ENABLED=false) -> chay nhu cu, khong loi
    cache_gia(False)
    try:
        code, body = ask("sản lượng theo line", P_SL_LINE)
        check("C6 Redis tat: van hoi lai ky (%s)" % code, code == 200 and body.get("needs_period") is True)
        code, body = ask("tháng 8/2026", P_SL_LINE)
        check("C6 Redis tat: luot sau nhu cu (%s)" % Groq.asked,
              code == 200 and Groq.asked and Groq.asked[0].endswith("CAU HOI: tháng 8/2026"))
    finally:
        cache_gia(True)
    # C7. session_id la (xuong dong / qua dai) -> khong dung lam khoa
    FC.store.clear()
    for sid in ("ab\ncd", "x" * 300):
        ask("sản lượng theo line", P_SL_LINE, sid=sid)
    check("C7 session la -> khong luu khoa (%s)" % list(FC.store), not any(k.startswith("cho_ky:") for k in FC.store))


def phan_c_don_vi():
    # retired: 1B.5 removed _chi_co_moc_thoi_gian (C8, C9: direct unit checks of
    # the removed regex reader; the selector answers the ask_back turn from HISTORY).
    # retired: 1B.5 removed _cho_ky_ghep (C11, C12: direct unit checks of the
    # removed regex merge; merging is now done by the selector HISTORY window).
    # retired: 1B.5 removed _cho_ky_luu (C13, C14: direct unit checks of the
    # removed pending-question write; the question now lives in HISTORY).
    # C10. TTL (living helper _cho_ky_ttl)
    for h, want in ((8.0, 28800), (0.5, 1800), (0.0, 28800), (-3, 28800), (float("nan"), 28800),
                    (float("inf"), 28800), (0.001, 60)):
        cm_mod.CONTEXT_STALE_HOURS = h
        check("C10 TTL CONTEXT_STALE_HOURS=%s -> %d (%d)" % (h, want, appmod._cho_ky_ttl()),
              appmod._cho_ky_ttl() == want)
    cm_mod.CONTEXT_STALE_HOURS = 8.0


def phan_d():
    b = appmod._bo_loc_quyet_dinh
    check("D1 du", b("TMS", "2026-07-01", "2026-08-31") == {"factoryCode": "TMS", "from": "2026-07-01",
                                                             "to": "2026-08-31"})
    check("D2 DJVN, khoang trang + thuong", b(" djvn ", None, None) == {"factoryCode": "DJVN"})
    check("D3 thieu het -> rong (khong FAC01 mac dinh)", b(None, None, None) == {})
    check("D4 nha may la -> bo", b("XYZ", "2026-08-01", "2026-08-31") == {"from": "2026-08-01", "to": "2026-08-31"})
    check("D5 ngay nguoc / hong / thieu mot dau -> bo ky",
          b("TMS", "2026-08-31", "2026-08-01") == {"factoryCode": "TMS"}
          and b("TMS", "Invalid Date", "2026-08-31") == {"factoryCode": "TMS"}
          and b("TMS", "2026-08-01", None) == {"factoryCode": "TMS"})
    check("D6 datetime -> cat ngay", b("TMS", "2026-07-01T00:00:00", "2026-08-31 23:59")["to"] == "2026-08-31")
    check("D7 ma nha may co Cc -> bo", "factoryCode" not in b("TM\x00S", None, None))

    # D8. H05.1 hoi lai ten goi -> decision.filters.factoryCode = TMS + ky tu cau
    code, body = ask("thời gian dừng máy STA01-040 tháng 8/2026",
                     {"kind": "data", "tool": "dung_may", "args": {}})
    dec = body.get("decision") or {}
    check("D8 needs_name (%s)" % body.get("needs_name"), code == 200 and body.get("needs_name") is True)
    check("D8 filters TMS + T8 (%s)" % dec.get("filters"),
          dec.get("filters") == {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-31"})
    check("D8 entity loss_time (%s)" % dec.get("entity"), dec.get("entity") == "loss_time")
    check("D8 khoi clarify khong them link/goi y (B106: kem khoi text cua no)",
          [x.get("type") for x in body.get("blocks") or []] == ["text", "clarify"])
    # D9. GS E521(3): the same question but the LLM cannot be used
    # (tool_plan None) -> llm_busy, 0 planner, 0 MES. Nothing is
    # inferred from the question.
    code, body = ask("thời gian dừng máy STA01-040 tháng 8/2026", None)
    dec = body.get("decision") or {}
    check("D9 tool_plan None -> llm_busy, 0 planner, 0 MES (GS E521(3)) (%s)" % body.get("intent"),
          code == 200 and (body.get("intent") or {}).get("source") == "llm_busy"
          and dec.get("mode") == "chat" and not dec.get("filters")
          and (body.get("planner_result") or {}).get("count") == 0 and Groq.asked == [])
    # D10. H03.2 hoi ve bang cu -> filters tu ngu canh (ky T7-T8, TMS), ca khi co bang va khi khong
    sv = dict(T78, factory_code="TMS", last_group_by=["month"])
    FC.store["session:%s:last_result" % SID] = [{"month": "2026-07", "totalActualQty": 93986},
                                                {"month": "2026-08", "totalActualQty": 50153}]
    code, body = ask("giảm bao nhiêu?", {"kind": "about_result"}, saved=sv)
    dec = body.get("decision") or {}
    check("D10 about_result (%s)" % (body.get("intent"),), code == 200 and dec.get("mode") == "chat")
    check("D10 filters TMS T7-T8 (%s)" % dec.get("filters"),
          dec.get("filters") == {"factoryCode": "TMS", "from": "2026-07-01", "to": "2026-08-31"})
    check("D10 entity production (%s)" % dec.get("entity"), dec.get("entity") == "production")
    FC.store.pop("session:%s:last_result" % SID, None)
    code, body = ask("giảm bao nhiêu?", {"kind": "about_result"}, saved=dict(sv, factory_code="DJVN"))
    dec = body.get("decision") or {}
    check("D11 khong co bang, DJVN -> filters DJVN T7-T8 (%s)" % dec.get("filters"),
          dec.get("filters") == {"factoryCode": "DJVN", "from": "2026-07-01", "to": "2026-08-31"})
    code, body = ask("giảm bao nhiêu?", {"kind": "about_result"},
                     saved={"last_entity": "production", "last_time_from": "2026-08-01"})
    dec = body.get("decision") or {}
    check("D12 ngu canh thieu to + thieu nha may -> filters rong, khong bia (%s)" % dec.get("filters"),
          dec.get("filters") == {})
    # D15. E530(3) huong (b): phien moi (history [], khong saved_ctx) hoi ve
    # bang cu -> about_result ha xuong chat, khong filters, ca 3 ngon ngu.
    for _q15 in ("giảm bao nhiêu?", "by how much did it drop?",
                 "\uc5bc\ub9c8\ub098 \uc904\uc5c8\uc5b4\uc694?"):
        code, body = ask(_q15, {"kind": "about_result"})
        dec = body.get("decision") or {}
        check("D15 phien moi %r -> chat, khong filters (%s %s)" % (_q15, dec.get("mode"), dec.get("filters")),
              code == 200 and dec.get("mode") == "chat" and not dec.get("filters"))
    # U1. Don vi table_on_screen, history rong + saved_ctx.
    check("U1a [] -> {found False}", tr_mod.table_on_screen([]) == {"found": False})
    check("U1b [] + saved_ctx -> None", tr_mod.table_on_screen([], dict(sv)) is None)
    check("U1c [] + {} -> {found False}", tr_mod.table_on_screen([], {}) == {"found": False})
    check("U1d [] + None -> {found False}", tr_mod.table_on_screen([], None) == {"found": False})
    # U5/U6. History khong rong: hanh vi cu, saved_ctx khong doi.
    _today = tr_mod.today_vn()
    _data = {"question": "x", "answer": {"turn_record": {"question_type": "data", "rows": 5, "day": _today}}}
    _chat = {"question": "y", "answer": {"turn_record": {"question_type": "chat", "day": _today}}}
    check("U5 [data] + saved_ctx -> found",
          (tr_mod.table_on_screen([_data], dict(sv)) or {}).get("found") is True)
    check("U6 [data, chat] + saved_ctx -> {found False, last_kind chat}",
          tr_mod.table_on_screen([_data, _chat], dict(sv)) == {"found": False, "last_kind": "chat"})
    # U7-U9. E530(3) V6: _has_saved_ctx theo GIA TRI. Row phien moi THAT
    # HINH (copy dung bo key get_context :575-593, gia tri rong, chi
    # updated_at co gia tri) -> khong phai saved ctx.
    _fresh = {"factory_code": None, "factory_codes": [], "last_time_from": None,
              "last_time_to": None, "last_entity": None, "last_metrics": [],
              "last_group_by": [], "line_codes": [], "model_codes": [],
              "process_types": [], "nguong_gia_dinh": {}, "last_scope_frame": {},
              "updated_at": "2026-11-18T01:00:00"}
    check("U7 [] + row phien moi -> {found False}",
          tr_mod.table_on_screen([], dict(_fresh)) == {"found": False})
    check("U8 [] + row co last_time_from -> None",
          tr_mod.table_on_screen([], dict(_fresh, last_time_from="2026-08-01")) is None)
    check("U8b [] + row co last_entity -> None",
          tr_mod.table_on_screen([], dict(_fresh, last_entity="production")) is None)
    check("U8c [] + row co line_codes -> None",
          tr_mod.table_on_screen([], dict(_fresh, line_codes=["MO01"])) is None)
    check("U9 [] + {} -> {found False}", tr_mod.table_on_screen([], {}) == {"found": False})
    # D15 chay lai voi saved_ctx = row phien moi -> ha about_result xuong chat.
    for _q15r in ("giảm bao nhiêu?", "by how much did it drop?",
                  "\uc5bc\ub9c8\ub098 \uc904\uc5c8\uc5b4\uc694?"):
        code, body = ask(_q15r, {"kind": "about_result"}, saved=dict(_fresh))
        dec = body.get("decision") or {}
        check("D15 row phien moi %r -> chat, khong filters (%s %s)" % (_q15r, dec.get("mode"), dec.get("filters")),
              code == 200 and dec.get("mode") == "chat" and not dec.get("filters"))


# ============================================================================ E. dot bien
def phan_e():
    # E1 retired: 1B.5/E509 code never reads the raw question.
    # _ma_line_chu_va_so has no caller in app/ (the letters+digits rule
    # was a text-extraction mechanism).
    # E1b retired: 1B.5/E509 code never reads the raw question.
    # _ky_tu_an_canh_ma has no caller in app/ (the Cf guard beside a code
    # was a text-extraction mechanism).
    # E2. bo buoc 7 (dem thang = 1) -> B1 hong
    real_st = ts._so_thang
    ts._so_thang = lambda a, b: 1
    try:
        bat = rec("line nào giảm nhiều nhất?", ["line"], T78).get("group_by") == ["line"]
    finally:
        ts._so_thang = real_st
    check("E2 dot bien (khong dem thang) bi phat hien", bat)
    # E3. retired: 1B.5 removed _cho_ky_ghep (mutation "no merge" is meaningless
    # after 1B.5: merging is now done by the selector HISTORY window).
    # E4. bo filters -> D8 hong
    real_b = appmod._bo_loc_quyet_dinh
    appmod._bo_loc_quyet_dinh = lambda *a: {}
    try:
        _c, body = ask("thời gian dừng máy STA01-040 tháng 8/2026", {"kind": "data", "tool": "dung_may", "args": {}})
        bat = ((body.get("decision") or {}).get("filters") or {}).get("factoryCode") != "TMS"
    finally:
        appmod._bo_loc_quyet_dinh = real_b
    check("E4 dot bien (bo decision.filters) bi phat hien", bat)
    # E5. mutation (a): A1 ticket line MO01 -> CA01 -> the A1 check must fail
    # (the result follows the ticket).
    a = rec("riêng line MO01 thì sao?", ["line"], T78, line="CA01")
    check("E5 dot bien (phieu A1 line MO01 -> CA01) bi phat hien", a.get("line") == "CA01")
    # E6. mutation (b): B5 ticket without chia_theo month -> the B5 check
    # must fail (the result follows the ticket).
    a = rec("line nào giảm nhiều nhất?", ["line"], T78)
    check("E6 dot bien (phieu B5 bo month) bi phat hien", a.get("group_by") == ["line"])


try:
    logging.getLogger().setLevel(logging.WARNING)
    install()
    phan_a()
    phan_b()
    phan_c()
    phan_c_don_vi()
    phan_d()
    phan_e()
finally:
    restore()

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
