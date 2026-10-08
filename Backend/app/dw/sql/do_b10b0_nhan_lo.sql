-- B10b-0 (G10b.1): MES co noi nhan san pham (nhan serial) voi nhan / lo vat tu khong?
-- CHI DOC. Chay rieng tren tung DB raw (raw_tms_YYYYMMDD -> FAC01, raw_djvn_YYYYMMDD -> DJVN1); nha may suy tu ten
-- DB nen mot file dung cho ca hai, DB ten la -> fac NULL -> moi cau tra 0 dong / 0 (khong lan nha may).
-- Han giay dat ngoai file (PGOPTIONS='-c statement_timeout=300s') vi test tinh chi cho SELECT/WITH trong file.
-- Cach chay (kho tren 113, khong in mat khau):
--   docker exec -e PGOPTIONS='-c statement_timeout=300s' -i sun_dw psql -U sun_dw -X -A -F'|' \
--     -d raw_tms_20261007 -f - < Backend/app/dw/sql/do_b10b0_nhan_lo.sql
-- Luat ap: nhan SP "song" = t_label va dot in t_label_detail deu khong DELETED (giong build_core.label_dead,
-- B09c2b6); ngay nhan = i_dte_log_i (UTC) + 7 gio nhu core_80.

-- Q1. Cot ung vien noi nhan <-> nhan/lo trong cac bang nhan DA NAP (chi ten cot, khong doc du lieu).
WITH f AS (SELECT CASE WHEN current_database() LIKE 'raw\_tms\_%' THEN 'FAC01'
                       WHEN current_database() LIKE 'raw\_djvn\_%' THEN 'DJVN1' END AS fac)
SELECT 'Q1' AS q, (SELECT fac FROM f) AS fac, c.table_name, c.column_name
FROM information_schema.columns c
WHERE c.table_schema = 'public'
  AND c.table_name IN ('t_label', 't_label_detail', 't_serial_label', 't_serial_label_detail',
                       't_serial_label_construction', 't_box_label', 't_box_label_detail',
                       't_box_label_production_detail', 't_intertrade_label', 't_intertrade_label_detail',
                       't_serial_process_defect')
  AND c.column_name ~ '(label|lot|serial|construction|verification|prod_detail|box_no)'
ORDER BY c.table_name, c.column_name;

-- Q2. t_serial_label_construction (da nap): chi co loai + khoa sang t_serial_label_verification (CHUA nap) ->
-- tu ban than no khong biet nhan SP nao / nhan vat tu nao.
WITH f AS (SELECT CASE WHEN current_database() LIKE 'raw\_tms\_%' THEN 'FAC01'
                       WHEN current_database() LIKE 'raw\_djvn\_%' THEN 'DJVN1' END AS fac)
SELECT 'Q2' AS q, (SELECT fac FROM f) AS fac, coalesce(k.construction_type, '(khong co dong)') AS construction_type,
       count(k.serial_label_verification_id) AS so_dong
FROM (SELECT 1) d
LEFT JOIN public.t_serial_label_construction k ON k.i_factory_code = (SELECT fac FROM f)
GROUP BY 1, 2, 3
ORDER BY 3;

-- Q3. Mau so: nhan SP (t_serial_label) song / da xoa, tach loai INTERNAL / EXTERNAL.
WITH f AS (SELECT CASE WHEN current_database() LIKE 'raw\_tms\_%' THEN 'FAC01'
                       WHEN current_database() LIKE 'raw\_djvn\_%' THEN 'DJVN1' END AS fac),
s AS (
  SELECT sl.i_type,
         (l.i_state = 'DELETED' OR d.i_state = 'DELETED') AS da_xoa
  FROM public.t_serial_label sl
  JOIN public.t_label l ON l.label_id = sl.label_id AND l.i_factory_code = sl.i_factory_code
  LEFT JOIN public.t_label_detail d ON d.label_detail_id = l.label_detail_id
                                   AND d.i_factory_code = l.label_detail_factory_code
  WHERE sl.i_factory_code = (SELECT fac FROM f)
)
SELECT 'Q3' AS q, (SELECT fac FROM f) AS fac, coalesce(i_type, '(rong)') AS i_type,
       count(*) FILTER (WHERE da_xoa IS NOT TRUE) AS nhan_sp_song,
       count(*) FILTER (WHERE da_xoa) AS nhan_sp_da_xoa
FROM s GROUP BY 1, 2, 3 ORDER BY 3;

-- Q4. Phuong an suy theo thoi gian: nhan SP song co line (dot in) -> co luot xuat vat tu cho SX (fact_stock_move
-- GI production) toi CUNG line cung ngay / trong 7 ngay truoc khong. Tach nam tao nhan de thay moc go-live.
-- Day chi la "co the da dung" (ung vien), KHONG phai noi thang.
WITH f AS (SELECT CASE WHEN current_database() LIKE 'raw\_tms\_%' THEN 'FAC01'
                       WHEN current_database() LIKE 'raw\_djvn\_%' THEN 'DJVN1' END AS fac),
sp AS (
  SELECT d.line_id, (l.i_dte_log_i + interval '7 hours')::date AS ngay
  FROM public.t_serial_label sl
  JOIN public.t_label l ON l.label_id = sl.label_id AND l.i_factory_code = sl.i_factory_code
  LEFT JOIN public.t_label_detail d ON d.label_detail_id = l.label_detail_id
                                   AND d.i_factory_code = l.label_detail_factory_code
  WHERE sl.i_factory_code = (SELECT fac FROM f)
    AND l.i_state IS DISTINCT FROM 'DELETED' AND d.i_state IS DISTINCT FROM 'DELETED'
),
gi AS (
  SELECT DISTINCT m.line_id, m.date AS ngay
  FROM mes_core.fact_stock_move m
  WHERE m.factory = (SELECT fac FROM f) AND m.kind = 'GI' AND m.move_type = 'production'
    AND m.line_id IS NOT NULL
),
-- gom truoc theo (line, ngay): 1,8 trieu nhan TMS chi con vai nghin nhom -> EXISTS tren nhom, khong tren tung nhan
g AS (SELECT line_id, ngay, count(*) AS n FROM sp GROUP BY line_id, ngay)
-- tu_2026_06: moc go-live DJVN (muc 3) — nhan DJVN truoc moc khong the co GI trong kho, tach rieng de mau so dung
SELECT 'Q4' AS q, (SELECT fac FROM f) AS fac, extract(year FROM g.ngay)::int AS nam,
       (g.ngay >= DATE '2026-06-01') AS tu_2026_06,
       sum(g.n) AS nhan_sp_song,
       coalesce(sum(g.n) FILTER (WHERE g.line_id IS NOT NULL), 0) AS co_line,
       coalesce(sum(g.n) FILTER (WHERE EXISTS (SELECT 1 FROM gi WHERE gi.line_id = g.line_id
                                                 AND gi.ngay = g.ngay)), 0) AS co_gi_cung_ngay,
       coalesce(sum(g.n) FILTER (WHERE EXISTS (SELECT 1 FROM gi WHERE gi.line_id = g.line_id
                                                 AND gi.ngay BETWEEN g.ngay - 7 AND g.ngay)), 0) AS co_gi_7_ngay
FROM g GROUP BY 1, 2, 3, 4 ORDER BY 3, 4;

-- Q5. Luot xuat vat tu cho SX (GI production) tra duoc lo vat tu qua nhan nhap mua (GR purchase cung label_no,
-- lot_no khac rong) -> do noi "nhan vat tu -> lo" (canh con lai cua phuong an suy theo thoi gian).
WITH f AS (SELECT CASE WHEN current_database() LIKE 'raw\_tms\_%' THEN 'FAC01'
                       WHEN current_database() LIKE 'raw\_djvn\_%' THEN 'DJVN1' END AS fac),
lo AS (
  SELECT DISTINCT r.label_no
  FROM mes_core.fact_stock_move r
  WHERE r.factory = (SELECT fac FROM f) AND r.kind = 'GR' AND r.move_type = 'purchase'
    AND r.label_no IS NOT NULL AND coalesce(r.lot_no, '') <> ''
)
SELECT 'Q5' AS q, (SELECT fac FROM f) AS fac,
       count(*) AS luot_gi_sx,
       count(*) FILTER (WHERE m.label_no IS NOT NULL) AS co_nhan,
       count(lo.label_no) AS tra_duoc_lo,
       min(m.date) AS tu_ngay, max(m.date) AS den_ngay
-- LEFT JOIN thay EXISTS trong FILTER (ca bien muc 6): lo da DISTINCT theo label_no nen khong nhan dong
FROM mes_core.fact_stock_move m
LEFT JOIN lo ON lo.label_no = m.label_no
WHERE m.factory = (SELECT fac FROM f) AND m.kind = 'GI' AND m.move_type = 'production';
