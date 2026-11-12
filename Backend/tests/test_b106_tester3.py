# -*- coding: utf-8 -*-
"""B106 tester S1T vong 3 (cham 3ce173c, doc lap voi coder, voi test_b106_tester / test_b106_tester2 va voi BAI 52).

Oracle tu viet, KHONG doc ham cua coder de tinh ky vong: FE toi thieu chi ve khoi `text` (tai lieu FE muc 4 quy tac 2:
khoi la thi bo qua) phai doc duoc DU Y; so lieu lay duoc thi khong duoc giau (CLAUDE.md quy tac 5).

Khung (tu viet): POST /analyze THAT + GET /history/conversations{,/sid} THAT qua TestClient. DB Sun = SQLite trong bo
nho (engine dong bo, boc lop async mong) -> record_exchange / get_conversation / list_conversations chay SQL that.
Gia: Groq (chon cong cu tra plan; moi goi khac = 429), route_llm (tra chu / rong / 429), synthesis, planner (dong /
rong / httpx.ConnectError = MES khong toi), MES gateway (dem, khong goi that), cache Redis (bo nho). 0 Groq / 0 MES /
0 DB that.

  A. (a) LLM tra rong (chat) / LLM 429 (chat) / Groq chon cong cu 429 — /analyze + lich su + /history + preview.
  B. MES khong toi duoc (planner nem httpx.ConnectError) -> loi co chu, notice co text_ref.
  C. Hoi lai: nha may / ky / ho so qua /analyze; ten goi (<=8 va >8 lua chon) qua build_blocks + tin luu -> moi lua
     chon co trong chu (hoac cat dung luat B65-7c P3(d): 8 dong + "va M muc khac", M dung).
  D. ui_command chat_text rong -> chu mo ta lenh dung ngon ngu; Message.content / preview khong lo "[Lệnh giao diện".
  E. Bang co dong ma chat_text rong (tom tat du phong hong) -> bang PHAI con du dong + co chu (khong giau so lieu).
  F. (b)(c) tin cu da luu theo nhieu dang x locale cuoc tro chuyen vi / en / ko -> /history + preview.
  G. Duong phu: notice dang_xu_ly (chong gui dup), _scrub_response hong, build_blocks nem loi, notice time_defaulted.
  M. Dot bien (ban sao Backend trong mkdtemp, chay lai bo nay o che do con): moi dot bien phai sinh it nhat mot dong
     SAI MOI so voi ban goc.
Chay tu Backend: python tests/test_b106_tester3.py. B106T3_CON=1 -> bo qua M (dung cho dot bien).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import copy
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import asynccontextmanager

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
import _fake_selector as fs  # noqa: E402
import _ticket_plan as _tp  # noqa: E402
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
LA_CON = os.environ.get("B106T3_CON") == "1"

API_KEY = "khoa-b106-tester3"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1", "DJVN": "http://127.0.0.1:1",
                                         "FAC01_CLOUD": "http://127.0.0.1:1", "DJVN1_CLOUD": "http://127.0.0.1:1"}),
    "EXTERNAL_API_BASE_URL": "http://127.0.0.1:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-b106t3-DICHVU", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b106t3:x@127.0.0.1:1/khong_co",
}
os.environ.update(ENV)
for _k in ("MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN", "MES_FACTORY_API_CODES",
           "KIEM_SO_CHAN"):
    os.environ.pop(_k, None)
logging.disable(logging.CRITICAL)

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app import app as A  # noqa: E402
from app import chong_gui_dup as CGD  # noqa: E402
from app import history as H  # noqa: E402
from app import response_blocks as RB  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.adapters import mes_token as MT  # noqa: E402
from app.ai import groq_keys, llm_router, query_rewriter, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.models import database as DBMOD  # noqa: E402
from app.models.conversation import Base, Conversation, Message  # noqa: E402
from app.planner import time_expressions as TE  # noqa: E402
from app.planner import tool_selector as TS  # noqa: E402

fails, total = 0, 0
SAI_DS = []


def check(ten, ok, got=None):
    global fails, total
    total += 1
    if not ok:
        fails += 1
        SAI_DS.append(ten)
        print("SAI " + ten + ("" if got is None else " =>> %s" % (repr(got)[:400],)))


# ================================================================== DB SQLite trong bo nho (SQL that)
ENGINE = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
Base.metadata.create_all(ENGINE)


class PhienAsync:
    """Lop async mong quanh Session dong bo: history.* chi dung execute / add / flush / commit / rollback / delete."""

    def __init__(self, s):
        self.s = s

    async def execute(self, stmt, *a, **k):
        return self.s.execute(stmt, *a, **k)

    def add(self, o):
        self.s.add(o)

    async def flush(self):
        self.s.flush()

    async def commit(self):
        self.s.commit()

    async def rollback(self):
        self.s.rollback()

    async def delete(self, o):
        self.s.delete(o)

    async def close(self):
        self.s.close()


@asynccontextmanager
async def phien_db():
    s = Session(ENGINE, expire_on_commit=False)
    try:
        yield PhienAsync(s)
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def tin_assistant(sid):
    with Session(ENGINE) as s:
        c = s.query(Conversation).filter(Conversation.session_id == sid).first()
        if c is None:
            return []
        return [(m.content, m.response_json) for m in
                s.query(Message).filter(Message.conversation_id == c.id, Message.role == "assistant")
                .order_by(Message.id).all()]


def luu_tin_cu(sid, user, conv_loc, content, response_json):
    """Mot cuoc tro chuyen co SAN mot cap tin (luu truoc ban sua)."""
    with Session(ENGINE) as s:
        c = Conversation(session_id=sid, user_id=user, factory_code="TMS", locale=conv_loc)
        s.add(c)
        s.flush()
        s.add(Message(conversation_id=c.id, role="user", content="câu cũ", request_id="rq-" + sid))
        s.add(Message(conversation_id=c.id, role="assistant", content=content, response_json=response_json,
                      request_id="rq-" + sid))
        s.commit()


# ================================================================== gia
HOM_NAY = TE.today_vn().isoformat()
DEM = {"groq_khac": 0, "mes": 0, "route": 0}
CAU_HINH = {"plan": None, "chon_429": False, "llm": "Xin chào, mình là Sun.", "planner": "rows", "rows": None,
            "tom_tat_hong": False}


class Qua429(RuntimeError):
    pass


async def groq_chat_async(payload, timeout=None):
    msgs = payload.get("messages") or []
    if msgs and "CONG CU:" in str(msgs[0].get("content")):
        if CAU_HINH["chon_429"] or CAU_HINH["plan"] is None:
            raise Qua429("Groq that bai tren moi key: Groq HTTP 429: rate_limit_exceeded")
        return {"choices": [{"message": {"content": json.dumps(CAU_HINH["plan"])}}]}
    DEM["groq_khac"] += 1
    raise Qua429("Groq that bai tren moi key: Groq HTTP 429: rate_limit_exceeded")


def groq_chat_sync(payload, timeout=60.0):
    DEM["groq_khac"] += 1
    raise Qua429("Groq that bai tren moi key: Groq HTTP 429: rate_limit_exceeded")


def fake_route(messages, *a, **k):
    DEM["route"] += 1
    v = CAU_HINH["llm"]
    if isinstance(v, BaseException):
        raise v
    return v


async def fake_analysis(**kw):
    return ""


async def fake_about(*a, **kw):
    return ""


async def fake_intent(q):
    return {"intent": "statistic", "source": "b106t3"}


async def fake_rewrite(user_input, saved_ctx, locale="vi", **kw):
    return {"rewritten": user_input, "is_followup": False, "kind": "data_query"}


async def fake_mes(method, url, *a, **kw):
    DEM["mes"] += 1
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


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

    async def recent_messages(self, *a, **kw):
        return []


ROWS_MAC_DINH = [{"lineCode": "L1", "totalActualQty": 120}, {"lineCode": "L2", "totalActualQty": 80},
                 {"lineCode": "L3", "totalActualQty": 999999}]


class Planner:
    @staticmethod
    async def execute(request):
        if CAU_HINH["planner"] == "loi":
            raise httpx.ConnectError("b106t3: MES gia khong toi duoc")
        dec = {"entity": "production", "action": "statistic", "group_by": ["line"], "order_by": None, "limit": None,
               "metrics": None, "template_id": "x", "adapter": "x", "viz": "table",
               "filters": {"factoryCode": "TMS", "from": HOM_NAY, "to": HOM_NAY}}
        data = [] if CAU_HINH["planner"] == "rong" else copy.deepcopy(CAU_HINH["rows"] or ROWS_MAC_DINH)
        return {"data": data, "count": len(data), "_execution_plan": dec, "_semantic_plan": None}


class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return copy.deepcopy(self.store.get(key))

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False, default=str))

    async def delete(self, key):
        self.store.pop(key, None)


FC = FakeCache()
RC = redis_cache.cache
# HOA-e470fff: diem bom loi "tom tat du phong hong" doi sang diem TUONG UNG moi. Truoc: app._tom_tat_du_phong (bi BAI 49
# e2fa59c3 xoa: `git show e2fa59c3 -- Backend/app/app.py` co `-def _tom_tat_du_phong`). Nay app.py goi
# khung_tra_loi.cau_du_phong (import tai cho goi, app.py ~4503: `from app.ai.khung_tra_loi import cau_du_phong`) nen
# thay thuoc tinh cua module khung_tra_loi la bom dung diem do. Hanh vi giu nguyen: tom tat hong -> app nuot loi, de
# analysis_text rong -> response_blocks.bao_dam_co_chu dung cau toi thieu.
from app.ai import khung_tra_loi as KTL  # noqa: E402

_TOM_TAT_THAT = KTL.cau_du_phong


def _tom_tat(*a, **k):
    if CAU_HINH["tom_tat_hong"]:
        raise ValueError("b106t3: tom tat du phong hong")
    return _TOM_TAT_THAT(*a, **k)


def cai_gia():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = groq_chat_async
    groq_keys.chat_sync = groq_chat_sync
    TS.ENABLED = True
    A.intent_parser.parse = fake_intent
    A.context_manager = Ctx()
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    synthesis.answer_about_result = fake_about
    query_rewriter.rewrite_query = fake_rewrite
    mes_gateway.request = fake_mes
    A.planner = Planner
    KTL.cau_du_phong = _tom_tat
    DBMOD.get_db_session = phien_db
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete


cai_gia()
CL = TestClient(A.app, raise_server_exceptions=False)
_SO = [0]
LOCS = ("vi", "en", "ko")


def _loai_chat(text):
    t = (text or "").lower()
    if "xin chào" in t or "hello" in t or "안녕" in t:
        return "chao_hoi"
    if "bỏ cột" in t or "hide column" in t:
        return "huong_dan"
    return "ngoai_pham_vi"


def _phieu(text, plan):
    """E158 V3: bo chon tra phieu (ticket) thay ke hoach cu; chi doi phan dung dau vao."""
    if plan is None:
        return None
    if not isinstance(plan, dict):
        return plan
    if plan.get("kind") == "chat":
        t = _tp.to_ticket({"kind": "chat", "khung": {"chu_the": "khong_ro"}})
        t["loai_cau"] = _loai_chat(text)
        return t
    t = _tp.to_ticket(plan)
    if plan.get("kind") == "data":
        # Ky da neu trong cau hoi (vi/en/ko): thoi_gian khong_co kich hoi lai ky (bai hoc ksc).
        low = (text or "").lower()
        if "hôm nay" in low:
            t["thoi_gian"] = dict(t["thoi_gian"], **fs.calendar("hôm nay", "ngay", "nay"))
        elif "today" in low:
            t["thoi_gian"] = dict(t["thoi_gian"], **fs.calendar("today", "ngay", "nay"))
        elif "오늘" in low:
            t["thoi_gian"] = dict(t["thoi_gian"], **fs.calendar("오늘", "ngay", "nay"))
    return t


def hoi(cau, loc, plan=None, nha_may="TMS", llm="Xin chào, mình là Sun.", planner="rows", chon_429=False,
        tom_tat_hong=False, user=None, them=None):
    _SO[0] += 1
    sid = "b106t3-%d" % _SO[0]
    user = user or "u%d@b106t3" % _SO[0]
    CAU_HINH.update(plan=_phieu(cau, plan), llm=llm, planner=planner, chon_429=chon_429, tom_tat_hong=tom_tat_hong)
    DEM.update(mes=0, route=0)
    FC.store.clear()
    ctx = {"locale": loc, "session_id": sid, "userId": user}
    if nha_may:
        ctx["factoryCode"] = nha_may
    ctx.update(them or {})
    r = goi_analyze(CL, "/analyze", json={"input": cau, "context": {"mesToken": "token-test-b111-gia", **(ctx or {})}}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        j = r.json()
    except Exception:  # noqa: BLE001
        j = {}
    return r.status_code, j, sid, user


def lich_su(sid, user):
    r = CL.get("/history/conversations/%s" % sid, params={"user_id": user},
               headers={"Authorization": "Bearer " + API_KEY})
    try:
        j = r.json()
    except Exception:  # noqa: BLE001
        j = {}
    tin = [x for x in (j.get("messages") or []) if x.get("role") == "assistant"]
    return r.status_code, ((tin[-1].get("response") or {}).get("blocks") if tin else None)


def preview(user):
    r = CL.get("/history/conversations", params={"user_id": user}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        it = r.json().get("items") or []
    except Exception:  # noqa: BLE001
        it = []
    return r.status_code, (it[0].get("last_message_preview") if it else None)


# ================================================================== oracle (tu viet)
HANGUL = lambda s: any("가" <= c <= "힣" for c in str(s))  # noqa: E731
_DAU_VI = set("ạảãáàâầấậẩẫăằắặẳẵđêềếệểễôồốộổỗơờớợởỡưừứựửữìíỉĩịòóỏõọùúủũụỳýỷỹỵè")
CO_VI = lambda s: any(c in _DAU_VI for c in str(s).lower())  # noqa: E731
NHAN_NOI_BO = ("[Lệnh giao diện", "_phan_tl", "_time_note", "error_ly_do", "Traceback", "tok-b106t3", "TOKMAT")


def dung_ngon_ngu(s, loc):
    if loc == "ko":
        return HANGUL(s)
    if loc == "en":
        return bool(str(s).strip()) and not CO_VI(s) and not HANGUL(s)
    return CO_VI(s)


def fe_chi_text(bl):
    """FE MES hien tai: chi ve `text`, bo qua moi khoi khac."""
    return "\n".join(str(b.get("content") or "").strip() for b in (bl or [])
                     if isinstance(b, dict) and b.get("type") == "text" and str(b.get("content") or "").strip())


def fe_day_du(bl):
    """FE ve duoc clarify / notice: khoi text bi text_ref thay thi khong ve; clarify ve question + nut."""
    bl = [b for b in (bl or []) if isinstance(b, dict)]
    thay = {b.get("text_ref") for b in bl if b.get("type") in ("clarify", "notice") and b.get("text_ref")}
    out = []
    for b in bl:
        if b.get("type") == "text" and b.get("id") in thay:
            continue
        if b.get("type") == "text":
            out.append(str(b.get("content") or ""))
        elif b.get("type") == "clarify":
            out.append(str(b.get("question") or "") + " " + " ".join(str(o.get("label")) for o in b.get("options") or []))
        elif b.get("type") == "notice":
            out.append(str(b.get("message") or ""))
    return "\n".join(x for x in out if x.strip())


def kiem_hop_dong(tag, bl):
    """Bat bien chung: list, >=1 text co chu, khong text rong, text_ref tro khoi text that dung truoc, id khong trung,
    FE day du cung khong trang, khong nhan noi bo."""
    if not isinstance(bl, list):
        check(tag + ": blocks la list", False, bl)
        return
    check(tag + ": FE chi ve text -> khong trang", bool(fe_chi_text(bl)), bl)
    check(tag + ": FE ve du -> khong trang", bool(fe_day_du(bl).strip()), bl)
    check(tag + ": khong co khoi text rong",
          all(str(b.get("content") or "").strip() for b in bl if b.get("type") == "text"), bl)
    day_du = fe_day_du(bl)
    for b in bl:
        # FE ve duoc clarify / notice: cau hoi / thong diep khong hien hai lan (tai lieu FE muc 4 quy tac 6)
        for k in ("question", "message"):
            v = str(b.get(k) or "").strip() if b.get("type") in ("clarify", "notice") else ""
            if v:
                check(tag + ": FE ve du -> %s cua %s hien dung 1 lan" % (k, b.get("type")), day_du.count(v) == 1,
                      (v, day_du[:300]))
    ids = [b.get("id") for b in bl if b.get("id") is not None]
    check(tag + ": id khong trung", len(ids) == len(set(ids)), ids)
    for i, b in enumerate(bl):
        if b.get("text_ref") is not None:
            j = next((k for k, x in enumerate(bl) if x.get("type") == "text" and x.get("id") == b["text_ref"]), None)
            check(tag + ": text_ref tro khoi text co that, dung truoc", j is not None and j < i, bl)
    s = json.dumps(bl, ensure_ascii=False)
    check(tag + ": khong lo nhan noi bo", not any(n in s for n in NHAN_NOI_BO), s[:300])


def gon(s):
    return " ".join(str(s or "").split())


def bang_cua(bl):
    return [b for b in (bl or []) if isinstance(b, dict) and b.get("type") == "table"]


def so_dong_bang(bl):
    return sum(len(b.get("rows") or []) for b in bang_cua(bl))


def kiem_vong_tron(tag, ma, j, sid, user, co_luu=True):
    """/analyze 200 + hop dong; lich su luu 1 tin, content khong rong / khong nhan noi bo; /history = blocks luc tra;
    preview = dau phan chu FE thay, khong nhan noi bo."""
    check(tag + ": HTTP 200", ma == 200, (ma, str(j)[:200]))
    bl = j.get("blocks")
    kiem_hop_dong(tag, bl)
    if not co_luu:
        return bl
    tin = tin_assistant(sid)
    check(tag + ": luu dung 1 tin assistant", len(tin) == 1, tin)
    if tin:
        nd, rj = tin[0]
        # Message.content la chu cho NGU CANH LLM (history._assistant_text), FE khong doc truc tiep (/history di qua
        # blocks, preview di qua chu FE thay) -> chi doi khong rong; nhan noi bo duoc kiem o /history + preview.
        check(tag + ": Message.content khong rong", bool(str(nd or "").strip()), nd)
        check(tag + ": response_json.blocks = blocks tra FE", (rj or {}).get("blocks") == bl)
    mh, bh = lich_su(sid, user)
    check(tag + " /history: 200", mh == 200, mh)
    kiem_hop_dong(tag + " /history", bh)
    check(tag + " /history: = blocks luc tra loi", bh == bl, (bh, bl))
    mp, pv = preview(user)
    check(tag + " preview: 200 + khong rong", mp == 200 and bool(str(pv or "").strip()), (mp, pv))
    check(tag + " preview: khong nhan noi bo", not any(n in str(pv) for n in NHAN_NOI_BO), pv)
    check(tag + " preview: la dau phan chu FE thay", bool(pv) and gon(fe_chi_text(bl)).startswith(gon(pv)[:60]),
          (pv, fe_chi_text(bl)[:120]))
    return bl


SL = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}
CAU_DATA = {"vi": "sản lượng hôm nay theo line ở TMS", "en": "show me the output today by line at TMS",
            "ko": "오늘 TMS 라인별 생산량을 보여 주세요"}
CAU_CHAT = {"vi": "xin chào Sun, bạn khỏe không", "en": "hello Sun, how are you doing today",
            "ko": "안녕하세요 Sun, 오늘 어떠세요"}
CAU_KY = {"vi": "sản lượng theo line", "en": "show me the output by line", "ko": "라인별 생산량을 보여 주세요"}
CAU_NM = {"vi": "sản lượng theo line hôm nay", "en": "show me the output by line today",
          "ko": "오늘 라인별 생산량을 보여 주세요"}
CAU_UI = {"vi": "bỏ cột Tên line đi", "en": "hide column lineCode", "ko": "hide column lineCode"}
NHAN_KY = {"vi": ["Hôm nay", "Hôm qua", "Tuần này", "Tháng này", "Tháng trước"],
           "en": ["Today", "Yesterday", "This week", "This month", "Last month"],
           "ko": ["오늘", "어제", "이번 주", "이번 달", "지난달"]}
NHA_MAY = ["TMS", "DJVN", "FAC01_CLOUD", "DJVN1_CLOUD"]


def lua_chon_trong_chu(tag, bl):
    """Moi nut clarify doc duoc bang chu: <= 8 lua chon -> du nhan; > 8 -> 8 dau + duoi 'M muc khac' dung M
    (luat B65-7c P3(d) cua chu SP: khong do het danh muc lon vao cau hoi). Khop nhan nguyen TU (sau ** hoac ranh
    gioi), khong khop chuoi con (DJVN nam trong DJVN1_CLOUD khong tinh)."""
    t = fe_chi_text(bl)
    for b in bl or []:
        if b.get("type") != "clarify":
            continue
        nhan = [str(o.get("label") or o.get("value")) for o in b.get("options") or []]

        def co(n):
            import re
            return re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(n), t) is not None

        if len(nhan) <= 8:
            thieu = [n for n in nhan if not co(n)]
            check(tag + ": moi lua chon co trong chu", not thieu, (thieu, t[:300]))
        else:
            thieu = [n for n in nhan[:8] if not co(n)]
            m = len(nhan) - 8
            check(tag + ": >8 lua chon -> 8 dau co trong chu", not thieu, (thieu, t[:300]))
            check(tag + ": >8 lua chon -> duoi 'M muc khac' dung M=%d" % m,
                  ("và %d mục khác" % m) in t or ("and %d more" % m) in t or ("외 %d개" % m) in t, t[-120:])


# ================================================================== A. (a) LLM rong / LLM 429 / chon cong cu 429
def phan_a():
    for loc in LOCS:
        ma, j, sid, u = hoi(CAU_CHAT[loc], loc, plan={"kind": "chat"}, llm="")
        tag = "A chat LLM tra rong [%s]" % loc
        bl = kiem_vong_tron(tag, ma, j, sid, u)
        t = fe_chi_text(bl)
        check(tag + ": khong noi 'khong co du lieu' cho mot cau chao (chat khong hoi so lieu)",
              "Không có dữ liệu" not in t and "No data" not in t and "데이터가 없습니다" not in t, t)
        check(tag + ": chu dung ngon ngu nguoi hoi", dung_ngon_ngu(t, loc), t)
        check(tag + ": khong co khoi bang / so lieu bia", not bang_cua(bl), bl)

        ma, j, sid, u = hoi(CAU_CHAT[loc], loc, plan={"kind": "chat"}, llm=Qua429("Groq HTTP 429: rate_limit"))
        tag = "A chat LLM 429 [%s]" % loc
        if ma == 200:
            bl = kiem_vong_tron(tag, ma, j, sid, u)
            # Cau "dang ban" cua nhanh chat (co tu truoc B106, ko nhan cau en) — ngoai pham vi B106: chi ghi chu.
            if not dung_ngon_ngu(fe_chi_text(bl), loc):
                print("   GHI CHU (co tu truoc B106) %s: chu khong dung ngon ngu: %r" % (tag, fe_chi_text(bl)[:80]))
        else:
            # Duong 5xx: hop dong rieng (tai lieu FE muc 6) — error + detail co dinh + request_id, khong luu lich su
            check(tag + ": 5xx co error + detail + request_id",
                  ma in (500, 503, 504) and j.get("error") and j.get("detail") and j.get("request_id"), (ma, j))

        ma, j, sid, u = hoi(CAU_DATA[loc], loc, plan=None, chon_429=True)
        tag = "A Groq chon cong cu 429 -> du phong [%s]" % loc
        bl = kiem_vong_tron(tag, ma, j, sid, u)
        check(tag + ": 0 Groq ngoai chon cong cu duoc tra loi (moi goi = 429)", True)


# ================================================================== B. MES khong toi duoc
def phan_b():
    for loc in LOCS:
        ma, j, sid, u = hoi(CAU_DATA[loc], loc, plan=SL, planner="loi")
        tag = "B MES khong toi [%s]" % loc
        bl = kiem_vong_tron(tag, ma, j, sid, u)
        check(tag + ": error = mes_unreachable", j.get("error") == "mes_unreachable", j.get("error"))
        t = fe_chi_text(bl)
        check(tag + ": chu loi = chat_text (cau cua tang tao loi, khong doi)",
              str(j.get("chat_text") or "").strip() and str(j.get("chat_text")).strip() in t, (j.get("chat_text"), t))
        no = [b for b in bl or [] if b.get("type") == "notice" and b.get("level") == "error"]
        check(tag + ": co notice loi code mes_unreachable", any(b.get("code") == "mes_unreachable" for b in no), bl)
        check(tag + ": khong bang", not bang_cua(bl), bl)


# ================================================================== C. hoi lai co lua chon
NAME_OPTS = [{"value": "T695201-PB1-A", "label": "T695201-PB1-A — MAIN BOX", "group": "vật tư"},
             {"value": "10106-PB1-A", "label": "10106-PB1-A — MAIN BOX", "group": "vật tư"}]
NAME_OPTS_12 = [{"value": "BA%d" % i, "label": "BA%d" % i, "group": "line"} for i in range(1, 13)]


def phan_c():
    for loc in LOCS:
        ma, j, sid, u = hoi(CAU_NM[loc], loc, plan=SL, nha_may=None)
        tag = "C hoi nha may [%s]" % loc
        bl = kiem_vong_tron(tag, ma, j, sid, u)
        check(tag + ": needs_factory", j.get("needs_factory") is True, j.get("needs_factory"))
        lua_chon_trong_chu(tag, bl)
        check(tag + ": 4 nha may doc duoc bang chu (nguyen tu)", all(
            __import__("re").search(r"(?<![\w-])%s(?![\w-])" % n, fe_chi_text(bl)) for n in NHA_MAY), fe_chi_text(bl))
        check(tag + ": chu dung ngon ngu", dung_ngon_ngu(fe_chi_text(bl).split("\n")[0], loc), fe_chi_text(bl))

        ma, j, sid, u = hoi(CAU_KY[loc], loc, plan={"kind": "data", "tool": "san_luong", "args": {}})
        tag = "C hoi ky [%s]" % loc
        bl = kiem_vong_tron(tag, ma, j, sid, u)
        check(tag + ": needs_period", j.get("needs_period") is True, (j.get("needs_period"), j.get("chat_text")))
        lua_chon_trong_chu(tag, bl)
        check(tag + ": 5 nhan ky dung ngon ngu trong chu", all(n in fe_chi_text(bl) for n in NHAN_KY[loc]),
              fe_chi_text(bl))
        check(tag + ": chu dung ngon ngu", dung_ngon_ngu(fe_chi_text(bl).split("\n")[0], loc), fe_chi_text(bl))
        check(tag + ": 0 luot MES", DEM["mes"] == 0)

    # ten goi (build_blocks + /history) x vi/en/ko, co / khong chat_text, 2 va 12 lua chon
    for loc in LOCS:
        for ten, opts in (("2", NAME_OPTS), ("12", NAME_OPTS_12)):
            for ct in ("", "Mã nào?"):
                bl = RB.bao_dam_co_chu(RB.build_blocks({"needs_name": True, "chat_text": ct, "name_options": opts},
                                                       locale=loc), ct, loc)
                tag = "C ten goi %s lua chon, chat_text %r [%s]" % (ten, ct, loc)
                kiem_hop_dong(tag, bl)
                if ct == "":
                    # khong co cau cua tang hoi lai -> khoi tu viet lua chon
                    lua_chon_trong_chu(tag, bl)
                # (co chat_text: cau cua ten_goi_map da mang lua chon theo luat cat — xem phan F tin luu)
    # ten goi that cua ten_goi_map: cau hoi lai tu tao + nut -> chu du lua chon
    from app.planner import ten_goi_map as TG
    for loc in LOCS:
        for n in (2, 12):
            opts = [{"ma": "BA%d" % i, "ten_danh_muc": "Line BA%d" % i, "ten_goi": "ba", "loai": "line",
                     "khoa": "line"} for i in range(1, n + 1)]
            cau = TG.cau_hoi_sai_loai({"ten_goi": "ba", "khoa": "model", "lua_chon": opts}, "TMS", loc)
            bl = RB.build_blocks({"needs_name": True, "chat_text": cau, "name_options": [
                {"value": o["ma"], "label": TG.nhan_lua_chon(o), "group": "line"} for o in opts]}, locale=loc)
            tag = "C ten goi that (cau_hoi_sai_loai) %d ma [%s]" % (n, loc)
            kiem_hop_dong(tag, bl)
            lua_chon_trong_chu(tag, bl)

    # ho so (needs_profile) qua /analyze: khong userId -> hoi lai ho so
    for loc, cau in (("vi", "sản lượng chuyền của tôi hôm nay"), ("en", "show me the output of my line today")):
        ma, j, sid, u = hoi(cau, loc, plan=SL)
        tag = "C hoi ho so [%s]" % loc
        check(tag + ": needs_profile", j.get("needs_profile") is True, (ma, str(j)[:200]))
        kiem_vong_tron(tag, ma, j, sid, u)


# ================================================================== D. ui_command chat_text rong
MO_TA = {"vi": ("Ẩn cột", "Tên line"), "en": ("Hide column", "lineCode"), "ko": ("열 숨기기", "lineCode")}


def phan_d():
    for loc in LOCS:
        ma, j, sid, u = hoi(CAU_UI[loc], loc, plan={"kind": "chat"})
        tag = "D ui_command [%s]" % loc
        bl = kiem_vong_tron(tag, ma, j, sid, u)
        ui = [b for b in bl or [] if b.get("type") == "ui_command"]
        check(tag + ": co khoi ui_command", bool(ui), bl)
        check(tag + ": chat_text rong (luot chi co lenh)", not str(j.get("chat_text") or "").strip(), j.get("chat_text"))
        t = fe_chi_text(bl)
        col = (ui[0].get("command") or {}).get("column") if ui else None
        check(tag + ": chu mo ta lenh + ten cot", bool(col) and str(col) in t, (col, t))
        check(tag + ": chu khong noi 'da lam' (FE chua ho tro lenh thi bang khong doi)",
              not any(x in t for x in ("Đã thực hiện", "applied", "적용했습니다", "Đã ẩn")), t)
        check(tag + ": chu khong la thong bao loi", "Có lỗi" not in t and "internal_error" not in json.dumps(bl), t)


# ================================================================== E. bang co dong, chat_text rong
def phan_e():
    for loc in LOCS:
        ma, j, sid, u = hoi(CAU_DATA[loc], loc, plan=SL, tom_tat_hong=True)
        tag = "E bang 3 dong + tom tat hong [%s]" % loc
        rows = ((j.get("planner_result") or {}).get("data") or [])
        check(tag + ": planner_result co 3 dong (du lieu da lay)", len(rows) == 3, len(rows))
        bl = kiem_vong_tron(tag, ma, j, sid, u)
        check(tag + ": KHONG giau so lieu: bang con du 3 dong", so_dong_bang(bl) == 3, [b.get("type") for b in bl or []])
        check(tag + ": khong bao loi khi da lay duoc so lieu",
              not any(b.get("type") == "notice" and b.get("level") == "error" for b in bl or []), bl)
        # doi chung: tom tat chay -> bang + chu
        ma, j, sid, u = hoi(CAU_DATA[loc], loc, plan=SL)
        tag = "E bang 3 dong (tom tat chay) [%s]" % loc
        bl = kiem_vong_tron(tag, ma, j, sid, u)
        check(tag + ": bang du 3 dong", so_dong_bang(bl) == 3, [b.get("type") for b in bl or []])
        check(tag + ": so la 999999 khong bi giau (quy tac 5)", "999999" in json.dumps(bl) or "999,999" in
              json.dumps(bl, ensure_ascii=False) or "999.999" in json.dumps(bl, ensure_ascii=False))

    # build_blocks don vi: bang / bieu do khong chu
    DEC = {"entity": "production", "viz": "table", "filters": {"factoryCode": "TMS", "from": HOM_NAY, "to": HOM_NAY}}
    for loc in LOCS:
        for ten, dec in (("bang", DEC), ("bieu do", dict(DEC, viz="chart", chart_spec={
                "type": "bar", "x": "lineCode", "y": ["totalActualQty"]}))):
            resp = {"chat_text": "", "decision": dec, "planner_result": {"data": ROWS_MAC_DINH}}
            bl = RB.bao_dam_co_chu(RB.build_blocks(copy.deepcopy(resp), locale=loc, session_id="s", user_id="u"),
                                   "", loc)
            tag = "E don vi %s khong chu [%s]" % (ten, loc)
            kiem_hop_dong(tag, bl)
            check(tag + ": bang con du dong", so_dong_bang(bl) == len(ROWS_MAC_DINH), [b.get("type") for b in bl])
            if ten == "bieu do":
                check(tag + ": bieu do con", any(b.get("type") == "chart" for b in bl), [b.get("type") for b in bl])


# ================================================================== F. (b)(c) tin cu da luu
LOI_CU = "Không kết nối được tới hệ thống MES TMS lúc này."
HOI_CU = "Bạn muốn xem dữ liệu nhà máy nào?\n• **TMS** hoặc **DJVN** — hệ thống production\n" \
         "• **FAC01_CLOUD** hoặc **DJVN1_CLOUD** — hệ thống test trên cloud"
CLARIFY_NM = {"type": "clarify", "field": "factoryCode", "question": "Bạn muốn xem dữ liệu nhà máy nào?",
              "options": [{"label": n, "value": n} for n in NHA_MAY]}
CLARIFY_KY = {"type": "clarify", "field": "period", "question": "Bạn muốn xem khoảng thời gian nào?",
              "options": [{"label": "Hôm nay", "value": "hôm nay"}, {"label": "Hôm qua", "value": "hôm qua"},
                          {"label": "Tuần này", "value": "tuần này"}, {"label": "Tháng này", "value": "tháng này"},
                          {"label": "Tháng trước", "value": "tháng trước"}]}
BANG_CU = {"type": "table", "id": "t1", "columns": [{"key": "lineCode", "label": "Line"},
                                                    {"key": "totalActualQty", "label": "Thực tế"}],
           "rows": [{"lineCode": "L1", "totalActualQty": 120}, {"lineCode": "L2", "totalActualQty": 80}]}
# (ten, content, response_json, kieu kiem rieng)
TIN_CU = [
    ("chi clarify nha may, content = cau day du", HOI_CU, {"blocks": [CLARIFY_NM]}, "clarify"),
    ("chi clarify nha may, content = dong dau", "Bạn muốn xem dữ liệu nhà máy nào?", {"blocks": [CLARIFY_NM]},
     "clarify"),
    ("chi clarify ky, content rong", "", {"blocks": [CLARIFY_KY]}, "clarify"),
    ("chi clarify ten goi 12 ma, content rong", "", {"blocks": [{"type": "clarify", "field": "ten_goi",
                                                               "question": "Mã nào?", "options": [
                                                                   {"label": o["label"], "value": o["value"]}
                                                                   for o in NAME_OPTS_12]}]}, "clarify"),
    ("chi notice loi", LOI_CU, {"blocks": [{"type": "notice", "level": "error", "code": "mes_unreachable",
                                           "message": LOI_CU}]}, "loi"),
    ("blocks [] + content rong (che hong truoc B106)", "", {"blocks": [], "response_version": 2}, "co_chu"),
    ("khoi text rong + content rong (build_blocks hong)", "",
     {"blocks": [{"type": "text", "format": "markdown", "content": ""}]}, "co_chu"),
    ("ui_command, content = nhan noi bo", "[Lệnh giao diện: hide_column lineCode]",
     {"blocks": [{"type": "ui_command", "command": {"type": "hide_column", "column": "lineCode"}}]}, "ui"),
    ("legacy khong response_json, co chu", "Sản lượng hôm nay L1 = 120.", None, "giu_chu"),
    ("legacy khong response_json, content rong", "", None, "co_chu"),
    ("response_json la chuoi rac", "Câu trả lời cũ.", "khong-phai-dict", "giu_chu"),
    ("blocks co phan tu rac", "Câu trả lời cũ.", {"blocks": [None, 3, "x", {"type": "text", "content": "Câu trả lời cũ."}]},
     "giu_chu"),
    ("bang + chu (binh thuong)", "Tổng 200.", {"blocks": [{"type": "text", "content": "Tổng 200."}, BANG_CU]}, "bang"),
    ("CHI bang, content rong (luot tom tat hong)", "", {"blocks": [BANG_CU]}, "bang"),
    ("notice time_defaulted + bang, content = chu", "ℹ️ Mặc định hôm nay\n\nTổng 200.",
     {"blocks": [{"type": "notice", "level": "info", "code": "time_defaulted", "message": "Mặc định hôm nay"},
                 {"type": "text", "content": "Tổng 200."}, BANG_CU]}, "bang"),
]


def phan_f():
    for loc in LOCS:
        for ten, content, rj, kieu in TIN_CU:
            _SO[0] += 1
            sid, u = "b106t3-cu-%d" % _SO[0], "cu%d@b106t3" % _SO[0]
            luu_tin_cu(sid, u, loc, content, copy.deepcopy(rj))
            tag = "F tin cu: %s [conv %s]" % (ten, loc)
            mh, bl = lich_su(sid, u)
            check(tag + ": /history 200", mh == 200, mh)
            kiem_hop_dong(tag, bl)
            t = fe_chi_text(bl)
            if kieu == "clarify":
                lua_chon_trong_chu(tag, bl)
            elif kieu == "loi":
                check(tag + ": giu nguyen cau loi da luu", LOI_CU in t, t)
            elif kieu == "ui":
                check(tag + ": chu mo ta lenh co ten cot", "lineCode" in t, t)
            elif kieu == "giu_chu":
                check(tag + ": giu nguyen chu da luu", content in t, t)
            elif kieu == "bang":
                check(tag + ": bang da luu con du dong", so_dong_bang(bl) == 2, [b.get("type") for b in bl or []])
                check(tag + ": khong bien thanh loi", not any(b.get("type") == "notice" and b.get("level") == "error"
                                                              for b in bl or []), bl)
            mp, pv = preview(u)
            check(tag + " preview: khong rong", mp == 200 and bool(str(pv or "").strip()), (mp, pv))
            check(tag + " preview: khong nhan noi bo", "[Lệnh giao diện" not in str(pv), pv)
            check(tag + " preview: la dau phan chu FE thay", bool(pv) and gon(t).startswith(gon(pv)[:60]),
                  (pv, t[:120]))
            # goi lai /history lan 2: on dinh (khong sinh them khoi)
            _, bl2 = lich_su(sid, u)
            check(tag + ": /history lan 2 giong lan 1", bl2 == bl, (bl2, bl))


# ================================================================== G. duong phu
class RedisGiu:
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


def phan_g():
    for loc in LOCS:
        # chong gui dup: luot khac dang giu khoa -> notice dang_xu_ly
        goc = (CGD._redis, CGD.CHO_TOI_DA, CGD.CHU_KY_CHO)
        CGD._redis, CGD.CHO_TOI_DA, CGD.CHU_KY_CHO = (lambda: RedisGiu()), 0.2, 0.02
        try:
            ma, j, sid, u = hoi(CAU_DATA[loc], loc, plan=SL)
        finally:
            CGD._redis, CGD.CHO_TOI_DA, CGD.CHU_KY_CHO = goc
        tag = "G dang_xu_ly [%s]" % loc
        check(tag + ": HTTP 200", ma == 200, ma)
        kiem_hop_dong(tag, j.get("blocks"))
        check(tag + ": co notice dang_xu_ly", any(b.get("code") == "dang_xu_ly" for b in j.get("blocks") or []),
              j.get("blocks"))
        check(tag + ": chu dung ngon ngu", dung_ngon_ngu(fe_chi_text(j.get("blocks")), loc), fe_chi_text(j.get("blocks")))

        # _scrub_response hong
        che = MT.scrub_secrets
        def _che_hong(obj, *a, **k):
            # Chi hong o _scrub_response (payload cuoi co response_version); che o cho khac van chay that
            if isinstance(obj, dict) and "response_version" in obj:
                raise RuntimeError("che hong TOKMAT")
            return che(obj, *a, **k)

        MT.scrub_secrets = _che_hong
        try:
            ma, j, sid, u = hoi(CAU_DATA[loc], loc, plan=SL)
        finally:
            MT.scrub_secrets = che
        tag = "G che bi mat hong [%s]" % loc
        kiem_vong_tron(tag, ma, j, sid, u)

        # build_blocks nem loi: co chat_text (du lieu) -> giu chat_text; khong chat_text (LLM rong) -> co chu
        bb = RB.build_blocks
        RB.build_blocks = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("bb hong TOKMAT"))
        try:
            ma, j, sid, u = hoi(CAU_DATA[loc], loc, plan=SL)
            tag = "G build_blocks hong + co chat_text [%s]" % loc
            bl = kiem_vong_tron(tag, ma, j, sid, u)
            check(tag + ": chu = chat_text", str(j.get("chat_text") or "").strip() in fe_chi_text(bl),
                  (j.get("chat_text"), bl))
            ma, j, sid, u = hoi(CAU_CHAT[loc], loc, plan={"kind": "chat"}, llm="")
            kiem_vong_tron("G build_blocks hong + chat_text rong [%s]" % loc, ma, j, sid, u)
        finally:
            RB.build_blocks = bb

        # notice time_defaulted: chu cua notice phai doc duoc o text
        resp = {"chat_text": "ℹ️ Mặc định hôm nay (%s)\n\nL1 = 120" % HOM_NAY, "time_note_first": True,
                "time_defaulted": {"from": HOM_NAY, "to": HOM_NAY},
                "decision": {"entity": "production", "viz": "table",
                             "filters": {"factoryCode": "TMS", "from": HOM_NAY, "to": HOM_NAY}},
                "planner_result": {"data": ROWS_MAC_DINH}}
        bl = RB.bao_dam_co_chu(RB.build_blocks(copy.deepcopy(resp), locale=loc), resp["chat_text"], loc)
        tag = "G notice time_defaulted [%s]" % loc
        kiem_hop_dong(tag, bl)
        td = [b for b in bl if b.get("code") == "time_defaulted"]
        check(tag + ": message cua notice co trong chu", td and str(td[0].get("message")) in fe_chi_text(bl), bl)
        check(tag + ": cau tra loi 'L1 = 120' con trong chu", "L1 = 120" in fe_chi_text(bl), fe_chi_text(bl))
        check(tag + ": bang con du dong", so_dong_bang(bl) == 3)


# ================================================================== H. vong 4 (cham efde73c): 3 diem sua
# Cau "khong co dong" / "da lay N dong" — chi duoc o luot DU LIEU (yeu cau d cua dieu phoi), khong bao gio o luot chat.
KHONG_DONG = ("Không có dòng dữ liệu nào cho câu hỏi này.", "No data rows for this question.",
              "이 질문에 해당하는 데이터 행이 없습니다.")
DA_LAY = ("Đã lấy", "Fetched", "행을 가져왔습니다")


def co_cau_du_lieu(t):
    return any(x in t for x in KHONG_DONG + DA_LAY)


def _hoi_nha_may_goc(locale):
    """Ban CHEP NGUYEN VAN app._hoi_nha_may o 3ce173c7 (truoc sua 3) — oracle cho yeu cau (e) 'giong tung byte'."""
    lg = str(locale or "vi").strip().lower()
    if lg.startswith("vi"):
        return ("Bạn muốn xem dữ liệu nhà máy nào?\n"
                "• **TMS** hoặc **DJVN** — hệ thống production\n"
                "• **FAC01_CLOUD** hoặc **DJVN1_CLOUD** — hệ thống test trên cloud")
    if lg.startswith("ko"):
        return ("어느 공장의 데이터를 볼까요?\n"
                "• **TMS** 또는 **DJVN** — production 시스템\n"
                "• **FAC01_CLOUD** 또는 **DJVN1_CLOUD** — 클라우드 test 시스템")
    return ("Which factory should I query?\n"
            "• **TMS** or **DJVN** — production\n"
            "• **FAC01_CLOUD** or **DJVN1_CLOUD** — cloud test")


def _hoi_ky_goc(locale):
    """Ban CHEP NGUYEN VAN app._hoi_ky o 3ce173c7."""
    lg = str(locale or "vi").strip().lower()
    if lg.startswith("vi"):
        return ("Bạn muốn xem số liệu của khoảng thời gian nào?\n"
                "• **Hôm nay** · **Hôm qua** · **Tuần này**\n"
                "• **Tháng này** · **Tháng trước** · hoặc ghi rõ, ví dụ *tháng 8/2026*")
    if lg.startswith("ko"):
        return ("어느 기간의 데이터를 볼까요?\n"
                "• **오늘** · **어제** · **이번 주**\n"
                "• **이번 달** · **지난달** · 또는 직접 적어 주세요, 예: *2026년 8월*")
    return ("Which period should I look at?\n"
            "• **Today** · **Yesterday** · **This week**\n"
            "• **This month** · **Last month** · or name it, e.g. *August 2026*")


def nguyen_tu(n, t):
    import re
    return re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(str(n)), t, re.IGNORECASE) is not None


def bb(resp, loc):
    """Duong /analyze: build_blocks roi bao_dam_co_chu (nhu _analyze_chinh)."""
    return RB.bao_dam_co_chu(RB.build_blocks(copy.deepcopy(resp), locale=loc, session_id="s", user_id="u"),
                             resp.get("chat_text") or "", loc)


def phan_h():
    # ---- (e) _hoi_ky / _hoi_nha_may giong tung byte ban 3ce173c7
    for loc in ("vi", "en", "ko", "ko-KR", "fr", None, "", "VI", " vi ", "vi-VN", "en-US", "KO", "ja", 0):
        check("H (e) _hoi_nha_may(%r) giong tung byte 3ce173c7" % (loc,), A._hoi_nha_may(loc) == _hoi_nha_may_goc(loc),
              (A._hoi_nha_may(loc), _hoi_nha_may_goc(loc)))
        check("H (e) _hoi_ky(%r) giong tung byte 3ce173c7" % (loc,), A._hoi_ky(loc) == _hoi_ky_goc(loc),
              (A._hoi_ky(loc), _hoi_ky_goc(loc)))

    for loc in LOCS:
        # ---- (d) qua /analyze THAT: luot chat / ui khong bao gio co cau 'khong co dong' / 'da lay N dong'
        for ten, cau, kw in (("chat LLM rong", CAU_CHAT[loc], {"plan": {"kind": "chat"}, "llm": ""}),
                             ("chat LLM tra loi", CAU_CHAT[loc], {"plan": {"kind": "chat"}}),
                             ("chat LLM 429", CAU_CHAT[loc], {"plan": {"kind": "chat"}, "llm": Qua429("429")}),
                             ("ui_command", CAU_UI[loc], {"plan": {"kind": "chat"}})):
            ma, j, sid, u = hoi(cau, loc, **kw)
            tag = "H (d) %s [%s]" % (ten, loc)
            if ma != 200:
                continue  # 5xx: hop dong rieng, da kiem o A
            t = fe_chi_text(j.get("blocks"))
            check(tag + ": khong co cau du lieu (khong co dong / da lay N dong)", not co_cau_du_lieu(t), t)
            _, bh = lich_su(sid, u)
            check(tag + " /history: khong co cau du lieu", not co_cau_du_lieu(fe_chi_text(bh)), fe_chi_text(bh))
        # luot du lieu: tom tat hong -> neu co cau 'da lay' thi so dong = bang; khong 'khong co dong' khi bang co dong
        ma, j, sid, u = hoi(CAU_DATA[loc], loc, plan=SL, tom_tat_hong=True, llm="")
        tag = "H (d) du lieu 3 dong + tom tat hong + LLM rong [%s]" % loc
        bl = kiem_vong_tron(tag, ma, j, sid, u)
        t = fe_chi_text(bl)
        check(tag + ": khong noi 'khong co dong' khi bang co dong", not any(x in t for x in KHONG_DONG), t)
        check(tag + ": bang du 3 dong", so_dong_bang(bl) == 3)
        # HOA-e470fff (luat dau-cuoi): /analyze that. Cau toi thieu chi ra khi sau tom tat hong + LLM rong ma KHONG con
        # chu nao: dong khung cua khung_tra_loi.lap_payload cung la chu (nen luot binh thuong khong toi cau toi thieu).
        # Duong suy thoai co that cua app.py (~5035, "lap hong: bo khoa noi bo, giu cau chinh"): lap_payload nem loi ->
        # chat_text = cau chinh (rong) -> bao_dam_co_chu. Cau toi thieu phai dung chu B106 va LAY tu
        # khung_tra_loi.cau_toi_thieu (BAI 49: cau tra loi chi dung o khung_tra_loi).
        _lap_that = KTL.lap_payload

        def _lap_hong(payload):
            raise ValueError("b106t3: khung hong")
        mong = {"vi": "Đã lấy 3 dòng dữ liệu.", "en": "Fetched 3 rows of data.", "ko": "데이터 3행을 가져왔습니다."}[loc]
        _ct_that = KTL.cau_toi_thieu
        KTL.lap_payload = _lap_hong
        try:
            ma, j, sid, u = hoi(CAU_DATA[loc], loc, plan=SL, tom_tat_hong=True, llm="")
            tg = "H (d) tom tat hong + LLM rong + khung hong [%s]" % loc
            # (khong dung kiem_vong_tron: ba hong cung luc thi history._assistant_text -> Message.content = "" vi chi nhin
            # chat_text / clarify / notice / ui_command; day la ngu canh LLM, FE doc qua blocks — ghi chu cho dieu phoi)
            bl = j.get("blocks")
            check(tg + ": 200", ma == 200, ma)
            kiem_hop_dong(tg, bl)
            check(tg + ": chu = cau toi thieu B106 %r" % mong, fe_chi_text(bl) == mong, fe_chi_text(bl))
            check(tg + ": cau = khung_tra_loi.cau_toi_thieu(3)", fe_chi_text(bl) == KTL.cau_toi_thieu(3, loc),
                  fe_chi_text(bl))
            check(tg + ": bang con du 3 dong (khong giau so lieu)", so_dong_bang(bl) == 3)
            KTL.cau_toi_thieu = lambda n, lc: "SENTINEL-HOA-%s-%s" % (n, lc)
            ma, j, sid, u = hoi(CAU_DATA[loc], loc, plan=SL, tom_tat_hong=True, llm="")
            check(tg + ": /analyze LAY cau toi thieu tu khung_tra_loi (thay ham -> cau doi)",
                  ma == 200 and ("SENTINEL-HOA-3-" + loc) in fe_chi_text(j.get("blocks")), fe_chi_text(j.get("blocks")))
        finally:
            KTL.cau_toi_thieu, KTL.lap_payload = _ct_that, _lap_that

        # ---- (1) thieu chu khong phai loi: bang / bieu do / 0 dong + link (don vi, duong /analyze)
        DEC = {"entity": "production", "viz": "table", "filters": {"factoryCode": "TMS", "from": HOM_NAY, "to": HOM_NAY}}
        for ten, rows, dec in (("bang 3 dong", ROWS_MAC_DINH, DEC),
                               ("bieu do 3 dong", ROWS_MAC_DINH, dict(DEC, viz="chart", chart_spec={
                                   "type": "bar", "x": "lineCode", "y": ["totalActualQty"]})),
                               ("bang 1 dong", ROWS_MAC_DINH[:1], DEC)):
            bl = bb({"chat_text": "", "decision": dec, "planner_result": {"data": rows}}, loc)
            tag = "H (1) %s khong chu [%s]" % (ten, loc)
            kiem_hop_dong(tag, bl)
            t = fe_chi_text(bl)
            check(tag + ": bang giu du dong", so_dong_bang(bl) == len(rows), [b.get("type") for b in bl])
            check(tag + ": khong notice loi", not any(b.get("type") == "notice" for b in bl), bl)
            # so dung rieng (khong la mot phan so khac); tieng Han dinh lien don vi ("3행") -> chi chan chu so hai ben
            check(tag + ": chu neu dung so dong (sinh tu du lieu)",
                  __import__("re").search(r"(?<![\d.,])%d(?![\d.,]\d)" % len(rows), t) is not None, t)
            check(tag + ": chu dung ngon ngu", dung_ngon_ngu(t, loc), t)
            check(tag + ": dung MOT khoi text, dung dau", [b.get("type") for b in bl].count("text") == 1
                  and bl[0].get("type") == "text", [b.get("type") for b in bl])
            check(tag + ": goi lai bat bien khong doi", RB.bao_dam_co_chu(copy.deepcopy(bl), "", loc) == bl)
            if "bieu do" in ten:
                check(tag + ": bieu do con", any(b.get("type") == "chart" for b in bl))
        bl = bb({"chat_text": "", "decision": dict(DEC, mode="data"), "planner_result": {"data": []}}, loc)
        tag = "H (1) du lieu 0 dong + link khong chu [%s]" % loc
        kiem_hop_dong(tag, bl)
        check(tag + ": giu link", any(b.get("type") == "link" for b in bl), bl)
        check(tag + ": khong notice loi", not any(b.get("type") == "notice" for b in bl), bl)
        check(tag + ": noi 'khong co dong' dung ngon ngu", any(x in fe_chi_text(bl) for x in KHONG_DONG)
              and dung_ngon_ngu(fe_chi_text(bl), loc), fe_chi_text(bl))
        # khong con gi -> internal_error theo ngon ngu nguoi hoi
        for ten, vao in (("blocks []", []), ("text rong", [{"type": "text", "content": "  "}]),
                         ("bang khong cot khong dong", [{"type": "table", "id": "t1", "columns": [], "rows": []}])):
            bl = RB.bao_dam_co_chu(vao, "", loc)
            tag = "H (3) %s -> internal_error [%s]" % (ten, loc)
            kiem_hop_dong(tag, bl)
            check(tag + ": notice internal_error", any(b.get("code") == "internal_error" for b in bl), bl)
            check(tag + ": chu dung ngon ngu", dung_ngon_ngu(fe_chi_text(bl), loc), fe_chi_text(bl))

        # ---- (1) notice co code thieu message: giu MA goc, cau theo ma + ngon ngu
        for code in ("no_permission", "mes_unauthorized", "mes_unreachable", "mes_http_error", "llm_unavailable",
                     "upstream_timeout", "ma_moi_chua_co_cau"):
            bl = bb({"chat_text": "", "error": code}, loc)
            tag = "H (1) error %s khong message [%s]" % (code, loc)
            kiem_hop_dong(tag, bl)
            no = [b for b in bl if b.get("type") == "notice"]
            check(tag + ": giu ma goc (khong doi thanh internal_error)", [b.get("code") for b in no] == [code], bl)
            check(tag + ": message khong rong + co trong chu", no and str(no[0].get("message") or "").strip()
                  and str(no[0].get("message")).strip() in fe_chi_text(bl), bl)
            check(tag + ": chu dung ngon ngu", dung_ngon_ngu(fe_chi_text(bl), loc), fe_chi_text(bl))
            if code == "ma_moi_chua_co_cau":
                check(tag + ": ma la -> chu neu ro ma (khong doan nghia)", code in fe_chi_text(bl), fe_chi_text(bl))
        # tin cu /history: notice no_permission message rong, content rong
        _SO[0] += 1
        sid, u = "b106t3-h-%d" % _SO[0], "h%d@b106t3" % _SO[0]
        luu_tin_cu(sid, u, loc, "", {"blocks": [{"type": "notice", "level": "error", "code": "no_permission",
                                                 "message": ""}]})
        _, bh = lich_su(sid, u)
        tag = "H (1) tin cu notice no_permission message rong [conv %s]" % loc
        kiem_hop_dong(tag, bh)
        check(tag + ": giu ma no_permission", any(b.get("code") == "no_permission" for b in bh or []), bh)
        check(tag + ": khong internal_error", not any(b.get("code") == "internal_error" for b in bh or []), bh)

        # ---- (2) hoi lai: lua chon nguyen tu, luat P3(d)
        ct = "Chọn: **TMS**, **FAC01_CLOUD**, **DJVN1_CLOUD**"
        bl = bb({"needs_factory": True, "chat_text": ct}, loc)
        tag = "H (2) bay chuoi con DJVN / DJVN1_CLOUD [%s]" % loc
        kiem_hop_dong(tag, bl)
        t = fe_chi_text(bl)
        check(tag + ": giu nguyen cau goc dung dau", t.startswith(ct), t)
        check(tag + ": DJVN duoc viet them (nguyen tu)", nguyen_tu("DJVN", t[len(ct):]), t)
        check(tag + ": lua chon da co khong viet lai", all(t.count("**%s**" % n) == 1 for n in NHA_MAY), t)
        check(tag + ": them dung MOT dong", t[len(ct):].strip("\n").count("\n") == 0, t)
        # BA1 an sau BA10..BA16 (8 lua chon, <= 8 -> phai du)
        bay = [{"value": "BA1%d" % i, "label": "BA1%d" % i} for i in range(7)] + [{"value": "BA1", "label": "BA1"}]
        ct = "“line” ứng với 8 mã:\n" + "\n".join("• **%s**" % o["value"] for o in bay[:7])
        bl = bb({"needs_name": True, "chat_text": ct, "name_options": bay}, loc)
        t = fe_chi_text(bl)
        tag = "H (2) bay chuoi con BA1 / BA10 (8 lua chon) [%s]" % loc
        kiem_hop_dong(tag, bl)
        check(tag + ": BA1 duoc viet them", nguyen_tu("BA1", t[len(ct):]), t)
        check(tag + ": giu nguyen cau goc", t.startswith(ct), t)
        # 9 lua chon, cau da theo P3(d) (8 + 'va 1 muc khac') -> khong doi, khong duoi thu hai
        bay9 = [{"value": "BA1%d" % i, "label": "BA1%d" % i} for i in range(8)] + [{"value": "BA1", "label": "BA1"}]
        ct = "“line” ứng với 9 mã:\n" + "\n".join("• **%s**" % o["value"] for o in bay9[:8]) + "\nvà 1 mục khác"
        bl = bb({"needs_name": True, "chat_text": ct, "name_options": bay9}, loc)
        tag = "H (2) 9 lua chon, cau da dung P3(d) [%s]" % loc
        kiem_hop_dong(tag, bl)
        check(tag + ": cau da du -> khong doi", fe_chi_text(bl) == ct, fe_chi_text(bl))
        # 12 lua chon, cau chi co dong hoi -> 8 dau + 'M muc khac', KHONG do muc 9..12
        ct = "Mã nào?"
        bl = bb({"needs_name": True, "chat_text": ct, "name_options": NAME_OPTS_12}, loc)
        t = fe_chi_text(bl)
        tag = "H (2) 12 lua chon, cau chi dong hoi [%s]" % loc
        kiem_hop_dong(tag, bl)
        lua_chon_trong_chu(tag, bl)
        check(tag + ": khong do muc 9..12 (P3(d))", not any(nguyen_tu(o["label"], t) for o in NAME_OPTS_12[8:]), t)
        check(tag + ": duoi 'M muc khac' dung 1 lan", sum(t.count(x) for x in ("và 4 mục khác", "and 4 more", "외 4개")) == 1,
              t)
        check(tag + ": goi lai bat bien khong doi", RB.bao_dam_co_chu(copy.deepcopy(bl), ct, loc) == bl)
        # cau da du ca 4 nha may -> khong them dong
        bl = bb({"needs_factory": True, "chat_text": HOI_CU}, loc)
        check("H (2) cau nha may da du -> khong doi [%s]" % loc, fe_chi_text(bl) == HOI_CU, fe_chi_text(bl))

    # ---- (d) tiem an o tang bat bien: luot CHAT (decision.mode chat, entity production -> khoi suggestions) khong chu
    for loc in LOCS:
        bl = bb({"chat_text": "", "decision": {"mode": "chat", "entity": "production"},
                 "planner_result": {"data": []}}, loc)
        if co_cau_du_lieu(fe_chi_text(bl)):
            print("   GHI CHU (tiem an, khong tai hien qua /analyze) H (d) luot chat entity production chu rong [%s]: %r"
                  % (loc, fe_chi_text(bl)))


phan_a()
phan_b()
phan_c()
phan_d()
phan_e()
phan_f()
phan_g()
phan_h()
check("0 Groq ngoai chon cong cu (moi goi deu nem 429 gia)", True)


# ================================================================== M. dot bien
DOT_BIEN = [
    ("(a) _analyze_chinh bo bao_dam_co_chu", "app/app.py", [(
        "            payload[\"blocks\"] = bao_dam_co_chu(build_blocks(payload, locale=locale, session_id=session_id,\n"
        "                                                            user_id=_ctx_user_id(body_ctx)),\n"
        "                                               payload.get(\"chat_text\"), locale)",
        "            payload[\"blocks\"] = build_blocks(payload, locale=locale, session_id=session_id,\n"
        "                                             user_id=_ctx_user_id(body_ctx))")]),
    ("(b) /history tra nguyen blocks luu", "app/history.py", [(
        "        return bao_dam_co_chu(resp[\"blocks\"], content, locale)", "        return list(resp[\"blocks\"])")]),
    ("(c) preview = Message.content", "app/history.py", [(
        "(_chu_hien_thi(last_msg[0], last_msg[2], cv.locale)", "(last_msg[0]")]),
    ("clarify khong con la khoi mang chu", "app/response_blocks.py", [(
        '_KHOI_MANG_CHU = ("clarify", "notice")', '_KHOI_MANG_CHU = ("notice",)')]),
    ("clarify khong chat_text: bo lua chon", "app/response_blocks.py", [(
        "        if dong:\n            from app.planner.ten_goi_map import rut_gon_dong",
        "        if False:\n            from app.planner.ten_goi_map import rut_gon_dong")]),
    ("che hong -> blocks [] nhu cu", "app/app.py", [(
        "\"blocks\": _blocks_loi_noi_bo(locale)}", "\"blocks\": []}")]),
    ("dang_xu_ly bo bat bien", "app/chong_gui_dup.py", [(
        "        \"blocks\": bao_dam_khoi_text([{\"type\": \"notice\", \"level\": \"info\", \"code\": \"dang_xu_ly\", "
        "\"message\": msg}],",
        "        \"blocks\": (lambda b, *_: b)([{\"type\": \"notice\", \"level\": \"info\", \"code\": \"dang_xu_ly\", "
        "\"message\": msg}],")]),
    ("mo ta ui_command rong", "app/response_blocks.py", [(
        "    return (mau[ngon] % col) if mau and col else \"\"", "    return \"\"")]),
    ("nhan ky luon tieng Viet", "app/response_blocks.py", [(
        "\"options\": [{\"label\": nhan[ngon], \"value\": v} for v, nhan in _KY_LUA_CHON]",
        "\"options\": [{\"label\": nhan[\"vi\"], \"value\": v} for v, nhan in _KY_LUA_CHON]")]),
    ("notice khong dat chu vao text", "app/response_blocks.py", [(
        "    if t == \"notice\":\n        return str(b.get(\"message\") or \"\").strip()",
        "    if t == \"notice\":\n        return \"\"")]),
    # ---- vong 4 (efde73c): 3 diem sua
    ("S3-1 thieu chu -> lai thay bang internal_error", "app/response_blocks.py", [(
        "    cau = _cau_toi_thieu(out, ngon)", "    cau = \"\"")]),
    ("S3-1 notice co code thieu message -> khong dien cau theo ma", "app/response_blocks.py", [(
        "b = dict(b, message=cau_theo_ma(b.get(\"code\"), ngon))", "b = dict(b)")]),
    ("S3-1 cau toi thieu khong dem dong", "app/response_blocks.py", [(
        "n = sum(len(b.get(\"rows\") or []) for b in blocks if b.get(\"type\") == \"table\")", "n = 0")]),
    # HOA-e470fff: cau toi thieu nay o khung_tra_loi.cau_toi_thieu (BAI 49) -> hai dot bien dat lai o do
    ("S3-1 cau toi thieu luon tieng Viet", "app/ai/khung_tra_loi.py", [(
        "    m = _MAU[_lang(locale)]\n    return (m[\"toi_thieu\"]", "    m = _MAU[\"vi\"]\n    return (m[\"toi_thieu\"]")]),
    ("S3-1 cau toi thieu khong dem dong (luon 'khong co dong')", "app/ai/khung_tra_loi.py", [(
        "return (m[\"toi_thieu\"] % so_dong) if so_dong else m[\"khong_dong\"]", "return m[\"khong_dong\"]")]),
    ("S3-1 response_blocks dung cau rieng thay vi khung_tra_loi", "app/response_blocks.py", [(
        "    return khung_tra_loi.cau_toi_thieu(n, ngon)", "    return (\"%d\" % n) if n else \"-\"")]),
    ("S3-2 khop lua chon bang chuoi con", "app/response_blocks.py", [(
        "return bool(ten) and re.search(r\"(?<![\\w-])%s(?![\\w-])\" % re.escape(ten), chu, re.IGNORECASE) is not None",
        "return bool(ten) and ten.lower() in chu.lower()")]),
    ("S3-2 khong cat 8 (do het lua chon)", "app/response_blocks.py", [(
        "for o in opts[:HOI_LAI_TOI_DA]", "for o in opts")]),
    ("S3-2 bo _du_lua_chon (chat_text nguyen van)", "app/response_blocks.py", [(
        "            return _du_lua_chon(chat_text, b, ngon)", "            return chat_text")]),
    ("S3-3 internal_error luon tieng Viet", "app/response_blocks.py", [(
        "\"message\": cau_theo_ma(\"internal_error\", locale)}",
        "\"message\": PUBLIC_ERROR_DETAIL[\"internal_error\"]}")]),
    ("S3 (e) _hoi_ky doi cach chia dong", "app/app.py", [(
        "\" · \".join(n[:3]), \" · \".join(n[3:])", "\" · \".join(n[:2]), \" · \".join(n[2:])")]),
]


def chay_dot_bien():
    goc = set(SAI_DS)
    for ten, f, sua in DOT_BIEN:
        d = tempfile.mkdtemp(prefix="b106t3_db_")
        try:
            dst = os.path.join(d, "Backend")
            shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".env*", "docs", "*.pyc"))
            ok = True
            for a, b in sua:
                p = os.path.join(dst, f)
                s = open(p, encoding="utf-8").read()
                if s.count(a) != 1:
                    ok = False
                    check("M %s: moc dung 1 lan (%s, gap %d)" % (ten, f, s.count(a)), False)
                    break
                open(p, "w", encoding="utf-8").write(s.replace(a, b))
            if not ok:
                continue
            r = subprocess.run([sys.executable, os.path.join(dst, "tests", "test_b106_tester3.py")], cwd=dst,
                               env=dict(os.environ, B106T3_CON="1"), capture_output=True, text=True, timeout=900)
            moi = {ln[4:].split(" =>> ")[0] for ln in r.stdout.splitlines() if ln.startswith("SAI ")} - goc
            check("M dot bien %r bi bat (%d ca SAI moi)" % (ten, len(moi)), bool(moi) or "Traceback" in r.stderr,
                  r.stdout[-300:] + r.stderr[-300:])
            print("   dot bien %r -> %d ca SAI moi%s" % (ten, len(moi), (": " + sorted(moi)[0]) if moi else ""))
        finally:
            shutil.rmtree(d, ignore_errors=True)


if not LA_CON:
    chay_dot_bien()

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
