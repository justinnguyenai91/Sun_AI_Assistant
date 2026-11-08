# -*- coding: utf-8 -*-
"""MUSE-1B-G6b-v2 + v3: the previous turn's validated frame reaches a follow-up turn in the real flow.

v3: the scope/display inheritance lives under its own key, last_scope_frame.
The v2 code stored it under last_frame, which is the multi-metric path's own
key (full frame, with thoi_gian): every ordinary data turn overwrote it with
the slim frame (no thoi_gian), and _get_context_raw exported a last_frame: {}
default that made the multi-metric reader's isinstance check always true, so
its last_time_from/to fallback never ran. I/J/K/L below pin the separation.

Round 1 put the inheritance law in hieu_cau.kiem_khung(khung_truoc=...), but
nothing stored the previous frame and nothing passed it, so the law never ran
outside unit tests. This suite drives two turns through select() with a fake
Groq reply, the real ContextManager (fake DB session + fake session cache)
and the real single save point (turn_record.save), and checks:
  A turn 2 follow-up plan params carry _scope (purchase) and _display (name)
  B turn 2 without the follow-up flag inherits nothing
  C a chat turn between two data turns does not clear the stored frame
  D a data turn whose reply has no frame clears the stored scope; the display
    preference survives (supervisor 06/11: hien_thi is kept for the whole
    conversation — before 06/11 this line pinned a full clear)
  E the stored last_scope_frame holds only pham_vi {key: {gia_tri}} and
    hien_thi.ten_ma (never nguyen_van)
  F an ask-back turn does not clear the stored frame
  G frame cache: the same follow-up question in two contexts (different
    last_scope_frame) never returns the other context's inherited frame; the
    same context again is a cache hit with its own frame
  H a session context without last_scope_frame (old session) works, no
    inheritance
  I after an ordinary data turn the context has NO last_frame key at all
    (the multi-metric key is not created), and last_scope_frame holds the slim
  J the multi-metric prior reader: a session with only last_time_from/to
    still yields the period prior; a saved last_frame wins; a present
    last_scope_frame never shadows the last_time_from/to fallback
  K a multi-metric turn storing last_frame does not overwrite
    last_scope_frame, and a later ordinary data turn rewrites
    last_scope_frame but leaves last_frame untouched
  L the frame prompt carries one general rule: a phrase that is a pham_vi
    catalogue value goes to pham_vi, never to chua_hieu (no scope key typed
    in the rule), and the catalogue line is generated from the ontology
Run: python3 tests/test_g6b_v2_inherit_wire.py (from Backend).
Last line "DAT - 0 loi / N ca".
"""
import asyncio
import copy
import io
import json
import os
import re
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
    return (run(CM.get_context(sid)) or {}).get("last_scope_frame")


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
ctx_a1 = run(CM.get_context("sA")) or {}
check("I_data_turn_creates_no_last_frame", "last_frame" not in ctx_a1, str(sorted(ctx_a1)))
check("I_scope_frame_stored_on_new_key", ctx_a1.get("last_scope_frame") == SLIM1,
      str(ctx_a1.get("last_scope_frame")))
ctx_db = run(CM.get_context("sDB-fresh")) or {}
check("I_db_read_has_no_last_frame_default", "last_frame" not in ctx_db and ctx_db.get("last_scope_frame") == {},
      str(sorted(ctx_db)))
check("E_stored_slim", saved_frame("sA") == SLIM1, str(saved_frame("sA")))
check("E_no_verbatim", "nguyen_van" not in json.dumps(saved_frame("sA") or {}), str(saved_frame("sA")))
plan2, params2 = one_turn("sA", "con DJVN?", REPLY2_FOLLOW)
check("A_turn2_scope_inherited", params2.get("_scope") == {"loai_nhap": PURCHASE}, str(params2))
check("A_turn2_display_inherited", params2.get("_display") == {"name_code": "ten"}, str(params2))
check("A_turn2_factory_from_question", str((plan2 or {}).get("args", {}).get("factory") or "").startswith("DJVN"), str(plan2))

# B (1B-G6b-r, GS E30): no flag, same entity, no own metric/object -> inherited
one_turn("sB", "nhap kho mua hang thang 10, hien ten giup minh", REPLY1)
reply_b = {"kind": "data", "tool": "nhap_kho", "args": {"factory": "DJVN"},
           "khung": {"loai_cau": "data", "tham_chieu_cau_truoc": False}}
_, params_b = one_turn("sB", "con DJVN?", reply_b)
check("B_same_entity_scope_inherited", params_b.get("_scope") == {"loai_nhap": PURCHASE}, str(params_b))
check("B_same_entity_display_inherited", params_b.get("_display") == {"name_code": "ten"}, str(params_b))

# B2: no flag, the question names its own object -> nothing inherited
one_turn("sB2", "nhap kho mua hang thang 10, hien ten giup minh", REPLY1)
reply_b2 = {"kind": "data", "tool": "nhap_kho", "args": {"factory": "DJVN"},
            "khung": {"loai_cau": "data", "tham_chieu_cau_truoc": False,
                      "doi_tuong": [{"nguyen_van": "10101-C01", "loai": "vat_tu"}]}}
_, params_b2 = one_turn("sB2", "10101-C01 DJVN?", reply_b2)
check("B2_own_object_no_scope", "_scope" not in params_b2, str(params_b2))
check("B2_own_object_no_display", "_display" not in params_b2, str(params_b2))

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

# D: a data turn with no frame in the reply clears the stored SCOPE. The display
# preference is NOT cleared (supervisor 06/11 changed the law for hien_thi only:
# it is kept for the whole conversation until the user states another one), so
# the stored frame keeps hien_thi and a follow-up still inherits the display
# but no scope.
one_turn("sD", "mua hang nhap kho thang 10, hien ten giup minh", REPLY1)
one_turn("sD", "xuat kho cho khach hang tuan nay",
         {"kind": "data", "tool": "xuat_kho", "args": {"factory": "TMS"}, "khung": {"loai_cau": "data"}})
check("D_no_frame_clears_scope_keeps_display", saved_frame("sD") == {"hien_thi": {"ten_ma": "ten"}}, str(saved_frame("sD")))
_, params_d = one_turn("sD", "con DJVN?", REPLY2_FOLLOW)
check("D_followup_after_clear_no_scope_display_kept", "_scope" not in params_d and params_d.get("_display") == {"name_code": "ten"}, str(params_d))

# G: frame cache never crosses contexts
CTX_A = {"factory_code": "TMS", "last_scope_frame": {"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}, "hien_thi": {"ten_ma": "ten"}}}
CTX_B = {"factory_code": "TMS", "last_scope_frame": {"pham_vi": {"loai_nhap": {"gia_tri": "san_xuat"}}, "hien_thi": {"ten_ma": "ma"}}}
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
check("G_cache_key_includes_scope_frame", callable(key_fn) and key_fn("h", CTX_A) != key_fn("h", CTX_B)
      and key_fn("h", CTX_A) == key_fn("h", dict(CTX_A)), str(key_fn))

# H: old session without last_scope_frame -> no error, no inheritance
async def _sel_params(q, ctx):
    plan = await ts.select(q, dict(ctx), "vi")
    sem = ts.to_semantic_plan(plan, q) if isinstance(plan, dict) else {}
    return plan, (sem or {}).get("params") or {}


plan_h, params_h = run(_sel_params("con DJVN?", {"factory_code": "TMS"}))
check("H_no_scope_frame_no_inherit", isinstance(plan_h, dict) and "_scope" not in params_h and "_display" not in params_h,
      str(params_h))

# J: the multi-metric prior reader (extracted in app.py, behaviour unchanged)
for _k, _v in ("RATE_LIMIT", "100000"), ("ALLOW_ORIGINS", "http://localhost"), ("PORT", "8000"):
    os.environ.setdefault(_k, _v)
try:
    from app import app as appmod

    prior_fn = getattr(appmod, "multi_metric_prior_frame", None)
except Exception:
    prior_fn = None
check("J_prior_reader_exists", callable(prior_fn))
PERIOD = {"thoi_gian": {"kieu": "ky_lich", "from": "2026-10-01", "to": "2026-10-31"}}
MM_FRAME = {"loai_cau": "data", "chi_so": ["san_luong", "oee"],
            "thoi_gian": {"kieu": "ky_lich", "from": "2026-09-01", "to": "2026-09-30"}}
if callable(prior_fn):
    check("J_prior_from_last_time_only",
          prior_fn({"last_time_from": "2026-10-01", "last_time_to": "2026-10-31"}) == PERIOD,
          str(prior_fn({"last_time_from": "2026-10-01", "last_time_to": "2026-10-31"})))
    check("J_prior_prefers_last_frame",
          prior_fn({"last_frame": MM_FRAME, "last_time_from": "2026-10-01",
                    "last_time_to": "2026-10-31"}) == MM_FRAME)
    check("J_prior_scope_frame_does_not_shadow",
          prior_fn({"last_scope_frame": SLIM1, "last_time_from": "2026-10-01",
                    "last_time_to": "2026-10-31"}) == PERIOD)
    check("J_prior_none_when_nothing_saved", prior_fn({}) is None and prior_fn(None) is None)

# K: a multi-metric turn stores last_frame; the scope key is untouched both ways
one_turn("sK", TURN1_Q, REPLY1)


async def _mm_store():
    tr.begin()
    tr.note_session("sK", "u1")
    tr.note_plan({"kind": "chat"})
    tr.note_context_updates({"last_frame": MM_FRAME})
    await tr.save({"chat_text": "ok"})


run(_mm_store())
ctx_k = run(CM.get_context("sK")) or {}
check("K_mm_turn_stores_last_frame", ctx_k.get("last_frame") == MM_FRAME, str(ctx_k.get("last_frame")))
check("K_mm_write_keeps_scope_frame", ctx_k.get("last_scope_frame") == SLIM1,
      str(ctx_k.get("last_scope_frame")))
one_turn("sK", "xuat kho cho khach hang tuan nay",
         {"kind": "data", "tool": "xuat_kho", "args": {"factory": "TMS"}, "khung": {"loai_cau": "data"}})
ctx_k2 = run(CM.get_context("sK")) or {}
check("K_data_turn_keeps_last_frame", ctx_k2.get("last_frame") == MM_FRAME, str(ctx_k2.get("last_frame")))
# supervisor 06/11 display law, same as case D: a data turn with no frame clears
# the scope but keeps hien_thi, so the rewritten scope frame is not {}.
check("K_data_turn_rewrites_scope_frame", ctx_k2.get("last_scope_frame") == {"hien_thi": {"ten_ma": "ten"}},
      str(ctx_k2.get("last_scope_frame")))

# L: the frame prompt's general pham_vi rule + ontology-generated catalogue
msgs_l = ts._build_messages("nhap kho thang nay", {"factory_code": "TMS"}, "vi", khung=True)
sys_l = "\n".join(m.get("content", "") for m in msgs_l)
rule_lines = [ln for ln in sys_l.split("\n")
              if ln.startswith("- ") and "pham_vi" in ln and "chua_hieu" in ln]
check("L_scope_rule_present", any("DANH MUC" in ln and "->" in ln for ln in rule_lines), str(rule_lines))
check("L_scope_rule_general_no_typed_key",
      bool(rule_lines) and all(all(not re.search(r"(?<![a-z_])" + re.escape(k) + r"(?![a-z_])", ln)
                                   for k in SCOPE_DEF) for ln in rule_lines), str(rule_lines))
cat_expected = ("loai_nhap[" + ",".join(str(c) for c in SCOPE_DEF["loai_nhap"]["cong_cu"]) + "]="
                + "/".join(str(g) for g in SCOPE_DEF["loai_nhap"]["gia_tri"]))
check("L_catalogue_matches_ontology", cat_expected in sys_l, cat_expected)
from app.planner.domain_registry import get_registry as _greg_l  # noqa: E402

reg_l = _greg_l()
orig_doc = reg_l._doc
try:
    patched_doc = copy.deepcopy(orig_doc)
    patched_doc["khung"]["pham_vi"]["loai_thu_moi"] = {"cong_cu": ["nhap_kho"], "gia_tri": {"thu_moi": "TESTCODE"}}
    reg_l._doc = patched_doc
    dm_patched = ts._khung_danh_muc()
finally:
    reg_l._doc = orig_doc
check("L_catalogue_follows_ontology",
      "loai_thu_moi[nhap_kho]=thu_moi" in dm_patched and "loai_thu_moi" not in ts._khung_danh_muc(),
      dm_patched)

print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "CO LOI — %d loi / %d ca" % (len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
