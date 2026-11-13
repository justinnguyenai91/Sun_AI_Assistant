-- B03c: bang su kien loi (fact_defect) cua mes_core. Mot bang cho hai muc MES ghi loi, phan biet
-- bang cot `level`, vi hai muc do dem bang hai don vi khac nhau:
--  * level='product' (t_process_defect): loi cua BAN THANH PHAM / THANH PHAM. Bang cha khong co cot
--    so luong, so luong nam o hai bang con noi theo (process_defect_id, i_factory_code):
--      - t_serial_process_defect: dang ky theo serial, moi dong mot san pham -> register_mode
--        'serial', qty = so dong serial (nguon co khoa chinh nen thuc te luon 1, van dem de dung
--        khi raw — von bi pg_restore -t bo het khoa — co dong lap);
--      - t_model_process_defect: dang ky theo model, co defect_qty -> register_mode 'model',
--        qty = sum(defect_qty);
--      - khong co dong nao o ca hai bang con -> register_mode 'none', qty = 1 (dem la mot su kien
--        loi; KHONG doan so luong thay MES). --check dem rieng mode nay de biet no lon dan khong.
--  * level='part'    (t_part_defect): loi cua LINH KIEN, khac han muc tren. Mot dong ghi SO LUONG
--    hong cua mot vat tu -> qty = defect_qty, co the la phan so (vat tu tinh theo met/kg).
-- KHONG bao gio cong chung qty hai level: don vi khac nhau.
-- Line cua loi = line cua TRAM ghi loi (chu san pham chot), khong phai line cua lenh san xuat:
--  * product: workstation -> process -> line (t_process_defect chi co workstation_id);
--  * part (B38c, chu san pham 28/09 "loi linh kien tinh theo TRAM"): dong loi co line_id/process_id rieng, nhung
--    MES hay ghi chuyen cua LENH (DJVN 67 dong: GL01 -> tram PR01 49 dong, ARMC -> ARMD 6, ...). Tram noi duoc
--    tram -> cong doan -> chuyen (theo id + ma nha may) thi line + process lay theo tram; khong noi duoc (khong tram,
--    tram mo coi, cong doan khong chuyen) thi giu gia tri tren dong — khong doan chuyen tu cho khac. Cong doan di cung
--    chuyen: lay chuyen theo tram ma giu cong doan cua dong thi cap (chuyen, cong doan) co the khong ton tai.
--    Gia tri MES ghi tren dong giu o line_id_goc / line_code_goc / process_id_goc / process_code_goc de doi chieu
--    (product NULL: t_process_defect khong co cot chuyen / cong doan rieng).
-- t_part_defect_by_bom KHONG vao kho: do la ban bung theo BOM cua chinh t_part_defect (moi dong
-- part_defect sinh nhieu dong vat tu con), cong vao se dem lap so luong loi cua cung mot su kien.
-- input_type (B04) chi co o muc product; AUTO la dong may ghi (TMS 08/2026: 1.720 dong, khong PO, khong
-- ca), API MES chi tra MANUAL -> so loi mac dinh chi MANUAL, AUTO chi khi hoi rieng (chu san pham 26/09, B04c).
-- KHONG lay leader_employee_id/setter_employee_id: danh tinh nguoi lam, kho khong can.
-- reason_text la chu cong nhan tu go -> di qua clean_text() (core_05_util.sql): che lien lac + cat
-- 200 ky tu truoc khi chu nay den LLM va man hinh nguoi dung.
-- shift giu nguyen NULL (khac fact_production_scan): du lieu loi la 2025-2026, sau cai tien ca lam
-- nen NULL o day la thieu that su, khong phai ca cu chua ghi -> chi dem trong --check.
CREATE TABLE mes_core_new.fact_defect AS
SELECT :'factory'::text                AS factory,
       't_process_defect'::text        AS source_table,
       d.process_defect_id             AS src_id,
       'product'::text                 AS level,
       -- serial xet truoc: dong vua co nhan serial vua co dong model thi nhan serial la cai MES in
       -- ra tem, so luong cua no chac chan hon
       CASE WHEN sp.process_defect_id IS NOT NULL THEN 'serial'
            WHEN mo.process_defect_id IS NOT NULL THEN 'model'
            ELSE 'none' END            AS register_mode,
       -- B04: giu nguyen gia tri MES (AUTO = may ghi, MANUAL = nguoi nhap). API /process-defect chi tra
       -- MANUAL (TMS 08/2026: 359 / 2.079 dong) -> muon khop man hinh MES phai loc duoc theo cot nay
       d.input_type::text              AS input_type,
       coalesce(d.defect_date::date, d.defect_time::date) AS date,
       d.defect_time,
       d.shift,
       CASE WHEN sp.process_defect_id IS NOT NULL THEN sp.n::numeric
            WHEN mo.process_defect_id IS NOT NULL THEN mo.defect_qty::numeric
            ELSE 1::numeric END        AS qty,
       0::numeric                      AS scrap_qty,
       -- giu khoa goc cua MES lam po_id (giong fact_production_scan): PO co the khong ton tai
       -- trong nguon nay, luc do po_no/model_code NULL nhung van biet lenh nao
       d.i_prod_order_plan_id          AS po_id,
       -- B31b: nha may cua khoa ngoai PO. po_id trung so giua hai nha may -> "loi nay cua lenh nao" phai xet ca
       -- cot nay (core_35, check_api dung chung). KHONG suy tu po_no: PO that co po_no NULL (TMS 51, DJVN 85)
       d.i_prod_order_plan_factory_code AS po_factory_code,
       o.po_no,
       o.model_code,
       l.line_id,
       l.i_code                        AS line_code,
       p.process_id,
       p.i_code                        AS process_code,
       w.workstation_id,
       w.i_code                        AS workstation_code,
       sy.i_symptom_detail_id          AS symptom_id,
       sy.i_code                       AS symptom_code,
       sy.name                         AS symptom_name,
       NULL::bigint                    AS part_material_id,
       NULL::text                      AS part_material_code,
       NULL::text                      AS cause_code,
       mes_core_new.clean_text(d.reason) AS reason_text,
       NULL::text                      AS action_code,
       NULL::text                      AS fourm_code,
       d.i_state                       AS state,
       -- varchar cho khop kieu line_code / process_code cua nhanh part (UNION lay kieu chung)
       NULL::bigint                    AS line_id_goc,
       NULL::varchar                   AS line_code_goc,
       NULL::bigint                    AS process_id_goc,
       NULL::varchar                   AS process_code_goc
FROM public.t_process_defect d
-- Hai bang con gom truoc bang GROUP BY chu KHONG LEFT JOIN tho va KHONG EXISTS:
--  * GROUP BY -> moi loi dung mot dong ke ca khi raw co dong lap (raw khong con khoa chinh), nen
--    so dong fact luon bang so dong t_process_defect theo bo loc;
--  * EXISTS tuong quan se thanh SubPlan chay lai cho tung dong tren bang raw khong index
--    (297k x quet 305k dong = hang gio).
-- n = so nhan serial KHAC NHAU + so dong khong co nhan. Dem count(*) tran se cong du khi raw co
-- dong lap (nguon co khoa chinh nhung pg_restore -t bo het khoa nen raw lap duoc); dem
-- count(DISTINCT label_id) tran lai ra 0 khi ca nhom deu khong co nhan -> qty = 0 cho mot su kien
-- loi co that. Cong hai ve: nhom nao cung >= 1, nhom toan nhan trung chi con 1.
LEFT JOIN (SELECT process_defect_id, i_factory_code,
                  count(DISTINCT label_id) + count(*) FILTER (WHERE label_id IS NULL) AS n
             FROM public.t_serial_process_defect GROUP BY process_defect_id, i_factory_code) sp
       ON sp.process_defect_id = d.process_defect_id AND sp.i_factory_code = d.i_factory_code
LEFT JOIN (SELECT process_defect_id, i_factory_code, sum(defect_qty) AS defect_qty
             FROM public.t_model_process_defect GROUP BY process_defect_id, i_factory_code) mo
       ON mo.process_defect_id = d.process_defect_id AND mo.i_factory_code = d.i_factory_code
LEFT JOIN public.t_md_work_station w
       ON w.workstation_id = d.workstation_id AND w.i_factory_code = d.workstation_factory_code
LEFT JOIN public.t_md_process p
       ON p.process_id = w.process_id AND p.i_factory_code = w.pr_i_factory_code
LEFT JOIN public.t_md_line l
       ON l.line_id = p.line_id AND l.i_factory_code = p.line_i_factory_code
-- symptom_detail_code la ma NHA MAY cua khoa ngoai (khong phai ma trieu chung), dung nhu *_factory_code
LEFT JOIN public.t_md_defect_symptom_detail sy
       ON sy.i_symptom_detail_id = d.symptom_detail_id AND sy.i_factory_code = d.symptom_detail_code
LEFT JOIN mes_core_new.fact_production_order o
       ON o.po_id = d.i_prod_order_plan_id AND d.i_prod_order_plan_factory_code = :'factory'
WHERE :defect_filter
UNION ALL
SELECT :'factory'::text                AS factory,
       't_part_defect'::text           AS source_table,
       d.part_defect_id                AS src_id,
       'part'::text                    AS level,
       -- t_part_defect luon la dang "khai bao model + so luong", khong co nhan serial
       'model'::text                   AS register_mode,
       -- t_part_defect khong co cot input_type -> NULL, khong doan
       NULL::text                      AS input_type,
       -- E196 (kho-du-lieu-MES I Q8): date is the defect_date, EXCEPT when defect_date is AFTER
       -- the MES log day AND defect_time is present -> then the defect_time day. i_dte_log_i is UTC,
       -- so the VN log day is (i_dte_log_i + 7 hours)::date. defect_date BEFORE or EQUAL to the log
       -- day keeps defect_date; NULL defect_date falls back to defect_time as before. Without
       -- defect_time the exception cannot fire (else date would be NULL while defect_date exists).
       -- Product branch unchanged.
       CASE WHEN d.defect_date::date > (d.i_dte_log_i + interval '7 hours')::date
            AND d.defect_time IS NOT NULL
            THEN d.defect_time::date
            ELSE coalesce(d.defect_date::date, d.defect_time::date) END AS date,
       d.defect_time,
       d.shift,
       d.defect_qty::numeric           AS qty,
       d.i_scrap_qty::numeric          AS scrap_qty,
       d.prod_order_id                 AS po_id,
       d.prod_order_factory_code       AS po_factory_code,
       o.po_no,
       o.model_code,
       -- B38c: xet wl.line_id (chuyen cua tram noi duoc) chu khong xet d.workstation_id: tram co id ma khong noi
       -- toi chuyen thi giu chuyen cua dong (xem dau file)
       CASE WHEN wl.line_id IS NOT NULL THEN wl.line_id ELSE d.line_id END      AS line_id,
       CASE WHEN wl.line_id IS NOT NULL THEN wl.i_code ELSE l.i_code END        AS line_code,
       CASE WHEN wl.line_id IS NOT NULL THEN wp.process_id ELSE d.process_id END AS process_id,
       CASE WHEN wl.line_id IS NOT NULL THEN wp.i_code ELSE p.i_code END        AS process_code,
       d.workstation_id,
       w.i_code                        AS workstation_code,
       NULL::bigint                    AS symptom_id,
       NULL::text                      AS symptom_code,
       NULL::text                      AS symptom_name,
       d.material_id                   AS part_material_id,
       m.i_code                        AS part_material_code,
       d.defect_reason                 AS cause_code,
       mes_core_new.clean_text(d.defect_detail) AS reason_text,
       d.action                        AS action_code,
       d.fourmfactor                   AS fourm_code,
       d.i_state                       AS state,
       d.line_id                       AS line_id_goc,
       l.i_code                        AS line_code_goc,
       d.process_id                    AS process_id_goc,
       p.i_code                        AS process_code_goc
FROM public.t_part_defect d
LEFT JOIN public.t_md_line l
       ON l.line_id = d.line_id AND l.i_factory_code = d.line_factory_code
LEFT JOIN public.t_md_process p
       ON p.process_id = d.process_id AND p.i_factory_code = d.process_id_factory_code
LEFT JOIN public.t_md_work_station w
       ON w.workstation_id = d.workstation_id AND w.i_factory_code = d.workstation_id_factory_code
-- B38c: chuyen / cong doan cua TRAM, noi nhu nhanh product (id + ma nha may tung buoc)
LEFT JOIN public.t_md_process wp
       ON wp.process_id = w.process_id AND wp.i_factory_code = w.pr_i_factory_code
LEFT JOIN public.t_md_line wl
       ON wl.line_id = wp.line_id AND wl.i_factory_code = wp.line_i_factory_code
LEFT JOIN public.t_md_material_master m
       ON m.i_material_master_id = d.material_id AND m.i_factory_code = d.material_factory_code
LEFT JOIN mes_core_new.fact_production_order o
       ON o.po_id = d.prod_order_id AND d.prod_order_factory_code = :'factory'
WHERE :defect_filter;
CREATE INDEX ON mes_core_new.fact_defect (date);
CREATE INDEX ON mes_core_new.fact_defect (line_code, date);
CREATE INDEX ON mes_core_new.fact_defect (level);
CREATE INDEX ON mes_core_new.fact_defect (po_id);
CREATE INDEX ON mes_core_new.fact_defect (source_table, src_id);
