# -*- coding: utf-8 -*-
"""KHOAN-L5-HOI-LAI-NUOT-CAU-MOI-V1: a pending ask-back must not swallow a new question.

Unit level only (ask_back_reply.compose, no LLM / MES / DB): the history
carries one same-day ask-back turn and the current turn is described
only by its structured frame (metrics, object kinds, period phrase,
reference flag), exactly what app.py hands compose in production.
Cases:
  A  new question after a period ask-back (maintenance content, a
     different object, no reference to the previous question) -> the
     reply is about the new turn, never the old question;
  A2 new question whose frame carries its own metric after an
     ask-back for another tool -> same;
  B  a continuation that still misses the asked slot (bare frame, or
     an unparsed period phrase) -> the old remind, unchanged;
  C  the catalogue case: the user supplies the asked topic (a machine
     object) after a topic ask-back -> no remind, no 'still needs the
     topic', the reply is about this turn (its factory);
  D  A and B in English and Korean;
  E  frame None / broken history -> the previous behaviour, no crash;
  F  a station object supplied for a machine ask-back keeps the
     not-found sentence about this turn's phrase.
Expectations come from the task brief, not from product tables: the
old question text must be absent for a new question and present for a
continuation; missing-slot labels are read from the shared
answer-frame source instead of being copied here.
Run: python tests/test_l5_ask_back_new_question.py (from Backend).
Last line "DAT - 0 loi / N ca"."""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-l5", "REDIS_ENABLED": "false",
    "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "GROQ_API_KEYS": "gsk_fake_l5",
})

from app.planner import ask_back_reply as abr  # noqa: E402
from app.planner import turn_record as tr  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


TODAY = tr.today_vn()
OLD_Q = "ty le loi theo line cung ky"


def turn(question, qtype, missing=None, tool=None, day=TODAY):
    rec = {"question_type": qtype, "day": day}
    if missing is not None:
        rec["asked_back_missing"] = missing
    if tool is not None:
        rec["tool"] = tool
    return {"question": question, "answer": {"turn_record": rec}}


def period_history():
    return [turn(OLD_Q, "ask_back", missing=["period"], tool="loi")]

# A: new maintenance question after the period ask-back of the defect question
FRAME_NEW = {
    "tham_chieu_cau_truoc": False,
    "doi_tuong": [{"nguyen_van": "PM Content", "loai": "noi_dung"}],
    "chua_hieu": [{"nguyen_van": "PM Content", "loai": "doi_tuong"}],
}
txt = abr.compose("vi", FRAME_NEW, period_history())
check("A_new_question_no_old_question", OLD_Q not in txt, txt)
check("A_new_question_about_current_turn", "PM Content" in txt, txt)
check("A_new_question_no_old_missing", ktl.cau("ask_back_thieu_period", "vi") not in txt, txt)

# A2: the new frame carries its own metric, unrelated to the asked slot
FRAME_METRIC = {"tham_chieu_cau_truoc": False, "chi_so": ["oee"], "nha_may_nguyen_van": "DJVN"}
txt = abr.compose("vi", FRAME_METRIC, period_history())
check("A2_metric_new_question_no_old", OLD_Q not in txt and "DJVN" in txt, txt)

# B: continuation, still missing the period -> the old remind, unchanged
FRAME_BARE = {"chua_hieu": [{"nguyen_van": "cung ky", "loai": "ky"}]}
txt = abr.compose("vi", FRAME_BARE, period_history())
check("B_continuation_reminds_old", OLD_Q in txt and ktl.cau("ask_back_thieu_period", "vi") in txt, txt)
txt = abr.compose("vi", {}, period_history())
check("B_empty_frame_reminds_old", OLD_Q in txt, txt)
# B2: a factory phrase alone is context, not a new topic
txt = abr.compose("vi", {"nha_may_nguyen_van": "DJVN"}, period_history())
check("B_factory_only_reminds_old", OLD_Q in txt, txt)

# C: the asked topic is supplied by this turn (machine list) -> no remind
TOPIC_Q = "cho minh xem so lieu hom nay"
FRAME_TOPIC = {
    "tham_chieu_cau_truoc": True,
    "doi_tuong": [{"nguyen_van": "danh sach", "loai": "may"}],
    "nha_may_nguyen_van": "DJVN",
}
txt = abr.compose("vi", FRAME_TOPIC, [turn(TOPIC_Q, "ask_back", missing=["topic"])])
check("C_topic_supplied_no_old_question", TOPIC_Q not in txt, txt)
check("C_topic_supplied_no_still_needs_topic", ktl.cau("ask_back_thieu_topic", "vi") not in txt, txt)
check("C_topic_supplied_about_current_turn", "DJVN" in txt, txt)

# D: English and Korean
txt = abr.compose("en", FRAME_NEW, period_history())
check("D_en_new_question", OLD_Q not in txt and "PM Content" in txt, txt)
txt = abr.compose("en", FRAME_BARE, period_history())
check("D_en_continuation", OLD_Q in txt and ktl.cau("ask_back_thieu_period", "en") in txt, txt)
txt = abr.compose("ko", FRAME_NEW, period_history())
check("D_ko_new_question", OLD_Q not in txt and "PM Content" in txt, txt)
txt = abr.compose("ko", FRAME_BARE, period_history())
check("D_ko_continuation", OLD_Q in txt and ktl.cau("ask_back_thieu_period", "ko") in txt, txt)

# E: no frame / broken history -> previous behaviour, no crash
txt = abr.compose("vi", None, period_history())
check("E_no_frame_reminds_old", OLD_Q in txt, txt)
txt = abr.compose("vi", FRAME_NEW, [{"question": 123}, "junk", None])
check("E_broken_history_no_crash", isinstance(txt, str) and bool(txt) and "PM Content" in txt, txt)
txt = abr.compose("vi", FRAME_NEW, None)
check("E_no_history_about_current_turn", "PM Content" in txt, txt)
txt = abr.compose("vi", None, None)
check("E_nothing_open_ask", txt == ktl.cau("ask_back_mo", "vi"), txt)

# F: a station supplied for a machine ask-back keeps the not-found sentence
STATION_Q = "dem serial tram ZZQ-9 hom nay"
txt = abr.compose("vi", {"doi_tuong": [{"loai": "tram", "nguyen_van": "tram ZZQ-9"}]},
                  [turn(STATION_Q, "ask_back", missing=["may"])])
check("F_station_not_found_kept", ktl.cau("ask_back_khong_tim_thay", "vi", cum="tram ZZQ-9") in txt, txt)

print("DAT - 0 loi / %d ca" % CA[0] if not LOI else "CO LOI - %d loi / %d ca: %s" % (len(LOI), CA[0], LOI))
