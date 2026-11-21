# -*- coding: utf-8 -*-
"""E920 — a requested breakdown the executed plan dropped (s4).

E916 probe on the base: a ticket with chia_theo ['shift'] for ton_kho
(group_by: [] in tools.yaml) loses group_by in tool_selector._validate,
and nothing tells the user the figures came back unsplit. find_mismatches
now reports one 's4' mismatch per dropped dimension when the returned
rows carry no column for it, and fragment renders it in vi/en/ko with the
dimension name from unsupported_reason.label (generic fallback).

Expectations are written from the brief by hand: fake frames / plans /
rows below are invented for this test (no real chat sentence, no product
table copied). The real-path case drives the real ticket chain
(to_legacy_obj -> kiem_khung -> _validate) with fake rows.

Run: python tests/test_e920_dropped_split_note.py (from the Backend directory).
"""
import io
import os
import re
import string
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(TESTS_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.adapters import data_notes  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import reconcile as rc  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.hieu_cau import kiem_khung as kk  # noqa: E402

fails = 0
cases = 0


def check(name, cond, extra=""):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)


def run(frame, plan, rows, covered=(), texts=()):
    data_notes.begin()
    got = rc.reconcile_turn(frame, plan, rows, covered=covered, note_texts=texts)
    return got, data_notes.snapshot()["notes"]


# ---- shared fake turns -------------------------------------------------
SHIFT_FRAME = {"chieu": ["shift"]}
NO_GROUP_PLAN = {"args": {}}
NO_SHIFT_ROWS = [{"material": "MAT-01", "qty": 10}]

# 1. Dropped shift + table without a shift column -> exactly one s4.
got, notes = run(SHIFT_FRAME, NO_GROUP_PLAN, NO_SHIFT_ROWS)
check("dropped shift -> one s4", len(got) == 1 and got[0] == {"loai": "s4", "truong": "chieu", "yeu_cau": "shift"}, str(got))
check("dropped shift -> one note naming the shift (vi)", len(notes) == 1 and "chưa chia theo ca" in notes[0][0], str(notes))

# 2. Fragment renders the dimension name in all three locales (literal
# mismatch, so a find_mismatches failure cannot crash this check).
_S4_SHIFT = {"loai": "s4", "truong": "chieu", "yeu_cau": "shift"}
check("fragment vi names ca", rc.fragment(_S4_SHIFT, "vi") == "Số liệu chưa chia theo ca được", rc.fragment(_S4_SHIFT, "vi"))
check("fragment en names shift", rc.fragment(_S4_SHIFT, "en") == "The figures are not split by shift", rc.fragment(_S4_SHIFT, "en"))
check("fragment ko names shift", rc.fragment(_S4_SHIFT, "ko") == "\uc218\uce58\ub294 \uadfc\ubb34\uc870 \uae30\uc900\uc73c\ub85c \ub098\ub204\uc5b4\uc9c0\uc9c0 \uc54a\uc558\uc2b5\ub2c8\ub2e4", rc.fragment(_S4_SHIFT, "ko"))

# 3. Plan kept group_by (san_luong by shift) -> silent, even with no column.
got, notes = run(SHIFT_FRAME, {"args": {"group_by": ["shift"]}}, NO_SHIFT_ROWS)
check("plan kept group_by -> silent", got == [] and notes == [], str(got))

# 4. Rows carry the shift column -> the table really is split -> silent.
got, notes = run(SHIFT_FRAME, NO_GROUP_PLAN, [{"shift": "A", "qty": 10}, {"shift": "B", "qty": 3}])
check("rows carry shift column -> silent", got == [] and notes == [], str(got))

# 5. Rows carry the shiftCode alias column -> silent too.
got, notes = run(SHIFT_FRAME, NO_GROUP_PLAN, [{"shiftCode": "A", "qty": 10}])
check("rows carry shiftCode column -> silent", got == [] and notes == [], str(got))

# 6. No requested breakdown -> silent.
got, notes = run({"chi_so": ["san_luong"]}, NO_GROUP_PLAN, NO_SHIFT_ROWS)
check("no chieu -> silent", got == [] and notes == [], str(got))

# 7. No rows -> silent (nothing came back to judge the table by).
got, notes = run(SHIFT_FRAME, NO_GROUP_PLAN, [])
check("no rows -> silent", got == [] and notes == [], str(got))

# 8. process vs processType count as one dimension, both directions.
got, notes = run({"chieu": ["processType"]}, {"args": {"group_by": ["process"]}}, NO_SHIFT_ROWS)
check("processType asked, process grouped -> silent", got == [] and notes == [], str(got))
got, notes = run({"chieu": ["process"]}, {"args": {"group_by": ["processType"]}}, NO_SHIFT_ROWS)
check("process asked, processType grouped -> silent", got == [] and notes == [], str(got))

# 9. Two dropped dimensions -> two s4 items, still one note line (GS E817).
got, notes = run({"chieu": ["shift", "line"]}, NO_GROUP_PLAN, NO_SHIFT_ROWS)
check("two dropped dims -> two s4", len(got) == 2 and [g["yeu_cau"] for g in got] == ["shift", "line"], str(got))
check("two dropped dims -> one note naming both", len(notes) == 1 and "ca" in notes[0][0] and "line" in notes[0][0], str(notes))

# 10. Combined with s3 -> still one note line.
got, notes = run({"nha_may_nguyen_van": "nhà máy DJVN", "chieu": ["shift"]},
                  {"session_factory": "FAC01", "filters": {"factoryCode": "FAC01"}},
                  [{"factoryCode": "FAC01", "qty": 5}])
check("s3 + s4 -> two mismatches, one note", len(got) == 2 and {g["loai"] for g in got} == {"s3", "s4"} and len(notes) == 1, str((got, notes)))

# 11. An existing note already states the breakdown was not done -> silent.
got, notes = run(SHIFT_FRAME, NO_GROUP_PLAN, NO_SHIFT_ROWS, covered=("multi_unsupported",))
check("covered multi_unsupported -> silent", got == [] and notes == [], str(got))

# 12. group_by in string form counts as executed.
got, notes = run(SHIFT_FRAME, {"args": {"group_by": "shift"}}, NO_SHIFT_ROWS)
check("string group_by -> silent", got == [] and notes == [], str(got))

# 13. A repeated dimension is reported once.
got, notes = run({"chieu": ["shift", "shift"]}, NO_GROUP_PLAN, NO_SHIFT_ROWS)
check("repeated chieu -> one s4", len(got) == 1 and got[0]["yeu_cau"] == "shift", str(got))

# 14. A malformed chieu shape never breaks the answer.
got, notes = run({"chieu": "shift"}, NO_GROUP_PLAN, NO_SHIFT_ROWS)
check("malformed chieu string -> silent, no crash", got == [] and notes == [], str(got))

# 15. A dimension without a label falls back to the shared generic phrase.
check("fallback vi uses generic phrase", "cách nhóm này" in rc.fragment({"loai": "s4", "truong": "chieu", "yeu_cau": "process"}, "vi"))
check("fallback en uses generic phrase", "this breakdown" in rc.fragment({"loai": "s4", "truong": "chieu", "yeu_cau": "process"}, "en"))
check("fallback ko uses generic phrase", "\uc774 \uae30\uc900" in rc.fragment({"loai": "s4", "truong": "chieu", "yeu_cau": "process"}, "ko"))


# 16. The new vi/en/ko sentences duplicate no existing sentence in
# khung_tra_loi (placeholders unified, punctuation and case stripped).
def _norm(text):
    text = re.sub(r"%\(\w+\)s", "X", str(text))
    text = "".join(c for c in text.lower() if c not in string.punctuation)
    return re.sub(r"\s+", " ", text).strip()


_new = ktl._CAU["lech_chua_chia"]
_dupes = []
for _key, _vals in ktl._CAU.items():
    if _key == "lech_chua_chia" or not isinstance(_vals, tuple):
        continue
    for _i, _sent in enumerate(_new):
        if _i < len(_vals) and _norm(_sent) == _norm(_vals[_i]):
            _dupes.append((_key, _i))
check("new vi/en/ko sentences duplicate none existing", _dupes == [], str(_dupes))


# ---- real path: ticket -> to_legacy_obj -> kiem_khung -> _validate -----
def _real_path(tool):
    ticket = {"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": ["x"],
              "chia_theo": ["shift"], "thoi_gian": {"kieu": "thang", "nguyen_van": "tháng 10/2026"}}
    frame = kk(ta.to_legacy_obj(ticket), "ton kho thang 10 theo ca", {}) or {}
    obj = ta.to_legacy_obj(ticket)
    plan = ts._validate({"kind": "data", "tool": tool, "args": dict(obj.get("args") or {})}, {}, frame)
    return frame, plan


frame, plan = _real_path("ton_kho")
check("real path ton_kho: frame keeps chieu shift, plan drops group_by",
      frame.get("chieu") == ["shift"] and plan is not None and "group_by" not in (plan.get("args") or {}),
      str((frame.get("chieu"), None if plan is None else plan.get("args"))))
got = rc.find_mismatches(frame, plan, NO_SHIFT_ROWS)
check("real path ton_kho: fake rows without shift -> s4", any(g.get("loai") == "s4" and g.get("yeu_cau") == "shift" for g in got), str(got))

frame2, plan2 = _real_path("san_luong")
check("real path san_luong: plan keeps group_by shift",
      plan2 is not None and (plan2.get("args") or {}).get("group_by") == ["shift"],
      str(None if plan2 is None else plan2.get("args")))
got2 = rc.find_mismatches(frame2, plan2, NO_SHIFT_ROWS)
check("real path san_luong: same rows -> no s4", all(g.get("loai") != "s4" for g in got2), str(got2))

print("Passed: %d/%d" % (cases - fails, cases))
sys.exit(1 if fails else 0)
