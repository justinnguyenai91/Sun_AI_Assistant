-- KHOAN-76 V2 (7.6, GS E202 + E203 + E204): THIN SERIAL -> LOT TABLE (fact_serial_lot). Data layer
-- only; the chat wiring is a later round, after the 4.12 fingerprint is approved.
-- This file runs AFTER core_98_kg_tt.sql (file-name order in build_core.sql_files) and BEFORE
-- core_99_swap.sql, because it reads the kg_tt_node table core_98_kg_tt just built.
-- Why thin (GS E202, fixing E178): the V1 table copied serial / lot_no / model_code next to ~2M
-- label rows per factory. Those strings already live in kg_tt_node (code = serial, lot_no per the
-- owner rule Q2 in core_98_kg_tt — the single source of the label -> print-batch lot rule), and
-- the model is read-time data (the node's production order), so this table keeps ONLY what
-- kg_tt_node does not have: which side supplied the lot, and the parsed lot parts.
--   * Key (factory, label_id): label_id = node_id of the nhan_sp node in kg_tt_node.
--   * lot_source WITHOUT re-writing the lot coalesce: the node's lot_no is compared with the
--     label's own lot_no — equal (and the label's lot is non-empty) -> 'label'; a node lot the
--     label itself does not carry can only have come from the print batch -> 'label_detail';
--     no node lot -> NULL.
--   * Lot shape = YYMMDD (the actual occurrence day) + a sequence number, parsed from
--     kg_tt_node.lot_no with the same ordered CASE as V1: the digit check runs before any
--     ::int cast and the month range before make_date, so a malformed lot can never raise
--     and is never repaired into a date — well_formed = false, lot_date / lot_seq NULL.
--   * kg_tt_node can repeat a node_id when the raw label rows repeat: one row per label_id,
--     a label-supplied lot winning over a batch-supplied one (the row_number order below).
CREATE TABLE mes_core_new.fact_serial_lot AS
WITH base AS (
    SELECT n.node_id AS label_id,
           CASE WHEN n.lot_no IS NULL THEN NULL
                WHEN nullif(l.lot_no, '') IS NOT NULL AND n.lot_no = l.lot_no THEN 'label'
                ELSE 'label_detail' END AS lot_source,
           n.lot_no AS lot_no,
           row_number() OVER (PARTITION BY n.node_id
                              ORDER BY (CASE WHEN nullif(l.lot_no, '') IS NOT NULL THEN 0 ELSE 1 END),
                                       l.label_id) AS rn
    FROM mes_core_new.kg_tt_node n
    JOIN public.t_label l ON l.label_id = n.node_id AND l.i_factory_code = n.factory
    WHERE n.factory = :'factory' AND n.node_type = 'nhan_sp'
)
SELECT :'factory'::text AS factory,
       b.label_id AS label_id,
       b.lot_source AS lot_source,
       CASE WHEN w.ok THEN make_date(2000 + substring(b.lot_no, 1, 2)::int,
                                     substring(b.lot_no, 3, 2)::int,
                                     substring(b.lot_no, 5, 2)::int) END AS lot_date,
       CASE WHEN w.ok THEN substring(b.lot_no, 7)::int END AS lot_seq,
       w.ok AS well_formed
FROM base b
CROSS JOIN LATERAL (
    SELECT CASE
             WHEN b.lot_no IS NULL OR length(b.lot_no) < 7 THEN false
             WHEN substring(b.lot_no, 1, 6) !~ '^[0-9]{6}$' OR substring(b.lot_no, 7) !~ '^[0-9]+$' THEN false
             WHEN substring(b.lot_no, 3, 2)::int NOT BETWEEN 1 AND 12 THEN false
             WHEN substring(b.lot_no, 5, 2)::int NOT BETWEEN 1 AND
                  (extract(day FROM (make_date(2000 + substring(b.lot_no, 1, 2)::int,
                                               substring(b.lot_no, 3, 2)::int, 1)
                                     + interval '1 month' - interval '1 day')))::int THEN false
             ELSE true END AS ok
) w
WHERE b.rn = 1;
CREATE INDEX ON mes_core_new.fact_serial_lot (factory, label_id);
CREATE INDEX ON mes_core_new.fact_serial_lot (factory, lot_date, lot_seq);
