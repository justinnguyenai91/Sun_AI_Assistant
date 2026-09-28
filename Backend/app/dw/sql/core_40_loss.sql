-- B03d: bang su kien MAT THOI GIAN / DUNG MAY (fact_loss_time). Mot dong = mot lan dung, khoa la
-- loss_time_id. MES chia lan dung lam hai loai qua hai bang con, nen bang nay co cot `scope`:
--  * 'machine'    (t_machine_loss)    — MOT MAY dung: may nao, vi sao. May dung KHONG co nghia la
--    line dung: line van co the chay tiep bang may khac hoac lam tay;
--  * 'production' (t_production_loss) — CA LINE dung han: nguyen nhan rong (thieu vat tu, mat dien,
--    doi lenh...), khong chi may moc, va ap dung ca cho line toan thao tac tay khong co may nao;
--  * 'none'       — khong co dong nao o ca hai bang con (raw 20/09: TMS 2 dong, DJVN 0).
-- Vi hai loai do hai thu khac nhau, `scope` la cot BAT BUOC va TUYET DOI khong duoc cong hai loai
-- thanh mot con so "tong thoi gian dung": 30 phut dung mot may khong bang 30 phut dung ca line.
-- (Chu san pham, 20/09.) --check cung in so phut RIENG theo tung scope.
-- Do tren raw 20/09: hai bang con LOAI TRU nhau (0 dong co mat o ca hai) va hien la 1-1 voi
-- t_loss_time, nen CASE tren chon duoc mot scope duy nhat.
--
-- `minutes` = loss_time / 60 vi loss_time la GIAY: do 98,7% dong khop hieu (loss_end_time -
-- loss_start_time) theo giay, con doc theo phut thi chi khop dung 941 dong loss_time = 0.
-- TUYET DOI khong tinh lai bang (end - start): so chinh thuc phai la so MES tu bao, neu tu tinh thi
-- 1,3% dong se ra khac bao cao cua nha may (rieng DJVN 15/50 dong lech dung 1.500/1.800 giay vi MES
-- tru phan nam ngoai ca). Cac bat thuong (31 dong am, 941 dong bang 0, 113 dong dai hon mot ngay)
-- giu nguyen, khong kep ve 0, chi dem trong --check: do la du lieu that cua MES.
--
-- date = loss_date (ngay san xuat MES ghi), KHONG lay ngay cua loss_start_time: 959 dong TMS la ca
-- dem, moc bat dau da sang ngay hom sau ma san luong van tinh cho ngay truoc.
--
-- Line/process/tram: dim_equipment chua co line_code nen phai tu noi danh muc o day.
--  * dong 'machine'    -> line/process/tram CUA MAY (t_md_equipment_id.i_equipment_*_id);
--  * dong 'production' -> tram ghi nhan -> process -> line.
-- KHONG lay html_content (oid, la con tro large object, pg_restore khong keo theo noi dung),
-- attached_file_pks, loss_pic_id, cm_pic_id (danh tinh nguoi khai bao / nguoi xu ly).
CREATE TABLE mes_core_new.fact_loss_time AS
SELECT :'factory'::text                AS factory,
       't_loss_time'::text             AS source_table,
       l.loss_time_id                  AS src_id,
       CASE WHEN ml.loss_time_id IS NOT NULL THEN 'machine'
            WHEN pl.loss_time_id IS NOT NULL THEN 'production'
            ELSE 'none' END            AS scope,
       l.loss_date::date               AS date,
       -- Ma ca khong co trong danh muc cua CHINH nha may do (TMS 3 dong: D001007, D001008) la do
       -- nguoi dung dinh nghia sai, khong phai ca that -> gom ve ca 1 giong het truong hop khong ghi
       -- ca (chu san pham 20/09), va danh dau shift_defaulted de ai can do chinh xac con loai ra.
       -- Ca mac dinh chi lay tu dong RUNNING (chat hon phep noi, von giu ca HIDDEN): ca 1 la ca
       -- dang dung, mot ma ca da an/xoa ma nho nhat thi se thanh "ca 1" sai.
       coalesce(sh.i_code, (SELECT min(i_code) FROM public.t_md_shift_info
                             WHERE i_state = 'RUNNING' AND i_factory_code = :'factory')) AS shift,
       (sh.i_code IS NULL)             AS shift_defaulted,
       l.loss_start_time               AS start_time,
       l.loss_end_time                 AS end_time,
       l.loss_time::numeric / 60       AS minutes,
       -- Thoi luong am hoac dai hon 24 gio la LOI HE THONG cua MES, khong phai lan dung that: dong
       -- van o lai (mai mot MES sua du lieu thi dung lai duoc ngay) nhung moi bao cao phai loc
       -- is_valid. Bo 144 dong nay doi TMS tu 55.664 gio xuong 13.425 gio — khong loc thi con so
       -- dung may sai gap bon lan. minutes = 0 VAN hop le (941 dong: lan dung khai bao roi huy).
       (l.loss_time >= 0 AND l.loss_time <= 86400) AS is_valid,
       CASE WHEN l.loss_time < 0 THEN 'minutes_am'::text
            WHEN l.loss_time > 86400 THEN 'qua_24_gio'::text END AS invalid_reason,
       l.input_type,
       ml.i_equipment_id               AS equipment_id,
       eq.i_code                       AS equipment_code,
       eq.i_name                       AS equipment_name,
       coalesce(eql.line_id, pwl.line_id)   AS line_id,
       coalesce(eql.i_code, pwl.i_code)     AS line_code,
       coalesce(eqp.i_code, pwp.i_code)     AS process_code,
       coalesce(eqw.i_code, pws.i_code)     AS workstation_code,
       pl.i_prod_order_id              AS po_id,
       -- B39 vong 2: ma nha may cua PO tren lan dung chuyen (khoa ngoai MES) — canh line_dung noi PO theo (id, nha may)
       pl.prod_order_factory_code      AS po_factory_code,
       o.po_no,
       o.model_code,
       ml.material_id,
       mm.i_code                       AS material_code,
       l.loss_cause_id                 AS cause_id,
       c.loss_cause                    AS cause_name,
       lms.loss_item,
       c.classification,
       c.loss_cls,
       -- loss_type la cua CHINH lan dung (t_loss_time), khong phai cua nguyen nhan: 2/3 so dong
       -- khong co nguyen nhan nao ma van co loai
       l.loss_type,
       -- productivity: 'Y' = lan dung nay tinh vao OEE, 'N' = bo qua. Raw 20/09 toan bo la 'Y';
       -- giu nguyen cot de tang tinh OEE sau nay tu loc, kho khong doan thay.
       c.productivity,
       mes_core_new.clean_text(l.reason) AS reason_text,
       l.i_state                       AS state
FROM public.t_loss_time l
-- Hai bang con gom bang GROUP BY truoc khi noi: raw bi pg_restore -t bo het khoa chinh nen mot
-- loss_time_id co the lap, LEFT JOIN tho se nhan doi dong su kien ma --check van thay "khop raw".
-- Do that 20/09: 1-1, min() chi la de phong.
LEFT JOIN (SELECT loss_time_id, i_factory_code, min(i_equipment_id) AS i_equipment_id,
                  min(equipment_factory_code) AS equipment_factory_code, min(material_id) AS material_id,
                  min(material_factory_code) AS material_factory_code
             FROM public.t_machine_loss GROUP BY loss_time_id, i_factory_code) ml
       ON ml.loss_time_id = l.loss_time_id AND ml.i_factory_code = l.i_factory_code
LEFT JOIN (SELECT loss_time_id, i_factory_code, min(i_prod_order_id) AS i_prod_order_id,
                  min(prod_order_factory_code) AS prod_order_factory_code, min(workstation_id) AS workstation_id,
                  min(workstation_factory_code) AS workstation_factory_code
             FROM public.t_production_loss GROUP BY loss_time_id, i_factory_code) pl
       ON pl.loss_time_id = l.loss_time_id AND pl.i_factory_code = l.i_factory_code
LEFT JOIN public.t_md_equipment_id eq
       ON eq.i_equipment_id_id = ml.i_equipment_id AND eq.i_factory_code = ml.equipment_factory_code
LEFT JOIN public.t_md_line eql
       ON eql.line_id = eq.i_equipment_line_id AND eql.i_factory_code = eq.line_i_factory_code
LEFT JOIN public.t_md_process eqp
       ON eqp.process_id = eq.i_equipment_process_id AND eqp.i_factory_code = eq.process_i_factory_code
LEFT JOIN public.t_md_work_station eqw
       ON eqw.workstation_id = eq.i_equipment_workstation_id AND eqw.i_factory_code = eq.workstation_i_factory_code
LEFT JOIN public.t_md_work_station pws
       ON pws.workstation_id = pl.workstation_id AND pws.i_factory_code = pl.workstation_factory_code
LEFT JOIN public.t_md_process pwp
       ON pwp.process_id = pws.process_id AND pwp.i_factory_code = pws.pr_i_factory_code
LEFT JOIN public.t_md_line pwl
       ON pwl.line_id = pwp.line_id AND pwl.i_factory_code = pwp.line_i_factory_code
LEFT JOIN public.t_md_material_master mm
       ON mm.i_material_master_id = ml.material_id AND mm.i_factory_code = ml.material_factory_code
-- t_loss_cause KHONG co cot ma rieng (chi loss_cause_id + ten) -> cause_name la ten, khong phai ma
LEFT JOIN public.t_loss_cause c
       ON c.loss_cause_id = l.loss_cause_id AND c.i_factory_code = l.loss_cause_factory_code
LEFT JOIN public.t_md_loss_master lms
       ON lms.loss_master_id = c.loss_master_id AND lms.i_factory_code = c.loss_master_factory_code
-- DISTINCT truoc khi noi: t_md_shift_info co nhieu dong cung mot ma ca (TMS ma D001001 co 10 dong,
-- moi kieu lich lam viec mot dong) -> noi thang se nhan mot lan dung thanh 10 dong.
-- Bo dong DELETED (B03r), giong core_20: ma ca chi con o dong da xoa -> gom ve ca 1, shift_defaulted.
LEFT JOIN (SELECT DISTINCT i_code, i_factory_code FROM public.t_md_shift_info WHERE i_state <> 'DELETED') sh
       ON sh.i_code = l.shift AND sh.i_factory_code = l.i_factory_code
LEFT JOIN mes_core_new.fact_production_order o
       ON o.po_id = pl.i_prod_order_id AND pl.prod_order_factory_code = :'factory'
WHERE :loss_filter;
CREATE INDEX ON mes_core_new.fact_loss_time (date);
CREATE INDEX ON mes_core_new.fact_loss_time (line_code, date);
CREATE INDEX ON mes_core_new.fact_loss_time (equipment_code, date);
CREATE INDEX ON mes_core_new.fact_loss_time (po_id);
CREATE INDEX ON mes_core_new.fact_loss_time (src_id);
CREATE INDEX ON mes_core_new.fact_loss_time (is_valid);
