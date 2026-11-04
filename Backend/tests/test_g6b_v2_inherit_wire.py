# -*- coding: utf-8 -*-
"""MUSE-1B-G6b-v2: the previous turn's validated frame reaches a follow-up turn in the real flow.

Round 1 put the inheritance law in hieu_cau.kiem_khung(khung_truoc=...), but
nothing stored the previous frame and nothing passed it, so the law never ran
outside unit tests. This suite drives two turns through select() with a fake
Groq reply, the real ContextManager (fake DB session + fake session cache)
and the real single save point (turn_record.save), and checks:
  A turn 2 follow-up plan params carry _scope (purchase) and _display (name)
  B turn 2 without the follow-up flag inherits nothing
  C a chat turn between two data turns does not clear the stored frame
  D a data turn whose reply has no frame stores an empty frame (no stale keep)
  E the stored last_frame holds only pham_vi {key: {gia_tri}} and hien_thi.ten_ma
    (never nguyen_van)
  F an ask-back turn does not clear the stored frame
  G frame cache: the same follow-up question in two contexts (different
    last_frame) never returns the other context's inherited frame; the same
    context again is a cache hit with its own frame
  H a session context without last_frame (old session) works, no inheritance
Run: python3 tests/test_g6b_v2_inherit_wire.py (from Backend).
Last line "DAT - 0 loi / N ca".
"""
import asyncio
import io
import json
import os
import sys
from contextlib import asynccontextmanager
from datetime import datetime
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-g6bv2", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "GROQ_API_KEYS": "gsk_fake_g6bv2",
    "MES_FACTORY_DEFAULT_PARAMS": "{}",
})
for _k in ("ONE_BRAIN", "HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(_k, None)

import yaml  # noqa: E402

from app.ai import groq_keys  # noqa: E402
from app.cache import redis_cache as rcmod  # noqa: E402
from app.planner import context_manager as cmmod  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import turn_record as tr  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


ONT = yaml.safe_load(open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8"))
SCOPE_DEF = (ONT.get("khung") or {}).get("pham_vi") or {}
PURCHASE = SCOPE_DEF["loai_nhap"]["gia_tri"]["mua"]
PRODUCTION_IN = SCOPE_DEF["loai_nhap"]["gia_tri"]["san_xuat"]

# --- fake Groq ------------------------------------------------------------
REPLY = {}
CALLS = []


async def fake_chat(payload, timeout=None):
    CALLS.append(payload)
    return {"choices": [{"message": {"content": json.dumps(REPLY)}, "finish_reason": "stop"}]}


groq_keys.chat_async = fake_chat
groq_keys.has_keys = lambda: True

# --- fake redis cache (tool/frame cache + session context cache) ----------


class FakeCache:
    def __init__(self):
        self.kv = {}
        self.sessions = {}

    async def get(self, key):
        return self.kv.get(key)

    async def set(self, key, value, ttl=None):
        self.kv[key] = value
        return True

    async def delete(self, key):
        self.kv.pop(key, None)
        return True

    async def set_chu_phien(self, sid, uid, ttl=None):
        return True

    async def get_session_context(self, sid):
        data = self.sessions.get(sid)
        return dict(data) if isinstance(data, dict) else data

    async def set_session_context(self, sid, data):
        self.sessions[sid] = dict(data)
        return True

    async def danh_dau_chua_co_so(self, sid, info):
        return True


FAKE_CACHE = FakeCache()
rcmod.cache = FAKE_CACHE
cmmod.cache = FAKE_CACHE

# --- fake DB session: one in-memory SessionContext row --------------------
ROW = SimpleNamespace(
    factory_code=None, factory_codes=[], last_time_from=None, last_time_to=None,
    last_entity=None, last_metrics=[], last_group_by=[], line_codes=[],
    model_codes=[], process_types=[], nguong_gia_dinh=None, updated_at=datetime.utcnow())


class _Result:
    def scalar_one_or_none(self):
        return ROW


class _Session:
    async def execute(self, stmt):
        return _Result()

    async def commit(self):
        return None


@asynccontextmanager
async def fake_db_session():
    yield _Session()


cmmod.get_db_session = fake_db_session
CM = cmmod.context_manager

# --- turn driver: select() -> note -> turn_record.save() (the single save) --


HIST = {}


def one_turn(sid, text, reply, payload=None, with_planner=True):
    REPLY.clear()
    REPLY.update(reply)

    async def _turn():
        ctx = await CM.get_context(sid) or {}
        ctx["history"] = HIST.setdefault(sid, [])
        plan = await ts.select(text, ctx, "vi")
        sem = ts.to_semantic_plan(plan, text) if isinstance(plan, dict) and plan.get("kind") == "data" else None
        tr.begin()
        tr.note_session(sid, "u1")
        if isinstance(plan, dict):
            tr.note_plan(plan)
        if with_planner and isinstance(plan, dict) and plan.get("kind") == "data":
            args = plan.get("args") or {}
            exe = {"entity": plan.get("entity"), "group_by": args.get("group_by") or [],
                   "filters": {"factoryCode": args.get("factory"), "from": args.get("from"), "to": args.get("to")}}
            tr.note_planner_plan(sem or {}, exe)
        await tr.save(payload or {"planner_result": {"data": [{}], "count": 1}})
        return plan, sem

    plan, sem = run(_turn())
    HIST[sid] = HIST[sid] + [{"question": text, "answer": {"query_type": "report",
                                                           "entity": (plan or {}).get("entity"), "result_rows": 1}}]
    return plan, (sem or {}).get("params") or {}


def saved_frame(sid):
    return (run(CM.get_context(sid)) or {}).get("last_frame")


TURN1_Q = "nhap kho mua hang thang 10 theo nha cung cap, hien ten giup minh"
REPLY1 = {"kind": "data", "tool": "nhap_kho", "args": {"factory": "TMS"},
          "khung": {"loai_cau": "data", "tham_chieu_cau_truoc": False,
                    "pham_vi": {"loai_nhap": {"gia_tri": "mua", "nguyen_van": "mua hang"}},
                    "hien_thi": {"ten_ma": "ten"}}}
REPLY2_FOLLOW = {"kind": "data", "tool": "nhap_kho", "args": {"factory": "DJVN"},
                 "khung": {"loai_cau": "data", "tham_chieu_cau_truoc": True}}
SLIM1 = {"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}, "hien_thi": {"ten_ma": "ten"}}

# A + E: two turns, follow-up inherits; stored frame is slim
plan1, params1 = one_turn("sA", TURN1_Q, REPLY1)
check("A_turn1_scope", params1.get("_scope") == {"loai_nhap": PURCHASE}, str(params1))
check("E_stored_slim", saved_frame("sA") == SLIM1, str(saved_frame("sA")))
check("E_no_verbatim", "nguyen_van" not in json.dumps(saved_frame("sA") or {}), str(saved_frame("sA")))
plan2, params2 = one_turn("sA", "con DJVN?", REPLY2_FOLLOW)
check("A_turn2_scope_inherited", params2.get("_scope") == {"loai_nhap": PURCHASE}, str(params2))
check("A_turn2_display_inherited", params2.get("_display") == {"name_code": "ten"}, str(params2))
check("A_turn2_factory_from_question", str((plan2 or {}).get("args", {}).get("factory") or "").startswith("DJVN"), str(plan2))

# B: no follow-up flag -> nothing inherited
one_turn("sB", "nhap kho mua hang thang 10, hien ten giup minh", REPLY1)
reply_b = {"kind": "data", "tool": "nhap_kho", "args": {"factory": "DJVN"},
           "khung": {"loai_cau": "data", "tham_chieu_cau_truoc": False}}
_, params_b = one_turn("sB", "con DJVN?", reply_b)
check("B_no_followup_no_scope", "_scope" not in params_b, str(params_b))
check("B_no_followup_no_display", "_display" not in params_b, str(params_b))

# C: a chat turn in between does not clear the stored frame
one_turn("sC", "thang 10 nhap kho mua hang, hien ten giup minh", REPLY1)
one_turn("sC", "xin chao", {"kind": "chat"}, with_planner=False)
check("C_chat_keeps_frame", saved_frame("sC") == SLIM1, str(saved_frame("sC")))
_, params_c = one_turn("sC", "con DJVN?", REPLY2_FOLLOW)
check("C_followup_after_chat_inherits", params_c.get("_scope") == {"loai_nhap": PURCHASE}
      and params_c.get("_display") == {"name_code": "ten"}, str(params_c))

# F: an ask-back turn does not clear the stored frame
one_turn("sF", "nhap kho mua hang thang 10 hien ten giup minh", REPLY1)
one_turn("sF", "nhap kho", {"kind": "data", "tool": "nhap_kho", "args": {}, "khung": {"loai_cau": "data"}},
         payload={"needs_period": True, "planner_result": {"data": [], "count": 0}}, with_planner=False)
check("F_askback_keeps_frame", saved_frame("sF") == SLIM1, str(saved_frame("sF")))

# D: a data turn with no frame in the reply clears the stored frame
one_turn("sD", "mua hang nhap kho thang 10, hien ten giup minh", REPLY1)
one_turn("sD", "xuat kho cho khach hang tuan nay",
         {"kind": "data", "tool": "xuat_kho", "args": {"factory": "TMS"}, "khung": {"loai_cau": "data"}})
check("D_no_frame_clears", saved_frame("sD") == {}, str(saved_frame("sD")))
_, params_d = one_turn("sD", "con DJVN?", REPLY2_FOLLOW)
check("D_followup_after_clear_no_scope", "_scope" not in params_d and "_display" not in params_d, str(params_d))

# G: frame cache never crosses contexts
CTX_A = {"factory_code": "TMS", "last_frame": {"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}, "hien_thi": {"ten_ma": "ten"}}}
CTX_B = {"factory_code": "TMS", "last_frame": {"pham_vi": {"loai_nhap": {"gia_tri": "san_xuat"}}, "hien_thi": {"ten_ma": "ma"}}}
REPLY.clear()
REPLY.update(REPLY2_FOLLOW)


async def _sel(q, ctx):
    plan = await ts.select(q, dict(ctx), "vi")
    return plan, ts.khung_luot()


_, kh_a = run(_sel("con DJVN?", CTX_A))
kh_a = kh_a or {}
check("G_ctx_a_inherits_own", ts.frame_scope_params(kh_a, "nhap_kho") ==
      {"_scope": {"loai_nhap": PURCHASE}, "_display": {"name_code": "ten"}}, str(kh_a))
_, kh_b = run(_sel("con DJVN?", CTX_B))
kh_b = kh_b or {}
check("G_ctx_b_inherits_own_not_a", ts.frame_scope_params(kh_b, "nhap_kho") ==
      {"_scope": {"loai_nhap": PRODUCTION_IN}, "_display": {"name_code": "ma"}}, str(kh_b))
_n_calls = len(CALLS)
_, kh_a2 = run(_sel("con DJVN?", CTX_A))
check("G_ctx_a_cache_hit_own_frame", len(CALLS) == _n_calls and (kh_a2 or {}) == kh_a,
      "calls %d -> %d, kh %s" % (_n_calls, len(CALLS), str(kh_a2)))
key_fn = getattr(ts, "_khung_cache_key", None)
check("G_cache_key_includes_last_frame", callable(key_fn) and key_fn("h", CTX_A) != key_fn("h", CTX_B)
      and key_fn("h", CTX_A) == key_fn("h", dict(CTX_A)), str(key_fn))

# H: old session without last_frame -> no error, no inheritance
async def _sel_params(q, ctx):
    plan = await ts.select(q, dict(ctx), "vi")
    sem = ts.to_semantic_plan(plan, q) if isinstance(plan, dict) else {}
    return plan, (sem or {}).get("params") or {}


plan_h, params_h = run(_sel_params("con DJVN?", {"factory_code": "TMS"}))
check("H_no_last_frame_no_inherit", isinstance(plan_h, dict) and "_scope" not in params_h and "_display" not in params_h,
      str(params_h))

print("DAT \u2014 0 loi / %d ca" % CA[0] if not LOI else "CO LOI \u2014 %d loi / %d ca" % (len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
