# -*- coding: utf-8 -*-
"""1B.4 (one brain): ONE save point of the session state, a turn record for every branch, the period kind kept.

Zero Groq / MES / DB / Redis. Cases:
  S1 scan: app.py writes table state nowhere but through turn_record.save (no extract_and_save_context call,
     no update_context with table keys)
  S2 scan: turn_record.save is called exactly once, in _analyze_chinh_body (the body the thin
     _analyze_chinh wrapper delegates to exactly once), after turn_record.begin()
  S3 scan: no return of _analyze_impl between the selector call and note_plan (every branch after the
     selector has the plan noted, so a data branch without a turn record is impossible)
  B1 a branch without the planner (trace / scan count / intraday / serial count) gets a record and a saved state
  B2 ask-back turn -> question_type ask_back with the missing slot
  B3 planner turn: entity / factory / dates / group_by from the execution plan, rows from planner_result
  B4 the record holds no data value from the answer text
  B5 frame_from_history: the frame of the last DATA turn; chat turns are skipped
  B6 a declaration error swallowed in the turn saves nothing
  B7 extra context updates (multi-metric frame) are written by the same save
  I1 selector: follow-up with no period keeps the trong_ngay frame of the table on screen (kind kept, inherited)
  I2 selector: calendar kind (ky_lich) is not inherited as a frame (dates as before)
  M  mutations: a second save in app.py / a return before note_plan -> S1 / S3 go red
Run: python tests/test_1b4_turn_record.py (from Backend, venv python). Last line "DAT - 0 loi / N ca"."""
import ast
import asyncio
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-1b4", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "GROQ_API_KEYS": "gsk_fake_1b4",
})
os.environ.pop("ONE_BRAIN", None)

from app.planner import turn_record as tr  # noqa: E402

LOI = []
CA = [0]
APP = os.path.join(BACKEND, "app", "app.py")
TABLE_KEYS = ("last_time_from", "last_time_to", "last_entity", "last_frame", "last_group_by", "line_codes")


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def _func(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    return None


def _calls(node, attr):
    return [n for n in ast.walk(node) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == attr]


def scan(src):
    """-> dict of scan findings for S1-S3 (also used by the mutation block)."""
    tree = ast.parse(src)
    out = {}
    out["extract_calls"] = len(_calls(tree, "extract_and_save_context"))
    bad_updates = []
    for c in _calls(tree, "update_context"):
        seg = ast.get_source_segment(src, c) or ""
        if any('"%s"' % k in seg for k in TABLE_KEYS):
            bad_updates.append(c.lineno)
        for a in c.args[1:]:
            if isinstance(a, ast.Name):
                # a dict built elsewhere: look at its assignments for table keys
                for n in ast.walk(tree):
                    if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == a.id for t in n.targets):
                        if any('"%s"' % k in (ast.get_source_segment(src, n) or "") for k in TABLE_KEYS):
                            bad_updates.append(c.lineno)
    out["bad_updates"] = bad_updates
    wrapper = _func(tree, "_analyze_chinh")
    out["wrapper_calls_body"] = len([n for n in ast.walk(wrapper) if isinstance(n, ast.Call)
                                      and isinstance(n.func, ast.Name) and n.func.id == "_analyze_chinh_body"]) if wrapper else 0
    chinh = _func(tree, "_analyze_chinh_body")
    saves = [c for c in _calls(tree, "save") if isinstance(c.func.value, ast.Name) and c.func.value.id == "_turn_record"]
    out["saves"] = [c.lineno for c in saves]
    out["saves_in_chinh"] = bool(chinh) and all(chinh.lineno <= ln <= chinh.end_lineno for ln in out["saves"])
    # E932: only turn_record.begin() counts (the guard's meaning is the turn-record holder opening
    # before the impl); other .begin() calls in the body (data_notes, kiem_so) must not satisfy it.
    begins = [c.lineno for c in _calls(chinh, "begin") if isinstance(c.func.value, ast.Name)
              and c.func.value.id == "_turn_record"] if chinh else []
    impl_calls = [n.lineno for n in ast.walk(chinh) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                  and n.func.id == "_analyze_impl"] if chinh else []
    out["begin_before_impl"] = bool(begins and impl_calls and min(begins) < min(impl_calls))
    impl = _func(tree, "_analyze_impl")
    # 1B.5: the one selector call lives in the nested _selector_turn (shared by the threshold step and the main
    # step); the plan is noted right after it there, and again (same plan) on the main step
    once = next((n for n in ast.walk(impl) if isinstance(n, ast.AsyncFunctionDef) and n.name == "_selector_turn"), None)
    sel_in = [c.lineno for c in _calls(once, "select")] if once else []
    note_in = [c.lineno for c in _calls(once, "note_plan")] if once else []
    rets_in = [n.lineno for n in ast.walk(once) if isinstance(n, ast.Return)] if once else []
    out["once_ok"] = bool(len(sel_in) == 1 and len(note_in) == 1 and sel_in[0] < note_in[0]
                          and not [r for r in rets_in if sel_in[0] < r < note_in[0]])
    turn_calls = [n.lineno for n in ast.walk(impl) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                  and n.func.id == "_selector_turn"]
    sel = [max(turn_calls)] if turn_calls else []  # the main step (the last call)
    notes = [c.lineno for c in _calls(impl, "note_plan") if c.lineno not in note_in]
    nested = set()
    for n in ast.walk(impl):
        if n is not impl and isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            nested.update(id(x) for x in ast.walk(n))
    rets = [n.lineno for n in ast.walk(impl) if isinstance(n, ast.Return) and id(n) not in nested]
    out["sel"], out["notes"] = sel, notes
    out["returns_between"] = [r for r in rets if sel and notes and min(sel) < r < min(notes)]
    return out


SRC = open(APP, encoding="utf-8").read()
F = scan(SRC)
check("S1_no_extract_in_app", F["extract_calls"] == 0, str(F["extract_calls"]))
check("S1_no_table_update_in_app", F["bad_updates"] == [], str(F["bad_updates"]))
check("S2_one_save", len(F["saves"]) == 1, str(F["saves"]))
check("S2_save_in_chinh", F["saves_in_chinh"])
check("S2_wrapper_calls_body_once", F["wrapper_calls_body"] == 1, str(F["wrapper_calls_body"]))
check("S2_begin_before_impl", F["begin_before_impl"])
check("S3_selector_found", len(F["sel"]) >= 1 and len(F["notes"]) == 1, "%s %s" % (F["sel"], F["notes"]))
check("S3_noted_after_the_one_call", F["once_ok"])
check("S3_no_return_before_note", F["returns_between"] == [], str(F["returns_between"]))
check("S3_history_stores_record", 'stored["turn_record"] = turn_record' in open(os.path.join(BACKEND, "app", "history.py"), encoding="utf-8").read())

# fake context manager for save()
SAVED = []


class _FakeCM:
    async def extract_and_save_context(self, sid, sem, exe):
        SAVED.append(("extract", sid, exe))

    async def update_context(self, sid, upd):
        SAVED.append(("update", sid, upd))
        return True


class _FakeCache:
    async def set_chu_phien(self, sid, uid, ttl=None):
        SAVED.append(("owner", sid, uid))


import app.planner.context_manager as _cmmod  # noqa: E402
import app.cache.redis_cache as _rcmod  # noqa: E402
_cmmod.context_manager = _FakeCM()
_rcmod.cache = _FakeCache()

# B1
tr.begin()
tr.note_session("s1", "u1")
tr.note_plan({"kind": "data", "tool": "truy_vet", "entity": "trace", "args": {"factory": "FAC01", "from": "2026-11-03", "to": "2026-11-03"}})
tr.note_frame({"kieu": "trong_ngay", "bat_dau": "dau_ca", "ket_thuc": "bay_gio", "nguyen_van": "tu dau ca"})
SAVED.clear()
rec = run(tr.save({"planner_result": {"data": [{"a": 1}, {"a": 2}], "count": 2}, "chat_text": "Co 2 dong"}))
check("B1_record", isinstance(rec, dict) and rec.get("tool") == "truy_vet" and rec.get("question_type") == "data", str(rec))
check("B1_period_kind", (rec or {}).get("period", {}).get("kind") == "trong_ngay" and (rec or {}).get("period", {}).get("frame", {}).get("bat_dau") == "dau_ca", str(rec))
check("B1_saved_state", any(x[0] == "extract" and x[2].get("entity") == "trace" and x[2]["filters"].get("factoryCode") == "FAC01" for x in SAVED), str(SAVED))
check("B1_rows", (rec or {}).get("rows") == 2)

# B2
tr.begin()
tr.note_session("s2", "u1")
tr.note_plan({"kind": "data", "tool": "san_luong", "entity": "production", "args": {"factory": "FAC01"}})
SAVED.clear()
rec = run(tr.save({"needs_period": True, "chat_text": "Ban muon xem ky nao?", "planner_result": {"data": [], "count": 0}}))
check("B2_ask_back", (rec or {}).get("question_type") == "ask_back" and (rec or {}).get("asked_back_missing") == ["period"], str(rec))
check("B2_no_state_written", not any(x[0] == "extract" for x in SAVED), str(SAVED))

# B3
tr.begin()
tr.note_session("s3", "u1")
tr.note_plan({"kind": "data", "tool": "san_luong", "entity": "production", "args": {"factory": "FAC01"}})
tr.note_planner_plan({}, {"entity": "production", "group_by": ["line"], "filters": {"factoryCode": "DJVN1", "from": "2026-11-02", "to": "2026-11-02"}})
SAVED.clear()
rec = run(tr.save({"planner_result": {"data": [{}] * 12, "count": 12}, "chat_text": "San luong 98765"}))
check("B3_from_planner", (rec or {}).get("factory") == "DJVN1" and (rec or {}).get("group_by") == ["line"] and (rec or {}).get("period", {}).get("from") == "2026-11-02", str(rec))
check("B3_rows", (rec or {}).get("rows") == 12)
check("B3_state_from_planner", any(x[0] == "extract" and x[2]["filters"]["factoryCode"] == "DJVN1" for x in SAVED))

# B4
check("B4_no_answer_values", "98765" not in json.dumps(rec))

# B5
turns = [
    {"question": "a", "answer": {"turn_record": {"question_type": "data", "period": {"kind": "trong_ngay", "frame": {"kieu": "trong_ngay", "bat_dau": "dau_ca"}}}}},
    {"question": "b", "answer": {"turn_record": {"question_type": "chat"}}},
]
fr = tr.frame_from_history(turns)
check("B5_last_data_frame", isinstance(fr, dict) and fr.get("kieu") == "trong_ngay", str(fr))
check("B5_none_without_data", tr.frame_from_history([turns[1]]) is None)

# B6
tr.begin()
tr.note_session("s6", "u1")
tr.note_planner_plan({}, {"entity": "production", "filters": {}})
SAVED.clear()
rec = run(tr.save({"planner_result": {"count": 1}}, swallowed_declaration_error=True))
check("B6_declaration_error_saves_nothing", rec is None and SAVED == [], str(SAVED))

# B7
tr.begin()
tr.note_session("s7", "u1")
tr.note_planner_plan({}, {"entity": "production", "filters": {}})
tr.note_context_updates({"last_frame": {"metrics": ["x"]}})
SAVED.clear()
run(tr.save({"planner_result": {"count": 1}}))
check("B7_updates_same_save", [x[0] for x in SAVED] == ["owner", "extract", "update"], str(SAVED))

# I1 / I2: selector inheritance through the real select() with a fake Groq reply
from app.planner import tool_selector as ts  # noqa: E402
from app.ai import groq_keys  # noqa: E402

REPLY = {}


async def fake_chat(payload, timeout=None):
    return {"choices": [{"message": {"content": json.dumps(REPLY)}, "finish_reason": "stop"}]}


groq_keys.chat_async = fake_chat
groq_keys.has_keys = lambda: True


def follow_up(prev_frame):
    REPLY.clear()
    REPLY.update({"kind": "data", "tool": "san_luong", "args": {"factory": "FAC01", "group_by": ["line"]},
                  "khung": {"loai_cau": "data", "thoi_gian": {"kieu": "khong_co"}}})
    hist = [{"question": "san luong tu dau ca", "answer": {"turn_record": {"question_type": "data", "tool": "san_luong",
                                                                         "period": {"kind": prev_frame["kieu"], "frame": prev_frame}}}}]
    h = tr.begin()
    ts._khung_luot.set(None)
    try:
        run(ts.select("theo tung line", {"factory_code": "FAC01", "last_entity": "production",
                                          "last_time_from": "2026-11-03", "last_time_to": "2026-11-03", "history": hist}, "vi"))
    except Exception as e:  # noqa: BLE001
        print("  (select raised %s)" % type(e).__name__)
    return h


h = follow_up({"kieu": "trong_ngay", "bat_dau": "dau_ca", "ket_thuc": "bay_gio", "nguyen_van": "tu dau ca"})
check("I1_kind_kept", (h.get("frame") or {}).get("kieu") == "trong_ngay" and h.get("frame_inherited") is True, str(h.get("frame")))
h = follow_up({"kieu": "ky_lich", "don_vi": "ngay", "vi_tri": "truoc", "nguyen_van": "hom qua"})
check("I2_calendar_not_frame", (h.get("frame") or {}).get("kieu") != "ky_lich", str(h.get("frame")))

# M: mutations
mut1 = SRC.replace("            _tr_nc.note_planner_plan(*ke_hoach)\n",
                   "            _tr_nc.note_planner_plan(*ke_hoach)\n            await context_manager.extract_and_save_context(sid, *ke_hoach)\n", 1)
mut2 = SRC.replace("        _tr_sel.note_plan(tool_plan)\n", "        _tr_sel.note_plan(tool_plan)\n", 1).replace(
    "        # 1B.4: what this turn decided, for the single save at the exit (_analyze_chinh)\n",
    "        if tool_plan is None:\n            return None\n        # 1B.4: what this turn decided, for the single save at the exit (_analyze_chinh)\n", 1)
check("M_mutations_caught", mut1 != SRC and mut2 != SRC and scan(mut1)["extract_calls"] == 1 and scan(mut2)["returns_between"] != [],
      "%s %s" % (scan(mut1)["extract_calls"], scan(mut2)["returns_between"]))

print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "CO LOI — %d loi / %d ca" % (len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
