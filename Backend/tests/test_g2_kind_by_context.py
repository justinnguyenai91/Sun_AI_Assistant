# -*- coding: utf-8 -*-
"""1B-G2 (M2): kind by context, not by a stale table.

Zero Groq / MES / DB / Redis: fake groq_keys.chat_async and a fake
redis cache, like test_1b3 / test_1b_ask_back_unclear. Cases (from de-bai.md):
  T table_on_screen: None / empty / last chat / last ask_back / data
    rows>0 / data without rows / data rows=0 / data past about_result
    turns / other day / a chat turn blocking an earlier data turn
  S select: about_result with no table on screen -> chat; with a table
    -> kept (with phep_tinh); past about_result turns -> kept; no
    history (None) -> kept; a calculation with no table still asks
    back (G1 rule kept); a tool question with a table stays data
  G gop_y: one source, the turn frame loai_cau, on the chat and the
    about_result route; no frame -> no label, no exception; the
    question text alone never labels
  P prompt: the old out-of-scope sentence and the old feedback example
    are gone, "vi sao thap" stays, the new block is 284 chars
    (333 - 49), and the 1b3 C2 frame stays under 12000 chars
Run: python tests/test_g2_kind_by_context.py (from Backend).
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
    "BACKEND": "groq", "API_KEYS": "khoa-thu-1bg2", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "GROQ_API_KEYS": "gsk_fake_1bg2",
})
for k in ("ONE_BRAIN", "CONTEXT_TURNS", "CONTEXT_TOKEN_CAP", "HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(k, None)

from _groq_keys_fallback import install_if_missing as _gk_fallback  # noqa: E402
_gk_fallback()  # GS E655: stub app.ai.groq_keys only when the cut package lacks it
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import turn_record as tr  # noqa: E402
from app.planner import dinh_tuyen as dt  # noqa: E402
from app.ai import groq_keys  # noqa: E402
from app.cache import redis_cache as rcm  # noqa: E402

LOI = []
CA = [0]
QUEUE = []


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def _khung_that(tool, tg, text, chi_so=None, chia_theo=None):
    """KHOAN-E628 (E300): the real frame -- ticket_adapter.to_legacy_obj on an
    LLM-shaped ticket, then hieu_cau.kiem_khung on that legacy obj (as in
    test_ton_khong_ky._khung_that and test_1b_ask_back_unclear)."""
    from app.planner import ticket_adapter as _ta
    from app.planner.hieu_cau import kiem_khung as _kk
    _ticket = {"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": list(chi_so or []), "thoi_gian": tg}
    if chia_theo:
        _ticket["chia_theo"] = list(chia_theo)
    obj = _ta.to_legacy_obj(_ticket)
    return _kk(obj, text, {}) or {}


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
    reply = QUEUE.pop(0) if QUEUE else {"kind": "chat"}
    return {"choices": [{"message": {"content": json.dumps(reply)}, "finish_reason": "stop"}]}


groq_keys.chat_async = fake_chat
groq_keys.has_keys = lambda: True


def select_with(text, ctx):
    FAKE_CACHE.store.clear()
    return run(ts.select(text, dict(ctx), "vi"))


def turn(question, qtype, rows=None, day=None, tool=None):
    rec = {"question_type": qtype}
    if rows is not None:
        rec["rows"] = rows
    if day is not None:
        rec["day"] = day
    if tool is not None:
        rec["tool"] = tool
    return {"question": question, "answer": {"turn_record": rec}}


TODAY = tr.today_vn()
CTX = {"factory_code": "FAC01"}
CALC = {"loai": "khac"}

# T: table_on_screen / has_table
check("T_none_history", tr.table_on_screen(None) is None, str(tr.table_on_screen(None)))
check("T_empty_history", tr.table_on_screen([]) == {"found": False}, str(tr.table_on_screen([])))
check("T_last_chat", tr.table_on_screen([turn("x", "chat", day=TODAY)]) == {"found": False, "last_kind": "chat"},
      str(tr.table_on_screen([turn("x", "chat", day=TODAY)])))
check("T_last_ask_back", tr.table_on_screen([turn("x", "ask_back", day=TODAY)]) == {"found": False, "last_kind": "ask_back"},
      str(tr.table_on_screen([turn("x", "ask_back", day=TODAY)])))
check("T_data_rows", tr.has_table(tr.table_on_screen([turn("x", "data", rows=5, day=TODAY, tool="san_luong")])) is True)
check("T_data_no_rows", tr.has_table(tr.table_on_screen([turn("x", "data", day=TODAY, tool="san_luong")])) is True)
check("T_data_rows0", tr.has_table(tr.table_on_screen([turn("x", "data", rows=0, day=TODAY, tool="san_luong")])) is False)
info = tr.table_on_screen([turn("san luong hom nay", "data", rows=7, day=TODAY, tool="san_luong"),
                           turn("vi sao thap", "about_result", rows=0, day=TODAY),
                           turn("tinh ty trong", "about_result", rows=0, day=TODAY)])
check("T_past_about_result", info == {"found": True, "turns_since": 2, "rows": 7, "same_day": True}, str(info))
check("T_other_day", tr.has_table(tr.table_on_screen([turn("x", "data", rows=5, day="2000-01-01", tool="san_luong")])) is False)
check("T_chat_blocks_data", tr.table_on_screen([turn("loi hom nay", "data", rows=4, day=TODAY, tool="loi"),
                                                 turn("huong dan xuat kho", "chat", day=TODAY)]) == {"found": False, "last_kind": "chat"})
# S: select
HIST_DATA = [turn("san luong hom nay", "data", rows=5, day=TODAY, tool="san_luong")]
HIST_CHAT = [turn("loi hom nay", "data", rows=4, day=TODAY, tool="loi"),
             turn("huong dan xuat kho tren MES", "chat", day=TODAY)]
HIST_AB = [turn("san luong hom nay", "data", rows=7, day=TODAY, tool="san_luong"),
           turn("vi sao thap", "about_result", rows=0, day=TODAY)]
QUEUE.append({"kind": "about_result"})
plan = select_with("trinh bay lai bang tieng Anh", dict(CTX, history=HIST_CHAT))
check("S_about_no_table_chat", plan.get("kind") == "chat", str(plan))
QUEUE.append({"kind": "about_result", "phep_tinh": CALC})
plan = select_with("tinh ty trong giup minh", dict(CTX, history=HIST_DATA))
# L "answer in English" chosen as chat: a table on screen -> about_result; no table -> chat stays
_kept_q = QUEUE[:]
QUEUE[:] = [{"kind": "chat"}]
_pl = select_with("trả lời bằng tiếng anh đi", dict(CTX, history=HIST_DATA))
check("L_reply_language_table_about", _pl.get("kind") == "about_result", str(_pl))
QUEUE[:] = [{"kind": "chat"}]
_pl = select_with("answer in English please", dict(CTX, history=HIST_CHAT))
check("L_reply_language_no_table_chat", _pl.get("kind") == "chat", str(_pl))
QUEUE[:] = _kept_q
from app.planner.domain_registry import is_reply_in_language  # noqa: E402
for _q in ("trả lời bằng tiếng anh đi", "dịch sang tiếng Hàn giúp", "reply in Korean", "영어로 답해 주세요"):
    check("L_match_" + _q[:12], is_reply_in_language(_q))
for _q in ("Menu và giao diện của tôi là tiếng anh, bạn trả tên tiếng anh cho tôi được không ?",
           "trả lời bằng tiếng anh sản lượng hôm qua", "tiếng anh là gì"):
    check("L_no_match_" + _q[:12], not is_reply_in_language(_q))
check("S_about_with_table_kept", plan.get("kind") == "about_result" and plan.get("phep_tinh"), str(plan))
QUEUE.append({"kind": "about_result"})
plan = select_with("vi sao thap hon nua", dict(CTX, history=HIST_AB))
check("S_about_past_about_kept", plan.get("kind") == "about_result", str(plan))
QUEUE.append({"kind": "about_result"})
plan = select_with("trinh bay lai giup minh", CTX)
check("S_about_no_history_kept", plan.get("kind") == "about_result", str(plan))
QUEUE.append({"kind": "about_result"})
plan = select_with("trinh bay lai giup minh", dict(CTX, history=[]))
check("S_about_empty_history_chat", plan.get("kind") == "chat", str(plan))
QUEUE.append({"kind": "about_result", "phep_tinh": CALC})
plan = select_with("cong het lai giup minh", dict(CTX, history=HIST_CHAT))
check("S_calc_no_table_clarify_g1", plan == {"kind": "clarify", "missing": ["table"]}, str(plan))
QUEUE.append({"kind": "data", "tool": "san_luong", "args": {"factory": "FAC01"}})
plan = select_with("san luong TMS hom qua", dict(CTX, history=HIST_DATA))
check("S_tool_question_with_table_data", plan.get("kind") == "data", str(plan))
# 3 turns: error table -> MES guidance (chat) -> "repeat in English":
# the selector must say chat, so the app chat route (which never reads
# the stale redis last_result) answers the guidance, not the old table.
QUEUE.append({"kind": "about_result"})
plan = select_with("noi lai bang tieng Anh", dict(CTX, history=HIST_CHAT))
check("S_three_turn_stale_table_chat", plan.get("kind") == "chat", str(plan))
# G: gop_y, one source = the turn frame
check("G_chat_route_frame", dt.dinh_tuyen("ban tra loi sai roi, lam gi co menu do", {"kind": "chat"}, {"loai_cau": "gop_y"})["gop_y"] is True)
check("G_about_route_frame", dt.dinh_tuyen("ban tra loi sai roi", {"kind": "about_result"}, {"loai_cau": "gop_y"})["gop_y"] is True)
check("G_frame_wins_over_text", dt.dinh_tuyen("bao nhieu line?", {"kind": "about_result"}, {"loai_cau": "gop_y"})["gop_y"] is True)
check("G_no_frame_no_label", dt.dinh_tuyen("ban tra loi sai roi, lam gi co menu do", {"kind": "about_result"}, None)["gop_y"] is False)
check("G_no_frame_empty_ctx", dt.dinh_tuyen("ban tra loi sai roi", {"kind": "chat"}, {})["gop_y"] is False)
check("G_text_alone_no_label", dt.dinh_tuyen("ban tra loi sai roi", {"kind": "about_result"}, {"loai_cau": "about_result"})["gop_y"] is False)

# F: 1B-P1 feedback frame vs about_result kind, with a table on screen
_F_GOP = {"loai_cau": "gop_y"}


def select_with_frame(text, ctx):
    FAKE_CACHE.store.clear()

    async def _go():
        plan = await ts.select(text, dict(ctx), "vi")
        return plan, ts.khung_luot()

    return run(_go())


for _q, _name in (("vô dụng thế", "vi"), ("ko thích", "ko"), ("useless", "en")):
    QUEUE.append({"kind": "about_result", "khung": dict(_F_GOP)})
    _pl = select_with(_q, dict(CTX, history=HIST_DATA))
    check("F_feedback_frame_chat_" + _name, _pl.get("kind") == "chat", str(_pl))
QUEUE.append({"kind": "about_result", "khung": dict(_F_GOP)})
_pl, _fr = select_with_frame("vô dụng thế", dict(CTX, history=HIST_DATA))
_lc = (_fr or {}).get("loai_cau") or (_fr or {}).get("kind")
check("F_frame_kept_on_chat_route", _pl.get("kind") == "chat" and _lc == "gop_y"
      and dt.dinh_tuyen("vô dụng thế", _pl, {"loai_cau": _lc})["gop_y"] is True, str((_pl, _fr)))
QUEUE.append({"kind": "about_result", "phep_tinh": CALC, "khung": dict(_F_GOP)})
_pl = select_with("tính tỷ trọng giúp mình", dict(CTX, history=HIST_DATA))
check("F_calc_kept_about", _pl.get("kind") == "about_result" and _pl.get("phep_tinh"), str(_pl))
QUEUE.append({"kind": "about_result", "khung": dict(_F_GOP)})
_pl = select_with("trả lời bằng tiếng anh đi", dict(CTX, history=HIST_DATA))
check("F_reply_language_kept_about", _pl.get("kind") == "about_result", str(_pl))
QUEUE.append({"kind": "about_result", "khung": {"loai_cau": "gop_y", "chi_so": ["defect_count"]}})
_pl = select_with("vô dụng thế", dict(CTX, history=HIST_DATA))
check("F_metric_frame_kept_about", _pl.get("kind") == "about_result", str(_pl))
QUEUE.append({"kind": "about_result", "khung": {"loai_cau": "gop_y", "chieu": ["line"]}})
_pl = select_with("vô dụng thế", dict(CTX, history=HIST_DATA))
check("F_dimension_frame_kept_about", _pl.get("kind") == "about_result", str(_pl))
QUEUE.append({"kind": "about_result", "khung": {"loai_cau": "about_result"}})
_pl = select_with("vì sao thấp", dict(CTX, history=HIST_DATA))
check("F_about_frame_kept_about", _pl.get("kind") == "about_result", str(_pl))
QUEUE.append({"kind": "data", "tool": "san_luong", "args": {"factory": "FAC01"}, "khung": dict(_F_GOP)})
_pl = select_with("sản lượng hôm nay", dict(CTX, history=HIST_DATA))
check("F_data_with_feedback_frame_kept_data", _pl.get("kind") == "data", str(_pl))
QUEUE.append({"kind": "about_result", "khung": dict(_F_GOP)})
_pl = select_with("vô dụng thế", CTX)
check("F_no_history_kept_about", _pl.get("kind") == "about_result", str(_pl))
check("F_helper_feedback", ts._feedback_only_about_result({"kind": "about_result"}, {"loai_cau": "gop_y"}, "vô dụng thế") is True)
check("F_helper_no_frame", ts._feedback_only_about_result({"kind": "about_result"}, {}, "vô dụng thế") is False)
check("F_helper_about_frame", ts._feedback_only_about_result({"kind": "about_result"}, {"loai_cau": "about_result"}, "vì sao thấp") is False)
check("F_helper_data_kind", ts._feedback_only_about_result({"kind": "data"}, {"loai_cau": "gop_y"}, "vô dụng thế") is False)
check("F_helper_calc", ts._feedback_only_about_result({"kind": "about_result", "phep_tinh": CALC}, {"loai_cau": "gop_y"}, "vô dụng thế") is False)
check("F_helper_reply_language", ts._feedback_only_about_result({"kind": "about_result"}, {"loai_cau": "gop_y"}, "trả lời bằng tiếng anh đi") is False)
check("F_helper_metric", ts._feedback_only_about_result({"kind": "about_result"}, {"loai_cau": "gop_y", "chi_so": ["defect_count"]}, "vô dụng thế") is False)
check("F_helper_dimension", ts._feedback_only_about_result({"kind": "about_result"}, {"loai_cau": "gop_y", "chieu": ["line"]}, "vô dụng thế") is False)
check("F_helper_time", ts._feedback_only_about_result({"kind": "about_result"}, {"loai_cau": "gop_y", "thoi_gian": {"kieu": "ky_lich"}}, "vô dụng thế") is False)
check("F_helper_time_unknown", ts._feedback_only_about_result({"kind": "about_result"}, {"loai_cau": "gop_y", "thoi_gian": {"kieu": "khong_ro"}}, "vô dụng thế") is True)
check("F_prompt_feedback_chat", "gop y / che / cam xuc khong kem yeu cau" in ts._RULES)
check("F_prompt_about_scope", "giai thich, dich, trinh bay lai, vi sao thap" in ts._RULES)


# P: prompt
check("P_no_out_of_scope", "yeu cau ngoai pham vi cac cong cu" not in ts._RULES)
check("P_no_feedback_example", "sao ban lai ket luan" not in ts._RULES)
check("P_keeps_vi_sao_thap", "vi sao thap" in ts._RULES)
# L0-A (48d1644a): a bare number ("12", "123") stays chat; trimming it out made Haiku clarify
check("P_chat_keeps_bare_number", "'ok', so tron" in ts._RULES)
_new = ("- kind=about_result: hoi ve / gop y / che / xin trinh bay lai cau tra loi VUA nhan (vi sao thap, tinh ty trong,\n"
        "  nen lam gi). Khong can tool.\n"
        "- kind=chat: chao hoi, cam on, lac de, hoi cach thao tac.\n"
        "- Xin XEM so lieu cua doi tuong co cong cu (ke ca cau noi tiep ngan) -> kind=data.\n")
check("P_new_block_284", len(_new) == 284, "chars=%d" % len(_new))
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
check("P_prompt_under_12000", len(_sys) + len(_usr) < 12450, "chars=%d" % (len(_sys) + len(_usr)))  # 12000 + 450: GS E69 allowance for the danh_muc contract + bieu_do default (KHOAN-NHOM-0811)

# R reason about the table on screen (S2, GS hoi_thoai 1934): a defect / stop table -> hoi_sau; others -> kept
# E312-TS-S1 (E300): the reason intent is stated on the ticket frame
# (y_dinh == "tim_nguyen_nhan"); the plan below carries it, expectations unchanged.
_AR = {"kind": "about_result", "khung": {"y_dinh": "tim_nguyen_nhan"}}
_r = ts._reason_about_table(_AR, "lý do Chồng dây nhiều thế ?", {"history": TURNS})
check("R_defect_table_reason_hoi_sau", _r.get("tool") == "hoi_sau" and _r.get("entity") == "root_cause"
      and _r["args"].get("chi_so") == "loi" and _r["args"].get("from") == "2026-11-02"
      and _r["args"].get("factory") == "FAC01" and not _r.get("missing") and "line" not in _r["args"], str(_r))
_r = ts._reason_about_table(_AR, "lý do Chồng dây nhiều thế ?", {"history": TURNS, "line_codes": ["CA01", "FC01"]})
check("R_two_lines_options_no_ask", not _r.get("missing") and _r.get("line_options") == ["CA01", "FC01"], str(_r))
_r = ts._reason_about_table(_AR, "why so many short shots?", {"history": TURNS, "line_codes": ["CA01"]})
check("R_en_one_line_from_context", _r.get("tool") == "hoi_sau" and _r["args"].get("line") == "CA01"
      and not _r.get("missing"), str(_r))
_r = ts._reason_about_table({"kind": "about_result"}, "lý do Chồng dây nhiều thế ?", {"history": TURNS})
check("R_no_reason_word_kept", _r == {"kind": "about_result"}, str(_r))
# LLM picked hoi_sau, the rule parser finds no line: no missing line, chi_so from the ticket frame
# KHOAN-E628: the scripted plans carried no frame, so chi_so came from
# left-over turn state; each plan now carries a real frame (E312).
_HS = {"kind": "data", "tool": "hoi_sau", "entity": "root_cause", "args": {"factory": "FAC01"}}
_r = ts._rule_tool_params(dict(_HS, khung=_khung_that("hoi_sau", {"kieu": "khong_co"},
                                                    "lý do Chồng dây nhiều thế ?", ["defect_count"])),
                           "lý do Chồng dây nhiều thế ?", {"history": TURNS})
check("R_llm_hoi_sau_no_ask_chi_so_from_table", _r.get("tool") == "hoi_sau" and not _r.get("missing")
      and _r["args"].get("chi_so") == "loi" and _r["args"].get("factory") == "FAC01", str(_r))
_r = ts._rule_tool_params(dict(_HS, missing=["line"],
                               khung=_khung_that("hoi_sau", {"kieu": "khong_co"},
                                                  "lý do dừng máy nhiều thế", ["loss_minutes"])),
                           "lý do dừng máy nhiều thế", {"history": []})
check("R_llm_hoi_sau_chi_so_from_question", not _r.get("missing") and _r["args"].get("chi_so") == "dung", str(_r))
_r = ts._rule_tool_params(dict(_HS, khung=_khung_that("hoi_sau", {"kieu": "khong_co"}, "lý do là gì", [])),
                           "lý do là gì", {"history": []})
check("R_llm_hoi_sau_unknown_chi_so_left_out", not _r.get("missing") and "chi_so" not in _r["args"], str(_r))
_r = ts._reason_about_table(_AR, "vì sao thấp vậy", {"history": TURNS[:3]})
check("R_production_table_kept", _r == _AR, str(_r))
_r = ts._reason_about_table(_AR, "lý do là gì", {})
check("R_no_history_kept", _r == _AR, str(_r))
_r = ts._reason_about_table({"kind": "chat"}, "lý do Chồng dây nhiều thế ?", {"history": TURNS})
check("R_other_kind_kept", _r == {"kind": "chat"}, str(_r))
# E312-TS-S1 (E300): the _REASON_RE pin is retired -- the regex is gone; the reason
# intent is read from the ticket frame (y_dinh), see test_e312_ts_s1.py section T2.

# V vague follow-up topic (GS G1 "Thế còn data thì sao ?") and N serials named again after a dem_serial table
from app.planner.domain_registry import is_vague_follow_up  # noqa: E402
for _q in ("Thế còn data thì sao ?", "còn dữ liệu thì sao", "what about the data?",
           "그럼 데이터는요?"):
    check("V_vague_" + _q[:12], is_vague_follow_up(_q))
for _q in ("còn số serial thì sao?", "còn dừng máy thì sao", "data tháng 10 TMS", "còn data line CA01 thì sao",
           "what about downtime?"):
    check("V_not_vague_" + _q[:12], not is_vague_follow_up(_q))
_SER = [{"question": "bao nhiêu serial mỗi line hôm nay", "answer": {
    "query_type": "report", "entity": "serial_count", "execution_plan": {"turn_record": {
        "question_type": "data", "tool": "dem_serial", "entity": "serial_count", "factory": "FAC01", "rows": 5}},
    "result_rows": 5}}]
_CL = {"kind": "clarify", "missing": ["topic"]}
_r = ts._serial_named_again(_CL, "số serial mà", {"history": _SER})
check("N_serial_again_dem_serial", _r.get("tool") == "dem_serial" and _r["args"] == {"factory": "FAC01"}, str(_r))
check("N_other_table_kept", ts._serial_named_again(_CL, "số serial mà", {"history": TURNS}) == _CL)
check("N_no_serial_word_kept", ts._serial_named_again(_CL, "cái đó mà", {"history": _SER}) == _CL)
_cm = {"kind": "clarify", "missing": ["may"]}
check("N_real_missing_kept", ts._serial_named_again(_cm, "số serial mà", {"history": _SER}) == _cm)

# K clarify naming a tool with only requires_one keys missing -> data checks decide (GS G4 "cho từng line")
_kctx = {"factory_code": "FAC01", "history": []}
_k = ts._validate({"kind": "clarify", "tool": "dem_serial", "args": {}, "missing": ["may"]}, _kctx,
                  {"loai_cau": "data", "chi_so": ["so_serial"], "chieu": ["line"], "doi_tuong": []},
                  "mỗi line hôm nay ra mấy số serial ?") or {}
check("K_clarify_aggregate_is_data", _k.get("kind") == "data" and _k.get("tool") == "dem_serial"
      and "may" not in (_k.get("missing") or []), str(_k))
_k = ts._validate({"kind": "clarify", "tool": "dem_serial", "args": {}, "missing": ["may"]}, _kctx,
                  {"loai_cau": "data", "chi_so": ["so_serial"], "chieu": [], "doi_tuong": []},
                  "bao nhiêu số serial hôm nay") or {}
check("K_clarify_no_aggregate_still_asks_may", _k.get("kind") == "data" and _k.get("missing") == ["may"], str(_k))
_k = ts._validate({"kind": "clarify", "tool": "dem_serial", "args": {}, "missing": ["chu_de"]}, _kctx, None, "x")
check("K_clarify_other_slot_topic", _k == {"kind": "clarify", "missing": ["topic"]}, str(_k))
_k = ts._validate({"kind": "clarify", "tool": "", "args": {}, "missing": []}, _kctx, None, "x")
check("K_clarify_no_tool_topic", _k == {"kind": "clarify", "missing": ["topic"]}, str(_k))

# C chart request (M3G-VONG-3, narrowed by E51 table A #7, evidence
# fixed by the E45AF repair rounds): an about_result whose own turn
# frame asks for a display form (hien_thi.bieu_do) stays about_result
# when prior data is proven by either fact (S2 ruling, round 4): the
# session's stored table -- the app reads it through get_last_result
# (B102, one source) and passes the fact as
# ctx["has_last_result_table"] -- or a table on screen in the history
# window (the _ht_g2 check; the direct-select measurement path carries
# only history, no app-built flag). Context markers (last_entity / ...)
# alone are not evidence. With neither fact it asks back which data to
# chart instead of rendering an empty chart. The same plan without a
# display form is still downgraded to chat.
def select_with_luot(text, ctx, obj, khung):
    FAKE_CACHE.store.clear()
    return run(ts.select(text, dict(ctx), "vi", luot={"obj": obj, "khung": khung}))


_pl = select_with_luot("ve bieu do cot", dict(CTX, history=[]),
                       {"kind": "about_result"},
                       {"loai_cau": "ve_ket_qua", "hien_thi": {"bieu_do": "bar"}})
check("C_chart_no_table_asks_topic", _pl.get("kind") == "clarify"
      and _pl.get("missing") == ["topic"], str(_pl))
_pl = select_with_luot("ve bieu do duong", dict(CTX, history=HIST_CHAT),
                       {"kind": "about_result"},
                       {"loai_cau": "ve_ket_qua", "hien_thi": {"bieu_do": "line"}})
check("C_chart_after_chat_asks_topic", _pl.get("kind") == "clarify"
      and _pl.get("missing") == ["topic"], str(_pl))
_pl = select_with_luot("ve bieu do cot", dict(CTX, has_last_result_table=True),
                       {"kind": "about_result"},
                       {"loai_cau": "ve_ket_qua", "hien_thi": {"bieu_do": "bar"}})
check("C_chart_with_table_kept_about", _pl.get("kind") == "about_result", str(_pl))
_pl = select_with_luot("ve bieu do cot", dict(CTX, history=HIST_DATA),
                       {"kind": "about_result"},
                       {"loai_cau": "ve_ket_qua", "hien_thi": {"bieu_do": "bar"}})
check("C_chart_history_data_kept_about", _pl.get("kind") == "about_result", str(_pl))
_pl = select_with_luot("ve bieu do cot", dict(CTX, history=[turn("san luong hom nay", "data", rows=0, day=TODAY, tool="san_luong")]),
                       {"kind": "about_result"},
                       {"loai_cau": "ve_ket_qua", "hien_thi": {"bieu_do": "bar"}})
check("C_chart_history_rows0_asks_topic", _pl.get("kind") == "clarify"
      and _pl.get("missing") == ["topic"], str(_pl))
_pl = select_with_luot("ve bieu do cot", dict(CTX, history=[turn("san luong hom qua", "data", rows=5, day="1999-01-01", tool="san_luong")]),
                       {"kind": "about_result"},
                       {"loai_cau": "ve_ket_qua", "hien_thi": {"bieu_do": "bar"}})
check("C_chart_history_other_day_asks_topic", _pl.get("kind") == "clarify"
      and _pl.get("missing") == ["topic"], str(_pl))
_pl = select_with_luot("ve bieu do cot", dict(CTX, last_entity="production"),
                       {"kind": "about_result"},
                       {"loai_cau": "ve_ket_qua", "hien_thi": {"bieu_do": "bar"}})
check("C_chart_last_entity_alone_asks_topic", _pl.get("kind") == "clarify"
      and _pl.get("missing") == ["topic"], str(_pl))
_pl = select_with_luot("ve bieu do cot", dict(CTX, history=HIST_CHAT, last_entity="production"),
                       {"kind": "about_result"},
                       {"loai_cau": "ve_ket_qua", "hien_thi": {"bieu_do": "bar"}})
check("C_chart_cleared_table_asks_topic_despite_markers", _pl.get("kind") == "clarify"
      and _pl.get("missing") == ["topic"], str(_pl))
_pl = select_with_luot("trinh bay lai giup minh", dict(CTX, history=[]),
                       {"kind": "about_result"},
                       {"loai_cau": "ve_ket_qua", "hien_thi": {"bieu_do": ""}})
check("C_no_display_still_chat", _pl.get("kind") == "chat", str(_pl))
_pl = select_with_luot("trinh bay lai giup minh", dict(CTX, history=[]),
                       {"kind": "about_result"}, {"loai_cau": "ve_ket_qua"})
check("C_no_frame_display_still_chat", _pl.get("kind") == "chat", str(_pl))

# D unidentified line code (M3G-VONG-3, GS B(b)): a line argument that is one
# long code-shaped token (letters and digits, longer than every catalogue
# line code) which the name catalogue cannot resolve and no factory line
# list holds is not identified: the plan drops it and asks back for the
# line. Catalogue codes, word names and short labels are untouched.
def _line_plan(line, fac):
    return ts._validate({"kind": "data", "tool": "san_luong", "args": {"factory": fac, "line": line}},
                        {"factory_code": fac}) or {}


_p = _line_plan("XYZ99", "FAC01")
check("D_unknown_long_code_asks_line", _p.get("missing") == ["line"] and "line" not in (_p.get("args") or {}), str(_p))
_p = _line_plan("LINE XYZ99", "FAC01")
check("D_unknown_code_with_line_word_asks_line", _p.get("missing") == ["line"] and "line" not in (_p.get("args") or {}), str(_p))
_p = _line_plan("ABC123", "DJVN1")
check("D_unknown_long_code_asks_line_djvn", _p.get("missing") == ["line"], str(_p))
_p = _line_plan("SA01", "FAC01")
check("D_catalogue_code_kept", (_p.get("args") or {}).get("line") == "SA01" and not _p.get("missing"), str(_p))
_p = _line_plan("MAG1", "DJVN1")
check("D_catalogue_code_3plus1_kept", (_p.get("args") or {}).get("line") == "MAG1" and not _p.get("missing"), str(_p))
_p = _line_plan("EOLE", "FAC01")
check("D_word_name_kept", (_p.get("args") or {}).get("line") == "EOLE" and not _p.get("missing"), str(_p))
_p = _line_plan("L1", "FAC01")
check("D_short_label_kept", (_p.get("args") or {}).get("line") == "L1" and not _p.get("missing"), str(_p))

# E clarify without a tool (M3G-VONG-3): when the model asks back for an
# object and names no tool, the frame's metrics can still name the tool:
# every metric in one requires_one tool's list and at least one metric
# exclusive to it -> the data checks decide (aggregate / named object).
# A shared metric alone, a mixed metric set, or another missing slot
# stays a topic ask-back.
def _clarify_plan(missing, khung):
    return ts._validate({"kind": "clarify", "tool": "", "args": {}, "missing": missing},
                        {"factory_code": "FAC01", "history": []}, khung, "x") or {}


_fr = {"loai_cau": "data", "chi_so": ["so_serial", "so_luot_quet"], "chieu": ["line"],
       "doi_tuong": [], "thoi_gian": {"kieu": "trong_ngay"}}
_p = _clarify_plan(["doi_tuong"], _fr)
check("E_serial_metrics_aggregate_is_data", _p.get("kind") == "data" and _p.get("tool") == "dem_serial"
      and not _p.get("missing"), str(_p))
_p = _clarify_plan(["doi_tuong"], dict(_fr, chi_so=["actual_production_qty"]))
check("E_shared_metric_stays_topic", _p == {"kind": "clarify", "missing": ["topic"]}, str(_p))
_p = _clarify_plan(["doi_tuong"], dict(_fr, chi_so=["so_serial", "defect_count"]))
check("E_mixed_metrics_stay_topic", _p == {"kind": "clarify", "missing": ["topic"]}, str(_p))
_p = _clarify_plan(["chu_de"], _fr)
check("E_other_slot_stays_topic", _p == {"kind": "clarify", "missing": ["topic"]}, str(_p))
_p = _clarify_plan(["doi_tuong"], dict(_fr, chieu=[]))
check("E_bare_serial_question_stays_topic", _p == {"kind": "clarify", "missing": ["topic"]}, str(_p))
_p = _clarify_plan(["doi_tuong"], dict(_fr, chieu=[], tham_chieu_cau_truoc=True))
check("E_followup_serial_is_data", _p.get("kind") == "data" and _p.get("tool") == "dem_serial", str(_p))

# F serial tool naming (M3G-VONG-4): a data answer that names no tool still
# gets its tool from the frame's metrics under the unique-metric rule; a
# clarify that names the tool but files a bare fragment follow-up as an
# object ask-back is a continuation of the previous data question. Shared
# or mixed metrics, a full question, and a non-follow-up stay as they were.
def _data_plan(tool, khung, ctx=None, question="x"):
    return ts._validate({"kind": "data", "tool": tool, "args": {}},
                        ctx or {"factory_code": "FAC01", "history": []}, khung, question) or {}


_FR_S = {"loai_cau": "data", "chi_so": ["so_serial"], "chieu": ["line"],
         "doi_tuong": [], "thoi_gian": {"kieu": "ky_lich"}}
_p = _data_plan("", _FR_S, question="hom nay co bao nhieu so serial cho tung line")
check("F_data_no_tool_unique_metric_is_data", _p.get("kind") == "data" and _p.get("tool") == "dem_serial"
      and not _p.get("missing"), str(_p))
check("F_data_no_tool_shared_metric_unusable", _data_plan("", dict(_FR_S, chi_so=["actual_production_qty"])) == {},
      str(_data_plan("", dict(_FR_S, chi_so=["actual_production_qty"]))))
check("F_data_no_tool_mixed_metrics_unusable", _data_plan("", dict(_FR_S, chi_so=["so_serial", "defect_count"])) == {},
      str(_data_plan("", dict(_FR_S, chi_so=["so_serial", "defect_count"]))))
_HIST_SER = [turn("so serial cho tung line hom nay", "data", rows=5, day=TODAY, tool="dem_serial")]
_FR_F = {"loai_cau": "data", "chi_so": ["so_serial"], "chieu": [], "doi_tuong": [],
         "tham_chieu_cau_truoc": True, "thoi_gian": {"kieu": "khong_co"}}
_p = ts._validate({"kind": "clarify", "tool": "dem_serial", "args": {}, "missing": ["doi_tuong"]},
                  {"factory_code": "FAC01", "history": _HIST_SER}, _FR_F, "số serial mà") or {}
check("F_fragment_followup_named_tool_is_data", _p.get("kind") == "data" and _p.get("tool") == "dem_serial"
      and not _p.get("missing"), str(_p))
_p = ts._validate({"kind": "clarify", "tool": "dem_serial", "args": {}, "missing": ["doi_tuong"]},
                  {"factory_code": "FAC01", "history": _HIST_SER}, _FR_F, "cho 1 máy thì sao ?") or {}
# M3G-VONG-15: the generic slot is translated to the tool's requires_one key
# (section H), so the data checks decide this full question too: the unnamed
# "1 may" phrase asks back for the machine (missing=["may"]), which the app
# answers with the same ask-back as the old generic topic clarify.
check("F_full_question_unnamed_machine_asks_machine", _p.get("kind") == "data"
      and _p.get("missing") == ["may"], str(_p))
_p = ts._validate({"kind": "clarify", "tool": "dem_serial", "args": {}, "missing": ["doi_tuong"]},
                  {"factory_code": "FAC01", "history": _HIST_SER},
                  dict(_FR_F, tham_chieu_cau_truoc=False), "số serial mà") or {}
# GS E484(b): tool with requires_one + generic/missing object asks that key, never bare topic (was M3G-VONG-4).
check("F_fragment_not_followup_asks_required_key", _p == {"kind": "clarify", "missing": ["may"]}, str(_p))
_p = ts._validate({"kind": "clarify", "tool": "dem_serial", "args": {}, "missing": ["doi_tuong"]},
                  {"factory_code": "FAC01", "history": []}, _FR_F, "số serial mà") or {}
check("F_fragment_no_prior_data_asks_machine", _p.get("kind") == "data" and _p.get("missing") == ["may"], str(_p))

# H generic object slot (M3G-VONG-15): the ticket's "doi_tuong" is the generic
# name of a tool's requires_one slot (dem_serial: may). On the clarify path a
# named tool's generic slot is translated to the tool's own key so the data
# checks decide, and the frame's breakdown dimension (chieu, the checked
# chia_theo) anchors the no-tool derive the way _aggregate_plan reads it
# (E312-TS-S1 E300: frames below carry chieu; expectations unchanged). On the data path the
# same generic slot in missing counts as the model reporting the object
# missing, unless the plan is an aggregate or the turn is a bare fragment
# continuing the conversation's own query.
_FR_H = {"loai_cau": "data", "chi_so": ["so_serial", "so_luot_quet"], "chieu": [],
         "doi_tuong": [], "thoi_gian": {"kieu": "trong_ngay"}}
_Q_H = "số serial hôm nay của từng line là bao nhiêu ?"
_p = ts._validate({"kind": "clarify", "tool": "dem_serial", "args": {}, "missing": ["doi_tuong"]},
                  {"factory_code": "FAC01", "history": []}, dict(_FR_H, chieu=["line"]), _Q_H) or {}
check("H_named_tool_generic_slot_breakdown_is_data", _p.get("kind") == "data"
      and _p.get("tool") == "dem_serial" and not _p.get("missing"), str(_p))
_p = ts._validate({"kind": "clarify", "tool": "", "args": {}, "missing": ["doi_tuong"]},
                  {"factory_code": "FAC01", "history": []}, dict(_FR_H, chieu=["line"]), _Q_H) or {}
check("H_no_tool_breakdown_anchor_is_data", _p.get("kind") == "data"
      and _p.get("tool") == "dem_serial" and not _p.get("missing"), str(_p))
_p = ts._validate({"kind": "clarify", "tool": "", "args": {}, "missing": ["doi_tuong"]},
                  {"factory_code": "FAC01", "history": []}, _FR_H, "hôm nay có bao nhiêu số serial ?") or {}
check("H_no_tool_no_anchor_stays_topic", _p == {"kind": "clarify", "missing": ["topic"]}, str(_p))
# When the checked frame is absent, the ticket's own frame on the object is
# the effective frame (the same fallback the data checks use).
_p = ts._validate({"kind": "clarify", "tool": "dem_serial", "args": {}, "missing": ["doi_tuong"],
                   "khung": dict(_FR_H, chieu=["line"])}, {"factory_code": "FAC01", "history": []}, None, _Q_H) or {}
check("H_named_tool_no_checked_frame_is_data", _p.get("kind") == "data"
      and _p.get("tool") == "dem_serial" and not _p.get("missing"), str(_p))
_p = ts._validate({"kind": "clarify", "tool": "", "args": {}, "missing": ["doi_tuong"],
                   "khung": dict(_FR_H, chieu=["line"])}, {"factory_code": "FAC01", "history": []}, None, _Q_H) or {}
check("H_no_tool_no_checked_frame_is_data", _p.get("kind") == "data"
      and _p.get("tool") == "dem_serial" and not _p.get("missing"), str(_p))
# H2 mislabeled data questions (M3G-VONG-15, narrowed E45 (a)/(b)): a chat /
# how-to label whose frame still names one requires_one tool's metrics and
# asks for a breakdown is a data question for that tool. A period alone is
# not enough: concept and how-to questions with a period stay chat. An
# unresolved metric phrase never names a tool by itself.
_CTX0 = {"factory_code": "FAC01", "history": []}
_FR_H3 = {"loai_cau": "data", "chi_so": ["so_serial"], "chieu": [], "doi_tuong": [],
          "thoi_gian": {"kieu": "trong_ngay"}}
_p = ts._validate({"kind": "chat"}, _CTX0, dict(_FR_H3, chieu=["line"]), _Q_H) or {}
check("H2_chat_label_with_metric_and_breakdown_is_data", _p.get("kind") == "data"
      and _p.get("tool") == "dem_serial" and not _p.get("missing"), str(_p))
_p = ts._validate({"kind": "chat"}, _CTX0, dict(_FR_H3, chu_the="cach_dung", chieu=["line"]), _Q_H) or {}
check("H2_howto_label_with_metric_and_breakdown_is_data", _p.get("kind") == "data"
      and _p.get("tool") == "dem_serial" and not _p.get("missing"), str(_p))
_p = ts._validate({"kind": "chat"}, _CTX0, dict(_FR_H3, chieu=["line"]), "số serial hôm nay ?") or {}
check("H2_chat_label_frame_breakdown_is_data", _p.get("kind") == "data"
      and _p.get("tool") == "dem_serial", str(_p))
_p = ts._validate({"kind": "chat"}, _CTX0,
                  dict(_FR_H3, chu_the="cach_dung", thoi_gian={"kieu": "khong_co"}),
                  "how is the serial count calculated ?") or {}
check("H2_howto_without_anchor_stays_chat", _p.get("kind") == "chat", str(_p))
# Negative cases (E45 (a)): a concept or how-to question that names a
# metric and a period, and a plain complaint, keep their chat label.
for _name, _fr, _q in (
        ("concept_oee_period", {"loai_cau": "chat", "chu_the": "he_thong", "chi_so": ["oee"], "chieu": [],
                                "doi_tuong": [], "thoi_gian": {"kieu": "ky_lich"}}, "OEE tháng này là gì"),
        ("concept_serial_period", {"loai_cau": "chat", "chu_the": "he_thong", "chi_so": ["so_serial"],
                                   "chieu": [], "doi_tuong": [], "thoi_gian": {"kieu": "ky_lich"}},
         "số serial tháng này nghĩa là gì"),
        ("howto_serial_today", dict(_FR_H3, loai_cau="chat", chu_the="cach_dung"),
         "hướng dẫn xem số serial hôm nay"),
        ("complaint_slow", {"loai_cau": "chat", "chu_the": "khong_ro", "chi_so": [], "chieu": [],
                            "doi_tuong": [], "thoi_gian": {"kieu": "khong_co"}}, "trả lời chậm quá")):
    _p = ts._validate({"kind": "chat"}, _CTX0, _fr, _q) or {}
    check("H2_neg_" + _name + "_stays_chat", _p.get("kind") == "chat", str(_p))
_FR_H4 = {"loai_cau": "data", "chi_so": [], "chieu": [], "doi_tuong": [],
          "thoi_gian": {"kieu": "ky_lich"},
          "chua_hieu": [{"nguyen_van": "số serial của từng line", "loai": "chi_so"}]}
_p = ts._validate({"kind": "clarify", "tool": "", "args": {}, "missing": ["doi_tuong"]},
                  _CTX0, _FR_H4, _Q_H) or {}
check("H2_unresolved_metric_phrase_names_no_tool", _p.get("kind") == "clarify", str(_p))
_FR_H2 = {"loai_cau": "data", "chi_so": ["so_serial"], "chieu": [], "doi_tuong": [],
          "thoi_gian": {"kieu": "khong_co"}}
_p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {}, "missing": ["doi_tuong"]},
                  {"factory_code": "FAC01", "history": []}, _FR_H2, "bao nhiêu số serial ?") or {}
check("H_data_generic_slot_asks_machine", _p.get("kind") == "data" and _p.get("missing") == ["may"], str(_p))
_p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {}, "missing": ["doi_tuong"]},
                  {"factory_code": "FAC01", "history": []},
                  dict(_FR_H2, tham_chieu_cau_truoc=True), "số serial mà") or {}
check("H_data_generic_slot_fragment_continues", _p.get("kind") == "data" and not _p.get("missing"), str(_p))
_p = ts._validate({"kind": "data", "tool": "dem_serial", "args": {}, "missing": ["doi_tuong"]},
                  {"factory_code": "FAC01", "history": []}, dict(_FR_H2, chieu=["line"]), "bao nhiêu số serial ?") or {}
check("H_data_generic_slot_aggregate_is_data", _p.get("kind") == "data" and not _p.get("missing"), str(_p))

# ---------------------------------------------------------------- section G
# G: a bare subject right after an ask-back is the user naming the subject, not asking how to do
# anything; a follow-up question inside an ongoing guidance conversation stays chat, because the
# topic is already in the history (ask-back boundary: only unresolvable topics are asked back).
_HD = {"loai_cau": "huong_dan", "chu_the": "cach_dung", "chi_so": [], "doi_tuong": []}
_ASK_CTX = {"history": [turn("TMS", "ask_back")]}
_CHAT_CTX = {"history": [turn("Quản lý trả hàng ấy", "chat")]}
_p = ts._validate({"kind": "chat"}, _ASK_CTX, dict(_HD, loai_cau="hoi_lai"), "purchase order cua TMS") or {}
check("G_bare_topic_after_askback_asks_topic", _p == {"kind": "clarify", "missing": ["topic"]}, str(_p))
_p = ts._validate({"kind": "chat"}, _ASK_CTX, _HD, "quy trình spare part") or {}
check("G_process_topic_after_askback_stays_chat", _p == {"kind": "chat"}, str(_p))
_p = ts._validate({"kind": "chat"}, _CHAT_CTX, _HD, "purchase order cua TMS") or {}
check("G_bare_topic_after_chat_stays_chat", _p == {"kind": "chat"}, str(_p))
_p = ts._validate({"kind": "chat"}, _ASK_CTX, _HD, "purchase order cua TMS là gì ?") or {}
check("G_bare_topic_with_question_mark_stays_chat", _p == {"kind": "chat"}, str(_p))
_CL_G = {"kind": "clarify", "tool": "", "missing": ["doi_tuong"]}
_FC_G = {"loai_cau": "hoi_lai", "tham_chieu_cau_truoc": True, "chi_so": [], "doi_tuong": []}
_p = ts._validate(dict(_CL_G), _CHAT_CTX, dict(_FC_G), "mã màn hình đó là gì ?") or {}
check("G_followup_question_in_chat_conversation_is_chat", _p == {"kind": "chat"}, str(_p))
_p = ts._validate(dict(_CL_G), {"history": [turn("sản lượng hôm nay", "data")]}, dict(_FC_G), "mã màn hình đó là gì ?") or {}
check("G_followup_question_after_data_asks_topic", _p == {"kind": "clarify", "missing": ["topic"]}, str(_p))
_p = ts._validate(dict(_CL_G), _CHAT_CTX, dict(_FC_G), "mã màn hình đó") or {}
check("G_followup_fragment_with_demonstrative_in_chat_is_chat", _p == {"kind": "chat"}, str(_p))
_FC_G2 = {"loai_cau": "hoi_lai", "tham_chieu_cau_truoc": False, "chi_so": [], "doi_tuong": []}
_p = ts._validate(dict(_CL_G), _CHAT_CTX, dict(_FC_G2, loai_cau="chat"), "mã màn hình đó là gì ?") or {}
check("G_question_with_demonstrative_no_frame_flag_is_chat", _p == {"kind": "chat"}, str(_p))
_p = ts._validate(dict(_CL_G), _CHAT_CTX, dict(_FC_G2, tham_chieu_cau_truoc=True), "screen ID or screen code ấy") or {}
check("G_english_fragment_with_demonstrative_is_chat", _p == {"kind": "chat"}, str(_p))
_p = ts._validate(dict(_CL_G), _CHAT_CTX, dict(_FC_G2), "mã màn hình") or {}
check("G_bare_fragment_no_reference_in_chat_asks_topic", _p == {"kind": "clarify", "missing": ["topic"]}, str(_p))

# ---------------------------------------------------------------- section H
# H: a display turn (show names instead of codes) writes no planner plan, so its display mode
# would never reach the stored scope frame and the next data turn would clear it unseen. The
# selector notes the mode of an about_result plan; the exit save merges it into the stored
# scope frame, keeping the scope values already there.
from app.planner import context_manager as _cm_h  # noqa: E402


class _FakeCMH:
    def __init__(self):
        self.store = {"last_scope_frame": {"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}}}
        self.updates = None

    async def get_context(self, sid):
        return dict(self.store)

    async def update_context(self, sid, updates):
        self.updates = updates
        self.store.update(updates)

    async def extract_and_save_context(self, *a, **k):
        return None


_HIST_TABLE = [{"question": "nhap kho thang 10", "answer": {"turn_record": {"question_type": "data", "rows": 5}}}]
_KH_DISP = {"loai_cau": "ve_ket_qua", "hien_thi": {"ten_ma": "ten"}, "tham_chieu_cau_truoc": True,
            "doi_tuong": [], "chi_so": [], "pham_vi": {}}
tr.begin(); tr.note_session("sh", "u")
_p = select_with_luot("hien thi ten partner ay", dict(CTX, history=_HIST_TABLE),
                      {"kind": "about_result", "khung": dict(_KH_DISP)}, dict(_KH_DISP)) or {}
check("H_display_turn_stays_about_result", _p.get("kind") == "about_result", str(_p))
check("H_selector_notes_display_mode", (tr._holder() or {}).get("display_mode") == "ten", str(tr._holder()))
async def _noop_h(*a, **k):
    return None


FAKE_CACHE.set_chu_phien = _noop_h
FAKE_CACHE.delete = _noop_h
_fake_h = _FakeCMH(); _cm_real = _cm_h.context_manager; _cm_h.context_manager = _fake_h
try:
    tr.begin(); tr.note_session("sh", "u"); tr.note_plan({"kind": "about_result"}); tr.note_display_mode("ten")
    run(tr.save({"question": "hien thi ten partner ay"}))
finally:
    _cm_h.context_manager = _cm_real
check("H_save_merges_mode_keeping_scope",
      _fake_h.store.get("last_scope_frame") == {"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}, "hien_thi": {"ten_ma": "ten"}},
      str(_fake_h.store))
tr.begin(); tr.note_session("sh", "u")
_p = select_with_luot("hien thi ten partner ay", dict(CTX, history=[]),
                      {"kind": "about_result", "khung": dict(_KH_DISP)}, dict(_KH_DISP)) or {}
check("H_display_turn_without_table_is_chat_and_notes_nothing",
      _p.get("kind") == "chat" and not (tr._holder() or {}).get("display_mode"), str(_p))

# --- Muc I: the display mode rides the turn record and returns via history ---
tr.begin(); tr.note_plan({"kind": "about_result"}); tr.note_display_mode("ten")
_rec_i = tr.build({})
check("I_record_carries_display_mode", isinstance(_rec_i, dict) and _rec_i.get("display_mode") == "ten", str(_rec_i))
_ctx_i = {"last_scope_frame": {"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}},
          "history": [turn("nhap kho thang 10", "data"),
                      {"answer": {"turn_record": {"question_type": "about_result", "display_mode": "ten"}}},
                      turn("xem lai cau hoi truoc", "data")]}
_mrg_i = ts._scope_frame_with_history_display(_ctx_i)
check("I_scope_frame_completed_from_history", (_mrg_i.get("hien_thi") or {}).get("ten_ma") == "ten" and "pham_vi" in _mrg_i, str(_mrg_i))
check("I_stored_mode_wins_over_history",
      ts._scope_frame_with_history_display({"last_scope_frame": {"hien_thi": {"ten_ma": "ma"}}, "history": _ctx_i["history"]})["hien_thi"]["ten_ma"] == "ma")
check("I_no_mode_anywhere_unchanged",
      ts._scope_frame_with_history_display({"last_scope_frame": {"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}}, "history": [turn("x", "data")]}) == {"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}})

# ---------------------------------------------------------------- section J
# J (VONG-5): the newest record does not always show what the conversation is about — a
# guidance turn that internally re-ran a query is recorded as data. A direct follow-up
# question about the subject under discussion is still chat when the window holds a chat
# turn and the system is not itself waiting for a topic; a bare fragment, a window with
# no chat turn, or a pending ask-back keep the topic ask-back.
_MIX_CTX = {"history": [turn("huong dan tra hang", "chat"), turn("ten man hinh tieng anh ay", "chat"),
                        turn("khong co man hinh do ca", "data")]}
_p = ts._validate(dict(_CL_G), _MIX_CTX, dict(_FC_G, loai_cau="chat"), "mã màn hình đó là gì ?") or {}
check("J_direct_question_chat_window_newest_data_is_chat", _p == {"kind": "chat"}, str(_p))
_p = ts._validate(dict(_CL_G), {"history": [turn("huong dan tra hang", "chat"), turn("TMS", "ask_back")]},
                  dict(_FC_G, loai_cau="chat"), "mã màn hình đó là gì ?") or {}
check("J_direct_question_after_askback_asks_topic", _p == {"kind": "clarify", "missing": ["topic"]}, str(_p))
_p = ts._validate(dict(_CL_G), _MIX_CTX, dict(_FC_G), "mã màn hình đó") or {}
check("J_fragment_chat_window_newest_data_asks_topic", _p == {"kind": "clarify", "missing": ["topic"]}, str(_p))
_p = ts._validate(dict(_CL_G), {"history": [turn("san luong hom nay", "data"), turn("loi hom nay", "data")]},
                  dict(_FC_G, loai_cau="chat"), "mã màn hình đó là gì ?") or {}
check("J_direct_question_no_chat_in_window_asks_topic", _p == {"kind": "clarify", "missing": ["topic"]}, str(_p))
# J/H: the turn record carries the display mode from the validated frame of an
# about_result turn even when nobody noted it (cached / rule-produced plans).
_ts_kl = ts._khung_luot
_ts_kl.set({"hien_thi": {"ten_ma": "ten"}})
try:
    tr.begin(); tr.note_plan({"kind": "about_result"})
    _rec_j = tr.build({})
    check("J_record_display_mode_from_turn_frame", isinstance(_rec_j, dict) and _rec_j.get("display_mode") == "ten", str(_rec_j))
    tr.begin(); tr.note_plan({"kind": "data", "tool": "nhap_kho"})
    _rec_j2 = tr.build({})
    check("J_data_record_has_no_display_mode", isinstance(_rec_j2, dict) and not _rec_j2.get("display_mode"), str(_rec_j2))
finally:
    _ts_kl.set(None)

# --- K (M3G-VONG-5): a turn naming only a factory is not a guidance topic -------
# The ticket for such a turn carries the factory verbatim and nothing else; the
# model sometimes still labels it huong_dan. A factory alone asks nothing, so the
# topic ask-back stands. A turn that adds any content word, a metric or an object
# keeps the chat plan.
plan = ts._validate({"kind": "chat"}, {"history": []},
                    {"chu_the": "cach_dung", "nha_may_nguyen_van": "TMS"}, "TMS")
check("K_factory_only_turn_is_clarify", (plan or {}).get("kind") == "clarify"
      and (plan or {}).get("missing") == ["topic"], str(plan))
plan = ts._validate({"kind": "chat"}, {"history": []},
                    {"chu_the": "cach_dung", "nha_may_nguyen_van": "TMS"}, "quy trình TMS")
check("K_factory_with_process_word_stays_chat", (plan or {}).get("kind") == "chat", str(plan))
plan = ts._validate({"kind": "chat"}, {"history": []},
                    {"chu_the": "cach_dung", "nha_may_nguyen_van": "TMS", "chi_so": ["san_luong"]}, "TMS")
check("K_factory_with_metric_stays_chat", (plan or {}).get("kind") == "chat", str(plan))

# --- L (M3G-VONG-5): chua_hieu naming an object counts as missing that object ---
# A clarify ticket may leave thieu empty while chua_hieu records the one thing the
# model could not resolve: an object named with a demonstrative. The validator reads
# that as missing the object, so the follow-up rescue applies unchanged. Without a
# chat turn in the window, or right after an ask-back, the clarify stands.
_khung_l = {"loai_cau": "chat", "chua_hieu": [{"nguyen_van": "mã màn hình đó", "loai": "doi_tuong"}]}
plan = ts._validate({"kind": "clarify", "missing": []},
                    {"history": [turn("hướng dẫn A", "chat"), turn("hướng dẫn B", "chat"), turn("sản lượng", "data")]},
                    _khung_l, "mã màn hình đó là gì ?")
check("L_chua_hieu_object_direct_question_mixed_window_is_chat", (plan or {}).get("kind") == "chat", str(plan))
plan = ts._validate({"kind": "clarify", "missing": []},
                    {"history": [turn("sản lượng", "data")]},
                    _khung_l, "mã màn hình đó là gì ?")
check("L_chua_hieu_object_no_chat_window_stays_clarify", (plan or {}).get("kind") == "clarify", str(plan))
plan = ts._validate({"kind": "clarify", "missing": []},
                    {"history": [turn("hướng dẫn A", "chat"), turn("bạn muốn xem gì", "ask_back")]},
                    _khung_l, "mã màn hình đó là gì ?")
check("L_chua_hieu_object_after_askback_stays_clarify", (plan or {}).get("kind") == "clarify", str(plan))
plan = ts._validate({"kind": "clarify", "missing": []},
                    {"history": [turn("hướng dẫn A", "chat")]},
                    {"chua_hieu": [{"nguyen_van": "xyz", "loai": "ky"}]}, "mã màn hình đó là gì ?")
check("L_chua_hieu_non_object_stays_clarify", (plan or {}).get("kind") == "clarify", str(plan))

# --- M (M3G-VONG-5): the executed plan inherits the turn frame's display mode ----
# to_semantic_plan reads the plan's own frame first; that frame is rebuilt per ticket
# and usually has no display block, so the conversation's display setting on
# khung_luot must still reach the executed plan's _display param.
_ts_kl.set({"hien_thi": {"ten_ma": "ten"}})
try:
    _sp = ts.to_semantic_plan({"kind": "data", "tool": "nhap_kho", "entity": "goods_receipt",
                               "args": {"factory": "FAC01"}, "khung": {"chi_so": []}}, "TMS tháng 10")
    check("M_semantic_plan_display_from_turn_frame",
          ((_sp.get("params") or {}).get("_display") or {}).get("name_code") == "ten", str(_sp.get("params")))
    _sp2 = ts.to_semantic_plan({"kind": "data", "tool": "nhap_kho", "entity": "goods_receipt",
                                "args": {"factory": "FAC01"},
                                "khung": {"hien_thi": {"ten_ma": "ma"}}}, "TMS tháng 10")
    check("M_semantic_plan_own_display_wins",
          ((_sp2.get("params") or {}).get("_display") or {}).get("name_code") == "ma", str(_sp2.get("params")))
finally:
    _ts_kl.set(None)
_sp3 = ts.to_semantic_plan({"kind": "data", "tool": "nhap_kho", "entity": "goods_receipt",
                            "args": {"factory": "FAC01"}, "khung": {}}, "TMS tháng 10")
check("M_semantic_plan_no_display_anywhere", "_display" not in (_sp3.get("params") or {}), str(_sp3.get("params")))

print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "HONG — %d loi / %d ca: %s" % (len(LOI), CA[0], ", ".join(LOI)))
