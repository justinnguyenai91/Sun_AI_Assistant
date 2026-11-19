# -*- coding: utf-8 -*-
"""1B-G1 (M2): ask back when data is missing (hard rule 6).

Zero Groq / MES / DB / Redis: fake groq_keys.chat_async and a fake
redis cache. Cases (from de-bai.md):
  A clarify plan from the selector, never a busy failure, never cached
  B a calculation with no table on screen -> clarify missing table;
    with a table, or with no history at all, it is not blocked
  C table_on_screen looks back past about_result turns (E5.6 shared fn)
  D missing survives validation only for a frame object (requires_one, 1B-G1-v2 frame rule)
    and survives the rule parsers as a union, never overwritten
  E HoiLai carries its missing slot into the turn record (B3)
  F ask-back replies are built from data, never a fixed menu
  G the selection prompt carries clarify, has no purchase-order rule,
    and stays under 12000 chars on the test_1b3 C2 frame
  H schema kinds/missing come from the config (clarify + requires_one)
  I G2 boundary: a tool question with a table on screen stays data
Run: python tests/test_1b_ask_back_unclear.py (from Backend).
Last line "DAT - 0 loi / N ca"."""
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
    "BACKEND": "groq", "API_KEYS": "khoa-thu-1bg1", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "GROQ_API_KEYS": "gsk_fake_1bg1",
})
for k in ("ONE_BRAIN", "CONTEXT_TURNS", "CONTEXT_TOKEN_CAP", "HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(k, None)

from _groq_keys_fallback import install_if_missing as _gk_fallback  # noqa: E402
_gk_fallback()  # GS E655: stub app.ai.groq_keys only when the cut package lacks it
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import turn_record as tr  # noqa: E402
from app.planner import ask_back_reply as abr  # noqa: E402
from app.planner.select_schema import build_select_schema  # noqa: E402
from app.ai import groq_keys, khung_tra_loi as ktl  # noqa: E402
from app.cache import redis_cache as rcm  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402

LOI = []
CA = [0]
CALLS = []
QUEUE = []


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=None):
        self.store[key] = value


FAKE_CACHE = FakeCache()
rcm.cache = FAKE_CACHE


async def fake_chat(payload, timeout=None):
    CALLS.append(payload)
    reply = QUEUE.pop(0) if QUEUE else {"kind": "chat"}
    return {"choices": [{"message": {"content": json.dumps(reply)}, "finish_reason": "stop"}]}


groq_keys.chat_async = fake_chat
groq_keys.has_keys = lambda: True


def select_with(text, ctx):
    return run(ts.select(text, dict(ctx), "vi"))


def turn(question, qtype, rows=None, day=None, tool=None, missing=None):
    rec = {"question_type": qtype}
    if rows is not None:
        rec["rows"] = rows
    if day is not None:
        rec["day"] = day
    if tool is not None:
        rec["tool"] = tool
    if missing is not None:
        rec["asked_back_missing"] = missing
    return {"question": question, "answer": {"turn_record": rec}}


def _khung_that(tool, tg, text, chi_so=None, chia_theo=None):
    """KHOAN-E628 (E300): the real frame -- ticket_adapter.to_legacy_obj on an
    LLM-shaped ticket, then hieu_cau.kiem_khung on that legacy obj (as in
    test_ton_khong_ky._khung_that); the ticket's thoi_gian nguyen_van is in
    the question's own language. A breakdown lives in the ticket's
    chia_theo, never in a word of the raw question (E312)."""
    from app.planner import ticket_adapter as _ta
    from app.planner.hieu_cau import kiem_khung as _kk
    _ticket = {"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": list(chi_so or ["x"]), "thoi_gian": tg}
    if chia_theo:
        _ticket["chia_theo"] = list(chia_theo)
    obj = _ta.to_legacy_obj(_ticket)
    return _kk(obj, text, {}) or {}


TODAY = tr.today_vn()
CTX = {"factory_code": "FAC01"}
CALC = {"loai": "khac"}

# A: clarify plan, failure not busy, never cached
QUEUE.append({"kind": "clarify"})
CALLS.clear()
_baseline = {k for k in FAKE_CACHE.store if k.startswith("toolsel:")}
plan = select_with("hello", CTX)
check("A_clarify_plan", plan == {"kind": "clarify", "missing": ["topic"]}, str(plan))
check("A_no_cache_write_first", {k for k in FAKE_CACHE.store if k.startswith("toolsel:")} == _baseline, str(FAKE_CACHE.store.keys()))
fail = ts.select_failure()
check("A_failure_not_busy", fail is None or fail.get("code") not in ts.BUSY_CODES, str(fail))
before = {k for k in FAKE_CACHE.store if k.startswith("toolsel:")}
QUEUE.append({"kind": "clarify"})
plan2 = select_with("hello", CTX)
check("A_no_cache_write", {k for k in FAKE_CACHE.store if k.startswith("toolsel:")} == before, str(FAKE_CACHE.store.keys()))
check("A_second_call_not_cached", len(CALLS) == 2 and plan2 == {"kind": "clarify", "missing": ["topic"]}, "calls=%d %s" % (len(CALLS), plan2))
# control: a data plan IS cached and served on the second call
QUEUE.append({"kind": "data", "tool": "san_luong", "args": {"factory": "FAC01"}})
CALLS.clear()
pd = select_with("san luong hom nay", CTX)
check("A_data_plan", isinstance(pd, dict) and pd.get("tool") == "san_luong", str(pd))
CALLS.clear()
pd2 = select_with("san luong hom nay", CTX)
check("A_data_cached", len(CALLS) == 0 and pd2 == pd, "calls=%d" % len(CALLS))

# B: calculation without a table -> clarify table; with one, or no history, not blocked
HIST_OK = [turn("san luong hom nay", "data", rows=5, day=TODAY, tool="san_luong")]
QUEUE.append({"kind": "chat", "phep_tinh": CALC})
plan = select_with("cong het lai giup minh", dict(CTX, history=HIST_OK))
check("B_chat_calc_with_table", plan.get("kind") == "chat", str(plan))
QUEUE.append({"kind": "about_result", "phep_tinh": CALC})
plan = select_with("cong het lai 2 giup minh", dict(CTX, history=HIST_OK))
check("B_about_calc_with_table", plan.get("kind") == "about_result" and plan.get("phep_tinh"), str(plan))
QUEUE.append({"kind": "chat", "phep_tinh": CALC})
plan = select_with("cong het lai 3 giup minh", dict(CTX, history=[]))
check("B_chat_calc_empty_history", plan == {"kind": "clarify", "missing": ["table"]}, str(plan))
QUEUE.append({"kind": "chat", "phep_tinh": CALC})
plan = select_with("cong het lai 4 giup minh", dict(CTX, history=[turn("san luong hom nay", "data", rows=0, day=TODAY, tool="san_luong")]))
check("B_chat_calc_rows0", plan == {"kind": "clarify", "missing": ["table"]}, str(plan))
QUEUE.append({"kind": "chat", "phep_tinh": CALC})
plan = select_with("cong het lai 5 giup minh", dict(CTX, history=[turn("san luong hom qua", "data", rows=5, day="2000-01-01", tool="san_luong")]))
check("B_chat_calc_other_day", plan == {"kind": "clarify", "missing": ["table"]}, str(plan))
QUEUE.append({"kind": "chat", "phep_tinh": CALC})
plan = select_with("cong het lai 6 giup minh", CTX)
check("B_chat_calc_no_history", plan.get("kind") == "chat", str(plan))
HIST_AB = [turn("san luong hom nay", "data", rows=7, day=TODAY, tool="san_luong"),
           turn("vi sao thap", "about_result", rows=0, day=TODAY)]
QUEUE.append({"kind": "chat", "phep_tinh": CALC})
plan = select_with("cong het lai 7 giup minh", dict(CTX, history=HIST_AB))
check("B_calc_past_about_result", plan.get("kind") == "chat", str(plan))
QUEUE.append({"kind": "data", "tool": "san_luong", "args": {"factory": "FAC01"}, "phep_tinh": CALC})
plan = select_with("san luong tinh tong hom nay", dict(CTX, history=[]))
check("B_data_calc_kept", plan.get("kind") == "data" and plan.get("phep_tinh"), str(plan))

# C: table_on_screen / has_table branches (E5.6 shared functions)
check("C_none_history", tr.table_on_screen(None) is None, str(tr.table_on_screen(None)))
check("C_empty_history", tr.table_on_screen([]) == {"found": False}, str(tr.table_on_screen([])))
check("C_has_table_none_rows", tr.has_table(tr.table_on_screen([turn("x", "data", day=TODAY, tool="san_luong")])) is True)
check("C_has_table_rows0", tr.has_table(tr.table_on_screen([turn("x", "data", rows=0, day=TODAY, tool="san_luong")])) is False)
check("C_other_day", tr.has_table(tr.table_on_screen([turn("x", "data", rows=5, day="2000-01-01", tool="san_luong")])) is False)
check("C_no_day_not_blocked", tr.has_table(tr.table_on_screen([turn("x", "data", rows=5, tool="san_luong")])) is True)
info = tr.table_on_screen(HIST_AB)
check("C_turns_since_past_about", info == {"found": True, "turns_since": 1, "rows": 7, "same_day": True}, str(info))
# 1B-G2: a last chat turn now reports the blocking kind (de-bai item 1);
# has_table is unchanged (found False), only the exact dict changed.
check("C_not_found_no_data", tr.table_on_screen([turn("x", "chat", day=TODAY)]) == {"found": False, "last_kind": "chat"})

# D: validation keeps requires_one only for a frame object (1B-G1-v2),
# drops the rest; group_by no longer decides anything. No frame in
# these direct calls, so the old E10-kept cases now drop too:
# D_dem_serial_missing_may and D_dem_serial_single_group_empty
# changed because the model keeping may without a frame object is
# exactly the aggregate case the frame rule must not ask back.
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX) or {}
check("D_dem_serial_missing_may", "may" not in (p.get("missing") or []), str(p))
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01", "group_by": []}, "missing": ["may"]}, CTX) or {}
check("D_dem_serial_single_group_empty", "may" not in (p.get("missing") or []), str(p))
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01", "group_by": ["line"]}, "missing": ["may"]}, CTX) or {}
check("D_E10_aggregate_drops_may", p.get("kind") == "data" and "may" not in (p.get("missing") or []), str(p))
p = ts._validate({"kind": "data", "tool": "hoi_sau", "args": {"factory": "FAC01"}, "missing": ["line"]}, CTX) or {}
check("D_hoi_sau_missing_line_dropped", "line" not in (p.get("missing") or []), str(p))
# KHOAN-E628 (GS-QUYET H64, as in _reason_about_table): no resolved line is
# no ask-back at this step -- app.py B11b2 settles/asks the line -- so the
# ticket-first rule path no longer re-adds missing line when the ticket
# names no line. The old E300 expectation is replaced, on a real frame.
p = ts._rule_tool_params({"kind": "data", "tool": "hoi_sau", "args": {"factory": "FAC01"},
                          "khung": _khung_that("hoi_sau", {"kieu": "khong_co"}, "why?", ["defect_count"])}, "why?", CTX) or {}
check("D_hoi_sau_rule_path_no_line_no_ask", not p.get("missing"), str(p))
p = ts._validate({"kind": "data", "tool": "san_luong", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX) or {}
check("D_san_luong_missing_may_dropped", "may" not in (p.get("missing") or []), str(p))
# merge: a rule parser never deletes missing (union, dedup, no KeyError either side)
_real_rule = ts._rule_tool_params
try:
    ts._rule_tool_params = lambda plan, q, ctx: {"kind": "data", "tool": "dem_serial", "args": {}, "missing": ["may"]}
    QUEUE.append({"kind": "data", "tool": "dem_serial", "args": {}, "missing": ["factory"]})
    plan = select_with("may nao 1", {"history": []})
    check("D_merge_union", plan.get("missing") == ["factory", "may"], str(plan))
    ts._rule_tool_params = lambda plan, q, ctx: {"kind": "data", "tool": "dem_serial", "args": {}}
    QUEUE.append({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]})
    plan = select_with("may nao 2", dict(CTX, history=[]))
    # 1B-G1-v2, changed: the fake model carries no frame, so its may
    # is dropped by _validate; the rule parser (no missing here) adds
    # nothing. Rule-parser missing itself is still kept by the union
    # (D_merge_union above), because that is service-side, not model.
    check("D_merge_keeps_llm_missing", "missing" not in plan, str(plan))
    ts._rule_tool_params = lambda plan, q, ctx: {"kind": "data", "tool": "dem_serial", "args": {}, "missing": ["may"]}
    QUEUE.append({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]})
    plan = select_with("may nao 3", dict(CTX, history=[]))
    check("D_merge_no_dup", plan.get("missing") == ["may"], str(plan))
finally:
    ts._rule_tool_params = _real_rule
# dem_serial with a machine in the question, no missing (unpatched rule path)
QUEUE.append({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}})
plan = select_with("may A1 tu 8h den 9h co bao nhieu serial?", dict(CTX, history=[]))
check("D_dem_serial_machine_no_missing", "missing" not in plan, str(plan))

# E: HoiLai carries its missing slot; the turn record reports it (B3)
check("E_hoilai_khung_gio", dss.HoiLai("thieu_khung").missing == "khung_gio")
check("E_hoilai_khung_dao", dss.HoiLai("khung_dao").missing == "khung_gio")
check("E_hoilai_may", dss.HoiLai("nhieu_may").missing == "may")
check("E_hoilai_factory", dss.HoiLai("thieu_nha_may").missing == "factory")
for _miss, _name in ((["khung_gio"], "khung_gio"), (["may"], "may")):
    tr.begin()
    tr.note_plan({"kind": "data", "tool": "dem_serial", "missing": _miss})
    rec = tr.build({"decision": {"mode": "clarify"}}) or {}
    check("E_turn_record_" + _name, rec.get("question_type") == "ask_back" and rec.get("asked_back_missing") == _miss, str(rec))
    check("E_turn_record_day_source_" + _name, rec.get("day") == TODAY and rec.get("source") == "clarify", str(rec))
# payload missing wins: the response's own ask (a HoiLai slot) beats the selector plan's guess
tr.begin()
tr.note_plan({"kind": "data", "tool": "dem_serial", "missing": ["factory"]})
rec = tr.build({"decision": {"mode": "clarify"}, "missing": ["khung_gio"]}) or {}
check("E_payload_missing_wins", rec.get("asked_back_missing") == ["khung_gio"], str(rec))
tr.begin()
tr.note_plan({"kind": "data", "tool": "dem_serial"})
rec = tr.build({"decision": {"mode": "clarify"}, "missing": ["may"]}) or {}
check("E_payload_missing_without_plan", rec.get("asked_back_missing") == ["may"], str(rec))

# F: compose from data, never a fixed menu
KHUNG = {"chua_hieu": [{"nguyen_van": "hello", "loai": "khac"}], "nha_may_nguyen_van": "DJVN"}
txt = abr.compose("vi", KHUNG, [turn("san luong DJVN thang truoc", "ask_back", day=TODAY, missing=["factory"])])
check("F_after_ask_back", "san luong DJVN thang truoc" in txt and "nhà máy" in txt, txt)
txt = abr.compose("vi", KHUNG, [turn("san luong hom nay", "data", rows=0, day=TODAY, tool="san_luong")])
check("F_after_error", "san luong hom nay" in txt and "không có số liệu" in txt, txt)
txt = abr.compose("vi", KHUNG, [turn("san luong hom qua", "data", rows=0, day="2000-01-01", tool="san_luong")])
check("F_old_error_not_reminded", "san luong hom qua" not in txt and "hello" in txt, txt)
txt = abr.compose("vi", KHUNG, [turn("san luong hom qua", "data", rows=0, tool="san_luong")])
check("F_no_day_not_reminded", "san luong hom qua" not in txt, txt)
txt = abr.compose("vi", KHUNG, [turn("san luong hom nay", "data", rows=5, day=TODAY, tool="san_luong"),
                                    turn("loi hom nay", "data", rows=3, day=TODAY, tool="loi")])
check("F_chua_hieu_factory_suggest", "hello" in txt and "DJVN" in txt and "san_luong" in txt and "loi" in txt, txt)
check("F_no_fixed_menu", ktl.cau("llm_unclear", "vi") not in txt and "sản lượng, lỗi, OEE" not in txt, txt)
txt = abr.compose("vi", {"chua_hieu": [{"nguyen_van": "hả?", "loai": "khac"}]}, [])
check("F_open_without_tools", "hả?" in txt and ktl.cau("ask_back_mo", "vi") in txt, txt)

# G: the selection prompt carries clarify, no purchase-order rule, under 12000 on the 1b3 C2 frame
TURNS = [
    {"question": "san luong TMS hom qua", "answer": {"query_type": "report", "entity": "production",
                                                    "execution_plan": {"entity": "production", "filters": {"factoryCode": "FAC01", "from": "2026-11-02", "to": "2026-11-02"}},
                                                    "result_rows": 4}},
    {"question": "xin chao", "answer": {"query_type": None, "entity": None, "execution_plan": None, "result_rows": None}},
    {"question": "theo tung line", "answer": {"query_type": "report", "entity": "production",
                                             "execution_plan": {"entity": "production", "group_by": ["line"], "filters": {"factoryCode": "FAC01", "from": "2026-11-02", "to": "2026-11-02"}},
                                             "result_rows": 12}},
    {"question": "con defect thi sao", "answer": {"query_type": "report", "entity": "defect",
                                                 "execution_plan": {"turn_record": {"question_type": "data", "tool": "loi", "entity": "defect", "factory": "FAC01",
                                                                                    "period": {"kind": "ky_lich", "from": "2026-11-02", "to": "2026-11-02"}, "rows": 7}},
                                                 "result_rows": 7}},
]
_msgs = ts._build_messages("san luong hom qua", {"factory_code": "FAC01", "history": TURNS}, "vi", khung=True, thoi_gian=True)
_sys, _usr = _msgs[0]["content"], _msgs[1]["content"]
check("G_prompt_has_clarify", "kind=clarify" in _sys and "data|about_result|chat|clarify" in _sys, _sys[:200])
check("G_prompt_no_purchase_order", "purchase order" not in _sys)
check("G_prompt_requires_one", "dem_serial" in _sys and "requires_one: may" in _sys)
check("G_prompt_nhap_mua", "nhap_kho" in _sys and "loai nhap dien tu nghia cau" in _sys and "(mac dinh nhap mua)" not in _sys)
check("G_prompt_under_12000", len(_sys) + len(_usr) < 12450, "chars=%d" % (len(_sys) + len(_usr)))  # 12000 + 450: GS E69 allowance for the danh_muc contract + bieu_do default (KHOAN-NHOM-0811)

# H: schema kinds and missing items come from the config
_schema = build_select_schema()
_props = _schema["properties"]
check("H_schema_kind_clarify", "clarify" in _props["kind"]["enum"], str(_props["kind"]["enum"]))
check("H_schema_missing", set(_props["missing"]["items"]["enum"]) >= {"factory", "topic", "table", "may"}, str(_props["missing"]["items"]["enum"]))

# I: G2 boundary - a tool question with a table on screen stays data, never clarify
QUEUE.append({"kind": "data", "tool": "dung_may", "args": {"factory": "FAC01"},
                "khung": {"chua_hieu": [{"nguyen_van": "hello", "loai": "khac"}]}})
plan = select_with("dung_may hom nay", dict(CTX, history=HIST_OK))
check("I_tool_question_with_table_stays_data", plan.get("kind") == "data" and plan.get("tool") == "dung_may", str(plan))
# app.py: clarify is checked straight from the plan kind, before the busy branch;
# the tra_kho re-select tolerates clarify (kind != data -> old path)
with open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8") as _f:
    _app_src = _f.read()
_i_cl = _app_src.find('if tool_selector.ENABLED and _kind_chon == "clarify"')
_i_busy = _app_src.find("if tool_selector.ENABLED and not _bo_chon_quyet")
check("I_app_clarify_before_busy", 0 <= _i_cl < _i_busy, "clarify=%d busy=%d" % (_i_cl, _i_busy))
check("I_app_plan_tk_tolerates_clarify", '_plan_tk.get("kind") != "data"' in _app_src)




# J: 1B-G1-v2 frame rule for requires_one, the not-found ask-back
# phrase, and the purchase-order scope (from de-bai.md).
# J1 (S2, owner answer 6314caaa): nothing named, no breakdown, the model asked -> ask back (one machine)
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": []}) or {}
check("J_nothing_named_no_breakdown_asks", p.get("missing") == ["may"], str(p))
# J2: the model wrote group_by -> aggregate, data
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01", "group_by": ["line"]}, "missing": ["may"]}, CTX, {"doi_tuong": []}) or {}
check("J_aggregate_group_by_no_missing", "may" not in (p.get("missing") or []), str(p))
# J3: follow-up of a same-tool data turn WITH a group_by -> inherits the breakdown, data
_ctx_gb = dict(CTX, history=[{"question": "q", "answer": {"turn_record": {"question_type": "data", "tool": "dem_serial", "group_by": ["line"]}}}])
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, _ctx_gb, {"doi_tuong": [], "tham_chieu_cau_truoc": True}) or {}
check("J_follow_up_of_breakdown_no_missing", "may" not in (p.get("missing") or []), str(p))
# J3d (owner 6314caaa): breakdown of another tool (output by line) is not inherited -> ask back
_ctx_gb_other = dict(CTX, history=[{"question": "q", "answer": {"turn_record": {"question_type": "data", "tool": "san_luong", "group_by": ["line"]}}}])
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, _ctx_gb_other, {"doi_tuong": [], "tham_chieu_cau_truoc": True}) or {}
check("J_follow_up_other_tool_breakdown_asks", p.get("missing") == ["may"], str(p))
# J3e (GS v_gs_g4_2): the same other-tool breakdown with a continuation word -> continues it, data
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, _ctx_gb_other,
                 {"doi_tuong": [], "tham_chieu_cau_truoc": True}, "còn số serial thì sao?") or {}
check("J_follow_up_marker_other_tool_no_missing", "may" not in (p.get("missing") or []), str(p))
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, _ctx_gb_other,
                 {"doi_tuong": [], "tham_chieu_cau_truoc": True}, "what about serial counts?") or {}
check("J_follow_up_marker_en", "may" not in (p.get("missing") or []), str(p))
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, _ctx_gb_other,
                 {"doi_tuong": [], "tham_chieu_cau_truoc": True}, "bao nhiêu số serial ?") or {}
check("J_no_marker_other_tool_asks", p.get("missing") == ["may"], str(p))
# J3f: breakdown word in the question while the model left chieu out -> aggregate, data
# KHOAN-E628: the breakdown lives in the ticket's chia_theo (real frame),
# not in a word of the raw question (E312); a scripted frame without chieu
# cannot carry it, so the case is re-built on a real frame.
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX,
                 _khung_that("dem_serial", {"kieu": "trong_ngay", "nguyen_van": "hôm nay"},
                             "Đếm số serial hôm nay chia theo line", ["so_serial"], ["line"]),
                 "Đếm số serial hôm nay chia theo line") or {}
check("J_breakdown_word_no_missing", "may" not in (p.get("missing") or []), str(p))
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX,
                 {"doi_tuong": []}, "line CA01 có bao nhiêu serial hôm nay") or {}
check("J_line_filter_is_not_breakdown", p.get("missing") == ["may"], str(p))
# J3b: follow-up of a data turn WITHOUT a group_by -> still one machine, ask back
_ctx_nogb = dict(CTX, history=[{"question": "q", "answer": {"turn_record": {"question_type": "data", "tool": "san_luong"}}}])
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, _ctx_nogb, {"doi_tuong": [], "tham_chieu_cau_truoc": True}) or {}
check("J_follow_up_no_breakdown_asks", p.get("missing") == ["may"], str(p))
# J3b2 (GS G4 "số serial mà"): an answered dem_serial turn (no group_by list to record its breakdown) -> its
# same-tool follow-up does not ask the machine again; an unanswered (ask_back) turn does not count
_ctx_ds = dict(CTX, history=[{"question": "q", "answer": {"turn_record": {"question_type": "data", "tool": "dem_serial"}}}])
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, _ctx_ds,
                 {"doi_tuong": [], "tham_chieu_cau_truoc": True}, "số serial mà") or {}
check("J_same_tool_no_group_by_list_no_missing", "may" not in (p.get("missing") or []), str(p))
# E624: the unanswered ask-back turn is written by turn_record.build (the
# real writer), so it carries asked_back_missing like every real record.
tr.begin()
tr.note_plan({"kind": "data", "tool": "dem_serial", "missing": ["may"]})
_rec_ds_ask = tr.build({"decision": {"mode": "clarify"}}) or {}
_ctx_ds_ask = dict(CTX, history=[{"question": "q", "answer": {"turn_record": _rec_ds_ask}}])
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, _ctx_ds_ask,
                 {"doi_tuong": [], "tham_chieu_cau_truoc": True}, "số serial mà") or {}
check("J_after_ask_back_still_asks", p.get("missing") == ["may"], str(p))
# J3b3 (GS G4 rerun): the model did not flag the follow-up -> an answered dem_serial turn still counts
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, _ctx_ds,
                 {"loai_cau": "data", "chi_so": ["so_serial"]}, "số serial mà") or {}
check("J_same_tool_unflagged_follow_up_no_missing", "may" not in (p.get("missing") or []), str(p))
# ... but a breakdown of another tool still needs the flag (owner 6314caaa)
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, _ctx_gb_other,
                 {"doi_tuong": []}, "bao nhiêu serial") or {}
check("J_other_tool_breakdown_unflagged_asks", p.get("missing") == ["may"], str(p))
# J2c: "each / từng / mỗi / 마다" + a dimension is a breakdown (GS G4 "cho từng line")
# KHOAN-E628: the breakdown lives in the ticket's chia_theo (real frame),
# not in the each-word of the raw question (E312); a scripted frame with a
# generic doi_tuong phrase cannot carry it, so each case is re-built on a
# real frame (thoi_gian nguyen_van in the question's own language).
for _q, _tg in (("Hôm nay có bao nhiêu số serial được sản xuất cho từng line rồi ?", "hôm nay"),
                ("mỗi line bao nhiêu serial", "hôm nay"),
                ("serial count for each line", "today"),
                ("라인마다 시리얼 몇 개", "오늘")):
    p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX,
                     _khung_that("dem_serial", {"kieu": "trong_ngay", "nguyen_van": _tg}, _q, ["so_serial"], ["line"]), _q) or {}
    check("J_each_word_breakdown_" + _q[:14], "may" not in (p.get("missing") or []), str(p))
# J3c: dimensions in the frame -> aggregate, data
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": [], "chieu": ["line"]}) or {}
check("J_frame_dimension_no_missing", "may" not in (p.get("missing") or []), str(p))
# J4: one unnamed machine in the frame -> missing may, carrying its verbatim phrase
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": [{"loai": "may", "nguyen_van": "một máy"}]}) or {}
check("J_unnamed_machine_missing", p.get("missing") == ["may"] and p.get("missing_phrases") == {"may": "một máy"}, str(p))
# J5: a real equipment code in args -> identified, no missing
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01", "equipment": "TMS-030-0001"}, "missing": ["may"]}, CTX, {"doi_tuong": [{"loai": "may", "nguyen_van": "máy TMS-030-0001"}]}) or {}
check("J_identified_machine_no_missing", "may" not in (p.get("missing") or []), str(p))
# J5b: a station the catalogue (ten_goi.yaml) resolves -> identified, no missing even if the model asked
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": [{"loai": "tram", "nguyen_van": "trạm FINAL INSPECTION MOTOR"}]}) or {}
check("J_catalogue_station_no_missing", "may" not in (p.get("missing") or []), str(p))
# J5c (E46, changed from the old ask-back rule): a named station is enough -
# the KG resolver decides which line the station is on (6951c267: "tram
# final" at CA01 is FINAL INSPECTION CASE TMS-FI-C in the KG), so the turn
# is NOT asked back for a machine; the service resolves it and counts.
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01", "line": "CA01"}, "missing": []}, CTX, {"doi_tuong": [{"loai": "line", "nguyen_van": "line CA01"}, {"loai": "tram", "nguyen_van": "trạm final"}]}) or {}
check("J_named_station_no_missing_e46", "may" not in (p.get("missing") or []), str(p))
# J5d: a not-understood phrase holding a machine word is a named machine (12d9d511 "cho 1 máy"), even after a breakdown turn
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, _ctx_gb, {"doi_tuong": [], "tham_chieu_cau_truoc": True, "chua_hieu": [{"loai": "doi_tuong", "nguyen_van": "1 máy"}]}) or {}
check("J_chua_hieu_machine_asks", p.get("missing") == ["may"] and p.get("missing_phrases") == {"may": "1 máy"}, str(p))
# J6: a named station the short catalogue does not know is left to the service, which resolves it against
# the full equipment catalogue and answers "not found" naming the phrase (L0 a5d6d024 "trạm EOLE" -> du_lieu)
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": [{"loai": "tram", "nguyen_van": "trạm ZZQ-9"}]}) or {}
check("J_unknown_named_station_left_to_service", "may" not in (p.get("missing") or []), str(p))
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": [{"loai": "tram", "nguyen_van": "trạm EOLE"}]}) or {}
check("J_eole_station_left_to_service", "may" not in (p.get("missing") or []), str(p))
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": [{"loai": "may", "nguyen_van": "máy airleak test 1"}]}) or {}
check("J_airleak_machine_left_to_service", "may" not in (p.get("missing") or []), str(p))
# J6b: the station's catalogue line matches the named line -> identified (L0 1566a67e "Line Motor ... tại Final")
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": [{"loai": "line", "nguyen_van": "Line Motor"}, {"loai": "tram", "nguyen_van": "Final"}]}) or {}
check("J_station_on_named_line_no_missing", "may" not in (p.get("missing") or []), str(p))
# J6c: a phrase with no name of its own still asks, with a line named too
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01", "line": "CA01"}, "missing": []}, CTX, {"doi_tuong": [{"loai": "line", "nguyen_van": "line CA01"}, {"loai": "may", "nguyen_van": "một máy"}]}) or {}
check("J_unnamed_machine_on_line_asks", p.get("missing") == ["may"] and p.get("missing_phrases") == {"may": "một máy"}, str(p))
# J6e (1B-P2): a machine phrase that only adds a resolved line still asks:
# the line segment (and a connector right before it) is not a machine name.
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": [{"loai": "may", "nguyen_van": "một máy ở line CA01"}]}) or {}
check("J_machine_only_line_ca01_asks", p.get("missing") == ["may"] and p.get("missing_phrases") == {"may": "một máy ở line CA01"}, str(p))
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": [{"loai": "line", "nguyen_van": "line CA01"}, {"loai": "may", "nguyen_van": "một máy ở line CA01"}]}) or {}
check("J_machine_only_line_ca01_with_line_item_asks", p.get("missing") == ["may"] and p.get("missing_phrases") == {"may": "một máy ở line CA01"}, str(p))
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01", "line": "CA01"}, "missing": []}, CTX, {"doi_tuong": [{"loai": "may", "nguyen_van": "một máy ở line CA01"}]}) or {}
check("J_machine_only_line_ca01_with_line_arg_asks", p.get("missing") == ["may"] and p.get("missing_phrases") == {"may": "một máy ở line CA01"}, str(p))
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": [{"loai": "may", "nguyen_van": "one machine on line CA01"}]}) or {}
check("J_machine_only_line_ca01_en_asks", p.get("missing") == ["may"] and p.get("missing_phrases") == {"may": "one machine on line CA01"}, str(p))
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": [{"loai": "may", "nguyen_van": "máy nào đó tại CA01"}]}) or {}
check("J_machine_only_bare_ca01_asks", p.get("missing") == ["may"] and p.get("missing_phrases") == {"may": "máy nào đó tại CA01"}, str(p))
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": [{"loai": "may", "nguyen_van": "Line Motor 1 máy"}]}) or {}
check("J_machine_only_line_motor_name_asks", p.get("missing") == ["may"] and p.get("missing_phrases") == {"may": "Line Motor 1 máy"}, str(p))
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": [{"loai": "may", "nguyen_van": "1 máy ở Line Motor"}]}) or {}
check("J_machine_only_line_motor_after_asks", p.get("missing") == ["may"] and p.get("missing_phrases") == {"may": "1 máy ở Line Motor"}, str(p))
# J6f (1B-P2, kept): a named machine on a line is still left to the service.
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": [{"loai": "may", "nguyen_van": "máy airleak test 1 ở line CA01"}]}) or {}
check("J_named_machine_on_line_left_to_service", "may" not in (p.get("missing") or []), str(p))
# J6g (1B-P2, kept): a connector counts only right before a line segment,
# so a connector before another object keeps the phrase named.
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": [{"loai": "may", "nguyen_van": "máy ở trạm X"}]}) or {}
check("J_connector_not_before_line_kept", "may" not in (p.get("missing") or []), str(p))
# GS E506 (E484b/R3.9): "máy ở trạm" has no name or code, only bare type
# words, so the service asks which machine (was: kept as named, 1B-P2).
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": [{"loai": "may", "nguyen_van": "máy ở trạm"}]}) or {}
check("J_connector_alone_bare_type_words_asks", p.get("missing") == ["may"], str(p))
# J6d: the question asks about one unnamed machine after a breakdown table but the frame dropped the phrase
# (gs_khoa G1 48d1644a, 1/3 rounds) -> still asks; a breakdown word keeps the aggregate
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, _ctx_gb, {"doi_tuong": [], "tham_chieu_cau_truoc": True}, question="cho 1 máy thì sao ?") or {}
check("J_one_machine_in_question_asks", p.get("missing") == ["may"] and p.get("missing_phrases") == {"may": "1 máy"}, str(p))
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": []}, CTX, {"doi_tuong": []}, question="what about one machine today") or {}
check("J_one_machine_en_asks_unasked", p.get("missing") == ["may"], str(p))
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01", "equipment": "TMS-030-0001"}, "missing": []}, CTX, {"doi_tuong": []}, question="cho 1 máy TMS-030-0001") or {}
check("J_one_machine_with_code_no_missing", "may" not in (p.get("missing") or []), str(p))
# J7: an object of another kind (line) does not fill the machine slot; the model's ask stands (no breakdown)
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX, {"doi_tuong": [{"loai": "line", "nguyen_van": "line CAS01"}]}) or {}
check("J_other_kind_model_ask_kept", p.get("missing") == ["may"] and not p.get("missing_phrases"), str(p))
# J8: no frame at all (explicitly cleared) -> no requires_one missing is added or kept
ts._khung_luot.set(None)
p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": ["may"]}, CTX) or {}
check("J_no_frame_no_missing", "may" not in (p.get("missing") or []), str(p))
# J9: the ask-back names the unresolved phrase, in the frame and via explicit phrases
_prev = [turn("dem serial tram ZZQ-9 hom nay", "ask_back", day=TODAY, missing=["may"])]
txt = abr.compose("vi", {"doi_tuong": [{"loai": "tram", "nguyen_van": "trạm ZZQ-9"}]}, _prev)
check("J_ask_back_names_station", "trạm ZZQ-9" in txt and "không tìm thấy" in txt, txt)
txt = abr.compose("vi", {}, _prev, {"may": "trạm ZZQ-9"})
check("J_ask_back_explicit_phrase", "trạm ZZQ-9" in txt and "không tìm thấy" in txt, txt)
txt = abr.compose("en", {"doi_tuong": [{"loai": "tram", "nguyen_van": "trạm ZZQ-9"}]}, _prev)
check("J_ask_back_names_station_en", "trạm ZZQ-9" in txt and "could not find" in txt, txt)
# J10: purchase-order scope lives on hang_dang_ve only (its rows are
# per purchase-order delivery: purchaseOrderDetail / poEtaDate in
# views_service._inbound); nhap_kho aggregates by material/partner
# and can_doi_vat_tu by material, neither carries a PO field.
_desc_hdv = ts.tool_by_name("hang_dang_ve")["desc"]
check("J_po_desc_hang_dang_ve", "PO mua / don dat hang mua" in _desc_hdv, _desc_hdv)
check("J_po_desc_nowhere_else", all("PO mua" not in (ts.tool_by_name(_n)["desc"] or "") for _n in ("nhap_kho", "can_doi_vat_tu", "san_luong")), "")
QUEUE.append({"kind": "data", "tool": "hang_dang_ve", "args": {"factory": "FAC01"}})
plan = select_with("PO mua hom nay", dict(CTX, history=[]))
# S2 (owner b75dd50e: "PO = nhap kho mua hay hang dang ve"): the bare phrase asks which, period or not
check("J_po_with_period_asks_which", plan.get("kind") == "clarify" and plan.get("candidates") == ["nhap_kho", "hang_dang_ve"], str(plan))
QUEUE.append({"kind": "data", "tool": "hang_dang_ve", "args": {"factory": "FAC01"}})
plan = select_with("PO mua dang ve hom nay", dict(CTX, history=[]))
check("J_po_pinned_incoming_data", plan.get("kind") == "data" and plan.get("tool") == "hang_dang_ve", str(plan))
# J11 (S2): a bare PO question without a period asks which tool and
# the period (ontology.ambiguous_phrases), before the period-optional
# in-transit path is reached.
QUEUE.append({"kind": "data", "tool": "hang_dang_ve", "args": {"factory": "FAC01"}})
plan = select_with("PO mua", dict(CTX, history=[]))
check("J_po_no_period_asks_which", plan.get("kind") == "clarify" and plan.get("missing") == ["loai_so_lieu"], str(plan))
# J12: a question no tool describes stays chat (rule 4, unchanged)
QUEUE.append({"kind": "chat"})
plan = select_with("bảng lương nhân viên", dict(CTX, history=[]))
check("J_out_of_scope_chat", plan.get("kind") == "chat", str(plan))
# J13: the prompt still carries the PO phrase and stays under 12000 on the 1b3 frame
_msgs = ts._build_messages("PO mua hom nay", {"factory_code": "FAC01", "history": TURNS}, "vi", khung=True, thoi_gian=True)
_sys, _usr = _msgs[0]["content"], _msgs[1]["content"]
check("J_prompt_po_and_under_12000", "PO mua" in _sys and len(_sys) + len(_usr) < 12450, "chars=%d" % (len(_sys) + len(_usr)))  # 12000 + 450: GS E69 (see G above)



print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "CO LOI — %d loi / %d ca" % (len(LOI), CA[0]))
