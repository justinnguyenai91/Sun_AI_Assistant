# -*- coding: utf-8 -*-
"""B54 round 3: clarification answers never carry a source block, and the
source guarantee is independent of a runtime replacement of kiem_so.kiem
(B65-2 tier-7 logging must not change the payload).

Run: python tests/test_b54_vong3.py (from the Backend directory).
No LLM / MES calls, no real data; all fixtures are hand-written.
"""
import copy
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import kiem_so  # noqa: E402
from app import response_blocks as rb  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def sources(blocks):
    return [b for b in blocks if b.get("type") == "source"]


def types(blocks):
    return [b.get("type") for b in blocks]


CLARIFY = {
    "vi": "Chon 12 nha may trong danh sach",
    "en": "Choose 12 factories from the list",
    "ko": "12\uac1c \uacf5\uc7a5\uc5d0\uc11c \uc120\ud0dd",
}
NAME = {
    "vi": "\u201cmain box\u201d \u2192 3\n\u2022 **M00 \u2014 MAIN BOX**\n\u2022 **M01 \u2014 MAIN BOX**",
    "en": "main box corresponds to 3 codes\n\u2022 **M00 \u2014 MAIN BOX**",
    "ko": "main box\ub294 3\uac1c \ucf54\ub4dc\uc5d0 \ud574\ub2f9",
}
NUMERIC = {"vi": "San luong 12 cai", "en": "Output is 12 units", "ko": "\uc0dd\uc0b70\ub7c9\uc740 12\uac1c"}
PLAIN = {"vi": "Khong co du lieu", "en": "No data available", "ko": "\ub370\uc774\ud130\uac00 \uc5c6\uc2b5\ub2c8\ub2e4"}
OPTS = [{"label": "M00 \u2014 MAIN BOX", "value": "M00"}, {"label": "M01 \u2014 MAIN BOX", "value": "M01"}]


def resp(chat, **kw):
    r = {"chat_text": chat, "decision": {"entity": "production", "mode": "render", "filters": {}},
         "planner_result": {"data": []}}
    r.update(kw)
    return r


for loc in ("vi", "en", "ko"):
    for name, kw, text in (("factory", {"needs_factory": True}, CLARIFY[loc]),
                           ("period", {"needs_period": True}, CLARIFY[loc]),
                           ("name", {"needs_name": True, "name_options": OPTS}, NAME[loc]),
                           ("profile", {"needs_profile": True, "profile_field": "factory"}, CLARIFY[loc])):
        check("clarify %s %s: question is numeric per kiem_so" % (name, loc),
              kiem_so.kiem(text).get("so_cau", 0) > 0)
        blocks = rb.build_blocks(copy.deepcopy(resp(text, **kw)), locale=loc)
        check("clarify %s %s: exactly [text, clarify]" % (name, loc), types(blocks) == ["text", "clarify"])
        check("clarify %s %s: no source" % (name, loc), len(sources(blocks)) == 0)
    blocks = rb.finalize_analyze_blocks(resp(CLARIFY[loc], needs_factory=True),
                                        [{"type": "text", "format": "markdown", "content": CLARIFY[loc]},
                                         {"type": "clarify", "field": "factoryCode", "question": CLARIFY[loc], "options": []},
                                         {"type": "source", "origin": "kho"}], None, loc)
    check("clarify finalize %s: pre-existing source dropped" % loc, types(blocks) == ["text", "clarify"])
    blocks = rb.build_blocks(resp(NUMERIC[loc]), locale=loc)
    check("data numeric %s: exactly one source" % loc, len(sources(blocks)) == 1)
    blocks = rb.build_blocks(resp(PLAIN[loc], decision={"entity": "production", "mode": "chat", "filters": {}}), locale=loc)
    check("chat no number %s: no source" % loc, len(sources(blocks)) == 0)

# Mutation: dropping the clarify guard must give a numeric clarification a source block.
_old = rb._is_clarify_answer
try:
    rb._is_clarify_answer = lambda *a: False
    blocks = rb.build_blocks(resp(CLARIFY["vi"], needs_factory=True), locale="vi")
    check("mutation caught: clarify guard removed", len(sources(blocks)) >= 1)
finally:
    rb._is_clarify_answer = _old
check("mutation removed: clarify guard restored", len(sources(rb.build_blocks(resp(CLARIFY["vi"], needs_factory=True), locale="vi"))) == 0)

# B65-2 decoupling: replacing kiem_so.kiem at runtime must not change blocks.
_goc = kiem_so.kiem


def _boom(*a, **k):
    raise RuntimeError("boom")


try:
    kiem_so.kiem = _boom
    blocks = rb.build_blocks(resp(NUMERIC["vi"]), locale="vi")
    check("boom_kiem: numeric answer still has exactly one source", len(sources(blocks)) == 1)
    blocks = rb.build_blocks(resp(CLARIFY["vi"], needs_factory=True), locale="vi")
    check("boom_kiem: clarification still has no source", len(sources(blocks)) == 0)
finally:
    kiem_so.kiem = _goc

print("DAT — 0 loi / %d ca" % total if not fails else "CO LOI — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
