-- B03f1: LICH LAM VIEC (fact_work_calendar) — nen cua MAU SO OEE (thoi gian lam viec co ke hoach).
-- Nguon: t_md_work_calendar_summary. KHONG dung t_md_work_calendar lam nguon dong: bang do la ban KHAI lich
-- (process x ngay x kieu lich), con summary la lich DA TRAI RA tung doan cho tung process — thu cau hoi OEE can.
-- (B03v3 chi dung t_md_work_calendar de biet mot bo doan do ban khai nao sinh ra -> kieu lich -> khung ca.)
--
-- Mot dong = MOT DOAN GIO LAM cua MOT PROCESS trong mot ngay/ca, khoa la i_work_calendar_summary_id.
-- Mot ca bi MES chia thanh nhieu doan (truoc/sau gio nghi), nen (process, ngay, ca, i_type) KHONG
-- duy nhat: raw 20/09 TMS 45.687 / DJVN 15.157 dong trung bo nay. Vi vay KHONG DISTINCT, khong gom:
-- gom thi mat doan, DISTINCT thi hai doan dai bang nhau se bi coi la mot.
--
-- Lich o muc PROCESS, KHONG phai muc line. Mot line co nhieu process chay song song trong cung gio,
-- nen cong moi process cua line se nhan mau so OEE len bang so process cua line (raw 20/09 TMS x10,86,
-- DJVN x6,94). Mau so line = fact_line_work_minutes (core_55, lich cua process cuoi final_yn = 'Y' — chu
-- san pham 21/09); KHONG sum(minutes) GROUP BY line tren bang nay. line_id/line_code o day chi de loc.
--
-- So phut: work_time/rest_time/over_time trong raw la GIAY (doan 03:30-07:30 nghi 30 phut ghi
-- work_time 12600, rest_time 1800). minutes = work_time/60 la gio lam THUC (da tru nghi), giu nguyen
-- so MES tu bao, khong tinh lai tu hai moc. rest_minutes giu rieng de ai muon tham khao gio nghi;
-- over_minutes nhieu kha nang la tang ca (chu san pham 20/09) — raw 20/09 toan bo = 0.
-- Lich DJVN khai chua day du va chua dung thuc te (chu san pham 20/09): 1.149 dong work_time am,
-- 113 dong > 86400 giay. Giu dong, danh dau is_valid = false giong het fact_loss_time: bao cao OEE
-- phai loc is_valid, con khi MES sua lich thi dung lai la dung ngay.
--
-- date = work_date (chuoi 'YYYY-MM-DD' cua MES) ::date: ca dem bat dau 23:00 hom truoc van tinh cho
-- work_date, khong lay ngay cua i_start_date_time. Chuoi rac -> ca lan dung loi (DATE_HINT chi dong).
-- shift = i_shift_code NGUYEN BAN (khong gom ve ca 1 nhu scan/loss): lich la thu nguoi dung khai ca
-- ro rang, raw 20/09 0 dong thieu ca; thieu la MES doi cach ghi -> --check bao NULL.
-- calendar_type = i_type (D045001). TMS 33.105 dong NULL (lich cu, truoc khi MES them cot) -> giu NULL,
-- khong doan.
-- start_at/end_at = i_start_date_time/i_end_date_time: moc day du co ngay (ca qua dem), NULL o lich cu
-- TMS. start_time/end_time la gio trong ngay, luc nao cung co.
-- KHONG lay i_usr_log_*, i_dte_log_*: danh tinh/nhat ky nguoi khai lich, kho khong can (i_dte_log_i chi dung
-- ben trong cau lenh de chia bo doan, khong ra cot).
--
-- B03v3 — SUA LICH TRONG KHO (chu san pham 26/09, docs/kho-du-lieu-MES.md muc 7). MES that DE NGUYEN; cac cot goc
-- (start_time, end_time, minutes, rest_minutes, is_valid ...) giu dung so MES, cot fixed_* la so da sua. Luat:
--  * Ngay san xuat = 06:00 hom nay -> 06:00 hom sau, GIO VN. Moi doan duoc dat len truc do: fixed_start_at =
--    date + gio VN bat dau (+1 ngay neu truoc 06:00), fixed_end_at = fixed_start_at + do dai (qua nua dem +24h).
--  * Mui gio: lich TMS tu 2025-02 va toan bo DJVN luu UTC, lich cu TMS (start_at NULL) luu gio VN. Raw 20/09:
--    start_at NULL <=> lich cu, TMS 33.105 dong NULL (2023-07-10..2024-12-28) / 41.642 co (tu 2025-02-03), DJVN 0 NULL.
--  * Bo doan: mot lan MES sinh lich cho mot (process, ngay, ca) ghi cac doan cach nhau < 0,5 giay (raw 20/09 toi da
--    0,41 s TMS / 0,17 s DJVN); hai lan khai cach nhau >= 10,18 giay TMS / >= 3,96 giay DJVN (do lai B03v4 tren toan
--    raw, 0 khoang nao trong (0,5; 1] giay; DJVN tu go-live 2026-06 >= 120,92 giay). Chia PHAN: cach doan truoc > 1 giay HOAC co ban
--    ghi t_md_work_calendar (ban khai, cung process + ngay) xen giua hai doan. Ban khai cua phan: ban ghi ngay TRUOC
--    doan dau <= 1 giay hoac ngay SAU doan cuoi <= 60 giay (raw 20/09 DJVN khai hang loat cham toi 16,7 giay, TMS toi
--    30,33 giay — cua so 30 giay cu de mo coi 6 phan TMS). Hai phia deu gap o ca lich cu lan lich moi (raw 20/09 phan
--    ghep truoc / sau: TMS lich cu 374 / 13.142, lich moi 0 / 15.389, DJVN 27 / 7.709) nen cua so KHONG chia theo doi
--    MES. Uu tien ban khai co form chua dung ma ca, roi gan nhat, roi ban khai con song (khong DELETED), roi id nho.
--    Mot ban khai bi phan hai phia cung chon (B03v4): khoang giua phan gan nhat hai phia <= 1 giay -> mot lan khai, giu
--    ca hai (g4, h1); > 1 giay -> phia truoc (ban khai ghi truoc phan, kieu thieu so) nhuong neu moi phan cua no con
--    ban khai chua ai chon (h5), khong thi phia sau nhuong (g11); phan nhuong chon lai MOT luot trong ban khai chua ai
--    chon, het -> mo coi. Bo = ban khai (hai phan cung ban khai la MOT lan khai); phan khong co ban khai la bo mo coi
--    rieng. Moi trang thai ban khai: bo cua ban khai da xoa khong co khung. Khung ca lay qua
--    work_form_id -> t_md_shift_info (i_work_form_id, i_code = ma ca) — KHONG suy tu ma ca. Khung that = gio bat dau
--    khac gio ket thuc; khung 00:00-00:00 la khung chua cau hinh (form 25-30 DJVN).
--  * khai_lap_bo (luat b): ca co >= 2 bo -> giu bo cua ban khai SAU CUNG co khung that, bo con lai (ban khai cu,
--    bo mo coi khong co ban khai / ban khai khong co khung cho ca nay) excluded = true, fixed_* NULL. Khong bo nao
--    co khung that -> KHONG sua (khong doan), --check dem.
--  * tms_d001005_2024 (luat a): ca D001005 con dung 3 doan gio VN 14:45-22:30 / 18:00-14:45 / 22:30-06:00 (loi
--    chuong trinh sinh lich form 11, TMS 2024-07-30..12-17) -> dung lai 18:00-22:30 (nghi 22:00-22:30) /
--    22:30-02:30 (nghi 02:00-02:30) / 02:30-06:00 = 660 phut. Doan 14:45-22:30 -> o 1, 22:30-06:00 -> o 2,
--    18:00-14:45 -> o 3 (nhu SQL B31 01B).
--  * djvn_khung_0000 (luat c): bo con giu co khung 00:00-00:00 va dung 3 doan -> dung lai theo thu tu src_id vao
--    khung chuan 12 gio: D001001/D001004 06:00-18:00 (nghi 10:00-10:30, 14:00-14:30), D001005/D001002 18:00-06:00
--    (nghi 22:00-22:30, 02:00-02:30) = 660 phut (nhu SQL B31 01D). Ma ca khac / so doan khac 3 -> khong sua.
--  * Doan khong thuoc luat nao: fixed_* = so goc dat len truc ngay san xuat, fix_rule NULL.
--  * fixed_is_valid = khong bi loai VA fixed_minutes trong [0, 1440] — mau so OEE line (core_55) dung cot nay.
-- --check tinh lai doc lap tung doan (SQL viet rieng) va so hai chieu; dem so ca theo fix_rule de thay MES con
-- sinh loi khong.
CREATE TABLE mes_core_new.fact_work_calendar AS
WITH c0 AS (
    SELECT :'factory'::text                AS factory,
           c.i_work_calendar_summary_id    AS src_id,
           c.work_date::date               AS date,
           c.i_shift_code                  AS shift,
           c.i_type                        AS calendar_type,
           c.process_id,
           p.i_code                        AS process_code,
           l.line_id,
           l.i_code                        AS line_code,
           c.start_time,
           c.end_time,
           c.i_start_date_time             AS start_at,
           c.i_end_date_time               AS end_at,
           c.work_time::numeric / 60       AS minutes,
           c.rest_time::numeric / 60       AS rest_minutes,
           c.over_time::numeric / 60       AS over_minutes,
           -- Cung nguong voi fact_loss_time: am hoac dai hon 24 gio la loi he thong cua MES. 86400 dung
           -- ranh gioi VAN hop le (mot doan lam tron ngay). So sanh sau ::numeric (giong cot minutes): raw
           -- doi work_time sang chuoi so thi van dung duoc, chuoi rac thi ca lan dung loi.
           (c.work_time::numeric >= 0 AND c.work_time::numeric <= 86400) AS is_valid,
           CASE WHEN c.work_time::numeric < 0 THEN 'minutes_am'::text
                WHEN c.work_time::numeric > 86400 THEN 'qua_24_gio'::text END AS invalid_reason,
           c.i_state                       AS state,
           -- Chi dung trong cau lenh nay (khong ra cot). rid: noi lai dung dong (src_id trung thi --check phai thay
           -- dung so dong thua, noi theo src_id se nhan dong)
           row_number() OVER ()            AS rid,
           c.work_date                     AS wd_raw,
           c.pr_i_factory_code             AS pf,
           c.i_dte_log_i                   AS log_i,
           c.start_time + CASE WHEN c.i_start_date_time IS NULL THEN interval '0' ELSE interval '7 hours' END AS vs,
           c.end_time + CASE WHEN c.i_start_date_time IS NULL THEN interval '0' ELSE interval '7 hours' END AS ve
    FROM public.t_md_work_calendar_summary c
    -- process -> line: cung khoa noi voi dim_org (core_10). Danh muc khong loc state: lich cu con tro
    -- process da an/xoa van phai ra line.
    LEFT JOIN public.t_md_process p
           ON p.process_id = c.process_id AND p.i_factory_code = c.pr_i_factory_code
    LEFT JOIN public.t_md_line l
           ON l.line_id = p.line_id AND l.i_factory_code = p.line_i_factory_code
    WHERE :cal_filter
), rc AS (
    -- So ban khai (cung process, ngay; moi trang thai) ghi TRUOC moi doan. So nay doi giua hai doan lien tiep = co ban
    -- khai xen giua -> hai lan khai khac nhau du chi cach nhau < 1 giay (tester B03v3: p3)
    SELECT c0.rid, count(w.i_work_calendar_id) AS n_rec
    FROM c0
    LEFT JOIN public.t_md_work_calendar w
           ON w.process_id = c0.process_id AND w.pr_i_factory_code = c0.pf AND w.work_date = c0.wd_raw
          AND w.i_dte_log_i < c0.log_i
    GROUP BY c0.rid
), c1 AS (
    -- Mo phan moi: doan dau cua ca, cach doan truoc qua 1 giay, hoac co ban khai xen giua
    SELECT c0.rid, c0.src_id, c0.process_id, c0.pf, c0.wd_raw, c0.date, c0.shift, c0.log_i, c0.vs, c0.ve,
           CASE WHEN c0.log_i - lag(c0.log_i) OVER w <= interval '1 second' AND rc.n_rec = lag(rc.n_rec) OVER w
                THEN 0 ELSE 1 END AS new_part
    FROM c0
    JOIN rc ON rc.rid = c0.rid
    WINDOW w AS (PARTITION BY c0.process_id, c0.date, c0.shift ORDER BY c0.log_i, c0.src_id, c0.rid)
), c1b AS (
    SELECT c1.rid, c1.src_id, c1.process_id, c1.pf, c1.wd_raw, c1.date, c1.shift, c1.log_i, c1.vs, c1.ve,
           sum(c1.new_part) OVER (PARTITION BY c1.process_id, c1.date, c1.shift
                                  ORDER BY c1.log_i, c1.src_id, c1.rid) AS part
    FROM c1
), pt AS (
    SELECT c1b.process_id, c1b.pf, c1b.wd_raw, c1b.date, c1b.shift, c1b.part, min(c1b.log_i) AS t0,
           max(c1b.log_i) AS t1
    FROM c1b
    GROUP BY c1b.process_id, c1b.pf, c1b.wd_raw, c1b.date, c1b.shift, c1b.part
), cnd AS (
    -- Ung vien ban khai cua phan: ban ghi ngay TRUOC doan dau (<= 1 giay) hoac ngay SAU doan cuoi (<= 60 giay; raw
    -- 20/09 DJVN cham toi 16,7 giay, TMS toi 30,33 giay). Hai phia deu co o CA HAI doi MES (do B03v4 vong 2 tren raw
    -- 20/09, phan da ghep: TMS lich cu 374 truoc / 13.142 sau, lich moi 0 / 15.389; DJVN 27 / 7.709) nen khong chia cua
    -- so theo doi MES duoc. Moi trang thai: phan cua ban khai da xoa phai noi vao ban khai do. Xep hang: form chua dung
    -- ma ca (t_md_shift_info), roi gan nhat, roi ban khai con song (cach deu thi ban da xoa khong duoc lay lam khung chi
    -- vi id nho), roi id nho. rk = 1 la lua chon dau; cac hang sau de phan phai nhuong chon lai (lnw).
    SELECT p.process_id, p.date, p.shift, p.part, w.i_work_calendar_id AS wid,
           greatest(p.t0 - w.i_dte_log_i, w.i_dte_log_i - p.t1) AS dist,
           (w.i_dte_log_i >= p.t1) AS k_sau,
           row_number() OVER (PARTITION BY p.process_id, p.date, p.shift, p.part ORDER BY
             EXISTS (SELECT 1 FROM public.t_md_shift_info x
                     WHERE x.i_work_form_id = w.work_form_id AND x.work_form_factory_code = w.work_form_factory_code
                       AND x.i_code = p.shift AND x.i_state <> 'DELETED') DESC,
             greatest(p.t0 - w.i_dte_log_i, w.i_dte_log_i - p.t1),
             w.i_state IS DISTINCT FROM 'DELETED' DESC, w.i_work_calendar_id) AS rk
    FROM pt p
    LEFT JOIN public.t_md_work_calendar w
           ON w.process_id = p.process_id AND w.pr_i_factory_code = p.pf AND w.work_date = p.wd_raw
          AND ((w.i_dte_log_i <= p.t0 AND w.i_dte_log_i >= p.t0 - interval '1 second')
               OR (w.i_dte_log_i >= p.t1 AND w.i_dte_log_i <= p.t1 + interval '60 seconds'))
), lnk AS (
    -- Lua chon dau cua moi phan (khong ban khai nao -> wid NULL, mo coi)
    SELECT c.process_id, c.date, c.shift, c.part, c.wid, c.dist, c.k_sau
    FROM cnd c
    WHERE c.rk = 1
), tc AS (
    -- Moi phan chon rieng nen mot ban khai K co the bi hai lan khai cung nhan (reviewer B03v3, ca g11). span = khoang
    -- giua phan gan nhat hai phia cua K (phan ma K ghi SAU no + phan ma K ghi TRUOC no), chia theo ca (mot ban khai
    -- sinh doan cho nhieu ca, tester B03v4 h3). NULL = chi mot phia (p2b: lan khai MES cham tach hai phan cung phia).
    SELECT l.process_id, l.date, l.shift, l.part, l.wid, l.k_sau,
           min(l.dist) FILTER (WHERE l.k_sau) OVER k + min(l.dist) FILTER (WHERE NOT l.k_sau) OVER k AS span
    FROM lnk l
    WINDOW k AS (PARTITION BY l.process_id, l.date, l.shift, l.wid)
), alt AS (
    -- Ban khai thay the cua phan: ung vien hang cao nhat ma CHUA phan nao cung ca chon (mot luot, khong day chuyen)
    SELECT DISTINCT ON (c.process_id, c.date, c.shift, c.part) c.process_id, c.date, c.shift, c.part, c.wid
    FROM cnd c
    WHERE c.wid IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM lnk h WHERE h.process_id = c.process_id AND h.date = c.date AND h.shift = c.shift
                                               AND h.wid = c.wid)
    ORDER BY c.process_id, c.date, c.shift, c.part, c.rk
), tn AS (
    -- truoc_nhuong: MOI phan phia truoc cua K (K ghi truoc phan — kieu thieu so, raw 20/09 401 phan so voi 36.240
    -- kieu sau) con ban khai thay the
    SELECT t.process_id, t.date, t.shift, t.part, t.wid, t.k_sau, t.span, a.wid AS alt_wid,
           bool_and(a.wid IS NOT NULL) FILTER (WHERE NOT t.k_sau)
               OVER (PARTITION BY t.process_id, t.date, t.shift, t.wid) AS truoc_nhuong
    FROM tc t
    LEFT JOIN alt a ON a.process_id = t.process_id AND a.date = t.date AND a.shift = t.shift AND a.part = t.part
), lnw AS (
    -- B03v4 vong 2: span <= 1 giay (= CAL_BATCH_GAP_SECS) -> K xen giua MOT lan khai (g4; h1: 0,03 / 0,07 s), giu ca
    -- hai phia. span > 1 giay -> hai lan khai tranh K, mot phia nhuong va chon lai trong alt (het -> mo coi):
    -- phia truoc nhuong neu moi phan cua no con ban khai khac (h5: lan khai B ghi 0,5 s sau K_A cua A nhung co ban khai
    -- rieng K_B 7,48 s sau B -> A giu K_A, B lay K_B), khong thi phia sau nhuong (g11: bo mo coi B 39,86 s truoc K,
    -- lan khai MES cu A 0,5 s sau K khong con ban khai nao -> B mo coi). KHONG dung "phia xa nhuong": o h5 phia xa la A,
    -- A se lay K_B (da xoa, khong khung) va bi loai.
    SELECT t.process_id, t.date, t.shift, t.part,
           CASE WHEN t.span IS NULL OR t.span <= interval '1 second' THEN t.wid
                WHEN t.k_sau = coalesce(t.truoc_nhuong, false) THEN t.wid
                ELSE t.alt_wid END AS wid
    FROM tn t
), c2 AS (
    -- Bo = ban khai (cac phan cung mot ban khai la MOT lan khai, tester B03v3: p2b); phan mo coi la bo rieng (so am)
    SELECT c1b.rid, c1b.src_id, c1b.process_id, c1b.date, c1b.shift, c1b.log_i, c1b.vs, c1b.ve,
           coalesce(l.wid, -c1b.part) AS batch
    FROM c1b
    LEFT JOIN lnw l ON l.process_id = c1b.process_id AND l.date = c1b.date AND l.shift = c1b.shift
                   AND l.part = c1b.part
), bat AS (
    SELECT c2.process_id, c2.date, c2.shift, c2.batch, count(*) AS n
    FROM c2
    GROUP BY c2.process_id, c2.date, c2.shift, c2.batch
), fr AS (
    SELECT b.process_id, b.date, b.shift, b.batch, b.n, w.i_dte_log_i AS wt,
           coalesce(k.is_real, false) AS frame_real,
           coalesce(k.is_zero, false) AND NOT coalesce(k.is_real, false) AS frame_0000,
           count(*) OVER (PARTITION BY b.process_id, b.date, b.shift) AS n_batches
    FROM bat b
    LEFT JOIN public.t_md_work_calendar w ON w.i_work_calendar_id = b.batch AND w.process_id = b.process_id
    LEFT JOIN LATERAL (
        SELECT bool_or(si.start_time <> si.end_time) AS is_real,
               bool_or(si.start_time = time '00:00' AND si.end_time = time '00:00') AS is_zero
        FROM public.t_md_shift_info si
        WHERE w.i_state <> 'DELETED' AND si.i_work_form_id = w.work_form_id
          AND si.work_form_factory_code = w.work_form_factory_code AND si.i_code = b.shift AND si.i_state <> 'DELETED'
    ) k ON true
), keep AS (
    -- Luat b: ca co >= 2 bo -> bo cua ban khai sau cung co khung that
    SELECT DISTINCT ON (f.process_id, f.date, f.shift) f.process_id, f.date, f.shift, f.batch AS keep_batch
    FROM fr f
    WHERE f.frame_real AND f.n_batches > 1
    ORDER BY f.process_id, f.date, f.shift, f.wt DESC, f.batch DESC
), c3 AS (
    SELECT c2.rid, c2.process_id, c2.date, c2.shift, c2.vs, c2.ve,
           (k.keep_batch IS NOT NULL) AS dup_fixed,
           (k.keep_batch IS NOT NULL AND c2.batch <> k.keep_batch) AS excluded,
           fr.frame_0000, fr.n AS batch_n,
           row_number() OVER (PARTITION BY c2.process_id, c2.date, c2.shift, c2.batch ORDER BY c2.src_id, c2.rid) AS pos
    FROM c2
    LEFT JOIN keep k ON k.process_id = c2.process_id AND k.date = c2.date AND k.shift = c2.shift
    -- LEFT: doan thieu process/ngay/ca (raw 20/09: 0) khong noi duoc bo nao nhung van la mot dong cua bang
    LEFT JOIN fr ON fr.process_id = c2.process_id AND fr.date = c2.date AND fr.shift = c2.shift
                AND fr.batch = c2.batch
), pa AS (
    -- Luat a: ca D001005 (doan con giu) dung 3 doan mau form 11 theo gio VN
    SELECT c3.process_id, c3.date, c3.shift
    FROM c3
    WHERE NOT c3.excluded AND c3.shift = 'D001005'
    GROUP BY c3.process_id, c3.date, c3.shift
    HAVING count(*) = 3 AND count(DISTINCT (c3.vs, c3.ve)) = 3
       AND bool_and((c3.vs, c3.ve) IN ((time '14:45', time '22:30'), (time '18:00', time '14:45'),
                                       (time '22:30', time '06:00')))
), c4 AS (
    SELECT c3.rid, c3.excluded,
           CASE WHEN c3.excluded THEN 'khai_lap_bo'
                WHEN pa.process_id IS NOT NULL THEN 'tms_d001005_2024'
                WHEN c3.frame_0000 AND c3.batch_n = 3 AND c3.shift IN ('D001001', 'D001004', 'D001002', 'D001005')
                     THEN 'djvn_khung_0000'
                WHEN c3.dup_fixed THEN 'khai_lap_bo' END AS fix_rule,
           CASE WHEN pa.process_id IS NOT NULL
                THEN CASE c3.vs WHEN time '14:45' THEN 1 WHEN time '22:30' THEN 2 ELSE 3 END
                ELSE c3.pos END AS slot,
           -- Moc khung chuan (gio VN): ca ngay 06:00, ca dem 18:00 cua chinh ngay san xuat
           c3.date + CASE WHEN c3.shift IN ('D001005', 'D001002') THEN time '18:00' ELSE time '06:00' END AS moc
    FROM c3
    LEFT JOIN pa ON pa.process_id = c3.process_id AND pa.date = c3.date AND pa.shift = c3.shift
), fx AS (
    SELECT c4.rid, c4.excluded, c4.fix_rule, c4.fix_rule IN ('tms_d001005_2024', 'djvn_khung_0000') AS rebuilt,
           c4.moc, s.o_bd, s.o_kt, s.o_rest
    FROM c4
    -- Khung chuan 12 gio: (o, phut tu moc bat dau, ket thuc, phut nghi o cuoi doan) -> 240 + 210 + 210 = 660
    LEFT JOIN (VALUES (1, 0, 270, 30), (2, 270, 510, 30), (3, 510, 720, 0)) AS s (slot, o_bd, o_kt, o_rest)
           ON s.slot = c4.slot
), c7 AS (
    SELECT c0.factory, c0.src_id, c0.date, c0.shift, c0.calendar_type, c0.process_id, c0.process_code, c0.line_id,
           c0.line_code, c0.start_time, c0.end_time, c0.start_at, c0.end_at, c0.minutes, c0.rest_minutes,
           c0.over_minutes, c0.is_valid, c0.invalid_reason, c0.state,
           CASE WHEN fx.excluded THEN NULL
                WHEN fx.rebuilt THEN fx.moc + make_interval(mins => fx.o_bd)
                ELSE c0.date + c0.vs
                     + CASE WHEN c0.vs < time '06:00' THEN interval '1 day' ELSE interval '0' END END AS fixed_start_at,
           CASE WHEN fx.excluded THEN NULL
                WHEN fx.rebuilt THEN fx.moc + make_interval(mins => fx.o_kt) END AS rebuilt_end_at,
           CASE WHEN fx.excluded THEN NULL
                WHEN fx.rebuilt THEN (fx.o_kt - fx.o_bd - fx.o_rest)::numeric
                ELSE c0.minutes END AS fixed_minutes,
           CASE WHEN fx.excluded THEN NULL
                WHEN fx.rebuilt THEN fx.o_rest::numeric
                ELSE c0.rest_minutes END AS fixed_rest_minutes,
           fx.fix_rule, fx.excluded, fx.rebuilt
    FROM c0
    JOIN fx ON fx.rid = c0.rid
)
SELECT c7.factory, c7.src_id, c7.date, c7.shift, c7.calendar_type, c7.process_id, c7.process_code, c7.line_id,
       c7.line_code, c7.start_time, c7.end_time, c7.start_at, c7.end_at, c7.minutes, c7.rest_minutes, c7.over_minutes,
       c7.is_valid, c7.invalid_reason, c7.state,
       c7.fixed_start_at,
       CASE WHEN c7.rebuilt THEN c7.rebuilt_end_at
            -- Qua nua dem (ket thuc <= bat dau) dai them 24 gio, nhu core_55 truoc B03v3
            ELSE c7.fixed_start_at + (c7.end_time - c7.start_time)
                 + CASE WHEN c7.end_time <= c7.start_time THEN interval '1 day' ELSE interval '0' END END AS fixed_end_at,
       c7.fixed_minutes,
       c7.fixed_rest_minutes,
       c7.fix_rule,
       c7.excluded,
       (NOT c7.excluded AND c7.fixed_minutes >= 0 AND c7.fixed_minutes <= 1440) IS TRUE AS fixed_is_valid
FROM c7;
CREATE INDEX ON mes_core_new.fact_work_calendar (date);
CREATE INDEX ON mes_core_new.fact_work_calendar (line_id, date);
CREATE INDEX ON mes_core_new.fact_work_calendar (process_id, date);
CREATE INDEX ON mes_core_new.fact_work_calendar (src_id);
CREATE INDEX ON mes_core_new.fact_work_calendar (is_valid);
