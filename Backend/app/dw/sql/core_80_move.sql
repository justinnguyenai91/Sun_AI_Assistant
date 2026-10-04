-- B03e2a: NHAP / XUAT KHO THEO NHAN (fact_stock_move). Mot dong = mot lan nhap (kind 'GR', nguon
-- t_good_receipt_result) hoac mot lan xuat (kind 'GI', nguon t_good_issue_result). Khoa: (kind, src_id).
--
-- Moi dong result tro MOT ke hoach (t_md_good_receipt_plan / t_md_good_issue_plan: vat tu, so phieu, loai),
-- moi ke hoach thuoc DUNG MOT bang con -> move_type:
--   GR: t_md_purchase_gr_plan  -> 'purchase'   (mua hang: NCC, so don mua)
--       t_md_production_gr_plan -> 'production' (nhap thanh pham tu san xuat: line, PO)
--   GI: t_md_shipping_gi_plan  -> 'shipping'   (xuat ban: khach, so SO)
--       t_md_production_gi_plan -> 'production' (xuat cho san xuat: line, PO)
--   RT: t_stock_movement_adjustment_history (B04k, chu SP 29/09 — ngoai le duy nhat cua luat khong nap *_history):
--       nhap kho SX RETURN (gr_type D020004) KHONG ghi dong nao vao t_good_receipt_result, so nhap that chi co o day.
--       Chi operation_type D026012 RETURN / D026013 CANCEL RETURN co i_gr_plan_id (:rt_filter), qty = stock_qty_change
--       GIU DAU (CANCEL am), date = (process_time UTC + 7 gio)::date, qty_source 'adj_history', move_type theo bang
--       con cua ke hoach nhu GR. Cong nhap cua mot phieu = GR + RT.
-- Raw 20/09: 0 dong result mo coi ke hoach, 0 ke hoach nam o ca hai bang con; ke hoach khong co bang con
-- (TMS 55) khong co dong result nao. Noi LEFT JOIN: mo coi van giu dong (dem khop raw), material_code /
-- move_type NULL -> --check bao NOT NULL thay vi mat dong am tham.
-- object_type = ma gr_type / gi_type cua MES (D020xxx), CHUA co ten (cho B03h) — khong tu dat ten doan.
--
-- :gr_filter / :gi_filter = build_core.move_filter(kind, nha may): bo DELETED (giu HIDDEN) + moc go-live
-- (DJVN tu 2026-06, cat theo ngay cua CHINH dong = cot `date` duoi day). Ngay NULL DI QUA moc.
-- B09c2b6 (chu SP 04/10): bo loc ca ba nhanh con bo dong cua nhan DELETED hoac dot in (t_label_detail) DELETED
-- (build_core.label_live, cung luat core_75 / core_90). Raw 03/10: DJVN 59 dong nhap + 9 dong xuat, TMS 0.
--
-- NHAN NHAP KHONG TRUNG (chu san pham 21/09: nhan khong the trung trong mot nha may): moi label_id chi giu
-- lan nhap id nho nhat. LOC TRUOC, KHU SAU: dong DELETED / truoc moc co id nho hon khong duoc gianh cho.
-- Raw 20/09: TMS 1 nhan (id 213/214, cach 0,1 giay, y het) -> bo 214; DJVN 0.
-- Nhan XUAT nhieu lan la binh thuong (xuat tung phan) -> giu het. TMS co 75 dong GI y het nhau cach < 2 giay:
-- dieu phoi quyet giu so raw, --check chi dem.
--
-- DONG NHAP THIEU ngay + so luong + so nhan (B03e2b, chu san pham duyet 24/09: la lan nhap THAT). Raw 20/09 dong
-- song thieu ca ba cung luc: TMS 10.122 / DJVN 73.577 (0 dong thieu mot phan). Ban ghi ton cua CHINH nhan do trong
-- t_stock_movement co du: CTE `sm` = t_stock_movement qua :onhand_filter (cung bo loc voi core_90: bo DELETED),
-- moi label_id giu dong id nho nhat (LOC TRUOC KHU SAU nhu core_90 — dong DELETED id nho hon khong gianh cho), noi
-- theo (label_id, label_factory_code). Khu theo label_id KHONG kem nha may vi moi DB raw chi chua MOT nha may; neu
-- sau nay gop nhieu nha may vao mot DB thi phai khu theo (label_id, label_factory_code).
-- Khi dong result KHONG co so luong ma noi duoc sm CO gr_qty:
--   date     = (sm.gr_date + 7 gio)::date — gr_date la gio UTC (tien le core_95; raw 20/09 so voi ngay result o
--              dong co ca hai, dem tren MOI dong song (chua cat moc): +7 gio lech TMS 36 / DJVN 141 dong, khong cong
--              lech 11.009 / 14.950. --check dem SAU moc go-live nen DJVN in 131)
--   qty      = sm.gr_qty::numeric
--   label_no = t_label.label_no cua nhan (raw 20/09 co 100%)
-- qty_source ghi so luong lay tu dau: 'result' (dong result co so), 'stock_movement' (lay tu sm), NULL (khong co ca
-- hai: DJVN 45 dong nhan chi con sm DELETED -> giu NULL; B03e2e chot 24/09: chu san pham khong lay so tu DELETED). Khop 20/09: TMS 10.122
-- (100%) / DJVN 73.532. Mot khi ngay lay duoc thi moc go-live cat theo ngay do (DJVN 227 dong truoc 06/2026 bi cat).
-- :gr_filter chay SAU khi noi sm (bieu thuc ngay tham chieu sm) nhung van TRUOC khu nhan nhap trung.
--
-- date = ngay nhap/xuat MES ghi (chuoi -> ::date, DateStyle ISO co dinh o build_core). Chuoi rac -> ca lan
-- dung ROLLBACK, DATE_HINT chi lenh tim dong hong. log_time = luc ghi dong (i_dte_log_i), khong phai ngay nhap.
-- Xuat thieu ngay (DJVN 2 dong 137887/137888): date = ngay VN cua luc ghi (i_dte_log_i UTC + 7 gio) — co ngay de
-- moc go-live cat (ca hai 04/2026 -> bi cat), khong de NULL lot qua moc.
-- Bieu thuc ngay cua ca hai nhanh phai GIONG HET build_core.MOVE_SOURCE (test kiem): moc cat theo no.
-- qty ::numeric o ca hai nhanh (GI raw la double): cong nhap/xuat khong bi sai so float.
-- Don vi: danh muc vat tu -> t_md_uom qua khoa ngoai (i_main_unit, main_i_factory_code) nhu buoc `cu` cua
-- core_70 (upper/trim, uom DELETED khong dung). Noi thang theo id vat tu cua ke hoach (duy nhat) -> khong
-- nhan dong; danh muc vat tu giu moi trang thai (vat tu cu da an/xoa van phai ra ma).
-- KHONG lay: gia ban va ty gia/tien te cua ke hoach xuat (chu san pham 21/09: gia khong vao mes_core), luong
-- duyet va noi dung HTML cua ke hoach, ghi chu tu do (remark/teco_remark), nguoi phu trach vi tri kho,
-- i_usr_log_* (danh tinh nguoi ghi).
-- B04k: DB raw nap truoc B04k khong co bang lich su -> bao dung ten bang va cach sua thay vi loi "relation does not exist"
DO $$BEGIN IF to_regclass('public.t_stock_movement_adjustment_history') IS NULL THEN RAISE EXCEPTION
'raw thieu bang t_stock_movement_adjustment_history (nap truoc B04k) - chay load_raw de nap lai roi dung lai'; END IF; END$$;
CREATE TABLE mes_core_new.fact_stock_move AS
WITH sm AS (
    SELECT s.stock_movement_id, s.label_id, s.label_factory_code, s.gr_date, s.gr_qty,
           row_number() OVER (PARTITION BY s.label_id ORDER BY s.stock_movement_id) AS rn
    FROM public.t_stock_movement s
    WHERE :onhand_filter
),
r AS (
    -- ban ghi ton chi thay the khi dong result thieu so luong VA noi duoc sm CO so luong: ca ngay, so luong, so nhan
    -- cung mot nguon (khong ghep ngay cua dong nay voi so luong cua dong kia). sm gr_qty NULL (raw 20/09: 0 dong) thi
    -- khong thay gi: giu ngay/so nhan cua result, qty_source NULL — khong co dong 'stock_movement' ma qty NULL.
    SELECT r.gr_result_id, r.i_gr_plan_id, r.gr_plan_factory_code, r.label_id, r.lot_no,
           r.bin_id, r.bin_factory_code, r.i_dte_log_i, r.i_state,
           CASE WHEN r.i_good_receipt_qty IS NULL AND sm.stock_movement_id IS NOT NULL AND sm.gr_qty IS NOT NULL THEN (sm.gr_date + interval '7 hours')::date ELSE r.i_good_receipt_date::date END AS mv_date,
           CASE WHEN r.i_good_receipt_qty IS NULL AND sm.stock_movement_id IS NOT NULL AND sm.gr_qty IS NOT NULL THEN sm.gr_qty::numeric
                ELSE r.i_good_receipt_qty::numeric END AS mv_qty,
           CASE WHEN r.i_good_receipt_qty IS NULL AND sm.stock_movement_id IS NOT NULL AND sm.gr_qty IS NOT NULL THEN tl.label_no
                ELSE r.label_no END AS mv_label_no,
           CASE WHEN r.i_good_receipt_qty IS NOT NULL THEN 'result'
                WHEN sm.stock_movement_id IS NOT NULL AND sm.gr_qty IS NOT NULL THEN 'stock_movement' END::text AS qty_source,
           row_number() OVER (PARTITION BY r.label_id ORDER BY r.gr_result_id) AS rn
    FROM public.t_good_receipt_result r
    LEFT JOIN sm
           ON sm.label_id = r.label_id AND sm.label_factory_code = r.label_factory_code AND sm.rn = 1
    -- nhan giu moi trang thai (nhu core_90): nhan DELETED/HIDDEN van cho so nhan cua dong nhap song
    LEFT JOIN public.t_label tl
           ON tl.label_id = r.label_id AND tl.i_factory_code = r.label_factory_code
    WHERE :gr_filter
)
SELECT :'factory'::text                   AS factory,
       r.gr_result_id                     AS src_id,
       'GR'::text                         AS kind,
       CASE WHEN pu.i_gr_plan_id IS NOT NULL THEN 'purchase'
            WHEN pg.i_gr_plan_id IS NOT NULL THEN 'production' END::text AS move_type,
       p.gr_type                          AS object_type,
       r.mv_date                          AS date,
       r.i_dte_log_i                      AS log_time,
       p.i_gr_plan_id                     AS plan_id,
       p.gr_no                            AS plan_no,
       p.order_no,
       p.material_id,
       m.i_code                           AS material_code,
       m.i_name                           AS material_name,
       nullif(upper(trim(u.i_code)), '')  AS unit,
       r.mv_qty                           AS qty,
       r.qty_source,
       b.i_code                           AS bin_code,
       b.i_name                           AS bin_name,
       r.mv_label_no                      AS label_no,
       r.lot_no,
       -- B06: id doi tac (ma doi tac TRUNG: canh NCC -> vat tu cua kg_edge phai noi theo id, khong theo ma)
       pt.i_partner_code_id               AS partner_id,
       pt.i_code                          AS partner_code,
       pu.pur_order_no,
       NULL::text                         AS so_no,
       l.i_code                           AS line_code,
       o.i_prod_order_no                  AS po_no,
       r.i_state                          AS state,
       -- B40a: id chuyen / PO + nha may cua PO cho canh xuat kho cua kg_edge (core_98_kg_n4): noi theo (id, nha may),
       -- khong theo ma (line_code / po_no trung giua nha may). line_id la id tran cua ke hoach: line_code NULL = khong
       -- noi duoc danh muc. po_id / po_factory_code chi co khi PO noi duoc raw (ke ca PO DELETED — _KG_PO loai sau).
       pg.line_id::bigint                 AS line_id,
       o.i_prod_order_id::bigint          AS po_id,
       o.i_factory_code::text             AS po_factory_code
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
       coalesce(g.i_good_issue_date::date, (g.i_dte_log_i + interval '7 hours')::date),
       g.i_dte_log_i,
       p.i_gi_plan_id,
       p.gi_no,
       p.order_no,
       p.material_id,
       m.i_code,
       m.i_name,
       nullif(upper(trim(u.i_code)), ''),
       g.gi_qty::numeric,
       CASE WHEN g.gi_qty IS NOT NULL THEN 'result' END::text,
       b.i_code,
       b.i_name,
       g.label_no,
       -- bang xuat khong co lo
       NULL::text,
       pt.i_partner_code_id,
       pt.i_code,
       NULL::text,
       sh.so_no,
       l.i_code,
       o.i_prod_order_no,
       g.i_state,
       -- ke hoach xuat cho SX ghi PO o cot i_prod_order_id (ke hoach nhap: prod_order_id)
       pg.line_id::bigint,
       o.i_prod_order_id::bigint,
       o.i_factory_code::text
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
WHERE :gi_filter
UNION ALL
-- B04k: nhap SX RETURN (xem dau file). Moi dong lich su la mot lan nhap (RETURN, qty duong) hoac huy nhap (CANCEL
-- RETURN, qty am) — giu dau de cong ra so nhap rong. KHONG khu theo nhan: mot nhan RETURN roi CANCEL roi RETURN lai la
-- ba dong that. Bang lich su khong co lo, khong co so nhan -> so nhan lay tu t_label.
SELECT :'factory'::text,
       h.stock_mov_adj_his_id,
       'RT'::text,
       CASE WHEN pu.i_gr_plan_id IS NOT NULL THEN 'purchase'
            WHEN pg.i_gr_plan_id IS NOT NULL THEN 'production' END::text,
       p.gr_type,
       (h.process_time + interval '7 hours')::date,
       h.i_dte_log_i,
       p.i_gr_plan_id,
       p.gr_no,
       p.order_no,
       p.material_id,
       m.i_code,
       m.i_name,
       nullif(upper(trim(u.i_code)), ''),
       h.stock_qty_change::numeric,
       'adj_history'::text,
       b.i_code,
       b.i_name,
       tl.label_no,
       NULL::text,
       pt.i_partner_code_id,
       pt.i_code,
       pu.pur_order_no,
       NULL::text,
       l.i_code,
       o.i_prod_order_no,
       h.i_state,
       pg.line_id::bigint,
       o.i_prod_order_id::bigint,
       o.i_factory_code::text
FROM public.t_stock_movement_adjustment_history h
LEFT JOIN public.t_md_good_receipt_plan p
       ON p.i_gr_plan_id = h.i_gr_plan_id AND p.i_factory_code = h.gr_plan_factory_code
LEFT JOIN public.t_md_purchase_gr_plan pu
       ON pu.i_gr_plan_id = p.i_gr_plan_id AND pu.i_factory_code = p.i_factory_code
LEFT JOIN public.t_md_production_gr_plan pg
       ON pg.i_gr_plan_id = p.i_gr_plan_id AND pg.i_factory_code = p.i_factory_code
LEFT JOIN public.t_md_material_master m
       ON m.i_material_master_id = p.material_id AND m.i_factory_code = p.material_factory_code
LEFT JOIN public.t_md_uom u
       ON u.i_uom_id = m.i_main_unit AND u.i_factory_code = m.main_i_factory_code AND u.i_state <> 'DELETED'
LEFT JOIN public.t_md_bin b
       ON b.i_bin_id = h.bin_id AND b.i_factory_code = h.bin_factory_code
LEFT JOIN public.t_label tl
       ON tl.label_id = h.label_id AND tl.i_factory_code = h.label_factory_code
LEFT JOIN public.t_partner_code pt
       ON pt.i_partner_code_id = pu.supplier_id AND pt.i_factory_code = pu.supplier_factory_code
LEFT JOIN public.t_md_line l
       ON l.line_id = pg.line_id AND l.i_factory_code = pg.line_factory_code
LEFT JOIN public.t_md_production_order o
       ON o.i_prod_order_id = pg.prod_order_id AND o.i_factory_code = pg.prod_order_factory_code
WHERE :rt_filter;
CREATE INDEX ON mes_core_new.fact_stock_move (kind, date);
CREATE INDEX ON mes_core_new.fact_stock_move (material_code);
CREATE INDEX ON mes_core_new.fact_stock_move (label_no);
