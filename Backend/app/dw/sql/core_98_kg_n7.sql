-- B40d1 (N9): canh DAT MUA theo ngay — cau hoi "NCC nao duoc dat mua vat tu gi ngay nao" (MH-01 / MH-05 / KH-06,
-- docs/cau-hoi-theo-vai-tro.md).
-- File chay SAU core_98_kg.sql / core_98_kg_n1..n6.sql (bang kg_edge da co, cung cot) va TRUOC core_99 doi ten schema.
-- Doc THANG raw t_md_purchase_order (don) + t_md_purchase_order_detail (dong): kho chua co fact PO mua; chi lay id /
-- ngay / trang thai, KHONG doc cot tien, gia, thue, nguoi duyet / nguoi lap.
--
-- Quy uoc:
--  * Mot rel ncc_dat_mua: partner -> material, KHONG co nut PO mua (so don da o raw; nut don lam graph phinh ma cau hoi
--    "NCC nao / vat tu nao / ngay nao" khong can). NCC = i_vendor_id cua don, vat tu = i_material_master_id cua dong,
--    moi dau noi theo (id, nha may) — KHONG BAO GIO theo ma (ma doi tac trung giua id).
--  * Dong nao vao canh: :pur_filter (build_core.pur_filter: bo DELETED o CA don lan dong + moc go-live DJVN theo ngay
--    dat), don co ngay dat hop le, NCC va vat tu noi duoc danh muc. Thieu gi -> khong canh, --check chi dem.
--  * Muc gop: MOT canh moi (NCC, vat tu, ngay dat) — first_date = last_date = ngay dat. KHONG co ca (don mua khong ghi
--    ca) -> shift NULL, shift_defaulted false. level NULL, bom_level NULL, time_kind 'su_kien'.
--  * n_rows = so DONG chi tiet PO mua, KHONG phai so luong dat (di qua nhieu canh se cong lan).
--  * Ngay hen ve (i_request_delivery_date cua don) CHUA vao graph: kg_edge khong co cho dat ngay thu hai ma giu bat bien
--    canh muc ngay (first = last) — chu SP chot 04/10: ngay hen ve de cho fact PO mua (viec sau). --check in do phu ngay hen ve.
--  * Ngay dat: bieu thuc GIONG HET build_core.PUR_DATE (test kiem tung byte).
INSERT INTO mes_core_new.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date,
                                  time_kind, bom_level, shift, shift_defaulted, level)
SELECT :'factory'::text   AS factory,
       'danh_muc'::text   AS layer,
       'partner'::text,
       q.pa::bigint,
       'ncc_dat_mua'::text,
       'material'::text,
       q.mt::bigint,
       count(*)::bigint,
       q.d0,
       q.d0,
       'su_kien'::text,
       NULL::integer,
       NULL::text,
       false,
       NULL::text
FROM (
    SELECT h.i_vendor_id AS pa,
           d.i_material_master_id AS mt,
           CASE WHEN btrim(h.i_purchase_order_date) ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' AND pg_input_is_valid(btrim(h.i_purchase_order_date), 'date') THEN btrim(h.i_purchase_order_date)::date END AS d0
    FROM public.t_md_purchase_order_detail d
    JOIN public.t_md_purchase_order h
      ON h.i_purchase_order_id = d.i_purchase_order_id AND h.i_factory_code = d.purchase_order_factory_code
    JOIN public.t_partner_code p ON p.i_partner_code_id = h.i_vendor_id AND p.i_factory_code = h.vendor_factory_code
    JOIN public.t_md_material_master m
      ON m.i_material_master_id = d.i_material_master_id AND m.i_factory_code = d.material_factory_code
    WHERE :pur_filter
) q
WHERE q.d0 IS NOT NULL
GROUP BY q.pa, q.mt, q.d0;
