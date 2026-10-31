# -*- coding: utf-8 -*-
"""B54 round 2: the single choke point for /analyze final blocks.

Run: python tests/test_b54_finalize.py (from the Backend directory).
No LLM / MES calls, no real data; all fixtures are hand-written.

Round 1 put the source guarantee inside build_blocks only. That misses
the except branch of _analyze_chinh (app.py): when build_blocks raises,
the fallback blocks come from bao_dam_khoi_text, which never saw the
guarantee. Round 2 therefore adds finalize_analyze_blocks in
app.response_blocks, which _analyze_chinh calls exactly once, after
both the try and the except branch and after the MUSE-35-G2 table
expansion, and before data_source is popped (so a real origin is kept
when one is available). The helper itself expands first, then applies
the same _ensure_single_source_block guarantee, so expansion can
neither drop a source block nor create a second one, and a number
introduced by an expanded failed-run text is still covered.

A case is numeric when ai.kiem_so reports so_cau > 0 on the visible
answer text, exactly as in test_b54_source_guarantee.py.
"""
import copy
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import kiem_so, khung_tra_loi  # noqa: E402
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
    return [b for b in blocks if isinstance(b, dict) and b.get("type") == "source"]


def make_resp(chat, rows=None, filters=None, ds=None):
    resp = {"decision": {"entity": "production", "mode": "render", "filters": filters or {}},
            "planner_result": {"data": rows if rows is not None else []},
            "chat_text": chat}
    if ds is not None:
        resp["data_source"] = ds
    return resp


NUMERIC_TEXT = {"vi": "San luong 12 cai", "en": "Output is 12 units",
                "ko": "\uc0dd\uc0b70\ub7c9\uc740 12\uac1c\uc785\ub2c8\ub2e4"}
PLAIN_TEXT = {"vi": "Khong co du lieu", "en": "No data available",
              "ko": "\ub370\uc774\ud130\uac00 \uc5c6\uc2b5\ub2c8\ub2e4"}
ROWS = [{"lineCode": "L1", "qty": 5}, {"lineCode": "L2", "qty": 7}]


def except_branch_blocks(chat, locale):
    """Exactly the except branch of _analyze_chinh (app.py): no build_blocks."""
    return rb.bao_dam_khoi_text([], chat, locale)


# PART 1: except branch, numeric and number-free, vi/en/ko.
for loc in ("vi", "en", "ko"):
    resp = make_resp(NUMERIC_TEXT[loc], [], {})
    blocks = rb.finalize_analyze_blocks(copy.deepcopy(resp), except_branch_blocks(NUMERIC_TEXT[loc], loc),
                                        None, loc, None, None)
    src = sources(blocks)
    check("except numeric [%s]: exactly one source" % loc, len(src) == 1)
    if len(src) == 1:
        check("except numeric [%s]: unknown origin and method, nothing invented" % loc,
              src[0].get("origin") is None and "origin" in (src[0].get("unknown") or [])
              and "method" in (src[0].get("unknown") or []))
    check("except numeric [%s]: original text block kept first" % loc,
          blocks and blocks[0].get("type") == "text" and NUMERIC_TEXT[loc] in str(blocks[0].get("content")))
    blocks = rb.finalize_analyze_blocks(copy.deepcopy(resp), except_branch_blocks(PLAIN_TEXT[loc], loc),
                                        None, loc, None, None)
    check("except number-free [%s]: no source" % loc, len(sources(blocks)) == 0)
    check("except number-free [%s]: blocks unchanged" % loc,
          blocks == except_branch_blocks(PLAIN_TEXT[loc], loc))

# PART 2: multi-part expansion (MUSE-35-G2), vi/en/ko.
for loc in ("vi", "en", "ko"):
    resp = make_resp(NUMERIC_TEXT[loc], ROWS, {})
    blocks_in = [{"type": "text", "format": "markdown", "content": NUMERIC_TEXT[loc]},
                 {"type": "table", "rows": ROWS, "columns": ["lineCode", "qty"]},
                 {"type": "link", "url": "/export/last-result.csv"}]
    parts = [{"rows": [{"lineCode": "L1", "qty": 5}]}, {"error": "Run failed"},
             {"rows": [{"lineCode": "L2", "qty": 7}]}]
    blocks = rb.finalize_analyze_blocks(copy.deepcopy(resp), copy.deepcopy(blocks_in), parts, loc, None, None)
    types = [b.get("type") for b in blocks]
    check("multi numeric [%s]: exactly one source" % loc, len(sources(blocks)) == 1)
    check("multi numeric [%s]: table expanded in order, source before link" % loc,
          types == ["text", "table", "text", "table", "source", "link"])
    check("multi numeric [%s]: other blocks kept" % loc,
          blocks[0].get("content") == NUMERIC_TEXT[loc] and blocks[2].get("content") == "Run failed")
    # A number introduced only by an expanded failed-run text is still covered.
    blocks_in2 = [{"type": "text", "format": "markdown", "content": PLAIN_TEXT[loc]},
                  {"type": "table", "rows": ROWS, "columns": ["lineCode", "qty"]}]
    blocks2 = rb.finalize_analyze_blocks(copy.deepcopy(resp), copy.deepcopy(blocks_in2),
                                         [{"error": "12 items failed"}], loc, None, None)
    check("multi error-text numeric [%s]: exactly one source" % loc, len(sources(blocks2)) == 1)
    # Idempotency: a second finalization with no further parts changes nothing.
    once = rb.finalize_analyze_blocks(copy.deepcopy(resp), copy.deepcopy(blocks_in), parts, loc, None, None)
    twice = rb.finalize_analyze_blocks(copy.deepcopy(resp), copy.deepcopy(once), None, loc, None, None)
    check("multi idempotent [%s]: second call same blocks" % loc, twice == once)
    check("multi idempotent [%s]: still one source" % loc, len(sources(twice)) == 1)

# PART 3: non-list blocks and number-free fixed texts need no source.
check("non-list blocks: returned unchanged", rb.finalize_analyze_blocks(make_resp("x"), None, None, "vi", None, None) is None)
for loc in ("vi", "en", "ko"):
    check("fixed internal_error text [%s]: no number" % loc,
          kiem_so.kiem(rb.PUBLIC_ERROR_DETAIL["internal_error"]).get("so_cau", 0) == 0)
    check("fixed dup notice text [%s]: no number" % loc,
          kiem_so.kiem(khung_tra_loi.cau("dup_dang_xu_ly", loc)).get("so_cau", 0) == 0)

# PART 4: wiring in the real _analyze_chinh (app.py, read only). The
# expansion itself moved into the helper, so app.py must show only:
# except branch, then one finalize call, then the data_source pop.
# Inside the helper, expansion must precede the guarantee.
import inspect as _inspect
_here = os.path.dirname(os.path.abspath(__file__))
_app = open(os.path.join(_here, "..", "app", "app.py"), encoding="utf-8").read()
_except = _app.find('bao_dam_khoi_text([], _ct, locale)')
_final = _app.find('finalize_analyze_blocks(payload')
_pop = _app.find('payload.pop("data_source", None)')
check("wiring: except branch exists", _except > 0)
check("wiring: finalize call is after the except branch", _final > _except)
check("wiring: finalize call is before data_source is popped", 0 < _final < _pop)
check("wiring: old expansion assignment is gone from app.py",
      'payload["blocks"] = _new_blocks' not in _app)
_src = _inspect.getsource(rb.finalize_analyze_blocks)
check("wiring: helper expands before it guarantees",
      _src.find("_expand_multi_metric_blocks") < _src.find("_ensure_single_source_block") and
      "_expand_multi_metric_blocks" in _src and "_ensure_single_source_block" in _src)

# PART 5: mutations (must be caught).
def _accept_except_numeric():
    resp = make_resp(NUMERIC_TEXT["vi"], [], {})
    blocks = rb.finalize_analyze_blocks(copy.deepcopy(resp), except_branch_blocks(NUMERIC_TEXT["vi"], "vi"),
                                        None, "vi", None, None)
    return len(sources(blocks)) == 1


def _patch_no_guarantee():
    real = rb._ensure_single_source_block
    rb._ensure_single_source_block = lambda resp, bl, loc, sid, uid: bl
    return lambda: setattr(rb, "_ensure_single_source_block", real)


_old = _patch_no_guarantee()
try:
    check("mutation caught: drop guarantee in finalize", not _accept_except_numeric())
finally:
    _old()
check("mutation removed: acceptance restored", _accept_except_numeric())

print("DAT — 0 loi / %d ca" % total if not fails else "CO LOI — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)

