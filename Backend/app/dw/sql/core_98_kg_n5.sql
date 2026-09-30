-- B40b (N4 + N6): canh NCC -> VAT TU theo ngay — cau hoi "NCC nao giao vat tu gi ngay nao" va "kiem nhap vat tu cua
-- NCC nao ngay nao ra ket qua gi".
-- File chay SAU core_98_kg.sql / core_98_kg_n1..n4.sql (bang kg_edge da co, cung cot) va TRUOC core_99 doi ten schema;
-- doc fact_stock_move (core_80) va fact_inspection (core_60) vua dung trong mes_core_new.
--
-- Quy uoc:
--  * Hai rel, cung chieu partner -> material, KHONG co nut phieu (so don mua / phieu kiem): mot phieu chi co mot vai
--    dong, nut phieu lam graph phinh ma cau hoi "NCC nao / vat tu nao / ngay nao" khong can; so phieu da nam o fact
--    (pur_order_no) — tra chi tiet thi doc fact theo (NCC, vat tu, ngay) cua canh.
--      - ncc_giao_vat_tu : dong NHAP MUA kind 'GR', move_type 'purchase'. CHI GR: dong RT (RETURN / CANCEL RETURN, B04k)
--                          la tra / huy nhap cua phieu, KHONG phai NCC giao them -> khong canh (cong nhap cua phieu van
--                          la GR + RT o fact_stock_move, khong o graph).
--      - ncc_kiem_nhap   : lan kiem THEO KE HOACH nhap mua (inspect_kind 'plan', move_type 'purchase'). level = MA
--                          qc_result MES (D024001/D024002/D024003) GIU NGUYEN — KHONG suy dat / khong dat (luat
--                          "kiem nhap khong dat" dang cho chu san pham). Ma la / NULL -> khong canh, --check chi dem.
--    NCC = partner_id khac NULL (noi duoc t_partner_code theo (id, nha may) — ma doi tac trung nen theo id), vat tu =
--    material_id khi noi duoc danh muc (material_code khac NULL).
--  * Muc gop: MOT canh moi (hai dau, ngay[, level]) — first_date = last_date = date cua dong. KHONG co ca (bang nhap /
--    kiem khong ghi ca) -> shift NULL, shift_defaulted false. bom_level NULL, time_kind 'su_kien'.
--  * n_rows = so DONG NHAP / so LAN KIEM, KHONG phai so luong: so luong la sum(qty) cua fact (di qua nhieu canh se
--    cong lan).
--  * WHERE cua hai INSERT GIONG HET build_core.KG_EDGE_SUM (test kiem) -> phep cong nguoc so dung tap dong.
INSERT INTO mes_core_new.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date,
                                  time_kind, bom_level, shift, shift_defaulted, level)
SELECT :'factory'::text   AS factory,
       'danh_muc'::text   AS layer,
       'partner'::text,
       m.partner_id::bigint,
       'ncc_giao_vat_tu'::text,
       'material'::text,
       m.material_id::bigint,
       count(*)::bigint,
       m.date,
       m.date,
       'su_kien'::text,
       NULL::integer,
       NULL::text,
       false,
       NULL::text
FROM mes_core_new.fact_stock_move m
WHERE m.kind = 'GR' AND m.move_type = 'purchase' AND m.date IS NOT NULL AND m.material_code IS NOT NULL AND m.partner_id IS NOT NULL
GROUP BY m.partner_id, m.material_id, m.date;

INSERT INTO mes_core_new.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date,
                                  time_kind, bom_level, shift, shift_defaulted, level)
SELECT :'factory'::text   AS factory,
       'danh_muc'::text   AS layer,
       'partner'::text,
       i.partner_id::bigint,
       'ncc_kiem_nhap'::text,
       'material'::text,
       i.material_id::bigint,
       count(*)::bigint,
       i.date,
       i.date,
       'su_kien'::text,
       NULL::integer,
       NULL::text,
       false,
       i.qc_result::text
FROM mes_core_new.fact_inspection i
WHERE i.inspect_kind = 'plan' AND i.move_type = 'purchase' AND i.date IS NOT NULL AND i.material_code IS NOT NULL AND i.partner_id IS NOT NULL AND i.qc_result IN ('D024001', 'D024002', 'D024003')
GROUP BY i.partner_id, i.material_id, i.date, i.qc_result;
