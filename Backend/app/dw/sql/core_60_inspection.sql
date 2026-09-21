-- B03f1: KIEM TRA HANG TRUOC KHI NHAP KHO (fact_inspection). Nguon: t_inspection_gr_result.
-- Kiem nguyen vat lieu, ban thanh pham va thanh pham truoc khi vao kho (chu san pham 20/09) — KHONG
-- lien quan bao tri hay linh kien thay the. Vat tu co QC Y/N = Y thi phai dat moi duoc nhap; N thi
-- khong bat buoc nhung nguoi dung van co the ghi ket qua.
-- Mot dong = mot lan kiem, khoa la inspection_id.
-- Chua co vat tu / nha cung cap / phieu nhap: bang nay khong co khoa ngoai toi chung (cho B03n).
-- qc_result giu MA MES (D024001/D024002/D024003), chua co ten (cho B03h) — khong tu dat ten doan.
-- date = ngay cua inspection_time. Raw 20/09 TMS co 1 dong khong co moc kiem (va khong co so
-- luong) -> date NULL, chi dem trong --check, khong lay tam ngay ghi log.
-- ng_qty > qty la vo ly nhung la so MES ghi -> giu, --check chi ghi log.
-- remark la chu nguoi kiem tu go -> clean_text() (che lien lac, cat 200 ky tu) nhu reason_text.
-- KHONG lay user_id, user_factory_code (danh tinh nguoi kiem) va i_usr_log_*.
CREATE TABLE mes_core_new.fact_inspection AS
SELECT :'factory'::text                AS factory,
       i.inspection_id                 AS src_id,
       i.inspection_time,
       i.inspection_time::date         AS date,
       i.qty::numeric                  AS qty,
       i.sample_qty::numeric           AS sample_qty,
       i.ng_qty::numeric               AS ng_qty,
       i.qc_result,
       mes_core_new.clean_text(i.remark) AS remark,
       i.i_state                       AS state
FROM public.t_inspection_gr_result i
WHERE :insp_filter;
CREATE INDEX ON mes_core_new.fact_inspection (date);
CREATE INDEX ON mes_core_new.fact_inspection (src_id);
