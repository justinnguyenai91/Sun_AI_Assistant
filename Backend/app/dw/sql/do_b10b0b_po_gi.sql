-- B10b-0b (luat chu SP H16, 08/10): canh nhan SP -> PO (lenh san xuat) -> lo vat tu qua xuat cho SX (production GI +
-- GI result). "Lo vat tu xuat cho PO nao thi co trong production GI + GI result" -> do xem chuoi do noi duoc bao nhieu.
-- CHI DOC. Chay rieng tren tung DB raw (raw_tms_YYYYMMDD -> FAC01, raw_djvn_YYYYMMDD -> DJVN1); nha may suy tu ten
-- DB nen mot file dung cho ca hai, DB ten la -> fac NULL -> moi cau tra 0 dong / 0 (khong lan nha may).
-- Han giay + chi doc dat ngoai file (PGOPTIONS) vi test tinh chi cho SELECT/WITH trong file.
-- Cach chay (kho tren 113, khong in mat khau):
--   docker exec -e PGOPTIONS='-c default_transaction_read_only=on -c statement_timeout=600s' -i sun_dw \
--     psql -U sun_dw -X -A -F'|' -d raw_tms_20261007 -f - < Backend/app/dw/sql/do_b10b0b_po_gi.sql
-- Luat ap: nhan SP "song" = t_label va dot in t_label_detail deu khong DELETED (B09c2b6, mau so = Q3 B10b-0);
-- ngay nhan = i_dte_log_i (UTC) + 7 gio nhu core_80. PO noi bang (id, nha may) — po_no trung giua hai nha may.
-- Phia xuat: mes_core.fact_stock_move kind GI / move_type production (da bo DELETED, nhan chet, moc go-live) — rieng
-- Q1 doc raw vi fact chi giu po_id khi da noi trung lenh (LEFT JOIN o), khong do duoc ty le trung.

-- Q0. PO tren nhan SP: ba cot ung vien — (a) t_serial_label_detail.i_prod_order_id (dot in serial), (b) lenh cua luot
-- quet SX t_production_scan (serial_label_id = label_id cua nhan SP), (c) t_label_detail.order_no (chuoi).
WITH f AS (SELECT CASE WHEN current_database() LIKE 'raw\_tms\_%' THEN 'FAC01'
                       WHEN current_database() LIKE 'raw\_djvn\_%' THEN 'DJVN1' END AS fac),
sp AS (
  SELECT sl.label_id, sl.label_detail_id AS sd_id, sl.serial_label_detail_factory_code AS sd_fac, d.order_no
  FROM public.t_serial_label sl
  JOIN public.t_label l ON l.label_id = sl.label_id AND l.i_factory_code = sl.i_factory_code
  LEFT JOIN public.t_label_detail d ON d.label_detail_id = l.label_detail_id
                                   AND d.i_factory_code = l.label_detail_factory_code
  WHERE sl.i_factory_code = (SELECT fac FROM f)
    AND l.i_state IS DISTINCT FROM 'DELETED' AND d.i_state IS DISTINCT FROM 'DELETED'
),
-- gom quet theo nhan truoc (TMS ~10 trieu luot): mot nhan co the quet nhieu lan, can biet co mot hay nhieu lenh
ps AS (
  SELECT s.serial_label_id, min(s.i_prod_order_id) AS po_min, max(s.i_prod_order_id) AS po_max
  FROM public.t_production_scan s
  WHERE s.i_factory_code = (SELECT fac FROM f) AND s.serial_label_factory_code = (SELECT fac FROM f)
    AND s.i_state IS DISTINCT FROM 'DELETED' AND s.i_prod_order_id IS NOT NULL
  GROUP BY s.serial_label_id
),
x AS (
  SELECT sd.i_prod_order_id AS po_a, ps.po_min, ps.po_max, sp.order_no, o.i_prod_order_no AS po_no_a
  FROM sp
  LEFT JOIN public.t_serial_label_detail sd ON sd.label_detail_id = sp.sd_id AND sd.i_factory_code = sp.sd_fac
  LEFT JOIN public.t_md_production_order o ON o.i_prod_order_id = sd.i_prod_order_id
                                          AND o.i_factory_code = sd.i_prod_order_factory_code
  LEFT JOIN ps ON ps.serial_label_id = sp.label_id
)
SELECT 'Q0' AS q, (SELECT fac FROM f) AS fac,
       count(*) AS nhan_sp_song,
       count(*) FILTER (WHERE po_a IS NOT NULL) AS a_co_po_serial_detail,
       count(*) FILTER (WHERE po_min IS NOT NULL) AS b_co_po_quet,
       count(*) FILTER (WHERE po_min IS DISTINCT FROM po_max) AS b_quet_nhieu_po,
       count(*) FILTER (WHERE po_a IS NOT NULL AND po_a = po_min AND po_a = po_max) AS a_khop_b,
       count(*) FILTER (WHERE po_a IS NOT NULL AND po_min IS NOT NULL
                          AND NOT (po_a = po_min AND po_a = po_max)) AS a_lech_b,
       count(*) FILTER (WHERE coalesce(order_no, '') <> '') AS c_co_order_no,
       count(*) FILTER (WHERE coalesce(order_no, '') <> '' AND order_no = po_no_a) AS c_khop_so_po_a
FROM x;

-- Q1. Hai dau cua canh deu trung lenh SX t_md_production_order (id, nha may)? Phia nhan: PO (a) cua nhan SP song.
-- Phia xuat: chuoi raw t_good_issue_result -> t_md_good_issue_plan -> t_md_production_gi_plan.i_prod_order_id (giong
-- core_80_move.sql), bo GI result DELETED. Duoi 95% mot phia -> dung, khong tinh M1-M4.
WITH f AS (SELECT CASE WHEN current_database() LIKE 'raw\_tms\_%' THEN 'FAC01'
                       WHEN current_database() LIKE 'raw\_djvn\_%' THEN 'DJVN1' END AS fac),
nhan AS (
  SELECT sd.i_prod_order_id AS po_id, sd.i_prod_order_factory_code AS po_fac
  FROM public.t_serial_label sl
  JOIN public.t_label l ON l.label_id = sl.label_id AND l.i_factory_code = sl.i_factory_code
  LEFT JOIN public.t_label_detail d ON d.label_detail_id = l.label_detail_id
                                   AND d.i_factory_code = l.label_detail_factory_code
  LEFT JOIN public.t_serial_label_detail sd ON sd.label_detail_id = sl.label_detail_id
                                           AND sd.i_factory_code = sl.serial_label_detail_factory_code
  WHERE sl.i_factory_code = (SELECT fac FROM f)
    AND l.i_state IS DISTINCT FROM 'DELETED' AND d.i_state IS DISTINCT FROM 'DELETED'
),
xuat AS (
  SELECT pg.i_prod_order_id AS po_id, pg.prod_order_factory_code AS po_fac
  FROM public.t_good_issue_result g
  JOIN public.t_md_good_issue_plan p ON p.i_gi_plan_id = g.i_gi_plan_id AND p.i_factory_code = g.gi_plan_factory_code
  JOIN public.t_md_production_gi_plan pg ON pg.i_gi_plan_id = p.i_gi_plan_id AND pg.i_factory_code = p.i_factory_code
  WHERE g.i_factory_code = (SELECT fac FROM f) AND g.i_state IS DISTINCT FROM 'DELETED'
),
hai AS (
  SELECT 'nhan_sp' AS phia, po_id, po_fac FROM nhan
  UNION ALL
  SELECT 'gi_sx', po_id, po_fac FROM xuat
)
SELECT 'Q1' AS q, (SELECT fac FROM f) AS fac, h.phia,
       count(*) AS so_dong,
       count(h.po_id) AS co_po,
       count(o.i_prod_order_id) AS trung_lenh,
       count(*) FILTER (WHERE h.po_id IS NOT NULL AND h.po_fac IS DISTINCT FROM (SELECT fac FROM f)) AS po_nha_may_khac,
       count(DISTINCT h.po_id) AS so_po,
       count(DISTINCT o.i_prod_order_id) AS so_po_trung
FROM hai h
LEFT JOIN public.t_md_production_order o ON o.i_prod_order_id = h.po_id AND o.i_factory_code = h.po_fac
GROUP BY 1, 2, 3 ORDER BY 3;

-- Q2. M1 + M4 theo nhan SP song, tach nam tao nhan va moc go-live DJVN (2026-06): M1 = co PO (a) trung lenh;
-- PO do co >= 1 luot GI production; M4 = luot GI cua PO do tra ra lo — (a) t_label.lot_no cua nhan xuat,
-- (b) GR purchase cung label_no co lot_no (nhu Q5 B10b-0). Day la "lo da xuat cho PO", KHONG phai lo lap vao dung
-- con hang do (chu SP H16: chi verification moi biet chinh xac, va khong phai vat tu nao cung scan).
WITH f AS (SELECT CASE WHEN current_database() LIKE 'raw\_tms\_%' THEN 'FAC01'
                       WHEN current_database() LIKE 'raw\_djvn\_%' THEN 'DJVN1' END AS fac),
nh AS (
  SELECT (l.i_dte_log_i + interval '7 hours')::date AS ngay, o.i_prod_order_id AS po_id, o.i_factory_code AS po_fac
  FROM public.t_serial_label sl
  JOIN public.t_label l ON l.label_id = sl.label_id AND l.i_factory_code = sl.i_factory_code
  LEFT JOIN public.t_label_detail d ON d.label_detail_id = l.label_detail_id
                                   AND d.i_factory_code = l.label_detail_factory_code
  LEFT JOIN public.t_serial_label_detail sd ON sd.label_detail_id = sl.label_detail_id
                                           AND sd.i_factory_code = sl.serial_label_detail_factory_code
  LEFT JOIN public.t_md_production_order o ON o.i_prod_order_id = sd.i_prod_order_id
                                          AND o.i_factory_code = sd.i_prod_order_factory_code
  WHERE sl.i_factory_code = (SELECT fac FROM f)
    AND l.i_state IS DISTINCT FROM 'DELETED' AND d.i_state IS DISTINCT FROM 'DELETED'
),
-- tap nhan co lo da DISTINCT theo label_no -> LEFT JOIN khong nhan dong (ca bien muc 6)
lo_a AS (
  SELECT DISTINCT t.label_no FROM public.t_label t
  WHERE t.i_factory_code = (SELECT fac FROM f) AND t.label_no IS NOT NULL AND coalesce(t.lot_no, '') <> ''
),
lo_b AS (
  SELECT DISTINCT r.label_no FROM mes_core.fact_stock_move r
  WHERE r.factory = (SELECT fac FROM f) AND r.kind = 'GR' AND r.move_type = 'purchase'
    AND r.label_no IS NOT NULL AND coalesce(r.lot_no, '') <> ''
),
po AS (
  SELECT m.po_id, m.po_factory_code,
         bool_or(a.label_no IS NOT NULL) AS co_lo_a, bool_or(b.label_no IS NOT NULL) AS co_lo_b
  FROM mes_core.fact_stock_move m
  LEFT JOIN lo_a a ON a.label_no = m.label_no
  LEFT JOIN lo_b b ON b.label_no = m.label_no
  WHERE m.factory = (SELECT fac FROM f) AND m.kind = 'GI' AND m.move_type = 'production' AND m.po_id IS NOT NULL
  GROUP BY m.po_id, m.po_factory_code
),
-- gom nhan theo (nam, moc, PO) truoc: 1,8 trieu nhan TMS chi con vai nghin nhom
g AS (
  SELECT extract(year FROM ngay)::int AS nam, (ngay >= DATE '2026-06-01') AS tu_2026_06, po_id, po_fac,
         count(*) AS n
  FROM nh GROUP BY 1, 2, 3, 4
)
SELECT 'Q2' AS q, (SELECT fac FROM f) AS fac, g.nam, g.tu_2026_06,
       sum(g.n) AS nhan_sp_song,
       coalesce(sum(g.n) FILTER (WHERE g.po_id IS NOT NULL), 0) AS m1_co_po,
       coalesce(sum(g.n) FILTER (WHERE po.po_id IS NOT NULL), 0) AS po_co_gi,
       coalesce(sum(g.n) FILTER (WHERE po.co_lo_a), 0) AS m4_lo_a,
       coalesce(sum(g.n) FILTER (WHERE po.co_lo_b), 0) AS m4_lo_b,
       coalesce(sum(g.n) FILTER (WHERE po.co_lo_a OR po.co_lo_b), 0) AS m4_lo_a_hoac_b
FROM g
LEFT JOIN po ON po.po_id = g.po_id AND po.po_factory_code = g.po_fac
GROUP BY 1, 2, 3, 4 ORDER BY 3, 4;

-- Q3. M2: PO cua nhan SP song (trung lenh) co >= 1 luot GI production. Tach theo nam / moc cua nhan SP dau tien cua
-- PO. i_top_po rong o ca hai nha may (do 08/10) -> khong co "PO cha" de gop.
WITH f AS (SELECT CASE WHEN current_database() LIKE 'raw\_tms\_%' THEN 'FAC01'
                       WHEN current_database() LIKE 'raw\_djvn\_%' THEN 'DJVN1' END AS fac),
pn AS (
  SELECT o.i_prod_order_id AS po_id, o.i_factory_code AS po_fac, bool_or(o.i_state = 'DELETED') AS po_xoa,
         min((l.i_dte_log_i + interval '7 hours')::date) AS ngay_dau
  FROM public.t_serial_label sl
  JOIN public.t_label l ON l.label_id = sl.label_id AND l.i_factory_code = sl.i_factory_code
  LEFT JOIN public.t_label_detail d ON d.label_detail_id = l.label_detail_id
                                   AND d.i_factory_code = l.label_detail_factory_code
  JOIN public.t_serial_label_detail sd ON sd.label_detail_id = sl.label_detail_id
                                      AND sd.i_factory_code = sl.serial_label_detail_factory_code
  JOIN public.t_md_production_order o ON o.i_prod_order_id = sd.i_prod_order_id
                                     AND o.i_factory_code = sd.i_prod_order_factory_code
  WHERE sl.i_factory_code = (SELECT fac FROM f)
    AND l.i_state IS DISTINCT FROM 'DELETED' AND d.i_state IS DISTINCT FROM 'DELETED'
  GROUP BY 1, 2
),
gp AS (
  SELECT m.po_id, m.po_factory_code, count(*) AS luot
  FROM mes_core.fact_stock_move m
  WHERE m.factory = (SELECT fac FROM f) AND m.kind = 'GI' AND m.move_type = 'production' AND m.po_id IS NOT NULL
  GROUP BY 1, 2
)
SELECT 'Q3' AS q, (SELECT fac FROM f) AS fac, extract(year FROM pn.ngay_dau)::int AS nam,
       (pn.ngay_dau >= DATE '2026-06-01') AS tu_2026_06,
       count(*) AS so_po,
       count(*) FILTER (WHERE pn.po_xoa) AS po_da_xoa,
       count(gp.po_id) AS m2_po_co_gi,
       coalesce(sum(gp.luot), 0) AS luot_gi
FROM pn
LEFT JOIN gp ON gp.po_id = pn.po_id AND gp.po_factory_code = pn.po_fac
GROUP BY 1, 2, 3, 4 ORDER BY 3, 4;

-- Q4. M3: luot GI production (fact, da loc) tra ra lo theo hai cach, tach nam / moc. Tong cach (b) moi nam cong lai
-- phai bang Q5 B10b-0 (TMS 100.051 / 173.988, DJVN 63.127 / 163.986).
WITH f AS (SELECT CASE WHEN current_database() LIKE 'raw\_tms\_%' THEN 'FAC01'
                       WHEN current_database() LIKE 'raw\_djvn\_%' THEN 'DJVN1' END AS fac),
lo_a AS (
  SELECT DISTINCT t.label_no FROM public.t_label t
  WHERE t.i_factory_code = (SELECT fac FROM f) AND t.label_no IS NOT NULL AND coalesce(t.lot_no, '') <> ''
),
lo_b AS (
  SELECT DISTINCT r.label_no FROM mes_core.fact_stock_move r
  WHERE r.factory = (SELECT fac FROM f) AND r.kind = 'GR' AND r.move_type = 'purchase'
    AND r.label_no IS NOT NULL AND coalesce(r.lot_no, '') <> ''
)
SELECT 'Q4' AS q, (SELECT fac FROM f) AS fac, extract(year FROM m.date)::int AS nam,
       (m.date >= DATE '2026-06-01') AS tu_2026_06,
       count(*) AS luot_gi_sx,
       count(m.po_id) AS co_po,
       count(m.label_no) AS co_nhan,
       count(a.label_no) AS m3_lo_a,
       count(b.label_no) AS m3_lo_b,
       count(*) FILTER (WHERE a.label_no IS NOT NULL OR b.label_no IS NOT NULL) AS m3_lo_a_hoac_b
FROM mes_core.fact_stock_move m
LEFT JOIN lo_a a ON a.label_no = m.label_no
LEFT JOIN lo_b b ON b.label_no = m.label_no
WHERE m.factory = (SELECT fac FROM f) AND m.kind = 'GI' AND m.move_type = 'production'
GROUP BY 1, 2, 3, 4 ORDER BY 3, 4;

-- Q5. So lo / PO (PO cua nhan SP song co it nhat mot lo): lo = (ma vat tu, lot_no) — lot_no co the trung giua cac
-- vat tu. Ba dong: cach (a), (b), (a) hoac (b). p95 lon -> tap lo moi con hang qua rong, bao B10b-1.
WITH f AS (SELECT CASE WHEN current_database() LIKE 'raw\_tms\_%' THEN 'FAC01'
                       WHEN current_database() LIKE 'raw\_djvn\_%' THEN 'DJVN1' END AS fac),
pn AS (
  SELECT DISTINCT sd.i_prod_order_id AS po_id, sd.i_prod_order_factory_code AS po_fac
  FROM public.t_serial_label sl
  JOIN public.t_label l ON l.label_id = sl.label_id AND l.i_factory_code = sl.i_factory_code
  LEFT JOIN public.t_label_detail d ON d.label_detail_id = l.label_detail_id
                                   AND d.i_factory_code = l.label_detail_factory_code
  JOIN public.t_serial_label_detail sd ON sd.label_detail_id = sl.label_detail_id
                                      AND sd.i_factory_code = sl.serial_label_detail_factory_code
  WHERE sl.i_factory_code = (SELECT fac FROM f)
    AND l.i_state IS DISTINCT FROM 'DELETED' AND d.i_state IS DISTINCT FROM 'DELETED'
    AND sd.i_prod_order_id IS NOT NULL
),
lo AS (
  SELECT DISTINCT 'a' AS cach, t.label_no, t.lot_no FROM public.t_label t
  WHERE t.i_factory_code = (SELECT fac FROM f) AND t.label_no IS NOT NULL AND coalesce(t.lot_no, '') <> ''
  UNION
  SELECT 'b', r.label_no, r.lot_no FROM mes_core.fact_stock_move r
  WHERE r.factory = (SELECT fac FROM f) AND r.kind = 'GR' AND r.move_type = 'purchase'
    AND r.label_no IS NOT NULL AND coalesce(r.lot_no, '') <> ''
),
x AS (
  SELECT m.po_id, m.po_factory_code, m.material_code, lo.cach, lo.lot_no
  FROM mes_core.fact_stock_move m
  JOIN lo ON lo.label_no = m.label_no
  JOIN pn ON pn.po_id = m.po_id AND pn.po_fac = m.po_factory_code
  WHERE m.factory = (SELECT fac FROM f) AND m.kind = 'GI' AND m.move_type = 'production'
),
-- moi PO dem lo rieng tung cach va gop hai cach (mot lo co the ra ca hai cach -> khong cong don)
k AS (
  SELECT po_id, po_factory_code, cach, count(DISTINCT (material_code, lot_no)) AS n FROM x GROUP BY 1, 2, 3
  UNION ALL
  SELECT po_id, po_factory_code, 'a_hoac_b', count(DISTINCT (material_code, lot_no)) FROM x GROUP BY 1, 2
)
SELECT 'Q5' AS q, (SELECT fac FROM f) AS fac, k.cach,
       (SELECT count(*) FROM pn) AS po_cua_nhan_sp,
       count(*) AS po_co_lo,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY k.n) AS lo_moi_po_trung_vi,
       percentile_cont(0.95) WITHIN GROUP (ORDER BY k.n) AS lo_moi_po_p95,
       max(k.n) AS lo_moi_po_max
FROM k GROUP BY 1, 2, 3 ORDER BY 3;
