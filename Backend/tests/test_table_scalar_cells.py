# -*- coding: utf-8 -*-
"""GS E441 hotfix 3: the MES FE went blank (React error #31, "object with keys {CA01,MO01,SA01,RA01}") on an
intraday production answer whose table t1 had a "groups" cell holding a dict and raw column keys as labels.

  G. build_blocks on the intraday row (message 12087 shape) x vi / en / ko: one row per line + a total row, column
     labels from columns.NHAN (Line | Output), only scalar cells; line / model / line+model grouping name the group
     column; group numbers add up to the total.
  L. Safety latch (ensure_scalar_cells) through bao_dam_co_chu and finalize_analyze_blocks: a dict cell of any other
     table becomes text, a list of scalars is joined, a {url} cell of a file column stays, idempotent.
  H. /history of a message stored before the fix (blocks with the dict cell, no turn_record): the reopened message
     carries only scalar cells, at message level and in "response" (no DB change).
  M. Mutations: latch off -> the 12087 blocks keep the dict cell (L/H fail); spreading off -> G fails.
0 real Groq / MES / DB (history through the in-memory harness of test_b106_tester2).
Run: python tests/test_table_scalar_cells.py (from Backend).
"""
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import test_b106_tester2 as T  # noqa: E402  (sets env + fakes, does not run its suite on import)

RB = T.RB
FAILS = []
TOTAL = [0]
QUIET = [False]
SCALAR = (str, int, float, bool, type(None))
GROUPS = {"CA01": 257, "MO01": 310, "SA01": 359, "RA01": 232}
# message 12087 as stored (blocks[1]) before the fix
OLD_TABLE = {"type": "table", "id": "t1", "columns": [
    {"key": "factory", "label": "factory", "type": "text", "align": "left"},
    {"key": "day", "label": "day", "type": "date", "align": "left"},
    {"key": "start", "label": "start", "type": "text", "align": "left"},
    {"key": "end", "label": "end", "type": "text", "align": "left"},
    {"key": "total", "label": "total", "type": "number", "align": "right"},
    {"key": "groups", "label": "groups", "type": "text", "align": "left"}],
    "rows": [{"factory": "TMS", "day": "2026-11-17", "start": "06:00", "end": "10:30", "total": 1158,
              "groups": dict(GROUPS)}], "total_rows": 1}
LABELS = {"vi": ("Line", "Sản lượng", "Tổng"), "en": ("Line", "Output", "Total"),
          "ko": ("라인", "생산량", "합계")}


def check(name, ok, info=None):
    TOTAL[0] += 1
    if not ok:
        FAILS.append(name)
        if not QUIET[0]:
            print("FAIL", name, "" if info is None else repr(info)[:600])
    return ok


def bad_cells(blocks):
    """(block id, column, value type) of every table cell the FE cannot render as text."""
    out = []
    for b in blocks or []:
        if not (isinstance(b, dict) and b.get("type") == "table"):
            continue
        files = {c.get("key") for c in b.get("columns") or [] if c.get("type") == "file"}
        for r in b.get("rows") or []:
            for k, v in r.items():
                if isinstance(v, SCALAR) or (k in files and isinstance(v, dict) and v.get("url")):
                    continue
                out.append((b.get("id"), k, type(v).__name__))
    return out


def intraday_resp(group_by=("line",), groups=None):
    row = {"factory": "TMS", "day": "2026-11-17", "start": "06:00", "end": "10:30", "total": 1158,
           "groups": dict(groups or GROUPS)}
    if group_by is not None:
        row["group_by"] = list(group_by)
    return {"chat_text": "Sản lượng 06:00-10:30: 1158",
            "decision": {"mode": "table", "viz": "table", "target": None, "entity": "production",
                         "filters": {"factoryCode": "TMS", "from": "2026-11-17", "to": "2026-11-17"}},
            "planner_result": {"data": [row], "count": 1}}


def table_of(blocks):
    return next((b for b in blocks if isinstance(b, dict) and b.get("type") == "table"), None)


def suite_g():
    for loc in T.LOCS:
        blocks = RB.bao_dam_co_chu(RB.build_blocks(intraday_resp(), loc), "x", loc)
        t = table_of(blocks)
        if not check("G [%s]: a table block" % loc, t is not None, blocks):
            continue
        check("G [%s]: only scalar cells" % loc, not bad_cells(blocks), bad_cells(blocks))
        lab = {c["key"]: c["label"] for c in t["columns"]}
        check("G [%s]: columns Line | Output in the user's language" % loc,
              lab == {"line": LABELS[loc][0], "actual_production_qty": LABELS[loc][1]}, lab)
        lines = {r.get("line"): r.get("actual_production_qty") for r in t["rows"]}
        check("G [%s]: one row per line + total row" % loc,
              lines == dict(GROUPS, **{LABELS[loc][2]: 1158}) and len(t["rows"]) == 5, t["rows"])
        check("G [%s]: lines add up to the total" % loc, sum(GROUPS.values()) == 1158)
        check("G [%s]: no raw key as label" % loc,
              not any(c["label"] in ("groups", "factory", "day", "start", "end", "total") for c in t["columns"]))
    t = table_of(RB.build_blocks(intraday_resp(("model",), {"M1": 10, "M2": 20}), "vi"))
    check("G model grouping -> modelCode column", t and {c["key"] for c in t["columns"]} == {"modelCode", "actual_production_qty"}, t)
    t = table_of(RB.build_blocks(intraday_resp(("line", "model"), {"L1 / M1": 10}), "en"))
    check("G line+model grouping -> Group column", t and [c["label"] for c in t["columns"]] == ["Group", "Output"], t)
    t = table_of(RB.build_blocks(intraday_resp(None), "vi"))
    check("G row without group_by (stored before) -> line column", t and t["columns"][0]["key"] == "line", t)


def suite_l():
    file_tbl = {"type": "table", "id": "t2", "columns": [
        {"key": "doc", "label": "doc", "type": "file", "align": "left"},
        {"key": "meta", "label": "meta", "type": "text", "align": "left"},
        {"key": "tags", "label": "tags", "type": "list", "align": "left"},
        {"key": "n", "label": "n", "type": "number", "align": "right"}],
        "rows": [{"doc": {"url": "/f/1", "name": "a.pdf"}, "meta": {"a": 1, "b": [2]}, "tags": ["x", "y"], "n": 3}],
        "total_rows": 1}
    for loc in T.LOCS:
        src = [{"type": "text", "format": "markdown", "content": "ok"}, copy.deepcopy(OLD_TABLE), copy.deepcopy(file_tbl)]
        keep = copy.deepcopy(src)
        out = RB.bao_dam_co_chu(src, "ok", loc)
        check("L [%s]: bao_dam_co_chu leaves only scalar cells" % loc, not bad_cells(out), bad_cells(out))
        check("L [%s]: input list not modified" % loc, src == keep)
        t2 = next(b for b in out if b.get("id") == "t2")
        r = t2["rows"][0]
        check("L [%s]: file {url} cell kept" % loc, r["doc"] == {"url": "/f/1", "name": "a.pdf"}, r)
        check("L [%s]: dict cell -> JSON text, column text" % loc,
              r["meta"] == '{"a": 1, "b": [2]}' and next(c for c in t2["columns"] if c["key"] == "meta")["type"] == "text", t2)
        check("L [%s]: list of scalars joined" % loc, r["tags"] == "x, y", r)
        check("L [%s]: scalar cell untouched" % loc, r["n"] == 3)
        check("L [%s]: idempotent" % loc, RB.ensure_scalar_cells(out, loc) == out)
        fin = RB.finalize_analyze_blocks(intraday_resp(), [copy.deepcopy(OLD_TABLE)], None, loc)
        check("L [%s]: finalize_analyze_blocks leaves only scalar cells" % loc, not bad_cells(fin), bad_cells(fin))


def suite_h():
    for loc in T.LOCS:
        sid = T.tin_cu("Sản lượng 06:00-10:30: 1158", {
            "response_version": 2, "request_id": "r12087",
            "blocks": [{"type": "text", "format": "markdown", "content": "Sản lượng: 1158"},
                       copy.deepcopy(OLD_TABLE)], "usage": None}, loc)
        code, hist = T.lich_su(sid)
        items = [m for m in (hist.get("messages") or []) if m.get("role") == "assistant"]
        if not check("H [%s]: /history 200 + 1 assistant message" % loc, code == 200 and len(items) == 1, hist):
            continue
        m = items[0]
        check("H [%s]: message-level blocks only scalar cells" % loc, not bad_cells(m.get("blocks")), bad_cells(m.get("blocks")))
        check("H [%s]: response.blocks only scalar cells" % loc,
              not bad_cells((m.get("response") or {}).get("blocks")))
        t = table_of(m.get("blocks") or [])
        check("H [%s]: old dict cell spread into line rows" % loc,
              t and {r.get("line") for r in t["rows"]} == set(GROUPS) | {LABELS[loc][2]}, t)


def run_all_suites():
    suite_g()
    suite_l()
    suite_h()


def mutation(name, patches):
    saved = {k: getattr(RB, k) for k in patches}
    before = len(FAILS)
    QUIET[0] = True
    for k, v in patches.items():
        setattr(RB, k, v)
    try:
        run_all_suites()
    finally:
        for k, v in saved.items():
            setattr(RB, k, v)
        QUIET[0] = False
    caught = len(FAILS) - before
    del FAILS[before:]
    check("M %s -> suite turns red (%d checks)" % (name, caught), caught > 0)


def main():
    T.cai_gia()
    try:
        run_all_suites()
        n_real = TOTAL[0]
        mutation("latch off", {"ensure_scalar_cells": lambda blocks, locale="vi": blocks})
        mutation("spreading off", {"_display_rows": lambda rows, locale: rows,
                                   "ensure_scalar_cells": lambda blocks, locale="vi": blocks})
        TOTAL[0] = n_real + 2
    finally:
        T.go_gia()
    print("%s — %d loi / %d ca" % ("DAT" if not FAILS else "HONG", len(FAILS), TOTAL[0]))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
