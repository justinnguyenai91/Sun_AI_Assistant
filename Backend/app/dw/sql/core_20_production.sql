-- B03b: 2 bang su kien san xuat cua mes_core (lenh san xuat + luot quet), cung quy uoc core_10_dim.sql:
-- danh sach cot trang, noi theo (id, *_factory_code), factory = :'factory'.

-- Lenh san xuat: giu MOI dong kem state/status (loc la viec cua cau hoi).
--  * po_id la khoa: so lenh (i_prod_order_no) KHONG duy nhat (TMS 3.246 so / 3.300 dong).
--  * model_id tro vao t_md_bom (KHONG phai material_master) -> ma model = vat tu cha cua dong bom.
--    Noi thang model_id vao material_master se ra ma cua mot vat tu khac trung so id.
--  * t_production_order_detail khong dung: actual_qty o do deu 0, so that nam o i_actual_qty.
CREATE TABLE mes_core_new.fact_production_order AS
SELECT :'factory'::text          AS factory,
       o.i_prod_order_id         AS po_id,
       o.i_prod_order_no         AS po_no,
       o.i_po_type               AS po_type,
       o.i_prod_status           AS status,
       o.i_state                 AS state,
       o.line_id,
       l.i_code                  AS line_code,
       o.model_id                AS bom_id,
       b.material_parent_code_id AS model_material_id,
       m.i_code                  AS model_code,
       o.i_plan_date::date       AS plan_date,
       o.i_plan_qty              AS plan_qty,
       o.i_target_qty            AS target_qty,
       o.i_actual_qty            AS actual_qty,
       o.i_defect_qty            AS defect_qty,
       o.i_plan_start_time       AS plan_start,
       o.i_plan_end_time         AS plan_end,
       o.i_actual_start_time     AS actual_start,
       o.i_actual_end_time       AS actual_end
FROM public.t_md_production_order o
LEFT JOIN public.t_md_line l
       ON l.line_id = o.line_id AND l.i_factory_code = o.line_factory_code
LEFT JOIN public.t_md_bom b
       ON b.i_bom_id = o.model_id AND b.i_factory_code = o.model_id_factory_code
LEFT JOIN public.t_md_material_master m
       ON m.i_material_master_id = b.material_parent_code_id AND m.i_factory_code = b.parent_factory_code;
CREATE INDEX ON mes_core_new.fact_production_order (po_id);
CREATE INDEX ON mes_core_new.fact_production_order (po_no);
CREATE INDEX ON mes_core_new.fact_production_order (line_code);
CREATE INDEX ON mes_core_new.fact_production_order (plan_date);

-- Luot quet thanh pham: chi luot dang tinh san luong (quet cuoi, RUNNING, chua huy).
--  * Scan khong co line/process rieng -> lay tai noi quet: workstation -> process -> line.
--  * date = i_scan_date (ngay san xuat MES ghi), KHONG lay ngay cua i_scan_time: ca dem qua
--    nua dem van tinh cho ngay truoc.
--  * qty = i_serial_qty: SERIAL la 1, MANUAL co the hang chuc nghin -> san luong la sum(qty),
--    KHONG phai dem dong.
--  * po_no/model_code lay tu fact_production_order vua dung (cung mot cach noi model).
CREATE TABLE mes_core_new.fact_production_scan AS
SELECT :'factory'::text          AS factory,
       s.i_scan_id               AS scan_id,
       s.i_prod_order_id         AS po_id,
       o.po_no,
       o.model_code,
       s.i_scan_date::date       AS date,
       s.i_shift                 AS shift,
       s.i_scan_time             AS scan_time,
       s.scan_type,
       s.i_serial_qty::numeric   AS qty,
       l.line_id,
       l.i_code                  AS line_code,
       p.process_id,
       p.i_code                  AS process_code,
       w.workstation_id,
       w.i_code                  AS workstation_code
FROM public.t_production_scan s
LEFT JOIN public.t_md_work_station w
       ON w.workstation_id = s.workstation_id AND w.i_factory_code = s.workstation_i_factory_code
LEFT JOIN public.t_md_process p
       ON p.process_id = w.process_id AND p.i_factory_code = w.pr_i_factory_code
LEFT JOIN public.t_md_line l
       ON l.line_id = p.line_id AND l.i_factory_code = p.line_i_factory_code
-- factory cua PO trong mes_core la hang so cua nguon; kiem them factory goc cua khoa ngoai
LEFT JOIN mes_core_new.fact_production_order o
       ON o.po_id = s.i_prod_order_id AND s.i_prod_order_factory_code = :'factory'
WHERE s.final_yn = 'Y' AND s.i_state = 'RUNNING' AND s.i_cancel_time IS NULL;
CREATE INDEX ON mes_core_new.fact_production_scan (date);
CREATE INDEX ON mes_core_new.fact_production_scan (line_code, date);
CREATE INDEX ON mes_core_new.fact_production_scan (po_id);
CREATE INDEX ON mes_core_new.fact_production_scan (workstation_code);
