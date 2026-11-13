-- B10b-1a (G10b.2, luat chu SP H16 08/10): GRAPH THUC THE phan PO/GI — nhan SP -> PO (lenh san xuat) -> nhan vat tu
-- (co lo) -> vat tu. Cau hoi "lo vat tu X da xuat cho PO nao, PO do in ra nhung nhan SP nao" va nguoc lai.
-- File chay SAU core_98_kg.sql / core_98_kg_n1..n7.sql (kg_node da co nut po / material) va TRUOC core_99 doi ten schema;
-- doc fact_production_order / fact_stock_move vua dung trong mes_core_new + raw nhan (t_label, t_label_detail,
-- t_serial_label, t_serial_label_detail, t_good_issue_result).
--
-- Vi sao BANG RIENG kg_tt_node / kg_tt_edge (dieu phoi quyet 09/10): hoi_sau.walk, build_sun_core (nut trung tam,
-- KG_QUALITY) va B42 di kg_edge KHONG loc layer — ~3 trieu nut nhan chen vao kg_edge se lam moi buoc walk no ra va
-- doi nghia "nut nhieu canh nhat". Cot GIONG kg_node / kg_edge (cung khoa, cung kieu) de sau nay di noi hai lop bang
-- UNION ALL; kg_tt_node them MOT cot co ten lot_no (quy uoc core_98_kg: moi thuoc tinh them la mot cot co ten, khong
-- jsonb) — kg_node khong co cot lo.
--
-- Quy uoc:
--  * layer = 'thuc_the' o ca hai bang. Khoa nut (factory, node_type, node_id), node_id = label_id goc MES (bigint).
--    Nut po / material KHONG nhan doi o day: dau canh tro sang kg_node (layer danh_muc) cung khoa (factory, loai, id).
--  * Nut nhan_sp: moi nhan serial (t_serial_label) SONG theo luat B09c2b6 — t_label va dot in t_label_detail deu khong
--    'DELETED' (IS DISTINCT FROM: i_state NULL / HIDDEN / gia tri la cua nhan khong phai "da xoa" -> giu, nhu
--    build_core.label_dead; raw 08/10 hai nha may chi co RUNNING / DELETED). code = label_no, state = t_label.i_state,
--    name NULL; lot_no per the owner rule Q2 (GS E203): the label's own t_label.lot_no, falling back to the print
--    batch's t_label_detail.lot_no (join d below) only when the label's is empty / NULL, else NULL. The coalesce
--    in the nhan_sp branch below is the SINGLE source of this label -> batch rule: fact_serial_lot
--    (core_98_lot.sql) reads lot_no from this node and never re-derives it.
--  * Nut nhan_vt: nhan vat tu (t_label) DA XUAT CHO SAN XUAT cho mot PO noi duoc (tap dong cua canh po_xuat_nhan_vt).
--    code = label_no, lot_no = t_label.lot_no nguyen nhu MES (rong / NULL giu nguyen — --check dem), state =
--    t_label.i_state. Dong xuat cua nhan / dot in DELETED da bi fact_stock_move bo (move_filter, B09c2b6).
--    Mot nhan serial ban thanh pham xuat cho PO khac la CA nhan_sp lan nhan_vt (hai loai nut, cung id) — dung nghia.
--  * Ngay cua nhan = (t_label.i_dte_log_i + 7 gio)::date theo core_80 (coi i_dte_log_i la UTC). CHUA THONG NHAT:
--    core_98_kg coi dte_log la gio dia phuong — do cung B10b-0c truoc khi tra loi cau theo ngay. Bieu thuc GIONG HET
--    build_core.KG_TT_LABEL_DATE (test kiem).
--  * Canh (chieu nhu doc chuoi truy vet nguoc tu SP), moi canh mot dong, bom_level / shift / shift_defaulted / level NULL:
--      - nhan_sp_thuoc_po : nhan_sp -> po. PO = t_serial_label_detail.i_prod_order_id cua DOT IN SERIAL (noi
--        t_serial_label.label_detail_id + serial_label_detail_factory_code — KHONG dung t_label.label_detail_id, khac
--        nhau o ~33 nghin nhan TMS, B10b-0b). Chi khi PO cua CUNG nha may (i_prod_order_factory_code) co trong
--        fact_production_order (bo DELETED + moc go-live) — DJVN ~687 nghin nhan tro PO truoc go-live: khong canh,
--        --check dem. n_rows 1, first = last = ngay nhan, su_kien.
--      - po_xuat_nhan_vt  : po -> nhan_vt. Dong fact_stock_move xuat cho SX, dieu kien GIONG HET po_nhan_vat_tu
--        (core_98_kg_n4 / build_core._KG_MOVE_OK + _KG_PO), nhan = label_id cua dong raw t_good_issue_result
--        (gi_result_id = src_id; fact chi giu label_no). Muc gop (PO, nhan, ngay xuat): n_rows = so LUOT xuat, KHONG
--        phai so luong (sum(qty) cua fact_stock_move). first = last = ngay xuat, su_kien.
--      - nhan_vt_la       : nhan_vt -> material. Vat tu CUA NHAN (t_label_detail.i_material_id, noi (id, nha may) vao
--        t_md_material_master); raw 08/10 trung vat tu ke hoach xuat 100% hai nha may. Vat tu khong noi duoc -> khong
--        canh. n_rows 1, first = ngay nhan, last NULL, hieu_luc.
--  * Do chac (build_core.KG_TT_REL_DO_CHAC): di nhan_sp -> po -> nhan_vt ra TAP LO DA XUAT CHO PO, KHONG phai lo lap
--    vao dung con hang do (chi xac nhan lap rap — t_serial_label_verification, B10b-1b — moi biet, va khong phai vat tu
--    nao cung scan).
--  * Moi phep noi theo (id, nha may) — id trung giua nha may.
--
-- B63 (job dem 11/10 qua DW_BUILD_TIMEOUT 1800 s o CREATE TABLE kg_tt_edge): bang mes_core_new.* vua tao TRONG CUNG
-- transaction build -> autovacuum khong thay, KHONG co thong ke. 6 dieu kien loc fact_stock_move bi uoc ~1 dong (that
-- ~175 nghin TMS) -> planner noi t_label (2 trieu) x fact_stock_move CHI theo ma nha may (lop tuong duong
-- t.i_factory_code = g.label_factory_code = m.factory) = gan tich Descartes, roi moi hash voi t_good_issue_result.
-- EXPLAIN tren ban sao raw TMS 10/10. ANALYZE tay (chay duoc trong transaction, thong ke ROLLBACK theo neu build hong)
-- -> ke hoach noi g.gi_result_id = m.src_id truoc, kg_tt_edge TMS ~25 s. Khong doi ket qua: chi doi ke hoach.
ANALYZE mes_core_new.fact_stock_move, mes_core_new.fact_production_order;

CREATE TABLE mes_core_new.kg_tt_node AS
SELECT :'factory'::text   AS factory,
       'thuc_the'::text   AS layer,
       n.node_type,
       n.node_id,
       n.code,
       n.name,
       n.state,
       n.lot_no
FROM (
    SELECT 'nhan_sp'::text AS node_type, l.label_id::bigint AS node_id, l.label_no::text AS code, NULL::text AS name,
           l.i_state::text AS state, coalesce(nullif(l.lot_no, ''), nullif(d.lot_no, '')) AS lot_no
    FROM public.t_serial_label sl
    JOIN public.t_label l ON l.label_id = sl.label_id AND l.i_factory_code = sl.i_factory_code
    LEFT JOIN public.t_label_detail d ON d.label_detail_id = l.label_detail_id AND d.i_factory_code = l.label_detail_factory_code
    WHERE sl.i_factory_code = :'factory' AND l.i_state IS DISTINCT FROM 'DELETED' AND d.i_state IS DISTINCT FROM 'DELETED'
    UNION ALL
    SELECT 'nhan_vt', t.label_id::bigint, t.label_no::text, NULL::text, t.i_state::text, t.lot_no::text
    FROM public.t_label t
    WHERE t.i_factory_code = :'factory' AND (t.label_id, t.i_factory_code) IN (
        SELECT g.label_id, g.label_factory_code
        FROM mes_core_new.fact_stock_move m
        JOIN public.t_good_issue_result g ON g.gi_result_id = m.src_id AND g.i_factory_code = m.factory
        WHERE m.kind = 'GI' AND m.move_type = 'production' AND m.date IS NOT NULL AND m.material_code IS NOT NULL AND m.po_factory_code = m.factory AND m.po_id IN (SELECT o.po_id FROM mes_core_new.fact_production_order o))
) n;
-- Khoa KHONG dat UNIQUE (nhu kg_node): id trung trong raw thi dung van xong, --check SAI "trung (node_type, node_id)".
CREATE INDEX ON mes_core_new.kg_tt_node (factory, node_type, node_id);
CREATE INDEX ON mes_core_new.kg_tt_node (node_type, code);
-- B10b-2c: truy_vet (chat) doc qua view core.kg_tt_node cua sun_core = UNION cac ban sao bang nay, cot factory o view
-- la HANG ('FAC01' AS factory) -> dieu kien factory khong xuong toi bang, index co factory dung dau chi dung duoc kieu
-- quet het index. Moi bang chi chua mot nha may nen hai index duoi KHONG de factory dung dau:
--   (node_type, node_id): LATERAL lay ma / lo cua nhan theo id (sql_nhan_sp_cua_po, sql_nhan_vt_cua_po). Do 13/10 tren
--     ban sao tam du lieu sun_dw: 49-60 s (PO 250 nhan SP) / 22 s (PO DJVN 501 nhan VT) -> 0,01-0,1 s.
--   (node_type, lot_no): sql_tim_nhan('lot_no') "lo X dung vao dau": 5-7 s luc cache nguoi -> < 0,01 s.
-- Gia: ~2 + 1,3 s tao index moi nha may (TMS ~2 trieu nut), lap lai khi build_sun_core khoi phuc ban sao.
CREATE INDEX ON mes_core_new.kg_tt_node (node_type, node_id);
CREATE INDEX ON mes_core_new.kg_tt_node (node_type, lot_no);
-- Nhanh nhan_vt_la cua kg_tt_edge doc kg_tt_node vua tao: can thong ke nhu tren (B63)
ANALYZE mes_core_new.kg_tt_node;

CREATE TABLE mes_core_new.kg_tt_edge AS
SELECT :'factory'::text   AS factory,
       'thuc_the'::text   AS layer,
       e.src_type,
       e.src_id,
       e.rel,
       e.dst_type,
       e.dst_id,
       e.n_rows,
       e.first_date,
       e.last_date,
       e.time_kind,
       NULL::integer      AS bom_level,
       NULL::text         AS shift,
       NULL::boolean      AS shift_defaulted,
       NULL::text         AS level
FROM (
    SELECT 'nhan_sp'::text AS src_type, l.label_id::bigint AS src_id, 'nhan_sp_thuoc_po'::text AS rel,
           'po'::text AS dst_type, sd.i_prod_order_id::bigint AS dst_id, 1::bigint AS n_rows,
           (l.i_dte_log_i + interval '7 hours')::date AS first_date,
           (l.i_dte_log_i + interval '7 hours')::date AS last_date, 'su_kien'::text AS time_kind
    FROM public.t_serial_label sl
    JOIN public.t_label l ON l.label_id = sl.label_id AND l.i_factory_code = sl.i_factory_code
    LEFT JOIN public.t_label_detail d ON d.label_detail_id = l.label_detail_id AND d.i_factory_code = l.label_detail_factory_code
    JOIN public.t_serial_label_detail sd
      ON sd.label_detail_id = sl.label_detail_id AND sd.i_factory_code = sl.serial_label_detail_factory_code
    WHERE sl.i_factory_code = :'factory' AND l.i_state IS DISTINCT FROM 'DELETED' AND d.i_state IS DISTINCT FROM 'DELETED'
      AND sd.i_prod_order_factory_code = :'factory'
      AND sd.i_prod_order_id IN (SELECT o.po_id FROM mes_core_new.fact_production_order o)
    UNION ALL
    SELECT 'po', m.po_id::bigint, 'po_xuat_nhan_vt', 'nhan_vt', t.label_id::bigint, count(*)::bigint, m.date, m.date,
           'su_kien'
    FROM mes_core_new.fact_stock_move m
    JOIN public.t_good_issue_result g ON g.gi_result_id = m.src_id AND g.i_factory_code = m.factory
    -- Nhan cua nha may khac (cung id) khong thanh canh: nut nhan_vt khoa theo nha may dang dung (--check dem)
    JOIN public.t_label t ON t.label_id = g.label_id AND t.i_factory_code = g.label_factory_code
    WHERE m.kind = 'GI' AND m.move_type = 'production' AND m.date IS NOT NULL AND m.material_code IS NOT NULL AND m.po_factory_code = m.factory AND m.po_id IN (SELECT o.po_id FROM mes_core_new.fact_production_order o)
      AND g.label_factory_code = m.factory
    GROUP BY m.po_id, t.label_id, m.date
    UNION ALL
    SELECT 'nhan_vt', n.node_id, 'nhan_vt_la', 'material', d.i_material_id::bigint, 1::bigint,
           (t.i_dte_log_i + interval '7 hours')::date, NULL::date, 'hieu_luc'
    FROM mes_core_new.kg_tt_node n
    JOIN public.t_label t ON t.label_id = n.node_id AND t.i_factory_code = n.factory
    JOIN public.t_label_detail d ON d.label_detail_id = t.label_detail_id AND d.i_factory_code = t.label_detail_factory_code
    JOIN public.t_md_material_master mm
      ON mm.i_material_master_id = d.i_material_id AND mm.i_factory_code = d.i_material_factory_code
    WHERE n.node_type = 'nhan_vt'
) e;
CREATE INDEX ON mes_core_new.kg_tt_edge (src_type, src_id);
CREATE INDEX ON mes_core_new.kg_tt_edge (dst_type, dst_id);
