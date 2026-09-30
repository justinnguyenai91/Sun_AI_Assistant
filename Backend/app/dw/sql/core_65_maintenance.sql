-- B03f2b-1: BAO TRI DINH KY (fact_maintenance). Nguon: t_pm_result — moi dong la MOT phieu PM (bao tri theo
-- lich), khoa la pm_result_id. Loc :pm_filter = bo DELETED (giu HIDDEN) + moc go-live DJVN theo `date` cua
-- chinh dong (build_core.fact_filter); date NULL di qua.
--
-- MAY CUA PHIEU: pm_result.maintenance_equipment_id la id cua BANG NOI t_maintenance_equipment (may x lich bao
-- tri), KHONG phai id may. Duong dung: (maintenance_equipment_id, equipment_factory_code)
--   -> t_maintenance_equipment (maintenance_equipment_id, i_factory_code)
--   -> (equipment_id, equipment_factory_code) -> t_md_equipment_id (i_equipment_id_id, i_factory_code).
-- Raw 20/09: TMS 535/535, DJVN 503/504 phieu ra may theo duong nay (DJVN pm_result_id 390 tro bang noi cua FAC01
-- -> mo coi, equipment NULL, --check dem). Noi thang maintenance_equipment_id = i_equipment_id_id ra TMS 42 /
-- DJVN 58 dong va CA 100 dong deu la SAI MAY (chi trung so id) — --check tinh lai doc lap de bat loi nay.
-- Bang noi co dong DELETED ma van co phieu tro vao (TMS 242 phieu): la bang noi, KHONG loc trang thai; lich va
-- danh muc may/line cung giu moi trang thai (nhu dim). Moi buoc LEFT JOIN: phieu mo coi van o lai.
--
-- NGAY: actual_pm_date / pm_plan_date la chuoi 'YYYY-MM-DD'. date = ngay lam thuc te (rong -> NULL; raw TMS 73 /
-- DJVN 204 dong rong — phieu chua lam). Chuoi rac o actual thi ::date lam ca lan dung ROLLBACK (DATE_HINT chi
-- dong hong). plan_date chi ep kieu khi dung dang VA la ngay co that (pg_input_is_valid: '2026-02-30' dung dang
-- ma khong ton tai): TMS co 2 dong 'Invalid Date' (id 520, 525) — ::date thang se ROLLBACK ca kho vi mot o nhap
-- loi cua ngay KE HOACH, nen o day ra NULL va --check dem.
-- Raw co actual toi 2028 (TMS 162 / DJVN 112 dong sau ngay backup): la ngay du kien, CHUA lam -> is_future =
-- date > ngay anh chup (:'as_of', ngay trong ten DB raw, khong phai hom nay). date NULL -> is_future NULL.
-- done = i_pm_result IS TRUE (raw chi co true / NULL). app_status giu MA duyet MES (D018001..004 = SAVED /
-- IN-APPROVAL / APPROVED / REJECTED). "Da bao tri" dung cot nao (done / APPROVED / date <= hom nay) CHUA chot —
-- cau hoi mo cho B10, kho giu du ca ba.
-- pm_type (D037xxx), pm_cycle (D038xxx) giu MA cua lich, chua co ten. pm_content la chu nguoi lap lich tu go ->
-- clean_text() (che lien lac, cat 200 ky tu).
-- KHONG lay: tep dinh kem (attached_file_pks, attached_file_pks_after, attached_document_pks), luong duyet noi
-- bo, phong ban (department_id), nguoi nhan thong bao cua lich (notice_pic), i_usr_log_* (danh tinh nguoi ghi).
-- TMS co 25 nhom phieu giong het nhau (du 50 dong): giu so raw, --check chi dem.
-- B40c (N8): line_id = id chuyen cua MAY (eql, noi theo (id, nha may)) — dau nguon canh may_bao_tri (core_98_kg_n6);
-- NULL khi may khong gan chuyen / khong ra may. Cot o CUOI bang (them cot giua lam lech view / bang cu).
CREATE TABLE mes_core_new.fact_maintenance AS
SELECT :'factory'::text                AS factory,
       p.pm_result_id                  AS src_id,
       p.pm_no,
       nullif(trim(p.actual_pm_date), '')::date AS date,
       CASE WHEN p.pm_plan_date ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' AND pg_input_is_valid(p.pm_plan_date, 'date')
            THEN p.pm_plan_date::date END AS plan_date,
       (nullif(trim(p.actual_pm_date), '')::date > :'as_of'::date) AS is_future,
       (p.i_pm_result IS TRUE)         AS done,
       p.app_status,
       p.maintenance_equipment_id,
       me.equipment_id,
       eq.i_code                       AS equipment_code,
       eq.i_name                       AS equipment_name,
       eql.i_code                      AS line_code,
       me.pm_schedule_id,
       sc.plan_id                      AS plan_code,
       sc.pm_type,
       sc.pm_cycle,
       mes_core_new.clean_text(sc.pm_content) AS pm_content,
       p.i_maintenance_request_id      AS request_id,
       p.i_state                       AS state,
       eql.line_id                     AS line_id
FROM public.t_pm_result p
LEFT JOIN public.t_maintenance_equipment me
       ON me.maintenance_equipment_id = p.maintenance_equipment_id AND me.i_factory_code = p.equipment_factory_code
LEFT JOIN public.t_md_equipment_id eq
       ON eq.i_equipment_id_id = me.equipment_id AND eq.i_factory_code = me.equipment_factory_code
LEFT JOIN public.t_md_line eql
       ON eql.line_id = eq.i_equipment_line_id AND eql.i_factory_code = eq.line_i_factory_code
LEFT JOIN public.t_pm_schedule sc
       ON sc.pm_schedule_id = me.pm_schedule_id AND sc.i_factory_code = me.pm_schedule_factory_code
WHERE :pm_filter;
CREATE INDEX ON mes_core_new.fact_maintenance (date);
CREATE INDEX ON mes_core_new.fact_maintenance (equipment_id);
CREATE INDEX ON mes_core_new.fact_maintenance (src_id);
