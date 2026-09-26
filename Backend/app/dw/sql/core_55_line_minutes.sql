-- B03v: GIO LAM CUA LINE (fact_line_work_minutes) — MAU SO OEE LINE. Mot dong = mot (line, ngay, ca).
-- Luat (chu san pham 21/09, docs/kho-du-lieu-MES.md muc 7): OEE line lay lich lam viec cua PROCESS CUOI cua line,
-- KHONG cong lich moi process. Lich MES khai o muc process va moi process cua line deu co lich trung gio, nen cong
-- theo line nhan mau so len bang so process: raw 20/09 TMS x10,86 / DJVN x6,94.
--
-- Process cuoi = t_md_process.final_yn = 'Y'. KHONG dung i_rank lon nhat: raw 20/09 chi TMS 17/19, DJVN 13/16
-- process final co i_rank lon nhat line.
-- Loc nha may + bo DELETED nhu moi bang su kien (DJVN co 9 process final DELETED, deu thuoc line khong con lich).
-- Raw 20/09: moi line co lich co DUNG MOT process final con song. Line co 0 hoac >= 2 process final thi o day
-- KHONG chon ho (khong min/max): moi process final ra nhom rieng -> khoa (line, ngay, ca) trung, --check SAI.
--
-- Nguon: mes_core_new.fact_work_calendar (da bo DELETED + cat moc go-live DJVN theo ngay cua doan) -> bang nay
-- thua huong dung bo loc do. --check tinh lai doc lap tu raw (public.t_md_work_calendar_summary + t_md_process).
--
-- B03v3: dung SO DA SUA cua fact_work_calendar (luat sua lich trong kho, xem core_50):
-- minutes / rest_minutes = tong fixed_minutes / fixed_rest_minutes cac doan fixed_is_valid cua process cuoi (doan
-- bi loai do khai lap va doan sai khong vao). raw_minutes = tong THO cu (minutes cac doan is_valid, ke ca doan nay
-- da bi loai) de thay sua doi bao nhieu; NULL khi ca khong co doan tho hop le. fixed_segments = so doan cua ca co
-- fix_rule sua (ke ca doan bi loai; KHONG tinh co mo_ho_ban_khai — ca mo ho khong sua) — > 0 la ca da sua.
-- invalid_segments = doan khong bi loai ma van khong hop le.
-- Ca chi co doan sai -> KHONG co dong (khong co gio lam hop le de lam mau so).
-- Doan chong gio KHONG gop (luat 5: gan co va dem, khong giau): gop thi so khong con khop so MES tu bao.
-- overlap tinh tren fixed_start_at/fixed_end_at (truc ngay san xuat 06:00 -> 06:00 hom sau, gio VN). Cham nhau
-- (03:30 het, 03:30 bat dau) khong tinh la chong. Doan thieu gio khong xet chong (NULL -> khong co cap nao).
-- Truoc B03v3 overlap xet tren vong 24 gio (lech 0/+1/-1 ngay) cua start_time/end_time tho; nay moi doan da nam
-- tren truc ngay nen so thang, doan vuot 06:00 hom sau thi --check bao rieng.
-- over_24h = tong phut da sua > 1440.
-- night_scan_no_calendar (luat d, chu san pham 26/09): line x ngay san xuat co luot quet 18:00-06:00 gio VN
-- (fact_production_scan.scan_time luu UTC -> +7 gio; ngay san xuat = gio VN - 6 gio) ma process cuoi khong co
-- doan hop le nao cham khung dem [ngay 18:00, ngay+1 06:00). Gan cho MOI dong (ca) cua line x ngay do. KHONG tu sinh
-- ca dem: OEE line cac ngay nay phai kem canh bao (luat e). Line x ngay co quet dem ma khong co dong nao o bang
-- nay thi --check chi dem.
-- calendar_type khong vao khoa: raw 20/09 moi (process, ngay, ca) chi mot loai (D045001 hoac NULL lich cu TMS).
CREATE TABLE mes_core_new.fact_line_work_minutes AS
WITH f AS (
    SELECT p.process_id, p.line_id
    FROM public.t_md_process p
    WHERE p.final_yn = 'Y' AND p.i_state <> 'DELETED' AND p.i_factory_code = :'factory'
), seg AS (
    SELECT c.src_id, c.line_id, c.line_code, c.date, c.shift, c.process_id, c.process_code, c.minutes, c.is_valid,
           c.fixed_minutes, c.fixed_rest_minutes, c.fixed_is_valid, c.fixed_start_at, c.fixed_end_at, c.fix_rule,
           c.excluded
    FROM mes_core_new.fact_work_calendar c
    JOIN f ON f.process_id = c.process_id AND f.line_id = c.line_id
), ov AS (
    SELECT DISTINCT a.line_id, a.date, a.shift, a.process_id
    FROM seg a
    JOIN seg b ON b.line_id = a.line_id AND b.date = a.date AND b.shift = a.shift AND b.process_id = a.process_id
              AND b.src_id > a.src_id AND a.fixed_is_valid AND b.fixed_is_valid
    WHERE a.fixed_start_at < b.fixed_end_at AND b.fixed_start_at < a.fixed_end_at
), ns AS (
    SELECT DISTINCT s.line_id, (s.scan_time + interval '1 hour')::date AS date
    FROM mes_core_new.fact_production_scan s
    WHERE s.line_id IS NOT NULL
      AND ((s.scan_time + interval '7 hours')::time >= time '18:00'
           OR (s.scan_time + interval '7 hours')::time < time '06:00')
), nc AS (
    SELECT DISTINCT line_id, date
    FROM seg
    WHERE fixed_is_valid AND fixed_start_at < date + time '06:00' + interval '1 day'
      AND fixed_end_at > date + time '18:00'
), g AS (
    SELECT g.line_id,
           min(g.line_code)                AS line_code,
           g.date,
           g.shift,
           g.process_id                    AS final_process_id,
           min(g.process_code)             AS final_process_code,
           sum(g.fixed_minutes) FILTER (WHERE g.fixed_is_valid) AS minutes,
           sum(g.fixed_rest_minutes) FILTER (WHERE g.fixed_is_valid) AS rest_minutes,
           count(*) FILTER (WHERE g.fixed_is_valid) AS segments,
           count(*) FILTER (WHERE NOT g.excluded AND NOT g.fixed_is_valid) AS invalid_segments,
           bool_or(ov.line_id IS NOT NULL) AS overlap,
           sum(g.fixed_minutes) FILTER (WHERE g.fixed_is_valid) > 1440 AS over_24h,
           sum(g.minutes) FILTER (WHERE g.is_valid) AS raw_minutes,
           count(*) FILTER (WHERE g.fix_rule <> 'mo_ho_ban_khai') AS fixed_segments
    FROM seg g
    LEFT JOIN ov ON ov.line_id = g.line_id AND ov.date = g.date AND ov.shift = g.shift AND ov.process_id = g.process_id
    GROUP BY g.line_id, g.date, g.shift, g.process_id
    HAVING count(*) FILTER (WHERE g.fixed_is_valid) > 0
)
SELECT :'factory'::text AS factory, g.line_id, g.line_code, g.date, g.shift, g.final_process_id, g.final_process_code,
       g.minutes, g.rest_minutes, g.segments, g.invalid_segments, g.overlap, g.over_24h, g.raw_minutes,
       g.fixed_segments,
       (ns.line_id IS NOT NULL AND nc.line_id IS NULL) AS night_scan_no_calendar
FROM g
LEFT JOIN ns ON ns.line_id = g.line_id AND ns.date = g.date
LEFT JOIN nc ON nc.line_id = g.line_id AND nc.date = g.date;
CREATE INDEX ON mes_core_new.fact_line_work_minutes (line_id, date);
CREATE INDEX ON mes_core_new.fact_line_work_minutes (date);
