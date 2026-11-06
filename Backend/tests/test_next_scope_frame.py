# -*- coding: utf-8 -*-
"""M3G-VONG-14 (supervisor decision 06/11, BAO-CAO-M3): next_scope_frame.

The law, in the supervisor's words: a display preference the user has stated
(hien_thi: name / code) is kept for the whole conversation until they state
another one; the filter scope (pham_vi) is inherited only per the follow-up
law (E30), i.e. it comes from a data turn's own validated frame. One pure
function computes the stored scope frame after every turn kind:
  data         -> scope from this turn's frame; display from this turn's
                  frame when it states one, otherwise kept from before
  about_result -> scope kept from before; display updated when this turn
                  states one
  chat         -> the stored frame is returned unchanged
  ask_back     -> the stored frame is returned unchanged
Plus the mandated chain data -> about_result (show names) -> data -> data
follow-up, where the display preference must still be there at the end, and
purity: neither argument is mutated. All fixtures below are hand-written
from the law above, not copied from product code.
Run (from Backend): python3 tests/test_next_scope_frame.py
"""
import copy
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false",
                   "MES_FACTORY_DEFAULT_PARAMS": "{}", "DW_READ_ENABLED": "false"})

import logging  # noqa: E402

logging.disable(logging.CRITICAL)

from app.planner.context_manager import next_scope_frame  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:400],))


MUA = {"loai_nhap": {"gia_tri": "mua"}}
SX = {"loai_nhap": {"gia_tri": "san_xuat"}}
TEN = {"ten_ma": "ten"}
MA = {"ten_ma": "ma"}
PREV_FULL = {"pham_vi": MUA, "hien_thi": MA}

# --- data -----------------------------------------------------------------
# A data turn's own scope and display win; verbatim frame text is not stored.
out = next_scope_frame({}, {"pham_vi": {"loai_nhap": {"gia_tri": "mua", "nguyen_van": "mua hang"}},
                            "hien_thi": {"ten_ma": "ten"}}, "data")
check("data_own_scope_and_display", out == {"pham_vi": MUA, "hien_thi": TEN}, out)
# No display stated on a data turn: the scope is replaced, the display kept.
out = next_scope_frame(PREV_FULL, {"pham_vi": SX}, "data")
check("data_replaces_scope_keeps_display", out == {"pham_vi": SX, "hien_thi": MA}, out)
# A display stated on a data turn overrides the kept one.
out = next_scope_frame(PREV_FULL, {"pham_vi": SX, "hien_thi": TEN}, "data")
check("data_new_display_overrides", out == {"pham_vi": SX, "hien_thi": TEN}, out)
# A data turn with no frame at all clears the scope but keeps the display.
out = next_scope_frame(PREV_FULL, {}, "data")
check("data_no_frame_clears_scope_keeps_display", out == {"hien_thi": MA}, out)
# Nothing before, nothing stated: no display appears out of thin air.
out = next_scope_frame({}, {"pham_vi": MUA}, "data")
check("data_no_display_anywhere", out == {"pham_vi": MUA}, out)
# An empty display value on the frame is not a stated preference.
out = next_scope_frame(PREV_FULL, {"pham_vi": SX, "hien_thi": {"ten_ma": ""}}, "data")
check("data_blank_display_keeps_prev", out == {"pham_vi": SX, "hien_thi": MA}, out)
# --- about_result -----------------------------------------------------------
out = next_scope_frame({"pham_vi": MUA}, {"hien_thi": TEN}, "about_result")
check("about_sets_display_keeps_scope", out == {"pham_vi": MUA, "hien_thi": TEN}, out)
out = next_scope_frame(PREV_FULL, {}, "about_result")
check("about_no_display_keeps_all", out == PREV_FULL, out)
out = next_scope_frame(PREV_FULL, {"hien_thi": TEN}, "about_result")
check("about_updates_display_keeps_scope", out == {"pham_vi": MUA, "hien_thi": TEN}, out)
# A scope on an about_result frame never replaces the kept scope.
out = next_scope_frame({"pham_vi": MUA}, {"pham_vi": SX, "hien_thi": TEN}, "about_result")
check("about_ignores_own_scope", out == {"pham_vi": MUA, "hien_thi": TEN}, out)

# --- chat / ask_back ----------------------------------------------------------
out = next_scope_frame(PREV_FULL, {"pham_vi": SX, "hien_thi": TEN}, "chat")
check("chat_unchanged", out == PREV_FULL, out)
out = next_scope_frame(PREV_FULL, {"pham_vi": SX, "hien_thi": TEN}, "ask_back")
check("ask_back_unchanged", out == PREV_FULL, out)

# --- the mandated chain -------------------------------------------------------
s1 = next_scope_frame({}, {"pham_vi": MUA}, "data")
s2 = next_scope_frame(s1, {"hien_thi": TEN}, "about_result")
s3 = next_scope_frame(s2, {"pham_vi": MUA}, "data")
s4 = next_scope_frame(s3, {}, "data")
check("chain_display_survives", s2.get("hien_thi") == TEN and s3.get("hien_thi") == TEN
      and s4.get("hien_thi") == TEN, (s2, s3, s4))
check("chain_last_data_clears_scope_only", "pham_vi" not in s4 and s4.get("hien_thi") == TEN, s4)

# --- purity and bad input -------------------------------------------------------
prev = {"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}, "hien_thi": {"ten_ma": "ma"}}
khung = {"pham_vi": {"loai_nhap": {"gia_tri": "san_xuat"}}, "hien_thi": {"ten_ma": "ten"}}
prev0, khung0 = copy.deepcopy(prev), copy.deepcopy(khung)
for kind in ("data", "about_result", "chat", "ask_back"):
    next_scope_frame(prev, khung, kind)
check("arguments_not_mutated", prev == prev0 and khung == khung0, (prev, khung))
check("bad_input_data", next_scope_frame(None, None, "data") == {}, next_scope_frame(None, None, "data"))
check("bad_input_chat", next_scope_frame(None, None, "chat") == {}, next_scope_frame(None, None, "chat"))
check("bad_input_about_keeps_prev", next_scope_frame(PREV_FULL, None, "about_result") == PREV_FULL,
      next_scope_frame(PREV_FULL, None, "about_result"))

print("DAT — 0 loi / %d ca" % total if not fails else "CO LOI — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
