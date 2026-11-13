-- KHOAN-76 V3 (7.6, GS E204): THIN SERIAL -> DEFECT TABLE (fact_serial_defect). Data layer
-- only; the chat wiring is a later round.
-- This file runs AFTER core_98_lot.sql (file-name order in build_core.sql_files) and BEFORE
-- core_99_swap.sql. It reads only the raw table public.t_serial_process_defect, so it needs
-- no core table built before it; the name keeps it next to the other serial tables.
-- Why thin (GS E204, fixing E178): one row of t_serial_process_defect is one serial
-- registered as defective. The defect itself (qty, cause, date, station...) already lives
-- in the defect fact table, reached at read time through defect_id, so this table keeps
-- ONLY the three keys that say WHICH serial of WHICH defect event:
--   * factory = label_factory_code: the factory of the LABEL (the serial's own factory,
--     the same key kg_tt_node and fact_serial_lot use). i_factory_code is the factory of
--     the DEFECT EVENT (core_30 joins it to t_process_defect); when the two differ the row
--     still belongs to the label's factory, because the reader looks the serial up by
--     (factory, label_id) and the defect details by defect_id.
--   * defect_id = process_defect_id: the defect event, joined to the defect fact table.
--   * label_id: the serial label (node_id of the nhan_sp node in kg_tt_node).
-- Rows with label_id NULL carry no serial -> dropped (counted in --check, real MES data).
-- The raw table has no primary key after pg_restore -t, so SELECT DISTINCT collapses
-- duplicate raw rows onto the thin key (factory, defect_id, label_id).
CREATE TABLE mes_core_new.fact_serial_defect AS
SELECT DISTINCT s.label_factory_code::text AS factory,
       s.process_defect_id AS defect_id,
       s.label_id AS label_id
FROM public.t_serial_process_defect s
WHERE s.label_factory_code = :'factory' AND s.label_id IS NOT NULL;
CREATE INDEX ON mes_core_new.fact_serial_defect (factory, label_id);
