-- B03b: 2 bang su kien san xuat cua mes_core (lenh san xuat + luot quet), cung quy uoc core_10_dim.sql:
-- danh sach cot trang, noi theo (id, *_factory_code), factory = :'factory'.

-- Lenh san xuat: bo dong DELETED, giu ca RUNNING lan HIDDEN kem state/status (loc them la viec cua
-- cau hoi). HIDDEN = MES an di de khong ai chon nham khi tao lenh moi, lenh cu van da chay that nen
-- bao cao phai cong; DELETED moi la khong ton tai. Dieu kien do build_core.PO_FILTER truyen vao.
--  * po_id la khoa: so lenh (i_prod_order_no) KHONG duy nhat (TMS 3.246 so / 3.300 dong).
--  * model_id tro vao t_md_bom (KHONG phai material_master) -> ma model = vat tu cha cua dong bom.
--    Noi thang model_id vao material_master se ra ma cua mot vat tu khac trung so id.
--  * t_production_order_detail khong dung: actual_qty o do deu 0, so that nam o i_actual_qty.
--  * Moc go-live (B03x, chu san pham chot phuong an B ngay 21/09): nha may co moc (DJVN tu 2026-06) chi
--    giu PO co plan_date tu moc tro di HOAC co luot quet hop le (cung SCAN_FILTER) ngay tu moc tro di —
--    PO len ke hoach cuoi thang test nhung chay that sau moc (PO00000248 ke hoach 27/05 quet 01/06,
--    PO00000121 ke hoach 07/05 quet 24/06) phai con, neu khong luot quet sau moc mat po_no/model_code.
--    plan_date NULL di qua. actual_qty giu so MES (khong tru phan quet truoc moc). Dieu kien nam trong
--    :po_filter (build_core.fact_filter); TMS khong co moc.
CREATE TABLE mes_core_new.fact_production_order AS
SELECT :'factory'::text          AS factory,
       o.i_prod_order_id         AS po_id,
       o.i_prod_order_no         AS po_no,
       o.i_po_type               AS po_type,
       o.i_prod_status           AS status,
       o.i_state                 AS state,
       o.line_id,
       l.i_code                  AS line_code,
       o.model_id                AS bom_id,
       b.material_parent_code_id AS model_material_id,
       m.i_code                  AS model_code,
       o.i_plan_date::date       AS plan_date,
       o.i_plan_qty              AS plan_qty,
       o.i_target_qty            AS target_qty,
       o.i_actual_qty            AS actual_qty,
       -- B31b: defect_qty la so KHO tinh (core_35 dien sau khi co fact_defect = tong loi MANUAL cua lenh),
       -- KHONG phai i_defect_qty. So goc giu o mes_defect_qty de doi chieu, cau hoi khong dung cot nay.
       NULL::numeric             AS defect_qty,
       o.i_defect_qty            AS mes_defect_qty,
       o.i_plan_start_time       AS plan_start,
       o.i_plan_end_time         AS plan_end,
       o.i_actual_start_time     AS actual_start,
       o.i_actual_end_time       AS actual_end,
       -- B08b (luat chu SP H11=a): OP tinh theo tact CUA LENH (giay / san pham, nhu tactTime cua productionOrder/search
       -- ma oee_service dung). Giu nguyen so MES ke ca 0 / am / NULL: "khong co tact" la luat cua bang gop / cau hoi
       -- (core_98: chi tact > 0 moi tinh), sua o day thi --check khong con so duoc voi raw.
       o.i_tact_time             AS tact_sec
FROM public.t_md_production_order o
LEFT JOIN public.t_md_line l
       ON l.line_id = o.line_id AND l.i_factory_code = o.line_factory_code
LEFT JOIN public.t_md_bom b
       ON b.i_bom_id = o.model_id AND b.i_factory_code = o.model_id_factory_code
LEFT JOIN public.t_md_material_master m
       ON m.i_material_master_id = b.material_parent_code_id AND m.i_factory_code = b.parent_factory_code
WHERE :po_filter;
CREATE INDEX ON mes_core_new.fact_production_order (po_id);
CREATE INDEX ON mes_core_new.fact_production_order (po_no);
CREATE INDEX ON mes_core_new.fact_production_order (line_code);
CREATE INDEX ON mes_core_new.fact_production_order (plan_date);

-- Luot quet thanh pham: chi luot dang tinh san luong (quet cuoi, chua bi xoa, chua huy).
--  * Scan khong co line/process rieng -> lay tai noi quet: workstation -> process -> line.
--  * date = i_scan_date (ngay san xuat MES ghi), KHONG lay ngay cua i_scan_time: ca dem qua
--    nua dem van tinh cho ngay truoc.
--  * qty = i_serial_qty: SERIAL la 1, MANUAL co the hang chuc nghin -> san luong la sum(qty),
--    KHONG phai dem dong.
--  * po_no/model_code lay tu fact_production_order vua dung (cung mot cach noi model).
--  * shift: ~44% luot quet TMS khong ghi ca vi truoc cai tien MES khong bat buoc nhap -> mac dinh
--    ca dau tien cua nha may (i_code nho nhat trong t_md_shift_info dang chay, thuc te D001001),
--    kem shift_defaulted de cau hoi nao can do chinh xac con biet duong ma loai. Truy van con loc
--    them i_factory_code: raw da loc mot nha may khi nap, nhung neu lan nap sau sot dong cua nha may
--    kia thi ca "mac dinh" se la ca cua nha may khac ma khong ai thay.
--    Ma ca LA (co ghi nhung khong co trong danh muc cua chinh nha may do: TMS 1.444 luot ma D001008,
--    DJVN 1.083 luot ma D001003) cung gom ve ca 1 nhu truong hop khong ghi — nguoi dung dinh nghia
--    sai chu khong phai ca that (chu san pham 20/09). Vi the shift_defaulted xet theo "tra duoc ma
--    trong danh muc hay khong", chu khong phai "i_shift co NULL hay khong".
CREATE TABLE mes_core_new.fact_production_scan AS
SELECT :'factory'::text          AS factory,
       s.i_scan_id               AS scan_id,
       s.i_prod_order_id         AS po_id,
       -- B39 vong 2: ma nha may cua PO tren luot (khoa ngoai MES), de canh po_quet_tram noi PO theo (id, nha may)
       -- nhu fact_defect.po_factory_code — po_no NULL khong phan biet duoc PO so lenh NULL voi PO nha may khac
       s.i_prod_order_factory_code AS po_factory_code,
       o.po_no,
       o.model_code,
       s.i_scan_date::date       AS date,
       coalesce(sh.i_code, (SELECT min(i_code) FROM public.t_md_shift_info
                             WHERE i_state = 'RUNNING' AND i_factory_code = :'factory')) AS shift,
       (sh.i_code IS NULL)       AS shift_defaulted,
       s.i_scan_time             AS scan_time,
       s.scan_type,
       s.i_serial_qty::numeric   AS qty,
       l.line_id,
       l.i_code                  AS line_code,
       p.process_id,
       p.i_code                  AS process_code,
       w.workstation_id,
       w.i_code                  AS workstation_code
FROM public.t_production_scan s
LEFT JOIN public.t_md_work_station w
       ON w.workstation_id = s.workstation_id AND w.i_factory_code = s.workstation_i_factory_code
LEFT JOIN public.t_md_process p
       ON p.process_id = w.process_id AND p.i_factory_code = w.pr_i_factory_code
LEFT JOIN public.t_md_line l
       ON l.line_id = p.line_id AND l.i_factory_code = p.line_i_factory_code
-- DISTINCT truoc khi noi: t_md_shift_info co nhieu dong cung mot ma ca (moi kieu lich lam viec mot
-- dong, TMS ma D001001 co 10 dong) -> noi thang se nhan mot luot quet thanh 10 dong.
-- Bo dong DELETED (B03r): ma ca chi con o dong da xoa la ca khong con ton tai -> gom ve ca 1 nhu ma
-- ca la, khong duoc giu nhu ca that. Giu HIDDEN (an khoi man hinh chu khong phai xoa). Do 22/09:
-- moi ma ca TMS/DJVN deu co dong RUNNING -> so that khong doi.
LEFT JOIN (SELECT DISTINCT i_code, i_factory_code FROM public.t_md_shift_info WHERE i_state <> 'DELETED') sh
       ON sh.i_code = s.i_shift AND sh.i_factory_code = s.i_factory_code
-- factory cua PO trong mes_core la hang so cua nguon; kiem them factory goc cua khoa ngoai
LEFT JOIN mes_core_new.fact_production_order o
       ON o.po_id = s.i_prod_order_id AND s.i_prod_order_factory_code = :'factory'
-- Dieu kien loc do build_core.SCAN_FILTER truyen qua `-v scan_filter=`: chi mot noi dinh nghia,
-- nen --check dem raw bang dung dieu kien nay (bien rong -> loi cu phap -> ROLLBACK, ban cu nguyen).
-- B08e2: kho loc i_reflect='Y' nhu API (chu SP 30/09) — luot reflect 'N' / NULL khong vao kho (DJVN 06/2026 299
-- luot / 5.980 sp, TMS 9 / 9); --check noi fact vao raw kiem lai doc lap (_check_scan_reflect).
-- Nha may co moc go-live: them moc theo i_scan_date::date (cung bieu thuc cot date o tren).
WHERE :scan_filter;
CREATE INDEX ON mes_core_new.fact_production_scan (date);
CREATE INDEX ON mes_core_new.fact_production_scan (line_code, date);
CREATE INDEX ON mes_core_new.fact_production_scan (po_id);
CREATE INDEX ON mes_core_new.fact_production_scan (workstation_code);
