-- B03d: ham dung chung cho cac bang su kien co chu CONG NHAN TU GO (ly do loi, ly do dung may).
-- Vi sao can: danh sach cot cam chi chan duoc nhung cot MES dat san de ghi lien lac. Mot cau nguoi
-- van hanh go tay nhu "goi anh Nam 0912345678" thi khong hang rao cot nao bat duoc, ma chu nay se di
-- thang vao LLM va man hinh nguoi dung (B04). Do that tren raw 20/09: 0 email, 0 so may -> day la
-- bao hiem, khong phai vet chay chinh, nen giu that don gian.
-- Cat 200 ky tu: chu dai hon the la ke lai ca su co, khong tra loi them duoc cau hoi nao ma an het
-- ngu canh cua LLM. Che TRUOC roi moi cat: cat truoc se xe doi mot day so va nua con lai van lot ra.
-- IMMUTABLE + STRICT: Postgres duoc phep goi trong CREATE TABLE AS / CREATE INDEX, va NULL van ra NULL
-- (khong bien chu trong thanh chuoi rong, de --check con phan biet duoc "khong ghi" voi "ghi rong").
-- File mang so 05 de chay ngay sau core_00 (tao schema) va TRUOC moi file dung bang.
CREATE FUNCTION mes_core_new.clean_text(t text) RETURNS text
LANGUAGE sql IMMUTABLE STRICT AS $fn$
SELECT left(
         regexp_replace(
           regexp_replace(t, '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+[.][A-Za-z]{2,}', '[email]', 'g'),
           '(?<![0-9])(0|[+]84)[0-9]{8,10}(?![0-9])', '[so-dien-thoai]', 'g'),
         200)
$fn$;
