-- B03e3: TON THEO NHAN (fact_stock_onhand). Mot dong = mot nhan con song trong t_stock_movement — ANH CHUP
-- ton tai luc backup (as_of = ngay cua DB raw), KHONG phai su kien. Bang rieng, khong gop vao fact_stock_move
-- (nhap/xuat la su kien theo ngay, day la so du tai mot thoi diem: cong hai bang la dem hai lan).
--
-- :onhand_filter = build_core.onhand_filter(nha may): CHI bo DELETED (giu HIDDEN), KHONG cat moc go-live —
-- ton hom nay cua nhan nhap truoc moc van la hang dang nam trong kho (DJVN 1.578 nhan con ton gr_date < 06/2026,
-- 1.351.820,29). Thay vao do gan co before_go_live (gr_date < moc, -v onhand_go_live = 'YYYY-MM-DD' hoac '').
-- Chu san pham 23/09: do la ton dau ky THAT nap luc trien khai -> TINH vao ton hien tai; co chi de truy vet,
-- bao cao KHONG mac dinh loai.
-- gr_date NULL -> before_go_live = false (khong biet ngay thi khong gan nhan "truoc moc").
--
-- NHAN KHONG TRUNG (luat 21/09): moi label_id giu dong stock_movement_id nho nhat, LOC TRUOC KHU SAU. Raw 20/09
-- nhan trung chi o dong DELETED (TMS 90 / DJVN 89) -> sau loc 0 trung; khu van phai co de mot lan MES ghi doi
-- khong nhan ton len hai.
--
-- stock_qty = so MES (ton hien tai). KHONG tinh lai tu gr_qty - total_gi_qty: hai ben lech TMS 3.427 / DJVN 11.026
-- dong (DJVN ADJUST D026006 9.787 dong, +4.522.261,84) — ADJUST/BLOCK/MOVE doi ton ma khong qua nhap/xuat.
-- --check chi log phep so do.
-- stock_status giu MA MES (D025001 = NORMAL, D025002 = BLOCKED theo t_common_code); blocked = hang bi khoa,
-- khong dung duoc — cau hoi "con bao nhieu" phai tach rieng, khong cong chung.
--
-- VAT TU — DUONG TAM: chu san pham chot 23/09 vat tu cua nhan lay THEO NHAN (label_id -> t_label.label_detail_id
-- -> t_label_detail.i_material_id), vi nhieu nghiep vu chinh dang khong co ke hoach (SPLIT, GR w/t PO...). Hai bang
-- nhan chua nap -> B03e3c se thay ca doan duoi bang duong theo nhan. Cho toi luc do:
-- t_stock_movement khong co vat tu, chi co i_gr_plan_id -> t_md_good_receipt_plan -> danh muc vat tu
-- -> t_md_uom (giong core_80). Thieu ke hoach nhap (TMS 78 / DJVN 25.263 dong i_gr_plan_id NULL) thi lay vat
-- tu qua ke hoach cua lan XUAT dau tien cua nhan (gi_result_id nho nhat, khong DELETED) — raw 20/09 moi nhan
-- chi xuat mot vat tu (0 xung dot) -> go duoc TMS 53 / DJVN 14.488; con lai TMS 25 / DJVN 10.775 material_code
-- NULL (cho B03e3c). material_source = 'gr_plan' / 'gi_plan' / NULL.
-- DISTINCT ON nhan o CTE rieng TRUOC khi noi: noi thang t_good_issue_result (xuat tung phan, nhieu dong/nhan)
-- se nhan dong ton.
-- label_no: t_stock_movement khong co -> lay tu dong nhap cua nhan, khong co thi tu dong xuat.
-- Moi phep noi la LEFT JOIN: dong mo coi van o lai (so dong khop raw), --check dem.
-- KHONG lay: gr_pic, last_gi_pic (ten nguoi nhap/xuat), i_usr_log_* (danh tinh nguoi ghi).
CREATE TABLE mes_core_new.fact_stock_onhand AS
WITH s AS (
    SELECT s.stock_movement_id, s.label_id, s.i_gr_plan_id, s.gr_plan_factory_code, s.bin_id, s.bin_factory_code,
           s.stock_status, s.operation_type, s.gr_date, s.gr_qty, s.total_gi_qty, s.stock_qty, s.last_gi_date,
           s.i_state,
           row_number() OVER (PARTITION BY s.label_id ORDER BY s.stock_movement_id) AS rn
    FROM public.t_stock_movement s
    WHERE :onhand_filter
),
s1 AS (
    -- nhan NULL khong co gi de biet la trung -> khong khu (raw 20/09: 0 dong)
    SELECT s.stock_movement_id, s.label_id, s.i_gr_plan_id, s.gr_plan_factory_code, s.bin_id, s.bin_factory_code,
           s.stock_status, s.operation_type, s.gr_date, s.gr_qty, s.total_gi_qty, s.stock_qty, s.last_gi_date,
           s.i_state
    FROM s WHERE s.rn = 1 OR s.label_id IS NULL
),
gr AS (
    SELECT DISTINCT ON (r.label_id) r.label_id, nullif(trim(r.label_no), '') AS label_no
    FROM public.t_good_receipt_result r
    WHERE r.i_state <> 'DELETED' AND r.label_id IS NOT NULL AND nullif(trim(r.label_no), '') IS NOT NULL
    ORDER BY r.label_id, r.gr_result_id
),
gi_lab AS (
    SELECT DISTINCT ON (g.label_id) g.label_id, nullif(trim(g.label_no), '') AS label_no
    FROM public.t_good_issue_result g
    WHERE g.i_state <> 'DELETED' AND g.label_id IS NOT NULL AND nullif(trim(g.label_no), '') IS NOT NULL
    ORDER BY g.label_id, g.gi_result_id
),
-- lan xuat dau tien cua nhan (moi dong xuat, ke ca khong co label_no): chi dung khi thieu ke hoach nhap
gi1 AS (
    SELECT DISTINCT ON (g.label_id) g.label_id, g.i_gi_plan_id, g.gi_plan_factory_code
    FROM public.t_good_issue_result g
    WHERE g.i_state <> 'DELETED' AND g.label_id IS NOT NULL
    ORDER BY g.label_id, g.gi_result_id
)
SELECT :'factory'::text                                   AS factory,
       :'as_of'::date                                     AS as_of,
       s1.stock_movement_id                               AS src_id,
       s1.label_id,
       coalesce(gr.label_no, gi_lab.label_no)             AS label_no,
       s1.i_gr_plan_id                                    AS plan_id,
       coalesce(m.i_material_master_id, mi.i_material_master_id) AS material_id,
       coalesce(m.i_code, mi.i_code)                      AS material_code,
       coalesce(m.i_name, mi.i_name)                      AS material_name,
       CASE WHEN m.i_material_master_id IS NOT NULL THEN 'gr_plan'
            WHEN mi.i_material_master_id IS NOT NULL THEN 'gi_plan' END::text AS material_source,
       nullif(upper(trim(CASE WHEN m.i_material_master_id IS NOT NULL THEN u.i_code ELSE ui.i_code END)), '') AS unit,
       b.i_code                                           AS bin_code,
       b.i_name                                           AS bin_name,
       s1.stock_status,
       (s1.stock_status = 'D025002')                      AS blocked,
       s1.operation_type,
       s1.gr_date,
       s1.gr_qty::numeric                                 AS gr_qty,
       s1.total_gi_qty::numeric                           AS total_gi_qty,
       s1.stock_qty::numeric                              AS stock_qty,
       s1.last_gi_date,
       coalesce(s1.gr_date < nullif(:'onhand_go_live', '')::date, false) AS before_go_live,
       s1.i_state                                         AS state
FROM s1
LEFT JOIN gr ON gr.label_id = s1.label_id
LEFT JOIN gi_lab ON gi_lab.label_id = s1.label_id
LEFT JOIN public.t_md_good_receipt_plan p
       ON p.i_gr_plan_id = s1.i_gr_plan_id AND p.i_factory_code = s1.gr_plan_factory_code
LEFT JOIN public.t_md_material_master m
       ON m.i_material_master_id = p.material_id AND m.i_factory_code = p.material_factory_code
LEFT JOIN public.t_md_uom u
       ON u.i_uom_id = m.i_main_unit AND u.i_factory_code = m.main_i_factory_code AND u.i_state <> 'DELETED'
-- nhanh xuat chi khi nhanh nhap khong ra vat tu (m NULL): tranh noi thua tren 150k nhan da co vat tu
LEFT JOIN gi1 ON gi1.label_id = s1.label_id AND m.i_material_master_id IS NULL
LEFT JOIN public.t_md_good_issue_plan pi
       ON pi.i_gi_plan_id = gi1.i_gi_plan_id AND pi.i_factory_code = gi1.gi_plan_factory_code
LEFT JOIN public.t_md_material_master mi
       ON mi.i_material_master_id = pi.material_id AND mi.i_factory_code = pi.material_factory_code
LEFT JOIN public.t_md_uom ui
       ON ui.i_uom_id = mi.i_main_unit AND ui.i_factory_code = mi.main_i_factory_code AND ui.i_state <> 'DELETED'
LEFT JOIN public.t_md_bin b
       ON b.i_bin_id = s1.bin_id AND b.i_factory_code = s1.bin_factory_code;
CREATE INDEX ON mes_core_new.fact_stock_onhand (material_code);
CREATE INDEX ON mes_core_new.fact_stock_onhand (label_no);
