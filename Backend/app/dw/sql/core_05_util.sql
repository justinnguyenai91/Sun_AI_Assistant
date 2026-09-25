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
--
-- B05c (vong 3, don gian hoa): di dong Han Quoc 010 + 4 + 4 chu so (tach bang '-', '.', 1-2 dau cach/tab, hoac
-- viet lien; +82 / (+82) / +82 (0) / +82 010).
--  * <U> (chung VN va Han): KHONG che gi ben trong token URL (http(s)://... / www. ... toi dau cach gan nhat) —
--    link noi bo giu nguyen (chu san pham 25/09, B03o3);
--  * <PFX> (B05d: CHI nhanh Han; so VN giu bien <L> nhu 4143dfc — "SĐT-0912345678", "PO 0912345678" van che): KHONG
--    che khi ngay truoc la tien to ma (LOT, SN, S/N, PN, P/N, PO, lô, 로트; khong phan biet hoa
--    thuong; dung dau tu) kem toi da 2 ky tu [ :#.-], hoac chu cai Latin/Viet + mot trong - _ / = # + (ma lo
--    "LOT-010-...", "PN_010...", tham so). Sau chu so + '/' '+' '#' '=' van che: "010-1234-5678/010-2222-3333".
-- Nhanh Han khong dung <L>/<E> ([:alpha:] gom Hangul: "전화010-1234-5678", "010-1234-5678번" phai che): bien chi cam
-- chu so + chu Latin/Viet (<LET>). Tach bang dau cach ma sau so con mot nhom 3-4 chu so -> day so dai hon, khong che
-- ("010 1234 5678 999"); tach bang '-' / '.' thi nhom so sau dau cach la so luong rieng ("010-1234-5678 150 pcs"
-- van che). Phia sau khong duoc: chu Latin/Viet, ".<chu/so>" (duoi tep, thap phan), "-"/"_" + chu cai hay + so
-- ngan 1-8 chu so ("010-1234-5678-0001"); "_0912345678" (so may thu hai) thi van che.
-- DIEM CO DINH: che lap lai toi khi chuoi khong doi (WITH RECURSIVE). Mot so may chua che lam bien cua so ben
-- canh ("0912 345 678 0912-345-678": nhom sau cua so dau chan <G>) -> che mot luot se de lot, luot sau moi che;
-- lap toi diem co dinh nen clean_text(clean_text(x)) = clean_text(x) (tru o bi cat 200 ky tu). Moi luot xoa it
-- nhat mot chu so nen vong lap luon dung.
-- Gioi han co chu y (khong che): so cu 010-123-4567, dau 011/016-019, so ban Han 02-..., chu Viet dinh lien
-- ("ĐT010-1234-5678"), ten Latin + '-' ("Kim-010-1234-5678"), URL dinh lien so.
CREATE FUNCTION mes_core_new.clean_text(t text) RETURNS text
LANGUAGE sql IMMUTABLE STRICT AS $fn$
SELECT left(
         (WITH RECURSIVE
          p(rx) AS (SELECT
           replace(replace(replace(replace(replace(replace(replace(replace(replace(
             '<U>(?:'
             -- nhanh 1: so VN viet lien
             '<L>(?:(?:0|<P84>)(?:[35789][0-9]{8}|2[0-9]{9})<E>'
             -- nhanh 2: so VN tach nhom (lookahead dem chu so theo dau mang, cung duoi <G> voi phan chinh)
             '|(?=(?:[(]?0|<P84>)(?:[35789](?:[)]?<S>?[0-9]){8}|2(?:[)]?<S>?[0-9]){9})(?![0-9])<G>)'
             '(?:0[235789][0-9]{1,3}|[(]0[235789][0-9]{1,2}[)]|<P84>[235789][0-9]{1,2})'
             '(?:<S>?[0-9]{3,4}){1,3}<E><G>)'
             -- nhanh 3 (B05c): di dong Han Quoc — <PFX> CHI o nhanh nay (B05d: dat chung cho ca so VN lam lot
             -- "SĐT-0912345678", "PO 0912345678"... ma 4143dfc da che)
             '|<PFX>(?<![0-9<LET>])(?<!(?:^|[^0-9.,-])[0-9]{1,8}[.,])'
             '(?:0|<P82>0?)10<S>?[0-9]{4}'
             '(?:[0-9]{4}|[-.][0-9]{4}|[ \t]{1,2}[0-9]{4}(?![ \t]{1,2}[0-9]{3,4}(?![0-9])))'
             '(?![0-9<LET>])(?![.,][0-9]{1,8}(?![0-9]|<S>[0-9]))(?![.][A-Za-z])'
             '(?![-_](?:[<LET>]|[0-9]{1,8}(?![0-9]))))',
             '<U>', '(?<![Hh][Tt][Tt][Pp][Ss]?://[^[:space:]]*)(?<![Ww][Ww][Ww][.][^[:space:]]*)'),
             '<PFX>', '(?<![<LET>][-_/=#+])(?<!(?:^|[^<LET>])(?:[Ll][Oo][Tt]|[Ss]/?[Nn]|[Pp]/?[Nn]|[Pp][Oo]'
                      '|[Ll][\u00d4\u00f4]|\ub85c\ud2b8)[ :#.-]{0,2})'),
             '<LET>', 'A-Za-z\u00c0-\u024f\u1e00-\u1eff'),
             -- (?<![+]) chi cho <P82>: "82" ngay sau '+' la mot phan cua "+82" -> khong bat dau so tu giua ("…678+82
             -- 10-…" luot dau bi chan boi chu so truoc '+', luot sau che ca "+82 10-…"). <P84> giu nhu 4143dfc
             -- ("x+84912345678" -> "x+[so-dien-thoai]").
             '<P84>', '(?:[(][+]?84[)]|[+]?84)(?:<S>?[(]0[)])?<S>?'),
             '<P82>', '(?<![+])(?:[(][+]?82[)]|[+]?82)(?:<S>?[(]0[)])?<S>?'),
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
             '<S>', '(?:[.-]|[ \t]{1,2})')),
          r(s, prev) AS (
             SELECT regexp_replace(t, '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+[.][A-Za-z]{2,}', '[email]', 'g'), NULL::text
             UNION ALL
             SELECT regexp_replace(r.s, p.rx, '[so-dien-thoai]', 'g'), r.s FROM r, p WHERE r.prev IS DISTINCT FROM r.s)
          SELECT s FROM r WHERE prev = s),
         200)
$fn$;
