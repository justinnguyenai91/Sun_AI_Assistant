-- B38 (N2): canh LOI — cau hoi "PO nay loi o dau, hien tuong gi, linh kien nao, ngay nao, ca nao".
-- File chay SAU core_98_kg.sql / core_98_kg_n1.sql (bang kg_edge da co, cung cot) va TRUOC core_99 doi ten schema; doc
-- fact_defect (da DEFECT_FILTER + moc go-live) va fact_production_order vua dung trong mes_core_new.
--
-- Quy uoc:
--  * Loi KHONG lam nut (moi dong loi mot nut thi graph phinh theo so dong); ba rel muc ngay noi qua NOI GHI loi:
--      - po_co_loi      : po -> noi ghi (level product va part, hai canh rieng);
--      - loi_hien_tuong : noi ghi -> symptom (chi level product — chi loi thanh pham co hien tuong);
--      - loi_linh_kien  : noi ghi -> material (chi level part — vat tu hong).
--  * Noi ghi = tram; dong khong co tram noi duoc thi cong doan, roi chuyen (build_core.KG_DEFECT_PLACE_TYPE /
--    KG_DEFECT_PLACE_ID — *_code khac NULL nghia la core_30 noi duoc theo (id, nha may)). Khong noi ghi nao -> khong
--    canh. Chuyen cua loi = chuyen cua TRAM ghi loi (chu san pham chot 28/09, B38b); tu B38c fact_defect cung lay
--    chuyen / cong doan theo tram (chuyen MES ghi tren dong o *_goc) nen canh va fact dung mot chuyen — --check
--    (_check_kg_defect) coi lech chuyen giua fact va canh la SAI.
--  * Muc gop: MOT canh moi (hai dau, ngay, ca, level). first_date = last_date = ngay loi (cot date cua fact_defect),
--    dong khong ngay -> khong canh. Ca giu nguyen nguon (NULL neu MES khong ghi — khong gom ve ca 1 nhu luot quet),
--    shift_defaulted = false.
--  * level (product / part) nam trong khoa canh: hai muc dem hai don vi khac nhau, KHONG bao gio cong chung.
--  * n_rows = so DONG LOI (so dong fact_defect), KHONG phai so luong loi: so luong van la sum(qty) cua fact_defect.
--  * Thanh pham chi MANUAL: AUTO la may ghi (khong PO, khong ca), API MES khong tra -> khong vao graph (luat B04c),
--    --check chi dem.
--  * po_co_loi chi khi PO noi duoc: nha may cua PO tren dong = nha may cua DB va po_id co trong fact_production_order
--    (PO DELETED / truoc go-live khong la nut). Dong tro PO nha may khac trung id van co loi_hien_tuong / loi_linh_kien.
--  * Hien tuong / vat tu chi khi noi duoc (symptom_id / part_material_code khac NULL). Hien tuong DELETED van la nut.
--  * WHERE cua ba INSERT GIONG HET build_core.KG_EDGE_SUM (test kiem) -> phep cong nguoc so dung tap dong.
INSERT INTO mes_core_new.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date,
                                  time_kind, bom_level, shift, shift_defaulted, level)
SELECT :'factory'::text   AS factory,
       'danh_muc'::text   AS layer,
       'po'::text,
       d.po_id::bigint,
       'po_co_loi'::text,
       CASE WHEN d.workstation_code IS NOT NULL THEN 'work_station' WHEN d.process_code IS NOT NULL THEN 'process' WHEN d.line_code IS NOT NULL THEN 'line' END,
       (CASE WHEN d.workstation_code IS NOT NULL THEN d.workstation_id WHEN d.process_code IS NOT NULL THEN d.process_id WHEN d.line_code IS NOT NULL THEN d.line_id END)::bigint,
       count(*)::bigint,
       d.date,
       d.date,
       'su_kien'::text,
       NULL::integer,
       d.shift::text,
       false,
       d.level::text
FROM mes_core_new.fact_defect d
WHERE d.date IS NOT NULL AND (d.level = 'part' OR d.input_type = 'MANUAL') AND
      coalesce(d.workstation_code, d.process_code, d.line_code) IS NOT NULL AND d.po_factory_code = d.factory AND
      d.po_id IN (SELECT o.po_id FROM mes_core_new.fact_production_order o)
GROUP BY d.po_id,
         CASE WHEN d.workstation_code IS NOT NULL THEN 'work_station' WHEN d.process_code IS NOT NULL THEN 'process' WHEN d.line_code IS NOT NULL THEN 'line' END,
         CASE WHEN d.workstation_code IS NOT NULL THEN d.workstation_id WHEN d.process_code IS NOT NULL THEN d.process_id WHEN d.line_code IS NOT NULL THEN d.line_id END,
         d.date, d.shift, d.level;

INSERT INTO mes_core_new.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date,
                                  time_kind, bom_level, shift, shift_defaulted, level)
SELECT :'factory'::text   AS factory,
       'danh_muc'::text   AS layer,
       CASE WHEN d.workstation_code IS NOT NULL THEN 'work_station' WHEN d.process_code IS NOT NULL THEN 'process' WHEN d.line_code IS NOT NULL THEN 'line' END,
       (CASE WHEN d.workstation_code IS NOT NULL THEN d.workstation_id WHEN d.process_code IS NOT NULL THEN d.process_id WHEN d.line_code IS NOT NULL THEN d.line_id END)::bigint,
       'loi_hien_tuong'::text,
       'symptom'::text,
       d.symptom_id::bigint,
       count(*)::bigint,
       d.date,
       d.date,
       'su_kien'::text,
       NULL::integer,
       d.shift::text,
       false,
       d.level::text
FROM mes_core_new.fact_defect d
WHERE d.date IS NOT NULL AND (d.level = 'part' OR d.input_type = 'MANUAL') AND
      coalesce(d.workstation_code, d.process_code, d.line_code) IS NOT NULL AND d.level = 'product' AND
      d.symptom_id IS NOT NULL
GROUP BY CASE WHEN d.workstation_code IS NOT NULL THEN 'work_station' WHEN d.process_code IS NOT NULL THEN 'process' WHEN d.line_code IS NOT NULL THEN 'line' END,
         CASE WHEN d.workstation_code IS NOT NULL THEN d.workstation_id WHEN d.process_code IS NOT NULL THEN d.process_id WHEN d.line_code IS NOT NULL THEN d.line_id END,
         d.symptom_id, d.date, d.shift, d.level;

INSERT INTO mes_core_new.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date,
                                  time_kind, bom_level, shift, shift_defaulted, level)
SELECT :'factory'::text   AS factory,
       'danh_muc'::text   AS layer,
       CASE WHEN d.workstation_code IS NOT NULL THEN 'work_station' WHEN d.process_code IS NOT NULL THEN 'process' WHEN d.line_code IS NOT NULL THEN 'line' END,
       (CASE WHEN d.workstation_code IS NOT NULL THEN d.workstation_id WHEN d.process_code IS NOT NULL THEN d.process_id WHEN d.line_code IS NOT NULL THEN d.line_id END)::bigint,
       'loi_linh_kien'::text,
       'material'::text,
       d.part_material_id::bigint,
       count(*)::bigint,
       d.date,
       d.date,
       'su_kien'::text,
       NULL::integer,
       d.shift::text,
       false,
       d.level::text
FROM mes_core_new.fact_defect d
WHERE d.date IS NOT NULL AND (d.level = 'part' OR d.input_type = 'MANUAL') AND
      coalesce(d.workstation_code, d.process_code, d.line_code) IS NOT NULL AND d.level = 'part' AND
      d.part_material_code IS NOT NULL
GROUP BY CASE WHEN d.workstation_code IS NOT NULL THEN 'work_station' WHEN d.process_code IS NOT NULL THEN 'process' WHEN d.line_code IS NOT NULL THEN 'line' END,
         CASE WHEN d.workstation_code IS NOT NULL THEN d.workstation_id WHEN d.process_code IS NOT NULL THEN d.process_id WHEN d.line_code IS NOT NULL THEN d.line_id END,
         d.part_material_id, d.date, d.shift, d.level;
