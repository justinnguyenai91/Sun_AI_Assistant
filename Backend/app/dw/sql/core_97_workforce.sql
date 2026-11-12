-- B27c: NGUOI TRUC THEO LINE x NGAY (fact_line_workforce). Nguon: t_md_daily_workforce_info (B27a) — moi dong
-- raw la MOT nguoi duoc xep truc mot line / process / ca trong mot ngay. Loc :wf_filter = bo DELETED + moc
-- go-live DJVN theo ngay lam (build_core.fact_filter).
--
-- CHI SO DEM, KHONG CO COT NGUOI: bang raw co ma nguoi / phong ban / cong viec, core chi giu so nguoi khac nhau
-- (headcount) va so dong raw (src_rows) cua moi (line, ngay). Ma nguoi chi duoc doc trong count(DISTINCT ...),
-- khong bao gio ra cot (FORBIDDEN_BY_TABLE cua build_core chan ca ten cot).
--
-- NOI THEO LINE x NGAY, KHONG THEO CA (chu san pham 24/09): nguoi truc ghi ca 12 gio (D001004 / D001005) con
-- luot quet ghi ca 8 gio (D001001..D001003) -> KHONG quy doi 12h <-> 8h. shifts chi de xem (cac ma ca khac nhau
-- cua nguoi truc trong ngay), khong phai khoa noi.
-- Mot nguoi truc hai line cung ngay (raw 20/09: TMS 17, DJVN 27 cap nguoi x ngay) duoc dem o CA HAI line: moi
-- line that su co nguoi do. Cong headcount qua nhieu line se dem mot nguoi nhieu lan.
-- Do phu: raw 20/09 chi 22,22% luot quet TMS / 26,12% DJVN roi vao (line, ngay) co nguoi truc — theo san luong
-- (sum qty) chi 20,86% TMS / 2,95% DJVN. build_core --check in lai hai so nay moi lan.
--
-- LINE: i_line_code cua raw la MA NHA MAY cua khoa ngoai line (FAC01 / DJVN1), khong phai ma line -> noi
-- t_md_line tren (line_id, i_factory_code) = (i_line_id, i_line_code). Danh muc gom theo khoa TRUOC khi noi:
-- t_md_line trung khoa se nhan doi src_rows (count(*)) ma headcount (DISTINCT) van dung -> kho khong thay.
-- Line giu moi trang thai nhu dim (line HIDDEN van co nguoi truc trong qua khu).
CREATE TABLE mes_core_new.fact_line_workforce AS
SELECT :'factory'::text                AS factory,
       w.i_line_id                     AS line_id,
       min(ln.i_code)                  AS line_code,
       w.i_work_date::date             AS date,
       count(DISTINCT w.i_hr_employee_id) AS headcount,
       count(*)                        AS src_rows,
       string_agg(DISTINCT w.i_shift, ',' ORDER BY w.i_shift) AS shifts
FROM public.t_md_daily_workforce_info w
LEFT JOIN (SELECT line_id, i_factory_code, min(i_code) AS i_code
           FROM public.t_md_line GROUP BY line_id, i_factory_code) ln
       ON ln.line_id = w.i_line_id AND ln.i_factory_code = w.i_line_code
WHERE :wf_filter
GROUP BY w.i_line_id, w.i_work_date::date;
CREATE INDEX ON mes_core_new.fact_line_workforce (line_id, date);

-- KHOAN-412 (7.5, GS E168/E169): NGUOI DUOC PHAN CONG THEO PROCESS x NGAY LAM VIEC x MA CA x NGUOI
-- (fact_shift_workforce) — bang HR person DUY NHAT cua mes_core (build_core.HR_PERSON_TABLES, cho duy
-- nhat duoc them vao danh sach do). Nguon: t_md_daily_workforce_info (dong phan cong, loc :wf_filter
-- nhu fact_line_workforce) noi t_hr_employee CHI de lay hai cot nguoi da duyet: worker_code =
-- t_hr_employee.i_code, worker_name = t_hr_employee.i_name. i_hr_employee_id chi la khoa noi trong
-- cau nay, KHONG bao gio ra cot; moi cot HR khac bi FORBIDDEN_BY_TABLE + HR_PERSON_TABLE_FORBIDDEN chan.
-- Khoa dong: (factory_code, process_id, work_date, shift_code, worker_code) — mot dong la mot nguoi
-- duoc phan cong vao mot cong doan trong mot ca cua mot ngay lam viec. Ma line / process gom bang
-- min(i_code) tren danh muc gom khoa nhu fact_line_workforce (danh muc trung khoa khong nhan dong).
CREATE TABLE mes_core_new.fact_shift_workforce AS
SELECT w.i_factory_code              AS factory,
       w.i_line_id                   AS line_id,
       min(ln.i_code)                AS line_code,
       w.process_id                  AS process_id,
       min(p.i_code)                 AS process_code,
       w.i_work_date::date           AS work_date,
       w.i_shift                     AS shift_code,
       e.i_code                      AS worker_code,
       e.i_name                      AS worker_name
FROM public.t_md_daily_workforce_info w
JOIN public.t_hr_employee e
  ON e.i_hr_employee_id = w.i_hr_employee_id AND e.i_factory_code = w.i_hr_employee_factory_code
LEFT JOIN (SELECT line_id, i_factory_code, min(i_code) AS i_code
           FROM public.t_md_line GROUP BY line_id, i_factory_code) ln
       ON ln.line_id = w.i_line_id AND ln.i_factory_code = w.i_line_code
LEFT JOIN (SELECT process_id, i_factory_code, min(i_code) AS i_code
           FROM public.t_md_process GROUP BY process_id, i_factory_code) p
       ON p.process_id = w.process_id AND p.i_factory_code = w.i_factory_code
WHERE :wf_filter AND w.i_hr_employee_id IS NOT NULL
GROUP BY w.i_factory_code, w.i_line_id, w.process_id, w.i_work_date::date, w.i_shift, e.i_code, e.i_name;
CREATE INDEX ON mes_core_new.fact_shift_workforce (factory, process_id, work_date, shift_code);
