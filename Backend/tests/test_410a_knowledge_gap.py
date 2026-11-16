# -*- coding: utf-8 -*-
"""KHOAN-410A — how-to question with no knowledge source yet (4.10a).

A huong_dan turn (new-shape selector reply loai_cau=huong_dan, cleaned
frame kind chat / chu_the=cach_dung) must NOT get an LLM chat answer (the LLM would invent
MES screens / steps, C1). With KNOWLEDGE_GAP_ENABLED=1 it gets one fixed
sentence (vi/en/ko, same meaning) and request_log.answer_kind =
"chua_co_tri_thuc"; with the flag off it answers exactly like the base
(LLM chat). The other 8 turn kinds in (D) must not change with the flag on.
The decision reads only the selector plan / frame, never the question
text: a data plan whose question happens to contain "huong dan" stays data.

Through POST /analyze with a fake selector (tickets scripted per question,
as the real LLM answered them), fake MES gateway, fake chat LLM, and the
meter.finish_request wrapper reading what would land in request_log.
Questions are synthetic, hand-written. Run: python3
tests/test_410a_knowledge_gap.py (from Backend). No Groq / MES / DB.
"""
import os as _os_ga, sys as _sys_ga
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import datetime as _dt
import io, json, os, sys, types, uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
API_KEY = "khoa-thu-410a"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok410a-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b410a:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)
os.environ.pop("KNOWLEDGE_GAP_ENABLED", None)

# groq_keys.py is absent from this cut package (pre-existing: e150 stubs it
# the same way). The stub only supplies import-time names; the selector call
# is answered by _fake_selector, every other LLM call raises / is faked.
CHAT_CALLS = [0]
ASYNC_CALLS = [0]


async def _stub_async(payload, timeout=None, *a, **k):
    ASYNC_CALLS[0] += 1
    raise RuntimeError("410a: no LLM call except tool selection")


def _stub_sync(payload, timeout=None, *a, **k):
    CHAT_CALLS[0] += 1
    raise RuntimeError("410a: no sync LLM call expected")


_stub = types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: True
_stub.chat_async = _stub_async
_stub.chat_sync = _stub_sync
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
from app.planner import context_manager as cm_mod  # noqa: E402
from app.usage import meter  # noqa: E402
from app import ra_soat  # noqa: E402
import _fake_selector as fs  # noqa: E402

try:
    from app.planner import knowledge_gap as kg  # noqa: E402
except ImportError:
    kg = None

fails = 0
total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, detail)

class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))

    async def delete(self, key):
        self.store.pop(key, None)


class Ctx:
    """Fake session memory (B10g / 31b pattern): in-memory store, no DB."""
    by_sid = {}
    luu = {}

    async def get_or_create_conversation(self, **kw):
        return 1

    async def save_message(self, **kw):
        Ctx.luu.setdefault(kw.get("session_id"), []).append(
            {"role": kw.get("role"), "content": kw.get("content")})

    async def recent_turns(self, session_id, user_id=None, limit=3, exclude_request_id=None):
        turns = []
        for m in Ctx.luu.get(session_id, []):
            if m.get("role") == "user":
                turns.append({"question": m.get("content"), "answer": None})
            elif m.get("role") == "assistant" and turns and turns[-1]["answer"] is None:
                turns[-1]["answer"] = {"query_type": None, "entity": None,
                                        "execution_plan": None, "result_rows": None}
        return turns[-int(limit):] if int(limit) > 0 else []

    async def recent_messages(self, session_id, user_id=None, limit=5, exclude_request_id=None, with_number_check=False):
        return []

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

    async def extract_and_save_context(self, session_id, semantic_plan, execution_plan):
        return None


MES_CALLS = [0]
ROUTE_CALLS = [0]
FINISH = []


async def fake_request(method, url, *a, **kw):
    MES_CALLS[0] += 1
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


def fake_route(messages, *a, **kw):
    ROUTE_CALLS[0] += 1
    return "FAKE CHAT ANSWER"


async def fake_intent(query):
    return {"intent": "statistic", "source": "410a"}


async def fake_none(*a, **kw):
    return None


async def fake_analysis(**kw):
    return "fake comment"


def fake_finish(**fields):
    FINISH.append(dict(fields))
    return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "llm_calls": 0}


FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete,
        "ctx": appmod.context_manager, "record": history.record_exchange,
        "route": llm_router.route_llm, "analysis": synthesis.generate_analysis,
        "request": mes_gateway.request, "parse": appmod.intent_parser.parse,
        "finish": meter.finish_request}


def install():
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    _ctx = Ctx()
    appmod.context_manager = _ctx
    cm_mod.context_manager = _ctx
    history.record_exchange = fake_none
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    mes_gateway.request = fake_request
    meter.finish_request = fake_finish
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete


PLANS = {}
fs.install(lambda q: PLANS.get(q))
install()
client = TestClient(appmod.app, raise_server_exceptions=False)


def set_flag(on):
    os.environ["KNOWLEDGE_GAP_ENABLED"] = "1" if on else "0"


def ask(text, locale="vi"):
    for k in [k for k in FC.store if k.startswith("toolsel:")]:
        FC.store.pop(k, None)
    MES_CALLS[0] = 0
    ROUTE_CALLS[0] = 0
    CHAT_CALLS[0] = 0
    ASYNC_CALLS[0] = 0
    del FINISH[:]
    _n_sel = len(fs.CALLS)
    sid = str(uuid.uuid4())
    ctx = {"locale": locale, "session_id": sid, "factoryCode": "TMS"}
    r = goi_analyze(client, "/analyze",
                    json={"input": text, "context": {"mesToken": "token-test-410a-gia", **ctx}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:
        body = {}
    kinds = [f.get("answer_kind") for f in FINISH]
    return {"status": r.status_code, "body": body, "kinds": kinds,
            "mes": MES_CALLS[0], "chat": ROUTE_CALLS[0],
            "sel_calls": len(fs.CALLS) - _n_sel}

FIXED = {
    "vi": "Nội dung này đang được cập nhật, Sun sẽ trả lời bạn sau.",
    "en": "This content is being updated. Sun will answer you later.",
    "ko": "이 내용은 현재 업데이트 중입니다. Sun이 나중에 답변해 드리겠습니다.",
}
GAP_Q = {
    "vi": "Cho tôi biết cách mở màn hình nhập kho trên MES",
    "en": "How do I open the goods receipt screen in MES?",
    "ko": "MES에서 입고 화면을 여는 방법을 알려 주세요",
}
# New-shape selector reply (PR-SCHEMA): top-level loai_cau, khung only chu_the.
# The old shape (khung.loai_cau="huong_dan") is rejected by kiem_khung (_kiem
# requires kind in KIND), so fs.chat() cannot express a how-to turn; the real
# selector sends this shape, and the cleaned frame is kind "chat" / cach_dung.
for _loc, _q in GAP_Q.items():
    PLANS[_q] = {"loai_cau": "huong_dan", "khung": {"chu_the": "cach_dung"}}

for _loc in ("vi", "en", "ko"):
    _q = GAP_Q[_loc]
    set_flag(True)
    _on = ask(_q, _loc)
    _b = _on["body"]
    check("G on %s status" % _loc, _on["status"] == 200)
    check("G on %s fixed sentence" % _loc, _b.get("chat_text") == FIXED[_loc])
    check("G on %s intent source" % _loc,
          (_b.get("intent") or {}).get("source") == "chua_co_tri_thuc")
    check("G on %s decision chat" % _loc, (_b.get("decision") or {}).get("mode") == "chat")
    check("G on %s no rows" % _loc, _b.get("planner_result") == {"data": [], "count": 0})
    check("G on %s log kind" % _loc, _on["kinds"] == ["chua_co_tri_thuc"])
    check("G on %s 0 MES" % _loc, _on["mes"] == 0)
    check("G on %s 0 chat LLM" % _loc, _on["chat"] == 0)
    check("G on %s no screen word" % _loc,
          "màn hình" not in str(_b.get("chat_text")) and "screen" not in str(_b.get("chat_text"))
          and "화면" not in str(_b.get("chat_text")))
    check("G on %s one selector call" % _loc, _on["sel_calls"] == 1)
    set_flag(False)
    _off = ask(_q, _loc)
    _bo = _off["body"]
    check("G off %s base chat text" % _loc, _bo.get("chat_text") == "FAKE CHAT ANSWER")
    check("G off %s base log kind" % _loc, _off["kinds"] == ["chat"])
    check("G off %s base source" % _loc,
          (_bo.get("intent") or {}).get("source") != "chua_co_tri_thuc")
    check("G off %s chat LLM used" % _loc, _off["chat"] == 1)
    check("G off %s 0 MES" % _loc, _off["mes"] == 0)

# (D) 8 turn kinds that must not change with the flag on: same question asked
# with the flag off, then on, must give the same answer, log kind and call
# counts. The data question deliberately contains "huong dan" in its text
# while its plan is data: the decision must read the plan, never the words.
SEPT = fs.named("tháng 9/2026", month="tháng 9", year="2026")
CONTROLS = [
    ("chao_hoi", "Xin chào Sun", "vi", fs.chat(loai_cau="chao_hoi", chu_the="xa_giao")),
    ("khai_niem", "OEE là gì", "vi", fs.chat(loai_cau="khai_niem", chu_the="he_thong")),
    ("ngoai_pham_vi", "Thời tiết hôm nay thế nào", "vi",
     fs.chat(loai_cau="ngoai_pham_vi", chu_the="khong_ro")),
    ("gop_y", "Câu trả lời vừa rồi chưa đúng", "vi", fs.chat(loai_cau="gop_y", chu_the="san_xuat")),
    ("ve_ket_qua", "Bảng vừa rồi nói gì", "vi", fs.about_result(loai_cau="ve_ket_qua")),
    ("khai_bao", "Tôi muốn khai báo ca làm việc", "vi", fs.chat(loai_cau="khai_bao", chu_the="khong_ro")),
    ("du_lieu", "Hướng dẫn xem sản lượng TMS tháng 9/2026", "vi",
     fs.data("san_luong", {"factory": "FAC01"}, period=SEPT)),
    ("lenh_nguong", "Nhắc tôi khi sản lượng TMS tháng 9/2026 thấp", "vi",
     fs.data("san_luong", {"factory": "FAC01"}, period=SEPT, loai_cau="lenh_nguong")),
]


def _sig(r):
    _b = r["body"]
    return (r["status"], _b.get("chat_text"), _b.get("intent"), _b.get("decision"),
            tuple(r["kinds"]), r["mes"], r["chat"])


for _name, _q, _loc, _plan in CONTROLS:
    PLANS[_q] = _plan
    set_flag(False)
    _off = ask(_q, _loc)
    set_flag(True)
    _on = ask(_q, _loc)
    check("C %s unchanged with flag on" % _name, _sig(_on) == _sig(_off),
          "off=%r on=%r" % (_sig(_off), _sig(_on)) if _sig(_on) != _sig(_off) else "")
    check("C %s never gap kind" % _name, "chua_co_tri_thuc" not in _on["kinds"])

# (E) ra_soat: fake request_log rows straight through luat_don / phan_loai /
# the daily markdown — no DB, no LLM.
_TU = _dt.datetime(2026, 11, 12, 0, 0)
_DEN = _dt.datetime(2026, 11, 13, 0, 0)


def _row(rid, kind, minute=60):
    return {"id": rid, "request_id": "r%d" % rid, "created_at": _TU + _dt.timedelta(minutes=minute),
            "session_id": "s1", "user_id": "user410a", "question": "q%d" % rid,
            "tra_loi": "a%d" % rid, "answer_kind": kind, "status_code": 200, "latency_ms": 100}


_rows = [_row(1, "chua_co_tri_thuc"), _row(2, "gop_y", 61), _row(3, "chat", 62)]
check("R luat_don gap", ra_soat.luat_don(_rows[0]) == {"chua_co_tri_thuc"})
check("R luat_don gop_y kept", ra_soat.luat_don(_rows[1]) == {"gop_y"})
check("R priority right after gop_y",
      "chua_co_tri_thuc" in ra_soat.NHOM
      and ra_soat.NHOM.index("chua_co_tri_thuc") == ra_soat.NHOM.index("gop_y") + 1)
check("R label", ra_soat.NHAN.get("chua_co_tri_thuc") == "Chưa có tri thức")
_flagged, _dem, _tong = ra_soat.phan_loai(_rows, _TU, _DEN, _DEN)
check("R phan_loai counts gap", _dem.get("chua_co_tri_thuc") == 1, str(_dem))
check("R phan_loai counts gop_y", _dem.get("gop_y") == 1, str(_dem))
check("R phan_loai total", _tong == 3)
_ordered = ra_soat.xep_uu_tien(_flagged)
check("R gop_y sorts before gap",
      [_o[1][0] for _o in _ordered] == ["gop_y", "chua_co_tri_thuc"],
      str([_o[1] for _o in _ordered]))
_recs = ra_soat.an_danh(_ordered, _rows)
_rep = {"ket_qua": "DAT", "ly_do": None, "ngay": "2026-11-12",
        "tu": "2026-11-12T00:00:00Z", "den": "2026-11-13T00:00:00Z", "tong_cau": _tong,
        "che_do": "khong_llm", "llm": {"so_luot": 0, "toi_da": 0}, "loai_eval": 0,
        "phieu": {"up": 0, "down": 0}, "canh_bao": [], "dem": _dem,
        "so_cau_dinh": len(_recs), "cau": _recs, "pham_vi": None, "de_xuat": None}
_md = ra_soat._md(_rep)
check("R report has group row", "| Chưa có tri thức (`chua_co_tri_thuc`) | 1 |" in _md)
check("R report has group section", "### Chưa có tri thức — 1" in _md)

# (A) knowledge_gap unit checks: flag values, plan/frame signals only.
check("U module exists", kg is not None)
if kg is not None:
    for _v, _want in (("1", True), ("true", True), ("yes", True), ("on", True),
                      ("0", False), ("false", False), ("", False)):
        os.environ["KNOWLEDGE_GAP_ENABLED"] = _v
        check("U flag %r" % _v, kg.enabled() is _want)
    os.environ.pop("KNOWLEDGE_GAP_ENABLED", None)
    check("U flag unset off", kg.enabled() is False)
    _gap_frame = {"loai_cau": "huong_dan", "chu_the": "cach_dung"}
    check("U gap plan+frame", kg.is_knowledge_gap({"kind": "chat"}, _gap_frame) is True)
    check("U gap cleaned frame (kind)",
          kg.is_knowledge_gap({"kind": "chat"}, {"kind": "huong_dan", "chu_the": "cach_dung"}) is True)
    check("U gap new-shape frame (kind chat)",
          kg.is_knowledge_gap({"kind": "chat"}, {"kind": "chat", "chu_the": "cach_dung"}) is True)
    check("U chat kind other chu_the not gap",
          kg.is_knowledge_gap({"kind": "chat"}, {"kind": "chat", "chu_the": "xa_giao"}) is False)
    check("U gap plan carries khung",
          kg.is_knowledge_gap({"kind": "chat", "khung": _gap_frame}) is True)
    check("U data plan not gap", kg.is_knowledge_gap({"kind": "data"}, _gap_frame) is False)
    check("U other loai not gap",
          kg.is_knowledge_gap({"kind": "chat"}, {"loai_cau": "du_lieu", "chu_the": "san_xuat"}) is False)
    check("U other chu_the not gap",
          kg.is_knowledge_gap({"kind": "chat"}, {"loai_cau": "huong_dan", "chu_the": "san_xuat"}) is False)
    check("U no frame not gap", kg.is_knowledge_gap({"kind": "chat"}, None) is False)
    check("U no plan not gap", kg.is_knowledge_gap(None, _gap_frame) is False)
    check("U source lookup empty", kg.find_guide_source({"kind": "chat"}, _gap_frame) is None)
    os.environ["KNOWLEDGE_GAP_ENABLED"] = "0"
    check("U reply none when off",
          kg.gap_reply({"kind": "chat"}, _gap_frame, "vi") is None)
    os.environ["KNOWLEDGE_GAP_ENABLED"] = "1"
    _rep_gap = kg.gap_reply({"kind": "chat"}, _gap_frame, "vi")
    check("U reply fixed vi", _rep_gap is not None and _rep_gap["chat_text"] == FIXED["vi"])
    check("U reply source", _rep_gap is not None and _rep_gap["intent"]["source"] == "chua_co_tri_thuc")
    check("U reply mode chat", _rep_gap is not None and _rep_gap["decision"]["mode"] == "chat")
    check("U reply ko", kg.gap_reply({"kind": "chat"}, _gap_frame, "ko")["chat_text"] == FIXED["ko"])
    check("U reply en", kg.gap_reply({"kind": "chat"}, _gap_frame, "en")["chat_text"] == FIXED["en"])
    check("U reply none for data plan",
          kg.gap_reply({"kind": "data"}, _gap_frame, "vi") is None)
    os.environ.pop("KNOWLEDGE_GAP_ENABLED", None)

print("DAT — 0 loi / %d ca" % total if not fails else "CO LOI — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
