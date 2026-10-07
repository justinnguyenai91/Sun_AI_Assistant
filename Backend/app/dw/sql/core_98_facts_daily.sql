-- B08 (G10.3): BANG GOP THEO NGAY facts_daily_* — de chatbot tra loi "theo ngay / thang / line" khong phai quet bang
-- su kien trieu dong. Chi GOM (count / sum) tu cac fact vua dung trong mes_core_new, KHONG doc raw, khong them luat
-- moi: moi bo loc (DELETED, moc go-live, quet cuoi, ...) da nam o fact goc nen bang gop thua huong nguyen.
--
-- Luat chung (build_core --check tinh lai DOC LAP tu fact goc, khong doc file nay):
--  * Ngay = ngay cua CHINH dong nguon (scan i_scan_date, loi date, dung loss_date, nhap/xuat date, lenh plan_date,
--    gio lam line date). KHONG quy doi sang ngay khac: ca dem qua nua dem van thuoc ngay san xuat MES ghi.
--  * O khoa NULL (ngay NULL, line NULL, ...) van la mot nhom: GROUP BY giu NULL thanh mot nhom rieng, KHONG loc bo —
--    bo di thi tong theo thang nho hon fact goc ma khong ai thay (--check so tong theo nha may x thang, ke ca thang
--    NULL).
--  * KHONG JOIN them bang nao: moi cot khoa da co san trong fact goc. JOIN danh muc (nhieu dong mot khoa) se nhan dong.
--    Ngoai le duy nhat (B08b): muc 6 noi luot quet -> lenh theo khoa po_id de lay tact.
--  * Chi luu TU / MAU cong duoc (so dong, tong so luong, tong phut) — KHONG luu ty le: ty le khong cong duoc qua ngay /
--    line (trung binh cua ty le sai), cau hoi tu chia sau khi cong.
--  * Hai scope dung (machine / production) va hai level loi (product / part) la cot khoa: KHONG bao gio cong chung
--    (don vi / y nghia khac nhau — docs/kho-du-lieu-MES.md muc 1).
--  * rows = so dong fact goc cua nhom (count(*)), khong phai so luong.
--
-- 1. San luong: luot quet thanh pham (fact_production_scan: chi quet cuoi, khong huy/xoa). qty = sum(i_serial_qty).
CREATE TABLE mes_core_new.facts_daily_output AS
SELECT :'factory'::text  AS factory,
       s.date,
       s.shift,
       s.line_id,
       s.line_code,
       s.model_code,
       count(*)          AS rows,
       sum(s.qty)        AS qty
FROM mes_core_new.fact_production_scan s
GROUP BY s.date, s.shift, s.line_id, s.line_code, s.model_code;
CREATE INDEX ON mes_core_new.facts_daily_output (date);

-- 2. Lenh san xuat theo NGAY KE HOACH (plan_date): so cua LENH (ke hoach / thuc te / loi cua lenh), KHONG phai san
-- luong lam ra trong ngay — lenh ke hoach 31/07 chay sang 01/08 van nam o 31/07 (san luong theo ngay: facts_daily_output).
-- defect_qty = so kho tinh (B31b: tong loi MANUAL level product cua lenh, core_35), KHONG phai i_defect_qty cua MES.
-- B09d4b: tact_sum / tact_po_count = tu / mau cua avgTactTime (giay / sp). Chi lenh CO tact (> 0, huu han — cung dieu
-- kien voi ideal_minutes muc 6): lenh khong tact ma tinh 0 se keo trung binh xuong, khong phai so that. Luu tu + mau
-- (khong luu trung binh) de duong doc chia o nhom cuoi (Sigma / Sigma), khong trung binh cua trung binh.
-- tact_sec la double -> numeric truoc khi cong: tong chinh xac, khong phu thuoc thu tu cong (--check so lam tron).
CREATE TABLE mes_core_new.facts_daily_po AS
SELECT :'factory'::text  AS factory,
       o.plan_date,
       o.line_id,
       o.line_code,
       o.model_code,
       o.status,
       count(*)          AS po_count,
       sum(o.plan_qty)   AS plan_qty,
       sum(o.actual_qty) AS actual_qty,
       sum(o.defect_qty) AS defect_qty,
       coalesce(sum(o.tact_sec::numeric) FILTER (WHERE o.tact_sec > 0 AND o.tact_sec < 'Infinity'), 0) AS tact_sum,
       count(*) FILTER (WHERE o.tact_sec > 0 AND o.tact_sec < 'Infinity') AS tact_po_count
FROM mes_core_new.fact_production_order o
GROUP BY o.plan_date, o.line_id, o.line_code, o.model_code, o.status;
CREATE INDEX ON mes_core_new.facts_daily_po (plan_date);

-- 3. Loi: giu ca AUTO lan MANUAL (cot input_type), ca product lan part (cot level). Cau hoi "bao nhieu loi" mac dinh
-- loc level = 'product' AND input_type = 'MANUAL' (luat B04c: API MES chi tinh MANUAL); AUTO chi khi hoi rieng.
-- qty cua part la so vat tu (met/kg) — khong cong voi product. scrap_qty chi co o part (product luon 0).
-- line_id / line_code = chuyen cua TRAM ghi loi (B38c, chu san pham 28/09): core_30 da doi cho dong part co tram noi
-- duoc chuyen; KHONG gop theo line_*_goc (chuyen MES ghi tren dong, thuong la chuyen cua lenh).
CREATE TABLE mes_core_new.facts_daily_defect AS
SELECT :'factory'::text  AS factory,
       d.date,
       d.level,
       d.input_type,
       d.line_id,
       d.line_code,
       d.model_code,
       d.symptom_code,
       d.part_material_code,
       count(*)          AS rows,
       sum(d.qty)        AS qty,
       sum(d.scrap_qty)  AS scrap_qty
FROM mes_core_new.fact_defect d
GROUP BY d.date, d.level, d.input_type, d.line_id, d.line_code, d.model_code, d.symptom_code, d.part_material_code;
CREATE INDEX ON mes_core_new.facts_daily_defect (date);

-- 4. Mat thoi gian: scope va is_valid la cot khoa. Bao cao loc is_valid (dong am / qua 24 gio la loi he thong MES);
-- check_api (khop API) thi khong loc vi API tra moi dong. productivity giu de OEE loc 'Y'.
CREATE TABLE mes_core_new.facts_daily_loss AS
SELECT :'factory'::text  AS factory,
       l.date,
       l.scope,
       l.is_valid,
       l.productivity,
       l.line_id,
       l.line_code,
       l.workstation_code,
       l.equipment_code,
       count(*)          AS rows,
       sum(l.minutes)    AS minutes
FROM mes_core_new.fact_loss_time l
GROUP BY l.date, l.scope, l.is_valid, l.productivity, l.line_id, l.line_code, l.workstation_code, l.equipment_code;
CREATE INDEX ON mes_core_new.facts_daily_loss (date);

-- 5. Nhap / xuat: kind (GR nhap / RT nhap RETURN tu lich su, B04k / GI xuat) la cot khoa — cong nhap voi xuat khong
-- ra so nao co nghia; tong nhap cua phieu = GR + RT. Dong nhap thieu ngay +
-- so luong la lan nhap that (B03e2b) -> nhom ngay NULL giu nguyen; qty_null_rows dem dong khong co so luong (sum bo
-- qua NULL, khong co cot nay thi "qty" trong nhu du ma thieu).
CREATE TABLE mes_core_new.facts_daily_move AS
SELECT :'factory'::text  AS factory,
       m.date,
       m.kind,
       m.move_type,
       m.plan_no,
       m.material_code,
       count(*)          AS rows,
       sum(m.qty)        AS qty,
       count(*) FILTER (WHERE m.qty IS NULL) AS qty_null_rows
FROM mes_core_new.fact_stock_move m
GROUP BY m.date, m.kind, m.move_type, m.plan_no, m.material_code;
CREATE INDEX ON mes_core_new.facts_daily_move (date);

-- 6. OEE LINE x NGAY — CHI tu / mau cong duoc, cong thuc o app/adapters/oee_service.py:
--      OA = (work_minutes - line_loss_minutes) / work_minutes
--      OQ = (out_qty - defect_qty_manual) / out_qty
--      OP = ideal_minutes / (work_minutes - line_loss_minutes)  (B08b, luat chu SP H11=a: tact CUA LENH SX)
--    Bang chi luu tu so OP, KHONG luu op_pct (ty le khong cong duoc qua ngay / line). Chia va "de trong khi no_tact_qty
--    > 0" la viec duong doc (B09d4).
--  * ideal_minutes = sum(qty x tact_sec) / 60 cua luot quet co lenh noi duoc VA tact_sec > 0 (giay / sp, nhu oee_service:
--    q * t / 60, _num coi tact 0 / am / NULL la khong co tact; NaN / Infinity cung khong phai tact). Nhan truoc, chia 60
--    mot lan cuoi: numeric nhan chinh xac, chia tung luot roi cong se lech so le so voi --check (cong theo lenh roi
--    moi nhan).
--  * no_tact_qty = san luong cua luot quet KHONG co tact: lenh tact NULL / <= 0, luot khong co po_id, PO khong vao kho
--    (DELETED, truoc moc go-live) hoac PO cua nha may khac. > 0 thi OP cua line x ngay do thieu mot phan -> duong doc
--    phai de trong / canh bao, khong duoc coi tu so thieu la OP thap. out_qty = phan co tact + no_tact_qty.
--  * work_minutes = tong fact_line_work_minutes.minutes (lich PROCESS CUOI, so da sua B03v3 — luat chu san pham 21/09:
--    KHONG cong lich moi process). Line x ngay KHONG co lich -> NULL (khong phai 0): 0 phut lich se thanh OA chia 0
--    hoac "line nghi" trong khi line co san luong that; NULL buoc cau hoi noi "khong co lich".
--  * line_loss_minutes = dung CA LINE (scope 'production'), is_valid, productivity = 'Y'. KHONG cong dung may.
--  * out_qty = san luong quet theo NGAY QUET (fact_production_scan.date = i_scan_date) — tu so OQ cung dung ngay
--    quet nhu oee_service sau B08d (production-result/details/search, actualDate), chu san pham chot 27/09 "OEE theo
--    ngay quet"; ca hai cung chi tinh luot reflect = 'Y' (B08e2, xem duoi).
--  * defect_qty_manual = loi level 'product' input_type 'MANUAL' (luat B04c) cua line tram ghi loi.
--  Cho con lech voi oee_service (so live) — ghi ra de doi chieu kho / API khong tuong la loi:
--    - dung line: kho chi dung productivity = 'Y' + is_valid; oee_service cong MOI dong production/search-v2.
--    - mau so OA: kho = lich process cuoi; oee_service = max lich cac process cua line x ngay x ca.
--    - line cua luot quet: kho = tram -> cong doan -> line; oee_service = lineCode tren dong quet.
--    - loc luot quet: kho loc final_yn = 'Y', i_state <> 'DELETED', i_cancel_time NULL va kho loc i_reflect='Y'
--      nhu API (chu SP 30/09, B08e2; build_core.SCAN_FILTER); oee_service gui reflect=Y, state=RUNNING. Truoc B08e2
--      kho con giu luot reflect = 'N' ma API khong tra: do tren raw DJVN 06/2026 299 luot / 5.980 sp, TMS 9 luot /
--      9 sp (06/2023). Con lech: kho giu HIDDEN (chi bo DELETED), API chi RUNNING.
--    - ngay loi: kho = defect_date, NULL thi ngay cua defect_time; oee_service = defectDate (khong du phong).
--    - so luong loi: kho tinh lai tu bang con (serial / model / none = 1); oee_service = defectQty cua API
--      (khong phai so thi 1). Line loi hai ben cung la line cua tram ghi loi.
--    - moc go-live (DJVN): kho bo dong truoc moc o moi fact (build_core.fact_filter); oee_service khong co moc.
--    - tact (B08b): kho = i_tact_time cua lenh trong ban backup; oee_service = tactTime cua productionOrder/search
--      (lenh ke hoach trong ky), lenh ngoai ky thi tactTime tren chinh dong quet. MES sua tact cua lenh sau khi quet thi
--      hai ben lech; luot khong noi duoc lenh: kho dem vao no_tact_qty, oee_service van co the co tact cua dong quet.
--  * co cua lich (NULL khi khong co lich): fixed_shifts = so ca co doan da sua (B03v3), overlap = co ca chong gio,
--    night_scan_no_calendar = co quet ca dem ma process cuoi khong co lich dem (luat d, 26/09) -> OEE phai kem canh bao.
-- Moi nguon mot nhanh UNION ALL roi GROUP BY (line_id, date): nguon khong JOIN nhau nen khong nhan dong; line x ngay chi
-- co o mot nguon van ra dong. sum() cua nhom toan NULL = NULL -> work_minutes NULL dung khi khong co dong lich nao.
-- JOIN duy nhat (B08b): luot quet -> lenh de lay tact, theo po_id + nha may cua PO tren luot (dung dieu kien core_20 dung
-- de dien po_no). po_id la khoa fact_production_order (build_core kiem trung po_id) -> LEFT JOIN khong nhan dong.
CREATE TABLE mes_core_new.facts_daily_line_oee AS
WITH u AS (
    SELECT w.line_id, w.line_code, w.date, w.minutes AS work_min, NULL::numeric AS loss_min, NULL::numeric AS out_q,
           NULL::numeric AS def_q, (w.fixed_segments > 0)::int AS fixed_shift, w.overlap, w.night_scan_no_calendar,
           NULL::numeric AS ideal_sec, NULL::numeric AS no_tact_q
    FROM mes_core_new.fact_line_work_minutes w
    UNION ALL
    SELECT l.line_id, l.line_code, l.date, NULL, l.minutes, NULL, NULL, NULL, NULL, NULL, NULL, NULL
    FROM mes_core_new.fact_loss_time l
    WHERE l.scope = 'production' AND l.is_valid AND l.productivity = 'Y'
    UNION ALL
    SELECT s.line_id, s.line_code, s.date, NULL, NULL, s.qty, NULL, NULL, NULL, NULL,
           -- tact_sec la double (so MES): doi numeric truoc khi nhan de tong chinh xac, khong phu thuoc thu tu cong.
           -- Postgres xep NaN lon hon moi so (NaN > 0 dung) va Infinity doi duoc sang numeric -> chan ca hai, neu khong
           -- ideal_minutes thanh NaN / Infinity am tham (raw 05/10: 0 lenh NaN / Infinity ca hai nha may)
           CASE WHEN o.tact_sec > 0 AND o.tact_sec < 'Infinity' THEN s.qty * o.tact_sec::numeric END,
           -- tact NULL (ke ca khong noi duoc lenh) -> dieu kien NULL -> ELSE: dem vao no_tact
           CASE WHEN o.tact_sec > 0 AND o.tact_sec < 'Infinity' THEN NULL ELSE s.qty END
    FROM mes_core_new.fact_production_scan s
    LEFT JOIN mes_core_new.fact_production_order o
           ON o.po_id = s.po_id AND o.factory = s.po_factory_code
    UNION ALL
    SELECT d.line_id, d.line_code, d.date, NULL, NULL, NULL, d.qty, NULL, NULL, NULL, NULL, NULL
    FROM mes_core_new.fact_defect d
    WHERE d.level = 'product' AND d.input_type = 'MANUAL'
)
SELECT :'factory'::text               AS factory,
       u.line_id,
       min(u.line_code)               AS line_code,
       u.date,
       sum(u.work_min)                AS work_minutes,
       coalesce(sum(u.loss_min), 0)   AS line_loss_minutes,
       coalesce(sum(u.out_q), 0)      AS out_qty,
       coalesce(sum(u.def_q), 0)      AS defect_qty_manual,
       sum(u.fixed_shift)             AS fixed_shifts,
       bool_or(u.overlap)             AS overlap,
       bool_or(u.night_scan_no_calendar) AS night_scan_no_calendar,
       coalesce(sum(u.ideal_sec), 0) / 60 AS ideal_minutes,
       coalesce(sum(u.no_tact_q), 0)  AS no_tact_qty
FROM u
GROUP BY u.line_id, u.date;
CREATE INDEX ON mes_core_new.facts_daily_line_oee (line_id, date);
CREATE INDEX ON mes_core_new.facts_daily_line_oee (date);
