# -*- coding: utf-8 -*-
"""E312-TS-S1/S3: tool_selector reads meaning from the ticket frame only.

GS E574: every frame in this file is built by the real conversion -- a
new-shape LLM ticket goes through ticket_adapter.to_legacy_obj and then
hieu_cau.kiem_khung(ticket, question, ctx); no checked frame is written
by hand, so a change in the conversion or the checker is seen here.
(The small plan dicts passed to _validate / _reason_about_table are
validator inputs, not frames; where a plan carries a frame it is the
legacy obj's own khung from the same conversion.)

T5 breakdown: only khung.chieu (the checked chia_theo) counts; a
breakdown phrase in the raw question with an empty chieu is NOT a
breakdown, and the same frame with different wording gives the same
plan. T6 micro-gates: fragment / reference / direct-question / bare
topic are read from tham_chieu_cau_truoc and the checked frame's
kind / chu_the (sentence_kind's mapping; hoi_lai has no frame), not
from punctuation, interrogative, demonstrative or how-to words in the
raw question. T2: about_result -> hoi_sau only when the frame states
y_dinh == "tim_nguyen_nhan"; reason words in the raw question alone do
not convert, and a stated intent converts whatever the wording.
GS E567(4): _chieu_top's negation gate is skipped when the turn frame
states sap_xep / chi_so; with no frame it applies exactly as before.
TS-S3 (B): a period-only fragment (checked frame: tham_chieu, a stated
period, no object, no breakdown) right after an ask-back turn whose
record carries a tool continues that tool as a data plan, whichever
kind the model filed it under; without such an ask-back, or with no
stated period, the old chat / clarify outcomes stand.
TS-S3 (C): dem_serial_plan is gone and tools.yaml no longer carries
the dem_serial_loai_tru regex list that only served it.
Invariance is the main criterion: same ticket, reworded question ->
same tool / plan. Zero LLM / MES / DB.
Run: python tests/test_e312_ts_s1.py (from Backend).
Last line "DAT \u2014 0 loi / N ca"."""
import copy
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def _tg(**kw):
    base = {"kieu": "khong_co", "nguyen_van": "", "don_vi": "", "vi_tri": "",
            "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "",
            "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
            "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
            "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""}
    base.update(kw)
    return base


def _tk(**kw):
    base = {"loai_cau": "du_lieu", "cong_cu": "", "chi_so": [], "y_dinh": "",
            "nha_may": "", "nha_may_nguyen_van": "", "thoi_gian": _tg(),
            "doi_tuong": [], "pham_vi": [], "chia_theo": [],
            "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
            "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
            "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
            "tham_chieu": "khong", "thieu": [],
            "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
    base.update(kw)
    return base


def _frame(ticket, cau, ctx=None):
    """The checked frame of a new-shape ticket (GS E574)."""
    return kiem_khung(ta.to_legacy_obj(copy.deepcopy(ticket)), cau, ctx or {})


def _legacy(ticket):
    return ta.to_legacy_obj(copy.deepcopy(ticket))


CTX0 = {"factory_code": "FAC01", "history": []}
_TG_TODAY = _tg(kieu="trong_ngay", nguyen_van="hom nay", vi_tri="nay")
_TG_SHIFT = _tg(kieu="trong_ngay", nguyen_van="tu dau ca toi gjo", vi_tri="nay",
                bat_dau="current_shift", ket_thuc="bay_gio")

# ---------------------------------------------------------------- T5
_FR_T5 = _frame(_tk(cong_cu="dem_serial", chi_so=["so_serial", "so_luot_quet"],
                    chia_theo=["line"], thoi_gian=_TG_TODAY),
                "so serial hom nay cua tung line la bao nhieu ?")
_FR_T5B = _frame(_tk(cong_cu="dem_serial", chi_so=["so_serial", "so_luot_quet"],
                     thoi_gian=_TG_TODAY),
                 "so serial hom nay cua tung line la bao nhieu ?")
check("T5_frame_built_by_checker", isinstance(_FR_T5, dict) and _FR_T5.get("chieu") == ["line"]
      and isinstance(_FR_T5B, dict) and not _FR_T5B.get("chieu"), str((_FR_T5, _FR_T5B)))
# The two direct _aggregate_plan calls isolate the chieu law: their
# tickets state no period, so the factory-wide stated-period rule of
# _aggregate_plan (E40) cannot fire either way.
_FR_T5NP = _frame(_tk(cong_cu="dem_serial", chi_so=["so_serial", "so_luot_quet"],
                      chia_theo=["line"]), "so serial cua tung line la bao nhieu ?")
_FR_T5BNP = _frame(_tk(cong_cu="dem_serial", chi_so=["so_serial", "so_luot_quet"]),
                   "so serial la bao nhieu ?")
check("T5_agg_frame_chieu", ts._aggregate_plan({}, _FR_T5NP, {}, "dem_serial", "plain wording one") is True)
check("T5_agg_no_chieu_worded", ts._aggregate_plan({}, _FR_T5BNP, {}, "dem_serial", "count serials by line please") is False)
check("T5_turn_frame_chieu", ts._turn_breakdown(_FR_T5, "plain wording two") is True)
check("T5_turn_no_chieu_worded", ts._turn_breakdown(_FR_T5B, "serials for each line") is False)
check("T5_turn_no_frame", ts._turn_breakdown(None, "serials by line") is False)

_QS_T5 = ("so serial hom nay cua tung line la bao nhieu ?", "dem so serial hom nay", "serial count today please")
_plans = [ts._validate({"kind": "clarify", "tool": "dem_serial", "args": {}, "missing": ["doi_tuong"]},
                       dict(CTX0), copy.deepcopy(_FR_T5), q) or {} for q in _QS_T5]
check("T5_validate_frame_chieu_is_data", all(p.get("kind") == "data" and p.get("tool") == "dem_serial"
                                             and not p.get("missing") for p in _plans), str(_plans))
check("T5_validate_invariance", _plans[0] == _plans[1] == _plans[2], str(_plans))
_plans_b = [ts._validate({"kind": "clarify", "tool": "dem_serial", "args": {}, "missing": ["doi_tuong"]},
                         dict(CTX0), copy.deepcopy(_FR_T5B), q) or {} for q in _QS_T5]
check("T5_validate_no_chieu_invariance", _plans_b[0] == _plans_b[1] == _plans_b[2], str(_plans_b))
check("T5_validate_no_chieu_not_aggregate", not (all(p.get("kind") == "data" and not p.get("missing") for p in _plans_b)),
      str(_plans_b))
# ---------------------------------------------------------------- T6
_FR_FRAG = _frame(_tk(cong_cu="dem_serial", chi_so=["so_serial"], tham_chieu="cau_truoc",
                      thieu=["doi_tuong"], thoi_gian=_TG_SHIFT), "tu dau ca toi gjo")
_FR_FRAG_OBJ = _frame(_tk(cong_cu="dem_serial", chi_so=["so_serial"], tham_chieu="cau_truoc",
                          doi_tuong=[{"loai": "may", "nguyen_van": "may plasma 1"}],
                          thoi_gian=_TG_SHIFT), "so serial may plasma 1 tu dau ca toi gjo")
_FR_FRAG_NOREF = _frame(_tk(cong_cu="dem_serial", chi_so=["so_serial"],
                            thieu=["doi_tuong"], thoi_gian=_TG_SHIFT), "tu dau ca toi gjo")
check("T6_fragment_ticket", ts._bare_fragment_followup(copy.deepcopy(_FR_FRAG), "what about it ?") is True)
check("T6_fragment_invariance", ts._bare_fragment_followup(copy.deepcopy(_FR_FRAG), "so serial ma")
      == ts._bare_fragment_followup(copy.deepcopy(_FR_FRAG), "how many is that ?") is True)
check("T6_fragment_object_named", ts._bare_fragment_followup(copy.deepcopy(_FR_FRAG_OBJ), "so serial ma") is False)
check("T6_fragment_not_followup", ts._bare_fragment_followup(copy.deepcopy(_FR_FRAG_NOREF), "so serial ma") is False)
check("T6_refers_flag", ts._refers_to_conversation(copy.deepcopy(_FR_FRAG), "plain words only") is True)
check("T6_refers_no_flag_demonstrative", ts._refers_to_conversation(
    copy.deepcopy(_FR_FRAG_NOREF), "cai do ay thi sao") is False)
# Checked frames (hieu_cau.kiem_khung output, probe-verified): a huong_dan
# ticket arrives as kind=chat / chu_the=cach_dung with no loai_cau key; a
# hoi_lai ticket arrives as no frame at all (None).
_HD_FRAME = _frame(_tk(loai_cau="huong_dan"), "quy trinh spare part")
_FR_DATA_KIND = _frame(_tk(cong_cu="dem_serial", chi_so=["so_serial"]), "so serial hom nay")
check("T6_direct_kind", ts._direct_question(copy.deepcopy(_HD_FRAME)) is True)
check("T6_direct_data_kind", ts._direct_question(copy.deepcopy(_FR_DATA_KIND)) is True)
check("T6_direct_askback_no_frame", ts._direct_question(None) is False)
check("T6_direct_no_kind", ts._direct_question({}) is False)


def _turn(qtype):
    return {"question": "x", "answer": {"turn_record": {"question_type": qtype}}}


_ASK_CTX = {"history": [_turn("ask_back")]}
_CHAT_CTX = {"history": [_turn("chat")]}
# A bare subject after an ask-back is filed hoi_lai: no checked frame
# (None) and a clarify plan naming the topic; the ask-back stands.
_p = ts._validate({"kind": "clarify", "missing": ["topic"]}, dict(_ASK_CTX), None, "purchase order cua TMS") or {}
check("T6_bare_topic_after_askback", _p == {"kind": "clarify", "missing": ["topic"]}, str(_p))
# A guidance question right after an ask-back (the four real tickets:
# huong_dan, no reference, no metric/object) is chat, not a bare topic.
_p = ts._validate({"kind": "chat"}, dict(_ASK_CTX), copy.deepcopy(_HD_FRAME), "quy trinh spare part") or {}
check("T6_question_kind_topic_stays_chat", _p == {"kind": "chat"}, str(_p))
_p = ts._validate({"kind": "chat"}, dict(_ASK_CTX), copy.deepcopy(_HD_FRAME), "cach dung chuc nang do") or {}
check("T6_question_kind_invariance", _p == {"kind": "chat"}, str(_p))
_p = ts._validate({"kind": "chat"}, dict(_CHAT_CTX), copy.deepcopy(_HD_FRAME), "quy trinh spare part") or {}
check("T6_question_after_chat_stays_chat", _p == {"kind": "chat"}, str(_p))

_CL_T6 = {"kind": "clarify", "tool": "", "missing": ["doi_tuong"]}
_FR_T6 = _frame(_tk(loai_cau="huong_dan", tham_chieu="cau_truoc"), "quy trinh spare part")
_p = ts._validate(dict(_CL_T6), dict(_CHAT_CTX), copy.deepcopy(_FR_T6), "whatever wording ?") or {}
check("T6_followup_question_in_chat_is_chat", _p == {"kind": "chat"}, str(_p))
_p = ts._validate(dict(_CL_T6), dict(_CHAT_CTX), copy.deepcopy(_HD_FRAME), "whatever wording ?") or {}
check("T6_direct_question_in_chat_is_chat", _p == {"kind": "chat"}, str(_p))
_p = ts._validate(dict(_CL_T6), dict(_CHAT_CTX), None, "ma man hinh do la gi ?") or {}
check("T6_no_flag_no_kind_asks_topic", _p == {"kind": "clarify", "missing": ["topic"]}, str(_p))

# ---------------------------------------------------------------- T2
_TURNS_T2 = [{"question": "loi hom nay", "answer": {"execution_plan": {"turn_record": {
    "question_type": "data", "tool": "loi", "entity": "defect", "factory": "FAC01",
    "period": {"kind": "ky_lich", "from": "2026-11-02", "to": "2026-11-02"}, "rows": 7}}}}]
_CTX_T2 = {"history": _TURNS_T2}


def _about(y_dinh=None):
    leg = _legacy(_tk(loai_cau="ve_ket_qua", y_dinh=y_dinh or ""))
    return {"kind": "about_result", "khung": leg.get("khung") or {}}


_AR_T2 = _about("tim_nguyen_nhan")
_r = ts._reason_about_table(copy.deepcopy(_AR_T2), "tom tat giup minh bang nay", dict(_CTX_T2))
check("T2_intent_converts_without_reason_words", _r.get("tool") == "hoi_sau"
      and _r["args"].get("chi_so") == "loi" and _r["args"].get("factory") == "FAC01", str(_r))
_r2 = ts._reason_about_table(copy.deepcopy(_AR_T2), "ly do Chong day nhieu the ?", dict(_CTX_T2))
check("T2_invariance_wording", _r == _r2, str((_r, _r2)))
_r = ts._reason_about_table(_about(), "ly do Chong day nhieu the ?", dict(_CTX_T2))
check("T2_reason_words_no_intent_kept", _r == _about(), str(_r))
_r = ts._reason_about_table(_about("theo_doi"), "tai sao nhieu the ?", dict(_CTX_T2))
check("T2_other_intent_kept", _r.get("kind") == "about_result" and not _r.get("tool"), str(_r))
_r = ts._reason_about_table({"kind": "chat", "khung": _about("tim_nguyen_nhan")["khung"]}, "x", dict(_CTX_T2))
check("T2_other_kind_kept", _r.get("kind") == "chat", str(_r))
ts._khung_luot.set(_about("tim_nguyen_nhan")["khung"])
try:
    _r = ts._reason_about_table({"kind": "about_result"}, "bang nay sao", dict(_CTX_T2))
    check("T2_intent_from_turn_frame", _r.get("tool") == "hoi_sau", str(_r))
finally:
    ts._khung_luot.set(None)

# ------------------------------------------------------- GS E567(4)
_Q_TOP = "top 3 line output lowest not highest"
_FR_TOP = _frame(_tk(cong_cu="san_luong", chi_so=["actual_production_qty"],
                     sap_xep={"chieu": "tang", "so_luong_nguyen_van": "3"}), _Q_TOP)
_FR_TOP_M = _frame(_tk(cong_cu="san_luong", chi_so=["actual_production_qty"]), _Q_TOP)
ts._khung_luot.set(None)
try:
    _no_frame = ts._chieu_top(_Q_TOP)
    check("E567_no_frame_negation_blocks", _no_frame[2] is True, str(_no_frame))
    ts._khung_luot.set(copy.deepcopy(_FR_TOP))
    _framed = ts._chieu_top(_Q_TOP)
    check("E567_frame_skips_negation_gate", _framed[2] is False, str(_framed))
    ts._khung_luot.set(copy.deepcopy(_FR_TOP_M))
    check("E567_frame_metrics_only_skips", ts._chieu_top(_Q_TOP)[2] is False)
    ts._khung_luot.set(copy.deepcopy(_HD_FRAME))
    check("E567_frame_without_ranking_keeps_gate", ts._chieu_top(_Q_TOP)[2] is True)
finally:
    ts._khung_luot.set(None)

# ------------------------------------------------------- TS-S3 (B)
# The CT1311 shape: the system asked back for a machine of dem_serial
# (the ask-back record carries the tool); the user replies with a
# period-only fragment. Its checked frame (real CT1311-01 ticket fields:
# tham_chieu cau_truoc, a stated trong_ngay period, no object) must
# continue dem_serial as data, not fall to chat -- whichever kind the
# model filed the fragment under (huong_dan frame / clarify, no tool).
def _turn3(qtype, tool=None, missing=None):
    rec = {"question_type": qtype}
    if tool:
        rec["tool"] = tool
    if missing:
        rec["asked_back_missing"] = missing
    return {"question": "x", "answer": {"turn_record": rec}}


_CTX_ASK_DEM = {"factory_code": "FAC01", "history": [_turn3("chat"),
                _turn3("ask_back", "dem_serial", ["may"]), _turn3("data", "san_luong")]}
_CTX_ASK_LAST = {"factory_code": "FAC01", "history": [_turn3("ask_back", "dem_serial", ["may"])]}
_CTX_NO_ASK = {"factory_code": "FAC01", "history": [_turn3("chat"), _turn3("data", "san_luong")]}
_CTX_ASK_NOTOOL = {"factory_code": "FAC01", "history": [_turn3("chat"),
                   _turn3("ask_back", None, ["topic"]), _turn3("data", "san_luong")]}
_FR_PER_HD = _frame(_tk(loai_cau="huong_dan", tham_chieu="cau_truoc",
                        chi_so=["so_serial"], thoi_gian=_TG_SHIFT), "tu dau ca toi gjo")
_FR_PER_NOPER = _frame(_tk(loai_cau="huong_dan", tham_chieu="cau_truoc",
                           chi_so=["so_serial"]), "tu dau ca toi gjo")
_p = ts._validate({"kind": "chat"}, copy.deepcopy(_CTX_ASK_DEM), copy.deepcopy(_FR_PER_HD), "tu dau ca toi gjo") or {}
check("B1_period_fragment_filed_chat_continues_tool", _p.get("kind") == "data" and _p.get("tool") == "dem_serial", str(_p))
_p2 = ts._validate({"kind": "chat"}, copy.deepcopy(_CTX_ASK_DEM), copy.deepcopy(_FR_PER_HD), "ke tu dau ca den bay gio") or {}
check("B1_period_fragment_invariance", _p2 == _p, str((_p, _p2)))
_p = ts._validate({"kind": "clarify", "tool": "", "missing": ["doi_tuong"]}, copy.deepcopy(_CTX_ASK_DEM),
                  copy.deepcopy(_FR_FRAG), "tu dau ca toi gjo") or {}
check("B2_period_fragment_clarify_continues_tool", _p.get("kind") == "data" and _p.get("tool") == "dem_serial", str(_p))
_p = ts._validate({"kind": "chat"}, copy.deepcopy(_CTX_ASK_LAST), copy.deepcopy(_FR_PER_HD), "tu dau ca toi gjo") or {}
check("B3_period_fragment_askback_last_continues", _p.get("kind") == "data" and _p.get("tool") == "dem_serial", str(_p))
_p = ts._validate({"kind": "chat"}, copy.deepcopy(_CTX_NO_ASK), copy.deepcopy(_FR_PER_HD), "tu dau ca toi gjo") or {}
check("B5_period_fragment_no_askback_stays_chat", _p == {"kind": "chat"}, str(_p))
_p = ts._validate({"kind": "chat"}, copy.deepcopy(_CTX_ASK_NOTOOL), copy.deepcopy(_FR_PER_HD), "tu dau ca toi gjo") or {}
check("B6_period_fragment_topic_askback_stays_chat", _p == {"kind": "chat"}, str(_p))
_p = ts._validate({"kind": "chat"}, copy.deepcopy(_CTX_ASK_DEM), copy.deepcopy(_FR_PER_NOPER), "tu dau ca toi gjo") or {}
check("B7_fragment_without_period_stays_chat", _p == {"kind": "chat"}, str(_p))
_p = ts._validate({"kind": "chat"}, copy.deepcopy(_CTX_ASK_DEM), copy.deepcopy(_HD_FRAME), "quy trinh spare part") or {}
check("B8_guidance_after_tool_askback_stays_chat", _p == {"kind": "chat"}, str(_p))
_p = ts._validate({"kind": "chat", "tool": "san_luong"}, copy.deepcopy(_CTX_ASK_DEM),
                  copy.deepcopy(_FR_PER_HD), "tu dau ca toi gjo") or {}
check("B9_fragment_naming_other_tool_stays_chat", _p == {"kind": "chat"}, str(_p))

# ------------------------------------------------------- TS-S3 (C)
check("C1_dem_serial_plan_gone", not hasattr(ts, "dem_serial_plan"))
try:
    import yaml as _yaml
    _tools_doc = _yaml.safe_load(open(os.path.join(BACKEND, "app", "config", "tools.yaml"), encoding="utf-8"))
except Exception:  # noqa: BLE001 - unreadable config -> the key checks fail below
    _tools_doc = {}
check("C2_loai_tru_key_gone", isinstance(_tools_doc, dict) and "dem_serial_loai_tru" not in _tools_doc)
check("C3_scan_count_triggers_kept", isinstance(_tools_doc, dict) and bool(_tools_doc.get("scan_count_triggers"))
      and any(t.get("name") == "dem_serial" for t in (_tools_doc.get("tools") or [])))

print("DAT \u2014 0 loi / %d ca" % CA[0] if not LOI else "HONG \u2014 %d loi / %d ca: %s" % (len(LOI), CA[0], ", ".join(LOI)))
sys.exit(1 if LOI else 0)
