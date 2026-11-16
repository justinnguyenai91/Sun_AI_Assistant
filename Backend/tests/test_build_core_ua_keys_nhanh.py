# -*- coding: utf-8 -*-
"""Fast user-action key check (KHOAN-SUA-UA-KEYS-TMS-V1): the rewritten _ua_keys_sql must keep the
old result (same mismatch counts, same error text, same samples and order) while the big FULL JOIN
hashes only a narrow (id, digest) pair instead of a materialized pair of whole-row composites.

Pure checks only: no database, no docker, no network. The SQL text is inspected directly and the
result parsing is exercised through _check_user_action with a fake _psql returning hand-written
fixture rows (core-only / raw-only / both / none). Expected error strings below are written out
from the documented error format, not copied from product output.

Run:  python tests/test_build_core_ua_keys_nhanh.py      (from the Backend directory)
"""
import inspect
import io
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402

fails = 0
n_checks = 0


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("FAIL ", name)


# The 10 compared columns as (raw expression, core expression) pairs, in tuple order. The join
# key is the first pair; every pair must feed the per-row digest on BOTH sides, otherwise a
# difference in that column would go unseen.
PAIRS = [("i_user_action_log_id", "src_id"), ("i_start_time_request", "start_time"),
         ("i_action_date::date", "date"), ("i_user_id", "user_id"), ("i_page_id", "page_id"),
         ("i_group_page_id", "group_page_id"), ("i_widget_id", "widget_id"), ("i_method", "method"),
         ("i_action_type", "action_type"), ("i_time_request", "ms")]
ALIASES = ["id", "st", "d", "em", "pg", "gp", "wg", "me", "ac", "ms"]


def sql_shape():
    for factory, mark in (("TMS", None), ("DJVN1", "2026-06-01")):
        for samples in (False, True):
            q = bc._ua_keys_sql(factory, samples=samples)
            tag = "%s samples=%s" % (factory, samples)
            if mark:
                check(tag + ": go-live mark applied by hand on the cast date",
                      "WHERE x.d IS NULL OR x.d >= DATE '%s'" % mark in q)
            else:
                check(tag + ": no go-live filter for a factory without a mark", ">= DATE" not in q)
            check(tag + ": no materialized whole-row composite pair",
                  "AS MATERIALIZED" not in q and " AS cr" not in q and " AS wr" not in q
                  and "IS DISTINCT FROM" not in q)
            check(tag + ": join on key + digest", "FULL JOIN" in q
                  and "ON w.id = c.id AND w.dg = c.dg" in q)
            check(tag + ": one digest per side", q.count("md5(") == 2)
            check(tag + ": all 10 compared columns feed both sides",
                  all(r in q and c in q for r, c in PAIRS))
            if samples:
                check(tag + ": sample display columns are the documented 7, no email",
                      "concat_ws(':', coalesce(id::text, '<NULL>'), coalesce(st::text, '<NULL>'), "
                      "coalesce(d::text, '<NULL>'), coalesce(pg::text, '<NULL>'), "
                      "coalesce(me::text, '<NULL>'), coalesce(ac::text, '<NULL>'), "
                      "coalesce(ms::text, '<NULL>'))" in q)
                check(tag + ": 5 samples per direction, ordered by the sample string",
                      q.count("ORDER BY 1 LIMIT 5") == 2 and "'a|'" in q and "'b|'" in q)
                check(tag + ": full projections keep all 10 aliases on both sides",
                      all(("AS " + a) in q for a in ALIASES))
            else:
                check(tag + ": count form returns only the n|a|b line, no sample text",
                      "'n|'" in q and "concat_ws" not in q)
    src = inspect.getsource(bc._ua_keys_sql)
    shown = re.findall(r"_show_cols\(\"([^\"]*)\"\)", src)
    check("display columns pinned by the error text, email never shown",
          bool(shown) and shown[0].split(", ") == ["id", "st", "d", "pg", "me", "ac", "ms"])
    code = bc._ua_keys_sql.__code__
    check("recompute stays independent of the build-time filter/date/source helpers",
          not {"fact_filter", "_fact_go_live", "go_live_cond", "UA_FILTER", "FACT_DATE",
               "FACT_SOURCE", "load_sql", "SQL_DIR"} & set(code.co_names))
    check("statement timeout is NOT raised", bc.CHECK_STATEMENT_TIMEOUT == "120s")


def parse_cases():
    counts_sql = bc._ua_keys_sql("TMS")
    sample_sql = bc._ua_keys_sql("TMS", samples=True)
    real_psql = bc._psql
    state = {"counts": [], "samples": [], "calls": []}

    def fake(sql, db):
        state["calls"].append(sql)
        if sql == counts_sql:
            return list(state["counts"])
        if sql == sample_sql:
            return list(state["samples"])
        if "count(*) - count(DISTINCT src_id)" in sql:
            return ["0"]
        if "GROUP BY to_char" in sql:
            return []
        if "count(DISTINCT user_id)" in sql:
            return ["3|0"]
        if "date <> (start_time" in sql:
            return ["0"]
        if "i_time_request - extract" in sql:
            return ["0"]
        raise AssertionError("unexpected SQL: " + sql[:80])

    a1 = "11001:2026-06-02 01:02:03:2026-06-02:P1:GET:VIEW:123"
    a2 = "11002:2026-06-02 01:03:04:2026-06-02:P2:POST:EDIT:45"
    b1 = "22001:2026-06-03 02:00:00:2026-06-03:P9:GET:VIEW:7"
    head = ("fact_user_action lech phep tinh lai doc lap "
            "(src_id:start_time:date:page:method:action:ms): ")
    cases = [
        ("no mismatch", ["n|0|0"], [], []),
        ("core only", ["n|2|0"], ["a|" + a1, "a|" + a2],
         [head + "2 dong chi co o core (%s, %s); 0 dong chi co o raw" % (a1, a2)]),
        ("raw only", ["n|0|1"], ["b|" + b1],
         [head + "0 dong chi co o core; 1 dong chi co o raw (%s)" % b1]),
        ("both directions, sample rows returned b-first", ["n|1|1"], ["b|" + b1, "a|" + a1],
         [head + "1 dong chi co o core (%s); 1 dong chi co o raw (%s)" % (a1, b1)]),
    ]
    try:
        bc._psql = fake
        for name, counts, samples, want in cases:
            state["counts"], state["samples"], state["calls"] = counts, samples, []
            stats = {}
            errs = bc._check_user_action("fake_db", set(), stats, "TMS")
            check("parse %s: same error output as the old form" % name, errs == want)
            check("parse %s: key-diff stat" % name,
                  stats.get("ua_key_diff") == tuple(int(x) for x in counts[0].split("|")[1:]))
            check("parse %s: samples fetched only when a count is non-zero" % name,
                  (sample_sql in state["calls"]) == bool(want))
    finally:
        bc._psql = real_psql


sql_shape()
parse_cases()
print("%s \u2014 %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
