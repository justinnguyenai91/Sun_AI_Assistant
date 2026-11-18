# -*- coding: utf-8 -*-
"""E312 dot 12 (GS E603): the follow-up dims merge is wired into
reconcile_with_text.

Every case runs the real path: a hand-written ticket ->
ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung (the validated
frame) -> tool_selector.reconcile_with_text with the previous table's
dimensions in ctx.last_group_by. Sentences are hand-written follow-up
phrasings in vi / en / ko, none copied from any other test.

The dims_mode field rides the validated frame dict (the
follow_up_dims contract: read_dims_mode reads it from the frame);
kiem_khung validates the rest of the frame and does not invent the
mode, so each case attaches the ticket's stated mode to the cleaned
frame before reconciling.

Expectations come from the brief: follow_up + 'add' -> screen dims
first, then the requested ones ([line, symptom]); 'replace' or no
mode -> exactly as the root (requested dims only); 'add' without a
follow-up -> exactly as the root.

Run: python tests/test_e312_noi_day_dot12.py (from Backend).
Last line "DAT - 0 loi / N ca".
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "REDIS_ENABLED": "false"})

from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

FAILS = []
TOTAL = [0]


def check(name, got, want):
    TOTAL[0] += 1
    if got != want:
        FAILS.append("%s: got %r want %r" % (name, got, want))


def run_case(sentence, follow_up, mode, requested, last_gb):
    """One turn through the real frame path; returns the plan group_by."""
    ticket = {"loai_cau": "du_lieu", "cong_cu": "loi", "chi_so": ["defect_count"]}
    if requested:
        ticket["chia_theo"] = list(requested)
    if follow_up:
        ticket["tham_chieu"] = "cau_truoc"
    obj = ta.to_legacy_obj(ticket)
    frame = kiem_khung(obj, sentence, {})
    if frame is None:
        return None, None
    if mode is not None:
        frame["dims_mode"] = mode
    plan = {"kind": "data", "tool": "loi", "entity": "defect",
            "args": dict(frame.get("args") or {}), "khung": frame}
    out = ts.reconcile_with_text(plan, sentence, {"last_group_by": list(last_gb)})
    return frame, (out.get("args") or {}).get("group_by")


VI_ADD = "the con theo trieu chung nua thi sao"
VI_ADD2 = "vay chia them theo trieu chung di"
EN_ADD = "and also split by symptom please"
EN_PLAIN = "show the same table grouped by symptom too"
KO_ADD = "\uc99d\uc0c1\ubcc4\ub85c\ub3c4 \ubcf4\uc5ec\uc918"
KO_PLAIN = "\uc99d\uc0c1\ubcc4\ub85c\ub3c4 \ub098\ub220\uc918"

CASES = [
    # name, sentence, follow_up, mode, requested, last_gb, want
    ("add-vi", VI_ADD, True, "add", ["symptom"], ["line"], ["line", "symptom"]),
    ("add-en", EN_ADD, True, "add", ["symptom"], ["line"], ["line", "symptom"]),
    ("add-ko", KO_ADD, True, "add", ["symptom"], ["line"], ["line", "symptom"]),
    ("add-screen-full", VI_ADD2, True, "add", ["symptom"], ["line", "model"], ["line", "model"]),
    ("add-no-request", EN_PLAIN, True, "add", [], ["line"], ["line"]),
    ("replace-vi", VI_ADD, True, "replace", ["symptom"], ["line"], ["symptom"]),
    ("no-mode-vi", VI_ADD2, True, None, ["symptom"], ["line"], ["symptom"]),
    ("empty-mode-en", EN_ADD, True, "", ["symptom"], ["line"], ["symptom"]),
    ("add-not-followup-vi", VI_ADD, False, "add", ["symptom"], ["line"], ["symptom"]),
    ("add-not-followup-ko", KO_PLAIN, False, "add", ["symptom"], ["line"], ["symptom"]),
]
for name, sentence, follow_up, mode, requested, last_gb, want in CASES:
    frame, got = run_case(sentence, follow_up, mode, requested, last_gb)
    check(name + "-frame", frame is not None, True)
    if frame is not None:
        check(name + "-followup-flag", frame.get("tham_chieu_cau_truoc") is True, follow_up)
        if requested:
            check(name + "-frame-gb", (frame.get("args") or {}).get("group_by"), requested)
    check(name, got, want)

# --- wiring guard: the merge is gated on follow_up + mode 'add' --------
with open(os.path.join(BACKEND, "app", "planner", "tool_selector.py"), encoding="utf-8") as fh:
    _src = fh.read()
check("src-gated-merge", 'follow_up and read_dims_mode(_khung) == "add"' in _src, True)
check("src-merge-call", "merge_follow_up_dims(_req_gb, last_gb, allowed" in _src, True)

if FAILS:
    print("HONG - %d loi / %d ca" % (len(FAILS), TOTAL[0]))
    for fail in FAILS:
        print("  SAI: " + fail)
else:
    print("DAT - 0 loi / %d ca" % TOTAL[0])
