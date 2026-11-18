# -*- coding: utf-8 -*-
"""E312 ke-thua-chieu: pure merge of follow-up dimensions.

Pure Python, no network / LLM / DB. Cases are hand-written shapes,
not copied from any real chat sentence: each case is a frame dict
with dims + dims_mode + locale, covering every mode (add / replace /
missing) in vi, en and ko.

Run: python tests/test_e312_ke_thua_chieu.py (from Backend).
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

from app.planner.follow_up_dims import merge_follow_up_dims, read_dims_mode  # noqa: E402

FAILS = []
TOTAL = [0]


def check(name, got, want):
    TOTAL[0] += 1
    if got != want:
        FAILS.append("%s: got %r want %r" % (name, got, want))


def merge_from_frames(ticket_frame, screen_frame, allowed):
    """Merge using only the frame dicts, as the caller will do."""
    mode = read_dims_mode(ticket_frame)
    return merge_follow_up_dims(ticket_frame.get("dims"), screen_frame.get("dims"), allowed, mode)


ALLOWED = ["line", "symptom", "shift", "model", "factory", "date", "month"]

# --- frame cases: every mode x vi / en / ko ---------------------------
FRAME_CASES = [
    # add: screen dims kept first, ticket dims appended, cap 2.
    ("add-vi", {"locale": "vi", "dims": ["symptom"], "dims_mode": "add"}, {"dims": ["line"]}, ["line", "symptom"]),
    ("add-en", {"locale": "en", "dims": ["model"], "dims_mode": "add"}, {"dims": ["line"]}, ["line", "model"]),
    ("add-ko", {"locale": "ko", "dims": ["symptom"], "dims_mode": "add"}, {"dims": ["shift"]}, ["shift", "symptom"]),
    # replace: ticket dims verbatim, screen dims dropped.
    ("replace-vi", {"locale": "vi", "dims": ["model"], "dims_mode": "replace"}, {"dims": ["shift"]}, ["model"]),
    ("replace-en", {"locale": "en", "dims": ["symptom"], "dims_mode": "replace"}, {"dims": ["line"]}, ["symptom"]),
    ("replace-ko", {"locale": "ko", "dims": ["factory"], "dims_mode": "replace"}, {"dims": ["line", "date"]}, ["factory"]),
    # missing / empty mode: same as today (ticket verbatim).
    ("empty-vi", {"locale": "vi", "dims": ["symptom"], "dims_mode": ""}, {"dims": ["line"]}, ["symptom"]),
    ("empty-en", {"locale": "en", "dims": ["symptom"]}, {"dims": ["line"]}, ["symptom"]),
    ("empty-ko", {"locale": "ko", "dims": ["model"], "dims_mode": ""}, {"dims": ["shift"]}, ["model"]),
]
for name, ticket_frame, screen_frame, want in FRAME_CASES:
    check(name, merge_from_frames(ticket_frame, screen_frame, ALLOWED), want)

# --- direct merge cases -------------------------------------------------
check("cap-screen-full", merge_follow_up_dims(["symptom"], ["line", "date"], ALLOWED, "add"), ["line", "date"])
check("cap-ticket-fills-one", merge_follow_up_dims(["symptom", "model"], ["line"], ALLOWED, "add"), ["line", "symptom"])
check("drop-screen-not-allowed", merge_follow_up_dims(["symptom"], ["line", "no_such_dim"], ALLOWED, "add"), ["line", "symptom"])
check("drop-ticket-not-allowed", merge_follow_up_dims(["symptom", "no_such_dim"], ["line"], ALLOWED, "add"), ["line", "symptom"])
check("dedup-ticket-on-screen", merge_follow_up_dims(["line", "symptom"], ["line"], ALLOWED, "add"), ["line", "symptom"])
check("add-empty-screen", merge_follow_up_dims(["symptom"], [], ALLOWED, "add"), ["symptom"])
check("add-empty-ticket", merge_follow_up_dims([], ["line"], ALLOWED, "add"), ["line"])
check("add-none-inputs", merge_follow_up_dims(None, None, ALLOWED, "add"), [])
check("add-single-string", merge_follow_up_dims("symptom", "line", ALLOWED, "add"), ["line", "symptom"])
check("replace-keeps-not-allowed", merge_follow_up_dims(["symptom", "no_such_dim"], ["line"], ["line"], "replace"), ["symptom", "no_such_dim"])
check("empty-keeps-verbatim-3", merge_follow_up_dims(["line", "symptom", "model"], ["shift"], ALLOWED, ""), ["line", "symptom", "model"])
check("empty-keeps-verbatim-none-mode", merge_follow_up_dims(["symptom"], ["line"], ALLOWED, None), ["symptom"])
check("time-dim-not-invented", merge_follow_up_dims(["symptom"], ["line"], ALLOWED, "add"), ["line", "symptom"])
check("time-dim-on-screen-kept", merge_follow_up_dims(["symptom"], ["date"], ALLOWED, "add"), ["date", "symptom"])

# --- read_dims_mode cases ----------------------------------------------
check("mode-direct-add", read_dims_mode({"dims_mode": "add"}), "add")
check("mode-direct-replace", read_dims_mode({"dims_mode": "replace"}), "replace")
check("mode-direct-empty", read_dims_mode({"dims_mode": ""}), "")
check("mode-missing", read_dims_mode({}), "")
check("mode-nested-khung", read_dims_mode({"khung": {"dims_mode": "add"}}), "add")
check("mode-invalid", read_dims_mode({"dims_mode": "merge"}), "")
check("mode-whitespace", read_dims_mode({"dims_mode": " add "}), "add")
check("mode-non-string", read_dims_mode({"dims_mode": 1}), "")
check("mode-non-dict", read_dims_mode(None), "")
check("mode-non-dict-list", read_dims_mode(["add"]), "")

# --- source guard: pure module, no regex, no question-field reads ------
with open(os.path.join(BACKEND, "app", "planner", "follow_up_dims.py"), encoding="utf-8") as fh:
    _src = fh.read()
check("src-no-re-import", "import re" not in _src, True)
check("src-no-cau-field", "'cau'" not in _src and '"cau"' not in _src, True)
check("src-no-text-field", "'text'" not in _src and '"text"' not in _src, True)
check("src-no-original-input", "original_input" not in _src, True)

if FAILS:
    print("HONG - %d loi / %d ca" % (len(FAILS), TOTAL[0]))
    for fail in FAILS:
        print("  SAI: " + fail)
else:
    print("DAT - 0 loi / %d ca" % TOTAL[0])
