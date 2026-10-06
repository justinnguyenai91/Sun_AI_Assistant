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
--  * B36: MOI canh co time_kind + first_date / last_date de hoi "LUC DO cai gi noi voi cai gi":
--      - 'su_kien' (po_tren_line, po_lam_model, ncc_da_nhap): ngay cua su kien — nguon co ngay thi canh BAT BUOC du ca
--        hai moc, first <= last (--check chan); nguon khong co ngay nao -> NULL:NULL, chi dem.
--      - 'hieu_luc' (chua, bom_con): khoang hieu luc cua danh muc. first_date tu du lieu (NULL chi khi raw rac);
--        last_date NULL = con hieu luc HOAC da xoa ma MES khong de lai ngay xoa -> phan biet bang kg_node.state cua
--        CA con va cha, KHONG doan. B36d: cay to chuc last = least(ngay xoa con, ngay xoa cha) (H12=a).
--        last < first (con/cha xoa truoc khi dau kia duoc tao) giu nguyen tu raw, --check chi dem.
--    dte_log cua MES ghi gio dia phuong (cung dong ho i_scan_time: do 27/09 lech 0 gio, ca dem sau 0h tinh ngay truoc)
--    -> ::date thang, khong +7 gio.
--  * B37: canh MUC NGAY (build_core.KG_REL_DAILY, hien chi po_quet_tram) do core_98_kg_n1.sql chen vao bang nay SAU
--    file nay: mot canh moi (po, tram, ngay, ca, shift_defaulted), first_date = last_date = ngay, shift NOT NULL.
--  * B38: canh LOI muc ngay (po_co_loi, loi_hien_tuong, loi_linh_kien) do core_98_kg_n2.sql chen sau; them nut
--    symptom va cot level (product / part) — rel khac level NULL.
--  * B39: canh DUNG MAY muc ngay (may_dung, may_dung_vi, line_dung, line_dung_vi) do core_98_kg_n3.sql chen sau; them
--    nut loss_cause (ma NULL).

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
    UNION ALL
    -- B38: hien tuong loi (dich cua canh loi_hien_tuong, core_98_kg_n2). Giu CA BA trang thai nhu dim: loi cu ghi
    -- hien tuong nay da DELETED van tra loi duoc "loi gi"
    SELECT 'symptom', symptom_id::bigint, symptom_code::text, symptom_name::text, state::text
    FROM mes_core_new.dim_defect_symptom
    UNION ALL
    -- B39: nguyen nhan dung (dich cua may_dung_vi / line_dung_vi, core_98_kg_n3). t_loss_cause khong co cot ma rieng
    -- -> code NULL, ten = loss_cause. Giu ca ba trang thai va gia tri nhu MES ghi (ca 'UNREGISTERED', ten thu nghiem)
    SELECT 'loss_cause', loss_cause_id::bigint, NULL::text, loss_cause::text, state::text
    FROM mes_core_new.dim_loss_cause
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
       e.time_kind,
       e.bom_level,
       -- B37: ca cua canh muc ngay (po_quet_tram, core_98_kg_n1.sql chen sau). Rel danh muc / PO / NCC khong co ca:
       -- NULL o CA HAI cot (--check SAI neu rel khong theo ngay mang ca)
       NULL::text         AS shift,
       NULL::boolean      AS shift_defaulted,
       -- B38: muc loi (product / part) cua canh loi (core_98_kg_n2.sql chen sau). Hai muc dem hai don vi khac nhau,
       -- khong bao gio cong chung -> nam trong khoa canh. Rel khong phai loi: NULL (--check SAI neu lot)
       NULL::text         AS level
FROM (
    -- Cay to chuc: moi con noi duoc cha dung mot canh 'chua' (cha chua con), noi theo (id, *_factory_code).
    -- Hieu luc: first = ngay tao muon hon cua hai dau (canh khong the co truoc ca hai nut). Gioi han: dte_log_i la ngay
    -- TAO dong, khong phai ngay gan vao cha — con doi cha sau nay thi first van la ngay tao (MES khong luu lich su cha).
    -- Ngay xoa cua mot nut = ngay sua cuoi CHI khi nut DELETED va sua sau tao: MES xoa mem = sua i_state, nen
    -- dte_log_u luc do la ngay xoa. RUNNING/HIDDEN thi dte_log_u chi la lan sua gan nhat, khong phai ngay het hieu luc.
    -- B36d (chu san pham chot B36c-1=a 04/10, H12=a 06/10): cha DELETED va sua sau tao cung khep canh -> last =
    -- least(ngay xoa con, ngay xoa cha), "ngay xoa" = dte_log_u::date khi DELETED va u > i; least bo qua NULL. Con
    -- khong the con nam duoi mot cha da xoa, du MES khong xoa day chuyen xuong con; con xoa truoc cha thi giu ngay
    -- con. Cha DELETED ma u = i (khong de lai ngay) -> nhu chi xet con. Chi cha truc tiep, khong lan tu ong xuong.
    -- Cha xoa TRUOC khi con duoc tao -> last < first, giu nguyen (_check_kg_time chi dem).
    SELECT 'factory'::text AS src_type, p.factory_id::bigint AS src_id, 'chua'::text AS rel, 'plant'::text AS dst_type,
           c.plant_id::bigint AS dst_id, 1::bigint AS n_rows,
           greatest(c.i_dte_log_i, p.i_dte_log_i)::date AS first_date,
           least(CASE WHEN c.i_state = 'DELETED' AND c.i_dte_log_u > c.i_dte_log_i THEN c.i_dte_log_u::date END,
                 CASE WHEN p.i_state = 'DELETED' AND p.i_dte_log_u > p.i_dte_log_i THEN p.i_dte_log_u::date END)
             AS last_date,
           'hieu_luc'::text AS time_kind, NULL::integer AS bom_level
    FROM public.t_md_plant c
    JOIN public.t_md_factory p ON p.factory_id = c.factory_id AND p.i_factory_code = c.factory_i_factory_code
    UNION ALL
    SELECT 'plant', p.plant_id::bigint, 'chua', 'team', c.team_id::bigint, 1,
           greatest(c.i_dte_log_i, p.i_dte_log_i)::date,
           least(CASE WHEN c.i_state = 'DELETED' AND c.i_dte_log_u > c.i_dte_log_i THEN c.i_dte_log_u::date END,
                 CASE WHEN p.i_state = 'DELETED' AND p.i_dte_log_u > p.i_dte_log_i THEN p.i_dte_log_u::date END),
           'hieu_luc', NULL
    FROM public.t_md_team c
    JOIN public.t_md_plant p ON p.plant_id = c.plant_id AND p.i_factory_code = c.plant_i_factory_code
    UNION ALL
    SELECT 'team', p.team_id::bigint, 'chua', 'group', c.group_id::bigint, 1,
           greatest(c.i_dte_log_i, p.i_dte_log_i)::date,
           least(CASE WHEN c.i_state = 'DELETED' AND c.i_dte_log_u > c.i_dte_log_i THEN c.i_dte_log_u::date END,
                 CASE WHEN p.i_state = 'DELETED' AND p.i_dte_log_u > p.i_dte_log_i THEN p.i_dte_log_u::date END),
           'hieu_luc', NULL
    FROM public.t_md_group c
    JOIN public.t_md_team p ON p.team_id = c.team_id AND p.i_factory_code = c.team_i_factory_code
    UNION ALL
    SELECT 'group', p.group_id::bigint, 'chua', 'part', c.part_id::bigint, 1,
           greatest(c.i_dte_log_i, p.i_dte_log_i)::date,
           least(CASE WHEN c.i_state = 'DELETED' AND c.i_dte_log_u > c.i_dte_log_i THEN c.i_dte_log_u::date END,
                 CASE WHEN p.i_state = 'DELETED' AND p.i_dte_log_u > p.i_dte_log_i THEN p.i_dte_log_u::date END),
           'hieu_luc', NULL
    FROM public.t_md_part c
    JOIN public.t_md_group p ON p.group_id = c.group_id AND p.i_factory_code = c.group_i_factory_code
    UNION ALL
    SELECT 'part', p.part_id::bigint, 'chua', 'line', c.line_id::bigint, 1,
           greatest(c.i_dte_log_i, p.i_dte_log_i)::date,
           least(CASE WHEN c.i_state = 'DELETED' AND c.i_dte_log_u > c.i_dte_log_i THEN c.i_dte_log_u::date END,
                 CASE WHEN p.i_state = 'DELETED' AND p.i_dte_log_u > p.i_dte_log_i THEN p.i_dte_log_u::date END),
           'hieu_luc', NULL
    FROM public.t_md_line c
    JOIN public.t_md_part p ON p.part_id = c.part_id AND p.i_factory_code = c.part_i_factory_code
    UNION ALL
    -- process tro line nha may khac (DJVN 1 dong DELETED) khong noi duoc -> khong canh, van la nut
    SELECT 'line', p.line_id::bigint, 'chua', 'process', c.process_id::bigint, 1,
           greatest(c.i_dte_log_i, p.i_dte_log_i)::date,
           least(CASE WHEN c.i_state = 'DELETED' AND c.i_dte_log_u > c.i_dte_log_i THEN c.i_dte_log_u::date END,
                 CASE WHEN p.i_state = 'DELETED' AND p.i_dte_log_u > p.i_dte_log_i THEN p.i_dte_log_u::date END),
           'hieu_luc', NULL
    FROM public.t_md_process c
    JOIN public.t_md_line p ON p.line_id = c.line_id AND p.i_factory_code = c.line_i_factory_code
    UNION ALL
    SELECT 'process', p.process_id::bigint, 'chua', 'work_station', c.workstation_id::bigint, 1,
           greatest(c.i_dte_log_i, p.i_dte_log_i)::date,
           least(CASE WHEN c.i_state = 'DELETED' AND c.i_dte_log_u > c.i_dte_log_i THEN c.i_dte_log_u::date END,
                 CASE WHEN p.i_state = 'DELETED' AND p.i_dte_log_u > p.i_dte_log_i THEN p.i_dte_log_u::date END),
           'hieu_luc', NULL
    FROM public.t_md_work_station c
    JOIN public.t_md_process p ON p.process_id = c.process_id AND p.i_factory_code = c.pr_i_factory_code
    UNION ALL
    -- May gan vao tram (cot tram cua t_md_equipment_id); may khong gan tram chi la nut
    SELECT 'work_station', p.workstation_id::bigint, 'chua', 'equipment', c.i_equipment_id_id::bigint, 1,
           greatest(c.i_dte_log_i, p.i_dte_log_i)::date,
           least(CASE WHEN c.i_state = 'DELETED' AND c.i_dte_log_u > c.i_dte_log_i THEN c.i_dte_log_u::date END,
                 CASE WHEN p.i_state = 'DELETED' AND p.i_dte_log_u > p.i_dte_log_i THEN p.i_dte_log_u::date END),
           'hieu_luc', NULL
    FROM public.t_md_equipment_id c
    JOIN public.t_md_work_station p
      ON p.workstation_id = c.i_equipment_workstation_id AND p.i_factory_code = c.workstation_i_factory_code
    UNION ALL
    -- BOM: mot cap cha -> con co the lap o nhieu top model (BOM da trai phang) -> MOT canh, n_rows = so top model,
    -- bom_level = level nho nhat. Chi cap noi duoc ca hai vat tu (parent_code / child_code cua dim_bom da noi theo
    -- id + nha may). Khong loc trang thai dong BOM (dim_bom giu moi dong; raw 26/09: 0 dong DELETED ca hai nha may).
    -- Hieu luc: first = i_valid_from SOM NHAT cua cac dong trai phang (cap nay co tu khi top model dau tien co no).
    -- i_valid_from la chuoi -> chi ep kieu khi dung dang VA la ngay co that; rac -> NULL, khong lam hong ca lan dung.
    -- KHONG dung t_md_bom.i_valid_from (dong model, khong phai cap cha-con) hay flatting_bom.i_dte_log_i (ngay MES
    -- trai phang lai, khong phai ngay hieu luc). last NULL: MES khong ghi valid_to cho dong trai phang.
    -- valid_from khong co trong dim_bom -> noi lai theo i_bom_id (duy nhat: raw 26/09 738/738 TMS, 11.601/11.601 DJVN;
    -- id trung da la loi --check cua dim_bom).
    SELECT 'material', b.parent_material_id::bigint, 'bom_con', 'material', b.child_material_id::bigint,
           count(DISTINCT b.top_material_id), min(f.valid_from), NULL, 'hieu_luc', min(b.level)::integer
    FROM mes_core_new.dim_bom b
    LEFT JOIN (SELECT x.i_bom_id,
                      CASE WHEN btrim(x.i_valid_from) ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
                                AND pg_input_is_valid(btrim(x.i_valid_from), 'date')
                           THEN btrim(x.i_valid_from)::date END AS valid_from
               FROM public.t_md_flatting_bom x) f ON f.i_bom_id = b.bom_id
    WHERE b.parent_code IS NOT NULL AND b.child_code IS NOT NULL
    GROUP BY b.parent_material_id, b.child_material_id
    UNION ALL
    -- PO: su kien. first = moc SOM NHAT, last = moc MUON NHAT trong (ke hoach, bat dau thuc te, ket thuc thuc te). Ket
    -- thuc nam trong first de PO khong ke hoach / thieu ngay bat dau ma co ngay ket thuc van du hai moc (B36 vong 3).
    -- least/greatest bo qua NULL: PO chua chay (actual_* NULL) van co ngay ke hoach; PO
    -- chay som hon ke hoach van mo tu ngay chay that. PO khong ke hoach (plan_date NULL — luat B03x cho di qua) ma chua
    -- chay -> first/last NULL, khong doan; --check chi dem (raw 26/09: 0 PO khong co plan_date ca hai nha may).
    SELECT 'po', o.po_id::bigint, 'po_tren_line', 'line', o.line_id::bigint, 1,
           least(o.plan_date, o.actual_start::date, o.actual_end::date),
           greatest(o.plan_date, o.actual_start::date, o.actual_end::date), 'su_kien', NULL
    FROM mes_core_new.fact_production_order o
    WHERE o.line_code IS NOT NULL
    UNION ALL
    -- PO lam model: model = vat tu cha cua dong t_md_bom ma PO tro toi (core_20), model_code co nghia la noi duoc
    SELECT 'po', o.po_id::bigint, 'po_lam_model', 'material', o.model_material_id::bigint, 1,
           least(o.plan_date, o.actual_start::date, o.actual_end::date),
           greatest(o.plan_date, o.actual_start::date, o.actual_end::date), 'su_kien', NULL
    FROM mes_core_new.fact_production_order o
    WHERE o.model_code IS NOT NULL
    UNION ALL
    -- NCC da nhap vat tu: SUY tu nhap mua, KHONG phai danh muc NCC - vat tu. Danh muc do nam o bang bao gia
    -- (quotation) cua MES, chua nap vao raw -> se thanh canh rieng 'ncc_bao_gia' (B06b); ten 'ncc_da_nhap' giu nghia
    -- "da tung nhap", khong phai "duoc phep cung cap". Mot canh = co it nhat mot lan nhap mua (fact_stock_move kind
    -- 'GR', move_type 'purchase': da bo DELETED + moc go-live DJVN) vat tu do tu NCC do.
    -- n_rows = so lan nhap, first/last_date = ngay nhap dau / cuoi (ngay NULL khong tinh vao hai moc).
    -- Su kien: cap chi co lan nhap khong ngay thi first/last NULL (khong doan ngay) -> --check chi dem.
    -- B04n: Chi GR: canh la "NCC da GIAO vat tu". RT tren phieu mua la NVL tra lai kho (chu SP 29/09): TINH la nhap
    -- o K16/so nhap, nhung khong phai mot lan NCC giao hang. RT am 2024 la du lieu dau trien khai. Cong RT vao day se
    -- dem sai n_rows/first/last_date.
    SELECT 'partner', m.partner_id::bigint, 'ncc_da_nhap', 'material', m.material_id::bigint, count(*), min(m.date),
           max(m.date), 'su_kien', NULL
    FROM mes_core_new.fact_stock_move m
    WHERE m.kind = 'GR' AND m.move_type = 'purchase' AND m.partner_id IS NOT NULL AND m.material_code IS NOT NULL
    GROUP BY m.partner_id, m.material_id
) e;
CREATE INDEX ON mes_core_new.kg_edge (src_type, src_id);
CREATE INDEX ON mes_core_new.kg_edge (dst_type, dst_id);
