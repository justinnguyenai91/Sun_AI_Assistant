# -*- coding: utf-8 -*-
"""B106 tester S1T vong 2 (cham 317fe98, doc lap voi coder va voi test_b106_tester).

Moi ca di qua POST /analyze THAT (TestClient, _analyze_chinh / _scrub_response / build_blocks / record_exchange THAT) va
GET /history/conversations/{sid} THAT (get_conversation THAT); chi gia: Groq (nem loi, dem), bo chon cong cu / viet lai
(du lieu LLM), MES (mes_gateway.request + httpx.AsyncClient.send: 200 rong, dem), Redis chong dup, DB (kho trong bo nho
dung cho record_exchange + get_conversation). 0 Groq / 0 MES that / 0 DB that.

  P. Nam diem tester a3a1289 x vi / en / ko:
     P1 hop dong cot cua tai lieu FE (rong hon test_b64_4_tester da thu hep): 4.2 / 4.3 / 4.8 / 4.11 / 4.12 / 4.13 / 9.3
        chi THEM dong so voi 55c7489; 4.10 moi dong cu con nguyen (duoc noi them chu sau).
     P2 _scrub_response hong / build_blocks nem loi -> qua bat bien.
     P3 /history tin ui_command cu (content = nhan noi bo) -> mo ta lenh theo ngon ngu, khong "[Lệnh giao diện".
     P4 cau hoi lai nha may / ky bang tieng Han khi hoi tieng Han.
     P5 hai notice cung message -> mot khoi text.
  E. Duong loi: build_blocks hong, che hong, ca hai x co / khong chat_text x vi / en / ko (+ lich su luu + /history).
  I. Bat bien ">= 1 khoi text co chu, text_ref dung, khong khoi text rong, khong nhan noi bo" tren MOI duong tra ve da
     di duoc cua /analyze (hoi nha may, hoi ky, lenh giao dien, chat, chat LLM tra rong, du lieu, notice dang_xu_ly) va
     /history (vong tron tu /analyze + tin cu: chi clarify / chi notice / ui / hai notice / tin loi cu rong / legacy).
  M. 12 dot bien (thay ham THAT bang ban sua mot cho, chay lai ca bo) — moi dot bien phai lam HONG it nhat mot ca
     dang DAT o ban goc.
Chay: python tests/test_b106_tester2.py (tu Backend).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import ast
import asyncio
import copy
import io
import json
import logging
import os
import sys
import textwrap
from contextlib import asynccontextmanager

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-b106-tester2"
_BASES = {k: "http://127.0.0.1:1" for k in ("TMS", "DJVN", "FAC01_PROD", "DJVN1_PROD", "FAC01_CLOUD", "DJVN1_CLOUD",
                                            "FAC01", "DJVN1", "FAC01_TEST", "DJVN1_TEST")}
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps(_BASES), "EXTERNAL_API_BASE_URL": "http://127.0.0.1:1",
    "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tok-dich-vu-b106t2",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b106t2:x@127.0.0.1:1/khong_co",
}
os.environ.update(ENV)
for _k in ("MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN", "MES_FACTORY_API_CODES"):
    os.environ.pop(_k, None)
logging.disable(logging.CRITICAL)

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import app as A  # noqa: E402
from app import chong_gui_dup as CGD  # noqa: E402
from app import history as H  # noqa: E402
from app import response_blocks as RB  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.adapters import mes_token as MT  # noqa: E402
from app.ai import groq_keys, llm_router, query_rewriter, synthesis  # noqa: E402
from app.locale_detect import effective_locale  # noqa: E402
from app.models import database as DBMOD  # noqa: E402
from app.models.conversation import Conversation, Message  # noqa: E402
from app.planner import time_expressions as TE  # noqa: E402
from app.planner import tool_selector as TS  # noqa: E402
import _fake_selector as fs  # noqa: E402
import _mig_plan as mp  # noqa: E402

LOI = A._PUBLIC_ERROR_DETAIL["internal_error"]
NHAN_NOI_BO = ("[Lệnh giao diện", "_phan_tl", "_time_note", "error_ly_do", "kiem_so", "data_source", "Traceback",
               "tok-dich-vu-b106t2", "TOKBIMAT")
HANGUL = lambda s: any("가" <= c <= "힣" for c in str(s))  # noqa: E731
_VI_DAU = "ạảãáàâầấậẩẫăằắặẳẵđêềếệểễôồốộổỗơờớợởỡưừứựửữìíỉĩịòóỏõọùúủũụỳýỷỹỵè"
CO_VI = lambda s: any(c in _VI_DAU for c in str(s).lower())  # noqa: E731


def ngon(loc):
    s = str(loc or "vi").lower()
    return "vi" if s.startswith("vi") else ("ko" if s.startswith("ko") else "en")


def dung_ngon_ngu(s, loc):
    g = ngon(loc)
    if g == "ko":
        return HANGUL(s)
    if g == "en":
        return not CO_VI(s) and not HANGUL(s)
    return CO_VI(s) and not HANGUL(s)


# ------------------------------------------------------------------ gia: Groq / MES / Redis / DB / LLM
DEM = {"groq": 0, "mes": 0, "httpx": 0}


async def _groq_async(payload, timeout):
    DEM["groq"] += 1
    raise RuntimeError("b106t2: khong duoc goi Groq")


def _groq_sync(payload, timeout=60.0):
    DEM["groq"] += 1
    raise RuntimeError("b106t2: khong duoc goi Groq")


async def _mes(method, url, *a, **kw):
    DEM["mes"] += 1
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


async def _httpx_send(self, request, *a, **kw):
    DEM["httpx"] += 1
    return httpx.Response(200, json={"data": []}, request=request)


async def _intent(q):
    return {"intent": "statistic", "source": "b106t2"}


async def _rewrite(user_input, saved_ctx, locale="vi", **kw):
    return {"rewritten": user_input, "is_followup": False, "kind": "data_query"}


# 1B gate F: the plan a correct LLM returns per question (verbatim words of the question)
_THANG9 = {"vi": "tháng 9/2026", "en": "September 2026", "ko": "2026년 9월"}
PLANS = {
    "sản lượng theo line tháng 9/2026": mp.plan("san_luong", None, mp.named("tháng 9/2026"), gb="line"),
    "show me the production by line in September 2026": mp.plan("san_luong", None, mp.named("September 2026"), gb="line"),
    "2026년 9월 라인별 생산량": mp.plan("san_luong", None, mp.named("2026년 9월"), gb="line"),
    # no period named -> the product must ask for one
    "sản lượng theo line": mp.plan("san_luong", None, None, gb="line"),
    "show me the production by line": mp.plan("san_luong", None, None, gb="line"),
    "라인별 생산량": mp.plan("san_luong", None, None, gb="line"),
    "xin chào Sun": mp.chat(), "hello, how are you today": mp.chat(), "안녕하세요": mp.chat(),
    "bỏ cột Tên line đi": mp.about(hien_thi={"an_cot": ["line"]}),
    "hide column lineCode": mp.about(hien_thi={"an_cot": ["line"]}),
}


LLM = {"tra": "Xin chào, mình là Sun."}


def _route(*a, **k):
    return LLM["tra"]


async def _analysis(**kw):
    return ""


class Ctx:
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


class _Kq:
    def __init__(self, v):
        self.v = list(v)

    def scalars(self):
        return self

    def all(self):
        return list(self.v)

    def first(self):
        return self.v[0] if self.v else None

    def scalar(self):
        if not self.v:
            return None
        return self.v[0][0] if isinstance(self.v[0], tuple) else self.v[0]


class Kho:
    """DB trong bo nho cho record_exchange + get_conversation + list_conversations THAT (doc tham so WHERE da bien
    dich; thu tu = thu tu them)."""

    def __init__(self):
        self.convs, self.msgs, self.khac = [], [], []

    def _ts(self, stmt):
        try:
            return stmt.compile().params
        except Exception:  # noqa: BLE001
            return {}

    async def execute(self, stmt, *a, **k):
        try:
            mo_ta = stmt.column_descriptions
            sql = str(stmt)
        except Exception:  # noqa: BLE001
            return _Kq([])
        expr = mo_ta[0].get("expr") if mo_ta else None
        ts = self._ts(stmt)

        def ts_(ten):
            return next((v for kk, v in ts.items() if kk.startswith(ten)), None)

        if "FROM conversations" in sql and "messages" not in sql:
            sid, uid = ts_("session_id"), ts_("user_id")
            cs = [c for c in self.convs if (sid is None or c.session_id == sid) and (uid is None or c.user_id == uid)]
            if "count(" in sql.lower():
                return _Kq([(len(cs),)])
            return _Kq(cs if expr is Conversation else [])
        if "FROM messages" in sql and "message_feedback" not in sql:
            cid, role = ts_("conversation_id"), ts_("role")
            ms = [m for m in self.msgs if m.conversation_id == cid and (role is None or m.role == role)]
            if "count(" in sql.lower():
                return _Kq([(len(ms),)])
            if "DESC" in sql:
                ms = ms[::-1]
            if expr is Message:
                return _Kq(ms)
            return _Kq([tuple(getattr(m, d["name"]) for d in mo_ta) for m in ms])
        return _Kq([])

    def add(self, o):
        if isinstance(o, Conversation):
            if o.id is None:
                o.id = len(self.convs) + 1
            self.convs.append(o)
        elif isinstance(o, Message):
            self.msgs.append(o)
        else:
            self.khac.append(o)

    async def flush(self):
        for c in self.convs:
            if c.id is None:
                c.id = self.convs.index(c) + 1

    async def commit(self):
        return None

    async def rollback(self):
        return None

    async def close(self):
        return None


KHO = Kho()


@asynccontextmanager
async def _phien_db():
    yield KHO


class RedisGia:
    """Luot khac dang giu khoa chong dup va khong bao gio xong -> luot nay cho het han -> notice dang_xu_ly."""

    async def set(self, k, v, nx=False, ex=None):
        return False if nx else True

    async def get(self, k):
        return None

    async def exists(self, k):
        return True

    async def delete(self, *k):
        return 0

    async def expire(self, *a):
        return True


REAL = {
    "has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async, "chat_sync": groq_keys.chat_sync,
    "parse": A.intent_parser.parse, "ctx": A.context_manager, "route": llm_router.route_llm,
    "analysis": synthesis.generate_analysis, "mes": mes_gateway.request, "send": httpx.AsyncClient.send,
    "rewrite": query_rewriter.rewrite_query, 
    "db": DBMOD.get_db_session, "redis": CGD._redis, "cho": CGD.CHO_TOI_DA, "chu_ky": CGD.CHU_KY_CHO,
}


def cai_gia():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _groq_async
    groq_keys.chat_sync = _groq_sync
    A.intent_parser.parse = _intent
    A.context_manager = Ctx()
    llm_router.route_llm = _route
    synthesis.generate_analysis = _analysis
    mes_gateway.request = _mes
    httpx.AsyncClient.send = _httpx_send
    query_rewriter.rewrite_query = _rewrite
    fs.install(lambda q: PLANS.get(q))
    DBMOD.get_db_session = _phien_db


def go_gia():
    groq_keys.has_keys, groq_keys.chat_async, groq_keys.chat_sync = REAL["has_keys"], REAL["chat_async"], REAL["chat_sync"]
    A.intent_parser.parse, A.context_manager = REAL["parse"], REAL["ctx"]
    llm_router.route_llm, synthesis.generate_analysis = REAL["route"], REAL["analysis"]
    mes_gateway.request, httpx.AsyncClient.send = REAL["mes"], REAL["send"]
    query_rewriter.rewrite_query = REAL["rewrite"]
    DBMOD.get_db_session = REAL["db"]
    CGD._redis, CGD.CHO_TOI_DA, CGD.CHU_KY_CHO = REAL["redis"], REAL["cho"], REAL["chu_ky"]


CL = TestClient(A.app, raise_server_exceptions=False)
_SO = [0]


def hoi(cau, loc, them=None, llm=None, hong_bb=False, hong_che=False, dup=False, user="u@b106t2"):
    """POST /analyze that. -> (ma, body, sid gui, cac Message assistant luu cho phien do)."""
    _SO[0] += 1
    DEM.update(mes=0, httpx=0)
    sid = "b106t2-%d" % _SO[0]
    ctx = {"locale": loc, "session_id": sid, "userId": user}
    ctx.update(them or {})
    LLM["tra"] = "Xin chào, mình là Sun." if llm is None else llm
    bb, che = RB.build_blocks, MT.scrub_secrets

    def _bb_hong(*a, **k):
        raise RuntimeError("bb hong TOKBIMAT")

    def _che_hong(*a, **k):
        raise RuntimeError("che hong TOKBIMAT")

    if hong_bb:
        RB.build_blocks = _bb_hong
    if hong_che:
        MT.scrub_secrets = _che_hong
    if dup:
        CGD._redis, CGD.CHO_TOI_DA, CGD.CHU_KY_CHO = (lambda: RedisGia()), 0.2, 0.02
    try:
        r = goi_analyze(CL, "/analyze", json={"input": cau, "context": {"mesToken": "token-test-b111-gia", **(ctx or {})}}, headers={"Authorization": "Bearer " + API_KEY})
    finally:
        RB.build_blocks, MT.scrub_secrets = bb, che
        CGD._redis, CGD.CHO_TOI_DA, CGD.CHU_KY_CHO = REAL["redis"], REAL["cho"], REAL["chu_ky"]
    try:
        j = r.json()
    except Exception:  # noqa: BLE001
        j = {}
    sid_tra = j.get("session_id") or sid
    conv = next((c for c in KHO.convs if c.session_id == sid_tra), None)
    luu = [m for m in KHO.msgs if conv is not None and m.conversation_id == conv.id and m.role == "assistant"]
    return r.status_code, j, sid_tra, luu


def lich_su(sid, user="u@b106t2"):
    r = CL.get("/history/conversations/%s" % sid, params={"user_id": user},
               headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


# GS E452: a message stored without its turn locale reopens in the language of its question (history._turn_locale),
# so the stored question is in the conversation language, as when the turn was asked in that conversation.
_OLD_QUESTION = {"vi": "câu cũ", "en": "Show the production of TMS yesterday",
                 "ko": "어제 TMS 생산량"}


def tin_cu(content, response_json, conv_loc):
    """Them mot cuoc tro chuyen co SAN mot tin assistant (luu truoc ban sua) vao kho gia -> sid."""
    _SO[0] += 1
    sid = "b106t2-cu-%d" % _SO[0]
    c = Conversation(session_id=sid, user_id="u@b106t2", factory_code="TMS", locale=conv_loc)
    KHO.add(c)
    KHO.add(Message(conversation_id=c.id, role="user", content=_OLD_QUESTION.get(conv_loc, "câu cũ"),
                    request_id="rq-%d" % _SO[0]))
    KHO.add(Message(conversation_id=c.id, role="assistant", content=content, response_json=response_json,
                    request_id="rq-%d" % _SO[0]))
    return sid


# ------------------------------------------------------------------ kiem
class Bo:
    def __init__(self):
        self.sai, self.tong = [], 0

    def check(self, ten, ok, info=None):
        self.tong += 1
        if not ok:
            self.sai.append((ten, "" if info is None else repr(info)[:500]))


def kiem_bat_bien(B, tag, bl):
    """Hop dong v2 (tai lieu FE muc 4, quy tac 5 + 6) tren MOT danh sach blocks FE nhan."""
    if not isinstance(bl, list):
        B.check(tag + ": blocks la list", False, bl)
        return
    texts = [b for b in bl if isinstance(b, dict) and b.get("type") == "text"]
    B.check(tag + ": >=1 khoi text co chu", any(str(b.get("content") or "").strip() for b in texts), bl)
    B.check(tag + ": khong khoi text rong", all(str(b.get("content") or "").strip() for b in texts), bl)
    ids = [str(b.get("id")) for b in bl if isinstance(b, dict) and b.get("id") is not None]
    B.check(tag + ": id khong trung", len(ids) == len(set(ids)), ids)
    for i, b in enumerate(bl):
        if not isinstance(b, dict) or b.get("type") not in ("clarify", "notice"):
            continue
        ref = b.get("text_ref")
        j = next((k for k, x in enumerate(bl) if x.get("type") == "text" and x.get("id") == ref), None)
        B.check(tag + ": %s co text_ref tro khoi text co that" % b.get("type"), ref is not None and j is not None, bl)
        if j is None:
            continue
        B.check(tag + ": khoi text cua %s dung truoc no" % b.get("type"), j < i, bl)
        dau = next(k for k, x in enumerate(bl) if x.get("text_ref") == ref)
        B.check(tag + ": khoi mang chu DAU TIEN tro khoi text dung ngay sau khoi text do", dau == j + 1, bl)
        noi = str(bl[j].get("content") or "")
        if b.get("type") == "notice":
            B.check(tag + ": text cua notice = message", noi.strip() == str(b.get("message") or "").strip(), bl)
        else:
            B.check(tag + ": text cua clarify chua cau hoi + moi lua chon",
                    str(b.get("question") or "").strip() in noi
                    and all(str(o.get("label") or o.get("value")) in noi for o in b.get("options") or []), bl)
    s = json.dumps(bl, ensure_ascii=False)
    B.check(tag + ": khong nhan noi bo trong blocks", not any(n in s for n in NHAN_NOI_BO), s[:300])


def chu_cua(bl):
    return "\n".join(str(b.get("content") or "") for b in bl if b.get("type") == "text")


def kiem_luot(B, tag, ma, j, luu, sid, co_luu=True, user="u@b106t2"):
    """Mot luot /analyze: 200, bat bien, khong lo nhan noi bo, lich su luu + /history vong tron."""
    B.check(tag + ": HTTP 200", ma == 200, (ma, j))
    bl = j.get("blocks")
    kiem_bat_bien(B, tag, bl)
    s = json.dumps(j, ensure_ascii=False)
    B.check(tag + ": body khong lo nhan / khoa noi bo", not any(n in s for n in NHAN_NOI_BO),
            [n for n in NHAN_NOI_BO if n in s])
    B.check(tag + ": response_version 2 + request_id", j.get("response_version") == 2 and bool(j.get("request_id")), j)
    if not co_luu:
        return
    B.check(tag + ": luu dung 1 tin assistant", len(luu) == 1, len(luu))
    if len(luu) != 1:
        return
    m = luu[0]
    B.check(tag + ": Message.content khong rong", bool(str(m.content or "").strip()), m.content)
    B.check(tag + ": response_json.blocks = blocks tra FE", (m.response_json or {}).get("blocks") == bl)
    mh, jh = lich_su(sid, user)
    B.check(tag + ": /history 200", mh == 200, (mh, jh))
    tin = [x for x in (jh.get("messages") or []) if x.get("role") == "assistant"]
    B.check(tag + ": /history co 1 tin assistant", len(tin) == 1, jh)
    if tin:
        kiem_bat_bien(B, tag + " /history", (tin[0].get("response") or {}).get("blocks"))
        B.check(tag + " /history: blocks = luc tra loi", (tin[0].get("response") or {}).get("blocks") == bl,
                ((tin[0].get("response") or {}).get("blocks"), bl))
        st = json.dumps(tin[0], ensure_ascii=False)
        B.check(tag + " /history: khong lo nhan noi bo", not any(n in st for n in NHAN_NOI_BO), st[:300])


LOCS = ("vi", "en", "ko")
# Cau hoi du dai de bo nhan ngon ngu (locale_detect) giu dung ngon ngu: giao dien en + cau ngan -> vi (B53, co tu truoc)
CAU_NHA_MAY = {"vi": "sản lượng theo line tháng 9/2026", "en": "show me the production by line in September 2026",
               "ko": "2026년 9월 라인별 생산량"}
CAU_KY = {"vi": "sản lượng theo line", "en": "show me the production by line", "ko": "라인별 생산량"}
CAU_UI = {"vi": "bỏ cột Tên line đi", "en": "hide column lineCode", "ko": "hide column lineCode"}
CAU_CHAT = {"vi": "xin chào Sun", "en": "hello, how are you today", "ko": "안녕하세요"}
NHAN_KY = {"vi": ["Hôm nay", "Hôm qua", "Tuần này", "Tháng này", "Tháng trước"],
           "en": ["Today", "Yesterday", "This week", "This month", "Last month"],
           "ko": ["오늘", "어제", "이번 주", "이번 달", "지난달"]}
MO_TA_UI = {"vi": "Ẩn cột “%s” trong bảng gần nhất.", "en": "Hide column “%s” in the latest table.",
            "ko": "최근 표에서 “%s” 열 숨기기."}


def la_loi_noi_bo(bl):
    return ([b.get("type") for b in bl] == ["text", "notice"] and bl[0].get("content") == LOI
            and bl[1].get("code") == "internal_error" and bl[1].get("message") == LOI and bl[1].get("level") == "error")


def chay_ca_bo():
    B = Bo()
    DEM.update(groq=0)
    # ============================================================== P4 + I: hoi lai nha may / ky that x vi/en/ko
    for loc in LOCS:
        ma, j, sid, luu = hoi(CAU_NHA_MAY[loc], loc)
        tag = "P4 hoi nha may [%s]" % loc
        kiem_luot(B, tag, ma, j, luu, sid)
        bl = j.get("blocks") or []
        B.check(tag + ": needs_factory, khoi [text, clarify]",
                j.get("needs_factory") is True and [b.get("type") for b in bl] == ["text", "clarify"], bl)
        B.check(tag + ": text = _hoi_nha_may(loc) = chat_text",
                chu_cua(bl) == A._hoi_nha_may(loc) == j.get("chat_text"), (chu_cua(bl), j.get("chat_text")))
        B.check(tag + ": dung ngon ngu cau hoi", dung_ngon_ngu(chu_cua(bl), loc), chu_cua(bl))
        B.check(tag + ": dong dau = cau hoi clarify", bl and bl[-1].get("question") == chu_cua(bl).split("\n")[0], bl)
        B.check(tag + ": du 4 nha may trong chu", all(m in chu_cua(bl) for m in ("TMS", "DJVN", "FAC01_CLOUD",
                                                                                "DJVN1_CLOUD")), chu_cua(bl))
        B.check(tag + ": lich su content = cau hoi day du", luu and luu[0].content == A._hoi_nha_may(loc),
                luu and luu[0].content)

        ma, j, sid, luu = hoi(CAU_KY[loc], loc, them={"factoryCode": "TMS"})
        tag = "P4 hoi ky [%s]" % loc
        kiem_luot(B, tag, ma, j, luu, sid)
        bl = j.get("blocks") or []
        B.check(tag + ": needs_period, khoi [text, clarify]",
                j.get("needs_period") is True and [b.get("type") for b in bl] == ["text", "clarify"], (j.get("error"), bl))
        B.check(tag + ": text = _hoi_ky(loc)", chu_cua(bl) == A._hoi_ky(loc), chu_cua(bl))
        B.check(tag + ": dung ngon ngu cau hoi", dung_ngon_ngu(chu_cua(bl), loc), chu_cua(bl))
        B.check(tag + ": 5 nhan ky dung ngon ngu trong chu va tren nut",
                all("**%s**" % n in chu_cua(bl) for n in NHAN_KY[loc])
                and [o.get("label") for o in (bl[-1].get("options") if bl else []) or []] == NHAN_KY[loc], bl)
        B.check(tag + ": 0 luot MES", DEM["mes"] == 0 and DEM["httpx"] == 0, dict(DEM))
    # vi du trong cau hoi ky doc duoc (khong bia vi du ma Sun khong hieu)
    for loc, vd in (("vi", "tháng 8/2026"), ("en", "August 2026"), ("ko", "2026년 8월")):
        f = TE.find(vd)
        B.check("P4 vi du ky %r (%s) doc ra thang 8/2026" % (vd, loc),
                bool(f) and (f["from"], f["to"]) == ("2026-08-01", "2026-08-31"), f)
        B.check("P4 vi du ky %r nam trong cau hoi %s" % (vd, loc), ("*%s*" % vd) in A._hoi_ky(loc))
    for n_ko, n_vi in zip(NHAN_KY["ko"], ["hôm nay", "hôm qua", "tuần này", "tháng này", "tháng trước"]):
        a, b = TE.find(n_ko), TE.find(n_vi)
        B.check("P4 nhan ky ko %r cung khoang voi %r" % (n_ko, n_vi), a and b and (a["from"], a["to"]) == (b["from"], b["to"]))

    # ============================================================== I: lenh giao dien / chat / du lieu / dang_xu_ly
    for loc in LOCS:
        u_ui = "ui-%s-%d@b106t2" % (loc, _SO[0])
        ma, j, sid, luu = hoi(CAU_UI[loc], loc, user=u_ui)
        tag = "I lenh giao dien [%s]" % loc
        kiem_luot(B, tag, ma, j, luu, sid, user=u_ui)
        # /history/conversations (6b.1): last_message_preview = Message.content[:120] -> FE hien o cot trai
        r = CL.get("/history/conversations", params={"user_id": u_ui}, headers={"Authorization": "Bearer " + API_KEY})
        it = (r.json().get("items") or [{}]) if r.status_code == 200 else [{}]
        B.check(tag + ": /history/conversations 200 + 1 cuoc", r.status_code == 200 and len(it) == 1, r.text[:300])
        B.check(tag + ": /history/conversations preview khong la nhan noi bo",
                "[Lệnh giao diện" not in str(it[0].get("last_message_preview")), it[0].get("last_message_preview"))
        bl = j.get("blocks") or []
        g = ngon(effective_locale(CAU_UI[loc], loc))
        col = "Tên line" if loc == "vi" else "lineCode"
        B.check(tag + ": [text mo ta lenh, ui_command] theo ngon ngu da chon (%s)" % g,
                [b.get("type") for b in bl] == ["text", "ui_command"] and chu_cua(bl) == MO_TA_UI[g] % col, bl)

        ma, j, sid, luu = hoi(CAU_CHAT[loc], loc)
        tag = "I chat [%s]" % loc
        kiem_luot(B, tag, ma, j, luu, sid)
        B.check(tag + ": text = cau LLM", chu_cua(j.get("blocks") or []) == "Xin chào, mình là Sun.", j.get("blocks"))

        # Groq tra content rong (gpt-oss het max_tokens khi suy luan -> content "") — call_llm_online chi .strip()
        ma, j, sid, luu = hoi(CAU_CHAT[loc], loc, llm="")
        kiem_luot(B, "I chat LLM tra rong [%s]" % loc, ma, j, luu, sid)

        ma, j, sid, luu = hoi(CAU_NHA_MAY[loc], loc, them={"factoryCode": "TMS"})
        kiem_luot(B, "I du lieu (MES gia rong) [%s]" % loc, ma, j, luu, sid)

        ma, j, sid, luu = hoi(CAU_NHA_MAY[loc], loc, dup=True)
        tag = "I notice dang_xu_ly (chong dup) [%s]" % loc
        kiem_luot(B, tag, ma, j, luu, sid, co_luu=False)
        bl = j.get("blocks") or []
        B.check(tag + ": [text, notice dang_xu_ly] dung ngon ngu",
                [b.get("type") for b in bl] == ["text", "notice"] and bl[1].get("code") == "dang_xu_ly"
                and dung_ngon_ngu(chu_cua(bl), loc), bl)

    # ============================================================== E + P2: duong loi x co / khong chat_text x vi/en/ko
    for loc in LOCS:
        # co chat_text: hoi nha may (chat_text = cau hoi day du)
        ma, j, sid, luu = hoi(CAU_NHA_MAY[loc], loc, hong_bb=True)
        tag = "E build_blocks hong + co chat_text [%s]" % loc
        kiem_luot(B, tag, ma, j, luu, sid)
        bl = j.get("blocks") or []
        B.check(tag + ": (a) giu chat_text lam khoi text, khong notice loi",
                [b.get("type") for b in bl] == ["text"] and bl[0].get("content") == A._hoi_nha_may(loc)
                and not j.get("error"), bl)
        # khong chat_text: lenh giao dien (chat_text "")
        ma, j, sid, luu = hoi(CAU_UI[loc], loc, hong_bb=True)
        tag = "E build_blocks hong + khong chat_text [%s]" % loc
        kiem_luot(B, tag, ma, j, luu, sid)
        B.check(tag + ": notice internal_error + text cau co dinh", la_loi_noi_bo(j.get("blocks") or []), j.get("blocks"))
        B.check(tag + ": lich su content = cau co dinh", luu and luu[0].content == LOI, luu and luu[0].content)
        for ten, kw in (("che hong", {"hong_che": True}), ("che hong + build_blocks hong", {"hong_che": True, "hong_bb": True})):
            for co, cau in (("co chat_text", CAU_NHA_MAY[loc]), ("khong chat_text", CAU_UI[loc])):
                ma, j, sid, luu = hoi(cau, loc, **kw)
                tag = "E %s + %s [%s]" % (ten, co, loc)
                kiem_luot(B, tag, ma, j, luu, sid)
                B.check(tag + ": error internal_error + detail co dinh + blocks loi noi bo",
                        j.get("error") == "internal_error" and j.get("detail") == LOI
                        and la_loi_noi_bo(j.get("blocks") or []), j)
                B.check(tag + ": khong lot chat_text / noi dung goc", "chat_text" not in j and "decision" not in j
                        and "planner_result" not in j, sorted(j))
                B.check(tag + ": lich su content = cau co dinh", luu and luu[0].content == LOI, luu and luu[0].content)
        # chat_text toan khoang trang + build_blocks hong -> coi nhu rong (khong khoi text "   ")
        ma, j, sid, luu = hoi(CAU_CHAT[loc], loc, llm="   ", hong_bb=True)
        tag = "E build_blocks hong + chat_text khoang trang [%s]" % loc
        kiem_luot(B, tag, ma, j, luu, sid)
        B.check(tag + ": notice internal_error", la_loi_noi_bo(j.get("blocks") or []), j.get("blocks"))
    # (b): cau loi noi bo la cau co dinh vi cua _PUBLIC_ERROR_DETAIL cho ca ba locale — dung voi tai lieu FE muc 6 + 4.5
    tl = open(os.path.join(BACKEND, "..", "docs", "huong-dan-FE-tich-hop-Sun.md"), encoding="utf-8").read()
    B.check("E (b) tai lieu FE ghi internal_error la cau co dinh tieng Viet",
            "| `internal_error` |" in tl and "câu cố định (tiếng Việt" in tl)

    # ============================================================== P3 + P5 + I: /history tin luu truoc ban sua
    for loc in LOCS:
        for cmd in ("hide_column", "show_column"):
            nhan = "[Lệnh giao diện: %s Tên line]" % cmd
            sid = tin_cu(nhan, {"response_version": 2, "blocks": [{"type": "ui_command",
                                                                   "command": {"type": cmd, "column": "Tên line"}}]}, loc)
            mh, jh = lich_su(sid)
            tag = "P3 /history ui_command cu %s [cuoc %s]" % (cmd, loc)
            tin = [x for x in jh.get("messages") or [] if x.get("role") == "assistant"]
            bl = ((tin[0].get("response") or {}).get("blocks") if tin else None) or []
            kiem_bat_bien(B, tag, bl)
            mau = RB._MO_TA_UI[cmd][loc] % "Tên line"
            B.check(tag + ": text = mo ta lenh theo ngon ngu cuoc", chu_cua(bl) == mau, chu_cua(bl))
            B.check(tag + ": khong nhan noi bo trong ca tin", "[Lệnh giao diện" not in json.dumps(tin, ensure_ascii=False))
    # P5: hai notice cung message (luu cu, chua text_ref) -> mot khoi text, hai text_ref cung id
    for loc in LOCS:
        msg = "Không kết nối được MES."
        sid = tin_cu(msg, {"blocks": [{"type": "notice", "level": "error", "code": "mes_unreachable", "message": msg},
                                      {"type": "notice", "level": "warning", "code": "x", "message": msg}]}, loc)
        mh, jh = lich_su(sid)
        tin = [x for x in jh.get("messages") or [] if x.get("role") == "assistant"]
        bl = ((tin[0].get("response") or {}).get("blocks") if tin else None) or []
        tag = "P5 /history hai notice cung message [%s]" % loc
        kiem_bat_bien(B, tag, bl)
        B.check(tag + ": dung 1 khoi text, hai notice cung text_ref",
                [b.get("type") for b in bl] == ["text", "notice", "notice"]
                and bl[1].get("text_ref") == bl[2].get("text_ref") == bl[0].get("id"), bl)
    for ten, bl_vao, mong in (
            ("hai notice cung message", [{"type": "notice", "message": "A"}, {"type": "notice", "message": "A"}],
             ["text", "notice", "notice"]),
            ("hai notice khac message", [{"type": "notice", "message": "A"}, {"type": "notice", "message": "B"}],
             ["text", "notice", "text", "notice"]),
            ("notice + clarify cung chu", [{"type": "notice", "message": "Q?"},
                                           {"type": "clarify", "field": "period", "question": "Q?", "options": []}],
             ["text", "notice", "clarify"]),
            ("notice, text khac, notice cung message", [{"type": "notice", "message": "A"},
                                                        {"type": "text", "content": "Thân."},
                                                        {"type": "notice", "message": "A"}],
             None)):
        for loc in LOCS:
            out = RB.bao_dam_khoi_text(copy.deepcopy(bl_vao), "", loc)
            tag = "P5 bao_dam_khoi_text %s [%s]" % (ten, loc)
            kiem_bat_bien(B, tag, out)
            if mong is not None:
                B.check(tag + ": " + "/".join(mong), [b.get("type") for b in out] == mong, out)
            B.check(tag + ": goi lai khong doi", RB.bao_dam_khoi_text(copy.deepcopy(out), "", loc) == out, out)
    # I: /history tin cu khac
    q_vi = A._hoi_ky("vi")
    cu = [
        ("chi clarify ky, content = cau hoi", q_vi, {"blocks": [{"type": "clarify", "field": "period",
                                                                 "question": q_vi.split("\n")[0], "options": [
                                                                     {"label": "Hôm nay", "value": "hôm nay"}]}]}),
        ("chi notice loi", "Lỗi MES.", {"blocks": [{"type": "notice", "level": "error", "code": "mes_unreachable",
                                                     "message": "Lỗi MES."}]}),
        ("legacy co chu", "Chữ cũ.", None),
        # Tin luu boi CHINH loi B106 truoc ban sua: _scrub_response hong -> blocks [] + content "" (e553e53 tro ve
        # truoc); build_blocks hong + chat_text rong -> [{text ""}] + content "". /history van la bong bong trang.
        ("tin loi cu che hong (blocks [], content rong)", "", {"response_version": 2, "blocks": []}),
        ("tin loi cu build_blocks hong (text rong, content rong)", "",
         {"response_version": 2, "blocks": [{"type": "text", "format": "markdown", "content": ""}]}),
    ]
    for ten, content, rj in cu:
        for loc in LOCS:
            sid = tin_cu(content, copy.deepcopy(rj), loc)
            mh, jh = lich_su(sid)
            tin = [x for x in jh.get("messages") or [] if x.get("role") == "assistant"]
            B.check("I /history %s [%s]: 200 + 1 tin" % (ten, loc), mh == 200 and len(tin) == 1, (mh, jh))
            kiem_bat_bien(B, "I /history %s [%s]" % (ten, loc),
                          ((tin[0].get("response") or {}).get("blocks") if tin else None))
            m = next(x for x in KHO.msgs if x.content == content and x.response_json == rj)
            B.check("I /history %s [%s]: response_json trong DB khong bi sua" % (ten, loc), m.response_json == rj)

    # ============================================================== P1: hop dong cot cua tai lieu FE (rong)
    import difflib
    import subprocess
    goc = subprocess.run(["git", "show", "55c7489:docs/huong-dan-FE-tich-hop-Sun.md"], cwd=BACKEND,
                         capture_output=True, text=True)
    B.check("P1 doc duoc ban 55c7489 cua tai lieu FE", goc.returncode == 0, goc.stderr[:200])

    def muc(src, dau):
        out, trong = [], False
        for ln in src.splitlines():
            if ln.startswith("#"):
                if trong:
                    break
                trong = ln.startswith(dau)
            if trong:
                out.append(ln)
        return out

    if goc.returncode == 0:
        for dau in ("### 4.2 `table`", "### 4.3 `chart`", "### 4.8 `file`", "### 4.11 `gantt`", "### 4.12 `timeline`",
                    "### 4.13 `heatmap`", "### 9.3 "):
            a, b = muc(goc.stdout, dau), muc(tl, dau)
            sua = [op for op in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
                   if op[0] in ("replace", "delete")]
            # BAI56 v5 (tester sua): DUNG cac dong doi ten khoa cot (khoa Viet -> khoa ky thuat, thiet ke da duyet) hoac them
            # tham so lang cua url CSV duoc phep doi; moi dong cu khac bi doi / xoa van la loi
            _cho_phep = ('{ "key": "Kết luận"', "Các bảng tra cứu chứng từ", '"url": "/export/last-result.csv?',
                         '"bar_label": "Lệnh SX"', '"start": "Bắt đầu KH"', '"progress": "Tiến độ %"',
                         "Mọi trường (trừ `type`, `id`, `data_ref`, `status_map`) là **tên cột**",
                         '"date": "ETA"', '"title": "Tên vật tư"', '"detail": ["Số lượng"', '"group": "Nhà cung cấp"',
                         "| Hàng đang về | `ETA`", "| Lịch bảo trì | `Ngày kế hoạch`")
            sua = [op for op in sua if not all(any(x.strip().startswith(c) for c in _cho_phep) for x in a[op[1]:op[2]])]
            B.check("P1 tai lieu FE muc %s chi them dong" % dau, len(a) > 3 and not sua, (len(a), len(b), sua[:2]))
        a, b = muc(goc.stdout, "### 4.10 `ui_command`"), muc(tl, "### 4.10 `ui_command`")
        B.check("P1 tai lieu FE 4.10: moi dong cu con (dong cu la dau dong moi)",
                len(a) > 3 and all(any(x.startswith(y) for x in b) for y in a if y.strip()),
                [y for y in a if y.strip() and not any(x.startswith(y) for x in b)])
    return B


# ------------------------------------------------------------------ dot bien: thay ham THAT bang ban sua mot cho
def _nguon_ham(mod, ten):
    src = open(mod.__file__, encoding="utf-8").read()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == ten:
            return textwrap.dedent(ast.get_source_segment(src, node))
    raise LookupError(ten)


def _ban_sua(mod, ten, cu, moi):
    s = _nguon_ham(mod, ten)
    if s.count(cu) != 1:
        return None
    ns = dict(mod.__dict__)
    exec(compile(s.replace(cu, moi), mod.__file__, "exec"), ns)  # noqa: S102
    return ns[ten]


DOT_BIEN = [
    ("che hong tra blocks [] (nhu truoc ban sua)", A, "_scrub_response",
     '"blocks": _blocks_loi_noi_bo(locale)}', '"blocks": []}'),
    ("che hong lot chat_text goc", A, "_scrub_response",
     '"detail": _PUBLIC_ERROR_DETAIL["internal_error"],',
     '"detail": _PUBLIC_ERROR_DETAIL["internal_error"], "chat_text": payload.get("chat_text"),'),
    ("build_blocks hong -> khoi text chat_text co the rong (nhu truoc)", A, "_analyze_chinh",
     'payload["blocks"] = bao_dam_khoi_text([], _ct, locale) if _ct else _blocks_loi_noi_bo(locale)',
     'payload["blocks"] = [{"type": "text", "format": "markdown", "content": _ct}]'),
    ("build_blocks hong -> luon bao loi, bo chat_text (nguoc (a))", A, "_analyze_chinh",
     'payload["blocks"] = bao_dam_khoi_text([], _ct, locale) if _ct else _blocks_loi_noi_bo(locale)',
     'payload["blocks"] = _blocks_loi_noi_bo(locale)'),
    ("loi noi bo chi notice, khong qua bat bien", A, "_blocks_loi_noi_bo",
     "return bao_dam_khoi_text(", "return (lambda b, *_: b)("),
    # BAI56: cau/nhan ko nay nam o khung_tra_loi (mot noi dung cau); dot bien dua ko ve en qua tham so ngon / locale.
    ("_hoi_nha_may ko roi ve en", A, "_hoi_nha_may", 'def _hoi_nha_may(locale: str) -> str:',
     'def _hoi_nha_may(locale: str) -> str:\n    locale = "en" if ktl.ngon_ngu(locale) == 2 else locale'),
    ("_hoi_ky ko roi ve en", A, "_hoi_ky", 'def _hoi_ky(locale: str, time_result=None) -> str:',
     'def _hoi_ky(locale: str, time_result=None) -> str:\n    locale = "en" if ktl.ngon_ngu(locale) == 2 else locale'),
    ("_hoi_ky vi du ko khong doc duoc", A, "_hoi_ky", 'goi_y = ktl.cau("goi_y_ky", locale)', 'goi_y = ktl.cau("goi_y_ky", "en")'),
    ("mo ta lenh luon tieng Viet", RB, "bao_dam_khoi_text", "(_mo_ta_ui(x, ngon) for x in out",
     '(_mo_ta_ui(x, "vi") for x in out'),
    ("chat_text (nhan noi bo) thang mo ta lenh", RB, "bao_dam_khoi_text",
     'if m), "") or chinh', 'if m), "") and chinh or chinh'),
    ("text_ref dung lai khoi text bat ky", RB, "bao_dam_khoi_text",
     'and str(x.get("content") or "").strip() == chu), None)', "), None)"),
    ("notice dang_xu_ly khong qua bat bien", CGD, "_notice_payload",
     '"blocks": bao_dam_khoi_text(', '"blocks": (lambda b, *_: b)('),
    ("lich su: notice khong vao content", H, "_assistant_text",
     'return str(b.get("message") or "")', 'return ""'),
]


def main():
    cai_gia()
    try:
        goc = chay_ca_bo()
        sai_goc = {t for t, _ in goc.sai}
        for t, info in goc.sai:
            print("SAI ", t, info)
        print("ban goc: %d ca, %d sai; Groq that 0 (gia nem loi, %d lan thu), MES gia %d, httpx gia %d"
              % (goc.tong, len(goc.sai), DEM["groq"], DEM["mes"], DEM["httpx"]))
        bat = 0
        for ten, mod, ham, cu, moi in DOT_BIEN:
            f = _ban_sua(mod, ham, cu, moi)
            if f is None:
                print("SAI  dot bien %r: chuoi goc khong co dung 1 lan trong %s" % (ten, ham))
                goc.sai.append(("dot bien %r khong ap duoc" % ten, ""))
                continue
            that = getattr(mod, ham)
            setattr(mod, ham, f)
            try:
                db = chay_ca_bo()
            except Exception as e:  # noqa: BLE001 — dot bien lam vo bo = bi bat
                db = Bo()
                db.sai.append(("nem %s" % type(e).__name__, ""))
            finally:
                setattr(mod, ham, that)
            moi_sai = [t for t, _ in db.sai if t not in sai_goc]
            ok = bool(moi_sai)
            bat += ok
            print("%s dot bien %r -> %d ca moi HONG%s" % ("bat " if ok else "SAI  KHONG BAT", ten, len(moi_sai),
                                                           (": " + moi_sai[0]) if moi_sai else ""))
            if not ok:
                goc.sai.append(("dot bien %r khong bi bat" % ten, ""))
        print("dot bien: %d / %d bi bat" % (bat, len(DOT_BIEN)))
    finally:
        go_gia()
    so_sai = len(goc.sai)
    print("%s — %d loi / %d ca" % ("DAT" if not so_sai else "HONG", so_sai, goc.tong))
    return 1 if so_sai else 0


if __name__ == "__main__":
    sys.exit(main())
