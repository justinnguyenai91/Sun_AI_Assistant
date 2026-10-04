-- B09c2a (chu SP 01-02/10): BIEN DONG TON KHO THEO KY (fact_stock_period) — moi ky kho da dong x vat tu, 10 cot giong
-- /stock-closing-report cua MES. MES tong hop bao cao nay tu chinh t_stock_movement_adjustment_history, cat theo GIO
-- dong ky (B09c1: TMS 5 ky khop 100% theo vat tu, docs/kho-du-lieu-MES.md muc 5b).
--
-- Luat:
--  * Ky = dim_period closing_type = 'INVENTORY' CO end_utc (ky da dong). BAT BUOC loc loai ky: moi thang co 4 loai
--    ky (INVENTORY/PRODUCTION/PURCHASE/MATERIAL), quen loc la noi 4 lan -> so nhan 4. DJVN: dim_period da bo ky truoc
--    go-live (period_filter) -> khong can moc rieng o day.
--  * Dong vao ky khi start_utc <= process_time < end_utc (ca hai la UTC): dong ghi DUNG gio dong ky thuoc ky SAU.
--  * Bo dong DELETED: API khong tinh (TMS 2026-05 tinh ca DELETED thi lech 238 o).
--  * B09c2b6 (chu SP 04/10): bo ca dong RUNNING cua nhan DELETED hoac dot in (t_label_detail) DELETED — MES bo
--    (DJVN 07: 19 dong dot in 121407 / 91949). Dieu kien chung build_core.label_live, vao day qua -v label_live_h.
--  * Vat tu = nhan -> chi tiet nhan -> danh muc; nhan khong ra vat tu thi ke hoach nhap; khong ra gi -> '-' (giu so,
--    khong de dong mat am tham). Cung duong voi core_90_onhand / doi_chieu_ky._NOI_VAT_TU.
--  * Ma -> cot (VIET TAY o day; build_core --check tinh lai bang doi_chieu_ky.ANH_XA — hai duong doc lap). Raw ghi xuat
--    AM, API tra cot xuat DUONG -> cot xuat lay -q:
--      gr_to_wh     D026001 NORMAL G/R, D026010 CANCEL G/R (dong am -> giam nhap)
--      except_gr    D026012 RETURN, D026013 CANCEL RETURN (giu dau), D026008 GR w/t PO, D026009 STOCK MOVE dong DUONG
--      adj_increase D026006 ADJUST dong duong
--      gi_to_line   D026002 NORMAL G/I, D026011 CANCEL G/I (dong duong -> giam xuat)
--      except_gi    D026007 GI w/t PO, D026009 STOCK MOVE dong AM
--      adj_decrease D026006 ADJUST dong am
--    Khong cot nao: D026005 BLOCK/RELEASE (luon 0), D026003 SPLIT / D026004 MERGE (cap -/+ cung vat tu), D026014 PM
--    ALLOCATION (chu SP 02/10: bo). Ma la cung khong vao cot nao -> --check SAI (khong doan cot).
--  * RETURN am (TMS 2024-02, 101 dong TA24653): giu so MES (giam except_gr), chu SP 02/10 — --check chi log.
--  * Ma vat tu cua ton chot lay tu DANH MUC qua material_id (CTE dm), khong lay chuoi material_code cua bang chot.
--  * month_start_qty = ton CHOT thang truoc (fact_stock_month scope warehouse, gop moi don vi / noi). Thang truoc khong
--    co dong ton kho nao (ky dau: TMS 2022-10, DJVN 2026-06) -> 0 va start_known = false: tren API so dau ky co the
--    khac 0, cau hoi phai noi ro.
--  * closing_qty = ton CHOT cua chinh thang (fact_stock_month), KHONG phai cong thuc; current_qty = cong thuc (ton
--    tinh); gap_qty = closing_qty - current_qty. Chu SP 02/10: Sun tra closingQty, in them gap khi khac 0.
--  * Mot dong = (thang ky, vat tu) co dong raw song trong ky HOAC co ton chot thang truoc / thang nay. src_rows = so
--    dong raw song trong ky cua vat tu (moi ma, ke ca ma khong vao cot nao).
--  * KHONG gop voi fact_stock_move: nhap RT (RETURN) cua bang do cung lay tu lich su nay -> cong hai bang la dem hai
--    lan. Hai bang tach rieng, khong JOIN.
-- DB raw nap truoc B04k khong co bang lich su -> bao dung ten bang va cach sua (file nay chay truoc core_80, noi
-- co cung phep chan) thay vi loi "relation does not exist"
DO $$BEGIN IF to_regclass('public.t_stock_movement_adjustment_history') IS NULL THEN RAISE EXCEPTION
'raw thieu bang t_stock_movement_adjustment_history (nap truoc B04k) - chay load_raw de nap lai roi dung lai'; END IF; END$$;
CREATE TABLE mes_core_new.fact_stock_period AS
WITH ky AS (
    -- thang sai dang (--check dim_period da SAI) thi khong co thang truoc -> start_known false, khong ROLLBACK ca lan
    -- dung chi vi to_date loi
    SELECT month, start_utc, end_utc,
           CASE WHEN month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'
                THEN to_char(to_date(month, 'YYYY-MM') - interval '1 month', 'YYYY-MM') END AS prev_month
    FROM mes_core_new.dim_period
    WHERE closing_type = 'INVENTORY' AND end_utc IS NOT NULL
), d AS (
    SELECT k.month,
           coalesce(ml.i_code, m.i_code, '-')          AS material_code,
           h.operation_type                            AS op,
           -- NULL = khong doi ton: van la dong cua ky (src_rows), khong vao cot nao
           coalesce(h.stock_qty_change, 0)::numeric    AS q
    FROM public.t_stock_movement_adjustment_history h
    JOIN ky k ON h.process_time >= k.start_utc AND h.process_time < k.end_utc
    LEFT JOIN public.t_label l
           ON l.label_id = h.label_id AND l.i_factory_code = h.label_factory_code
    LEFT JOIN public.t_label_detail ld
           ON ld.label_detail_id = l.label_detail_id AND ld.i_factory_code = l.label_detail_factory_code
    LEFT JOIN public.t_md_material_master ml
           ON ml.i_material_master_id = ld.i_material_id AND ml.i_factory_code = ld.i_material_factory_code
    LEFT JOIN public.t_md_good_receipt_plan p
           ON p.i_gr_plan_id = h.i_gr_plan_id AND p.i_factory_code = h.gr_plan_factory_code
          AND ml.i_material_master_id IS NULL
    LEFT JOIN public.t_md_material_master m
           ON m.i_material_master_id = p.material_id AND m.i_factory_code = p.material_factory_code
    -- :label_live_h = build_core.label_live('h'): bo dong cua nhan / dot in DELETED (B09c2b6)
    WHERE h.i_state <> 'DELETED' AND h.i_factory_code = :'factory' AND :label_live_h
), g AS (
    SELECT month, material_code,
           sum(CASE WHEN op IN ('D026001', 'D026010') THEN q ELSE 0 END)                         AS gr_to_wh,
           sum(CASE WHEN op IN ('D026012', 'D026013', 'D026008') OR (op = 'D026009' AND q > 0)
                    THEN q ELSE 0 END)                                                            AS except_gr,
           sum(CASE WHEN op = 'D026006' AND q > 0 THEN q ELSE 0 END)                             AS adj_increase,
           sum(CASE WHEN op IN ('D026002', 'D026011') THEN -q ELSE 0 END)                        AS gi_to_line,
           sum(CASE WHEN op = 'D026007' OR (op = 'D026009' AND q < 0) THEN -q ELSE 0 END)        AS except_gi,
           sum(CASE WHEN op = 'D026006' AND q < 0 THEN -q ELSE 0 END)                            AS adj_decrease,
           count(*)                                                                              AS src_rows
    FROM d
    GROUP BY month, material_code
), dm AS (
    -- Ma vat tu cua ton chot = ma DANH MUC qua material_id (= t_md_material_master.i_material_id, khoa that), KHONG
    -- phai chuoi material_code chep lai trong bang chot (dieu phoi 02/10: DJVN ghi '9664504080 IndB', danh muc id 5870
    -- la '9664504080 INDB', API va duong nhan cua lich su ra ma danh muc). Khong upper(). i_material_id lap (TMS: dong
    -- DELETED doi ma) -> uu tien dong song; nhieu ma song / khong ma nao -> NULL -> 'id:<material_id>' (giu so, khong
    -- doan, khong lay chuoi cua bang chot)
    SELECT i_material_id, i_factory_code,
           CASE WHEN count(DISTINCT i_code) FILTER (WHERE i_state <> 'DELETED') = 1
                THEN min(i_code) FILTER (WHERE i_state <> 'DELETED')
                WHEN count(*) FILTER (WHERE i_state <> 'DELETED') = 0 AND count(DISTINCT i_code) = 1
                THEN min(i_code) END AS code
    FROM public.t_md_material_master
    GROUP BY i_material_id, i_factory_code
), t AS (
    SELECT s.month, coalesce(dm.code, 'id:' || s.material_id, '-') AS material_code, sum(s.closing_qty) AS qty
    FROM mes_core_new.fact_stock_month s
    LEFT JOIN dm ON dm.i_material_id = s.material_id AND dm.i_factory_code = s.factory
    WHERE s.scope = 'warehouse'
    GROUP BY 1, 2
), k AS (
    SELECT g.month, g.material_code FROM g
    UNION
    SELECT ky.month, t.material_code FROM ky JOIN t ON t.month = ky.prev_month
    UNION
    SELECT ky.month, t.material_code FROM ky JOIN t ON t.month = ky.month
), r AS (
    SELECT k.month, ky.start_utc, ky.end_utc, k.material_code,
           coalesce(ts.qty, 0)          AS month_start_qty,
           coalesce(g.gr_to_wh, 0)      AS gr_to_wh,
           coalesce(g.except_gr, 0)     AS except_gr,
           coalesce(g.adj_increase, 0)  AS adj_increase,
           coalesce(g.gi_to_line, 0)    AS gi_to_line,
           coalesce(g.except_gi, 0)     AS except_gi,
           coalesce(g.adj_decrease, 0)  AS adj_decrease,
           coalesce(tc.qty, 0)          AS closing_qty,
           coalesce(g.src_rows, 0)      AS src_rows,
           EXISTS (SELECT 1 FROM t WHERE t.month = ky.prev_month) AS start_known
    FROM k
    JOIN ky ON ky.month = k.month
    LEFT JOIN g ON g.month = k.month AND g.material_code = k.material_code
    LEFT JOIN t ts ON ts.month = ky.prev_month AND ts.material_code = k.material_code
    LEFT JOIN t tc ON tc.month = k.month AND tc.material_code = k.material_code
)
SELECT :'factory'::text AS factory,
       month,
       start_utc,
       end_utc,
       material_code,
       month_start_qty,
       gr_to_wh,
       except_gr,
       adj_increase,
       gi_to_line,
       except_gi,
       adj_decrease,
       month_start_qty + gr_to_wh + except_gr + adj_increase - gi_to_line - except_gi - adj_decrease AS current_qty,
       closing_qty,
       closing_qty - (month_start_qty + gr_to_wh + except_gr + adj_increase - gi_to_line - except_gi - adj_decrease)
                                     AS gap_qty,
       src_rows,
       start_known
FROM r;
CREATE INDEX ON mes_core_new.fact_stock_period (month);
CREATE INDEX ON mes_core_new.fact_stock_period (material_code);
