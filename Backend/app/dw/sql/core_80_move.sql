-- B03e2a: NHAP / XUAT KHO THEO NHAN (fact_stock_move). Mot dong = mot lan nhap (kind 'GR', nguon
-- t_good_receipt_result) hoac mot lan xuat (kind 'GI', nguon t_good_issue_result). Khoa: (kind, src_id).
--
-- Moi dong result tro MOT ke hoach (t_md_good_receipt_plan / t_md_good_issue_plan: vat tu, so phieu, loai),
-- moi ke hoach thuoc DUNG MOT bang con -> move_type:
--   GR: t_md_purchase_gr_plan  -> 'purchase'   (mua hang: NCC, so don mua)
--       t_md_production_gr_plan -> 'production' (nhap thanh pham tu san xuat: line, PO)
--   GI: t_md_shipping_gi_plan  -> 'shipping'   (xuat ban: khach, so SO)
--       t_md_production_gi_plan -> 'production' (xuat cho san xuat: line, PO)
-- Raw 20/09: 0 dong result mo coi ke hoach, 0 ke hoach nam o ca hai bang con; ke hoach khong co bang con
-- (TMS 55) khong co dong result nao. Noi LEFT JOIN: mo coi van giu dong (dem khop raw), material_code /
-- move_type NULL -> --check bao NOT NULL thay vi mat dong am tham.
-- object_type = ma gr_type / gi_type cua MES (D020xxx), CHUA co ten (cho B03h) — khong tu dat ten doan.
--
-- :gr_filter / :gi_filter = build_core.move_filter(kind, nha may): bo DELETED (giu HIDDEN) + moc go-live
-- (DJVN tu 2026-06, cat theo ngay cua CHINH dong = cot `date` duoi day). Ngay NULL DI QUA moc.
--
-- NHAN NHAP KHONG TRUNG (chu san pham 21/09: nhan khong the trung trong mot nha may): moi label_id chi giu
-- lan nhap id nho nhat. LOC TRUOC, KHU SAU: dong DELETED / truoc moc co id nho hon khong duoc gianh cho.
-- Raw 20/09: TMS 1 nhan (id 213/214, cach 0,1 giay, y het) -> bo 214; DJVN 0.
-- Nhan XUAT nhieu lan la binh thuong (xuat tung phan) -> giu het. TMS co 75 dong GI y het nhau cach < 2 giay:
-- dieu phoi quyet giu so raw, --check chi dem.
--
-- Dong nhap THIEU ngay + so luong + so nhan (TMS 10.122 / DJVN 73.577 dong song): van giu, date/qty NULL
-- (di qua moc go-live nhu moi ngay NULL). Tong nhap theo thang se THIEU cac dong nay — luat xu ly cho chu
-- san pham (B03e2b); --check dem theo thang ghi log.
--
-- date = ngay nhap/xuat MES ghi (chuoi -> ::date, DateStyle ISO co dinh o build_core). Chuoi rac -> ca lan
-- dung ROLLBACK, DATE_HINT chi lenh tim dong hong. log_time = luc ghi dong (i_dte_log_i), khong phai ngay nhap.
-- qty ::numeric o ca hai nhanh (GI raw la double): cong nhap/xuat khong bi sai so float.
-- Don vi: danh muc vat tu -> t_md_uom qua khoa ngoai (i_main_unit, main_i_factory_code) nhu buoc `cu` cua
-- core_70 (upper/trim, uom DELETED khong dung). Noi thang theo id vat tu cua ke hoach (duy nhat) -> khong
-- nhan dong; danh muc vat tu giu moi trang thai (vat tu cu da an/xoa van phai ra ma).
-- KHONG lay: gia ban va ty gia/tien te cua ke hoach xuat (chu san pham 21/09: gia khong vao mes_core), luong
-- duyet va noi dung HTML cua ke hoach, ghi chu tu do (remark/teco_remark), nguoi phu trach vi tri kho,
-- i_usr_log_* (danh tinh nguoi ghi).
CREATE TABLE mes_core_new.fact_stock_move AS
WITH r AS (
    SELECT r.gr_result_id, r.i_gr_plan_id, r.gr_plan_factory_code, r.label_id, r.label_no, r.lot_no,
           r.bin_id, r.bin_factory_code, r.i_good_receipt_date, r.i_good_receipt_qty, r.i_dte_log_i, r.i_state,
           row_number() OVER (PARTITION BY r.label_id ORDER BY r.gr_result_id) AS rn
    FROM public.t_good_receipt_result r
    WHERE :gr_filter
)
SELECT :'factory'::text                   AS factory,
       r.gr_result_id                     AS src_id,
       'GR'::text                         AS kind,
       CASE WHEN pu.i_gr_plan_id IS NOT NULL THEN 'purchase'
            WHEN pg.i_gr_plan_id IS NOT NULL THEN 'production' END::text AS move_type,
       p.gr_type                          AS object_type,
       r.i_good_receipt_date::date        AS date,
       r.i_dte_log_i                      AS log_time,
       p.i_gr_plan_id                     AS plan_id,
       p.gr_no                            AS plan_no,
       p.order_no,
       p.material_id,
       m.i_code                           AS material_code,
       m.i_name                           AS material_name,
       nullif(upper(trim(u.i_code)), '')  AS unit,
       r.i_good_receipt_qty::numeric      AS qty,
       b.i_code                           AS bin_code,
       b.i_name                           AS bin_name,
       r.label_no,
       r.lot_no,
       pt.i_code                          AS partner_code,
       pu.pur_order_no,
       NULL::text                         AS so_no,
       l.i_code                           AS line_code,
       o.i_prod_order_no                  AS po_no,
       r.i_state                          AS state
FROM r
LEFT JOIN public.t_md_good_receipt_plan p
       ON p.i_gr_plan_id = r.i_gr_plan_id AND p.i_factory_code = r.gr_plan_factory_code
LEFT JOIN public.t_md_purchase_gr_plan pu
       ON pu.i_gr_plan_id = p.i_gr_plan_id AND pu.i_factory_code = p.i_factory_code
LEFT JOIN public.t_md_production_gr_plan pg
       ON pg.i_gr_plan_id = p.i_gr_plan_id AND pg.i_factory_code = p.i_factory_code
LEFT JOIN public.t_md_material_master m
       ON m.i_material_master_id = p.material_id AND m.i_factory_code = p.material_factory_code
LEFT JOIN public.t_md_uom u
       ON u.i_uom_id = m.i_main_unit AND u.i_factory_code = m.main_i_factory_code AND u.i_state <> 'DELETED'
LEFT JOIN public.t_md_bin b
       ON b.i_bin_id = r.bin_id AND b.i_factory_code = r.bin_factory_code
LEFT JOIN public.t_partner_code pt
       ON pt.i_partner_code_id = pu.supplier_id AND pt.i_factory_code = pu.supplier_factory_code
LEFT JOIN public.t_md_line l
       ON l.line_id = pg.line_id AND l.i_factory_code = pg.line_factory_code
LEFT JOIN public.t_md_production_order o
       ON o.i_prod_order_id = pg.prod_order_id AND o.i_factory_code = pg.prod_order_factory_code
-- nhan NULL khong co gi de biet la trung -> khong khu (raw 20/09: 0 dong)
WHERE r.rn = 1 OR r.label_id IS NULL
UNION ALL
SELECT :'factory'::text                   AS factory,
       g.gi_result_id,
       'GI'::text,
       CASE WHEN sh.i_gi_plan_id IS NOT NULL THEN 'shipping'
            WHEN pg.i_gi_plan_id IS NOT NULL THEN 'production' END::text,
       p.gi_type,
       g.i_good_issue_date::date,
       g.i_dte_log_i,
       p.i_gi_plan_id,
       p.gi_no,
       p.order_no,
       p.material_id,
       m.i_code,
       m.i_name,
       nullif(upper(trim(u.i_code)), ''),
       g.gi_qty::numeric,
       b.i_code,
       b.i_name,
       g.label_no,
       -- bang xuat khong co lo
       NULL::text,
       pt.i_code,
       NULL::text,
       sh.so_no,
       l.i_code,
       o.i_prod_order_no,
       g.i_state
FROM public.t_good_issue_result g
LEFT JOIN public.t_md_good_issue_plan p
       ON p.i_gi_plan_id = g.i_gi_plan_id AND p.i_factory_code = g.gi_plan_factory_code
LEFT JOIN public.t_md_shipping_gi_plan sh
       ON sh.i_gi_plan_id = p.i_gi_plan_id AND sh.i_factory_code = p.i_factory_code
LEFT JOIN public.t_md_production_gi_plan pg
       ON pg.i_gi_plan_id = p.i_gi_plan_id AND pg.i_factory_code = p.i_factory_code
LEFT JOIN public.t_md_material_master m
       ON m.i_material_master_id = p.material_id AND m.i_factory_code = p.material_factory_code
LEFT JOIN public.t_md_uom u
       ON u.i_uom_id = m.i_main_unit AND u.i_factory_code = m.main_i_factory_code AND u.i_state <> 'DELETED'
LEFT JOIN public.t_md_bin b
       ON b.i_bin_id = g.bin_id AND b.i_factory_code = g.bin_factory_code
LEFT JOIN public.t_partner_code pt
       ON pt.i_partner_code_id = sh.supplier_id AND pt.i_factory_code = sh.supplier_factory_code
LEFT JOIN public.t_md_line l
       ON l.line_id = pg.line_id AND l.i_factory_code = pg.line_factory_code
LEFT JOIN public.t_md_production_order o
       ON o.i_prod_order_id = pg.i_prod_order_id AND o.i_factory_code = pg.prod_order_factory_code
WHERE :gi_filter;
CREATE INDEX ON mes_core_new.fact_stock_move (kind, date);
CREATE INDEX ON mes_core_new.fact_stock_move (material_code);
CREATE INDEX ON mes_core_new.fact_stock_move (label_no);
