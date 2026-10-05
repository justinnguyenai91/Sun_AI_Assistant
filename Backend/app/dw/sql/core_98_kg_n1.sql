-- B37 (N1): canh LUOT QUET po_quet_tram (PO -> tram quet) — cau hoi "PO nay da qua nhung tram nao, ngay nao, ca nao".
-- File chay SAU core_98_kg.sql (bang kg_edge da co, cung cot) va TRUOC core_99 doi ten schema; doc fact_production_scan
-- (da SCAN_FILTER + moc go-live) va fact_production_order vua dung trong mes_core_new.
--
-- Quy uoc:
--  * Muc gop: MOT canh moi (po, tram, ngay, ca, shift_defaulted). Canh muc ngay (build_core.KG_REL_DAILY):
--    first_date = last_date = ngay quet (cot date cua fact = i_scan_date, ca dem sau 0h tinh ngay truoc), shift luon
--    co gia tri. Ca mac dinh (shift_defaulted = true: luot khong ghi ca / ma ca la, core_20 gom ve ca 1) la canh RIENG,
--    khong gop vao canh ca that cung ma — cau hoi can ca chinh xac con loai duoc.
--  * n_rows = so LUOT QUET (so dong fact), KHONG phai san luong: luot MANUAL co the hang chuc nghin cai. San luong van
--    la sum(qty) cua fact_production_scan.
--  * Chi luot co PO trong fact_production_order (PO DELETED / truoc go-live khong la nut -> khong canh) va co tram noi
--    duoc (workstation_id NOT NULL). Chuyen / cong doan khong co canh rieng: di tiep qua canh 'chua' tram <- process
--    <- line. Tram thuoc chuyen KHAC chuyen cua PO van co canh (quet o dau thi ghi o do, khong sua).
--  * bom_level NULL; time_kind 'su_kien' (khai o build_core.KG_REL_TIME).
INSERT INTO mes_core_new.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date,
                                  time_kind, bom_level, shift, shift_defaulted)
SELECT :'factory'::text   AS factory,
       'danh_muc'::text   AS layer,
       'po'::text,
       s.po_id::bigint,
       'po_quet_tram'::text,
       'work_station'::text,
       s.workstation_id::bigint,
       count(*)::bigint,
       s.date,
       s.date,
       'su_kien'::text,
       NULL::integer,
       s.shift::text,
       s.shift_defaulted
FROM mes_core_new.fact_production_scan s
-- Luot "co PO" = PO noi duoc theo (id, ma nha may cua PO tren luot) nhu core_20: luot tro PO nha may khac ma trung id
-- -> khong canh. B39 vong 2: truoc day suy tu po_no NOT NULL, ma PO so lenh NULL (TMS 26/09: 51 PO) thi khong phan
-- biet duoc voi PO nha may khac trung id -> nay doc thang po_factory_code (B37b(1)). Dieu kien nay GIONG HET
-- build_core.KG_EDGE_SUM (test kiem). B37b(2): luot ngay NULL khong thanh canh (canh muc ngay bat buoc co ngay).
WHERE s.workstation_id IS NOT NULL AND s.date IS NOT NULL AND s.po_factory_code = s.factory AND
      s.po_id IN (SELECT o.po_id FROM mes_core_new.fact_production_order o)
GROUP BY s.po_id, s.workstation_id, s.date, s.shift, s.shift_defaulted;
