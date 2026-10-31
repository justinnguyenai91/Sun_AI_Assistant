# -*- coding: utf-8 -*-
"""B54: every numeric final answer carries exactly one source block.

Run: python tests/test_b54_source_guarantee.py (from the Backend directory).
No LLM / MES calls, no real data; all fixtures are hand-written.

The guarantee under test lives in app.response_blocks.build_blocks. A case
is numeric when ai.kiem_so reports so_cau > 0 on the visible answer text.
Dates, years, codes and zero are not numbers, exactly as kiem_so defines
them. Scoped data answers keep the pre-existing B54a1 source branch (rows
plus factory or period) even when their prose has no number; a table alone,
without scope and without numeric prose, keeps the B54a1 no-block condition.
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
    return [b for b in blocks if b.get("type") == "source"]


def make_resp(chat, rows=None, filters=None, entity="production", mode="render", ds=None, **kw):
    decision = {"entity": entity, "mode": mode, "filters": filters if filters is not None else {}}
    resp = {"decision": decision, "planner_result": {"data": rows if rows is not None else []},
            "chat_text": chat}
    if ds is not None:
        resp["data_source"] = ds
    resp.update(kw)
    return resp


FILTERS = {"factoryCode": "FAC01", "from": "2026-09-01", "to": "2026-09-30"}
ROWS = [{"lineCode": "L1", "qty": 5}, {"lineCode": "L2", "qty": 7}]
DS_KHO = {"origins": ["kho"], "snapshot_date": "04/10", "oldest_fetch": None, "truncated": []}
DS_API = {"origins": ["mes_api"], "snapshot_date": None, "oldest_fetch": 1757000000.0, "truncated": []}
NUMERIC_TEXT = {"vi": "San luong 12 cai", "en": "Output is 12 units", "ko": "\uc0dd\uc0b70\ub7c9\uc740 12\uac1c\uc785\ub2c8\ub2e4"}
PLAIN_TEXT = {"vi": "Khong co du lieu", "en": "No data available", "ko": "\ub370\uc774\ud130\uac00 \uc5c6\uc2b5\ub2c8\ub2e4"}


def check_numeric_case(name, resp, locale, expected_origin):
    blocks = rb.build_blocks(copy.deepcopy(resp), locale=locale)
    src = sources(blocks)
    check(name + " [%s]: exactly one source" % locale, len(src) == 1)
    if len(src) == 1:
        check(name + " [%s]: origin matches real source" % locale, src[0].get("origin") == expected_origin)


# PART 1: warehouse table, with and without filters, with kho / API origin.
for loc in ("vi", "en", "ko"):
    check_numeric_case("warehouse rows+filters kho", make_resp(NUMERIC_TEXT[loc], ROWS, FILTERS, ds=DS_KHO), loc, "kho")
    check_numeric_case("warehouse rows+filters api", make_resp(NUMERIC_TEXT[loc], ROWS, FILTERS, ds=DS_API), loc, "mes_api")
    blocks = rb.build_blocks(make_resp(NUMERIC_TEXT[loc], ROWS, {}, ds=DS_KHO), locale=loc)
    src = sources(blocks)
    check("warehouse rows no filters [%s]: exactly one source" % loc, len(src) == 1)
    if len(src) == 1:
        check("warehouse rows no filters [%s]: origin kept, no invented factory" % loc,
              src[0].get("origin") == "kho" and src[0].get("factory") is None)
        check("warehouse rows no filters [%s]: unknown lists factory/period" % loc,
              "factory" in (src[0].get("unknown") or []) and "period" in (src[0].get("unknown") or []))
    check_numeric_case("warehouse rows numeric prose only", make_resp(NUMERIC_TEXT[loc], [], FILTERS), loc, None)

# PART 2: other numeric paths, and number-free paths.
KPI_ROWS = [{"lineCode": "L1", "conclusion": "\u0110\u1ee7"}, {"lineCode": "L2", "conclusion": "Thi\u1ebfu"}]
for loc in ("vi", "en", "ko"):
    blocks = rb.build_blocks(make_resp(PLAIN_TEXT[loc], KPI_ROWS, FILTERS, ds=DS_KHO), locale=loc)
    check("kpi numeric values no prose number [%s]: exactly one source" % loc, len(sources(blocks)) == 1)
    check("kpi numeric values no prose number [%s]: kpi block present" % loc,
          any(b.get("type") == "kpi" for b in blocks))
    check_numeric_case("comparison numeric prose", make_resp(NUMERIC_TEXT[loc], ROWS, FILTERS, ds=DS_API), loc, "mes_api")
    check_numeric_case("calculation no rows", make_resp(NUMERIC_TEXT[loc], [], {}, mode="chat"), loc, None)
    blocks = rb.build_blocks(make_resp(NUMERIC_TEXT[loc], [], {}, mode="chat"), locale=loc)
    src = sources(blocks)
    if len(src) == 1:
        check("calculation no rows [%s]: unknown origin and method, nothing invented" % loc,
              src[0].get("origin") is None and "origin" in (src[0].get("unknown") or [])
              and "method" in (src[0].get("unknown") or []))
    check_numeric_case("scan count no rows", make_resp(NUMERIC_TEXT[loc], [], FILTERS), loc, None)
    check_numeric_case("trace rows no filters", make_resp(NUMERIC_TEXT[loc], ROWS, {}, entity="trace"), loc, None)
    check_numeric_case("table numeric prose-free", make_resp(PLAIN_TEXT[loc], ROWS, FILTERS, ds=DS_KHO), loc, "kho")


def check_no_source(name, resp, locale):
    blocks = rb.build_blocks(copy.deepcopy(resp), locale=locale)
    check(name + " [%s]: no source" % locale, len(sources(blocks)) == 0)


for loc in ("vi", "en", "ko"):
    check_no_source("chat no number", make_resp(PLAIN_TEXT[loc], [], {}, mode="chat"), loc)
    check_no_source("empty rows no number", make_resp(PLAIN_TEXT[loc], [], FILTERS), loc)
    check_no_source("text-only rows no scope no number", make_resp(PLAIN_TEXT[loc], [{"lineCode": "L1", "name": "Alpha"}], {}), loc)
    blocks = rb.build_blocks(make_resp(PLAIN_TEXT[loc], [{"lineCode": "L1", "name": "Alpha"}], FILTERS), locale=loc)
    check("text-only rows scoped keeps old branch source [%s]" % loc, len(sources(blocks)) == 1)
    check_no_source("rows no scope no number (B54a1 preserved)", make_resp(PLAIN_TEXT[loc], ROWS, {"lineCode": "L1"}), loc)
    check_no_source("clarify factory", make_resp(PLAIN_TEXT[loc], needs_factory=True), loc)
    check_no_source("clarify period", make_resp(PLAIN_TEXT[loc], needs_period=True), loc)
    check_no_source("clarify name", make_resp(PLAIN_TEXT[loc], needs_name=True, name_options=[{"label": "A", "value": "A"}]), loc)
    check_no_source("clarify profile", make_resp(PLAIN_TEXT[loc], needs_profile=True, profile_field="factory"), loc)
    for code in ("no_permission", "mes_unreachable", "mes_unauthorized"):
        text = khung_tra_loi.cau_theo_ma(code, loc)
        check_no_source("error %s real text" % code, make_resp(text, error=code), loc)

# PART 3: cross-check against kiem_so itself (no rows, so only the text counts).
INVARIANT_TEXTS = [
    ("12 cai", True), ("tang 5%", True), ("tong 42", True),
    ("Tu 2026-09-01 den 2026-09-30", False), ("ky 25/10/2026", False),
    ("nam 2025", False), ("FC01 loi", False), ("co 0 loi", False),
    ("Khong co du lieu", False),
]
for text, numeric in INVARIANT_TEXTS:
    got = kiem_so.kiem(text).get("so_cau", 0) > 0
    check("kiem_so invariant %r" % text, got == numeric)
    blocks = rb.build_blocks(make_resp(text, [], {}, mode="chat"), locale="vi")
    check("source matches kiem_so %r" % text, (len(sources(blocks)) == 1) == numeric)

# PART 4: order, single-source invariant, data_url, mutations.
blocks = rb.build_blocks(make_resp(NUMERIC_TEXT["vi"], ROWS, FILTERS, ds=DS_KHO), locale="vi")
types = [b.get("type") for b in blocks]
check("order: text before table before source before link",
      types.index("text") < types.index("table") < types.index("source") < types.index("link"))
non_source_before = [b for b in blocks if b.get("type") != "source"]
check("order: removing source keeps other blocks in order",
      [b.get("type") for b in non_source_before] == [t for t in types if t != "source"])
blocks = rb.build_blocks(make_resp(NUMERIC_TEXT["vi"], ROWS, {}, ds=DS_KHO), locale="vi", session_id="s1", user_id="u1")
src = sources(blocks)
check("data_url: new source links session export", len(src) == 1 and src[0].get("data_url") == rb.export_url_for("s1", "u1", "vi"))
base = {"decision": {"entity": "production", "mode": "render", "filters": {}}, "planner_result": {"data": []}, "chat_text": NUMERIC_TEXT["vi"]}
dup = rb.build_blocks(make_resp(NUMERIC_TEXT["vi"], [], {}, mode="chat"), locale="vi")
dup.append({"type": "source", "origin": "kho"})
check("dedupe: two source blocks become one", len([b for b in rb._ensure_single_source_block(base, dup, "vi", None, None) if b.get("type") == "source"]) == 1)


def mutation_caught(name, patch, acceptance):
    old = patch()
    try:
        caught = not acceptance()
    finally:
        old()
    check("mutation caught: " + name, caught)


def _accept_numeric_no_filters():
    blocks = rb.build_blocks(make_resp(NUMERIC_TEXT["vi"], ROWS, {}, ds=DS_KHO), locale="vi")
    src = sources(blocks)
    return len(src) == 1 and src[0].get("origin") == "kho"


def _patch_no_guarantee():
    real = rb._ensure_single_source_block
    rb._ensure_single_source_block = lambda resp, bl, loc, sid, uid: bl
    return lambda: setattr(rb, "_ensure_single_source_block", real)


mutation_caught("drop guarantee", _patch_no_guarantee, _accept_numeric_no_filters)


def _accept_no_number_no_source():
    blocks = rb.build_blocks(make_resp(PLAIN_TEXT["vi"], [], {}, mode="chat"), locale="vi")
    return len(sources(blocks)) == 0


def _patch_always_source():
    real = rb._ensure_single_source_block

    def always(resp, bl, loc, sid, uid):
        out = list(bl)
        if not any(b.get("type") == "source" for b in out):
            out.append({"type": "source", "origin": None})
        return out

    rb._ensure_single_source_block = always
    return lambda: setattr(rb, "_ensure_single_source_block", real)


mutation_caught("source for number-free answer", _patch_always_source, _accept_no_number_no_source)


def _accept_kho_origin():
    blocks = rb.build_blocks(make_resp(NUMERIC_TEXT["vi"], ROWS, FILTERS, ds=DS_KHO), locale="vi")
    src = sources(blocks)
    return len(src) == 1 and src[0].get("origin") == "kho"


def _patch_swap_origin():
    real = rb._source_block

    def swapped(resp, decision, filters, entity, rows):
        out = real(resp, decision, filters, entity, rows)
        if out.get("origin") == "kho":
            out["origin"] = "mes_api"
        elif out.get("origin") == "mes_api":
            out["origin"] = "kho"
        return out

    rb._source_block = swapped
    return lambda: setattr(rb, "_source_block", real)


mutation_caught("swapped kho/api origin", _patch_swap_origin, _accept_kho_origin)

print("DAT — 0 loi / %d ca" % total if not fails else "CO LOI — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
