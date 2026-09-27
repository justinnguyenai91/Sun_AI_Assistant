-- B06 (G10.1): GRAPH DANH MUC — hai bang kg_node / kg_edge de di nhieu buoc (WITH RECURSIVE) ma khong phai biet
-- truoc bang nao noi bang nao: "line nay lam model gi, model do dung vat tu gi, vat tu do da nhap tu NCC nao".
-- File so 98: chay SAU dim (core_10), PO (core_20), nhap/xuat (core_80) — doc cac bang do trong mes_core_new — va
-- TRUOC core_99 doi ten schema.
--
-- Quy uoc:
--  * CHI cot co dinh, khong jsonb: moi thuoc tinh them sau la mot cot co ten (con kiem kieu, con kiem cot cam).
--  * Khoa nut = (factory, node_type, node_id), node_id = id goc MES (bigint). Ma KHONG duy nhat (line TMS 19 dong / 18
--    ma, vat tu TMS 2.049 / 1.919, doi tac trung ma) nen khong bao gio noi canh theo ma.
--  * Nut giu CA BA trang thai (RUNNING / HIDDEN / DELETED) nhu dim_*: cot state de cau hoi tu loc; canh cua nut DELETED
--    van con (cay to chuc cu van tra loi duoc "line cu nay thuoc part nao").
--  * Canh chi co khi CA HAI dau noi duoc: con tro cha qua (id, *_factory_code) dung nhu khoa ngoai MES; con khong noi
--    duoc (process mo coi, may khong gan tram) van la nut, chi khong co canh.
--  * layer = 'danh_muc' cho ca hai bang (G10.1). Canh ncc_da_nhap cung o lop nay nhung la SUY tu nhap mua (xem duoi).
--  * n_rows = so dong nguon dung sau canh (cay/PO: 1; bom_con: so top model; ncc_da_nhap: so lan nhap mua).

-- Nut. Cay to chuc doc thang public.t_md_* (chi id / ma / ten / trang thai — t_md_factory con co thue, dien thoai,
-- dia chi: khong lay); may, vat tu, doi tac lay tu dim_* (da chon cot trang); PO tu fact_production_order (da bo DELETED
-- + moc go-live — PO "khong ton tai" thi cung khong thanh nut).
CREATE TABLE mes_core_new.kg_node AS
SELECT :'factory'::text   AS factory,
       'danh_muc'::text   AS layer,
       n.node_type,
       n.node_id,
       n.code,
       n.name,
       n.state
FROM (
    -- t_md_factory khong co i_code: ma nha may la i_factory_code (FAC01 / DJVN1)
    SELECT 'factory'::text AS node_type, factory_id::bigint AS node_id, i_factory_code::text AS code,
           i_name::text AS name, i_state::text AS state
    FROM public.t_md_factory
    UNION ALL
    SELECT 'plant', plant_id::bigint, i_code::text, i_name::text, i_state::text FROM public.t_md_plant
    UNION ALL
    SELECT 'team', team_id::bigint, i_code::text, i_name::text, i_state::text FROM public.t_md_team
    UNION ALL
    SELECT 'group', group_id::bigint, i_code::text, i_name::text, i_state::text FROM public.t_md_group
    UNION ALL
    SELECT 'part', part_id::bigint, i_code::text, i_name::text, i_state::text FROM public.t_md_part
    UNION ALL
    SELECT 'line', line_id::bigint, i_code::text, i_name::text, i_state::text FROM public.t_md_line
    UNION ALL
    -- process ghi ten o cot `name` (khong co i_name)
    SELECT 'process', process_id::bigint, i_code::text, name::text, i_state::text FROM public.t_md_process
    UNION ALL
    SELECT 'work_station', workstation_id::bigint, i_code::text, i_name::text, i_state::text FROM public.t_md_work_station
    UNION ALL
    SELECT 'equipment', equipment_id::bigint, equipment_code::text, equipment_name::text, state::text
    FROM mes_core_new.dim_equipment
    UNION ALL
    SELECT 'material', material_id::bigint, material_code::text, material_name::text, state::text
    FROM mes_core_new.dim_material
    UNION ALL
    -- ten dang ky (national_name); ten tieng Anh con o dim_partner
    SELECT 'partner', partner_id::bigint, partner_code::text, national_name::text, state::text
    FROM mes_core_new.dim_partner
    UNION ALL
    -- PO khong co ten rieng: ma = so lenh (khong duy nhat — TMS 3.246 so / 3.300 dong), khoa van la po_id
    SELECT 'po', po_id::bigint, po_no::text, NULL::text, state::text FROM mes_core_new.fact_production_order
) n;
-- Khoa (factory, node_type, node_id) KHONG dat UNIQUE: id trung trong mot bang goc (raw 26/09: 0 ca hai nha may) ma
-- UNIQUE thi ca lan dung ROLLBACK, MOI bang mes_core dung lai o ban cu vi mot dong danh muc. Nhu cac bang khac cua kho:
-- dung van xong, --check SAI (build_core._check_kg: "kg_node trung (node_type, node_id)") — nut hai dong nhan doi moi
-- duong di qua no nen khong duoc lot.
CREATE INDEX ON mes_core_new.kg_node (factory, node_type, node_id);
CREATE INDEX ON mes_core_new.kg_node (node_type, code);

-- Canh. Chieu: cha -> con (cay, BOM), PO -> line / model, NCC -> vat tu. Di nguoc thi dung index (dst_type, dst_id).
CREATE TABLE mes_core_new.kg_edge AS
SELECT :'factory'::text   AS factory,
       'danh_muc'::text   AS layer,
       e.src_type,
       e.src_id,
       e.rel,
       e.dst_type,
       e.dst_id,
       e.n_rows,
       e.first_date,
       e.last_date,
       e.bom_level
FROM (
    -- Cay to chuc: moi con noi duoc cha dung mot canh 'chua' (cha chua con), noi theo (id, *_factory_code)
    SELECT 'factory'::text AS src_type, p.factory_id::bigint AS src_id, 'chua'::text AS rel, 'plant'::text AS dst_type,
           c.plant_id::bigint AS dst_id, 1::bigint AS n_rows, NULL::date AS first_date, NULL::date AS last_date,
           NULL::integer AS bom_level
    FROM public.t_md_plant c
    JOIN public.t_md_factory p ON p.factory_id = c.factory_id AND p.i_factory_code = c.factory_i_factory_code
    UNION ALL
    SELECT 'plant', p.plant_id::bigint, 'chua', 'team', c.team_id::bigint, 1, NULL, NULL, NULL
    FROM public.t_md_team c
    JOIN public.t_md_plant p ON p.plant_id = c.plant_id AND p.i_factory_code = c.plant_i_factory_code
    UNION ALL
    SELECT 'team', p.team_id::bigint, 'chua', 'group', c.group_id::bigint, 1, NULL, NULL, NULL
    FROM public.t_md_group c
    JOIN public.t_md_team p ON p.team_id = c.team_id AND p.i_factory_code = c.team_i_factory_code
    UNION ALL
    SELECT 'group', p.group_id::bigint, 'chua', 'part', c.part_id::bigint, 1, NULL, NULL, NULL
    FROM public.t_md_part c
    JOIN public.t_md_group p ON p.group_id = c.group_id AND p.i_factory_code = c.group_i_factory_code
    UNION ALL
    SELECT 'part', p.part_id::bigint, 'chua', 'line', c.line_id::bigint, 1, NULL, NULL, NULL
    FROM public.t_md_line c
    JOIN public.t_md_part p ON p.part_id = c.part_id AND p.i_factory_code = c.part_i_factory_code
    UNION ALL
    -- process tro line nha may khac (DJVN 1 dong DELETED) khong noi duoc -> khong canh, van la nut
    SELECT 'line', p.line_id::bigint, 'chua', 'process', c.process_id::bigint, 1, NULL, NULL, NULL
    FROM public.t_md_process c
    JOIN public.t_md_line p ON p.line_id = c.line_id AND p.i_factory_code = c.line_i_factory_code
    UNION ALL
    SELECT 'process', p.process_id::bigint, 'chua', 'work_station', c.workstation_id::bigint, 1, NULL, NULL, NULL
    FROM public.t_md_work_station c
    JOIN public.t_md_process p ON p.process_id = c.process_id AND p.i_factory_code = c.pr_i_factory_code
    UNION ALL
    -- May gan vao tram (cot tram cua t_md_equipment_id); may khong gan tram chi la nut
    SELECT 'work_station', p.workstation_id::bigint, 'chua', 'equipment', c.i_equipment_id_id::bigint, 1, NULL, NULL,
           NULL
    FROM public.t_md_equipment_id c
    JOIN public.t_md_work_station p
      ON p.workstation_id = c.i_equipment_workstation_id AND p.i_factory_code = c.workstation_i_factory_code
    UNION ALL
    -- BOM: mot cap cha -> con co the lap o nhieu top model (BOM da trai phang) -> MOT canh, n_rows = so top model,
    -- bom_level = level nho nhat. Chi cap noi duoc ca hai vat tu (parent_code / child_code cua dim_bom da noi theo
    -- id + nha may). Khong loc trang thai dong BOM (dim_bom giu moi dong; raw 26/09: 0 dong DELETED ca hai nha may).
    SELECT 'material', b.parent_material_id::bigint, 'bom_con', 'material', b.child_material_id::bigint,
           count(DISTINCT b.top_material_id), NULL, NULL, min(b.level)::integer
    FROM mes_core_new.dim_bom b
    WHERE b.parent_code IS NOT NULL AND b.child_code IS NOT NULL
    GROUP BY b.parent_material_id, b.child_material_id
    UNION ALL
    -- PO chay tren line: line_code co nghia la line noi duoc (id + nha may) trong core_20
    SELECT 'po', o.po_id::bigint, 'po_tren_line', 'line', o.line_id::bigint, 1, NULL, NULL, NULL
    FROM mes_core_new.fact_production_order o
    WHERE o.line_code IS NOT NULL
    UNION ALL
    -- PO lam model: model = vat tu cha cua dong t_md_bom ma PO tro toi (core_20), model_code co nghia la noi duoc
    SELECT 'po', o.po_id::bigint, 'po_lam_model', 'material', o.model_material_id::bigint, 1, NULL, NULL, NULL
    FROM mes_core_new.fact_production_order o
    WHERE o.model_code IS NOT NULL
    UNION ALL
    -- NCC da nhap vat tu: SUY tu nhap mua, KHONG phai danh muc NCC - vat tu. Danh muc do nam o bang bao gia
    -- (quotation) cua MES, chua nap vao raw -> se thanh canh rieng 'ncc_bao_gia' (B06b); ten 'ncc_da_nhap' giu nghia
    -- "da tung nhap", khong phai "duoc phep cung cap". Mot canh = co it nhat mot lan nhap mua (fact_stock_move kind
    -- 'GR', move_type 'purchase': da bo DELETED + moc go-live DJVN) vat tu do tu NCC do.
    -- n_rows = so lan nhap, first/last_date = ngay nhap dau / cuoi (ngay NULL khong tinh vao hai moc).
    SELECT 'partner', m.partner_id::bigint, 'ncc_da_nhap', 'material', m.material_id::bigint, count(*), min(m.date),
           max(m.date), NULL
    FROM mes_core_new.fact_stock_move m
    WHERE m.kind = 'GR' AND m.move_type = 'purchase' AND m.partner_id IS NOT NULL AND m.material_code IS NOT NULL
    GROUP BY m.partner_id, m.material_id
) e;
CREATE INDEX ON mes_core_new.kg_edge (src_type, src_id);
CREATE INDEX ON mes_core_new.kg_edge (dst_type, dst_id);
