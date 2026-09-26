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
-- minutes / rest_minutes = tong cac doan is_valid cua process cuoi (dong sai giu trong fact_work_calendar, o day
-- chi dem vao invalid_segments). Ca chi co doan sai -> KHONG co dong (khong co gio lam hop le de lam mau so).
-- Doan chong gio KHONG gop (luat 5: gan co va dem, khong giau): gop thi so khong con khop so MES tu bao.
-- overlap tinh tren start_time/end_time (gio trong ngay), KHONG tren start_at/end_at: TMS ghi moc CA CA vao
-- start_at/end_at nen moi doan cua mot ca co cung moc -> doan nao cung "chong". Doan qua nua dem (end <= start)
-- dai them 24 gio; hai doan so tren vong 24 gio (lech 0, +1 ngay, -1 ngay) de doan 00:30-01:30 van bi thay
-- nam trong 22:00-02:00. Cham nhau (03:30 het, 03:30 bat dau) khong tinh la chong. Doan thieu start_time/end_time
-- (raw 20/09: 0 doan) khong xet chong (so sanh NULL ra NULL -> khong co cap nao).
-- over_24h = tong phut hop le > 1440: moi doan hop le nhung ca cong lai qua mot ngay (khai lap) -> co, khong sua.
-- calendar_type khong vao khoa: raw 20/09 moi (process, ngay, ca) chi mot loai (D045001 hoac NULL lich cu TMS).
CREATE TABLE mes_core_new.fact_line_work_minutes AS
WITH f AS (
    SELECT p.process_id, p.line_id
    FROM public.t_md_process p
    WHERE p.final_yn = 'Y' AND p.i_state <> 'DELETED' AND p.i_factory_code = :'factory'
), seg AS (
    SELECT c.src_id, c.line_id, c.line_code, c.date, c.shift, c.process_id, c.process_code, c.minutes,
           c.rest_minutes, c.is_valid,
           extract(epoch FROM c.start_time) AS s,
           extract(epoch FROM c.start_time) + extract(epoch FROM c.end_time - c.start_time)
               + CASE WHEN c.end_time <= c.start_time THEN 86400 ELSE 0 END AS e
    FROM mes_core_new.fact_work_calendar c
    JOIN f ON f.process_id = c.process_id AND f.line_id = c.line_id
), ov AS (
    SELECT DISTINCT a.line_id, a.date, a.shift, a.process_id
    FROM seg a
    JOIN seg b ON b.line_id = a.line_id AND b.date = a.date AND b.shift = a.shift AND b.process_id = a.process_id
              AND b.src_id > a.src_id AND a.is_valid AND b.is_valid
    WHERE EXISTS (SELECT 1 FROM (VALUES (-86400), (0), (86400)) k (d) WHERE a.s < b.e + k.d AND b.s + k.d < a.e)
)
SELECT :'factory'::text                AS factory,
       g.line_id,
       min(g.line_code)                AS line_code,
       g.date,
       g.shift,
       g.process_id                    AS final_process_id,
       min(g.process_code)             AS final_process_code,
       sum(g.minutes) FILTER (WHERE g.is_valid) AS minutes,
       sum(g.rest_minutes) FILTER (WHERE g.is_valid) AS rest_minutes,
       count(*) FILTER (WHERE g.is_valid) AS segments,
       count(*) FILTER (WHERE NOT g.is_valid) AS invalid_segments,
       bool_or(ov.line_id IS NOT NULL) AS overlap,
       sum(g.minutes) FILTER (WHERE g.is_valid) > 1440 AS over_24h
FROM seg g
LEFT JOIN ov ON ov.line_id = g.line_id AND ov.date = g.date AND ov.shift = g.shift AND ov.process_id = g.process_id
GROUP BY g.line_id, g.date, g.shift, g.process_id
HAVING count(*) FILTER (WHERE g.is_valid) > 0;
CREATE INDEX ON mes_core_new.fact_line_work_minutes (line_id, date);
CREATE INDEX ON mes_core_new.fact_line_work_minutes (date);
