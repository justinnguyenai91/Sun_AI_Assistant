# -*- coding: utf-8 -*-
"""B65-2c — lich su chat (bang messages) khong giu cau LLM co so la sau khi co KIEM_SO_CHAN da chan.

Boi canh: nhanh xu ly save_message cau LLM goc (con so la) TRUOC chan_so.xu_ly; history.record_exchange chay SAU va
ghi chat_text da chan vao tin assistant cua luot. B65-2c khoa bang test + va 2 lo:
  - luot co >= 2 tin assistant: truoc day chi tin CUOI nhan chat_text -> tin truoc con so sai;
  - record_exchange hong giua chung (rollback): tin assistant con cau goc -> thu lai mot lan chi doi content.

A. Cau truc: chi history.py / ra_soat.py / planner/context_manager.py / models/ (+ dw/ten_goi.py: cong cu ngoai tuyen
   chi doc cau NGUOI DUNG) tham chieu bang messages o dong MA — them cho doc lich su moi -> test do.
B. /analyze (Groq / planner / Redis gia, DB gia giu Message that, context_manager + record_exchange THAT), co bat:
   duong du lieu, chat, about_result x (viet lai sach / viet lai van sai / Groq loi): moi tin assistant cua luot
   = chat_text cuoi, khong con "9 999" (Groq gia bia khi du lieu la 1234).
C. Luot 2 cung phien: moi messages gui LLM gia khong chua so sai — ca khi co tat va DB con nguyen cau sai.
D. Ca bien: co tat (giong tung dong ban 9acd455, response_json khong co "chan"); >= 2 tin assistant (qua /analyze
   va goi thang voi moi kieu hanh_dong / kiem_so / recent rong); session_id rong; DB tat (None); record_exchange
   no giua chung (commit / execute hong 1 lan -> van 200, DB mang cau da chan; DB hong han -> van 200);
   chan_so loi giua chung -> cau co dinh duoc luu. Khong co stream: app.py chi co /analyze tra mot lan.
E. Dot bien: bo phan doi moi tin assistant / bo lan thu lai / record_exchange khong ghi de -> do.

Chay: python tests/test_b65_2c.py   (tu thu muc Backend). Khong goi Groq / MES / Redis / DB that.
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
import re
import sys
import uuid
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b65-2c"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB652c-DichVu-9f8e7d", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b652c:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in list(ENV) + ["KIEM_SO_CHAN"]}
os.environ.update(ENV)
os.environ.pop("KIEM_SO_CHAN", None)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.sql import Select  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import chan_so, groq_keys, kiem_so, llm_router  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.models import database  # noqa: E402
from app.models.conversation import Conversation, Message  # noqa: E402
from app.planner import context_manager as cm_mod  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0
IM = [False]  # dang chay dot bien: SAI la mong doi, khong in

SAI = "9 999"
SAI_RE = re.compile(r"9[ ., ]?999")
BANG = [{"lineCode": "L1", "totalPlanQty": 2000, "totalActualQty": 1234}]
CAU_BIA = "Sản lượng L1 hôm nay là 9 999 sản phẩm."
VIET_LAI_SACH = "Sản lượng L1 hôm nay là 1234 sản phẩm."
VIET_LAI_BAN = "Sản lượng L1 hôm nay là 9 999 sản phẩm, đạt 77% kế hoạch."
HOM_NAY = te.today_vn().isoformat()


def bo_khung(ct):
    """B98+B101 (S1 22/10): chan chi thay CAU CHINH; dong khung do ma gan (chi so · nha may · ky) van dung dau.
    Test nay kiem cau chinh -> bo doan khung dau (chi khi co " · ")."""
    ct = ct if isinstance(ct, str) else ""
    dau, _, sau = ct.partition("\n\n")
    return sau if sau and " · " in dau else ct


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        if not IM[0]:
            print("SAI ", name)


def _dat_co(v):
    if v is None:
        os.environ.pop("KIEM_SO_CHAN", None)
    else:
        os.environ["KIEM_SO_CHAN"] = v


# ============================================================================ A. cau truc
_CHO_PHEP = ("history.py", "ra_soat.py", os.path.join("planner", "context_manager.py"))
# dw/ten_goi.py doc_chat: cong cu dung ban do ten goi NGOAI TUYEN, chi cot content cua tin NGUOI DUNG (khong vao prompt)
_CHO_PHEP_TEN_GOI = os.path.join("dw", "ten_goi.py")
_SQL_MSG = re.compile(r"\b(from|join|update|into)\s+messages\b", re.I)


def _docstrings(tree):
    ids = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            b = getattr(n, "body", None) or []
            if b and isinstance(b[0], ast.Expr) and isinstance(getattr(b[0], "value", None), ast.Constant) \
                    and isinstance(b[0].value.value, str):
                ids.add(id(b[0].value))
    return ids


def tham_chieu_messages(src):
    """Cac dong MA tham chieu model Message cua app.models.conversation / SQL tren bang messages (bo chu thich,
    docstring; models.chat.Message cua OpenAI-compat khong tinh)."""
    tree = ast.parse(src)
    doc = _docstrings(tree)
    hits = []
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and (n.module or "").endswith("models.conversation"):
            if any(a.name in ("Message", "*") for a in n.names):
                hits.append((n.lineno, "import Message"))
        elif isinstance(n, ast.Attribute) and n.attr == "Message":
            v = n.value
            ten = v.id if isinstance(v, ast.Name) else (v.attr if isinstance(v, ast.Attribute) else "")
            if ten == "conversation":
                hits.append((n.lineno, "conversation.Message"))
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in doc:
            if _SQL_MSG.search(n.value):
                hits.append((n.lineno, "SQL messages"))
    return hits


def phan_a():
    goc = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
    la = []
    co = {}
    for thu_muc, _d, files in os.walk(goc):
        for fn in files:
            if not fn.endswith(".py"):
                continue
            p = os.path.join(thu_muc, fn)
            rel = os.path.relpath(p, goc)
            hits = tham_chieu_messages(open(p, encoding="utf-8").read())
            if not hits:
                continue
            co[rel] = hits
            if rel in _CHO_PHEP or rel.startswith("models" + os.sep):
                continue
            if rel == _CHO_PHEP_TEN_GOI:
                continue
            la.append((rel, hits))
    check("A chi history / ra_soat / context_manager / models doc bang messages (la: %s)" % la, not la)
    check("A bo do thay that su (history.py, context_manager.py co trong ket qua: %s)" % sorted(co),
          "history.py" in co and os.path.join("planner", "context_manager.py") in co)
    tg = open(os.path.join(goc, _CHO_PHEP_TEN_GOI), encoding="utf-8").read()
    sql_tg = [m for m in re.findall(r'"([^"]*\bFROM messages\b[^"]*)"', tg, re.I)]
    check("A ten_goi.py: moi cau SQL tren messages chi doc tin nguoi dung (%s)" % sql_tg,
          sql_tg and all("role = 'user'" in s for s in sql_tg))
    # tu kiem bo do: cac kieu cai lich su vao prompt phai bi bat; chu thich / docstring / models.chat thi khong
    bat = ['from app.models.conversation import Message\n',
           'from app.models.conversation import Conversation, Message as M\n',
           'from app.models import conversation\nx = conversation.Message\n',
           'import app.models.conversation as conversation\nq = conversation.Message.content\n',
           'q = "SELECT content FROM messages WHERE role=\'assistant\'"\n',
           'q = """select m.content\n  from   messages m"""\n',
           'from app.models.conversation import *\n']
    for s in bat:
        check("A bo do bat: %r" % s[:50], bool(tham_chieu_messages(s)))
    bo = ['# from app.models.conversation import Message\n',
          'def f():\n    """SELECT content FROM messages"""\n    return 1\n',
          'from models.chat import ChatRequest, ChatResponse, Message, Choice\n',
          'from app.models.conversation import MessageFeedback\n',
          'x = "messages from the user"\n']
    for s in bo:
        check("A bo do khong bat nham: %r" % s[:50], not tham_chieu_messages(s))


# ============================================================================ DB gia (giu Message that)
class _Res:
    def __init__(self, items):
        self._items = list(items)

    def scalars(self):
        return self

    def first(self):
        return self._items[0] if self._items else None

    def all(self):
        return list(self._items)

    def scalar_one_or_none(self):
        return self._items[0] if self._items else None

    def scalar(self):
        return self._items[0] if self._items else None


def _thuoc_tinh(o):
    return {k: copy.deepcopy(v) for k, v in vars(o).items() if not k.startswith("_sa")}


class KhoGia:
    """Mot 'Postgres' gia song qua nhieu phien: add/flush/commit, rollback khi phien no (nhu get_db_session that).
    tat: get_db_session tra None. hong_execute(ten_bang, so_lan_goi) -> True thi execute nem loi.
    hong_commit: so lan cuoi phien (commit) se nem loi."""

    def __init__(self):
        self.convs, self.ctxs, self.msgs, self.khac = [], [], [], []
        self.next_id = 1
        self.tat = False
        self.hong_execute = None
        self.hong_commit = 0
        self.so_execute = 0
        self.so_add_msg = []

    def _tat_ca(self):
        return self.convs + self.ctxs + self.msgs

    def chup(self):
        return {"convs": list(self.convs), "ctxs": list(self.ctxs), "msgs": list(self.msgs),
                "attrs": [(o, _thuoc_tinh(o)) for o in self._tat_ca()]}

    def tra_lai(self, snap):
        self.convs, self.ctxs, self.msgs = list(snap["convs"]), list(snap["ctxs"]), list(snap["msgs"])
        for o, a in snap["attrs"]:
            for k, v in a.items():
                setattr(o, k, v)

    def gan_id(self):
        now = datetime.utcnow()
        for o in self._tat_ca():
            if getattr(o, "id", None) is None:
                o.id = self.next_id
                self.next_id += 1
            if hasattr(o, "created_at") and getattr(o, "created_at", None) is None:
                o.created_at = now

    def tin_cua(self, sid):
        c = next((c for c in self.convs if c.session_id == sid), None)
        return [] if c is None else sorted([m for m in self.msgs if m.conversation_id == c.id], key=lambda m: m.id)


class PhienGia:
    def __init__(self, kho):
        self.kho = kho
        self.snap = kho.chup()

    async def execute(self, stmt):
        k = self.kho
        k.so_execute += 1
        if not isinstance(stmt, Select):
            return _Res([])
        try:
            ent = stmt.column_descriptions[0].get("entity")
        except Exception:  # noqa: BLE001
            ent = None
        ten = getattr(ent, "__name__", "")
        if k.hong_execute and k.hong_execute(ten, k.so_execute):
            raise RuntimeError("b65-2c: DB hong giua chung")
        p = stmt.compile().params
        # DOSAN-GATE7 (harness M): recent_turns / recent_messages cua context_manager (1B.3) la select COT +
        # JOIN theo session_id, khong loc conversation_id nhu cac select entity ma kho gia nay mo phong;
        # truoc day chung roi ve _Res([]) -> cua so lich su luon rong -> cong G1/G2 (turn_record.table_on_screen,
        # GS-QUYET-0411) khong thay bang cua luot truoc -> about_result bi ha xuong chat o phan B.
        # Tra dong cua phien theo dung cac cot da select, id giam dan nhu ORDER BY cua cau lenh (caller tu cat limit).
        if "session_id_1" in p and "conversation_id_1" not in p:
            try:
                _cot = [c.key for c in stmt.selected_columns]
            except Exception:  # noqa: BLE001
                _cot = []
            if _cot and _cot[0] == "role" and "content" in _cot:
                _cids = {c.id for c in k.convs if c.session_id == p.get("session_id_1")}
                _rows = [m for m in k.msgs if m.conversation_id in _cids]
                _rows.sort(key=lambda m: m.id, reverse=True)
                return _Res([tuple(getattr(m, _k2, None) for _k2 in _cot) for m in _rows])
        if ten == "Conversation":
            return _Res([c for c in k.convs if c.session_id == p.get("session_id_1")])
        if ten == "SessionContext":
            cids = {c.id for c in k.convs if c.session_id == p.get("session_id_1")}
            return _Res([x for x in k.ctxs if x.conversation_id in cids])
        if ten == "Message" and "conversation_id_1" in p:
            t = p.get("created_at_1")
            return _Res(sorted([m for m in k.msgs if m.conversation_id == p["conversation_id_1"]
                                and (t is None or m.created_at >= t)], key=lambda m: m.id))
        return _Res([])

    def add(self, o):
        ten = type(o).__name__
        if ten == "Conversation":
            self.kho.convs.append(o)
        elif ten == "SessionContext":
            self.kho.ctxs.append(o)
        elif ten == "Message":
            self.kho.msgs.append(o)
            self.kho.so_add_msg.append(o.role)
        else:
            self.kho.khac.append(o)

    async def flush(self):
        self.kho.gan_id()

    async def commit(self):
        self.kho.gan_id()
        self.snap = self.kho.chup()

    async def rollback(self):
        self.kho.tra_lai(self.snap)


class CtxGia:
    def __init__(self, kho):
        self.kho = kho
        self.phien = None

    async def __aenter__(self):
        if self.kho.tat:
            return None
        self.phien = PhienGia(self.kho)
        return self.phien

    async def __aexit__(self, et, ev, tb):
        if self.phien is None:
            return False
        if et is not None:
            self.kho.tra_lai(self.phien.snap)
            return False
        if self.kho.hong_commit > 0:
            self.kho.hong_commit -= 1
            self.kho.tra_lai(self.phien.snap)
            raise RuntimeError("b65-2c: commit hong")
        self.kho.gan_id()
        return False


KHO = [KhoGia()]


def _get_db_session():
    return CtxGia(KHO[0])


# ============================================================================ Groq / planner / Redis gia
class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return copy.deepcopy(self.store.get(key))

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))

    async def delete(self, key):
        self.store.pop(key, None)


GOI = []  # moi messages gui LLM gia (Groq + route_llm), theo thu tu


class Groq:
    plan = None
    tra_loi = CAU_BIA          # cau tra loi tong hop / hoi ve bang
    viet_lai = VIET_LAI_SACH   # cau chan_so xin viet lai: chuoi hoac Exception

    @staticmethod
    async def chat_async(payload, timeout):
        msgs = payload.get("messages") or []
        GOI.append(("groq", copy.deepcopy(msgs)))
        dau = str(msgs[0].get("content")) if msgs else ""
        if "CONG CU:" in dau:
            return {"choices": [{"message": {"content": json.dumps(Groq.plan)}}]}
        if dau.startswith("You rewrite user messages"):
            raise RuntimeError("b65-2c: rewriter 429 gia")
        if dau.startswith("You correct a factory-data answer"):
            t = Groq.viet_lai
        else:
            t = Groq.tra_loi
        if isinstance(t, BaseException):
            raise t
        return {"choices": [{"message": {"content": t}, "finish_reason": "stop"}]}


def fake_route(messages, *a, **k):
    GOI.append(("route", copy.deepcopy(messages)))
    return Groq.tra_loi


class Planner:
    sid = None
    them_assistant = None  # chuoi -> luu them mot tin assistant (gia lap nhanh luu 2 lan trong mot luot)

    @staticmethod
    async def execute(request):
        if Planner.them_assistant and Planner.sid:
            await appmod.context_manager.save_message(session_id=Planner.sid, role="assistant",
                                                      content=Planner.them_assistant)
        dec = {"entity": "production", "action": "statistic", "group_by": ["line"], "order_by": None,
               "limit": None, "metrics": None, "template_id": "x", "adapter": "oee", "viz": "table",
               "filters": {"factoryCode": "TMS", "from": HOM_NAY, "to": HOM_NAY}}
        rows = copy.deepcopy(BANG)
        sem = {"intent": "statistic", "params": {}}
        # B102b: ngu canh luot luu tu ke hoach da chot (planner that ghi o _execute_single), planner gia cung ghi
        from app.planner import planner as _pl_mod
        _pl_mod._ghi_ke_hoach_luot(sem, dec)
        return {"data": rows, "count": len(rows), "_execution_plan": dec, "_semantic_plan": sem}


async def fake_intent(query):
    return {"intent": "statistic", "source": "b65-2c"}


async def fake_request(method, url, **kw):
    raise RuntimeError("b65-2c: khong goi MES")


class BatLog(logging.Handler):
    dong = []

    def emit(self, record):
        try:
            BatLog.dong.append(record.getMessage())
        except Exception:  # noqa: BLE001
            pass


FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
        "route": llm_router.route_llm, "request": mes_gateway.request, "planner": appmod.planner,
        "db": database.get_db_session, "cm_db": cm_mod.get_db_session, "record": history.record_exchange}


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    llm_router.route_llm = fake_route
    mes_gateway.request = fake_request
    appmod.planner = Planner
    database.get_db_session = _get_db_session
    cm_mod.get_db_session = _get_db_session
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete


def restore():
    RC.get, RC.set, RC.delete = REAL["get"], REAL["set"], REAL["delete"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
    llm_router.route_llm = REAL["route"]
    mes_gateway.request = REAL["request"]
    appmod.planner = REAL["planner"]
    database.get_db_session = REAL["db"]
    cm_mod.get_db_session = REAL["cm_db"]
    history.record_exchange = REAL["record"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


CLIENT = [None]
P_DATA = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}
P_CHAT = {"kind": "chat"}
P_ABOUT = {"kind": "about_result"}
Q_DATA = "sản lượng hôm nay theo line"
Q_CHAT = "bạn là ai vậy"
Q_ABOUT = "nhận xét giúp mình bảng vừa rồi"


def hoi(text, sid, plan, tra_loi=CAU_BIA, viet_lai=VIET_LAI_SACH):
    """Mot luot /analyze -> (ma, body, chan cua dong [KiemSo] | None, tin cua luot trong DB, GOI cua luot)."""
    Groq.plan, Groq.tra_loi, Groq.viet_lai = plan, tra_loi, viet_lai
    for k in [k for k in FC.store if k.startswith("toolsel:") or k.startswith("rewrite:")]:
        FC.store.pop(k, None)
    Planner.sid = sid
    GOI.clear()
    BatLog.dong = []
    kho = KHO[0]
    truoc = {id(m) for m in kho.tin_cua(sid)}
    r = goi_analyze(CLIENT[0], "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": sid,
                                                                       "factoryCode": "TMS"}},
                       headers={"Authorization": "Bearer " + API_KEY})
    try:
        b = r.json()
    except Exception:  # noqa: BLE001
        b = {}
    logs = [json.loads(m[len("[KiemSo] "):]) for m in BatLog.dong if m.startswith("[KiemSo] {")]
    chan = logs[-1].get("chan") if logs else None
    moi = [m for m in kho.tin_cua(sid) if id(m) not in truoc]
    return r.status_code, b, chan, moi, list(GOI)


def _sid(ten):
    return "b652c-%s-%s" % (ten, uuid.uuid4().hex[:8])


def _kiem_luot(ten, code, b, moi, cau_hoi, so_assistant=None):
    ct = b.get("chat_text") or ""
    check("%s: 200 + chat_text khong con so sai (%r)" % (ten, ct[:80]), code == 200 and ct and not SAI_RE.search(ct))
    users = [m for m in moi if m.role == "user"]
    asst = [m for m in moi if m.role == "assistant"]
    check("%s: DB co dung 1 tin user = cau hoi (%r)" % (ten, [m.content for m in users]),
          len(users) == 1 and users[0].content == cau_hoi)
    check("%s: DB co tin assistant (%d)" % (ten, len(asst)),
          len(asst) >= 1 and (so_assistant is None or len(asst) == so_assistant))
    check("%s: MOI tin assistant = chat_text cuoi (%r)" % (ten, [m.content[:60] for m in asst]),
          asst and all(m.content == ct for m in asst))
    check("%s: khong tin nao cua luot con so sai" % ten, not any(SAI_RE.search(m.content or "") for m in moi))
    rj = asst[-1].response_json if asst and isinstance(asst[-1].response_json, dict) else {}
    check("%s: response_json co blocks + kiem_so" % ten, bool(rj.get("blocks")) and isinstance(rj.get("kiem_so"), dict))
    return asst


# ============================================================================ B. ba duong, co bat
def phan_b():
    _dat_co("1")
    try:
        # (a) du lieu
        for ten, vl, mong in (("sach", VIET_LAI_SACH, ("viet_lai",)), ("ban", VIET_LAI_BAN, ("cau_mau", "cau_co_dinh")),
                              ("loi", RuntimeError("Groq 429 gia"), ("cau_mau", "cau_co_dinh"))):
            sid = _sid("data-" + ten)
            code, b, chan, moi, goi = hoi(Q_DATA, sid, P_DATA, viet_lai=vl)
            check("B data %s: chan = %s (%r)" % (ten, mong, chan), (chan or {}).get("hanh_dong") in mong)
            if ten == "sach":
                check("B data sach: chat_text = cau viet lai", bo_khung(b.get("chat_text")) == VIET_LAI_SACH)
            _kiem_luot("B data " + ten, code, b, moi, Q_DATA)
            check("B data %s: co goi Groq viet lai (chong dat gia)" % ten,
                  any("You correct a factory-data answer" in str(g[1][0].get("content")) for g in goi))
        # (b) chat: route_llm khong danh dau llm_viet va B58 guard_chat_reply da thay cau co so -> chan khong viet lai
        for ten, vl in (("sach", VIET_LAI_SACH), ("ban", VIET_LAI_BAN), ("loi", RuntimeError("Groq 429 gia"))):
            sid = _sid("chat-" + ten)
            code, b, chan, moi, goi = hoi(Q_CHAT, sid, P_CHAT, tra_loi="Mình là Sun, có 9 999 bạn đang dùng.",
                                          viet_lai=vl)
            check("B chat %s: da goi route_llm (chong dat gia)" % ten, any(g[0] == "route" for g in goi))
            check("B chat %s: chan khong viet lai (%r)" % (ten, chan),
                  (chan or {}).get("hanh_dong") in ("giu", "chi_log", "bo_qua"))
            _kiem_luot("B chat " + ten, code, b, moi, Q_CHAT)
        # (c) about_result: luot 1 du lieu (sach) -> luot 2 hoi ve bang, LLM bia so
        for ten, vl, mong in (("sach", VIET_LAI_SACH, ("viet_lai",)), ("ban", VIET_LAI_BAN, ("cau_mau", "cau_co_dinh")),
                              ("loi", RuntimeError("Groq 429 gia"), ("cau_mau", "cau_co_dinh"))):
            sid = _sid("about-" + ten)
            hoi(Q_DATA, sid, P_DATA, tra_loi=VIET_LAI_SACH)
            code, b, chan, moi, goi = hoi(Q_ABOUT, sid, P_ABOUT, viet_lai=vl)
            check("B about %s: di duong about_result (%r)" % (ten, (b.get("intent") or {}).get("tuyen")),
                  (b.get("intent") or {}).get("tuyen") == "about_result")
            check("B about %s: chan = %s (%r)" % (ten, mong, chan), (chan or {}).get("hanh_dong") in mong)
            _kiem_luot("B about " + ten, code, b, moi, Q_ABOUT)
            check("B about %s: DB ca phien khong con so sai" % ten,
                  not any(SAI_RE.search(m.content or "") for m in KHO[0].tin_cua(sid)))
    finally:
        _dat_co(None)


# ============================================================================ C. luot 2 khong mang so sai vao prompt
def phan_c():
    for co in ("1", None):
        _dat_co(co)
        try:
            sid = _sid("luot2-%s" % co)
            code1, b1, _c, moi1, _g = hoi(Q_DATA, sid, P_DATA, viet_lai=VIET_LAI_BAN)
            if co is None:
                # chong dat gia: co tat thi DB that su con cau sai -> luot 2 van khong duoc mang no vao prompt
                check("C co tat: luot 1 DB con nguyen cau sai (%r)" % [m.content for m in moi1],
                      any(SAI_RE.search(m.content or "") for m in moi1))
            for q, p in ((Q_ABOUT, P_ABOUT), ("thống kê theo model đi", P_DATA), (Q_CHAT, P_CHAT)):
                code, b, chan, moi, goi = hoi(q, sid, p, tra_loi=VIET_LAI_SACH)
                check("C co %r luot 2 %r: 200 + co goi LLM (%d)" % (co, q, len(goi)), code == 200 and goi)
                bi = [g[0] for g in goi if SAI_RE.search(json.dumps(g[1], ensure_ascii=False))]
                # Known red, low-priority L (GS E321): with KIEM_SO_CHAN off, turn 1 stores the unchecked number and
                # the B88 chat history (app.py _chat_lich_su) sends it to route_llm on turn 2 'bạn là ai vậy'. The
                # user-facing reply stays clean and prod runs KIEM_SO_CHAN=1; the residual risk is old unchecked
                # history rows. Expected red until the history-read fix lands; do not relax this check.
                check("C co %r luot 2 %r: khong messages nao gui LLM chua so sai (%s)" % (co, q, bi), not bi)
        finally:
            _dat_co(None)


# ============================================================================ D. ca bien
# DOSAN-GATE7 (K, nguon 1B.4): ban chep 9acd455 duoi day giu nguyen than ham cua no; co HAI chuyen doi co
# ten, ca hai chi de mo phong dung phan KIEM_SO_CHAN cua ban cu ngay trong ung dung hien tai (mau khoa
# N9-B93C v3): (1) chu ky nhan them turn_record= — caller hien tai (app.py, _persist_exchange) truyen khoa
# 1B.4 nay, ban 9acd455 chua co; (2) than ham luu khoa turn_record vao stored nhu history.py hien tai,
# de luot sau trong kich ban (cong G1/G2 doc turn_record cua luot truoc) di CUNG mot tuyen o ca hai phia —
# phep so nay co lap tac dong cua co KIEM_SO_CHAN, khong co lap ca tinh nang 1B.4. Khoa turn_record trong
# response_json van duoc _chuan_hoa loai khi so sanh (nhu request_id/usage; phong khi hai luot chay xuyen
# qua nua dem VN) va su co mat cua no duoc ghim rieng o phan_d_co_tat (chong dat gia).
_OLD_SRC = '''
async def record_exchange_9acd455(*, session_id, user_id, factory_code, locale, question, payload,
                                  started_at, request_id, kiem_so=None, turn_record=None):
    from app.models.conversation import Conversation, Message
    from app.models.database import get_db_session

    if not session_id:
        return
    stored = {
        "response_version": payload.get("response_version"),
        "request_id": request_id,
        "blocks": payload.get("blocks") or [],
        "usage": payload.get("usage"),
    }
    if isinstance(kiem_so, dict):
        stored[KHOA_KIEM_SO] = kiem_so
    if isinstance(turn_record, dict):
        stored["turn_record"] = turn_record  # DOSAN-GATE7 chuyen doi co ten (2) — xem ghi chu tren _OLD_SRC
    try:
        async with get_db_session() as db:
            if db is None:
                return
            conv = (await db.execute(
                select(Conversation).where(Conversation.session_id == session_id)
            )).scalars().first()
            if conv is None:
                conv = Conversation(session_id=session_id, user_id=user_id,
                                    factory_code=factory_code, locale=locale or "vi")
                db.add(conv)
                await db.flush()
            elif conv.user_id != user_id:
                logger.info("Bo qua luu lich su: phien khong thuoc nguoi hoi")
                return
            conv.updated_at = datetime.utcnow()

            recent = list((await db.execute(
                select(Message)
                .where(Message.conversation_id == conv.id, Message.created_at >= started_at)
                .order_by(Message.id.asc())
            )).scalars().all())
            if not any(m.role == "user" for m in recent):
                db.add(Message(conversation_id=conv.id, role="user", content=question or "",
                               request_id=request_id, created_at=started_at))
            else:
                for m in recent:
                    if m.role == "user" and not m.request_id:
                        m.request_id = request_id
            assistants = [m for m in recent if m.role == "assistant"]
            text = _assistant_text(payload)
            if assistants:
                last = assistants[-1]
                last.content = text or last.content
                last.response_json = stored
                last.request_id = request_id
            else:
                db.add(Message(conversation_id=conv.id, role="assistant", content=text,
                               response_json=stored, request_id=request_id))
    except Exception as e:
        logger.warning("Khong luu duoc lich su chat (%s): %s", session_id, type(e).__name__)
'''
_NS_OLD = dict(history.__dict__)
exec(compile(_OLD_SRC, "record_exchange@9acd455", "exec"), _NS_OLD)  # noqa: S102 — ban chep y nguyen de so
RECORD_9ACD455 = _NS_OLD["record_exchange_9acd455"]


def _chuan_hoa(tins):
    """Bo truong doi theo moi request (request_id, usage, gio) truoc khi so tung dong."""
    out = []
    for m in tins:
        rj = copy.deepcopy(m.response_json) if isinstance(m.response_json, dict) else m.response_json
        if isinstance(rj, dict):
            rj.pop("request_id", None)
            rj.pop("usage", None)
            rj.pop("turn_record", None)  # 1B.4 (DOSAN-GATE7): khoa ghi luot, ban 9acd455 khong co — xem ghi chu o _OLD_SRC
            # GS E435 (E300): record_exchange now also stores the other /analyze top-level keys for /history; this
            # suite isolates the KIEM_SO_CHAN flag, so compare only the keys 9acd455 stored.
            rj = {k: rj.get(k) for k in ("response_version", "blocks")} | (
                {"kiem_so": rj["kiem_so"]} if "kiem_so" in rj else {})
            if isinstance(rj.get("kiem_so"), dict):
                rj["kiem_so"].pop("request_id", None)
        out.append(json.dumps({"role": m.role, "content": m.content, "rj": rj}, ensure_ascii=False,
                              sort_keys=True, default=str))
    return out


def _chay_kich_ban(record, co, kich_ban):
    """Kho moi + record_exchange cho truoc -> danh sach dong DB da chuan hoa cua moi phien trong kich ban."""
    KHO[0] = KhoGia()
    history.record_exchange = record
    _dat_co(co)
    kq = []
    try:
        for i, (q, p, tl, vl, them) in enumerate(kich_ban):
            Planner.them_assistant = them
            sid = "b652c-so-%d" % (i // 2)
            code, b, chan, moi, _g = hoi(q, sid, p, tra_loi=tl, viet_lai=vl)
            kq.append((code, _chuan_hoa(moi), chan))
    finally:
        Planner.them_assistant = None
        history.record_exchange = REAL["record"]
        _dat_co(None)
    return kq


KICH_BAN = [(Q_DATA, P_DATA, CAU_BIA, VIET_LAI_BAN, None), (Q_ABOUT, P_ABOUT, CAU_BIA, VIET_LAI_SACH, None),
            (Q_CHAT, P_CHAT, "Mình là Sun, có 9 999 bạn.", VIET_LAI_SACH, None),
            (Q_DATA, P_DATA, CAU_BIA, VIET_LAI_SACH, "Sơ bộ: 9 999 sản phẩm."),
            (Q_DATA, P_DATA, VIET_LAI_SACH, VIET_LAI_SACH, "Sơ bộ: 1234 sản phẩm."),
            (Q_ABOUT, P_ABOUT, VIET_LAI_SACH, VIET_LAI_SACH, None)]


def phan_d_co_tat():
    for co in (None, "0", "off", "rác"):
        moi = _chay_kich_ban(REAL["record"], co, KICH_BAN)
        if co is None:
            # Chong dat gia cho phep chuan hoa turn_record (1B.4): phia MOI that su co ghi khoa nay vao
            # response_json — neu mot ngay no khong con ghi nua, phep loai o _chuan_hoa se che mat viec do.
            check("D co tat: phia moi co turn_record trong response_json (1B.4)",
                  any(isinstance(m.response_json, dict) and isinstance(m.response_json.get("turn_record"), dict)
                      for m in KHO[0].msgs if m.role == "assistant"))
        cu = _chay_kich_ban(RECORD_9ACD455, co, KICH_BAN)
        for i, ((c1, d1, ch1), (c0, d0, ch0)) in enumerate(zip(moi, cu)):
            check("D co tat %r kb %d: 200, DB giong tung dong ban 9acd455" % (co, i), c1 == c0 == 200 and d1 == d0)
            check("D co tat %r kb %d: khong co 'chan' (log + response_json)" % (co, i),
                  ch1 is None and not any('"chan"' in d for d in d1))
        check("D co tat %r: kich ban co tin mang so sai (chong dat gia)" % (co,),
              any(SAI_RE.search(d) for _c, ds, _h in moi for d in ds))


def phan_d_hai_assistant_analyze():
    """Nhanh luu them mot tin assistant trong luot (Planner gia goi save_message) -> ca hai tin = chat_text."""
    _dat_co("1")
    Planner.them_assistant = "Sơ bộ: 9 999 sản phẩm."
    try:
        for ten, vl in (("sach", VIET_LAI_SACH), ("ban", VIET_LAI_BAN)):
            KHO[0].so_add_msg = []
            code, b, chan, moi, _g = hoi(Q_DATA, _sid("hai-" + ten), P_DATA, viet_lai=vl)
            check("D 2 assistant %s: chan da sua (%r)" % (ten, chan),
                  (chan or {}).get("hanh_dong") in ("viet_lai", "cau_mau", "cau_co_dinh"))
            check("D 2 assistant %s: da add() dung user + 2 assistant (%s)" % (ten, KHO[0].so_add_msg),
                  KHO[0].so_add_msg == ["user", "assistant", "assistant"])
            _kiem_luot("D 2 assistant " + ten, code, b, moi, Q_DATA, so_assistant=2)
    finally:
        Planner.them_assistant = None
        _dat_co(None)


def _goi_thang(record, kiem, recent, text="Câu đã chặn.", sid="s-thang", payload=None):
    """record_exchange goi thang tren kho moi co san `recent` (role, content) cua luot -> (kho, tin cua luot)."""
    KHO[0] = kho = KhoGia()
    c = Conversation(session_id=sid, user_id=None, factory_code="TMS", locale="vi")
    kho.convs.append(c)
    kho.gan_id()
    cu = Message(conversation_id=c.id, role="assistant", content="Luot truoc: 9 999.")
    kho.msgs.append(cu)
    kho.gan_id()
    cu.created_at = datetime(2020, 1, 1)
    bat_dau = datetime.utcnow()
    for role, content in recent:
        kho.msgs.append(Message(conversation_id=c.id, role=role, content=content))
    kho.gan_id()
    pl = payload if payload is not None else {"chat_text": text, "blocks": [{"type": "text", "content": text}]}
    asyncio.run(record(session_id=sid, user_id=None, factory_code="TMS", locale="vi", question="q",
                       payload=pl, started_at=bat_dau, request_id="r1", kiem_so=kiem))
    return kho, [m for m in kho.tin_cua(sid) if m is not cu], cu


def phan_d_hai_assistant_thang():
    R2 = [("user", "q"), ("assistant", "Đầu: 9 999."), ("assistant", "Cuối: 9 999.")]
    for hd in ("viet_lai", "cau_mau", "cau_co_dinh"):
        kho, tins, cu = _goi_thang(REAL["record"], {"chan": {"hanh_dong": hd}}, R2)
        asst = [m for m in tins if m.role == "assistant"]
        check("D thang %s: ca 2 tin assistant = cau da chan (%r)" % (hd, [m.content for m in asst]),
              len(asst) == 2 and all(m.content == "Câu đã chặn." for m in asst))
        check("D thang %s: response_json chi o tin cuoi, khong them dong, luot truoc khong dong toi" % hd,
              asst[-1].response_json and asst[0].response_json is None and kho.so_add_msg == []
              and cu.content == "Luot truoc: 9 999.")
    # khong chac cau goc sai -> giu y het 9acd455 (chi tin cuoi)
    la = [{"chan": {"hanh_dong": x}} for x in ("giu", "chi_log", "bo_qua", None, "", "VIET_LAI", " viet_lai",
                                               "lạ", 5, ["viet_lai"], {"x": 1}, ("cau_mau",))]
    la += [{"chan": None}, {"chan": "viet_lai"}, {"chan": ["viet_lai"]}, {"chan": {}}, {}, None, "viet_lai", [],
           {"kiem_so": {"chan": {"hanh_dong": "viet_lai"}}}, 0, {"hanh_dong": "viet_lai"}]
    for kiem in la:
        for recent in (R2, [], [("user", "q")], [("assistant", "Một: 9 999.")], R2 + [("assistant", "Ba")]):
            try:
                _k1, t1, _c1 = _goi_thang(REAL["record"], copy.deepcopy(kiem), recent)
                d1 = _chuan_hoa(t1)
                _k0, t0, _c0 = _goi_thang(RECORD_9ACD455, copy.deepcopy(kiem), recent)
                d0 = _chuan_hoa(t0)
                ok = d1 == d0
            except Exception as e:  # noqa: BLE001
                ok = "loi %s" % type(e).__name__
            check("D thang kiem_so %r recent %d: giong 9acd455 (%s)" % (kiem, len(recent), ok), ok is True)
    # chan da sua + recent rong / chi user / 1 assistant: giong 9acd455 tru dung 1 tin assistant
    for recent in ([], [("user", "q")], [("assistant", "Một: 9 999.")]):
        kiem = {"chan": {"hanh_dong": "cau_mau"}}
        _k1, t1, _c = _goi_thang(REAL["record"], kiem, recent)
        _k0, t0, _c = _goi_thang(RECORD_9ACD455, kiem, recent)
        check("D thang cau_mau recent %r: giong 9acd455" % (recent,), _chuan_hoa(t1) == _chuan_hoa(t0))
    # chan da sua ma chat_text rong (khong text) -> khong xoa noi dung tin truoc
    kho, tins, _c = _goi_thang(REAL["record"], {"chan": {"hanh_dong": "viet_lai"}}, R2, payload={"blocks": []})
    _k0, t0, _c = _goi_thang(RECORD_9ACD455, {"chan": {"hanh_dong": "viet_lai"}}, R2, payload={"blocks": []})
    check("D thang chat_text rong: giong 9acd455 (khong ghi rong de)", _chuan_hoa(tins) == _chuan_hoa(t0))
    # session_id rong / khong phai chuoi rong: khong dung DB
    for sid in ("", None):
        KHO[0] = kho = KhoGia()
        asyncio.run(REAL["record"](session_id=sid, user_id=None, factory_code=None, locale="vi", question="q",
                                   payload={"chat_text": "x"}, started_at=datetime.utcnow(), request_id="r",
                                   kiem_so={"chan": {"hanh_dong": "viet_lai"}}))
        check("D session_id %r: 0 execute, 0 add" % (sid,), kho.so_execute == 0 and not kho.msgs)
    # phien cua nguoi khac: khong ghi (ke ca lan thu lai)
    KHO[0] = kho = KhoGia()
    c = Conversation(session_id="s-khac", user_id="b@x", factory_code="TMS", locale="vi")
    kho.convs.append(c)
    kho.gan_id()
    t0 = datetime.utcnow()
    m = Message(conversation_id=c.id, role="assistant", content="cua B: 9 999")
    kho.msgs.append(m)
    kho.gan_id()
    kho.hong_commit = 1
    asyncio.run(REAL["record"](session_id="s-khac", user_id="a@x", factory_code=None, locale="vi", question="q",
                               payload={"chat_text": "x"}, started_at=t0, request_id="r",
                               kiem_so={"chan": {"hanh_dong": "viet_lai"}}))
    check("D phien nguoi khac: khong doi tin cua ho", m.content == "cua B: 9 999")


def _boc(hong):
    """record_exchange THAT nhung truoc khi chay dat kieu hong cho kho (chi phien cua record_exchange)."""
    async def f(**kw):
        hong(KHO[0])
        try:
            return await REAL["record"](**kw)
        finally:
            KHO[0].hong_commit = 0
            KHO[0].hong_execute = None
    return f


def phan_d_hong():
    _dat_co("1")
    try:
        # DB tat (get_db_session -> None): van 200, chat_text da chan, khong ghi gi
        KHO[0] = KhoGia()
        KHO[0].tat = True
        code, b, chan, moi, _g = hoi(Q_DATA, _sid("tat"), P_DATA, viet_lai=VIET_LAI_SACH)
        check("D DB tat: 200 + chat_text da chan + 0 tin", code == 200 and bo_khung(b.get("chat_text")) == VIET_LAI_SACH
              and not KHO[0].msgs and (chan or {}).get("hanh_dong") == "viet_lai")
        KHO[0] = KhoGia()

        def _commit(k):
            k.hong_commit = 1

        def _exec_msg(k):
            dem = [0]

            def h(ten, n):
                if ten == "Message":
                    dem[0] += 1
                    return dem[0] == 1
                return False
            k.hong_execute = h

        for ten, hong in (("commit hong 1 lan", _commit), ("execute Message hong 1 lan", _exec_msg)):
            history.record_exchange = _boc(hong)
            try:
                for q, p, tl in ((Q_DATA, P_DATA, CAU_BIA), (Q_CHAT, P_CHAT, "Có 9 999 nhé.")):
                    code, b, chan, moi, _g = hoi(q, _sid("hong"), p, tra_loi=tl, viet_lai=VIET_LAI_BAN)
                    asst = [m for m in moi if m.role == "assistant"]
                    check("D %s %s: 200 + chat_text da chan" % (ten, q), code == 200
                          and not SAI_RE.search(b.get("chat_text") or "x"))
                    if (chan or {}).get("hanh_dong") in ("viet_lai", "cau_mau", "cau_co_dinh"):
                        check("D %s %s: tin assistant (cau goc) da doi sang chat_text (%r)" % (ten, q,
                              [m.content[:50] for m in asst]),
                              asst and all(m.content == b.get("chat_text") for m in asst))
                    check("D %s %s: khong tin nao con so sai" % (ten, q),
                          not any(SAI_RE.search(m.content or "") for m in moi))
            finally:
                history.record_exchange = REAL["record"]
        # DB hong han trong record_exchange (moi execute) -> van 200; cau goc con lai la gioi han da biet (khong ghi
        # duoc gi) — chi kiem khong vo cau tra loi
        history.record_exchange = _boc(lambda k: setattr(k, "hong_execute", lambda ten, n: True))
        try:
            code, b, chan, moi, _g = hoi(Q_DATA, _sid("hong-han"), P_DATA, viet_lai=VIET_LAI_SACH)
            check("D DB hong han: 200 + chat_text da chan", code == 200 and bo_khung(b.get("chat_text")) == VIET_LAI_SACH)
        finally:
            history.record_exchange = REAL["record"]
        # chan_so loi giua chung (sau khi da thay so la) -> cau co dinh, va cau co dinh duoc luu
        goc = chan_so.cau_mau

        def _no(*a, **k):
            raise ValueError("b65-2c: cau mau hong")
        chan_so.cau_mau = _no
        try:
            code, b, chan, moi, _g = hoi(Q_DATA, _sid("chan-no"), P_DATA, viet_lai=VIET_LAI_BAN)
        finally:
            chan_so.cau_mau = goc
        cd = chan_so._CO_DINH_BANG["vi"]
        check("D chan_so loi: cau_co_dinh (%r)" % chan, (chan or {}).get("hanh_dong") == "cau_co_dinh"
              and bo_khung(b.get("chat_text")) == cd)
        _kiem_luot("D chan_so loi", code, b, moi, Q_DATA)
    finally:
        _dat_co(None)


def phan_d_grep():
    goc = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
    src = open(os.path.join(goc, "app.py"), encoding="utf-8").read()
    m = re.search(r"^async def analyze\(.*?(?=^@app\.)", src, re.S | re.M)
    than = m.group(0) if m else ""
    i_chan, i_rec = than.find("chan_so.xu_ly("), than.find("await record_exchange(")
    check("D grep: analyze() goi chan_so.xu_ly TRUOC record_exchange, record_exchange nhan kiem_so=_kiem",
          0 <= i_chan < i_rec and "kiem_so=_kiem" in than and "chan=_chan" in than)
    check("D grep: khong co endpoint stream (chi /analyze tra mot lan)",
          "StreamingResponse" not in src and "EventSourceResponse" not in src)


# ============================================================================ E. dot bien
def _dot_bien(ten, sua, tra_lai, chay):
    global fails, total
    f0, t0 = fails, total
    IM[0] = True
    sua()
    try:
        chay()
    finally:
        tra_lai()
        IM[0] = False
    do = fails - f0
    fails, total = f0, t0
    check("E dot bien '%s' -> test do (%d ca sai)" % (ten, do), do > 0)


def phan_e():
    goc_cds = history._chan_da_sua
    goc_tc = history._thay_cau_da_chan
    goc_at = history._assistant_text

    def _sua_cds():
        history._chan_da_sua = lambda k: False

    def _tra_cds():
        history._chan_da_sua = goc_cds

    _dot_bien("bo doi moi tin assistant", _sua_cds, _tra_cds, phan_d_hai_assistant_analyze)
    _dot_bien("bo doi moi tin assistant (goi thang)", _sua_cds, _tra_cds, phan_d_hai_assistant_thang)

    async def _khong(*a, **k):
        return None

    def _sua_tc():
        history._thay_cau_da_chan = _khong

    def _tra_tc():
        history._thay_cau_da_chan = goc_tc
    _dot_bien("bo lan thu lai khi record_exchange hong", _sua_tc, _tra_tc, phan_d_hong)

    def _sua_at():
        history._assistant_text = lambda p: ""

    def _tra_at():
        history._assistant_text = goc_at
    _dot_bien("record_exchange khong ghi de cau goc", _sua_at, _tra_at, phan_b)

    def _sua_old():
        history.record_exchange = RECORD_9ACD455

    def _tra_old():
        history.record_exchange = REAL["record"]
    _dot_bien("ban record_exchange 9acd455", _sua_old, _tra_old, phan_d_hai_assistant_analyze)


logging.disable(logging.NOTSET)
_h = BatLog()
logging.getLogger().addHandler(_h)
logging.getLogger().setLevel(logging.INFO)
install()
try:
    CLIENT[0] = TestClient(appmod.app, raise_server_exceptions=False)
    phan_a()
    phan_b()
    phan_c()
    phan_d_co_tat()
    phan_d_hai_assistant_analyze()
    phan_d_hai_assistant_thang()
    phan_d_hong()
    phan_d_grep()
    phan_e()
finally:
    restore()
    logging.getLogger().removeHandler(_h)

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
