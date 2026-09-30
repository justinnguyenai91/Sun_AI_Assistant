-- B03o: KHIEU NAI / BAO LOI CHAT LUONG (fact_quality_claim). Gop ba bang raw, moi dong = MOT phieu, khoa
-- (source, src_id) — src_id cua ba bang trung so nhau nen khong bao gio dung src_id tron:
--  * 'iqc'    — t_iqc_defect_report (loi vat tu dau vao). Raw 20/09 song: TMS 17, DJVN 3.
--  * 'pqc'    — t_pqc_defect (loi trong san xuat). TMS 6, DJVN 0.
--  * 'market' — t_market_defect (khieu nai thi truong / khach hang). TMS 9, DJVN 37.
-- Moi nhanh chi loc :claim_<source>_filter = bo DELETED (giu HIDDEN) + dung ma nha may (build_core.claim_filter).
--
-- MOC GO-LIVE (chu san pham 25/09, phuong an C): KHONG cat theo moc go-live DJVN — ngoai le cua luat moc chung. Khieu
-- nai xay ra truoc 06/2026 nhung nhap MES sau go-live (30/37 khieu nai thi truong DJVN, vd id 36: khieu nai 03/01, nhap
-- 20/06) la khieu nai THAT, cat theo ngay khieu nai se mat gan het. Giu moi dong song, chi gan co
-- claim_before_go_live = ngay khieu nai (date) < moc (-v claim_go_live = 'YYYY-MM-DD', '' voi nha may khong co moc ->
-- FAC01 luon false). date NULL -> false (khong biet ngay thi khong gan nhan "truoc moc"), nhu before_go_live cua ton.
--
-- NGAY: moi cot ngay raw la chuoi 'YYYY-MM-DD'. Chi ep kieu khi dung dang VA la ngay co that (pg_input_is_valid); sai
-- dang -> NULL, --check dem — mot o nhap tay sai KHONG duoc lam ROLLBACK ca kho (nhu plan_date cua core_65). Chuoi rong
-- hay toan khoang trang -> NULL (chua nhap); "rong thi lay cot sau" xet sau khi bo MOI khoang trang hai dau (B03o2:
-- dau cach, tab, xuong dong, NBSP U+00A0, U+3000 — btrim() chi bo dau cach) de o '  ' / '\t' van lay ngay du phong.
--   date       = ngay khieu nai: market open_claim_date; iqc open_claim_date, rong thi checking_date (TMS id 1..9 chi
--                co ngay kiem); pqc i_defect_date.
--   claim_date = ngay mo khieu nai ghi tren phieu (open_claim_date / i_open_claim_date).
--   close_date = chi market: completion_date, rong thi processing_date. iqc/pqc khong co cot dong phieu.
-- log_time = luc nhap MES (i_dte_log_i) — de thay khieu nai nhap tre bao lau so voi ngay xay ra.
--
-- claim_no = i_defect_id: MES DUNG LAI cung so cho nhieu phieu (DJVN DJKR2026072410 bon phieu) -> KHONG phai khoa,
-- --check chi dem trung.
-- ng_qty: iqc ng_qty (vat tu), pqc i_defect_qty, market ng_qty (san pham khach tra) — ba don vi dem khac nhau:
-- KHONG duoc cong ng_qty giua cac source.
-- Ma MES giu nguyen kem ten tu t_common_code (bang ma dung chung, khong co nha may; gom theo i_code truoc khi noi de
-- ma lap khong nhan dong): category D065, status D066, claim_status D109 (chi market), factor_4m D101, caused_by
-- D108 (chi iqc), partner_type D028 (chi market).
-- Vat tu / doi tac noi theo ID kem ma nha may (nhu core_60): iqc material_id (thanh pham) + part_id (linh kien loi,
-- part_material_code) + supplier_id; pqc i_material_defect_id + i_supplier_id; market material_master_id +
-- partner_code_id. Doi tac chi lay ma + ten giao dich (i_national_name). Moi buoc LEFT JOIN, danh muc giu moi trang thai.
-- B40c (N7): partner_id = i_partner_code_id cua doi tac NOI DUOC (NULL khi khong noi duoc) — dau nguon canh khieu_nai
-- (core_98_kg_n6). Ma doi tac trung giua cac id (PT60 hai dong) nen canh noi theo id, khong theo partner_code. Cot o
-- CUOI bang (them cot giua lam lech view / bang cu).
-- B40c2: part_id = id linh kien loi cua phieu iqc NOI DUOC (part_id + part_factory_code qua t_md_material_master; NULL
-- khi khong noi duoc; pqc / market luon NULL) — dich canh khieu_nai iqc (luat chu SP 30/09: NCC -> LINH KIEN NCC giao,
-- material_id cua iqc la vat tu/thanh pham ghi tren phieu, TMS 9/18 phieu khac part). Cot cuoi bang, sau partner_id.
-- Chu tu go (5W2H, mo ta, nguyen nhan, bien phap, ghi chu, cau tra loi iqc) -> clean_text() (che lien lac, cat 200 ky
-- tu; raw 20/09 dai toi TMS 549 / DJVN 505 ky tu, --check dem so o bi cat). what..how_many chi pqc/market co; answer_1..7 chi iqc.
-- KHONG lay: tep dinh kem (attached_file_pks, attached_file_ok_pks, attached_file_not_good_pks,
-- iqc_defect_ng_attached_file_pks, iqc_defect_ok_attached_file_pks), nguoi lap phieu (user_id, user_factory_code),
-- danh tinh nguoi ghi (i_usr_log_i, i_usr_log_u), co gui email (is_send_email).
CREATE TABLE mes_core_new.fact_quality_claim AS
WITH cc AS (
    SELECT i_code, min(i_code_name) AS code_name FROM public.t_common_code GROUP BY i_code
), b AS (
    SELECT 'iqc'::text                     AS source,
           iq.iqc_defect_report_id         AS src_id,
           iq.i_defect_id                  AS claim_no,
           coalesce(nullif(regexp_replace(iq.open_claim_date, '^[[:space:]\u00a0\u3000]+|[[:space:]\u00a0\u3000]+$', '', 'g'), ''), iq.checking_date) AS date_s,
           iq.open_claim_date              AS claim_date_s,
           iq.due_date                     AS due_date_s,
           NULL::text                      AS close_date_s,
           iq.i_dte_log_i                  AS log_time,
           m.i_material_master_id          AS material_id,
           m.i_code                        AS material_code,
           m.i_name                        AS material_name,
           mp.i_code                       AS part_material_code,
           pt.i_code                       AS partner_code,
           pt.i_national_name              AS partner_name,
           pt.i_partner_code_id            AS partner_id,
           NULL::text                      AS partner_type,
           iq.ng_qty::numeric              AS ng_qty,
           iq.inspection_qty::numeric      AS inspection_qty,
           iq.lot_qty::numeric             AS lot_qty,
           NULL::numeric                   AS production_qty,
           NULL::text                      AS category,
           NULL::text                      AS status,
           NULL::text                      AS claim_status,
           iq.i_factor                     AS factor_4m,
           iq.i_caused_by                  AS caused_by,
           iq.i_time_line                  AS time_line,
           iq.lot_no,
           NULL::text AS what, NULL::text AS "when", NULL::text AS "where", NULL::text AS who, NULL::text AS why,
           NULL::text AS how, NULL::text AS how_many,
           iq.i_detail                     AS detail,
           NULL::text                      AS content,
           iq.root_cause,
           iq.root_cause_non_detection,
           iq.preventive_action,
           iq.preventive_action_non_detection,
           iq.remark,
           iq.answer_one AS answer_1, iq.answer_two AS answer_2, iq.answer_three AS answer_3, iq.answer_four AS answer_4,
           iq.answer_five AS answer_5, iq.answer_six AS answer_6, iq.answer_seven AS answer_7,
           iq.i_state                      AS state,
           mp.i_material_master_id         AS part_id
    FROM public.t_iqc_defect_report iq
    LEFT JOIN public.t_md_material_master m
           ON m.i_material_master_id = iq.material_id AND m.i_factory_code = iq.material_factory_code
    LEFT JOIN public.t_md_material_master mp
           ON mp.i_material_master_id = iq.part_id AND mp.i_factory_code = iq.part_factory_code
    LEFT JOIN public.t_partner_code pt
           ON pt.i_partner_code_id = iq.supplier_id AND pt.i_factory_code = iq.supplier_factory_code
    WHERE :claim_iqc_filter
    UNION ALL
    SELECT 'pqc'::text,
           pq.i_pqc_defect_id,
           pq.i_defect_id,
           pq.i_defect_date,
           pq.i_open_claim_date,
           pq.i_due_date,
           NULL::text,
           pq.i_dte_log_i,
           m.i_material_master_id,
           m.i_code,
           m.i_name,
           NULL::text,
           pt.i_code,
           pt.i_national_name,
           pt.i_partner_code_id,
           NULL::text,
           pq.i_defect_qty::numeric,
           NULL::numeric,
           NULL::numeric,
           pq.i_production_qty::numeric,
           NULL::text,
           NULL::text,
           NULL::text,
           pq.i_factor,
           NULL::text,
           pq.i_time_line,
           NULL::text,
           pq.i_what, pq.i_when, pq.i_where, pq.i_who, pq.i_why, pq.i_how, pq.i_how_many,
           pq.i_detail,
           NULL::text,
           pq.root_cause,
           pq.root_cause_non_detection,
           pq.preventive_action,
           pq.preventive_action_non_detection,
           pq.i_remark,
           NULL::text, NULL::text, NULL::text, NULL::text, NULL::text, NULL::text, NULL::text,
           pq.i_state,
           NULL::bigint
    FROM public.t_pqc_defect pq
    LEFT JOIN public.t_md_material_master m
           ON m.i_material_master_id = pq.i_material_defect_id AND m.i_factory_code = pq.i_material_defect_factory_code
    LEFT JOIN public.t_partner_code pt
           ON pt.i_partner_code_id = pq.i_supplier_id AND pt.i_factory_code = pq.i_supplier_factory_code
    WHERE :claim_pqc_filter
    UNION ALL
    SELECT 'market'::text,
           mk.market_defect_id,
           mk.i_defect_id,
           mk.open_claim_date,
           mk.open_claim_date,
           mk.due_date,
           coalesce(nullif(regexp_replace(mk.completion_date, '^[[:space:]\u00a0\u3000]+|[[:space:]\u00a0\u3000]+$', '', 'g'), ''), mk.processing_date),
           mk.i_dte_log_i,
           m.i_material_master_id,
           m.i_code,
           m.i_name,
           NULL::text,
           pt.i_code,
           pt.i_national_name,
           pt.i_partner_code_id,
           mk.partner_type,
           mk.ng_qty::numeric,
           NULL::numeric,
           NULL::numeric,
           NULL::numeric,
           mk.category,
           mk.status,
           mk.claim_status,
           mk.i_factor,
           NULL::text,
           mk.i_time_line,
           mk.lot_no,
           mk.i_what, mk.i_when, mk.i_where, mk.i_who, mk.i_why, mk.i_how, mk.i_how_many,
           NULL::text,
           mk.content,
           mk.root_cause,
           mk.root_cause_non_detection,
           mk.preventive_action,
           mk.preventive_action_non_detection,
           mk.remark,
           NULL::text, NULL::text, NULL::text, NULL::text, NULL::text, NULL::text, NULL::text,
           mk.i_state,
           NULL::bigint
    FROM public.t_market_defect mk
    LEFT JOIN public.t_md_material_master m
           ON m.i_material_master_id = mk.material_master_id AND m.i_factory_code = mk.material_factory_code
    LEFT JOIN public.t_partner_code pt
           ON pt.i_partner_code_id = mk.partner_code_id AND pt.i_factory_code = mk.partner_factory_code
    WHERE :claim_market_filter
)
SELECT :'factory'::text                AS factory,
       b.source,
       b.src_id,
       b.claim_no,
       dt.d                            AS date,
       CASE WHEN btrim(b.claim_date_s) ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' AND pg_input_is_valid(btrim(b.claim_date_s), 'date')
            THEN btrim(b.claim_date_s)::date END AS claim_date,
       CASE WHEN btrim(b.due_date_s) ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' AND pg_input_is_valid(btrim(b.due_date_s), 'date')
            THEN btrim(b.due_date_s)::date END AS due_date,
       CASE WHEN btrim(b.close_date_s) ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' AND pg_input_is_valid(btrim(b.close_date_s), 'date')
            THEN btrim(b.close_date_s)::date END AS close_date,
       b.log_time,
       coalesce(dt.d < nullif(:'claim_go_live', '')::date, false) AS claim_before_go_live,
       b.material_id,
       b.material_code,
       b.material_name,
       b.part_material_code,
       b.partner_code,
       b.partner_name,
       b.partner_type,
       c_pt.code_name                  AS partner_type_name,
       b.ng_qty,
       b.inspection_qty,
       b.lot_qty,
       b.production_qty,
       b.category,
       c_ca.code_name                  AS category_name,
       b.status,
       c_st.code_name                  AS status_name,
       b.claim_status,
       c_cs.code_name                  AS claim_status_name,
       b.factor_4m,
       c_fa.code_name                  AS factor_4m_name,
       b.caused_by,
       c_cb.code_name                  AS caused_by_name,
       b.time_line,
       b.lot_no,
       mes_core_new.clean_text(b.what)     AS what,
       mes_core_new.clean_text(b."when")   AS "when",
       mes_core_new.clean_text(b."where")  AS "where",
       mes_core_new.clean_text(b.who)      AS who,
       mes_core_new.clean_text(b.why)      AS why,
       mes_core_new.clean_text(b.how)      AS how,
       mes_core_new.clean_text(b.how_many) AS how_many,
       mes_core_new.clean_text(b.detail)   AS detail,
       mes_core_new.clean_text(b.content)  AS content,
       mes_core_new.clean_text(b.root_cause) AS root_cause,
       mes_core_new.clean_text(b.root_cause_non_detection) AS root_cause_non_detection,
       mes_core_new.clean_text(b.preventive_action) AS preventive_action,
       mes_core_new.clean_text(b.preventive_action_non_detection) AS preventive_action_non_detection,
       mes_core_new.clean_text(b.remark)   AS remark,
       mes_core_new.clean_text(b.answer_1) AS answer_1,
       mes_core_new.clean_text(b.answer_2) AS answer_2,
       mes_core_new.clean_text(b.answer_3) AS answer_3,
       mes_core_new.clean_text(b.answer_4) AS answer_4,
       mes_core_new.clean_text(b.answer_5) AS answer_5,
       mes_core_new.clean_text(b.answer_6) AS answer_6,
       mes_core_new.clean_text(b.answer_7) AS answer_7,
       b.state,
       b.partner_id,
       b.part_id
FROM b
CROSS JOIN LATERAL (
    SELECT CASE WHEN btrim(b.date_s) ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' AND pg_input_is_valid(btrim(b.date_s), 'date')
                THEN btrim(b.date_s)::date END AS d
) dt
LEFT JOIN cc c_pt ON c_pt.i_code = b.partner_type
LEFT JOIN cc c_ca ON c_ca.i_code = b.category
LEFT JOIN cc c_st ON c_st.i_code = b.status
LEFT JOIN cc c_cs ON c_cs.i_code = b.claim_status
LEFT JOIN cc c_fa ON c_fa.i_code = b.factor_4m
LEFT JOIN cc c_cb ON c_cb.i_code = b.caused_by;
CREATE INDEX ON mes_core_new.fact_quality_claim (date);
CREATE INDEX ON mes_core_new.fact_quality_claim (source, src_id);
CREATE INDEX ON mes_core_new.fact_quality_claim (material_code);
