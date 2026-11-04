# -*- coding: utf-8 -*-
"""B68 tester: duong LO/GHI cheo nguoi dung con sot sau diem kiem. 0 Groq / MES / DB that / Redis."""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import io
import json
import logging
import os
import sys
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b68"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-b68", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b68:x@127.0.0.1:1/khong_co",
}
SAVED_ENV = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router  # noqa: E402
from app.cache.redis_cache import cache as RC  # noqa: E402
from app.models import database  # noqa: E402
import _fake_selector as fs  # noqa: E402
import _mig_plan as mp  # noqa: E402

fails = 0
n_ca = 0
_gom = None  # dot bien: gom ten ca sai thay vi in


def check(name, cond, got=None):
    global fails, n_ca
    if _gom is not None:
        if not cond:
            _gom.append(name)
        return
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "| %r" % (got,))


A = "nguoi.a@dongjin.vn"
B = "nguoi.b@dongjin.vn"


# ------------------------------------------------------------------ DB gia
class _Conv:
    def __init__(self, cid, sid, uid):
        self.id, self.session_id, self.user_id, self.updated_at = cid, sid, uid, None


class _Res:
    def __init__(self, items):
        self._items = items

    def scalars(self):
        return self

    def first(self):
        return self._items[0] if self._items else None

    def all(self):
        return list(self._items)


class _Db:
    """Cuoc theo sid + moi doi tuong add(). Loi=True -> execute nem loi (DB rot giua chung)."""

    def __init__(self, convs, loi=False):
        self.convs = {sid: _Conv(i + 1, sid, uid) for i, (sid, uid) in enumerate(convs.items())}
        self.added = []
        self.loi = loi
        self.sids_hoi = []

    async def execute(self, stmt):
        if self.loi:
            raise RuntimeError("b68: DB rot")
        params = stmt.compile().params
        if "session_id_1" in params:
            sid = params["session_id_1"]
            self.sids_hoi.append(sid)
            c = self.convs.get(sid)
            return _Res([c] if c else [])
        return _Res([])  # tin nhan cu cua luot: khong co

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        for o in self.added:
            if type(o).__name__ == "Conversation" and getattr(o, "id", None) is None:
                o.id = 1000 + len(self.added)


DB = {"db": None, "mo_loi": False}


class _DbCtx:
    async def __aenter__(self):
        if DB["mo_loi"]:
            raise RuntimeError("b68: khong mo duoc DB")
        return DB["db"]

    async def __aexit__(self, *a):
        return False


REAL_DB = database.get_db_session
database.get_db_session = lambda: _DbCtx()


def run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------------------ A. phien_hop_le
def phan_a(H):
    DB["db"] = _Db({"s-A": A, "s-B": B, "s-vo-chu": None, "s-chu-rong": "", "s-hoa": A.upper(),
                    "x" * 5000: A})
    DB["mo_loi"] = False
    p = H.phien_hop_le
    check("A chu dung -> True", run(p("s-A", A)) is True)
    check("A chu khac -> False", run(p("s-A", B)) is False)
    check("A sid cua B, nguoi hoi A -> False", run(p("s-B", A)) is False)
    check("A an danh vao phien co chu -> False", run(p("s-A", None)) is False)
    check("A co userId vao phien chua co chu -> False", run(p("s-vo-chu", A)) is False)
    check("A an danh vao phien an danh -> True", run(p("s-vo-chu", None)) is True)
    check("A chu '' vs nguoi hoi None -> False (khong chuan hoa)", run(p("s-chu-rong", None)) is False)
    check("A sid chua co -> True", run(p("s-moi", A)) is True and run(p("s-moi", None)) is True)
    for ten, uid in (("hoa", A.upper()), ("khoang trang cuoi", A + " "), ("khoang trang dau", " " + A),
                     ("NBSP", A + " "), ("ZWSP", A + "​"), ("rong", ""), ("chi khoang trang", "   ")):
        check("A userId %s vao phien cua A -> False" % ten, run(p("s-A", uid)) is False)
    check("A chu luu HOA, hoi thuong -> False", run(p("s-hoa", A)) is False)
    check("A chu luu HOA, hoi HOA -> True", run(p("s-hoa", A.upper())) is True)
    for ten, sid in (("None", None), ("rong", ""), ("so", 12345), ("dict", {"x": 1}), ("list", ["s-A"])):
        check("A sid %s -> False" % ten, run(p(sid, A)) is False)
    check("A sid rat dai cua A -> True dung chu", run(p("x" * 5000, A)) is True)
    check("A sid rat dai cua A -> False nguoi khac", run(p("x" * 5000, B)) is False)
    check("A sid rat dai chua co -> True", run(p("y" * 5000, A)) is True)
    check("A sid chi khoang trang chua co -> True", run(p("   ", A)) is True)
    DB["db"].loi = True
    check("A DB loi luc truy van -> False", run(p("s-A", A)) is False and run(p("s-moi", A)) is False)
    DB["db"].loi = False
    DB["mo_loi"] = True
    check("A DB loi luc mo -> False", run(p("s-A", A)) is False)
    DB["mo_loi"] = False
    DB["db"] = None
    check("A DB tat -> True (giu hanh vi cu)", run(p("s-A", B)) is True)


# ------------------------------------------------------------------ C. record_exchange
def _rec(H, sid, uid):
    from datetime import datetime
    run(H.record_exchange(session_id=sid, user_id=uid, factory_code="FAC01", locale="vi", question="cau hoi",
                          payload={"chat_text": "tra loi", "blocks": []}, started_at=datetime.utcnow(),
                          request_id="r-b68"))


def phan_c(H):
    DB["mo_loi"] = False
    for ten, sid, uid in (("chu khac", "s-A", B), ("an danh vao phien co chu", "s-A", None),
                          ("co userId vao phien chua co chu", "s-vo-chu", B),
                          ("hoa-thuong", "s-A", A.upper()), ("khoang trang", "s-A", A + " ")):
        DB["db"] = _Db({"s-A": A, "s-vo-chu": None})
        _rec(H, sid, uid)
        db = DB["db"]
        check("C %s: khong ghi tin nhan nao" % ten, db.added == [], [type(o).__name__ for o in db.added])
        check("C %s: khong doi chu / updated_at" % ten,
              db.convs["s-A"].user_id == A and db.convs["s-vo-chu"].user_id is None
              and db.convs[sid].updated_at is None)
    DB["db"] = _Db({"s-A": A})
    _rec(H, "s-A", A)
    roles = sorted(getattr(o, "role", "") for o in DB["db"].added)
    check("C dung chu: ghi user + assistant", roles == ["assistant", "user"], roles)
    DB["db"] = _Db({})
    _rec(H, "s-moi", B)
    convs = [o for o in DB["db"].added if type(o).__name__ == "Conversation"]
    check("C phien moi: tao cuoc gan chu nguoi hoi", len(convs) == 1 and convs[0].user_id == B)
    DB["db"] = _Db({"s-A": A}, loi=True)
    try:
        _rec(H, "s-A", A)
        ok = True
    except Exception:
        ok = False
    check("C DB loi: khong nem ra ngoai", ok)


# ------------------------------------------------------------------ B. /analyze
class Ctx:
    """Ngu canh theo sid; ghi lai MOI sid duoc doc / ghi."""
    saved = {}
    sids = []

    async def get_or_create_conversation(self, **kw):
        Ctx.sids.append(kw.get("session_id"))
        return 1

    async def save_message(self, **kw):
        Ctx.sids.append(kw.get("session_id"))
        return None

    async def get_context(self, session_id):
        Ctx.sids.append(session_id)
        return json.loads(json.dumps(Ctx.saved.get(session_id) or {}))

    async def update_context(self, session_id, updates):
        Ctx.sids.append(session_id)
        return True

    async def merge_context_with_request(self, session_id, request):
        Ctx.sids.append(session_id)
        return request

    async def extract_and_save_context(self, *a, **kw):
        if a:
            Ctx.sids.append(a[0])
        Ctx.sids.append(kw.get("session_id"))
        return None


class Groq:
    calls = 0

    @staticmethod
    async def chat_async(payload, timeout):
        # 1B gate F: the selector call is answered by fs.install (below); any other LLM call is a failure
        if fs.is_selector_call(payload):
            print("UNPLANNED selector question: %r" % fs.question_of(payload), file=sys.stderr)
        Groq.calls += 1
        raise RuntimeError("b68: khong duoc goi Groq")


LAST_SIDS = []
MES_URLS = []


async def fake_last(session_id):
    LAST_SIDS.append(session_id)
    return [{"line": "L1", "oee": 50.0}] if session_id == "s-A" else None


async def fake_get(key):
    LAST_SIDS.append(key)
    return None


async def fake_req(method, url, *a, **kw):
    MES_URLS.append(url)
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


CAU = "ngưỡng đang đặt là gì"


def ask(sid_ctx, uid, text=CAU):
    Ctx.sids = []
    del LAST_SIDS[:]
    ctx = {"locale": "vi"}
    ctx.update(sid_ctx)
    if uid is not None:
        ctx["userId"] = uid
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", **(ctx or {})}}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def _cham_sid_a():
    """Moi lan doc / ghi theo sid (ngu canh, Redis, DB that) — co lan nao nhan 's-A' khong."""
    dbs = DB["db"].sids_hoi if isinstance(DB["db"], _Db) else []
    lo = [s for s in Ctx.sids if s == "s-A"] + [k for k in LAST_SIDS if "s-A" in str(k)]
    # phien_hop_le duoc phep hoi DB voi s-A (de biet chu); ngoai lan do khong duoc nua
    return lo, dbs.count("s-A")




# ------------------------------------------------------------------ ca cua tester
SECRET = "LINE-BI-MAT-A"
CHART = "vẽ biểu đồ cột dựa theo dữ liệu trên"
TRUE_LAST = {"s-A": [{"line": SECRET, "oee": 50.0}], "s-orphan": [{"line": SECRET, "oee": 50.0}]}


async def fake_last2(session_id):
    LAST_SIDS.append(session_id)
    return TRUE_LAST.get(session_id)


async def fake_co2(session_id):
    # B111: history kiem "co bang mo coi" bang co_last_result (chi ton tai, khong doc du lieu) - cung nguon TRUE_LAST
    return session_id in TRUE_LAST


def lo(b):
    return SECRET in json.dumps(b, ensure_ascii=False)


def ghi_sids(db):
    return [getattr(o, "session_id", None) for o in db.added if type(o).__name__ == "Conversation"]


def phan_t():
    Ctx.saved = {"s-A": {"nguong_gia_dinh": {"oee": {"min": 95}}}}
    DB["mo_loi"] = False
    # 1. A giu ngu canh qua nhieu luot (khong bi cap sid moi oan)
    DB["db"] = _Db({"s-A": A})
    for i in range(3):
        code, b = ask({"session_id": "s-A"}, A, CHART)
        check("T1 luot %d A: giu s-A + thay du lieu cua minh" % i, b.get("session_id") == "s-A" and lo(b),
              (b.get("session_id"), lo(b)))
    # 2. B gui sid A, hoi bieu do / nguong: khong lo du lieu A
    for ten, sc, uid in (("session_id", {"session_id": "s-A"}, B), ("sessionId", {"sessionId": "s-A"}, B),
                         ("khac nhau: session_id B-moi, sessionId A", {"session_id": "s-B-moi", "sessionId": "s-A"}, B),
                         ("an danh", {"session_id": "s-A"}, None)):
        for cau in (CHART, CAU):
            DB["db"] = _Db({"s-A": A})
            code, b = ask(sc, uid, cau)
            check("T2 %s '%s': khong lo" % (ten, cau[:12]), code == 200 and not lo(b) and "≥ 95%" not in json.dumps(b, ensure_ascii=False),
                  (code, b.get("chat_text")))
            check("T2 %s '%s': khong ghi chen vao s-A" % (ten, cau[:12]), "s-A" not in ghi_sids(DB["db"])
                  and DB["db"].convs["s-A"].updated_at is None)
    # 2b. userId vs user_id lech nhau: userId uu tien -> B
    DB["db"] = _Db({"s-A": A})
    code, b = ask({"session_id": "s-A", "user_id": A}, B, CHART)
    check("T2b userId=B, user_id=A: khong lo", not lo(b), b.get("session_id"))
    # user_id (khoa sau) = A, khong co userId -> A
    DB["db"] = _Db({"s-A": A})
    Ctx.sids = []
    del LAST_SIDS[:]
    r = goi_analyze(client, "/analyze", json={"input": CHART, "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": "s-A", "user_id": A}},
                    headers={"Authorization": "Bearer " + API_KEY})
    check("T2b chi user_id=A: van la chu", r.json().get("session_id") == "s-A" and lo(r.json()))
    # 3. sid o header / query / body goc: khong co tac dung
    DB["db"] = _Db({"s-A": A})
    Ctx.sids = []
    del LAST_SIDS[:]
    r = goi_analyze(client, "/analyze?session_id=s-A&sessionId=s-A",
                    json={"input": CHART, "session_id": "s-A", "sessionId": "s-A", "conversation_id": "s-A",
                          "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "userId": B}},
                    headers={"Authorization": "Bearer " + API_KEY, "X-Session-Id": "s-A", "Session-Id": "s-A"})
    b = r.json()
    check("T3 sid o header/query/body goc: khong lo, khong dung s-A", not lo(b) and b.get("session_id") != "s-A"
          and "s-A" not in Ctx.sids and not [k for k in LAST_SIDS if "s-A" in str(k)], (Ctx.sids, LAST_SIDS))
    # 4. B nhan sid moi, dung tiep sid moi -> co ngu canh cua B (khong cap oan), va A van khong doc duoc
    DB["db"] = _Db({"s-A": A})
    code, b1 = ask({"session_id": "s-A"}, B, CHART)
    s_b = b1.get("session_id")
    DB["db"] = _Db({"s-A": A, s_b: B})
    TRUE_LAST[s_b] = [{"line": "LINE-CUA-B", "oee": 1.0}]
    code, b2 = ask({"session_id": s_b}, B, CHART)
    check("T4 B dung sid moi: giu nguyen", b2.get("session_id") == s_b and "LINE-CUA-B" in json.dumps(b2), b2.get("session_id"))
    code, b3 = ask({"session_id": s_b}, A, CHART)
    check("T4 A gui sid cua B: khong thay du lieu B", "LINE-CUA-B" not in json.dumps(b3) and b3.get("session_id") != s_b)
    # 5. an danh nhieu luot (phien khong chu, nguoi hoi khong userId) van co ngu canh
    DB["db"] = _Db({"s-A": None})
    code, b = ask({"session_id": "s-A"}, None, CHART)
    check("T5 an danh vao phien an danh: giu sid", b.get("session_id") == "s-A" and lo(b), b.get("session_id"))
    # 6. phien chua co conv (vd luot dau chua kip luu) -> khong chan nguoi dung tiep tuc
    DB["db"] = _Db({})
    code, b = ask({"session_id": "s-orphan"}, B, CHART)
    # B68 vong sua 1: sid chua co cuoc nhung Redis con last_result mo coi (khong ghi chu) -> khong ro chu -> phien moi
    check("T6 sid chua co cuoc + Redis mo coi last_result: khong lo, phien moi", code == 200 and not lo(b)
          and b.get("session_id") != "s-orphan", (code, b.get("session_id")))
    # 7. log khong lo sid / user o nhanh cap sid moi, ke ca khi DB loi
    class Cap(logging.Handler):
        def __init__(self):
            super().__init__(logging.DEBUG)
            self.l = []

        def emit(self, r):
            self.l.append(r.getMessage())
    cap = Cap()
    for lg in (appmod.logger, history.logger):
        lg.addHandler(cap)
    lv = appmod.logger.level
    appmod.logger.setLevel(logging.INFO)
    history.logger.setLevel(logging.INFO)
    try:
        DB["db"] = _Db({"s-A": A}, loi=True)
        ask({"session_id": "s-A"}, B, CHART)
        DB["db"] = _Db({"s-A": A})
        ask({"session_id": "s-A"}, B, CHART)
        _rec(history, "s-A", B)
    finally:
        for lg in (appmod.logger, history.logger):
            lg.removeHandler(cap)
        appmod.logger.setLevel(lv)
    bad = [x for x in cap.l if any(s in x for s in (A, B, "nguoi.", "s-A"))]
    check("T7 log (app + history) khong chua sid / user", not bad, bad[:3])
    # 8. rac: userId khong phai chuoi / session_id kieu la
    for ten, sc, uid in (("userId so", {"session_id": "s-A", "userId": 123}, None),
                         ("userId list", {"session_id": "s-A", "userId": [A]}, None),
                         ("userId dict", {"session_id": "s-A", "userId": {"a": A}}, None),
                         ("session_id True", {"session_id": True}, A), ("session_id float", {"session_id": 1.5}, A),
                         ("session_id NUL", {"session_id": "s-A\x00"}, A)):
        DB["db"] = _Db({"s-A": A})
        code, b = ask(sc, uid, CHART)
        check("T8 %s: HTTP<500, khong lo" % ten, code < 500 and not lo(b), (code, b.get("session_id")))
    # 9. unicode: sid dang NFD / chu hoa / dai
    DB["db"] = _Db({"s-A": A})
    code, b = ask({"session_id": "S-A"}, B, CHART)
    check("T9 sid 'S-A' (khac hoa thuong) B: khong lo", not lo(b))
    # 10. wrapper: ghi lich su dung sid moi + user B, khong bao gio s-A
    DB["db"] = _Db({"s-A": A})
    ask({"session_id": "s-A"}, B, CHART)
    check("T10 khong co Conversation / Message nao gan s-A", "s-A" not in ghi_sids(DB["db"]))
    # 11. dich vu khac nhan sid: /export va /history voi sid A cua B -> 404 (khong doi)
    DB["db"] = _Db({"s-A": A})
    r = client.get("/export/last-result.csv", params={"session_id": "s-A", "user_id": B},
                   headers={"Authorization": "Bearer " + API_KEY})
    check("T11 export CSV chu khac -> 4xx", 400 <= r.status_code < 500 and SECRET not in r.text, r.status_code)


REAL2 = {"has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async, "ctx": appmod.context_manager,
         "route": llm_router.route_llm, "last": RC.get_last_result, "get": RC.get, "req": mes_gateway.request,
         "co": RC.co_last_result}
try:
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    # the plan a correct LLM returns: "draw a bar chart from the data above" = about_result with a bar chart;
    # "what threshold is set" = the threshold recount verdict (lenh_nguong / ke_lai), no data tool
    fs.install(lambda q: {CHART: mp.about(hien_thi={"bieu_do": "bar"}),
                          CAU: mp.chat(loai_cau="lenh_nguong", lenh_nguong={"che_do": "ke_lai", "nguyen_van": "ngưỡng đang đặt"})}.get(q))
    appmod.context_manager = Ctx()
    llm_router.route_llm = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("khong LLM"))
    RC.get_last_result = fake_last2
    RC.co_last_result = fake_co2
    RC.get = fake_get
    mes_gateway.request = fake_req
    client = TestClient(appmod.app, raise_server_exceptions=False)
    phan_t()
    check("0 Groq / MES", Groq.calls == 0 and MES_URLS == [], (Groq.calls, MES_URLS))
finally:
    groq_keys.has_keys = REAL2["has_keys"]
    groq_keys.chat_async = REAL2["chat_async"]
    appmod.context_manager = REAL2["ctx"]
    llm_router.route_llm = REAL2["route"]
    RC.get_last_result = REAL2["last"]
    RC.co_last_result = REAL2["co"]
    RC.get = REAL2["get"]
    mes_gateway.request = REAL2["req"]
    database.get_db_session = REAL_DB
    for k_, v_ in SAVED_ENV.items():
        if v_ is None:
            os.environ.pop(k_, None)
        else:
            os.environ[k_] = v_

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, n_ca))
sys.exit(1 if fails else 0)
