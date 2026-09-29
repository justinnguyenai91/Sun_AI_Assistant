-- B40a (N5): canh XUAT KHO CHO SAN XUAT — cau hoi "PO / chuyen nao nhan vat tu gi, ngay nao".
-- File chay SAU core_98_kg.sql / core_98_kg_n1..n3.sql (bang kg_edge da co, cung cot) va TRUOC core_99 doi ten schema;
-- doc fact_stock_move (da bo DELETED + moc go-live, core_80) va fact_production_order vua dung trong mes_core_new.
--
-- Quy uoc:
--  * Hai rel, cung nguon la dong xuat kind 'GI' move_type 'production' (ke hoach xuat co dong o t_md_production_gi_plan):
--      - po_nhan_vat_tu   : po   -> material (PO noi duoc theo (id, nha may) dung _KG_PO nhu po_quet_tram / line_dung:
--                           po_factory_code = nha may cua DB va po_id co trong fact_production_order — PO DELETED /
--                           truoc moc / PO nha may khac trung id thi khong canh, --check chi dem);
--      - line_nhan_vat_tu : line -> material (chuyen cua ke hoach xuat noi duoc danh muc: line_code khac NULL).
--    Vat tu = material_id cua ke hoach, chi khi noi duoc danh muc (material_code khac NULL).
--  * Muc gop: MOT canh moi (hai dau, ngay) — first_date = last_date = date cua dong xuat (ngay MES ghi; thieu thi
--    ngay VN cua luc ghi, xem core_80). KHONG co ca: bang xuat khong ghi ca -> shift NULL, shift_defaulted false (khong
--    phai ca mac dinh). level NULL, bom_level NULL, time_kind 'su_kien'.
--  * n_rows = so DONG XUAT (so lan xuat), KHONG phai so luong: so luong la sum(qty) cua fact_stock_move (di qua nhieu
--    canh se cong lan). Hai lan xuat cung (PO, vat tu, ngay) = n_rows 2.
--  * WHERE cua hai INSERT GIONG HET build_core.KG_EDGE_SUM (test kiem) -> phep cong nguoc so dung tap dong.
INSERT INTO mes_core_new.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date,
                                  time_kind, bom_level, shift, shift_defaulted, level)
SELECT :'factory'::text   AS factory,
       'danh_muc'::text   AS layer,
       'po'::text,
       m.po_id::bigint,
       'po_nhan_vat_tu'::text,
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
WHERE m.kind = 'GI' AND m.move_type = 'production' AND m.date IS NOT NULL AND m.material_code IS NOT NULL AND m.po_factory_code = m.factory AND m.po_id IN (SELECT o.po_id FROM mes_core_new.fact_production_order o)
GROUP BY m.po_id, m.material_id, m.date;

INSERT INTO mes_core_new.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date,
                                  time_kind, bom_level, shift, shift_defaulted, level)
SELECT :'factory'::text   AS factory,
       'danh_muc'::text   AS layer,
       'line'::text,
       m.line_id::bigint,
       'line_nhan_vat_tu'::text,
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
WHERE m.kind = 'GI' AND m.move_type = 'production' AND m.date IS NOT NULL AND m.material_code IS NOT NULL AND m.line_code IS NOT NULL
GROUP BY m.line_id, m.material_id, m.date;
