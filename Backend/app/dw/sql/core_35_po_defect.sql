-- B31b: so loi cua lenh san xuat (fact_production_order.defect_qty) tinh tu fact_defect, KHONG lay
-- t_md_production_order.i_defect_qty. Luat (chu san pham duyet 26/09, docs/kho-du-lieu-MES.md muc 7):
--   defect_qty = sum(qty) cua loi level='product' AND input_type='MANUAL' (fact_defect da bo DELETED)
--                theo po_id; lenh khong co loi nao = 0 (khong de NULL).
-- Vi sao khong dung i_defect_qty: so kho phai tinh tu dong loi (so lieu tu du lieu, khong tin cot tong hop),
-- va defectQty API /productionOrder tra = tong loi MANUAL nay (TMS 08: 382; dem dong ra 361 la SAI).
-- So goc van giu o cot mes_defect_qty (core_20) de doi chieu; --check in so PO hai so khac nhau.
--  * Chi MANUAL: AUTO la dong may ghi, API MES khong tinh (giong B04c cua fact_defect).
--  * Chi level='product': qty cua 'part' la so vat tu (met/kg), cong vao so san pham loi la vo nghia.
--  * sum(qty) chu khong count(*): dong model mang so luong (MANUAL model defect_qty 20 la 20 san pham loi).
--  * Noi po_id kem kiem nha may cua khoa ngoai nhu core_30 (i_prod_order_plan_factory_code): cung so id
--    o nha may kia la lenh khac. fact_defect khong giu cot nay -> loc qua raw bang IN (hash semi join,
--    khong phai EXISTS tuong quan tren raw khong index — xem core_30).
-- --check (build_core._check_po_defect) tinh lai DOC LAP tu raw, khong doc file nay.
-- Hai cau UPDATE thay vi mot cau UPDATE ... LEFT JOIN: 0 cho moi lenh truoc, roi dien lenh co loi —
-- cot tao ra la NULL (core_20), neu cau dau khong chay thi --check thay NULL chu khong thay 0 gia.
UPDATE mes_core_new.fact_production_order SET defect_qty = 0;
UPDATE mes_core_new.fact_production_order o
   SET defect_qty = coalesce(s.q, 0)
  FROM (SELECT f.po_id, sum(f.qty) AS q
          FROM mes_core_new.fact_defect f
         WHERE f.level = 'product' AND f.input_type = 'MANUAL' AND f.po_id IS NOT NULL
           AND f.src_id IN (SELECT d.process_defect_id FROM public.t_process_defect d
                             WHERE d.i_prod_order_plan_factory_code = :'factory')
         GROUP BY f.po_id) s
 WHERE s.po_id = o.po_id;
