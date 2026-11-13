-- KHOAN-76 (7.6, GS E200): SERIAL -> PRODUCT LOT (fact_serial_lot). Data layer only;
-- the chat wiring is a later round, after the 4.12 fingerprint is approved.
-- Business rules (kho-du-lieu-MES section 1 Q2 + DO-4-1, GS E160):
--  * A product serial is a t_label row that has a t_serial_label row on the pair
--    (label_id, i_factory_code) — the same definition kg_tt uses for its product-label
--    nodes; the serial string is t_label.label_no.
--  * Lot of a serial = the label's own lot_no; only when that is empty does the lot of
--    its print batch apply (t_label_detail, through the label's label_detail_id) — the
--    same merge fact_scan_all_process.lot_no already does (core_21). lot_source records
--    which side supplied the lot ('label' | 'label_detail', NULL when neither did).
--  * model_code = the model of the production order the serial's print batch was
--    generated for (t_serial_label_detail.i_prod_order_id -> fact_production_order,
--    built by core_20 earlier in this same build). No batch / no PO -> NULL, never guessed.
--  * Lot shape = YYMMDD (the actual occurrence day) + a sequence number. The parse is
--    ONE ordered CASE: the digit check runs before any ::int cast and the month range
--    before make_date, so a malformed lot can never raise and is never repaired into a
--    date — it is kept verbatim with well_formed = false and lot_date / lot_seq NULL.
--  * A label or print batch already DELETED gives no serial (core_21 label rule).
--  * Raw label rows can repeat (the dumps carry no keys): one row per serial, a
--    label-supplied lot winning over a batch-supplied one, then the smallest label_id.
CREATE TABLE mes_core_new.fact_serial_lot AS
WITH base AS (
    SELECT lb.label_no AS serial,
           coalesce(nullif(lb.lot_no, ''), nullif(ld.lot_no, '')) AS lot_no,
           CASE WHEN nullif(lb.lot_no, '') IS NOT NULL THEN 'label'
                WHEN nullif(ld.lot_no, '') IS NOT NULL THEN 'label_detail' END AS lot_source,
           o.model_code AS model_code,
           row_number() OVER (PARTITION BY lb.label_no
                              ORDER BY (CASE WHEN nullif(lb.lot_no, '') IS NOT NULL THEN 0 ELSE 1 END),
                                       lb.label_id) AS rn
    FROM public.t_label lb
    JOIN public.t_serial_label sl
      ON sl.label_id = lb.label_id AND sl.i_factory_code = lb.i_factory_code
    LEFT JOIN public.t_label_detail ld
      ON ld.label_detail_id = lb.label_detail_id AND ld.i_factory_code = lb.label_detail_factory_code
     AND ld.i_state IS DISTINCT FROM 'DELETED'
    LEFT JOIN public.t_serial_label_detail sd
      ON sd.label_detail_id = sl.label_detail_id AND sd.i_factory_code = sl.serial_label_detail_factory_code
    LEFT JOIN mes_core_new.fact_production_order o
      ON o.factory = :'factory' AND o.po_id = sd.i_prod_order_id
     AND sd.i_prod_order_factory_code = :'factory'
    WHERE lb.i_factory_code = :'factory'
      AND lb.i_state IS DISTINCT FROM 'DELETED'
      AND lb.label_no IS NOT NULL
)
SELECT :'factory'::text AS factory,
       b.serial,
       b.lot_no,
       b.lot_source,
       b.model_code,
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
CREATE INDEX ON mes_core_new.fact_serial_lot (factory, serial);
CREATE INDEX ON mes_core_new.fact_serial_lot (factory, lot_no, model_code);
CREATE INDEX ON mes_core_new.fact_serial_lot (factory, model_code, lot_date, lot_seq);
