-- B03f1: KIEM TRA HANG TRUOC KHI NHAP KHO (fact_inspection). Nguon: t_inspection_gr_result.
-- Kiem nguyen vat lieu, ban thanh pham va thanh pham truoc khi vao kho (chu san pham 20/09) — KHONG
-- lien quan bao tri hay linh kien thay the. Vat tu co QC Y/N = Y thi phai dat moi duoc nhap; N thi
-- khong bat buoc nhung nguoi dung van co the ghi ket qua.
-- Mot dong = mot lan kiem, khoa la inspection_id.
-- qc_result giu MA MES (D024001/D024002/D024003), chua co ten (cho B03h) — khong tu dat ten doan.
-- date = ngay VIET NAM cua inspection_time (B40b vong 2): inspection_time la gio UTC (raw that: gio 0..10 + 23 = 7..17
-- gio VN) -> +7 gio nhu GI / RT cua core_80; truoc day ::date tran ghi lan kiem 00:00-06:59 VN sang ngay hom truoc
-- (raw 28-29/09: TMS 78, DJVN 56 lan). Bieu thuc GIONG HET build_core.FACT_DATE (moc go-live cat theo no).
-- inspection_time giu nguyen gio UTC nhu MES ghi. Raw 20/09 TMS co 1 dong khong co moc kiem (va khong co so
-- luong) -> date NULL, chi dem trong --check, khong lay tam ngay ghi log.
-- ng_qty > qty la vo ly nhung la so MES ghi -> giu, --check chi ghi log.
-- remark la chu nguoi kiem tu go -> clean_text() (che lien lac, cat 200 ky tu) nhu reason_text.
-- KHONG lay user_id, user_factory_code (danh tinh nguoi kiem) va i_usr_log_*.
--
-- B03f2b-2: VAT TU / NCC / KE HOACH. Lan kiem co hai bang con (chung inspection_id), moi lan kiem thuoc mot:
--  * 'plan'  — t_inspection_gr_plan_result: kiem theo KE HOACH NHAP -> i_gr_plan_id -> t_md_good_receipt_plan ->
--    vat tu (theo id, khoa kem nha may) + bang con purchase (NCC, so don mua) / production (khong co NCC la dung).
--    Raw 20/09: TMS 4.277 / DJVN 4.670 lan kiem.
--  * 'label' — t_inspection_gr_label_result: kiem theo NHAN -> t_label -> t_label_detail -> vat tu (+ NCC cua chi
--    tiet nhan). parent_src_id = lan kiem theo ke hoach chua no. Raw 20/09: TMS 2 lan (177, 354), vat tu trung
--    vat tu ke hoach cua lan kiem cha (178, 355). Luat chu san pham 23/09: vat tu theo nhan khi khong co ke hoach.
-- Co ke hoach thi di duong ke hoach (nhan chi dung khi khong co dong ke hoach). Danh muc vat tu noi theo ID, KHONG
-- theo i_code (TMS 106 ma trung -> phinh dong); don vi nhu core_80 (t_md_uom, uom DELETED khong dung).
-- KHONG dung t_md_gr_planning: raw 20/09 khop 0 dong; noi theo id trung so ra 1.569 dong sai.
-- KHONG lay tu ke hoach / ket qua ke hoach: tep dinh kem, luong duyet noi bo, ghi chu tu do (remark, teco_remark);
-- partner chi lay ma + ten giao dich (i_national_name) + id (B40b, cot cuoi).
-- Moi buoc LEFT JOIN, khong loc trang thai o bang con / ke hoach / nhan / danh muc (nhu core_80, core_90).
-- Ngoai le B09c2b6 (chu SP 04/10): lan kiem theo NHAN ma nhan DELETED hoac dot in (t_label_detail) DELETED bi bo
-- ca lan — dieu kien nam trong :insp_filter (build_core.INSP_FILTER, dung build_core.label_dead) chu khong o day.
--
-- B40g: LAN KIEM DAU. MES sua de len DUNG MOT dong kiem: PLANNED -> FAIL (da duyet action) -> PASS (da nhap
-- sorted_qty); khi PASS thi inspection_time va qc_result bi ghi de -> date / qc_result la trang thai CUOI, khong phai
-- lan kiem dau. Con lai cua lan dau:
--  * first_time = i_dte_log_i (luc tao dong, gio UTC nhu inspection_time) — khong bi ghi de; first_date = ngay VN.
--  * action / app_status / sorted_qty cua ket qua ke hoach. Giu MA MES (D047xxx / D018xxx) nhu qc_result.
--    Lan kiem theo nhan khong co dong ke hoach -> action NULL.
--  * B40g3 (luat chu SP 30/09): first_ng = ng_qty > 0 (ng_qty la so MAU NG, khong bi ghi de khi PASS), KHONG theo
--    action: lo co action ma ng 0 (TMS 5 lo) chi log o --check. ng_qty NULL -> false (coalesce, khong de NULL).
--    B40g4: ng_qty NaN -> false. Postgres xep NaN lon hon moi so nen NaN > 0 la true, ma NaN khong phai so mau NG
--    (raw 30/09 ca hai nha may 0 dong NaN; --check log so lo neu co).
--    B40g5: ng_qty +Infinity cung -> false: khong phai so mau dem duoc. Viet `< 'Infinity'` thay `<> 'NaN'` vi NaN
--    lon hon ca Infinity nen mot phep so loai ca hai (-Infinity da rot o > 0). Chay duoc cho ca double va numeric.
-- Khong can bang *_history: action + sorted_qty con nguyen tren dong cuoi, i_dte_log_i giu moc lan dau.
-- Moc go-live DJVN van cat theo date (inspection_time) — --check chi log so lan kiem lech moc theo first_date.
CREATE TABLE mes_core_new.fact_inspection AS
SELECT :'factory'::text                AS factory,
       i.inspection_id                 AS src_id,
       i.inspection_time,
       (i.inspection_time + interval '7 hours')::date AS date,
       i.qty::numeric                  AS qty,
       i.sample_qty::numeric           AS sample_qty,
       i.ng_qty::numeric               AS ng_qty,
       i.qc_result,
       mes_core_new.clean_text(i.remark) AS remark,
       CASE WHEN pr.inspection_id IS NOT NULL THEN 'plan'
            WHEN lr.inspection_id IS NOT NULL THEN 'label' END::text AS inspect_kind,
       lr.gr_plan_inspection_id        AS parent_src_id,
       p.i_gr_plan_id                  AS plan_id,
       p.gr_no                         AS plan_no,
       p.gr_type                       AS object_type,
       CASE WHEN pu.i_gr_plan_id IS NOT NULL THEN 'purchase'
            WHEN pg.i_gr_plan_id IS NOT NULL THEN 'production' END::text AS move_type,
       m.i_material_master_id          AS material_id,
       m.i_code                        AS material_code,
       m.i_name                        AS material_name,
       nullif(upper(trim(u.i_code)), '') AS unit,
       CASE WHEN m.i_material_master_id IS NULL THEN NULL
            WHEN pr.inspection_id IS NOT NULL THEN 'gr_plan'
            ELSE 't_label' END::text   AS material_source,
       pt.i_code                       AS partner_code,
       pt.i_national_name              AS partner_name,
       pu.pur_order_no,
       i.i_state                       AS state,
       -- B40b: id doi tac cho canh ncc_kiem_nhap cua kg_edge (core_98_kg_n5): ma doi tac TRUNG (TMS PT60 hai id) nen
       -- canh noi theo id nhu fact_stock_move.partner_id. NULL = khong noi duoc t_partner_code (id, nha may).
       pt.i_partner_code_id::bigint    AS partner_id,
       -- B40g: lan kiem dau (xem dau file). Cot cuoi bang de khong xo thu tu cot cu.
       i.i_dte_log_i                   AS first_time,
       (i.i_dte_log_i + interval '7 hours')::date AS first_date,
       pr.action,
       pr.app_status,
       pr.sorted_qty::numeric          AS sorted_qty,
       coalesce(i.ng_qty > 0 AND i.ng_qty < 'Infinity', false) AS first_ng
FROM public.t_inspection_gr_result i
LEFT JOIN public.t_inspection_gr_plan_result pr
       ON pr.inspection_id = i.inspection_id AND pr.i_factory_code = i.i_factory_code
LEFT JOIN public.t_md_good_receipt_plan p
       ON p.i_gr_plan_id = pr.i_gr_plan_id AND p.i_factory_code = pr.gr_plan_factory_code
LEFT JOIN public.t_md_purchase_gr_plan pu
       ON pu.i_gr_plan_id = p.i_gr_plan_id AND pu.i_factory_code = p.i_factory_code
LEFT JOIN public.t_md_production_gr_plan pg
       ON pg.i_gr_plan_id = p.i_gr_plan_id AND pg.i_factory_code = p.i_factory_code
-- Duong nhan chi khi KHONG co dong ke hoach
LEFT JOIN public.t_inspection_gr_label_result lr
       ON lr.inspection_id = i.inspection_id AND lr.i_factory_code = i.i_factory_code AND pr.inspection_id IS NULL
LEFT JOIN public.t_label l
       ON l.label_id = lr.label_id AND l.i_factory_code = lr.label_factory_code
LEFT JOIN public.t_label_detail d
       ON d.label_detail_id = l.label_detail_id AND d.i_factory_code = l.label_detail_factory_code
LEFT JOIN public.t_md_material_master m
       ON m.i_material_master_id = CASE WHEN pr.inspection_id IS NOT NULL THEN p.material_id ELSE d.i_material_id END
      AND m.i_factory_code = CASE WHEN pr.inspection_id IS NOT NULL THEN p.material_factory_code
                                  ELSE d.i_material_factory_code END
LEFT JOIN public.t_md_uom u
       ON u.i_uom_id = m.i_main_unit AND u.i_factory_code = m.main_i_factory_code AND u.i_state <> 'DELETED'
LEFT JOIN public.t_partner_code pt
       ON pt.i_partner_code_id = CASE WHEN pr.inspection_id IS NOT NULL THEN pu.supplier_id ELSE d.i_supplier_id END
      AND pt.i_factory_code = CASE WHEN pr.inspection_id IS NOT NULL THEN pu.supplier_factory_code
                                   ELSE d.supplier_factory_code END
WHERE :insp_filter;
CREATE INDEX ON mes_core_new.fact_inspection (date);
CREATE INDEX ON mes_core_new.fact_inspection (src_id);
CREATE INDEX ON mes_core_new.fact_inspection (material_code);
