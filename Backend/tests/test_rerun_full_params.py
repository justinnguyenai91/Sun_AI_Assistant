# -*- coding: utf-8 -*-
"""KHOAN-RERUN-THAM-SO-V1 (GS E237) — a turn is titled as a rerun of the previous
question only when its validated plan carries the SAME parameters as the stored
previous turn: tool, kind, factory, period, group_by and every filter / object
(serial, line, lot, ...). Any different parameter makes it a new question: no
rerun note, and the new question itself is stored as the previous question.
Kept: an ask-back supplement that only fills a slot the stored turn never held
(period / factory), an exact retry phrase, and an identical ticket that refers
to the previous question.

Expectations are hand-written from the assignment; questions, serials and lines
are fake. Through /analyze (TestClient, fake selector, fake MES) plus direct
unit checks of the comparison and source mutations of it.

Run: python3 tests/test_rerun_full_params.py (from Backend).
"""
import os as _os_ga, sys as _sys_ga  # noqa: E402
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io, json, logging, os, shutil, subprocess, sys, tempfile, types
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
API_KEY = "khoa-thu-rerun-params"
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
 "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
 "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
 "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
 "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
 "EXTERNAL_API_TOKEN": "tokRerun-DichVu", "DATABASE_ENABLED": "false",
 "DATABASE_URL": "postgresql://rerun:x@127.0.0.1:1/khong_co"}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

# groq_keys.py is absent from this cut package (pre-existing; the same stub as
# test_e138r1_cau_goc.py). Only import-time names; the selector call is faked.
_stub = types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False


async def _nope(*a, **k):
    raise RuntimeError("rerun_params: Groq must not be called")


def _nope_sync(*a, **k):
    raise RuntimeError("rerun_params: Groq must not be called")


_stub.chat_async = _nope
_stub.chat_sync = _nope_sync
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub

from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
import _fake_selector as fs  # noqa: E402
fails = 0
total = 0


def check(name, cond, extra=None):
    global fails, total
    total += 1
    if cond:
        print("OK  ", name)
    else:
        fails += 1
        print("SAI ", name, ("| %s" % (extra,)) if extra is not None else "")


class FakeCache:
    def __init__(self):
        self.store, self.ttl = {}, {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))
        self.ttl[key] = ttl

    async def delete(self, key):
        self.store.pop(key, None)


class Ctx:
    by_sid = {}
    turns = {}

    async def get_or_create_conversation(self, **kw):
        return 1

    async def save_message(self, **kw):
        pass

    async def get_context(self, session_id):
        return dict(Ctx.by_sid.get(session_id, {}))

    async def update_context(self, session_id, updates):
        cur = Ctx.by_sid.setdefault(session_id, {})
        for k, v in (updates or {}).items():
            if v is None:
                cur.pop(k, None)
            else:
                cur[k] = v
        return True

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None

    async def recent_turns(self, session_id, user_id=None, limit=3, exclude_request_id=None):
        return list(Ctx.turns.get(session_id, []))


PLAN = {"fn": None}
SEEN = []
MES_CALLS = [0]
MES_ROWS = [[]]
MES_STATUS = [200]
ROW_T8 = {"planDate": "2026-08-10", "line": {"code": "BA01", "name": "BA01"}, "planQty": 100, "actualQty": 90, "defectQty": 0, "prodStatus": {"code": "DONE"}, "process": {"code": "P"}, "tactTime": 1}
ROW_T9 = dict(ROW_T8, planDate="2026-09-10")


async def fake_chat(payload, timeout=None, *a, **k):
    if fs.is_selector_call(payload):
        q = fs.question_of(payload)
        SEEN.append(q)
        fn = PLAN["fn"]
        plan = fn(q) if callable(fn) else fn
        return {"choices": [{"message": {"content": json.dumps(plan, ensure_ascii=False)}}]}
    raise RuntimeError("rerun_params: no LLM call except tool selection")


async def fake_request(method, url, **kw):
    MES_CALLS[0] += 1
    if "productionOrder" in str(url):
        return mes_gateway.CachedResponse(MES_STATUS[0], json.dumps({"data": MES_ROWS[0], "totalElements": len(MES_ROWS[0])}))
    return mes_gateway.CachedResponse(MES_STATUS[0], json.dumps({"data": []}))


async def fake_intent(query):
    return {"intent": "statistic", "source": "rerun_params"}


async def fake_none(*a, **kw):
    return None


async def fake_analysis(**kw):
    return "fake comment"


def fake_route(messages, *a, **kw):
    return "FAKE ANSWER"


FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
 "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
 "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
 "analysis": synthesis.generate_analysis, "request": mes_gateway.request}


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = fake_chat
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    appmod.context_manager = Ctx()
    history.record_exchange = fake_none
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    mes_gateway.request = fake_request
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete


def restore():
    RC.get, RC.set, RC.delete = REAL["get"], REAL["set"], REAL["delete"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    synthesis.generate_analysis = REAL["analysis"]
    mes_gateway.request = REAL["request"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(text, plan, sid, factory="TMS", locale="vi"):
    PLAN["fn"] = plan
    for k in [k for k in FC.store if k.startswith("toolsel:")]:
        FC.store.pop(k, None)
    ctx = {"locale": locale, "session_id": sid}
    if factory:
        ctx["factoryCode"] = factory
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-rerun-gia", **ctx}}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def record_turn(sid, text):
    Ctx.turns.setdefault(sid, []).append({"question": text, "answer": "fake"})


def _reset(sid, rows=None):
    Ctx.by_sid.pop(sid, None)
    Ctx.turns.pop(sid, None)
    FC.store.clear()
    MES_CALLS[0] = 0
    MES_ROWS[0] = list(rows or [])
    MES_STATUS[0] = 200


def _prev(sid):
    return (Ctx.by_sid.get(sid, {}).get("previous_question") or {})


def _no_note(body):
    return (not body.get("rerun_note") and "rerun_question" not in body
            and "Chạy lại câu trước" not in str(body.get("chat_text") or "")
            and not str(body.get("chat_text") or "").startswith("Câu trước:"))


def _names_previous(body, question):
    if (body.get("intent") or {}).get("intent") == "clarify":
        return (str(body.get("chat_text") or "").startswith("Câu trước: %s —" % question)
                and not body.get("rerun_question") and not body.get("rerun_note"))
    return body.get("rerun_question") == question


def _flag(flag):
    return {"tham_chieu_cau_truoc": True} if flag else {}


def plan_tv(ma, flag=False):
    return fs.data("truy_vet", {}, doi_tuong=[{"loai": "serial", "nguyen_van": ma}], **_flag(flag))


def plan_sl(args, period=None, flag=False, **kw):
    return fs.data("san_luong", args, period=period, chi_so=["actual_production_qty"], **dict(_flag(flag), **kw))


PER_T8 = fs.named("tháng 8/2026", month="tháng 8", year="2026")
PER_T9 = fs.named("tháng 9/2026", month="tháng 9", year="2026")
Q_SL = "sản lượng line BA01 tháng 8/2026"


def plan_q1(flag=False):
    return plan_sl({"group_by": ["line"], "line": "BA01"}, period=PER_T8, flag=flag)


def sc_serial():
    sid = "rp-serial"
    _reset(sid)
    q1, q2 = "truy vet serial SER-A", "trace serial SER-B"
    ask(q1, plan_tv("SER-A"), sid)
    record_turn(sid, q1)
    check("P1 turn 1 stores its question", _prev(sid).get("question") == q1, _prev(sid))
    check("P1 turn 1 stores a parameter snapshot holding SER-A",
          "SER-A" in json.dumps(_prev(sid).get("params") or {}, ensure_ascii=False), _prev(sid))
    code, b = ask(q2, plan_tv("SER-B", flag=True), sid)
    check("P2 different serial: no rerun note", _no_note(b), str(b)[:300])
    check("P2 plan of turn 2 carries SER-B (stored snapshot)",
          "SER-B" in json.dumps(_prev(sid).get("params") or {}, ensure_ascii=False), _prev(sid))
    check("P2 (D) the new question is stored as the previous question",
          _prev(sid).get("question") == q2, _prev(sid))


def sc_line_filter():
    sid = "rp-line"
    _reset(sid, rows=[ROW_T9])
    q1 = "sản lượng theo line tháng 9/2026"
    ask(q1, plan_sl({"group_by": ["line"]}, period=PER_T9), sid)
    record_turn(sid, q1)
    check("L1 turn 1 stores its question", _prev(sid).get("question") == q1, _prev(sid))
    q2 = "sản lượng line BA01 tháng 9/2026"
    code, b = ask(q2, plan_sl({"group_by": ["line"], "line": "BA01"}, period=PER_T9, flag=True), sid)
    check("L2 added line filter, same period: no rerun note", _no_note(b), str(b)[:300])
    check("L2 (D) the new question is stored", _prev(sid).get("question") == q2, _prev(sid))


def sc_group_by():
    sid = "rp-groupby"
    _reset(sid, rows=[ROW_T8])
    ask(Q_SL, plan_q1(), sid)
    record_turn(sid, Q_SL)
    code, b = ask("sản lượng theo model tháng 8/2026",
                  plan_sl({"group_by": ["model"], "line": "BA01"}, period=PER_T8, flag=True), sid)
    check("G1 different group_by: no rerun note", _no_note(b), str(b)[:300])


def sc_factory_change():
    sid = "rp-factory"
    _reset(sid, rows=[ROW_T8])
    ask(Q_SL, plan_sl({"group_by": ["line"], "line": "BA01", "factory": "TMS"},
                      period=PER_T8, nha_may_nguyen_van="TMS"), sid)
    record_turn(sid, Q_SL)
    check("F0 turn 1 stores factory TMS in its snapshot",
          "TMS" in json.dumps(_prev(sid).get("params") or {}, ensure_ascii=False), _prev(sid))
    code, b = ask("ý tôi là nhà máy DJVN",
                  plan_sl({"group_by": ["line"], "line": "BA01", "factory": "DJVN"},
                          period=PER_T8, flag=True, nha_may_nguyen_van="DJVN"), sid)
    check("F1 different factory (not a supplement): no rerun note", _no_note(b), str(b)[:300])


def sc_kind_switch():
    sid = "rp-kind"
    _reset(sid, rows=[ROW_T8])
    ask(Q_SL, plan_q1(), sid)
    record_turn(sid, Q_SL)
    code, b = ask("bạn hỗ trợ những gì", fs.chat(tham_chieu_cau_truoc=True), sid)
    check("K1 switch to chat: no rerun note", _no_note(b), str(b)[:300])
    check("K1 chat does not overwrite the stored question", _prev(sid).get("question") == Q_SL, _prev(sid))
    sid2 = "rp-kind2"
    _reset(sid2, rows=[ROW_T8])
    ask(Q_SL, plan_q1(), sid2)
    record_turn(sid2, Q_SL)
    code, b = ask("hiển thị dạng bảng", fs.about_result(tham_chieu_cau_truoc=True), sid2)
    check("K2 switch to about_result: no rerun note", _no_note(b), str(b)[:300])


def sc_keep_supplement_factory():
    # Real ask-back shape (E138-R1 B3): turn 1 has no factory anywhere (no
    # client factory either), so Sun asks it back; turn 2 only fills it.
    sid = "rp-supp-factory"
    _reset(sid, rows=[ROW_T8])
    code, b1 = ask(Q_SL, plan_q1(), sid, factory="")
    record_turn(sid, Q_SL)
    check("S0 turn 1 without a factory stores none in its snapshot",
          "factory" not in json.dumps(_prev(sid).get("params") or {}, ensure_ascii=False), _prev(sid))
    code, b = ask("của nhà máy DJVN",
                  plan_sl({"group_by": ["line"], "line": "BA01", "factory": "DJVN"},
                          period=PER_T8, flag=True, nha_may_nguyen_van="DJVN"), sid, factory="")
    check("S1 supplement fills the never-stored factory: note names previous question",
          _names_previous(b, Q_SL), str(b)[:300])


def sc_keep_supplement_period():
    sid = "rp-supp-period"
    _reset(sid, rows=[ROW_T8])
    q1 = "sản lượng line BA01"
    ask(q1, plan_sl({"group_by": ["line"], "line": "BA01"}), sid)
    record_turn(sid, q1)
    code, b = ask("tháng 8/2026", plan_q1(flag=True), sid)
    check("S2 supplement fills the never-stored period: note names previous question",
          _names_previous(b, q1), str(b)[:300])


def sc_keep_retry_and_identical():
    sid = "rp-retry"
    _reset(sid, rows=[ROW_T8])
    ask(Q_SL, plan_q1(), sid)
    record_turn(sid, Q_SL)
    code, b = ask("thử lại", plan_q1(flag=True), sid)
    check("R1 exact retry phrase: note names previous question", _names_previous(b, Q_SL), str(b)[:300])
    check("R1 retry never stores the retry phrase", _prev(sid).get("question") == Q_SL, _prev(sid))
    sid2 = "rp-identical"
    _reset(sid2, rows=[ROW_T8])
    ask(Q_SL, plan_q1(), sid2)
    record_turn(sid2, Q_SL)
    code, b = ask("xem lại sản lượng line BA01 tháng 8/2026", plan_q1(flag=True), sid2)
    check("R2 identical ticket referring to previous question: note kept",
          _names_previous(b, Q_SL), str(b)[:300])


# ---------------------------------------------------------------- units
def _plan(tool="truy_vet", kind="data", args=None, frame=None, period=None):
    plan = {"kind": kind, "tool": tool, "args": dict(args or {}), "khung": dict(frame or {})}
    if period:
        plan["khung"]["thoi_gian"] = dict(period)
    return plan


def _ctx_of(plan):
    from app.planner import rerun as rr
    return {"previous_question": rr.record("cau truoc gia", tool=plan.get("tool"),
                                           params=rr.plan_parameters(plan))}


def sc_units():
    from app.planner import rerun as rr
    base = _plan(args={"ma": "SER-A", "ten": "serial_no", "chieu": "serial"},
                 frame={"doi_tuong": [{"loai": "serial", "nguyen_van": "SER-A"}]})
    ctx = _ctx_of(base)
    same = _plan(args={"ma": "SER-A", "ten": "serial_no", "chieu": "serial"},
                 frame={"doi_tuong": [{"loai": "serial", "nguyen_van": "SER-A"}]})
    check("U0 identical plan -> False", rr.plan_changes_parameter(same, ctx) is False)
    diff_serial = _plan(args={"ma": "SER-B", "ten": "serial_no", "chieu": "serial"},
                        frame={"doi_tuong": [{"loai": "serial", "nguyen_van": "SER-B"}]})
    check("U1 different serial (args + object) -> True", rr.plan_changes_parameter(diff_serial, ctx) is True)
    check("U2 different kind chat -> True", rr.plan_changes_parameter(_plan(kind="chat"), ctx) is True)
    check("U3 different kind about_result -> True", rr.plan_changes_parameter(_plan(kind="about_result"), ctx) is True)
    per8 = {"from": "2026-08-01", "to": "2026-08-31"}
    per9 = {"from": "2026-09-01", "to": "2026-09-30"}
    sl = _plan(tool="san_luong", args={"group_by": ["line"], "line": "BA01"}, period=per8)
    sl_ctx = _ctx_of(sl)
    check("U4 different group_by -> True", rr.plan_changes_parameter(
        _plan(tool="san_luong", args={"group_by": ["model"], "line": "BA01"}, period=per8), sl_ctx) is True)
    no_line_ctx = _ctx_of(_plan(tool="san_luong", args={"group_by": ["line"]}, period=per9))
    check("U5 added line filter -> True", rr.plan_changes_parameter(
        _plan(tool="san_luong", args={"group_by": ["line"], "line": "BA01"}, period=per9), no_line_ctx) is True)
    check("U5b removed line filter -> True", rr.plan_changes_parameter(
        _plan(tool="san_luong", args={"group_by": ["line"]}, period=per9),
        _ctx_of(_plan(tool="san_luong", args={"group_by": ["line"], "line": "BA01"}, period=per9))) is True)
    check("U6 added factory (supplement slot) -> False", rr.plan_changes_parameter(
        _plan(tool="san_luong", args={"group_by": ["line"], "line": "BA01", "factory": "DJVN"},
              frame={"nha_may_nguyen_van": "DJVN"}, period=per8), sl_ctx) is False)
    fac_ctx = _ctx_of(_plan(tool="san_luong", args={"group_by": ["line"], "line": "BA01", "factory": "TMS"},
                            frame={"nha_may_nguyen_van": "TMS"}, period=per8))
    check("U7 different factory -> True", rr.plan_changes_parameter(
        _plan(tool="san_luong", args={"group_by": ["line"], "line": "BA01", "factory": "DJVN"},
              frame={"nha_may_nguyen_van": "DJVN"}, period=per8), fac_ctx) is True)
    check("U8 added period (supplement slot) -> False", rr.plan_changes_parameter(
        _plan(tool="san_luong", args={"group_by": ["line"], "line": "BA01"}, period=per8),
        _ctx_of(_plan(tool="san_luong", args={"group_by": ["line"], "line": "BA01"}))) is False)
    check("U9 different period -> True", rr.plan_changes_parameter(
        _plan(tool="san_luong", args={"group_by": ["line"], "line": "BA01"}, period=per9), sl_ctx) is True)
    check("U10 added object in frame (ask-back slot) -> False", rr.plan_changes_parameter(
        _plan(tool="dem_serial", args={}, frame={"doi_tuong": [{"loai": "may", "nguyen_van": "MAY-GIA-1"}]}),
        _ctx_of(_plan(tool="dem_serial", args={}))) is False)
    check("U11 different object in frame -> True", rr.plan_changes_parameter(
        _plan(args={"ma": "SER-A", "ten": "serial_no", "chieu": "serial"},
              frame={"doi_tuong": [{"loai": "serial", "nguyen_van": "SER-B"}]}), ctx) is True)
    legacy = {"last_time_from": "2026-08-01", "last_time_to": "2026-08-31"}
    check("U12 legacy entry without snapshot: different period -> True",
          rr.plan_changes_parameter(_plan(tool="san_luong", args={}, period=per9), legacy) is True)
    check("U13 legacy entry without snapshot: same period -> False",
          rr.plan_changes_parameter(_plan(tool="san_luong", args={}, period=per8), legacy) is False)
    snap = rr.plan_parameters(base)
    check("U14 snapshot is plain JSON data", bool(json.dumps(snap, ensure_ascii=False)))
    check("U15 record without params keeps the old entry shape",
          set(rr.record("x").keys()) == {"question", "recorded_at"})


# ---------------------------------------------------------------- mutations
PROBE = '''
import sys
sys.path.insert(0, ".")
from app.planner import rerun as rr

def plan(tool="truy_vet", kind="data", args=None, frame=None):
    return {"kind": kind, "tool": tool, "args": dict(args or {}), "khung": dict(frame or {})}

base = plan(args={"ma": "SER-A", "group_by": ["line"]}, frame={"doi_tuong": [{"loai": "serial", "nguyen_van": "SER-A"}]})
ctx = {"previous_question": rr.record("q", tool="truy_vet", params=rr.plan_parameters(base))}
bad = 0
if rr.plan_changes_parameter(plan(args={"ma": "SER-B", "group_by": ["line"]}, frame={"doi_tuong": [{"loai": "serial", "nguyen_van": "SER-A"}]}), ctx) is not True:
    bad += 1
if rr.plan_changes_parameter(plan(kind="chat", args={"ma": "SER-A", "group_by": ["line"]}, frame={"doi_tuong": [{"loai": "serial", "nguyen_van": "SER-A"}]}), ctx) is not True:
    bad += 1
if rr.plan_changes_parameter(plan(args={"ma": "SER-A", "group_by": ["model"]}, frame={"doi_tuong": [{"loai": "serial", "nguyen_van": "SER-A"}]}), ctx) is not True:
    bad += 1
print("PROBE bad=%d" % bad)
sys.exit(1 if bad else 0)
'''
MUTATIONS = {
    "drop filter comparison": ("        if _args_differ(new_params, old_params):", "        if False:"),
    "drop kind comparison": ("        if _scalar_differs(new_params, old_params):", "        if False:"),
    "drop group_by comparison": ("        if _group_by_differs(new_params, old_params):", "        if False:"),
    "period only, as before": ("    if isinstance(old_params, dict) and old_params:", "    if False:"),
}
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def sc_mutations():
    src_path = os.path.join(BACKEND, "app", "planner", "rerun.py")
    src = open(src_path, encoding="utf-8").read()
    for name, (old, new) in MUTATIONS.items():
        check("mutation %r: anchor appears exactly once" % name, src.count(old) == 1)
        d = tempfile.mkdtemp(prefix="rerun_params_db_")
        try:
            ban = os.path.join(d, "Backend")
            shutil.copytree(BACKEND, ban, ignore=shutil.ignore_patterns(".env*", "__pycache__", "*.pyc"))
            p = os.path.join(ban, "app", "planner", "rerun.py")
            open(p, "w", encoding="utf-8").write(src.replace(old, new))
            probe = os.path.join(ban, "tests", "_rerun_params_probe.py")
            open(probe, "w", encoding="utf-8").write(PROBE)
            r = subprocess.run([sys.executable, probe], cwd=ban, capture_output=True, text=True, timeout=300)
            check("mutation %r is caught (probe rc=%s)" % (name, r.returncode), r.returncode != 0,
                  (r.stdout or "")[-200:] + (r.stderr or "")[-200:])
        finally:
            shutil.rmtree(d, ignore_errors=True)


install()
try:
    logging.disable(logging.CRITICAL)
    sc_serial()
    sc_line_filter()
    sc_group_by()
    sc_factory_change()
    sc_kind_switch()
    sc_keep_supplement_factory()
    sc_keep_supplement_period()
    sc_keep_retry_and_identical()
    sc_units()
    sc_mutations()
finally:
    logging.disable(logging.NOTSET)
    restore()
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
