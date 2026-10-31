-- 4.4 round 2 (G4): all-process scan table for source (i), design kem/thiet-ke-4.4-vong2-g3-g4.md.
-- Lean table: only the columns a scan-count question needs (serial, station, process, line,
-- scan time in Vietnam time, factory). Loaded from public.t_production_scan on the existing
-- nightly build path (build_core runs every core_*.sql file); no new job or service.
-- Filter comes from build_core.SCAN_ALL_FILTER via -v scan_all_filter= : the SCAN_FILTER
-- conditions (live state, not cancelled, reflect = 'Y', go-live cut) WITHOUT the
-- final-step-only condition, so scans at intermediate processes are kept,
-- unlike fact_production_scan.
-- serial_no is the product label number: t_production_scan.serial_label_id points at
-- t_label.label_id (same join the B10b measurement file do_b10b0b_po_gi.sql documents);
-- a label whose own row is DELETED does not give a serial. Rows without a label keep
-- serial_no NULL so the reader can count them as unlabeled instead of inventing a serial.
-- scan_time_vn: i_scan_time is stored in UTC in the scan fact (see core_20 notes), so
-- Vietnam time is + 7 hours, the same conversion fact_serial_verification uses for its date.
CREATE TABLE mes_core_new.fact_scan_all_process AS
SELECT :'factory'::text               AS factory,
       lb.label_no                     AS serial_no,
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
LEFT JOIN public.t_md_work_station w
       ON w.workstation_id = s.workstation_id AND w.i_factory_code = s.workstation_i_factory_code
LEFT JOIN public.t_md_process p
       ON p.process_id = w.process_id AND p.i_factory_code = w.pr_i_factory_code
LEFT JOIN public.t_md_line l
       ON l.line_id = p.line_id AND l.i_factory_code = p.line_i_factory_code
WHERE :scan_all_filter;
CREATE INDEX ON mes_core_new.fact_scan_all_process (factory, scan_time_vn);
CREATE INDEX ON mes_core_new.fact_scan_all_process (workstation_code, scan_time_vn);
CREATE INDEX ON mes_core_new.fact_scan_all_process (serial_no);
-- Cutoff stamp (design 4.4 section 8, C7 pattern): the newest scan time is computed ONCE here,
-- at build time, and stored in the table comment. Readers read the comment inside their single
-- query and never scan the table to recompute it per question. Empty table -> no comment ->
-- readers report cutoff None (warehouse has no source (i) yet), never a guessed date.
DO $$
DECLARE mx timestamp;
BEGIN
    SELECT max(scan_time_vn) INTO mx FROM mes_core_new.fact_scan_all_process;
    IF mx IS NOT NULL THEN
        EXECUTE format('COMMENT ON TABLE mes_core_new.fact_scan_all_process IS %L',
                       'cutoff=' || to_char(mx, 'YYYY-MM-DD"T"HH24:MI:SS+07:00'));
    END IF;
END $$;
