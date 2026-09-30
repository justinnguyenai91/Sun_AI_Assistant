-- B40c (N7 + N8): canh KHIEU NAI va canh BAO TRI theo ngay — cau hoi "doi tac nao bi khieu nai vat tu gi ngay nao"
-- va "chuyen nao bao tri may nao ngay nao".
-- File chay SAU core_98_kg.sql / core_98_kg_n1..n5.sql (bang kg_edge da co, cung cot) va TRUOC core_99 doi ten schema;
-- doc fact_quality_claim (core_93) va fact_maintenance (core_65) vua dung trong mes_core_new.
--
-- Quy uoc:
--  * Hai rel, KHONG co nut phieu (so phieu khieu nai / phieu PM): moi phieu mot dong, nut phieu lam graph phinh ma cau
--    hoi "ai / cai gi / ngay nao" khong can; so phieu da nam o fact (claim_no / pm_no) — tra chi tiet thi doc fact theo
--    (hai dau, ngay, level) cua canh. Moi dau noi theo (id, nha may) qua cot *_id cua fact, KHONG BAO GIO theo ma (ma
--    doi tac / ma may trung giua id; bao tri noi thang maintenance_equipment_id = id may tung ra 100 dong SAI MAY).
--      - khieu_nai   : partner -> material. level = source ('iqc' / 'pqc' / 'market') nam trong khoa canh: ng_qty ba
--                      nguon la ba don vi dem khac nhau (vat tu / loi SX / hang khach tra) -> khong bao gio chung canh.
--                      DICH theo source (luat chu SP 30/09, B40c2): iqc -> part_id (LINH KIEN loi NCC giao; material_id
--                      cua phieu iqc la vat tu/thanh pham, TMS 9/18 phieu khac part, vd id 40: 10106-MO0 vs TE78986);
--                      market -> material_id (model khach khieu nai); pqc -> material_id (i_material_defect_id = vat tu
--                      loi, cot vat tu DUY NHAT cua t_pqc_defect).
--                      Ngay = date cua fact (ngay khieu nai). GIU ca phieu claim_before_go_live (luat C 25/09: khieu nai
--                      truoc moc nhap sau go-live la that). Phieu thieu ngay / vat tu dich / doi tac noi duoc -> khong
--                      canh, --check chi dem (pqc TMS raw 20/09: 0/6 phieu co vat tu).
--      - may_bao_tri : line -> equipment, nhu may_dung. Ngay = date (ngay lam thuc te); CHI phieu co date va is_future
--                      false (ngay sau anh chup la ke hoach, chua lam). level = MA app_status MES (D018001..004 = SAVED /
--                      IN-APPROVAL / APPROVED / REJECTED) GIU NGUYEN — "da bao tri" dung cot nao chua chot (B10).
--                      May = equipment_id khi noi duoc danh muc qua bang noi (equipment_code khac NULL), chuyen = line_id
--                      cua may. Phieu tuong lai / khong ra may / may khong chuyen / app_status la -> khong canh, chi dem.
--  * Muc gop: MOT canh moi (hai dau, ngay, level) — first_date = last_date = date. KHONG co ca (bang phieu khong ghi ca)
--    -> shift NULL, shift_defaulted false. bom_level NULL, time_kind 'su_kien'.
--  * n_rows = so PHIEU, KHONG phai so luong: ng_qty la sum(ng_qty) cua fact_quality_claim THEO source (di qua nhieu
--    canh se cong lan). Hai phieu PM giong het (TMS 25 nhom) = n_rows 2 — giu so raw nhu fact.
--  * WHERE cua hai INSERT GIONG HET build_core.KG_EDGE_SUM (test kiem) -> phep cong nguoc so dung tap dong; bieu thuc
--    dich khieu_nai GIONG HET build_core.KG_CLAIM_DST.
INSERT INTO mes_core_new.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date,
                                  time_kind, bom_level, shift, shift_defaulted, level)
SELECT :'factory'::text   AS factory,
       'danh_muc'::text   AS layer,
       'partner'::text,
       c.partner_id::bigint,
       'khieu_nai'::text,
       'material'::text,
       (CASE WHEN c.source = 'iqc' THEN c.part_id ELSE c.material_id END)::bigint,
       count(*)::bigint,
       c.date,
       c.date,
       'su_kien'::text,
       NULL::integer,
       NULL::text,
       false,
       c.source::text
FROM mes_core_new.fact_quality_claim c
WHERE c.date IS NOT NULL AND (CASE WHEN c.source = 'iqc' THEN c.part_id ELSE c.material_id END) IS NOT NULL AND c.partner_id IS NOT NULL AND c.source IN ('iqc', 'pqc', 'market')
GROUP BY c.partner_id, (CASE WHEN c.source = 'iqc' THEN c.part_id ELSE c.material_id END), c.date, c.source;

INSERT INTO mes_core_new.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date,
                                  time_kind, bom_level, shift, shift_defaulted, level)
SELECT :'factory'::text   AS factory,
       'danh_muc'::text   AS layer,
       'line'::text,
       p.line_id::bigint,
       'may_bao_tri'::text,
       'equipment'::text,
       p.equipment_id::bigint,
       count(*)::bigint,
       p.date,
       p.date,
       'su_kien'::text,
       NULL::integer,
       NULL::text,
       false,
       p.app_status::text
FROM mes_core_new.fact_maintenance p
WHERE p.date IS NOT NULL AND p.is_future = false AND p.equipment_code IS NOT NULL AND p.line_id IS NOT NULL AND p.app_status IN ('D018001', 'D018002', 'D018003', 'D018004')
GROUP BY p.line_id, p.equipment_id, p.date, p.app_status;
