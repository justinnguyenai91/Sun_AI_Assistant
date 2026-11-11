# -*- coding: utf-8 -*-
"""MUSE-E137-B unit tests: polite / undiacritised retry recognition.

Core phrase must match exactly after normalisation (round 2: no fuzzy
matching — one wrong character after diacritic stripping turned ordinary
turns into retries). Expectations are hand-written from the assignment
(E137-B), never copied from product tables or regexes. Pure module only:
no /analyze, no MES, no LLM.
"""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.dw import gio_vn
from app.planner import rerun as rr

fails = []
total = 0


def chk(name, got, want):
    global total
    total += 1
    if got != want:
        fails.append(name)
        print("SAI %s: got=%r want=%r" % (name, got, want))


NOW = datetime(2026, 8, 15, 12, 0, tzinfo=gio_vn.VN)

# gap cases from the assignment (were False before this fix)
for t in ["thử lại được không", "thu lai duoc khong", "bạn chạy lại giúp mình nhé",
          "can you try again please"]:
    chk("rerun-gap-%s" % t, rr.is_rerun(t), True)

# polite wrap, vi / en / ko
for t in ["thử lại nhé", "thử lại nha", "retry please", "please try again",
          "please retry", "làm ơn chạy lại", "bạn ơi thử lại đi", "chạy lại giúp tôi",
          "thử lại cho mình", "thử lại giúp mình", "can you run it again",
          "could you try again please", "제발 다시 해줘", "다시 해줘"]:
    chk("rerun-polite-%s" % t, rr.is_rerun(t), True)

# no diacritics
for t in ["thu lai", "chay lai", "lam lai", "thu lai di", "chay lai di"]:
    chk("rerun-nodiac-%s" % t, rr.is_rerun(t), True)

# round 2: one wrong character on the core phrase is NOT a retry anymore
# (fuzzy matching after diacritic stripping turned ordinary turns into retries)
for t in ["thuw lai", "thử lọi", "thử lạii", "try agaim", "retrry", "try agan"]:
    chk("not-rerun-typo-%s" % t, rr.is_rerun(t), False)

# case / punctuation / extra spaces
for t in ["THỬ LẠI ĐƯỢC KHÔNG?", "Thử lại được không...", "  thử   lại   được   không  ",
          "try again!!", "TRY AGAIN", "Thử lại, được không?"]:
    chk("rerun-form-%s" % t, rr.is_rerun(t), True)

# old core phrases still match
for t in ["thử lại", "thử lại đi", "làm lại", "chạy lại", "chạy lại đi", "try again",
          "try it again", "run it again", "retry", "다시 해주세요", "다시 실행해줘",
          "다시 실행해 주세요"]:
    chk("rerun-core-%s" % t, rr.is_rerun(t), True)

# no core phrase -> not a retry, even with polite parts or the word "try"
for t in ["", "thử cái khác", "thử lại với tháng 8", "thử lại câu kia",
          "thử lại cho tôi câu trước", "cảm ơn", "thử",
          "câu dài chứa chữ thử ở giữa câu hỏi này", "please", "được không",
          "giúp mình", "sản lượng line BA01 tháng 8/2026", "tháng 8"]:
    chk("not-rerun-%s" % t, rr.is_rerun(t), False)

# round 2 (S2 verdict on round 1): near-misses after diacritic stripping
# must NOT be retries — ordinary turns and one-word answers to an ask-back
for t in ["thứ hai", "chạy lâu", "thử cái đi", "làm bài đi", "thế lại", "chạy tại",
          "thu hai", "chay lau", "lại đi", "được không", "bạn ơi",
          "thứ", "ngày", "ca", "BA01", "Monday", "월요일"]:
    chk("not-rerun-v2-%s" % t, rr.is_rerun(t), False)

# config: polite parts are declared in rerun.yaml; no fuzzy matching remains
chk("config-no-fuzzy-key", "fuzzy_ratio_threshold" in rr._load_config(), False)
chk("config-no-difflib", "difflib" in Path(__file__).resolve().parents[1].joinpath(
    "app", "planner", "rerun.py").read_text(encoding="utf-8"), False)
chk("config-prefixes-nonempty", bool(rr._polite_parts("polite_prefixes")), True)
chk("config-suffixes-nonempty", bool(rr._polite_parts("polite_suffixes")), True)
chk("match-diacritics", rr._match_text("Thử Lại!"), "thu lai")
chk("match-korean-kept", rr._match_text("다시 해줘"), "다시 해줘")

# rerun path (pure): a polite retry still resolves to the previous question
entry = rr.record("san luong line BA01 thang 8/2026", NOW)
ctx = {"previous_question": entry}
chk("rerun-target-polite", rr.is_rerun("thu lai duoc khong") and rr.target_question(ctx, None, NOW),
    "san luong line BA01 thang 8/2026")
chk("target-expired-kept", rr.target_question(
    {"previous_question": {"question": "x", "recorded_at": "2020-01-01T00:00:00+07:00"}}, None, NOW), None)

# correction path unchanged: content-bearing text keeps the correction route,
# a polite retry is not a correction
Q = "sản lượng line BA01 tháng 8/2026 của TMS"
chk("correct-with-month", rr.correct_question(Q, "thử lại với tháng 9", NOW),
    "sản lượng line BA01 tháng 9 của TMS")
chk("correct-polite-rerun", rr.correct_question(Q, "thử lại nhé", NOW), None)
chk("correct-polite-rerun-2", rr.correct_question(Q, "thử lại được không", NOW), None)

# app.py wiring (static, pure): a retry turn stores the resolved question as
# the turn question, and the rerun note is attached to the payload once
_root = Path(__file__).resolve().parents[1]
_app = (_root / "app" / "app.py").read_text(encoding="utf-8")
_start = _app.index("if _rerun.is_rerun(user_input):")
_end = _app.index("else:", _start)
chk("app-rerun-saves-target", "_cau_goc_luot = _rerun_target" in _app[_start:_end], True)
chk("app-note-once", _app.count('payload["rerun_note"] = '), 1)
chk("app-note-guarded", 'not payload.get("rerun_note")' in _app, True)

print("DAT — 0 loi / %d ca" % total if not fails else "CO LOI — %d loi / %d ca" % (len(fails), total))
sys.exit(1 if fails else 0)
