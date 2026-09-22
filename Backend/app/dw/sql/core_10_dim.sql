-- B03a: 7 bang danh muc cua mes_core, doc tu public.* cua DB raw (da loc mot nha may khi nap).
--
-- Quy uoc:
--  * Chi SELECT cot theo danh sach trang, khong bao gio SELECT *: bang goc co tai khoan ngan hang,
--    ma so thue, dien thoai, dia chi ... cua doi tac/nha may; them cot moi phai sua file nay.
--  * Giu moi dong ke ca HIDDEN/DELETED (cot state): loc la viec cua cau hoi, khong phai cua kho.
--  * Ma (i_code) KHONG duy nhat tren du lieu that (line TMS 19 dong/18 ma, process DJVN chi duy
--    nhat trong mot line, material TMS 2049/1919) -> khong UNIQUE tren ma, giu id goc lam khoa.
--  * Noi bang theo (id, *_factory_code) dung nhu khoa ngoai cua MES.
--  * factory = bien psql :'factory' (FAC01 / DJVN1) do build_core truyen vao.

-- Cay to chuc: moi line >= 1 dong (LEFT JOIN), moi workstation dung 1 dong.
CREATE TABLE mes_core_new.dim_org AS
SELECT :'factory'::text      AS factory,
       f.i_name              AS factory_name,
       pl.i_code             AS plant_code,
       tm.i_code             AS team_code,
       gr.i_code             AS group_code,
       pa.i_code             AS part_code,
       l.line_id,
       l.i_code              AS line_code,
       l.i_name              AS line_name,
       p.process_id,
       p.i_code              AS process_code,
       p.name                AS process_name,
       w.workstation_id,
       w.i_code              AS workstation_code,
       w.i_name              AS workstation_name,
       -- state cua cap sau nhat co mat; line_state/process_state de hoi "line con chay khong"
       -- ma khong bi state cua workstation che mat
       coalesce(w.i_state, p.i_state, l.i_state) AS state,
       l.i_state             AS line_state,
       p.i_state             AS process_state
FROM public.t_md_line l
LEFT JOIN public.t_md_process p
       ON p.line_id = l.line_id AND p.line_i_factory_code = l.i_factory_code
LEFT JOIN public.t_md_work_station w
       ON w.process_id = p.process_id AND w.pr_i_factory_code = p.i_factory_code
LEFT JOIN public.t_md_part pa
       ON pa.part_id = l.part_id AND pa.i_factory_code = l.part_i_factory_code
LEFT JOIN public.t_md_group gr
       ON gr.group_id = pa.group_id AND gr.i_factory_code = pa.group_i_factory_code
LEFT JOIN public.t_md_team tm
       ON tm.team_id = gr.team_id AND tm.i_factory_code = gr.team_i_factory_code
LEFT JOIN public.t_md_plant pl
       ON pl.plant_id = tm.plant_id AND pl.i_factory_code = tm.plant_i_factory_code
-- t_md_factory chua thong tin lien lac/thue cua nha may: chi lay ten
LEFT JOIN public.t_md_factory f
       ON f.factory_id = pl.factory_id AND f.i_factory_code = pl.factory_i_factory_code;
CREATE INDEX ON mes_core_new.dim_org (line_id);
CREATE INDEX ON mes_core_new.dim_org (process_id);
CREATE INDEX ON mes_core_new.dim_org (workstation_id);
CREATE INDEX ON mes_core_new.dim_org (line_code);
CREATE INDEX ON mes_core_new.dim_org (workstation_code);

-- Thiet bi: nhom thiet bi lay qua equipment_code. Cot i_equipment_group_id cua equipment_id
-- tro vao t_md_group cua cay to chuc, KHONG phai t_md_equipment_group.
CREATE TABLE mes_core_new.dim_equipment AS
SELECT :'factory'::text           AS factory,
       e.i_equipment_id_id        AS equipment_id,
       e.i_code                   AS equipment_code,
       e.i_name                   AS equipment_name,
       e.i_equipment_status       AS equipment_status,
       e.i_equipment_model        AS equipment_model,
       e.i_loss_mngt              AS loss_mngt,
       e.i_equipment_line_id      AS line_id,
       e.i_equipment_process_id   AS process_id,
       e.i_equipment_workstation_id AS workstation_id,
       c.i_equipment_code_id      AS equipment_code_id,
       c.i_code                   AS equipment_class_code,
       c.i_name                   AS equipment_class_name,
       c.i_equipment_type         AS equipment_type,
       g.i_equipment_group_id     AS equipment_group_id,
       g.i_code                   AS equipment_group_code,
       g.i_name                   AS equipment_group_name,
       e.i_state                  AS state
FROM public.t_md_equipment_id e
LEFT JOIN public.t_md_equipment_code c
       ON c.i_equipment_code_id = e.i_equipment_code_id AND c.i_factory_code = e.code_i_factory_code
LEFT JOIN public.t_md_equipment_group g
       ON g.i_equipment_group_id = c.i_equipment_group_id AND g.i_factory_code = c.group_i_factory_code;
CREATE INDEX ON mes_core_new.dim_equipment (equipment_id);
CREATE INDEX ON mes_core_new.dim_equipment (equipment_code);

-- Vat tu. Giu ma don vi xuat (gi_unit) va id don vi chinh (main_unit_id -> t_md_uom.i_uom_id). Tu B03y
-- t_md_uom da nam trong mes_raw nhung chi fact_stock_month (core_70) doi id ra ten don vi; dim_material chua noi.
CREATE TABLE mes_core_new.dim_material AS
SELECT :'factory'::text        AS factory,
       m.i_material_master_id  AS material_id,
       m.i_code                AS material_code,
       m.i_name                AS material_name,
       m.i_material_type       AS material_type,
       m.i_model_code          AS model_code,
       m.i_gi_unit             AS gi_unit,
       m.i_main_unit           AS main_unit_id,
       m.i_safety_stock        AS safety_stock,
       g.i_material_group_id   AS material_group_id,
       g.i_code                AS material_group_code,
       g.i_name                AS material_group_name,
       m.i_state               AS state
FROM public.t_md_material_master m
LEFT JOIN public.t_md_material_group g
       ON g.i_material_group_id = m.i_material_group_id AND g.i_factory_code = m.mg_i_factory_code;
CREATE INDEX ON mes_core_new.dim_material (material_id);
CREATE INDEX ON mes_core_new.dim_material (material_code);

-- BOM da trai phang: moi dong la mot vat tu con duoi mot model tren cung.
CREATE TABLE mes_core_new.dim_bom AS
SELECT :'factory'::text               AS factory,
       b.i_bom_id                     AS bom_id,
       b.material_top_model_code_id   AS top_material_id,
       mt.i_code                      AS top_code,
       b.material_parent_code_id      AS parent_material_id,
       mp.i_code                      AS parent_code,
       b.material_child_code_id       AS child_material_id,
       mc.i_code                      AS child_code,
       b.level,
       b.total_qty,
       b.i_state                      AS state
FROM public.t_md_flatting_bom b
LEFT JOIN public.t_md_material_master mt
       ON mt.i_material_master_id = b.material_top_model_code_id AND mt.i_factory_code = b.top_model_factory_code
LEFT JOIN public.t_md_material_master mp
       ON mp.i_material_master_id = b.material_parent_code_id AND mp.i_factory_code = b.parent_factory_code
LEFT JOIN public.t_md_material_master mc
       ON mc.i_material_master_id = b.material_child_code_id AND mc.i_factory_code = b.child_factory_code;
CREATE INDEX ON mes_core_new.dim_bom (bom_id);
CREATE INDEX ON mes_core_new.dim_bom (top_code);
CREATE INDEX ON mes_core_new.dim_bom (parent_code);
CREATE INDEX ON mes_core_new.dim_bom (child_code);

-- Doi tac: bang goc la noi nhay cam nhat (ngan hang, thue, nguoi lien he) -> chi ma, ten, loai.
CREATE TABLE mes_core_new.dim_partner AS
SELECT :'factory'::text     AS factory,
       i_partner_code_id    AS partner_id,
       i_code               AS partner_code,
       i_national_name      AS national_name,
       i_english_name       AS english_name,
       i_type               AS partner_type,
       i_trade_type         AS trade_type,
       i_state              AS state
FROM public.t_partner_code;
CREATE INDEX ON mes_core_new.dim_partner (partner_id);
CREATE INDEX ON mes_core_new.dim_partner (partner_code);

CREATE TABLE mes_core_new.dim_defect_symptom AS
SELECT :'factory'::text      AS factory,
       i_symptom_detail_id   AS symptom_id,
       i_code                AS symptom_code,
       name                  AS symptom_name,
       symptom_class_id,
       i_state               AS state
FROM public.t_md_defect_symptom_detail;
CREATE INDEX ON mes_core_new.dim_defect_symptom (symptom_id);
CREATE INDEX ON mes_core_new.dim_defect_symptom (symptom_code);

-- Nguyen nhan loss: phan loai lay tu chinh t_loss_cause (MES ghi san), loss_item tu loss_master.
CREATE TABLE mes_core_new.dim_loss_cause AS
SELECT :'factory'::text   AS factory,
       c.loss_cause_id,
       c.loss_cause,
       c.classification,
       c.loss_cls,
       c.loss_type,
       c.productivity,
       m.loss_master_id,
       m.loss_item,
       c.i_state          AS state
FROM public.t_loss_cause c
LEFT JOIN public.t_md_loss_master m
       ON m.loss_master_id = c.loss_master_id AND m.i_factory_code = c.loss_master_factory_code;
CREATE INDEX ON mes_core_new.dim_loss_cause (loss_cause_id);
CREATE INDEX ON mes_core_new.dim_loss_cause (loss_cause);
