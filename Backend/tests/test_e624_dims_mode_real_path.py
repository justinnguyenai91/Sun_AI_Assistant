# -*- coding: utf-8 -*-
"""E624 dims_mode real path (GS E624): one fake LLM ticket travels the
whole real path, with NO manual re-attach of the mode.

    ticket -> ticket_adapter.to_legacy_obj
           -> hieu_cau.kiem_khung (validated frame)
           -> tool_selector.reconcile_with_text (ctx.last_group_by)
           -> args.group_by

This differs from test_e312_noi_day_dot12, which attaches
frame["dims_mode"] by hand after kiem_khung. Here the mode must ride
the frame on its own: the adapter puts it in khung["dims_mode"] and
kiem_khung must keep it. On the base commit it does NOT: the adapter
carries 'add' but the validated frame drops it, so every 'add' case
lands on the requested dims only ([shift] instead of [line, shift]).
That is the finding of this file, not a test bug: the expectations
come from the brief, and the failing cases are the proof for CAN-S2
(no product code is changed in this round).

Cases are hand-written follow-up phrasings in vi / en / ko, none
copied from any real chat sentence. Previous turn table is by [line]
(ctx last_group_by); the follow-up ticket asks for [shift].

Run: python tests/test_e624_dims_mode_real_path.py (from Backend).
Last line "DAT - 0 loi / N ca" or "HONG - M loi / N ca".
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


def run_path(sentence, follow_up, mode, requested, last_gb):
    """One turn through the real path.

    Returns (adapter_mode, frame_mode, final_group_by, frame). The mode
    is put on the ticket only; nothing is attached to the frame by hand.
    """
    ticket = {"loai_cau": "du_lieu", "cong_cu": "loi", "chi_so": ["defect_count"]}
    if requested:
        ticket["chia_theo"] = list(requested)
    if follow_up:
        ticket["tham_chieu"] = "cau_truoc"
    if mode is not None:
        ticket["dims_mode"] = mode
    obj = ta.to_legacy_obj(ticket)
    adapter_mode = (obj.get("khung") or {}).get("dims_mode")
    frame = kiem_khung(obj, sentence, {})
    if frame is None:
        return adapter_mode, None, None, None
    plan = {"kind": "data", "tool": "loi", "entity": "defect",
            "args": dict(frame.get("args") or {}), "khung": frame}
    out = ts.reconcile_with_text(plan, sentence, {"last_group_by": list(last_gb)})
    return adapter_mode, frame.get("dims_mode"), (out.get("args") or {}).get("group_by"), frame


VI_ADD = "con ca thi sao, tach them ca ra xem"
VI_ADD2 = "vay thi xem them theo ca nua di"
EN_ADD = "break it down by shift as well, please"
EN_PLAIN = "show the same table split by shift too"
KO_ADD = "\uc2dc\ud504\ud2b8\ubcc4\ub85c\ub3c4 \ub098\ub220\uc918"
KO_PLAIN = "\uc2dc\ud504\ud2b8\ubcc4\ub85c\ub3c4 \ubcf4\uc5ec\uc918"

# name, sentence, follow_up, mode, requested, last_gb, want_gb, want_frame_mode
CASES = [
    ("add-vi", VI_ADD, True, "add", ["shift"], ["line"], ["line", "shift"], "add"),
    ("add-en", EN_ADD, True, "add", ["shift"], ["line"], ["line", "shift"], "add"),
    ("add-ko", KO_ADD, True, "add", ["shift"], ["line"], ["line", "shift"], "add"),
    ("add-dedup", VI_ADD2, True, "add", ["line"], ["line"], ["line"], "add"),
    ("replace-vi", VI_ADD, True, "replace", ["shift"], ["line"], ["shift"], "replace"),
    ("empty-vi", VI_ADD2, True, "", ["shift"], ["line"], ["shift"], None),
    ("missing-en", EN_PLAIN, True, None, ["shift"], ["line"], ["shift"], None),
    ("add-first-turn-vi", VI_ADD, False, "add", ["shift"], ["line"], ["shift"], "add"),
    ("add-invalid-dim", VI_ADD2, True, "add", ["no_such_dim"], ["line"], ["line"], "add"),
    ("add-invalid-mode", EN_ADD, True, "merge", ["shift"], ["line"], ["shift"], None),
]
for name, sentence, follow_up, mode, requested, last_gb, want_gb, want_mode in CASES:
    adapter_mode, frame_mode, got, frame = run_path(sentence, follow_up, mode, requested, last_gb)
    print("CASE %s | ticket dims_mode=%r chia=%r tham_chieu=%s | adapter dims_mode=%r | frame dims_mode=%r | group_by=%r"
          % (name, mode, requested, "cau_truoc" if follow_up else None, adapter_mode, frame_mode, got))
    check(name + "-frame", frame is not None, True)
    if frame is not None:
        check(name + "-followup-flag", frame.get("tham_chieu_cau_truoc") is True, follow_up)
        check(name + "-adapter-mode", adapter_mode, (mode.strip().lower() if isinstance(mode, str) and mode.strip().lower() in ("add", "replace") else None))
        check(name + "-frame-mode", frame_mode, want_mode)
        if requested and "no_such_dim" not in requested:
            # A valid requested dim rides frame args; an invalid one is
            # already dropped by kiem_khung validation (args has no group_by).
            check(name + "-frame-gb", (frame.get("args") or {}).get("group_by"), requested)
    check(name, got, want_gb)

# --- dims_mode key exists on the validated frame only for add/replace ---
_dims_key_ok = True
for _mode, _want_key in [("add", True), ("replace", True), ("", False), (None, False), ("merge", False)]:
    _, _, _, _frame = run_path(VI_ADD, True, _mode, ["shift"], ["line"])
    if ("dims_mode" in (_frame or {})) != _want_key:
        _dims_key_ok = False
check("dims-mode-key-only-add-replace", _dims_key_ok, True)

# --- '' / missing / invalid mode behave exactly like the root --------
# Same ticket with no dims_mode key at all must give the same group_by.
for name, sentence, mode, requested in [
        ("empty-vi", VI_ADD2, "", ["shift"]),
        ("missing-en", EN_PLAIN, None, ["shift"]),
        ("add-invalid-mode", EN_ADD, "merge", ["shift"])]:
    _, _, got, _ = run_path(sentence, True, mode, requested, ["line"])
    _, _, base, _ = run_path(sentence, True, None, requested, ["line"])
    check(name + "-same-as-root", got, base)

if FAILS:
    print("HONG - %d loi / %d ca" % (len(FAILS), TOTAL[0]))
    for fail in FAILS:
        print("  SAI: " + fail)
else:
    print("DAT - 0 loi / %d ca" % TOTAL[0])
