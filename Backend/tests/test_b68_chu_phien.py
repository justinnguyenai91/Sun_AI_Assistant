# -*- coding: utf-8 -*-
"""B68 — kiem chu phien: session_id do client gui chi dung tiep khi nguoi hoi la chu.

  A. history.phien_hop_le: chu dung / chu khac / phien chua co chu / ca hai None / "" vs None / sid chua co /
     sid rong-None-khong phai chuoi-rat dai / userId hoa-thuong, khoang trang dau-cuoi (so khop CHINH XAC nhu
     owned_conversation) / DB loi (luc mo, luc truy van) -> False / DB tat -> True (giu hanh vi cu).
  B. /analyze THAT qua TestClient, nhanh tat dinh "ngưỡng đang đặt là gì" (doc ngu canh theo sid, 0 LLM):
     B gui sid cua A -> khong lan doc ngu canh / last_result / ghi nao nhan sid cua A, phan hoi khong mang
     nguong cua A, session_id tra ve != sid A, cuoc cua A khong them tin nhan. A gui sid cua minh -> dung sid A.
  C. record_exchange: chu khac / an danh vao phien co chu / co userId vao phien chua co chu -> khong ghi, khong
     chiem phien; dung chu -> ghi.
  E. Redis (vong sua 1, tester T6): sid khong co cuoc (DB tat / cuoc da xoa) -> so chu ghi kem trong Redis; bang /
     ngu canh mo coi khong ghi chu -> phien moi; xoa cuoc -> xoa MOI khoa trong khoa_phien; dot bien bo so chu,
     bo kiem mo coi, khoa_phien thieu khoa -> E do.
  D. Dot bien: phien_hop_le luon True -> B do; bo kiem trong record_exchange -> C do.

0 luot Groq / MES / Postgres / Redis. Chay: python tests/test_b68_chu_phien.py   (tu thu muc Backend).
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
import types
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b68"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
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


async def fake_co(session_id):
    # B111: history kiem "co bang mo coi" bang co_last_result (chi ton tai, khong doc du lieu) - cung nguon fake_last
    return (await fake_last(session_id)) is not None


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


def phan_b():
    Ctx.saved = {"s-A": {"nguong_gia_dinh": {"oee": {"min": 95}}}}
    DB["mo_loi"] = False
    # A dung phien cua minh -> dung ngu canh cua A
    DB["db"] = _Db({"s-A": A})
    code, b = ask({"session_id": "s-A"}, A)
    check("B A hoi phien cua minh: HTTP 200", code == 200, code)
    check("B A hoi phien cua minh: thay nguong cua A", "≥ 95%" in (b.get("chat_text") or ""), b.get("chat_text"))
    check("B A hoi phien cua minh: session_id giu nguyen", b.get("session_id") == "s-A", b.get("session_id"))
    check("B A hoi phien cua minh: ghi vao cuoc cua A",
          any(getattr(o, "conversation_id", None) == 1 for o in DB["db"].added))
    # B (va cac bien the userId) gui sid cua A
    for ten, sid_ctx, uid in (("B session_id", {"session_id": "s-A"}, B),
                              ("B sessionId", {"sessionId": "s-A"}, B),
                              ("B ca hai khoa", {"session_id": "s-A", "sessionId": "s-A"}, B),
                              ("an danh", {"session_id": "s-A"}, None),
                              ("userId rong", {"session_id": "s-A"}, ""),
                              ("userId HOA", {"session_id": "s-A"}, A.upper()),
                              ("userId co khoang trang", {"session_id": "s-A"}, " " + A)):
        DB["db"] = _Db({"s-A": A})
        code, b = ask(sid_ctx, uid)
        txt = b.get("chat_text") or ""
        lo, n_db = _cham_sid_a()
        check("B %s: HTTP 200" % ten, code == 200, code)
        check("B %s: khong doc / ghi gi theo sid A" % ten, not lo and n_db == 1, (lo, n_db))
        check("B %s: khong lo nguong cua A" % ten, "≥ 95%" not in txt, txt)
        sid_moi = b.get("session_id")
        check("B %s: session_id moi, khac sid A" % ten, isinstance(sid_moi, str) and sid_moi != "s-A"
              and len(sid_moi) == 36, sid_moi)
        check("B %s: cuoc cua A khong them tin nhan" % ten,
              not any(getattr(o, "conversation_id", None) == 1 for o in DB["db"].added)
              and DB["db"].convs["s-A"].updated_at is None)
        check("B %s: khong tao cuoc moi mang sid A" % ten,
              not any(getattr(o, "session_id", None) == "s-A" for o in DB["db"].added))
    # log cap phien moi khong ghi sid / user cu
    class _Cap(logging.Handler):
        def __init__(self):
            super().__init__(logging.DEBUG)
            self.lines = []

        def emit(self, record):
            self.lines.append(record.getMessage())

    cap = _Cap()
    appmod.logger.addHandler(cap)
    lv = appmod.logger.level
    appmod.logger.setLevel(logging.INFO)
    try:
        DB["db"] = _Db({"s-A": A})
        ask({"session_id": "s-A"}, B)
    finally:
        appmod.logger.removeHandler(cap)
        appmod.logger.setLevel(lv)
    dong = [x for x in cap.lines if "[Phien]" in x]
    check("B log cap phien moi co 1 dong, khong chua sid / user", len(dong) == 1
          and not any(s in dong[0] for s in ("s-A", A, B)), dong)
    # phien chua co chu: nguoi co userId vao -> phien moi (truoc day chiem duoc)
    DB["db"] = _Db({"s-A": None})
    code, b = ask({"session_id": "s-A"}, B)
    lo, _ = _cham_sid_a()
    check("B phien chua co chu: phien moi, khong doc ngu canh cu", not lo and b.get("session_id") != "s-A"
          and "≥ 95%" not in (b.get("chat_text") or ""), (lo, b.get("session_id")))
    # DB rot giua chung -> phien moi, van tra loi
    DB["db"] = _Db({"s-A": A}, loi=True)
    code, b = ask({"session_id": "s-A"}, A)
    lo, _ = _cham_sid_a()
    check("B DB loi: HTTP 200, phien moi, khong doc ngu canh cu", code == 200 and not lo
          and b.get("session_id") not in (None, "s-A"), (code, lo, b.get("session_id")))
    DB["db"] = _Db({"s-A": A})
    DB["mo_loi"] = True
    code, b = ask({"session_id": "s-A"}, A)
    lo, _ = _cham_sid_a()
    check("B DB khong mo duoc: HTTP 200, phien moi", code == 200 and not lo and b.get("session_id") != "s-A",
          (code, lo, b.get("session_id")))
    DB["mo_loi"] = False
    # sid rac
    for ten, sid in (("so", 12345), ("dict", {"x": "s-A"}), ("list", ["s-A"])):
        DB["db"] = _Db({"s-A": A})
        code, b = ask({"session_id": sid}, A)
        sm = b.get("session_id")
        check("B sid %s: HTTP 200, cap uuid moi" % ten, code == 200 and isinstance(sm, str) and len(sm) == 36,
              (code, sm))
    for ten, sid_ctx in (("rong", {"session_id": ""}), ("None", {"session_id": None}), ("thieu", {})):
        DB["db"] = _Db({"s-A": A})
        code, b = ask(sid_ctx, A)
        sm = b.get("session_id")
        try:
            ok_uuid = isinstance(sm, str) and bool(uuid.UUID(sm))
        except Exception:
            ok_uuid = False
        check("B sid %s: HTTP 200, uuid moi" % ten, code == 200 and ok_uuid, (code, sm))
    DB["db"] = _Db({"x" * 3000: A})
    code, b = ask({"session_id": "x" * 3000}, B)
    check("B sid rat dai cua A, B hoi -> phien moi", code == 200 and b.get("session_id") != "x" * 3000)
    DB["db"] = _Db({})
    code, b = ask({"session_id": "s-tu-dat-cua-b"}, B)
    check("B sid tu dat chua co -> giu nguyen", b.get("session_id") == "s-tu-dat-cua-b", b.get("session_id"))
    # DB tat, Redis khong ghi chu -> giu hanh vi cu (sid giu nguyen); co ghi chu thi so (phan E)
    DB["db"] = None
    code, b = ask({"session_id": "s-A"}, B)
    check("B DB tat, khong ghi chu: giu sid (hanh vi cu)", code == 200 and b.get("session_id") == "s-A",
          (code, b.get("session_id")))
    # DB bat, chua co cuoc, Redis con bang s-A khong ghi chu (cuoc da xoa) -> phien moi
    DB["db"] = _Db({})
    code, b = ask({"session_id": "s-A"}, B)
    check("B chua co cuoc, Redis con bang mo coi: phien moi", code == 200 and b.get("session_id") != "s-A",
          (code, b.get("session_id")))
    check("B 0 Groq / MES", Groq.calls == 0 and MES_URLS == [], (Groq.calls, MES_URLS))


# ------------------------------------------------------------------ E. Redis: chu ghi kem + xoa moi khoa
STORE = {}


async def st_get(key):
    if STORE.get("__loi__"):
        raise RuntimeError("b68: Redis rot")
    return json.loads(json.dumps(STORE[key])) if key in STORE else None


async def st_set(key, value, ttl=0):
    STORE[key] = json.loads(json.dumps(value))


async def st_del(key):
    STORE.pop(key, None)


async def st_co(session_id):
    # B111: co_last_result tren cung STORE (chi ton tai khoa)
    if STORE.get("__loi__"):
        raise RuntimeError("b68: Redis rot")
    return "session:%s:last_result" % session_id in STORE


def phan_e(H):
    from app.cache import redis_cache as rcm
    p = H.phien_hop_le
    BANG = [{"line": "LINE-BI-MAT-A", "oee": 1.0}]
    for che_do, db in (("DB tat", None), ("DB bat, chua co cuoc", "rong")):
        def dat_db():
            DB["db"] = None if db is None else _Db({})
        STORE.clear()
        run(RC.set_chu_phien("s-A", A))
        run(RC.set_last_result("s-A", BANG))
        dat_db()
        check("E %s: chu A ghi kem, A hoi -> True" % che_do, run(p("s-A", A)) is True)
        for ten, uid in (("B", B), ("an danh", None), ("HOA", A.upper()), ("khoang trang", A + " "), ("rong", "")):
            check("E %s: chu A ghi kem, %s hoi -> False" % (che_do, ten), run(p("s-A", uid)) is False)
        STORE.clear()
        run(RC.set_last_result("s-A", BANG))
        if db is None:
            check("E DB tat: bang khong ghi chu -> True (giu hanh vi cu)", run(p("s-A", B)) is True)
        else:
            check("E %s: bang mo coi (khong ghi chu) -> False ca voi A" % che_do, run(p("s-A", A)) is False
                  and run(p("s-A", None)) is False)
            STORE.clear()
            STORE["session:s-A"] = {"factory_code": "FAC01"}
            check("E %s: ngu canh Redis mo coi -> False" % che_do, run(p("s-A", B)) is False)
        STORE.clear()
        run(RC.set_chu_phien("s-A", None))
        run(RC.set_last_result("s-A", BANG))
        check("E %s: chu an danh, an danh hoi -> True; B hoi -> False" % che_do,
              run(p("s-A", None)) is True and run(p("s-A", B)) is False)
        STORE.clear()
        STORE[rcm.khoa_chu_phien("s-A")] = A  # sai dang (khong phai {"u": ...})
        run(RC.set_last_result("s-A", BANG))
        if db is not None:
            check("E %s: chu sai dang + co bang -> False" % che_do, run(p("s-A", A)) is False)
        STORE.clear()
        check("E %s: sid khong co gi -> True" % che_do, run(p("s-moi", B)) is True)
        STORE["__loi__"] = True
        check("E %s: Redis loi -> False" % che_do, run(p("s-moi", B)) is False)
        STORE.clear()
    # cuoc trong DB thang Redis (DB la nguon chu chinh)
    DB["db"] = _Db({"s-A": A})
    run(RC.set_chu_phien("s-A", B))
    check("E co cuoc chu A, Redis ghi B: theo DB", run(p("s-A", A)) is True and run(p("s-A", B)) is False)
    STORE.clear()
    # xoa cuoc -> xoa MOI khoa theo sid (khoa_phien), khong dong khoa cua sid khac
    DB["db"] = _Db({"s-A": A})
    for k in rcm.khoa_phien("s-A"):
        STORE[k] = {"x": 1}
    STORE["session:s-A2:last_result"] = [{"x": 1}]
    STORE["session:s-A2"] = {"x": 1}
    r = client.delete("/history/conversations/s-A", params={"user_id": A},
                      headers={"Authorization": "Bearer " + API_KEY})
    con = sorted(k for k in STORE if k.startswith("session:s-A:") or k == "session:s-A")
    check("E xoa cuoc: 200, het moi khoa Redis cua sid (%s)" % con, r.status_code == 200 and not con, r.status_code)
    check("E xoa cuoc: khoa cua sid khac con nguyen", "session:s-A2:last_result" in STORE and "session:s-A2" in STORE)
    check("E khoa_phien co du bang tam / co cat / ngu canh / chu",
          {"session:s-A", "session:s-A:last_result", "session:s-A:last_result_cat", "session:s-A:chu"}
          <= set(rcm.khoa_phien("s-A")))
    STORE.clear()
    # /analyze: DB tat, A da co bang (chu A) -> A dung tiep, B nhan phien moi
    DB["db"] = None
    run(RC.set_chu_phien("s-A", A))
    run(RC.set_last_result("s-A", BANG))
    code, b = ask({"session_id": "s-A"}, B)
    check("E /analyze DB tat: B gui sid A -> phien moi", code == 200 and b.get("session_id") != "s-A",
          (code, b.get("session_id")))
    code, b = ask({"session_id": "s-A"}, A)
    check("E /analyze DB tat: A dung tiep sid", code == 200 and b.get("session_id") == "s-A", (code, b.get("session_id")))
    STORE.clear()
    # duong ghi: chu phai ghi TRUOC bang (ghi chu loi -> bang mo coi -> phien moi, an toan)
    with open(appmod.__file__, encoding="utf-8") as f:
        src_app = f.read()
    i_chu = src_app.find("set_chu_phien(session_id, user_id")
    i_bang = src_app.find("set_last_result(session_id")
    check("E app ghi chu truoc bang tam", 0 < i_chu < i_bang and src_app.count("set_last_result(") == 1, (i_chu, i_bang))


# ------------------------------------------------------------------ chay
REAL = {"has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async, "ctx": appmod.context_manager,
        "route": llm_router.route_llm, "last": RC.get_last_result, "get": RC.get, "req": mes_gateway.request,
        "phl": history.phien_hop_le, "co": RC.co_last_result}
client = None
logging.getLogger().setLevel(logging.ERROR)
try:
    phan_a(history)
    phan_c(history)

    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    appmod.context_manager = Ctx()
    llm_router.route_llm = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("khong duoc goi LLM"))
    RC.get_last_result = fake_last
    RC.co_last_result = fake_co
    RC.get = fake_get
    mes_gateway.request = fake_req
    client = TestClient(appmod.app, raise_server_exceptions=False)
    phan_b()
    REAL_RC = {"get": RC.get, "set": RC.set, "delete": RC.delete, "last": RC.get_last_result}
    RC.get, RC.set, RC.delete = st_get, st_set, st_del
    RC.get_last_result = REAL["last"]
    RC.co_last_result = st_co
    try:
        phan_e(history)
        # dot bien E: bo so chu / bo kiem bang mo coi trong Redis -> E do; khoa_phien thieu bang tam -> E do
        with open(history.__file__, encoding="utf-8") as f:
            src_h = f.read()
        for ten, tu, bang in (("bo so chu Redis", 'return chu.get("u") == user_id', "return True"),
                              ("bo kiem bang mo coi", "if await _rc.co_last_result(session_id):",
                               "if False:")):
            if src_h.count(tu) != 1:
                check("E tim thay doan dot bien %s" % ten, False)
                continue
            m = types.ModuleType("history_dot_bien")
            exec(compile(src_h.replace(tu, bang), "history_dot_bien", "exec"), m.__dict__)
            _gom = []
            try:
                phan_e(m)
            finally:
                sai, _gom = _gom, None
            check("E dot bien %s -> E do (%s)" % (ten, sai[:3]), bool(sai))
        from app.cache import redis_cache as _rcm
        _kp = _rcm.khoa_phien
        _rcm.khoa_phien = lambda sid: [k for k in _kp(sid) if not k.endswith(":last_result")]
        _gom = []
        try:
            phan_e(history)
        finally:
            sai, _gom = _gom, None
            _rcm.khoa_phien = _kp
        check("E dot bien khoa_phien thieu last_result -> E do (%s)" % sai[:3], bool(sai))
    finally:
        RC.get, RC.set, RC.delete = REAL_RC["get"], REAL_RC["set"], REAL_RC["delete"]
        RC.get_last_result = fake_last
        RC.co_last_result = fake_co
        STORE.clear()

    # D. dot bien 1: phien_hop_le luon True -> B phai do
    async def _luon_true(session_id, user_id):
        return True

    history.phien_hop_le = _luon_true
    _gom = []
    try:
        phan_b()
    finally:
        sai, _gom = _gom, None
        history.phien_hop_le = REAL["phl"]
    check("D dot bien phien_hop_le luon True -> B do (%d ca)" % len(sai),
          any("B B session_id" in s for s in sai) and any("khong lo nguong" in s for s in sai), sai[:6])

    # D. dot bien 2: bo kiem chu trong record_exchange -> C phai do
    with open(history.__file__, encoding="utf-8") as f:
        src = f.read()
    goc = "elif conv.user_id != user_id:"
    check("D tim thay dong kiem trong record_exchange", src.count(goc) == 1)
    for ten, thay in (("bo kiem", "elif False:"),
                      ("chiem lai phien chua co chu", "elif user_id and not conv.user_id:\n                conv.user_id = user_id\n            elif False:")):
        m = types.ModuleType("history_dot_bien")
        exec(compile(src.replace(goc, thay), "history_dot_bien", "exec"), m.__dict__)
        _gom = []
        try:
            phan_c(m)
        finally:
            sai, _gom = _gom, None
        check("D dot bien record_exchange %s -> C do (%s)" % (ten, sai[:3]), bool(sai))
    # D. dot bien 3: phien_hop_le bo qua so chu (chi kiem ton tai) -> A do
    for ten, thay_tu, thay_bang in (("bo so chu", "return conv.user_id == user_id", "return True"),
                                    ("loi DB -> True", "        return False\n    return await _phien_redis_hop_le",
                                     "        return True\n    return await _phien_redis_hop_le"),
                                    ("strip/lower", "return conv.user_id == user_id",
                                     "return (conv.user_id or '').strip().lower() == (user_id or '').strip().lower()")):
        if src.count(thay_tu) != 1:
            check("D tim thay doan dot bien %s" % ten, False)
            continue
        m = types.ModuleType("history_dot_bien")
        exec(compile(src.replace(thay_tu, thay_bang), "history_dot_bien", "exec"), m.__dict__)
        _gom = []
        try:
            phan_a(m)
        finally:
            sai, _gom = _gom, None
        check("D dot bien phien_hop_le %s -> A do (%s)" % (ten, sai[:3]), bool(sai))
finally:
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    appmod.context_manager = REAL["ctx"]
    llm_router.route_llm = REAL["route"]
    RC.get_last_result = REAL["last"]
    RC.co_last_result = REAL["co"]
    RC.get = REAL["get"]
    mes_gateway.request = REAL["req"]
    history.phien_hop_le = REAL["phl"]
    database.get_db_session = REAL_DB
    for k_, v_ in SAVED_ENV.items():
        if v_ is None:
            os.environ.pop(k_, None)
        else:
            os.environ[k_] = v_

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, n_ca))
sys.exit(1 if fails else 0)
