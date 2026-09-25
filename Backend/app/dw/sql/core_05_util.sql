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
--
-- So may (B03r): nguoi go hay tach nhom "0912 345 678" / "0912.345.678" / "0912-345-678", ghi
-- "84912345678" / "+84 912 345 678" / "(+84) 912 345 678" / "+84 (0) 912 345 678", hoac ma vung trong
-- ngoac "(024) 3812 3456". Dau tach giua nhom: mot cham/gach, hoac 1-2 dau cach/tab. Tach luat de
-- khong che nham so lieu:
--  * dau so 0 hoac 84 (co/khong "+", co the trong ngoac), ngay sau la dau mang VN hien hanh:
--    2 = so ban, phai du 10 chu so sau dau 0/84 ("024 3812 3456"); 3/5/7/8/9 = di dong, dung 9 chu so.
--    -> so luong "12345678", ngay "20260917", "SL 84 150 200 300", "84 250 300 400", "0212345678"
--    khong khop;
--  * truoc/sau khong duoc dinh chu so hay chu cai (ke ca chu Viet co dau: [:alpha:]) -> ma PO, serial
--    chu+so (SN0912345678A) giu nguyen;
--  * khong duoc la phan le cua so thap phan ("1.0912345678", "0.912345678", "0912345678.5"): chi coi
--    la thap phan khi phan nguyen/phan le NGAN (1-8 chu so). Hai so may noi bang dau phay
--    "0912345678,0987654321" van che ca hai. Raw TMS 20/09 co 293 dong t_process_defect.reason dang
--    "value[1.0xxxxxxxxxE9]" ma regex B03d (chi chan chu so) da che nham;
--    Hai so TACH NHOM noi bang dau phay ("0912.345.678,0987.654.321"): nhom cuoi so truoc / nhom dau
--    so sau trong giong phan nguyen / phan le. Nen <E> khong coi la thap phan khi sau "phan le" con
--    dau tach + chu so (do la nhom dau cua so ke ben), va <L> khong chan khi truoc "phan nguyen" la
--    chu so + dau tach (do la nhom cuoi cua so tach nhom dung truoc). "goi 0912.345.678,2 lan",
--    "qty 1.234.567.890", "0.912.345.678" van khong che;
--  * HAI NHANH:
--    - so VIET LIEN (khong dau tach trong phan than so): che bat ke phia sau co gi — mot day 10 chu so
--      lien khong the la mot phan cua day so tach nhom, "0912345678 150 pcs" -> "... 150 pcs";
--    - so TACH NHOM: nhom sau nhom dau dai 3-4 chu so (ngay "05.09.2026 08:00" nhom 2 chu so khong
--      khop), va neu sau so (qua mot dau tach) con mot nhom 3-4 chu so thi KHONG che: "0912 345 678 999"
--      la mot day so dai hon so may, che thanh mot khoi thi mat so lieu. Vi nhom cho phep tach tuy y,
--      lookahead dau nhanh nay dem tong so chu so theo dau mang (bo qua dau tach va ngoac).
-- Pattern dung MOT lan bang replace() tren cho giu ten, de dau tach / bien / dau 84 khong phai chep tay:
--   <L> bien trai, <E> bien phai (chu cai, chu so, thap phan), <P84> dau 84 kem (0) tuy chon,
--   <S> dau tach giua nhom (mot cham/gach, hoac 1-2 dau cach/tab), <G> duoi "con nhom so phia sau".
-- <P84>, <G>, <L>, <E> deu chua <S> nen <S> phai thay CUOI CUNG. Postgres cache regex da bien dich theo chuoi pattern,
-- nen dung chuoi moi lan goi khong ton them bien dich.
-- Do 22/09 tren 4 cot chu tu go cua ca hai nha may (raw 20/09): 0 dong khop.
CREATE FUNCTION mes_core_new.clean_text(t text) RETURNS text
LANGUAGE sql IMMUTABLE STRICT AS $fn$
SELECT left(
         regexp_replace(
           regexp_replace(t, '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+[.][A-Za-z]{2,}', '[email]', 'g'),
           replace(replace(replace(replace(replace(replace(replace(replace(
             -- <U> (B03o3, chu san pham 25/09: link noi bo giu nguyen): khong che gi ben trong token URL
             -- (http(s)://... hay www. ... toi dau cach gan nhat) — id Google Sheets, gid, tham so deu la chu so
             '<U>(?:'
             -- nhanh 1: so viet lien
             '<L>(?:(?:0|<P84>)(?:[35789][0-9]{8}|2[0-9]{9})<E>'
             -- nhanh 2: so tach nhom (lookahead dem chu so theo dau mang, cung duoi <G> voi phan chinh)
             '|(?=(?:[(]?0|<P84>)(?:[35789](?:[)]?<S>?[0-9]){8}|2(?:[)]?<S>?[0-9]){9})(?![0-9])<G>)'
             '(?:0[235789][0-9]{1,3}|[(]0[235789][0-9]{1,2}[)]|<P84>[235789][0-9]{1,2})'
             '(?:<S>?[0-9]{3,4}){1,3}<E><G>)'
             -- nhanh 3 (B05c): di dong Han Quoc 010 + 4 + 4 chu so. KHONG dung <L>/<E>: [:alpha:] gom ca Hangul
             -- ("전화010-1234-5678", "010-1234-5678번" phai che) -> bien chi cam chu so + chu Latin/Viet (<LAT>).
             --  * trai: khong dung sau "<LAT>-", "_", "/", "=", "#", "+" (ma lo "LOT-010-...", "PN_010...", tham so)
             --    va khong la phan le cua so ngan "0.0101..." (nhung "…-5678,010-…" la hai so may lien ke:
             --    che ca hai); sau chu Han ("김부장-010-...") VAN che;
             --  * nhom giua 2010-2029 = ma co nam ("LOT 010-2026-0001", "lot 01020260917") -> khong che (so may
             --    that 010-20xx-xxxx cung khong che: gioi han co chu y);
             --  * tach nhom phai CUNG mot dau: '-' / '.' thi nhom so sau dau cach la so luong rieng
             --    ("010-1234-5678 150 pcs" van che); tach bang dau cach/tab thi con chu so phia sau la day so dai
             --    hon ("SN 010 1234 5678 9", "010 1234 5678 999") -> khong che;
             --  * phai: khong dinh <LAT>, khong ".<chu/so>" (duoi tep "01012345678.pdf", thap phan), khong "-X"/"_X".
             '|(?<![<LAT>])(?<![<LAT>][-_/=#+])(?<!(?:^|[^0-9.,-])[0-9]{1,8}[.,])'
             '(?:0|<P82>0?)10(?!(?:[-.]|[ \t]{1,2})?20[12][0-9])'
             '(?:[0-9]{8}|-[0-9]{4}-[0-9]{4}|[.][0-9]{4}[.][0-9]{4}'
             '|[ \t]{1,2}[0-9]{4}[ \t]{1,2}[0-9]{4}(?![ \t]{1,2}[0-9]))'
             '(?![<LAT>])(?![.,][0-9]{1,8}(?![0-9]|<S>[0-9]))(?![.][A-Za-z])(?![-_][<LAT>]))',
             '<U>', '(?<![Hh][Tt][Tt][Pp][Ss]?://[^[:space:]]*)(?<![Ww][Ww][Ww][.][^[:space:]]*)'),
             '<LAT>', '0-9A-Za-z\u00c0-\u024f\u1e00-\u1eff'),
             '<P84>', '(?:[(][+]?84[)]|[+]?84)(?:<S>?[(]0[)])?<S>?'),
             '<P82>', '(?:[(][+]?82[)]|[+]?82)(?:<S>?[(]0[)])?<S>?'),
             '<G>', '(?!<S>[0-9]{3,4}(?![0-9]))'),
             -- <L> ba nhanh: "nhom cuoi so tach nhom" (chu so + dau tach + nhom 3-4 chu so + phay/cham, vd
             -- "0912.345.678,") HOAC "phay sau so thap phan cham" ("12.5,0912345678": phay la dau liet ke)
             -- HOAC "khong phai phan le" (truoc khong co phan nguyen 1-8 chu so + phay/cham).
             -- Nhom cuoi phai 3-4 chu so nhu moi nhom: {1,8} se che nham "300 1.0912345678", "5 5,0912345678".
             -- Nhanh giua chi nhan cham-roi-phay: "0,5.0912345678" (thap phan phay) va "12,345,678.0912345678"
             -- van la mot so; "1.2.0912345678" khong vao nhanh nao -> khong che.
             '<L>', '(?<![0-9[:alpha:]])(?:(?<=[0-9]<S>[0-9]{3,4}[.,])|(?<=[0-9][.][0-9]{1,8},)'
                    '|(?<!(?:^|[^0-9])[0-9]{1,8}[.,]))'),
             '<E>', '(?![0-9[:alpha:]])(?![.,][0-9]{1,8}(?![0-9]|<S>[0-9]))'),
             '<S>', '(?:[.-]|[ \t]{1,2})'),
           '[so-dien-thoai]', 'g'),
         200)
$fn$;
