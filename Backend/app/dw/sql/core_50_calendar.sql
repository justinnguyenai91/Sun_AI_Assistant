-- B03f1: LICH LAM VIEC (fact_work_calendar) — nen cua MAU SO OEE (thoi gian lam viec co ke hoach).
-- Nguon: t_md_work_calendar_summary. KHONG dung t_md_work_calendar: bang do la khuon lich (kieu lich
-- x thu trong tuan), con summary la lich DA TRAI RA tung ngay cho tung process — thu cau hoi OEE can.
--
-- Mot dong = MOT DOAN GIO LAM cua MOT PROCESS trong mot ngay/ca, khoa la i_work_calendar_summary_id.
-- Mot ca bi MES chia thanh nhieu doan (truoc/sau gio nghi), nen (process, ngay, ca, i_type) KHONG
-- duy nhat: raw 20/09 TMS 45.687 / DJVN 15.157 dong trung bo nay. Vi vay KHONG DISTINCT, khong gom:
-- gom thi mat doan, DISTINCT thi hai doan dai bang nhau se bi coi la mot.
--
-- Lich o muc PROCESS, KHONG phai muc line. Mot line co nhieu process chay song song trong cung gio,
-- nen cong moi process cua line se nhan mau so OEE len bang so process cua line (raw 20/09 TMS x10,86,
-- DJVN x6,95). Mau so line = fact_line_work_minutes (core_55, lich cua process cuoi final_yn = 'Y' — chu
-- san pham 21/09); KHONG sum(minutes) GROUP BY line tren bang nay. line_id/line_code o day chi de loc.
--
-- So phut: work_time/rest_time/over_time trong raw la GIAY (doan 03:30-07:30 nghi 30 phut ghi
-- work_time 12600, rest_time 1800). minutes = work_time/60 la gio lam THUC (da tru nghi), giu nguyen
-- so MES tu bao, khong tinh lai tu hai moc. rest_minutes giu rieng de ai muon tham khao gio nghi;
-- over_minutes nhieu kha nang la tang ca (chu san pham 20/09) — raw 20/09 toan bo = 0.
-- Lich DJVN khai chua day du va chua dung thuc te (chu san pham 20/09): 1.149 dong work_time am,
-- 113 dong > 86400 giay. Giu dong, danh dau is_valid = false giong het fact_loss_time: bao cao OEE
-- phai loc is_valid, con khi MES sua lich thi dung lai la dung ngay.
--
-- date = work_date (chuoi 'YYYY-MM-DD' cua MES) ::date: ca dem bat dau 23:00 hom truoc van tinh cho
-- work_date, khong lay ngay cua i_start_date_time. Chuoi rac -> ca lan dung loi (DATE_HINT chi dong).
-- shift = i_shift_code NGUYEN BAN (khong gom ve ca 1 nhu scan/loss): lich la thu nguoi dung khai ca
-- ro rang, raw 20/09 0 dong thieu ca; thieu la MES doi cach ghi -> --check bao NULL.
-- calendar_type = i_type (D045001). TMS 33.105 dong NULL (lich cu, truoc khi MES them cot) -> giu NULL,
-- khong doan.
-- start_at/end_at = i_start_date_time/i_end_date_time: moc day du co ngay (ca qua dem), NULL o lich cu
-- TMS. start_time/end_time la gio trong ngay, luc nao cung co.
-- KHONG lay i_usr_log_*, i_dte_log_*: danh tinh/nhat ky nguoi khai lich, kho khong can.
CREATE TABLE mes_core_new.fact_work_calendar AS
SELECT :'factory'::text                AS factory,
       c.i_work_calendar_summary_id    AS src_id,
       c.work_date::date               AS date,
       c.i_shift_code                  AS shift,
       c.i_type                        AS calendar_type,
       c.process_id,
       p.i_code                        AS process_code,
       l.line_id,
       l.i_code                        AS line_code,
       c.start_time,
       c.end_time,
       c.i_start_date_time             AS start_at,
       c.i_end_date_time               AS end_at,
       c.work_time::numeric / 60       AS minutes,
       c.rest_time::numeric / 60       AS rest_minutes,
       c.over_time::numeric / 60       AS over_minutes,
       -- Cung nguong voi fact_loss_time: am hoac dai hon 24 gio la loi he thong cua MES. 86400 dung
       -- ranh gioi VAN hop le (mot doan lam tron ngay). So sanh sau ::numeric (giong cot minutes): raw
       -- doi work_time sang chuoi so thi van dung duoc, chuoi rac thi ca lan dung loi.
       (c.work_time::numeric >= 0 AND c.work_time::numeric <= 86400) AS is_valid,
       CASE WHEN c.work_time::numeric < 0 THEN 'minutes_am'::text
            WHEN c.work_time::numeric > 86400 THEN 'qua_24_gio'::text END AS invalid_reason,
       c.i_state                       AS state
FROM public.t_md_work_calendar_summary c
-- process -> line: cung khoa noi voi dim_org (core_10). Danh muc khong loc state: lich cu con tro
-- process da an/xoa van phai ra line.
LEFT JOIN public.t_md_process p
       ON p.process_id = c.process_id AND p.i_factory_code = c.pr_i_factory_code
LEFT JOIN public.t_md_line l
       ON l.line_id = p.line_id AND l.i_factory_code = p.line_i_factory_code
WHERE :cal_filter;
CREATE INDEX ON mes_core_new.fact_work_calendar (date);
CREATE INDEX ON mes_core_new.fact_work_calendar (line_id, date);
CREATE INDEX ON mes_core_new.fact_work_calendar (process_id, date);
CREATE INDEX ON mes_core_new.fact_work_calendar (src_id);
CREATE INDEX ON mes_core_new.fact_work_calendar (is_valid);
