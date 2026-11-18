# -*- coding: utf-8 -*-
"""E312-TS-S1: tool_selector reads meaning from the ticket frame only.

T5 breakdown: only khung.chieu (the checked chia_theo) counts; a
breakdown phrase in the raw question with an empty chieu is NOT a
breakdown, and the same frame with different wording gives the same
plan. T6 micro-gates: fragment / reference / direct-question / bare
topic are read from tham_chieu_cau_truoc and loai_cau of the frame, not
from punctuation, interrogative, demonstrative or how-to words in the
raw question. T2: about_result -> hoi_sau only when the frame states
y_dinh == "tim_nguyen_nhan"; reason words in the raw question alone do
not convert, and a stated intent converts whatever the wording.
GS E567(4): _chieu_top's negation gate is skipped when the turn frame
states sap_xep / chi_so; with no frame it applies exactly as before.
Invariance is the main criterion: same ticket, reworded question ->
same tool / plan. Zero LLM / MES / DB: _validate and the helpers are
called directly with hand-written frames.
Run: python tests/test_e312_ts_s1.py (from Backend).
Last line "DAT \u2014 0 loi / N ca"."""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import tool_selector as ts  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


CTX0 = {"factory_code": "FAC01", "history": []}

# ---------------------------------------------------------------- T5
check("T5_agg_frame_chieu", ts._aggregate_plan({}, {"chieu": ["line"]}, {}, "dem_serial", "plain wording one") is True)
check("T5_agg_no_chieu_worded", ts._aggregate_plan({}, {"chieu": []}, {}, "dem_serial", "count serials by line please") is False)
check("T5_turn_frame_chieu", ts._turn_breakdown({"chieu": ["line"]}, "plain wording two") is True)
check("T5_turn_no_chieu_worded", ts._turn_breakdown({"chieu": []}, "serials for each line") is False)
check("T5_turn_no_frame", ts._turn_breakdown(None, "serials by line") is False)

_FR_T5 = {"loai_cau": "data", "chi_so": ["so_serial", "so_luot_quet"], "chieu": ["line"],
          "doi_tuong": [], "thoi_gian": {"kieu": "trong_ngay"}}
_QS_T5 = ("so serial hom nay cua tung line la bao nhieu ?", "dem so serial hom nay", "serial count today please")
_plans = [ts._validate({"kind": "clarify", "tool": "dem_serial", "args": {}, "missing": ["doi_tuong"]},
                       dict(CTX0), dict(_FR_T5), q) or {} for q in _QS_T5]
check("T5_validate_frame_chieu_is_data", all(p.get("kind") == "data" and p.get("tool") == "dem_serial"
                                             and not p.get("missing") for p in _plans), str(_plans))
check("T5_validate_invariance", _plans[0] == _plans[1] == _plans[2], str(_plans))
_FR_T5B = dict(_FR_T5, chieu=[])
_plans_b = [ts._validate({"kind": "clarify", "tool": "dem_serial", "args": {}, "missing": ["doi_tuong"]},
                         dict(CTX0), dict(_FR_T5B), q) or {} for q in _QS_T5]
check("T5_validate_no_chieu_invariance", _plans_b[0] == _plans_b[1] == _plans_b[2], str(_plans_b))
check("T5_validate_no_chieu_not_aggregate", not (all(p.get("kind") == "data" and not p.get("missing") for p in _plans_b)),
      str(_plans_b))
# ---------------------------------------------------------------- T6
_FR_FRAG = {"tham_chieu_cau_truoc": True, "doi_tuong": [], "chieu": []}
check("T6_fragment_ticket", ts._bare_fragment_followup(dict(_FR_FRAG), "what about it ?") is True)
check("T6_fragment_invariance", ts._bare_fragment_followup(dict(_FR_FRAG), "so serial ma")
      == ts._bare_fragment_followup(dict(_FR_FRAG), "how many is that ?") is True)
check("T6_fragment_object_named", ts._bare_fragment_followup(
    dict(_FR_FRAG, doi_tuong=[{"loai": "may", "nguyen_van": "may 1"}]), "so serial ma") is False)
check("T6_fragment_not_followup", ts._bare_fragment_followup(
    dict(_FR_FRAG, tham_chieu_cau_truoc=False), "so serial ma") is False)
check("T6_refers_flag", ts._refers_to_conversation({"tham_chieu_cau_truoc": True}, "plain words only") is True)
check("T6_refers_no_flag_demonstrative", ts._refers_to_conversation(
    {"tham_chieu_cau_truoc": False}, "cai do ay thi sao") is False)
check("T6_direct_kind", ts._direct_question({"loai_cau": "huong_dan"}) is True)
check("T6_direct_askback_kind", ts._direct_question({"loai_cau": "hoi_lai"}) is False)
check("T6_direct_no_kind", ts._direct_question({}) is False)


def _turn(qtype):
    return {"question": "x", "answer": {"turn_record": {"question_type": qtype}}}


_ASK_CTX = {"history": [_turn("ask_back")]}
_CHAT_CTX = {"history": [_turn("chat")]}
_HD_BARE = {"loai_cau": "hoi_lai", "chu_the": "cach_dung", "chi_so": [], "doi_tuong": []}
_p = ts._validate({"kind": "chat"}, dict(_ASK_CTX), dict(_HD_BARE), "purchase order cua TMS") or {}
check("T6_bare_topic_after_askback", _p == {"kind": "clarify", "missing": ["topic"]}, str(_p))
_p = ts._validate({"kind": "chat"}, dict(_ASK_CTX), dict(_HD_BARE, loai_cau="huong_dan"), "quy trinh spare part") or {}
check("T6_question_kind_topic_stays_chat", _p == {"kind": "chat"}, str(_p))
_p = ts._validate({"kind": "chat"}, dict(_CHAT_CTX), dict(_HD_BARE), "purchase order cua TMS") or {}
check("T6_bare_topic_after_chat_stays_chat", _p == {"kind": "chat"}, str(_p))

_CL_T6 = {"kind": "clarify", "tool": "", "missing": ["doi_tuong"]}
_FR_T6 = {"loai_cau": "chat", "tham_chieu_cau_truoc": True, "chi_so": [], "doi_tuong": []}
_p = ts._validate(dict(_CL_T6), dict(_CHAT_CTX), dict(_FR_T6), "whatever wording ?") or {}
check("T6_followup_question_in_chat_is_chat", _p == {"kind": "chat"}, str(_p))
_p = ts._validate(dict(_CL_T6), dict(_CHAT_CTX), dict(_FR_T6, loai_cau="hoi_lai", tham_chieu_cau_truoc=False),
                  "ma man hinh do la gi ?") or {}
check("T6_no_flag_no_kind_asks_topic", _p == {"kind": "clarify", "missing": ["topic"]}, str(_p))

# ---------------------------------------------------------------- T2
_TURNS_T2 = [{"question": "loi hom nay", "answer": {"execution_plan": {"turn_record": {
    "question_type": "data", "tool": "loi", "entity": "defect", "factory": "FAC01",
    "period": {"kind": "ky_lich", "from": "2026-11-02", "to": "2026-11-02"}, "rows": 7}}}}]
_CTX_T2 = {"history": _TURNS_T2}
_AR_T2 = {"kind": "about_result", "khung": {"y_dinh": "tim_nguyen_nhan"}}
_r = ts._reason_about_table(dict(_AR_T2), "tom tat giup minh bang nay", dict(_CTX_T2))
check("T2_intent_converts_without_reason_words", _r.get("tool") == "hoi_sau"
      and _r["args"].get("chi_so") == "loi" and _r["args"].get("factory") == "FAC01", str(_r))
_r2 = ts._reason_about_table(dict(_AR_T2), "ly do Chong day nhieu the ?", dict(_CTX_T2))
check("T2_invariance_wording", _r == _r2, str((_r, _r2)))
_r = ts._reason_about_table({"kind": "about_result"}, "ly do Chong day nhieu the ?", dict(_CTX_T2))
check("T2_reason_words_no_intent_kept", _r == {"kind": "about_result"}, str(_r))
_r = ts._reason_about_table({"kind": "about_result", "khung": {"y_dinh": "theo_doi"}},
                            "tai sao nhieu the ?", dict(_CTX_T2))
check("T2_other_intent_kept", _r.get("kind") == "about_result" and not _r.get("tool"), str(_r))
_r = ts._reason_about_table({"kind": "chat", "khung": {"y_dinh": "tim_nguyen_nhan"}}, "x", dict(_CTX_T2))
check("T2_other_kind_kept", _r.get("kind") == "chat", str(_r))
ts._khung_luot.set({"y_dinh": "tim_nguyen_nhan"})
try:
    _r = ts._reason_about_table({"kind": "about_result"}, "bang nay sao", dict(_CTX_T2))
    check("T2_intent_from_turn_frame", _r.get("tool") == "hoi_sau", str(_r))
finally:
    ts._khung_luot.set(None)

# ------------------------------------------------------- GS E567(4)
_Q_TOP = "top 3 line output lowest not highest"
ts._khung_luot.set(None)
try:
    _no_frame = ts._chieu_top(_Q_TOP)
    check("E567_no_frame_negation_blocks", _no_frame[2] is True, str(_no_frame))
    ts._khung_luot.set({"sap_xep": {"chieu": "tang"}, "chi_so": ["san_luong"]})
    _framed = ts._chieu_top(_Q_TOP)
    check("E567_frame_skips_negation_gate", _framed[2] is False, str(_framed))
    ts._khung_luot.set({"chi_so": ["san_luong"]})
    check("E567_frame_metrics_only_skips", ts._chieu_top(_Q_TOP)[2] is False)
    ts._khung_luot.set({"loai_cau": "data"})
    check("E567_frame_without_ranking_keeps_gate", ts._chieu_top(_Q_TOP)[2] is True)
finally:
    ts._khung_luot.set(None)

print("DAT \u2014 0 loi / %d ca" % CA[0] if not LOI else "HONG \u2014 %d loi / %d ca: %s" % (len(LOI), CA[0], ", ".join(LOI)))
sys.exit(1 if LOI else 0)
