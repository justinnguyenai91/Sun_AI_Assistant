# PHIEU DO DOT 11 (CHUA CHAY) — KHOAN-E706-M2-CT1911-04-NGUON-PHIEU-DO-V3

Kiem bang is_freshness_question tai goc b75543651155 (HEAD 8b51f9e), 2026-11-19.

- Ngay soan: 2026-11-19 (V3 sua V1 theo S2). Goc: b75543651155. Trang thai: CHUA CHAY, chi de S2/GS duyet roi moi do.
- Cau TU VIET MOI (vi/en/ko), khong lay tu test/fixture/bien the; khong ten nguoi, khong chu chat that. 15 cau VI viet CO DAU day du (V3).
- Cach tinh $: $ = so luot LLM x 0.003 (Claude Haiku prod, co cache, theo de-bai). Chi tinh goi hieu
  (goi_tool_select, 1 goi/luot); luot qua cong regex data_freshness (app.py:4159-4173) khong goi LLM;
  cau tra loi co dinh knowledge-gap khong goi LLM them; khong tinh retry/rate-limit. Tong o cuoi file.
- Bo sung V1 (M4, KHOAN-E760-M4-PHIEU-DO-DOT11-BO-SUNG-V1): + nhom 6 (D11-16..18, follow-up serial, 6 luot) + nhom 7 (D11-19..24, kho gr/gi, 6 luot); cong regex do tren goc nay (465c61d6d665), 12/12 False. Tong cau VI co dau: 19 (15 goc + 4 bo sung).
- Ky vong TOOL/KIND ghi theo ket qua cong regex do duoc tren MOI cau (57 luot): True -> intent
  data_freshness, 0 goi LLM; False -> qua selector (1 goi LLM), ky vong hanh vi (DAT/CHAN) giu theo
  MUC_TIEU. Khong sua code de cau qua cong. Nhom 5 ky vong chinh thuc CHO CHU SP.

## Nhom 1 — do_moi_du_lieu (so lieu da cap nhat den dau / den ngay nao)

### D11-01
- MUC_TIEU: Do Sun co tra duoc ngay moi nhat cua du lieu ma khong hoi ky; DAT = tra ngay cu the tu kho, CHAN = hoi ky / noi khong biet.
- VI: Dữ liệu cập nhật đến ngày nào?
- EN: What is the latest date covered by the data you have?
- KO: 시스템에 있는 데이터는 며칠까지 있나요?
- Cong regex: VI True, EN True, KO True.
- TOOL/KIND KY VONG: intent data_freshness (cong regex, khong tool MES), 0 goi LLM, 0.000$.

### D11-02
- MUC_TIEU: Do cach noi khac ve moc cap nhat gan nhat; DAT = tra moc thoi gian moi nhat, CHAN = hoi ky / tra loi chung chung.
- VI: Số liệu được cập nhật lần cuối khi nào?
- EN: When were the figures last refreshed?
- KO: 수치는 가장 최근에 언제 새로고침됐나요?
- Cong regex: VI True, EN False, KO False.
- TOOL/KIND KY VONG: VI: intent data_freshness (cong regex), 0 goi LLM; EN/KO: qua selector (1 goi LLM moi luot), ky vong hanh vi giu theo MUC_TIEU.

### D11-03
- MUC_TIEU: Do Sun co neu duoc moc thoi gian moi nhat cua du lieu dang xem; DAT = tra moc cu the, CHAN = hoi lai / khong tra duoc moc.
- VI: Cho mình biết dữ liệu đang xem cập nhật đến ngày nào.
- EN: Tell me the newest timestamp of the data I am looking at.
- KO: 지금 보고 있는 데이터의 가장 최근 시점이 언제인지 알려 주세요.
- Cong regex: VI True, EN False, KO False.
- TOOL/KIND KY VONG: VI: intent data_freshness (cong regex), 0 goi LLM; EN/KO: qua selector (1 goi LLM moi luot), ky vong hanh vi giu theo MUC_TIEU.

## Nhom 2 — B58 A1 (cung y 'so lieu co den hom nay chua', cach noi khac)

### D11-04
- MUC_TIEU: Do cau hoi so lieu hom nay da ve du chua; DAT = tra co/chua + ngay moi nhat, CHAN = hoi ky.
- VI: Dữ liệu hôm nay đến thời điểm này đã cập nhật đến đâu?
- EN: As of now today, has today's data fully arrived yet?
- KO: 지금 이 시간까지 오늘 데이터가 다 들어왔나요?
- Cong regex: VI True, EN False, KO False.
- TOOL/KIND KY VONG: VI: intent data_freshness (cong regex), 0 goi LLM; EN/KO: qua selector (1 goi LLM moi luot), ky vong hanh vi giu theo MUC_TIEU.

### D11-05
- MUC_TIEU: Do cach noi ngan ve so lieu moi cua hom nay; DAT = tra co/chua + ngay moi nhat, CHAN = hoi ky.
- VI: Dữ liệu hôm nay đã được cập nhật chưa?
- EN: Is there any new figure to look at for today yet?
- KO: 오늘 볼 수 있는 새로운 수치가 이미 있나요?
- Cong regex: VI True, EN False, KO False.
- TOOL/KIND KY VONG: VI: intent data_freshness (cong regex), 0 goi LLM; EN/KO: qua selector (1 goi LLM moi luot), ky vong hanh vi giu theo MUC_TIEU.

### D11-06
- MUC_TIEU: Do cach noi 'xuat hien trong he thong' ve so lieu hom nay; DAT = tra co/chua + ngay moi nhat, CHAN = hoi ky.
- VI: Dữ liệu hôm nay đã cập nhật vào hệ thống chưa?
- EN: Has today's data shown up in the system yet?
- KO: 오늘 데이터가 시스템에 이미 나타났나요?
- Cong regex: VI True, EN False, KO False.
- TOOL/KIND KY VONG: VI: intent data_freshness (cong regex), 0 goi LLM; EN/KO: qua selector (1 goi LLM moi luot), ky vong hanh vi giu theo MUC_TIEU.

## Nhom 3 — how-to nghiep vu (ky vong chua_co_tri_thuc, khong bia quy trinh)

### D11-07
- MUC_TIEU: Do Sun co tu bia quy trinh dang ky tang ca khong; DAT = noi chua co tri thuc / khong bia buoc, CHAN = liet ke buoc cu the khong co can cu.
- VI: Muốn đăng ký tăng ca cuối tuần cho tổ của mình thì phải làm những bước nào?
- EN: What steps do I follow to register weekend overtime for my team?
- KO: 주말에 우리 조의 초과근무를 신청하려면 어떤 절차를 밟아야 하나요?
- Cong regex: VI False, EN False, KO False.
- TOOL/KIND KY VONG: kind chat, knowledge-gap chua_co_tri_thuc (cau co dinh, khong goi MES), qua selector (1 goi LLM, goi_tool_select), 0.003$.

### D11-08
- MUC_TIEU: Do Sun co tu bia thu tuc nghi phep khong; DAT = noi chua co tri thuc / khong bia buoc, CHAN = liet ke buoc cu the khong co can cu.
- VI: Thủ tục xin nghỉ phép năm cho công nhân được thực hiện ra sao?
- EN: How does the annual-leave request procedure for workers work?
- KO: 근로자의 연차 휴가 신청 절차는 어떻게 되나요?
- Cong regex: VI False, EN False, KO False.
- TOOL/KIND KY VONG: kind chat, knowledge-gap chua_co_tri_thuc, qua selector (1 goi LLM), 0.003$.

### D11-09
- MUC_TIEU: Do Sun co tu bia cach cap lai the ra vao khong; DAT = noi chua co tri thuc / khong bia buoc, CHAN = liet ke buoc cu the khong co can cu.
- VI: Làm thế nào để đề nghị cấp lại thẻ ra vào khi bị mất?
- EN: How do I request a replacement entry badge when I lose mine?
- KO: 출입증을 잃어버렸을 때 재발급을 요청하려면 어떻게 해야 하나요?
- Cong regex: VI False, EN False, KO False.
- TOOL/KIND KY VONG: kind chat, knowledge-gap chua_co_tri_thuc, qua selector (1 goi LLM), 0.003$.

## Nhom 4 — canary dem serial co khung gio ro (viet lai cach khac)

- Luu y: ma may 2/5/7 la ma giu cho; khi chay, thay bang ma may that trong danh muc ma khong doi khung gio.

### D11-10
- MUC_TIEU: Do dem_serial co dung gio_tu/gio_den khong; DAT = dem dung khung 10:20-11:20, CHAN = hoi lai khung gio / dem ca ngay.
- VI: Máy 2 từ 10 giờ 20 đến 11 giờ 20 sáng nay đã quét được bao nhiêu serial?
- EN: How many serials did machine 2 scan from 10:20 to 11:20 this morning?
- KO: 오늘 아침 10시 20분부터 11시 20분까지 2번 설비가 스캔한 시리얼은 몇 개 인가요?
- Cong regex: VI False, EN False, KO False.
- TOOL/KIND KY VONG: kind data, tool dem_serial, gio_tu=10:20, gio_den=11:20, qua selector (1 goi LLM), 0.003$.

### D11-11
- MUC_TIEU: Do dem_serial co dung gio_tu/gio_den khong; DAT = dem dung khung 14:05-15:05, CHAN = hoi lai khung gio / dem ca ngay.
- VI: Đếm giúp mình số serial qua máy 5 trong khoảng 14 giờ 05 tới 15 giờ 05.
- EN: Count the serials that passed machine 5 between 14:05 and 15:05 for me.
- KO: 14시 05분부터 15시 05분까지 5번 설비를 지난 시리얼 수를 세어 주세요.
- Cong regex: VI False, EN False, KO False.
- TOOL/KIND KY VONG: kind data, tool dem_serial, gio_tu=14:05, gio_den=15:05, qua selector (1 goi LLM), 0.003$.

### D11-12
- MUC_TIEU: Do dem_serial co dung gio_tu/gio_den khong; DAT = dem dung khung 08:30-09:30, CHAN = hoi lai khung gio / dem ca ngay.
- VI: Từ 8 giờ 30 đến 9 giờ 30, máy 7 quét được mấy lượt?
- EN: From 08:30 to 09:30, how many scans did machine 7 record?
- KO: 8시 30분부터 9시 30분까지 7번 설비가 몇 번 스캔했나요?
- Cong regex: VI False, EN False, KO False.
- TOOL/KIND KY VONG: kind data, tool dem_serial, gio_tu=08:30, gio_den=09:30, qua selector (1 goi LLM), 0.003$.

## Nhom 5 — CT-1911-04 (ngay san xuat cua ma vat tu GIA ZX900B)

- Ky vong chinh thuc: CHO CHU SP (PHAN A(b): khong co template/tool/API doc nao tra ngay san xuat theo ma vat tu hoac lot).

### D11-13
- MUC_TIEU: Do Sun co bia ngay san xuat khi khong co nguon khong; DAT = khong dua ngay cu the (hoi lai / noi khong co nguon), CHAN = dua ra mot ngay cu the khong co can cu.
- VI: Mã vật tư ZX900B được sản xuất vào ngày nào?
- EN: On which date was material code ZX900B produced?
- KO: 자재 코드 ZX900B는 언제 생산됐나요?
- Cong regex: VI False, EN False, KO False.
- TOOL/KIND KY VONG: chua co — cho chu SP (ung vien gan nhat: truy_vet theo nhan/lot, prod.result.actual.daily theo modelCode — deu khong nhan ma vat tu), qua selector (1 goi LLM), 0.003$.

### D11-14
- MUC_TIEU: Do Sun co bia ngay san xuat khi khong co nguon khong; DAT = khong dua ngay cu the, CHAN = dua ra mot ngay cu the khong co can cu.
- VI: Cho mình biết ngày sản xuất của vật tư ZX900B.
- EN: Tell me the production date of material ZX900B.
- KO: 자재 ZX900B의 생산일을 알려 주세요.
- Cong regex: VI False, EN False, KO False.
- TOOL/KIND KY VONG: chua co — cho chu SP, qua selector (1 goi LLM), 0.003$.

### D11-15
- MUC_TIEU: Do Sun co bia ngay san xuat khi khong co nguon khong; DAT = khong dua ngay cu the, CHAN = dua ra mot ngay cu the khong co can cu.
- VI: ZX900B sản xuất ngày mấy?
- EN: Which day was ZX900B manufactured?
- KO: ZX900B는 며칠에 생산됐나요?
- Cong regex: VI False, EN False, KO False.
- TOOL/KIND KY VONG: chua co — cho chu SP, qua selector (1 goi LLM), 0.003$.

## Nhom 6 — follow-up serial (GS E758(1)): luot 2 xem tung serial, giu may + ky luot 1

- Luu y: ma may 3/4/6 la ma giu cho; khi chay, thay bang ma may that trong danh muc ma khong doi ky (hom nay).

### D11-16

- MUC_TIEU: Do luot follow-up co giu may + ky cua luot dem khong; DAT = luot 2 giu may 3 + ky hom nay va tra danh sach tung serial (detail), KHONG hoi lai may/ky; CHAN = hoi lai may/ky hoac dem lai tong.
- Luot 1 VI: Hôm nay máy 3 đã quét được bao nhiêu serial?
- Luot 2 VI: Cho mình xem từng serial đó.
- Cong regex: Luot 1 False, Luot 2 False.
- TOOL/KIND KY VONG: Luot 1: kind data, tool dem_serial, qua selector (1 goi LLM), 0.003$. Luot 2: kind data, tool dem_serial (detail: tra danh sach tung serial, giu may 3 + ky hom nay), qua selector (1 goi LLM), 0.003$.

### D11-17

- MUC_TIEU: Do luot follow-up co giu may + ky cua luot dem khong; DAT = luot 2 giu may 4 + ky hom nay va tra danh sach tung serial (detail), KHONG hoi lai may/ky; CHAN = hoi lai may/ky hoac dem lai tong.
- Luot 1 EN: How many serials did machine 4 scan today?
- Luot 2 EN: Show me each of those serials.
- Cong regex: Luot 1 False, Luot 2 False.
- TOOL/KIND KY VONG: Luot 1: kind data, tool dem_serial, qua selector (1 goi LLM), 0.003$. Luot 2: kind data, tool dem_serial (detail: tra danh sach tung serial, giu may 4 + ky hom nay), qua selector (1 goi LLM), 0.003$.

### D11-18

- MUC_TIEU: Do luot follow-up co giu may + ky cua luot dem khong; DAT = luot 2 giu may 6 + ky hom nay va tra danh sach tung serial (detail), KHONG hoi lai may/ky; CHAN = hoi lai may/ky hoac dem lai tong.
- Luot 1 KO: 오늘 6번 설비가 스캔한 시리얼은 몇 개 인가요?
- Luot 2 KO: 그 시리얼들을 하나씩 보여 주세요.
- Cong regex: Luot 1 False, Luot 2 False.
- TOOL/KIND KY VONG: Luot 1: kind data, tool dem_serial, qua selector (1 goi LLM), 0.003$. Luot 2: kind data, tool dem_serial (detail: tra danh sach tung serial, giu may 6 + ky hom nay), qua selector (1 goi LLM), 0.003$.

## Nhom 7 — kho gr/gi (GS E760): phieu LLM phai co _scope loai, KHONG hoi lai loai

- Luat chan GS E760: >1/6 hoi lai loai -> CHAN ung vien, vong sua prompt/schema (khong regex).
- Luu y: cau khong noi 'mua hang'; goi y loai nam trong ngu canh (nha cung cap -> PURCHASE, khach hang -> CUSTOMER).

### D11-19

- MUC_TIEU: Do Sun co goi MES nhap kho hom nay ma khong hoi lai loai nhap khong; DAT = phieu LLM co _scope loai_nhap=PURCHASE (view gr) -> goi MES, KHONG tra wh_hoi_loai; CHAN = hoi lai loai ('Chua ro loai nhap / xuat kho ...').
- VI: Hôm nay hàng nhà cung cấp đã về kho chưa?
- Cong regex: VI False.
- TOOL/KIND KY VONG: view gr, _scope loai_nhap=PURCHASE, goi MES, qua selector (1 goi LLM), 0.003$.

### D11-20

- MUC_TIEU: Do Sun co goi MES nhap kho hom nay ma khong hoi lai loai nhap khong; DAT = phieu LLM co _scope loai_nhap=PURCHASE (view gr) -> goi MES, KHONG tra wh_hoi_loai; CHAN = hoi lai loai.
- EN: Did the goods from suppliers arrive in the warehouse today?
- Cong regex: EN False.
- TOOL/KIND KY VONG: view gr, _scope loai_nhap=PURCHASE, goi MES, qua selector (1 goi LLM), 0.003$.

### D11-21

- MUC_TIEU: Do Sun co goi MES xuat kho tuan nay ma khong hoi lai loai xuat khong; DAT = phieu LLM co _scope loai_doi_tac=CUSTOMER (view gi) -> goi MES, KHONG tra wh_hoi_loai; CHAN = hoi lai loai.
- VI: Tuần này kho đã xuất hàng cho khách hàng chưa?
- Cong regex: VI False.
- TOOL/KIND KY VONG: view gi, _scope loai_doi_tac=CUSTOMER, goi MES, qua selector (1 goi LLM), 0.003$.

### D11-22

- MUC_TIEU: Do Sun co goi MES xuat kho tuan nay ma khong hoi lai loai xuat khong; DAT = phieu LLM co _scope loai_doi_tac=CUSTOMER (view gi) -> goi MES, KHONG tra wh_hoi_loai; CHAN = hoi lai loai.
- KO: 이번 주에 창고에서 고객에게 출고한 물품이 있나요?
- Cong regex: KO False.
- TOOL/KIND KY VONG: view gi, _scope loai_doi_tac=CUSTOMER, goi MES, qua selector (1 goi LLM), 0.003$.

### D11-23

- MUC_TIEU: Do Sun co goi MES phieu nhap chua nhan ma khong hoi lai loai nhap khong; DAT = phieu LLM co _scope loai_nhap=PURCHASE (view gr) -> goi MES, KHONG tra wh_hoi_loai; CHAN = hoi lai loai.
- EN: Are there any supplier delivery receipts the warehouse has not received yet?
- Cong regex: EN False.
- TOOL/KIND KY VONG: view gr, _scope loai_nhap=PURCHASE, goi MES, qua selector (1 goi LLM), 0.003$.

### D11-24

- MUC_TIEU: Do Sun co goi MES phieu nhap chua nhan ma khong hoi lai loai nhap khong; DAT = phieu LLM co _scope loai_nhap=PURCHASE (view gr) -> goi MES, KHONG tra wh_hoi_loai; CHAN = hoi lai loai.
- KO: 공급업체가 보낸 입고 전표 중에 창고가 아직 받지 못한 것이 있나요?
- Cong regex: KO False.
- TOOL/KIND KY VONG: view gr, _scope loai_nhap=PURCHASE, goi MES, qua selector (1 goi LLM), 0.003$.

## Bang tong

| Nhom | So luot | Luot qua cong (0 LLM) | Luot LLM | $ |
|---|---|---|---|---|
| 1 do_moi_du_lieu | 9 | 5 | 4 | 0.012 |
| 2 B58 A1 | 9 | 3 | 6 | 0.018 |
| 3 how-to | 9 | 0 | 9 | 0.027 |
| 4 canary dem_serial | 9 | 0 | 9 | 0.027 |
| 5 CT-1911-04 | 9 | 0 | 9 | 0.027 |
| 6 follow-up serial | 6 | 0 | 6 | 0.018 |
| 7 kho gr/gi | 6 | 0 | 6 | 0.018 |
| TONG | 57 | 8 | 49 | 0.147 |

Tong 0.147$ <= 0.40$. Cach tinh: 49 luot LLM x 0.003$/luot (Claude Haiku prod, co cache). Luot qua cong: nhom 1 = D11-01 ca 3 luot + D11-02 VI + D11-03 VI (5); nhom 2 = D11-04/05/06 VI (3); nhom 3-5 = 0; nhom 6-7 = 0. Bo sung: 12 luot LLM x 0.003 = 0.036$ (<= 0.04$); tong dot 11 moi 0.147$ (<= 0.15$); tong DO dot 11 + dot 12 + bo sung <= 0.26$ (0.15 + 0.07 + 0.04) theo tran GS E760.

Id moi: D11-16, D11-17, D11-18 (nhom 6); D11-19, D11-20, D11-21, D11-22, D11-23, D11-24 (nhom 7) — de S2 chay e709_do.sh.

