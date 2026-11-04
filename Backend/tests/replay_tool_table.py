# -*- coding: utf-8 -*-
"""Label table for two replay runs, built only on shared functions.

Labels follow the compare order kind -> tool -> period -> factory ->
group_by. The tool key is the entity, never the template id: the same
entity under a different template is accepted as A3 when the question does
not ask for a listing (detail), and needs a human (N3) when either side
asks for a listing. A chat turn on both sides is accepted as A4 with its
entity and plan ignored. group_by is compared only through the shared
normalization (hoi_quy_chat_that._gb via replay_real_turns._gb_key), so a
string and a list with the same value are the same (A1). The factory is
taken from the plan (plan.nha_may via row_fields), never from the session
factory_code of the run row.

Run: python tests/replay_tool_table.py --a run_prod.jsonl --b run_1b.jsonl
"""
import argparse
import csv
import json
import os
import sys

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import replay_real_turns as rr

try:
    import hoi_quy_chat_that as hq
except ImportError:
    hq = None


def tool_key(fields):
    """Tool identity of one side: its entity."""
    return (fields or {}).get("entity")


def _factory(fields):
    value = (fields or {}).get("factory")
    if value is None:
        return None
    if hq is not None and hasattr(hq, "_nha_may"):
        return hq._nha_may(value)
    return str(value).strip().upper()


def label_pair(fa, fb):
    """Label two field dicts from row_fields. Returns label/accept/reason."""
    if fa is None or fb is None:
        return {"label": "not_comparable", "accept": None, "reason": "missing_side"}
    la, lb = fa.get("loai"), fb.get("loai")
    if la == "chat" and lb == "chat":
        return {"label": "same", "accept": "A4", "reason": "chat_both_sides"}
    if la != lb:
        return {"label": "kind_differs", "accept": None, "reason": "loai"}
    if tool_key(fa) != tool_key(fb):
        return {"label": "tool_differs", "accept": None, "reason": "entity"}
    accepts = []
    ta, tb = fa.get("template_id"), fb.get("template_id")
    if ta is not None and tb is not None and ta != tb:
        if fa.get("detail") or fb.get("detail"):
            return {"label": "tool_differs", "accept": "N3", "reason": "template_detail"}
        accepts.append("A3")
    if fa.get("from") != fb.get("from") or fa.get("to") != fb.get("to"):
        return {"label": "period_differs", "accept": None, "reason": "from_to"}
    if _factory(fa) != _factory(fb):
        return {"label": "factory_differs", "accept": None, "reason": "factory"}
    if rr._gb_key(fa.get("group_by")) != rr._gb_key(fb.get("group_by")):
        return {"label": "group_by_differs", "accept": None, "reason": "group_by"}
    if isinstance(fa.get("group_by"), str) != isinstance(fb.get("group_by"), str):
        accepts.append("A1")
    return {"label": "same", "accept": "+".join(accepts) if accepts else None, "reason": "same"}


def label_rows(a_row, b_row):
    """Label two raw run rows through row_fields only."""
    result = label_pair(rr.row_fields(a_row), rr.row_fields(b_row))
    result["key"] = (a_row or b_row or {}).get("key")
    return result


def _rows_by_key(path):
    rows = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                row = json.loads(line)
                rows[str(row.get("key") or "")] = row
    return rows


def build_table(a_path, b_path):
    a_rows, b_rows = _rows_by_key(a_path), _rows_by_key(b_path)
    out = []
    for key in sorted(set(a_rows) | set(b_rows)):
        out.append(label_rows(a_rows.get(key), b_rows.get(key)))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description="Label table for two replay runs.")
    parser.add_argument("--a", required=True)
    parser.add_argument("--b", required=True)
    parser.add_argument("--csv", default=None)
    args = parser.parse_args(argv)
    rows = build_table(args.a, args.b)
    for row in rows:
        print("%s %s %s %s" % (row["key"], row["label"], row["accept"] or "", row["reason"]))
    if args.csv:
        with open(args.csv, "w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=["key", "label", "accept", "reason"])
            writer.writeheader()
            writer.writerows(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
