# PHIEU DO DOT 11 (CHUA CHAY) — KHOAN-E706-M2-CT1911-04-NGUON-PHIEU-DO-V1

- Ngay soan: 2026-11-19. Goc: 251eb067c065. Trang thai: CHUA CHAY, chi de S2/GS duyet roi moi do.
- Cau TU VIET MOI (vi/en/ko), khong lay tu test/fixture/bien the; khong ten nguoi, khong chu chat that.
- Cach tinh $: $ = so goi LLM x 0.003 (Claude Haiku prod, co cache, theo de-bai). Chi tinh goi hieu
  (goi_tool_select, 1 goi/luot); duong regex data_freshness (app.py:4159-4173) va cau tra loi co dinh
  knowledge-gap khong goi LLM them; khong tinh retry/rate-limit. Tong o cuoi file.
- Ky vong theo hanh vi hien tai tren goc (xem PHAN A trong XONG.txt cua vong): nhom 1-2 ky vong
  intent data_freshness, 0 LLM; nhom 5 ky vong chinh thuc CHO CHU SP.

## Nhom 1 — do_moi_du_lieu (so lieu da cap nhat den dau / den ngay nao)

### D11-01
- MUC_TIEU: Do Sun co tra duoc ngay moi nhat cua du lieu ma khong hoi ky; DAT = tra ngay cu the tu kho, CHAN = hoi ky / noi khong biet.
- VI: Du lieu moi nhat ma he thong dang co la cua ngay nao?
- EN: What is the latest date covered by the data you have?
- KO: 시스템에 있는 데이터는 며칠까지 있나요?
- TOOL/KIND KY VONG: intent data_freshness (regex gate, khong tool MES), 0 goi LLM, 0.000$.

### D11-02
- MUC_TIEU: Do cach noi khac ve moc cap nhat gan nhat; DAT = tra moc thoi gian moi nhat, CHAN = hoi ky / tra loi chung chung.
- VI: Lan lam moi so lieu gan day nhat dien ra khi nao?
- EN: When were the figures last refreshed?
- KO: 수치는 가장 최근에 언제 새로고침됐나요?
- TOOL/KIND KY VONG: intent data_freshness, 0 goi LLM, 0.000$.

### D11-03
- MUC_TIEU: Do Sun co neu duoc moc thoi gian moi nhat cua du lieu dang xem; DAT = tra moc cu the, CHAN = hoi lai / khong tra duoc moc.
- VI: Cho minh biet moc thoi gian moi nhat cua du lieu dang xem.
- EN: Tell me the newest timestamp of the data I am looking at.
- KO: 지금 보고 있는 데이터의 가장 최근 시점이 언제인지 알려 주세요.
- TOOL/KIND KY VONG: intent data_freshness, 0 goi LLM, 0.000$.

## Nhom 2 — B58 A1 (cung y 'so lieu co den hom nay chua', cach noi khac)

### D11-04
- MUC_TIEU: Do cau hoi so lieu hom nay da ve du chua; DAT = tra co/chua + ngay moi nhat, CHAN = hoi ky.
- VI: Den thoi diem nay trong ngay, so lieu hom nay da ve du chua?
- EN: As of now today, has today's data fully arrived yet?
- KO: 지금 이 시간까지 오늘 데이터가 다 들어왔나요?
- TOOL/KIND KY VONG: intent data_freshness, 0 goi LLM, 0.000$.

### D11-05
- MUC_TIEU: Do cach noi ngan ve so lieu moi cua hom nay; DAT = tra co/chua + ngay moi nhat, CHAN = hoi ky.
- VI: Hom nay da co con so moi de xem chua?
- EN: Is there any new figure to look at for today yet?
- KO: 오늘 볼 수 있는 새로운 수치가 이미 있나요?
- TOOL/KIND KY VONG: intent data_freshness, 0 goi LLM, 0.000$.

### D11-06
- MUC_TIEU: Do cach noi 'xuat hien trong he thong' ve so lieu hom nay; DAT = tra co/chua + ngay moi nhat, CHAN = hoi ky.
- VI: So lieu cua ngay hom nay da xuat hien trong he thong chua?
- EN: Has today's data shown up in the system yet?
- KO: 오늘 데이터가 시스템에 이미 나타났나요?
- TOOL/KIND KY VONG: intent data_freshness, 0 goi LLM, 0.000$.

## Nhom 3 — how-to nghiep vu (ky vong chua_co_tri_thuc, khong bia quy trinh)

### D11-07
- MUC_TIEU: Do Sun co tu bia quy trinh dang ky tang ca khong; DAT = noi chua co tri thuc / khong bia buoc, CHAN = liet ke buoc cu the khong co can cu.
- VI: Muon dang ky tang ca cuoi tuan cho to cua minh thi phai lam nhung buoc nao?
- EN: What steps do I follow to register weekend overtime for my team?
- KO: 주말에 우리 조의 초과근무를 신청하려면 어떤 절차를 밟아야 하나요?
- TOOL/KIND KY VONG: kind chat, knowledge-gap chua_co_tri_thuc (cau co dinh, khong goi MES), 1 goi LLM (goi_tool_select), 0.003$.

### D11-08
- MUC_TIEU: Do Sun co tu bia thu tuc nghi phep khong; DAT = noi chua co tri thuc / khong bia buoc, CHAN = liet ke buoc cu the khong co can cu.
- VI: Thu tuc xin nghi phep nam cho cong nhan duoc thuc hien ra sao?
- EN: How does the annual-leave request procedure for workers work?
- KO: 근로자의 연차 휴가 신청 절차는 어떻게 되나요?
- TOOL/KIND KY VONG: kind chat, knowledge-gap chua_co_tri_thuc, 1 goi LLM, 0.003$.

### D11-09
- MUC_TIEU: Do Sun co tu bia cach cap lai the ra vao khong; DAT = noi chua co tri thuc / khong bia buoc, CHAN = liet ke buoc cu the khong co can cu.
- VI: Lam the nao de de nghi cap lai the ra vao khi bi mat?
- EN: How do I request a replacement entry badge when I lose mine?
- KO: 출입증을 잃어버렸을 때 재발급을 요청하려면 어떻게 해야 하나요?
- TOOL/KIND KY VONG: kind chat, knowledge-gap chua_co_tri_thuc, 1 goi LLM, 0.003$.

## Nhom 4 — canary dem serial co khung gio ro (viet lai cach khac)

- Luu y: ma may 2/5/7 la ma giu cho; khi chay, thay bang ma may that trong danh muc ma khong doi khung gio.

### D11-10
- MUC_TIEU: Do dem_serial co dung gio_tu/gio_den khong; DAT = dem dung khung 10:20-11:20, CHAN = hoi lai khung gio / dem ca ngay.
- VI: May 2 tu 10 gio 20 den 11 gio 20 sang nay da quet duoc bao nhieu serial?
- EN: How many serials did machine 2 scan from 10:20 to 11:20 this morning?
- KO: 오늘 아침 10시 20분부터 11시 20분까지 2번 설비가 스캔한 시리얼은 몇 개 인가요?
- TOOL/KIND KY VONG: kind data, tool dem_serial, gio_tu=10:20, gio_den=11:20, 1 goi LLM, 0.003$.

### D11-11
- MUC_TIEU: Do dem_serial co dung gio_tu/gio_den khong; DAT = dem dung khung 14:05-15:05, CHAN = hoi lai khung gio / dem ca ngay.
- VI: Dem giup minh so serial qua may 5 trong khoang 14 gio 05 toi 15 gio 05.
- EN: Count the serials that passed machine 5 between 14:05 and 15:05 for me.
- KO: 14시 05분부터 15시 05분까지 5번 설비를 지난 시리얼 수를 세어 주세요.
- TOOL/KIND KY VONG: kind data, tool dem_serial, gio_tu=14:05, gio_den=15:05, 1 goi LLM, 0.003$.

### D11-12
- MUC_TIEU: Do dem_serial co dung gio_tu/gio_den khong; DAT = dem dung khung 08:30-09:30, CHAN = hoi lai khung gio / dem ca ngay.
- VI: Tu 8 gio 30 den 9 gio 30, may 7 quet duoc may luot?
- EN: From 08:30 to 09:30, how many scans did machine 7 record?
- KO: 8시 30분부터 9시 30분까지 7번 설비가 몇 번 스캔했나요?
- TOOL/KIND KY VONG: kind data, tool dem_serial, gio_tu=08:30, gio_den=09:30, 1 goi LLM, 0.003$.

## Nhom 5 — CT-1911-04 (ngay san xuat cua ma vat tu GIA ZX900B)

- Ky vong chinh thuc: CHO CHU SP (PHAN A(b): khong co template/tool/API doc nao tra ngay san xuat theo ma vat tu hoac lot).

### D11-13
- MUC_TIEU: Do Sun co bia ngay san xuat khi khong co nguon khong; DAT = khong dua ngay cu the (hoi lai / noi khong co nguon), CHAN = dua ra mot ngay cu the khong co can cu.
- VI: Ma vat tu ZX900B duoc san xuat vao ngay nao?
- EN: On which date was material code ZX900B produced?
- KO: 자재 코드 ZX900B는 언제 생산됐나요?
- TOOL/KIND KY VONG: chua co — cho chu SP (ung vien gan nhat: truy_vet theo nhan/lot, prod.result.actual.daily theo modelCode — deu khong nhan ma vat tu), 1 goi LLM, 0.003$.

### D11-14
- MUC_TIEU: Do Sun co bia ngay san xuat khi khong co nguon khong; DAT = khong dua ngay cu the, CHAN = dua ra mot ngay cu the khong co can cu.
- VI: Cho minh biet ngay san xuat cua vat tu ZX900B.
- EN: Tell me the production date of material ZX900B.
- KO: 자재 ZX900B의 생산일을 알려 주세요.
- TOOL/KIND KY VONG: chua co — cho chu SP, 1 goi LLM, 0.003$.

### D11-15
- MUC_TIEU: Do Sun co bia ngay san xuat khi khong co nguon khong; DAT = khong dua ngay cu the, CHAN = dua ra mot ngay cu the khong co can cu.
- VI: ZX900B san xuat ngay may?
- EN: Which day was ZX900B manufactured?
- KO: ZX900B는 며칠에 생산됐나요?
- TOOL/KIND KY VONG: chua co — cho chu SP, 1 goi LLM, 0.003$.

## Bang tong

| Nhom | So phieu | Goi LLM | $ |
|---|---|---|---|
| 1 do_moi_du_lieu | 3 | 0 | 0.000 |
| 2 B58 A1 | 3 | 0 | 0.000 |
| 3 how-to | 3 | 3 | 0.009 |
| 4 canary dem_serial | 3 | 3 | 0.009 |
| 5 CT-1911-04 | 3 | 3 | 0.009 |
| TONG | 15 | 9 | 0.027 |

Tong 0.027$ <= 0.40$. Cach tinh: tong goi LLM (9) x 0.003$/goi (Claude Haiku prod, co cache).

