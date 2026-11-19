# UA-KEYS rewrite proposals -- KHOAN-UA-KEYS-KHOANH-V1-L2 (read-only lane).
# Drop-in replacements for build_core._ua_keys_sql(factory) in the fix round.
# This file changes nothing by itself; the fix round copies one function over
# _ua_keys_sql and extends test_build_core.py with the probe cases below.
# All code and comments are in English, as required by the brief.
#
# Cost picture (EXPLAIN, docs/phien/UA-KEYS-EXPLAIN-1711-TMS.txt, no ANALYZE):
#   Append total ............ cost 3232489..4080536, 13.8M rows per side
#   Hash Full Join .......... cost 660229..2372186, rows 13764843, width 66
#   Seq Scan raw ............ cost 0..858167, rows 13812778
#   Seq Scan core ........... cost 0..352221, rows 13833320
#   CTE Scan on j (a) ....... cost 0..275296, rows 6882422, width 3133
#   CTE Scan on j (b) ....... cost 0..275296, rows 6882422, width 3133
#   count(a) + count(b) ..... cost 154854 x 2 (each rescans a/b)
#   Sort + sample (a) ....... cost 424023..441229, rows 6882422
#   Sort + sample (b) ....... cost 424023..441229, rows 6882422
# The 6.88M-row figures are planner estimates (it guesses the DISTINCT filter
# passes half the join); the true diff on healthy data is ~0, so the CTE scans
# and sorts are cheap at runtime and the 424k sort costs overstate the waste.
# What is certain from the plan shape: every input row builds a whole-row ROW()
# composite on both sides, j carries two whole-row composites (cr, wr), and
# (cr).* / (wr).* expand them back on every scan (width 3133 vs join width 66).
# The join itself was 38 s at 11.6M rows (docstring); at 13.8M rows the job runs
# 55-106 s and times out at 120 s, so the growth is superlinear -- the likely
# cause is the 13.8M-row hash table spilling out of work_mem, which only
# EXPLAIN ANALYZE (or a timed run) on the real-size copy can confirm.
# P1 removes the composites; P2 also narrows the per-pair comparison to one
# 16-byte fingerprint. Neither raises the timeout nor adds an index (GS E530).
# A session-local SET LOCAL work_mem (e.g. '1GB') for the check session only is
# a third, config-only lever if S2 confirms a spill; it is not proposed here
# because it changes session settings and needs a GS decision (see CAN-S2).


def _ua_keys_sql_p1(factory: str) -> str:
    """Proposal 1 (exact): same output as _ua_keys_sql, byte for byte.

    Same FULL JOIN on id (pair multiplicity preserved, so duplicate keys count
    exactly as before), same since filter on the raw side only, same 'n|a|b'
    format and same ORDER BY 1 LIMIT 5 samples. Differences from the original:
      - j materializes only the differing pairs, as plain scalar columns
        (id/st/d/pg/me/ac/ms per side) instead of two whole-row composites
        (cr, wr); a/b read those scalars, no (cr).* expansion.
      - the row comparison is per column: (c.st, c.d, c.em, c.pg, c.gp, c.wg,
        c.me, c.ac, c.ms) IS DISTINCT FROM (w.st, ...). For a matched pair the
        id is equal by the join key and h is true on both sides, so comparing
        the other 9 payload columns is exactly (c.*) IS DISTINCT FROM (w.*).
        NULL ids never join (NULL = NULL is not true), so NULL-id rows stay
        one-sided on both sides, as before. Unmatched rows pass via h IS NULL.
      - em/gp/wg stay compared but not displayed, so the display columns and
        the test pin (no em in the shown columns) are unchanged.
    """
    d = go_live_date(factory)
    since = ("WHERE x.d IS NULL OR x.d >= DATE %s" % lr._lit(d)) if d else ""
    return (
        "WITH r AS (SELECT i_user_action_log_id AS id, i_start_time_request AS st, i_action_date::date AS d, "
        "i_user_id AS em, i_page_id AS pg, i_group_page_id AS gp, i_widget_id AS wg, i_method AS me, "
        "i_action_type AS ac, i_time_request AS ms, true AS h FROM public.t_user_action_log), "
        "w AS (SELECT x.* FROM r x {since}), "
        "c AS (SELECT src_id AS id, start_time AS st, date AS d, user_id AS em, page_id AS pg, "
        "group_page_id AS gp, widget_id AS wg, method AS me, action_type AS ac, ms, true AS h FROM {s}.{t}), "
        "j AS MATERIALIZED (SELECT c.h AS hc, w.h AS hw, c.id AS id, c.st AS st, c.d AS d, c.pg AS pg, "
        "c.me AS me, c.ac AS ac, c.ms AS ms, w.id AS wid, w.st AS wst, w.d AS wd, w.pg AS wpg, w.me AS wme, "
        "w.ac AS wac, w.ms AS wms FROM c FULL JOIN w ON w.id = c.id "
        "WHERE c.h IS NULL OR w.h IS NULL OR (c.st, c.d, c.em, c.pg, c.gp, c.wg, c.me, c.ac, c.ms) "
        "IS DISTINCT FROM (w.st, w.d, w.em, w.pg, w.gp, w.wg, w.me, w.ac, w.ms)), "
        "a AS (SELECT id, st, d, pg, me, ac, ms FROM j WHERE hc), "
        "b AS (SELECT wid AS id, wst AS st, wd AS d, wpg AS pg, wme AS me, wac AS ac, wms AS ms FROM j WHERE hw) "
        "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) "
        "UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM a ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', {cols}) FROM b ORDER BY 1 LIMIT {n})"
        .format(since=since, s=SCHEMA, t=UA_TABLE, n=STOCK_KEY_SHOW,
                cols=_show_cols("id, st, d, pg, me, ac, ms")))


def _ua_fp(*cols: str) -> str:
    # md5 over all 10 payload columns, each NULL-marked, chr(31)-separated.
    # Callers pass already-cast expressions (id::text, st::text, d::text, ms::text
    # for non-text columns); text columns pass as-is. Timestamp/date text form
    # depends on DateStyle, which _psql fixes to ISO, YMD for both sides.
    parts = " || chr(31) || ".join("coalesce(%s, '<NULL>')" % c for c in cols)
    return "md5(%s)" % parts


def _ua_keys_sql_p2(factory: str) -> str:
    """Proposal 2 (fingerprint): same shape as P1, cheaper per-pair comparison.

    Each side pre-computes one md5 fingerprint over all 10 payload columns in
    its scan; the join then compares a single 16-byte value instead of a
    9-column ROW. Everything else (FULL JOIN on id, since filter, 'n|a|b'
    format, samples, display columns) is identical to P1.
    Residual risk, needs a GS decision: an md5 collision (about 2^-128 per
    pair) or a chr(31) inside a MES text value could in theory hide a diff.
    Use P2 only if S2 measures P1 still too slow; P1 is the exact default.
    """
    d = go_live_date(factory)
    since = ("WHERE x.d IS NULL OR x.d >= DATE %s" % lr._lit(d)) if d else ""
    wfp = _ua_fp("x.id::text", "x.st::text", "x.d::text", "x.em", "x.pg", "x.gp",
                 "x.wg", "x.me", "x.ac", "x.ms::text")
    cfp = _ua_fp("src_id::text", "start_time::text", "date::text", "user_id", "page_id",
                 "group_page_id", "widget_id", "method", "action_type", "ms::text")
    return (
        "WITH r AS (SELECT i_user_action_log_id AS id, i_start_time_request AS st, i_action_date::date AS d, "
        "i_user_id AS em, i_page_id AS pg, i_group_page_id AS gp, i_widget_id AS wg, i_method AS me, "
        "i_action_type AS ac, i_time_request AS ms, true AS h FROM public.t_user_action_log), "
        "w AS (SELECT x.*, {wfp} AS fp FROM r x {since}), "
        "c AS (SELECT src_id AS id, start_time AS st, date AS d, user_id AS em, page_id AS pg, "
        "group_page_id AS gp, widget_id AS wg, method AS me, action_type AS ac, ms, true AS h, "
        "{cfp} AS fp FROM {s}.{t}), "
        "j AS MATERIALIZED (SELECT c.h AS hc, w.h AS hw, c.id AS id, c.st AS st, c.d AS d, c.pg AS pg, "
        "c.me AS me, c.ac AS ac, c.ms AS ms, w.id AS wid, w.st AS wst, w.d AS wd, w.pg AS wpg, w.me AS wme, "
        "w.ac AS wac, w.ms AS wms FROM c FULL JOIN w ON w.id = c.id "
        "WHERE c.h IS NULL OR w.h IS NULL OR c.fp IS DISTINCT FROM w.fp), "
        "a AS (SELECT id, st, d, pg, me, ac, ms FROM j WHERE hc), "
        "b AS (SELECT wid AS id, wst AS st, wd AS d, wpg AS pg, wme AS me, wac AS ac, wms AS ms FROM j WHERE hw) "
        "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) "
        "UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM a ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', {cols}) FROM b ORDER BY 1 LIMIT {n})"
        .format(since=since, s=SCHEMA, t=UA_TABLE, n=STOCK_KEY_SHOW, wfp=wfp, cfp=cfp,
                cols=_show_cols("id, st, d, pg, me, ac, ms")))


# Offline probe (local throwaway Postgres 16 container, fake data only, no real
# DB): old vs P1 vs P2 outputs byte-identical on 12 cases (identical, core-only,
# raw-only, ms diff, em-only diff, gp-only diff, date diff, NULL id both sides,
# duplicate identical, duplicate one-diff both ways, all-NULL display cols,
# ms NULL vs 5): first line n|9|9, same 5+5 sample rows. Identical-only data:
# n|0|0 from all three. Mutation (P1 without the IS DISTINCT FROM clause)
# drops to n|2|2, so the comparison is load-bearing. This proves equal output
# on fake data, NOT speed at 13.8M rows; S2 measures that.
#
# EXPLAIN statements for S2 (READ ONLY, no ANALYZE while the machine is busy;
# run in psql against the raw copies, one DB at a time):
#   EXPLAIN <sql from _ua_keys_sql('TMS')>       -- old, raw_tms_20261117
#   EXPLAIN <sql from _ua_keys_sql('DJVN1')>     -- old, raw_djvn_20261117
#   EXPLAIN <sql from _ua_keys_sql_p1('TMS')>    -- P1, raw_tms_20261117
#   EXPLAIN <sql from _ua_keys_sql_p1('DJVN1')>  -- P1, raw_djvn_20261117
#   EXPLAIN <sql from _ua_keys_sql_p2('TMS')>    -- P2, raw_tms_20261117
#   EXPLAIN <sql from _ua_keys_sql_p2('DJVN1')>  -- P2, raw_djvn_20261117
# Also: SHOW work_mem;  -- hash-table spill suspect (13.8M-row hash)
#   SELECT schemaname, tablename, indexname FROM pg_indexes
#     WHERE tablename IN ('t_user_action_log', 'fact_user_action');
# Timed run only if the machine is idle (else it repeats the 120 s timeout):
#   \timing on -- then each SQL once, old first, statement_timeout 120s.
# If P1/P2 still time out and a spill is confirmed, the remaining fallback is
# month chunks on d (NULL-d rows in the first chunk), which needs a usable date
# index on both sides -- check pg_indexes first.

