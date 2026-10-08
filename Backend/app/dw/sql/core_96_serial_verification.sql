-- B10b-0c (chu SP H17=a 08/10, luat H16): XAC NHAN LAP RAP THEO NHAN SERIAL (fact_serial_verification). Nguon:
-- t_serial_label_verification — moi dong la MOT lan xac nhan, khoa (serial_label_verification_id, i_factory_code).
-- Hai bang con cung khoa, 1-0..1 (PK trung khoa cha trong dump 07/10, kieu ke thua bang cua MES):
--   t_serial_label_construction (construction_type) — dong xac nhan nay la mot "cau truc" (cha) co con lap vao;
--   t_serial_label_verification_scan (serial_label_no, scan_time) — luot scan nhan cua lan xac nhan.
-- Con tro ve cha: serial_label_construction_id (+ _factory_code) -> t_serial_label_construction -> parent_id.
-- Luat H16: biet CHINH XAC con nao lap vao, nhung KHONG phai vat tu nao cung scan -> dong khong scan / khong
-- construction la that, LEFT JOIN giu ca. Chi TMS co dong; DJVN co bang nhung 0 dong (bang core rong, khong loi).
--
-- Loc :sv_filter = bo 'DELETED' va 'DELETE' (giu HIDDEN, gia tri la, NULL) + moc go-live DJVN theo `date` cua chinh
-- dong (build_core.fact_filter). Noi bang con theo (id, nha may) — raw chi giu dong cua mot nha may nhung noi du khoa
-- de bang con tro nha may khac khong khop nham.
--
-- GIO: date = ngay VN cua i_dte_log_i (+7 gio, coi i_dte_log_i la UTC theo ke hoach B10b-0c — CHUA DO tren bang nay;
-- B36 do t_production_scan thay i_dte_log_* la gio dia phuong, xem docs). logged_at giu nguyen i_dte_log_i.
-- scan_time giu NGUYEN nhu MES, chua ro mui gio — khong cong tru gi.
-- So luong raw double -> numeric (cong khong sai so float).
--
-- KHONG lay: i_usr_log_i / i_usr_log_u (danh tinh nguoi ghi), i_version, i_dte_log_u, cac cot *_factory_code (chi
-- --check dem dong lech nha may).
CREATE TABLE mes_core_new.fact_serial_verification AS
SELECT :'factory'::text                         AS factory,
       v.serial_label_verification_id           AS src_id,
       v.i_state                                AS state,
       v.serial_label_verification_type         AS verification_type,
       c.construction_type,
       v.serial_label_construction_id           AS parent_id,
       v.serial_label_id,
       v.i_material_master_id                   AS material_id,
       v.workstation_id,
       v.e_pass_verification_id,
       v.plan_qty::numeric                      AS plan_qty,
       v.actual_qty::numeric                    AS actual_qty,
       v.i_dte_log_i                            AS logged_at,
       (v.i_dte_log_i + interval '7 hours')::date AS date,
       s.serial_label_no                        AS scanned_no,
       s.scan_time
FROM public.t_serial_label_verification v
LEFT JOIN public.t_serial_label_construction c
       ON c.serial_label_verification_id = v.serial_label_verification_id AND c.i_factory_code = v.i_factory_code
LEFT JOIN public.t_serial_label_verification_scan s
       ON s.serial_label_verification_id = v.serial_label_verification_id AND s.i_factory_code = v.i_factory_code
WHERE :sv_filter;
CREATE INDEX ON mes_core_new.fact_serial_verification (serial_label_id);
CREATE INDEX ON mes_core_new.fact_serial_verification (parent_id);
CREATE INDEX ON mes_core_new.fact_serial_verification (scanned_no);
CREATE INDEX ON mes_core_new.fact_serial_verification (date);
