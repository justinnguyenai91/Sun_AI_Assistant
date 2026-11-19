# Phieu do dot 12: ty le khong_ro do kiem span (E721)

Soan tai goc a9b4b3af6644, 2026-11-19, chua chay.

## Boi canh

Tu E721 (code M1, da AP M1-TICHHOP) khung thoi gian co span bia -> Sun HOI LAI (`khong_ro`) thay vi im lang noi rong. Rui ro: LLM that hay lech `nguyen_van` (dau, viet tat, khoang trang, chu Han) -> Sun hoi lai nhieu hon. Truoc deploy dot 12 BAT BUOC DO nham: dem ty le `khong_ro` do kiem span tren ung vien vs prod; tang > 2 cau / 20 -> chan.

Ngay chuan cho moi ky vong duoi day: hom nay 2026-11-19 (thu Nam), hom qua 2026-11-18, tuan nay 2026-11-16..22, tuan truoc 2026-11-09..15, thang truoc 2026-10-01..31.

## Ky vong theo E721 (docs/kho-du-lieu-MES.md Q19, nguyen van)

> "truong trong khung co nguyen_van KHONG qua kiem span -> bo DUNG truong do; khung con lai giu NEU van cung do chi tiet (moi truong con lai co span rieng, vd bo nhan thu khi da co ngay); neu bo truong lam khung RONG hon (mat ngay -> ca thang, mat gio -> ca ngay) -> KHONG giu khung rong, hoi lai khong_ro dung cho thieu (neu cum nguyen van con lai). H4 ngay_ten khong giai duoc -> khong_ro MOI ca (khong phu thuoc co ky ke thua); 'loi ngay 21/10 thang truoc' khong duoc ra ca thang 10."

Tuc la: khung hop le chi khi moi truong con lai deu co span rieng va cung do chi tiet; `ngay_ten` khong giai duoc -> `khong_ro` trong moi truong hop.

## Bang cau hoi (20 cau: vi 11, en 4, ko 5; cau bien dang: 6)

Line/may trong bang deu la gia (line A1/B3/D4, may C2), khong ten nguoi, khong chu chat that. Cot "Max ratio" la ket qua tu kiem o muc 3.

| Ma | Cau | Kieu | Ky vong theo E721 | Rui ro lech span | Max ratio + nguon |
|---|---|---|---|---|---|
| V01 | Sản lượng line A1 từ 8h sáng tới giờ bao nhiêu? | gio / tu X toi gio | Khung hop le: trong_ngay 2026-11-19, 08:00 -> gio hien tai | Cao — viet tat "8h" (bien dang 1) | 0.667 test_kiem_khung_thoi_gian_chap_nhan.py:204 |
| V02 | Lỗi máy C2 từ 09:00 đến 11:00 hôm qua có bao nhiêu? | gio (hom qua) | Khung hop le: ngay 2026-11-18, 09:00-11:00 | Thap — gio dang "09:00" ro, chi khac dang viet (bien dang 2) | 0.544 test_kieu_thoi_gian_chap_nhan.py:211 |
| V03 | Lỗi line B3 ngày 21/10 tháng trước có bao nhiêu? | ngay_ten (xung dot) | khong_ro — ngay_ten khong giai duoc (21/10 + thang truoc xung dot), khong duoc ra ca thang 10 | Cao — cum "thang truoc" co the bi tach lam ky_lich rieng | 0.712 test_hieu_cau_thoi_gian.py:181 |
| V04 | Đếm serial line A1 ngày 21 tháng 10 được mấy cái? | ngay_ten | Khung hop le: ngay 2026-10-21 | Thap — ngay viet day du bang chu | 0.565 test_hieu_cau_thoi_gian.py:39 |
| V05 | Máy  C2  dừng bao lâu  từ 1/11 đến 15/11? | khoang | Khung hop le: khoang 2026-11-01..15 | Cao — khoang trang thua (bien dang 3), span ngay co the lech | 0.656 test_kiem_khung_thoi_gian_chap_nhan.py:223 |
| V06 | Loi line B3 ca 1 hom kia bao nhieu? | ca | Khung hop le: ca 1, ngay 2026-11-17 (neu span qua sau chuan hoa dau) | Cao — thieu dau (bien dang 4), nguyen_van khong dau de truot span | 0.649 du_lieu/cau_kieu_thoi_gian.yaml:237 |
| V07 | Lỗi line B3 ca đêm nay có bao nhiêu? | ca | Khung hop le: ca dem, ngay 2026-11-19 | Thap — cum ca ro, co dau day du | 0.615 du_lieu/cau_kieu_thoi_gian.yaml:22 |
| V08 | Đếm serial line A1 từ 6 giờ sáng tới giờ được mấy? | tu X toi gio | Khung hop le: trong_ngay 2026-11-19, 06:00 -> gio hien tai | Thap — "6 giờ" dang day du | 0.558 test_thoi_gian_ghep.py:57 |
| V09 | Sản lượng line B3 tháng trước bao nhiêu? | ky_lich | Khung hop le: ky_lich thang truoc 2026-10-01..31 | Thap — cum ky_lich quen, co dau | 0.722 test_hieu_cau_thoi_gian.py:39 |
| V10 | Lỗi máy C2 tuần này có bao nhiêu? | ky_lich | Khung hop le: ky_lich tuan nay 2026-11-16..22 | Thap — cum ky_lich quen, co dau | 0.615 du_lieu/cau_kieu_thoi_gian.yaml:31 |
| V11 | Máy D4 dừng bao lâu ba ngày gần đây? | gan_day | Khung hop le: gan_day 3 ngay 2026-11-17..19 | Cao — so viet bang chu "ba" (bien dang 5), so_nguyen_van co the khong khop span | 0.644 du_lieu/cau_kieu_thoi_gian.yaml:267 |
| E01 | How many defects did line A1 have from 8am till now? | tu X toi gio (en) | Khung hop le: trong_ngay 2026-11-19, 08:00 -> gio hien tai | Cao — "from 8am till now" viet tat gio (bien dang 6) | 0.513 test_thoi_gian_ghep.py:70 |
| E02 | What was the output of machine C2 yesterday from 9am to 11am? | gio (hom qua, en) | Khung hop le: ngay 2026-11-18, 09:00-11:00 | Thap — gio "9am" la dang en quen | 0.552 du_lieu/cau_kieu_thoi_gian.yaml:244 |
| E03 | Count serials on line B3 on 21 October. | ngay_ten (en) | Khung hop le: ngay 2026-10-21 | Thap — ngay viet day du bang chu | 0.576 du_lieu/cau_kieu_thoi_gian.yaml:107 |
| E04 | How long was machine C2 down last week? | ky_lich (en) | Khung hop le: ky_lich tuan truoc 2026-11-09..15 | Thap — cum ky_lich en quen | 0.514 du_lieu/cau_nhieu_chi_so.yaml:61 |
| K01 | A1 라인 어제 9시부터 11시까지 불량 몇 개야? | gio (hom qua, ko) | Khung hop le: ngay 2026-11-18, 09:00-11:00 | Thap — gio "9시" dang ko quen | <0.40, khong chuoi nao qua loc (>=2 token chung, ratio >=0.40) |
| K02 | B3 라인 10월 32일 생산량 알려줘. | ngay_ten (ko) | khong_ro — ngay_ten khong giai duoc (32/10 khong ton tai), khong_ro moi ca | Thap — ngay sai ro rang, khong phai lech span | 0.625 du_lieu/cau_kieu_thoi_gian.yaml:114 |
| K03 | C2 설비 지난주 정지 시간 얼마나 돼? | ky_lich (ko) | Khung hop le: ky_lich tuan truoc 2026-11-09..15 | Thap — cum ky_lich ko quen | 0.444 du_lieu/cau_nhieu_chi_so.yaml:88 |
| K04 | D4 라인 지난 3일 동안 정지 시간 얼마나 돼? | gan_day (ko) | Khung hop le: gan_day 3 ngay 2026-11-17..19 | Thap — so "3일" dang ko quen | <0.40, khong chuoi nao qua loc (>=2 token chung, ratio >=0.40) |
| K05 | A1 라인 오늘 야간조 불량 몇 개야? | ca (ko) | Khung hop le: ca dem, ngay 2026-11-19 | Thap — cum ca ko ro | 0.414 du_lieu/cau_kieu_thoi_gian.yaml:259 |

Ghi chu cot "Max ratio": da chay script kiem (/tmp/check_dup_e738.py, difflib, bo dau + lower, 6948 chuoi nguon); max toan bo 0.722 (V09), khong cau nao >= 0.8. Ban dau V06 dat 0.81 (du_lieu/cau_kieu_thoi_gian.yaml:237) nen da viet lai thanh "Loi line B3 ca 1 hom kia bao nhieu?" -> 0.649. K01/K04 khong co chuoi nao qua loc (>=2 token chung, ratio >=0.40) nen ghi <0.40.

## 3. Tu kiem KHONG trung / gan trung

So tung cau voi `Backend/tests/du_lieu/cau_kieu_thoi_gian.yaml`, `Backend/tests/du_lieu/*.yaml`, `Backend/tests/test_*thoi_gian*.py`, `Backend/tests/test_kiem_khung_thoi_gian_chap_nhan.py` bang `difflib.SequenceMatcher` ratio tren chuoi da bo dau + lower (khong lay cau tu bo test, chi so sanh). Ghi cot "max ratio + nguon" cho tung cau; ratio >= 0.8 -> viet lai cau do. (Cac file `fixture_duyet` / `bien_the` / `kho_cht` o `~/giam_sat` ban soan khong doc duoc — S2 va GS kiem lai, khong thu.)

## 4. Cach do + uoc tien (CHUA CHAY)

Moi cau chay 2 lan (ung vien, prod) = 2 luot qua selector (1 goi LLM/luot, KD=0 khong khoi dong). Gia Claude Haiku prod: 0.10$/M token vao, 0.50$/M token ra; ~15k token vao/goi.

Cong thuc: tong $ = so luot x (15 000 x 0.10/1 000 000 + token ra uoc x 0.50/1 000 000). Voi token ra uoc ~150/goi: moi goi ~0.0015 + 0.000075 = ~0.0016$.

- Du 20 cau: 20 x 2 = 40 luot x ~0.0016$ = ~0.064$ (rieng token vao 40 x 0.0015$ = 0.060$).
- VUOT tran GS 0.05$ khoang 0.014$. Giam so cau theo dung de bai: chi chay 16 cau dau (V01-V11, E01-E04, K01) = 32 luot, token vao 32 x 0.0015$ = 0.048$, tong kem token ra ~0.050$ (sat tran). 4 cau con lai (K02-K05) chi chay neu S2 duyet vuot tran; ky vong `khong_ro` cua K02 van duoc giu trong ban soan de S2 quyet.
- Luu y: 16 cau giam van giu vi 11 + en 4 + ko 1, nhung mat 3/4 cau ko o dot giam — neu S2 muon giu du ko thi doi lai: chay 16 cau V01-V10, E01-E03, K01-K03 (vi 10, en 3, ko 3) cung 32 luot, cung ~0.050$.

## 5. Tieu chi chan / qua

Dem so cau ra `khong_ro` DO kiem span (khong tinh 2 cau `khong_ro` dung ky vong V03, K02). Tinh `ung vien - prod` tren 20 cau (hoac tren 16 cau neu chay ban giam o muc 4).

- `ung vien - prod > 2/20` -> CHAN (sua kiem span: chuan hoa dau/khoang trang, KHONG noi luat E721).
- `ung vien - prod <= 2/20` -> QUA, du dieu kien deploy dot 12 ve mat nay.

## Pham vi

Chi file nay (`docs/phien/DO-DOT12-KHONG-RO.md`, moi). Khong sua `Backend/*`. Khong DO/LLM/MES that, khong DB, khong docker, khong chay test. Tien soan: 0$.

