-- B03e1: TON CUOI KY THEO THANG (fact_stock_month) — bon loai ton gop mot bang, phan biet bang `scope`:
--   warehouse   = t_stock_closing_report_closing_qty              (kho, noi = stock)
--   line        = t_line_stock_report_closing                     (ton tren line, noi = line)
--   supplier    = t_supplier_stock_report_closing                 (ton o nha cung cap, noi = supplier)
--   maintenance = t_maintenance_stock_closing_report_closing_qty  (kho bao tri, noi = stock)
-- Bon loai la bon cho khac nhau cua cung mot vat tu: KHONG duoc cong khac scope thanh "tong ton",
-- moi cau hoi phai chon scope (hoac tra tung scope rieng).
--
-- Mot dong = thang x vat tu x noi x don vi. Raw ghi theo nhan/lot/bin (TMS kho 150.111 dong raw) ->
-- gom ve muc cau hoi can (4.807 dong), src_rows giu so dong raw da gom de --check doi chieu.
--
-- :stock_filter = build_core.stock_filter(nha may): bo DELETED (DJVN kho 314.841/380.221 dong raw) VA bo
-- thang truoc moc go-live cua nha may (GO_LIVE_MONTH, chu san pham 21/09: DJVN tu 2026-06, thang 05 la
-- thang test). Moc chi bo thang DUNG DANG — thang rac van di tiep de lam ca lan dung loi.
--
-- DON VI (chu san pham 21/09):
--  * Nam trong khoa: DJVN co 504 nhom thang x vat tu x line ghi hai don vi, 207 vat tu doi don vi giua
--    cac thang -> cong khac don vi la cong kg voi cai.
--  * Chi gom CACH VIET: unit = upper(trim()) ('Pcs'/'PCS' -> 'PCS', 'Set ' -> 'SET'). KHONG gop don vi
--    khac nhau (Pcs != EA). Gia tri la (BA/HT/MG/PR/SA o line DJVN) giu nguyen, --check dem.
--  * Ton LINE don vi rong/NULL (DJVN 1.059 dong, phan lon ton ra theo BOM) -> lay don vi cua vat tu,
--    theo thu tu (chu san pham 21/09, B03y):
--      1) danh muc: t_md_material_master.i_main_unit -> t_md_uom.i_uom_id (khoa ngoai kem
--         main_i_factory_code -> i_factory_code). KHONG dung i_unit_id_id/t_md_unit_id (bang ID, khong
--         co ten). Chi danh muc VA uom khong DELETED (`<>`: i_state NULL cung bo, giong moi bo loc khac;
--         HIDDEN van la vat tu that, chi an khoi man hinh; load_raw khong bo dong DELETED cua t_md_uom). Noi qua
--         material_code = master.i_code (material_id cua ton khong tin duoc). Mot ma co nhieu dong danh
--         muc (TMS 106 i_code trung khi tinh moi trang thai) -> chi dung khi tat ca cung MOT don vi.
--      2) don vi DUY NHAT cua chinh vat tu do tren cac dong ton line khac (qua cung bo loc).
--      3) khong co -> giu '' (--check dem). unit_filled = nhom co dong da suy don vi.
--    Dong DA co don vi thi giu nguyen so MES, ke ca khi khac danh muc (va ma la BA/HT/MG/PR/SA).
--  * Scope khac: rong/NULL gom thanh '' (mot nhom rieng), khong suy.
--
-- closing_qty = so CHOT cua ky, KHONG phai current_qty (so tai luc xuat bao cao, lech o nhieu dong).
-- Nhom trung y het trong raw van cong nguyen: la so MES ghi (chua chot), --check chi dem.
--
-- Danh muc CO dung (buoc don vi `cu`, B03y) nhung chi qua bang DA GOM theo ma (`cu`, `lu`: moi material_code
-- toi da mot dong) -> khong nhan dong. KHONG JOIN thang dim_material/t_partner_code: danh muc trung ma lam
-- phinh dong (TMS kho 156.456 -> 167.166).
-- Ten vat tu lay max(material_desc) ngay trong raw.
-- KHONG lay label_no/lot_no/bin/zone (chi tiet duoi muc gom; label_no chi dung de khu nhan trung o kho)
-- va i_usr_log_* (danh tinh nguoi ghi).
--
-- month la chuoi 'YYYY-MM' cua MES. Postgres doc long ('2026-8', ' 2026-08' van ra ngay) nen kiem
-- dang bang regex truoc (giong het MONTH_RX trong build_core.py): chuoi sai -> ::date cua chuoi mang
-- tien to loi -> ca lan dung ROLLBACK (DATE_HINT chi dong hong). Khong kiem thi '2026-8' > '2026-12'
-- theo chuoi va is_latest chon nham.
-- is_latest theo TUNG scope: DJVN bao tri chot toi 2026-07 trong khi ba scope kia toi 2026-08.
--
-- MA VAT TU (B09c2b2): scope warehouse va maintenance lay ma DANH MUC qua material_id (CTE dm, cung luat CTE dm cua
-- core_75 / doi_chieu_ky._DM_MA), KHONG lay chuoi material_code chep lai trong bang chot: DJVN kho ghi
-- '9664504080 IndB' (material_id R002977, danh muc '9664504080 INDB') -> API va K18/K21 ra ma danh muc. Khong
-- upper(). Do raw 02/10: hai scope nay material_id khop danh muc 100% (TMS 0 dong lech; DJVN kho 4 dong chi khac
-- hoa/thuong). material_id khong ra dung mot ma song -> 'id:<material_id>' (giu so, khong doan).
-- build_core.STOCK_DM_SCOPES phai giong danh sach o day.
-- line va supplier GIU chuoi raw: TMS material_id khong tin duoc o hai bang nay (line 2022-10..2024-02: 20 dong
-- material_id rong + S000001 ra hai ma song; supplier 13 dong material_id tro sang vat tu khac han, vd R000023 ghi cho
-- '10101-S01' / '10106-C04' ma danh muc la '10101-C06') -> khoa theo id se doi ma dung thanh ma sai.
CREATE TABLE mes_core_new.fact_stock_month AS
WITH dm AS (
    -- i_material_id lap (TMS: dong DELETED doi ma) -> uu tien dong song; nhieu ma song / khong ma nao -> NULL
    SELECT i_material_id, i_factory_code,
           CASE WHEN count(DISTINCT i_code) FILTER (WHERE i_state <> 'DELETED') = 1
                THEN min(i_code) FILTER (WHERE i_state <> 'DELETED')
                WHEN count(*) FILTER (WHERE i_state <> 'DELETED') = 0 AND count(DISTINCT i_code) = 1
                THEN min(i_code) END AS code
    FROM public.t_md_material_master
    GROUP BY i_material_id, i_factory_code
), wh AS (
    -- Kho ghi theo NHAN; mot nhan khong the co hai lan trong cung mot nha may (chu san pham 21/09) ->
    -- moi (thang, nhan) chi giu dong id nho nhat. Raw 20/09: dung mot nhan trung, DJVN 2026-07
    -- (id 480032/480035, cach 22 ms) -> bo 480035. Dong khong co nhan thi
    -- KHONG khu (khong co gi de biet la trung). Loc truoc, khu sau: dong DELETED khong duoc gianh cho.
    SELECT k.month, k.material_id, k.material_code, k.material_desc, k.stock, k.unit_id, k.closing_qty,
           k.label_no,
           -- trim: 'LB1' va 'LB1 ' la cung mot nhan (khoang trang thua do nhap tay/xuat file)
           row_number() OVER (PARTITION BY k.month, trim(k.label_no) ORDER BY k.stock_closing_report_closing_qty_id) AS rn
    FROM public.t_stock_closing_report_closing_qty k
    WHERE :stock_filter
), sp AS (
    -- Ton gia cong: moi (thang, vat tu, NCC, NCC san xuat, lo, don vi) chi mot dong — dong ghi SAU CUNG
    -- (i_dte_log_i lon nhat, hoa thi id lon nhat) (chu san pham 21/09). Raw 20/09: TMS 2024-04 co 12 nhom
    -- x 2 dong y het (vd id 38 ghi 29/04 va id 52 ghi 02/05) -> bo 12 dong, -37.933,5; DJVN tu 2026-06: 0.
    -- Loc DELETED/moc truoc, khu sau. closing_qty KHONG nam trong khoa: nhom trung khac so luong van chi
    -- giu dong sau cung, --check canh bao rieng.
    -- Lo va don vi coalesce ve '' (B03z): cot unit cua core gom NULL va '' thanh '' -> hai dong (NULL, '')
    -- cung khoa phai khu nhau, khong duoc lot vao cung mot nhom core roi cong ca hai. Raw 20/09: lo NULL
    -- 100%, '' 0; don vi 0 NULL / 0 '' -> khong doi so. production_supplier de nguyen (NULL 100%, '' 0).
    SELECT k.month, k.material_id, k.material_code, k.material_desc, k.supplier, k.unit_id, k.closing_qty,
           row_number() OVER (PARTITION BY k.month, k.material_code, k.supplier, k.production_supplier,
                                           coalesce(trim(k.lot_no), ''), upper(trim(coalesce(k.unit_id, '')))
                              ORDER BY k.i_dte_log_i DESC, k.supplier_stock_report_closing_id DESC) AS rn
    FROM public.t_supplier_stock_report_closing k
    WHERE :stock_filter
), k AS (
    SELECT 'warehouse'::text AS scope, k.month, k.material_id,
           coalesce(dm.code, 'id:' || k.material_id, '-') AS material_code, k.material_desc,
           k.stock AS location, upper(trim(coalesce(k.unit_id, ''))) AS unit,
           k.closing_qty::numeric AS closing_qty
    FROM wh k
    LEFT JOIN dm ON dm.i_material_id = k.material_id AND dm.i_factory_code = :'factory'
    WHERE k.rn = 1 OR nullif(trim(k.label_no), '') IS NULL
    UNION ALL
    -- ::numeric o TUNG nhanh: mot bang raw doi kieu closing_qty (vd sang chuoi) thi UNION ALL
    -- "types character varying and double precision cannot be matched" du so van doc duoc
    SELECT 'line'::text, k.month, k.material_id, k.material_code, k.material_desc,
           k.line, upper(trim(coalesce(k.unit_id, ''))), k.closing_qty::numeric
    FROM public.t_line_stock_report_closing k
    WHERE :stock_filter
    UNION ALL
    SELECT 'supplier'::text, k.month, k.material_id, k.material_code, k.material_desc,
           k.supplier, upper(trim(coalesce(k.unit_id, ''))), k.closing_qty::numeric
    FROM sp k
    WHERE k.rn = 1
    UNION ALL
    SELECT 'maintenance'::text, k.month, k.material_id, coalesce(dm.code, 'id:' || k.material_id, '-'),
           k.material_desc, k.stock, upper(trim(coalesce(k.unit_id, ''))), k.closing_qty::numeric
    FROM public.t_maintenance_stock_closing_report_closing_qty k
    LEFT JOIN dm ON dm.i_material_id = k.material_id AND dm.i_factory_code = :'factory'
    WHERE :stock_filter
), lu AS (
    -- Don vi duy nhat cua tung vat tu tren ton line (moi thang, moi line). Vat tu co hon mot don vi thi
    -- khong co dong o day -> khong doan.
    SELECT material_code, min(unit) AS unit
    FROM k
    WHERE scope = 'line' AND unit <> ''
    GROUP BY material_code
    HAVING count(DISTINCT unit) = 1
), cu AS (
    -- Don vi theo danh muc vat tu, gom theo ma: ma nao cac dong danh muc (khong DELETED) chi ra hon mot
    -- don vi thi khong co dong o day -> roi ve luat line, khong doan. Dong danh muc khong tro duoc toi
    -- t_md_uom (i_main_unit NULL, lech nha may, uom thieu, uom DELETED) bi bo -> khong tinh vao.
    SELECT m.i_code AS material_code, min(upper(trim(u.i_code))) AS unit
    FROM public.t_md_material_master m
    JOIN public.t_md_uom u
      ON u.i_uom_id = m.i_main_unit AND u.i_factory_code = m.main_i_factory_code
    WHERE m.i_state <> 'DELETED' AND u.i_state <> 'DELETED' AND trim(u.i_code) <> ''
    GROUP BY m.i_code
    HAVING count(DISTINCT upper(trim(u.i_code))) = 1
), f AS (
    SELECT k.scope, k.month, k.material_id, k.material_code, k.material_desc, k.location,
           -- cu/lu chi co gia tri o dong line don vi rong (dieu kien nam o ON) -> dong khac giu k.unit
           coalesce(cu.unit, lu.unit, k.unit)           AS unit,
           (cu.unit IS NOT NULL OR lu.unit IS NOT NULL) AS unit_filled,
           k.closing_qty
    FROM k
    LEFT JOIN cu ON k.scope = 'line' AND k.unit = '' AND cu.material_code = k.material_code
    LEFT JOIN lu ON k.scope = 'line' AND k.unit = '' AND lu.material_code = k.material_code
), g AS (
    SELECT scope,
           month,
           material_code,
           location,
           unit,
           max(material_id)   AS material_id,
           max(material_desc) AS material_name,
           bool_or(unit_filled) AS unit_filled,
           sum(closing_qty)   AS closing_qty,
           count(*)           AS src_rows,
           CASE WHEN month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$' THEN (month || '-01')::date
                ELSE ('thang-sai:' || month)::date END AS month_start
    FROM f
    GROUP BY scope, month, material_code, location, unit
)
SELECT :'factory'::text AS factory,
       scope,
       month,
       month_start,
       material_id,
       material_code,
       material_name,
       location,
       unit,
       unit_filled,
       closing_qty,
       src_rows,
       (month_start = max(month_start) OVER (PARTITION BY scope)) AS is_latest
FROM g;
CREATE INDEX ON mes_core_new.fact_stock_month (scope, month_start);
CREATE INDEX ON mes_core_new.fact_stock_month (material_code);
