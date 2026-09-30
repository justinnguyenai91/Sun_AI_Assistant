-- B09a (chu SP 30/09): ky dong so. Mot dong = mot ky da dong cua mot loai (INVENTORY, PRODUCTION, PURCHASE,
-- MATERIAL). "Ky kho da dong" = closing_type = 'INVENTORY'.
--
-- Luat:
--  * Ky da dong = dong status = 'DONE', i_state <> 'DELETED' cua t_period_closing; DJVN bo thang truoc moc go-live
--    (2026-05 la ky chay thu). Dieu kien do build_core.period_filter truyen vao (-v period_filter).
--  * Loai ky lay tu danh muc t_md_period_closing.i_type, noi theo (id, nha may) nhu khoa ngoai MES. KHONG loc theo
--    id: moi nha may co bo id rieng (INVENTORY cua TMS la id 1, cua DJVN la id 5).
--  * LEFT JOIN: ky khong noi duoc danh muc van o lai voi closing_type NULL -> --check SAI (khong mat am tham).
--  * Ranh gioi ky = start_time .. process_time (gio dong so). Hai cot la gio UTC (doi +7 gio thi roi vao gio hanh
--    chinh VN) -> giu ca cot UTC lan cot gio VN.
CREATE TABLE mes_core_new.dim_period AS
SELECT :'factory'::text                        AS factory,
       m.i_type                                AS closing_type,
       p.month,
       p.start_time                            AS start_utc,
       p.process_time                          AS end_utc,
       p.start_time + interval '7 hours'       AS start_vn,
       p.process_time + interval '7 hours'     AS end_vn,
       p.number_of_run,
       p.period_closing_id                     AS src_id
FROM public.t_period_closing p
LEFT JOIN public.t_md_period_closing m
       ON m.i_period_closing_item_id = p.i_period_closing_item_id
      AND m.i_factory_code = p.i_period_closing_item_factory_code
WHERE :period_filter;
CREATE INDEX ON mes_core_new.dim_period (closing_type, month);
