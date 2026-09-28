-- B39 (N3): canh DUNG MAY — cau hoi "may nao / chuyen nao dung, ngay nao, ca nao, vi sao, PO nao bi dung".
-- File chay SAU core_98_kg.sql / core_98_kg_n1.sql / core_98_kg_n2.sql (bang kg_edge da co, cung cot) va TRUOC core_99
-- doi ten schema; doc fact_loss_time (da LOSS_FILTER + moc go-live) va fact_production_order vua dung trong mes_core_new.
--
-- Quy uoc:
--  * HAI loai dung KHONG BAO GIO chung mot canh (chu san pham 20/09, xem core_40): moi rel chi doc MOT scope.
--      - may_dung      : line -> equipment   (scope machine: chuyen = line_id cua fact_loss_time = coalesce(chuyen CUA
--                        MAY, chuyen cua tram ghi dung chuyen) nhu core_40 — lan dung chi o bang may thi la chuyen cua
--                        may; may khong gan chuyen (va khong co dong dung chuyen) thi khong canh nay). May doi chuyen
--                        thi lan dung cu cung theo chuyen HIEN TAI (MES khong luu lich su chuyen cua may);
--      - may_dung_vi   : equipment -> loss_cause (scope machine, chi lan dung co nguyen nhan noi duoc);
--      - line_dung     : po -> line          (scope production: ca chuyen dung khi dang chay PO do);
--      - line_dung_vi  : line -> loss_cause  (scope production, chi lan dung co nguyen nhan noi duoc).
--    Cung mot nguyen nhan o hai scope = hai rel khac nhau (may_dung_vi / line_dung_vi), khong cong lan.
--  * Muc gop: MOT canh moi (hai dau, ngay, ca, shift_defaulted) — canh muc ngay nhu po_quet_tram: first_date =
--    last_date = loss_date (ngay san xuat MES ghi, ca dem sau 0h tinh ngay truoc), ca LUON co (core_40 gom ma ca la /
--    khong ghi ve ca 1, shift_defaulted = true la canh rieng). level NULL, bom_level NULL, time_kind 'su_kien'.
--  * n_rows = so LAN DUNG (so dong fact_loss_time), KHONG phai so phut: KHONG co cot phut trong graph (di qua nhieu
--    canh se cong lan). So phut van la sum(minutes) FILTER (WHERE is_valid) cua fact_loss_time, TACH theo scope.
--    Hai lan dung chong lan thoi gian tren cung may van la 2 (MES ghi hai lan, --check cua fact chi dem).
--  * Chi lan dung is_valid (0 <= loss_time <= 86400 giay): dong am / dai hon mot ngay la loi he thong MES (luat
--    20/09) -> khong canh, --check chi dem theo ly do. loss_time = 0 va = 86400 VAN hop le.
--  * Dau noi duoc = cot *_code / cause_name cua fact_loss_time khac NULL (core_40 noi theo (id, nha may); nguyen nhan
--    tro nha may khac trung id thi cause_name NULL -> khong canh). PO cua lan dung chuyen noi theo (id, nha may):
--    po_factory_code = nha may cua DB va po_id co trong fact_production_order (nhu po_quet_tram / po_co_loi).
--  * WHERE cua bon INSERT GIONG HET build_core.KG_EDGE_SUM (test kiem) -> phep cong nguoc so dung tap dong.
INSERT INTO mes_core_new.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date,
                                  time_kind, bom_level, shift, shift_defaulted, level)
SELECT :'factory'::text   AS factory,
       'danh_muc'::text   AS layer,
       'line'::text,
       l.line_id::bigint,
       'may_dung'::text,
       'equipment'::text,
       l.equipment_id::bigint,
       count(*)::bigint,
       l.date,
       l.date,
       'su_kien'::text,
       NULL::integer,
       l.shift::text,
       l.shift_defaulted,
       NULL::text
FROM mes_core_new.fact_loss_time l
WHERE l.is_valid AND l.scope = 'machine' AND l.equipment_code IS NOT NULL AND l.line_code IS NOT NULL
GROUP BY l.line_id, l.equipment_id, l.date, l.shift, l.shift_defaulted;

INSERT INTO mes_core_new.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date,
                                  time_kind, bom_level, shift, shift_defaulted, level)
SELECT :'factory'::text   AS factory,
       'danh_muc'::text   AS layer,
       'equipment'::text,
       l.equipment_id::bigint,
       'may_dung_vi'::text,
       'loss_cause'::text,
       l.cause_id::bigint,
       count(*)::bigint,
       l.date,
       l.date,
       'su_kien'::text,
       NULL::integer,
       l.shift::text,
       l.shift_defaulted,
       NULL::text
FROM mes_core_new.fact_loss_time l
WHERE l.is_valid AND l.scope = 'machine' AND l.equipment_code IS NOT NULL AND l.cause_name IS NOT NULL
GROUP BY l.equipment_id, l.cause_id, l.date, l.shift, l.shift_defaulted;

INSERT INTO mes_core_new.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date,
                                  time_kind, bom_level, shift, shift_defaulted, level)
SELECT :'factory'::text   AS factory,
       'danh_muc'::text   AS layer,
       'po'::text,
       l.po_id::bigint,
       'line_dung'::text,
       'line'::text,
       l.line_id::bigint,
       count(*)::bigint,
       l.date,
       l.date,
       'su_kien'::text,
       NULL::integer,
       l.shift::text,
       l.shift_defaulted,
       NULL::text
FROM mes_core_new.fact_loss_time l
WHERE l.is_valid AND l.scope = 'production' AND l.line_code IS NOT NULL AND l.po_factory_code = l.factory AND
      l.po_id IN (SELECT o.po_id FROM mes_core_new.fact_production_order o)
GROUP BY l.po_id, l.line_id, l.date, l.shift, l.shift_defaulted;

INSERT INTO mes_core_new.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date,
                                  time_kind, bom_level, shift, shift_defaulted, level)
SELECT :'factory'::text   AS factory,
       'danh_muc'::text   AS layer,
       'line'::text,
       l.line_id::bigint,
       'line_dung_vi'::text,
       'loss_cause'::text,
       l.cause_id::bigint,
       count(*)::bigint,
       l.date,
       l.date,
       'su_kien'::text,
       NULL::integer,
       l.shift::text,
       l.shift_defaulted,
       NULL::text
FROM mes_core_new.fact_loss_time l
WHERE l.is_valid AND l.scope = 'production' AND l.line_code IS NOT NULL AND l.cause_name IS NOT NULL
GROUP BY l.line_id, l.cause_id, l.date, l.shift, l.shift_defaulted;
