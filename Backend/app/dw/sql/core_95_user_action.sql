-- B03f2a: NHAT KY THAO TAC (fact_user_action). Nguon: t_user_action_log — nhat ky cua chinh he thong MES,
-- khong co cot nha may (moi dong cua ban backup la cua nha may do) va khong co i_state -> :ua_filter chi
-- con moc go-live DJVN (build_core.fact_filter).
-- Mot dong = mot request cua nguoi dung, khoa la i_user_action_log_id (uuid).
-- Chu san pham 21/09: KHONG lay URL, MAC; chi giu email nguoi dung (user_id). Cung khong lay cot tham so
-- request, thong tin them va dia chi may (co the chua du lieu nguoi dung nhap / dinh danh may) — ten ba cot
-- do nam trong FORBIDDEN_COLUMNS nen khong viet ra o day (test quet ca chu thich). Bo luon request id,
-- popup/table id (khong phuc vu cau hoi nao).
-- start_time GIU NGUYEN nhu MES ghi (UTC). date = i_action_date — ngay GIO VIET NAM do MES tu ghi, KHONG
-- phai start_time::date: request 17..23 gio UTC thuoc ngay hom sau o VN (raw 20/09: TMS 1.324.908 / DJVN
-- 236.507 dong lech neu lay start_time::date). --check chi dem dong date != (start_time + 7 gio)::date.
-- ms = i_time_request (so MES do), KHONG tinh lai tu end - start: lech > 5 ms o TMS ~7.052 / DJVN ~2.250
-- dong -> --check chi ghi log.
CREATE TABLE mes_core_new.fact_user_action AS
SELECT :'factory'::text                AS factory,
       u.i_user_action_log_id          AS src_id,
       u.i_start_time_request          AS start_time,
       u.i_action_date::date           AS date,
       u.i_user_id                     AS user_id,
       u.i_page_id                     AS page_id,
       u.i_group_page_id               AS group_page_id,
       u.i_widget_id                   AS widget_id,
       u.i_method                      AS method,
       u.i_action_type                 AS action_type,
       u.i_time_request                AS ms
FROM public.t_user_action_log u
WHERE :ua_filter;
CREATE INDEX ON mes_core_new.fact_user_action (date);
CREATE INDEX ON mes_core_new.fact_user_action (user_id);
