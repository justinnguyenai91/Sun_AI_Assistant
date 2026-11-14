-- 4.4 round 2 (G4): all-process scan table for source (i), design kem/thiet-ke-4.4-vong2-g3-g4.md.
-- Lean table: only the columns a scan-count question needs (serial, station, process, line,
-- scan time in Vietnam time, factory). Loaded from public.t_production_scan on the existing
-- nightly build path (build_core runs every core_*.sql file); no new job or service.
-- Filter comes from build_core.SCAN_ALL_FILTER via -v scan_all_filter= : the SCAN_FILTER
-- conditions (live state, not cancelled, reflect = 'Y', go-live cut) WITHOUT the
-- final-step-only condition, so scans at intermediate processes are kept,
-- unlike fact_production_scan.
-- serial_no is the product label number. The label join key is the PAIR
-- (serial_label_id, serial_label_factory_code) of the scan row matched against the
-- label row's own id and factory columns (S2 answer in TRA-LOI.md, 31/10): factory
-- ids collide across factories (FAC01/DJVN1), so joining on the scan row's own
-- i_factory_code would attach another factory's label. ASSUMPTION pending S2
-- verification on the real copy at acceptance: the label table's id, factory and
-- number columns are named label_id, i_factory_code and label_no (its schema is
-- not in the test fixtures). A label whose own row is DELETED does not give a
-- serial. Rows without a label keep serial_no NULL so the reader can count them
-- as unlabeled instead of inventing a serial.
-- scan_time_vn: i_scan_time is stored in UTC in the scan fact (see core_20 notes), so
-- Vietnam time is + 7 hours, the same conversion fact_serial_verification uses for its date.
-- KHOAN-412 (7.5) + E178: the serial trace reads this table, so it also carries the serial key
-- (serial_label_id) and the label lot: lot_no of the label itself, falling back to the lot of its
-- print batch (t_label_detail) when the label row leaves it empty (DO-4-1). E178: do NOT store
-- again what fact_production_scan already has — po_id / workstation_id / process_id / line_id
-- are NOT columns here; readers join fact_production_scan on scan_id to get them.
-- Plan hint for this statement only (E237, DJVN raw 13/11): with the default 4MB work_mem the
-- planner picks a Parallel Hash Right Join on t_label (1.8M rows) whose worker spilled > 11 GB of
-- temp files and ran past DW_BUILD_TIMEOUT (> 30 min, the leader stuck in BgWorkerShutdown).
-- Serial with 256MB work_mem: 2.7 s, same 400463 rows. Reset right after, so the rest of the
-- build transaction keeps the server defaults. Only how it runs, never what it returns.
SET LOCAL max_parallel_workers_per_gather = 0;
SET LOCAL work_mem = '256MB';
CREATE TABLE mes_core_new.fact_scan_all_process AS
SELECT :'factory'::text               AS factory,
       s.i_scan_id                     AS scan_id,
       s.serial_label_id               AS serial_label_id,
       lb.label_no                     AS serial_no,
       coalesce(nullif(lb.lot_no, ''), ld.lot_no) AS lot_no,
       w.i_code                        AS workstation_code,
       p.i_code                        AS process_code,
       l.i_code                        AS line_code,
       (s.i_scan_time + interval '7 hours') AS scan_time_vn,
       s.scan_type,
       s.i_serial_qty::numeric         AS serial_qty
FROM public.t_production_scan s
LEFT JOIN public.t_label lb
       ON lb.label_id = s.serial_label_id AND lb.i_factory_code = s.serial_label_factory_code
      AND lb.i_state IS DISTINCT FROM 'DELETED'
LEFT JOIN public.t_label_detail ld
       ON ld.label_detail_id = lb.label_detail_id AND ld.i_factory_code = lb.label_detail_factory_code
      AND ld.i_state IS DISTINCT FROM 'DELETED'
LEFT JOIN public.t_md_work_station w
       ON w.workstation_id = s.workstation_id AND w.i_factory_code = s.workstation_i_factory_code
LEFT JOIN public.t_md_process p
       ON p.process_id = w.process_id AND p.i_factory_code = w.pr_i_factory_code
LEFT JOIN public.t_md_line l
       ON l.line_id = p.line_id AND l.i_factory_code = p.line_i_factory_code
WHERE :scan_all_filter;
SET LOCAL max_parallel_workers_per_gather TO DEFAULT;
SET LOCAL work_mem TO DEFAULT;
CREATE INDEX ON mes_core_new.fact_scan_all_process (factory, scan_time_vn);
CREATE INDEX ON mes_core_new.fact_scan_all_process (workstation_code, scan_time_vn);
CREATE INDEX ON mes_core_new.fact_scan_all_process (serial_no);
CREATE INDEX ON mes_core_new.fact_scan_all_process (scan_id);
-- Cutoff stamp (design 4.4 section 8, C7 pattern): the newest scan time is computed ONCE here,
-- at build time, and stored in the table comment. Readers read the comment inside their single
-- query and never scan the table to recompute it per question. Empty table -> no comment ->
-- readers report cutoff None (warehouse has no source (i) yet), never a guessed date.
DO $$DECLARE mx timestamp; BEGIN
    SELECT max(scan_time_vn) INTO mx FROM mes_core_new.fact_scan_all_process;
    IF mx IS NOT NULL THEN EXECUTE format('COMMENT ON TABLE mes_core_new.fact_scan_all_process IS %L', 'cutoff=' || to_char(mx, 'YYYY-MM-DD"T"HH24:MI:SS+07:00')); END IF; END$$;
