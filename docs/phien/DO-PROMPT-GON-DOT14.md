# DO PROMPT GON DOT14 (KHOAN-E624, M2, 18/11) — chi do + de xuat, KHONG sua prompt_spec/ontology/code

Goc: 4c7178b17c57 (ung vien gop 11-13 + sua import dot 10 + mo_ta dot 12 M1 + manh dims_mode).
Do bang ham co san (`prompt_build.section_stats()` / `build_system_prompt()`), nhu `test_pr_prompt_build`.
P1/P2 lay tu BAO-CAO-M2 E622 (du thao chua dua vao spec): P1 166 ky tu, dat vao R3.8;
P2 182 ky tu, dat vao R2.2. Khi ghep, moi luat them 1 ky tu `\n` noi: +167 parameters, +183 sentence_kind, +350 system.

## 1. Can (khong them P1/P2): tong system 24072, parameters 4027

Khong them P1/P2 thi system chi du 28 ky tu (24100-24072), parameters chi du 14 (4041-4027),
sentence_kind du 126 (3245-3119). Them P1+P2 khong gon thi: system 24422 (vuot 322),
parameters 4194 (vuot 153), sentence_kind 3302 (vuot 57). Vay can tiet kiem toi thieu:
**322 system, trong do >=153 o parameters va >=57 o sentence_kind**.

### 1a. Theo khoi system, giam dan (tong 24066 + 6 ky tu noi = 24072)

| khoi | ky tu | % system | tran | du |
|---|---|---|---|---|
| tool_contracts (tools.yaml, sinh) | 10306 | 42.8 | 12000 | 1694 |
| parameters (spec) | 4027 | 16.7 | 4027 | 0 |
| time_examples (ontology, sinh) | 3402 | 14.1 | 4000 | 598 |
| sentence_kind (spec) | 3119 | 13.0 | 3245 | 126 |
| priority_terms (ontology, sinh) | 1683 | 7.0 | 1801 | 118 |
| history_askback (spec) | 1027 | 4.3 | 1027 | 0 |
| role_context (spec) | 502 | 2.1 | 1200 | 698 |

Dong tool_contracts dai nhat: nhap_kho 846, san_luong 764, danh_muc 752, lich_bao_tri 650,
bao_tri 646. time_examples: 10 vi du dau 1331 + tieu de 19; khoi Contrast 2008 + tieu de 18
(= 2026, 59.5% cua time_examples); 26 ky tu noi. priority_terms: tieu de 201; dong dai nhat
can_doi_vat_tu 273, lich_san_xuat 219, ton_kho 211, bien_ban_kiem_tra 191.

### 1b. Theo luat trong parameters (4027 = 4018 + 9 ky tu noi)

| luat | ky tu | % parameters |
|---|---|---|
| R3.3 chia_theo/dims_mode | 1127 | 28.0 |
| R3.8 thoi_gian | 818 | 20.3 |
| R3.10 phu_dinh chieu | 400 | 9.9 |
| R3.2 nha_may | 388 | 9.6 |
| R3.5 pham_vi/hien_thi | 349 | 8.7 |
| R3.6 phep_tinh | 238 | 5.9 |
| R3.1 chon tool | 213 | 5.3 |
| R3.9 doi_tuong tran | 211 | 5.2 |
| R3.4 follow-up | 180 | 4.5 |
| R3.7 chua_hieu | 94 | 2.3 |

### 1c. Theo luat trong sentence_kind (3119 = 3109 + 10 ky tu noi)

R2.10 1130 (36.2%), R2.1 464, R2.11 418, R2.4 229, R2.2 207, R2.6 189, R2.9 169,
R2.7 85, R2.3 76, R2.5 73, R2.8 69. P2 ghep vao R2.2 (207 -> 390).
## 2. Cho trung lap / lap nghia (da tinh chinh xac bang script tren van ban that)

| # | khoi:dong | chuoi hien tai (rut) | de xuat | tiet kiem | rui ro |
|---|---|---|---|---|---|
| D1 | parameters:R3.4 | "A follow-up changing one thing keeps the table's tool, factory and filters." | Bo cau nay; R2.1 da noi follow-up doi 1 thu cua bang tren man | 76 | Thap: R3.4 van con tham_chieu/thieu |
| D2 | parameters:R3.8 | "..., so the previous turn's period is kept." | Bo cum cuoi; tham_chieu=cau_truoc da ham y giu ky truoc | 39 | Thap |
| D3 | parameters:R3.1 | ": a near tool returns wrong figures" | Bo ly do; luat chon tool van con | 35 | Thap: mat ly do thuyet phuc LLM |
| D4 | parameters:R3.9 | "so the server can ask which; do not drop it..." | Bo "so the server can ask which; " | 29 | Thap: pin test_pr_prompt_build:131-136 chi ghim dau + cuoi luat, khong ghim cum nay |
| D5 | sentence_kind:R2.11 | "look it up and ask back for a missing period" | Bo "and ask back for a missing period"; R3.8 da noi thieu ky thi hoi lai (hard rule 6) | 34 | Thap-trung binh: R2.11 mat nhac hoi lai, nhung R3.8 giu |
| D6 | sentence_kind:R2.10 | "Pronouns and short follow-ups refer to the subject of the earlier turns, so resolve them from HISTORY before considering an ask-back." | Rut thanh "...; resolve them from HISTORY first." | 28 | Thap |
| D7 | sentence_kind:R2.10 | "A missing period is not a reason for `hoi_lai`: leave the time span empty; code keeps the table's period or asks back itself." | Bo "; code keeps the table's period or asks back itself" | 51 | Trung binh: mat ghi chu co-che (code tu hoi lai); LLM co the tuong no phai hoi lai. R3.8 van noi hoi lai khi thieu ky |
| D8 | priority_terms:tieu de | "...and even when it names a period; ..." | Doi thanh "...or names a period; ..." | 14 | Thap; khong thay ghim trong test |
| D9 | tool_contracts:san_luong | "...; dem_serial counts serials and scans by station instead." | Doi thanh "; use dem_serial instead." | 32 | Thap: giu nguyen cum ghim "because san_luong has no station dimension" (test_pr_tool_contracts:302, test_khoan_nhom3:95) |

| D10 | parameters:R3.3 | "For example, asking for the symptom of each line is 'add'." | Bo vi du nay; cung tinh huong da lam vi du chia_theo o dau R3.3 ("detail by `symptom` for each `line`...") | 59 | Trung binh: vi du 'add' duy nhat cho dims_mode trong system (mo_ta dims_mode khong co vi du). Cham ghim dot13_gon:67 (_NEW dims_mode) |
| D11 | time_examples:Contrast | 2 dong ko: "오늘 불량 몇 건이야? 저녁 7시부터 9시까지" (206), "지난주 목요일 생산 실적" (119) | Bo 2 dong; cung phan biet (trong_ngay kem ngay / thu trong tuan) da co o vi + en | 327 (gom 2 ky tu noi) | Trung binh: mat vi du ko cho 2 phan biet nay; dong ko khong_co (60) KHONG bo vi test_ct1411_cungky_prompt:73 ghim no; cap ko thang 9 / 9 thang qua KHONG bo vi test_pr_prompt_build:153-155 ghim |
| D12 | parameters:R3.3 | "Fill `dims_mode` with how the new dimension relates to the previous split: 'add' when it details the previous split, 'replace' when it takes its place, '' when unchanged." | Bo ca cau; mo_ta ticket dims_mode da co y he (xem muc 3C) | 171 | Trung binh-cao: luat chi con trong schema; cham ghim dot13_gon:67 |
| D13 | parameters:R3.2 | "...joined by '+', so each is answered separately (owner rule H62)" | Rut thanh "...joined by '+' (owner rule H62)" | 32 | Thap-trung binh: mat "each is answered separately"; giu duoc ghim test_khoan_nhom4:135 ("joined by '+'" + "owner rule H62" trong parameters) |
| D14 | parameters:R3.6 | "Fill `phep_tinh` only when the user asks for a calculation, using a `phep_tinh.loai` name." | Rut thanh "Fill `phep_tinh`, using a `phep_tinh.loai` name." | 42 | Trung binh: "only when asked" chi con trong mo_ta phep_tinh |
| D15 | parameters:R3.1 | "Choose the tool whose contract describes the object asked about." | Bo cau (chi khi GS dong y, xem muc 3C) | 65 | Cao: mo_ta ticket cong_cu ("Tool for the object asked about.") khong noi tieu chi contract; select mo_ta tool chi o schema du phong (tool_selector.py:3306-3309) |

KHONG dung (da tim thay nhung loai vi ghim hoac rui ro cao):
- R2.10 gop bullet bare-question (test_b16_prompt:108-109 ghim nguyen van 2 chuoi).
- R3.10 gop 2 cau phu_dinh (dot13_gon:71 ghim nguyen van cau most-phrase; gop tiet kiem 45).
- R2.4 "resolve it from HISTORY under R2.10" -> "see R2.10" (26; dot13_gon:80 ghim nguyen van R2.4).
- R3.5 "per stated value" -> "per value" (7; dot13_gon:99 ghim nguyen van R3.5).
- R1.1 bo "Dongjin" (8; dot13_gon:94 ghim nguyen van R1.1). Ba khoan nay la du tru (+41) neu GS dong y sua test.
- R2.1 "serials themselves" (11; dot13_gon:90 ghim); R3.3 "'nhung' for several without a number" (17; dot12:101 ghim).
- bao_tri/lich_bao_tri lap cau resolver filters.equipmentCodes (test_b16:215-217 ghim ca 2 dong).

## 3. Ba phuong an (so da mo phong bang script: ap dung cac khoan len ban sao, cong P1/P2, tinh lai)

### A. Chi gon cau chu (khong doi vi du): D1+D2+D3+D4+D5+D6+D7+D8+D9

- Tiet kiem: system 338 (parameters 179, sentence_kind 113, priority 14, tool_contracts 32).
- Sau khi cong P1/P2: system 24084/24100 (du 16), parameters 4015/4041 (du 26), sentence_kind 3189/3245 (du 56).
- DU, nhung sat nut (system chi du 16). Khuyen dung kem du tru +41 o muc 2 (R2.4/R3.5/R1.1) neu GS dong y sua 3 ghim.
- Test ghim se doi: KHONG co (cac khoan A deu tranh chuoi ghim; budget_chars trong spec khong doi nen cac check `stats==budget` o test_pr_prompt_build:180-186 van dung, chi chars thuc giam; check tong `spec_total_le_24100` van dung.)

### B. A + bo/rut vi du trung lap: A + D10 + D11

- Tiet kiem them: parameters 59 (D10), time_examples 327 (D11). Tong tiet kiem system 724.
- Sau khi cong P1/P2: system 23698/24100 (du 402), parameters 3956/4041 (du 85), sentence_kind 3189/3245 (du 56).
- DU rong. Vi du con lai che: 'add' van co vi du chia_theo symptom/line o dau R3.3; phan biet trong_ngay kem ngay va thu trong tuan van co cap vi/en; cap thang 9 / 9 thang qua van du ca 3 ngon ngu.
- Test ghim se doi: dot13_gon:67 (_NEW dims_mode: mat vi du 'add' trong system — can GS sua ghim hoac giu D10 ra khoi B). D11 khong cham ghim nao tim thay (dong ko khong_co va cap ko thang 9 da loai).

### C. A + chuyen bot sang mo_ta schema (chi cho da co san trong mo_ta): A + D12 + D13 + D14

- Co so: mo_ta ticket (`ontology.yaml` khung.phieu.mo_ta, `describe_ticket_format()` dai 2953 ky tu) da chua: dims_mode (dinh nghia day du 'add'/'replace'/''), nha_may ("joined by '+'"), phep_tinh ("Calculation, only when asked for."). Vi cac cau nay DA co trong mo_ta nen bo khoi system khong lam ticket_format dai them. Luu y kenh: tren Claude, mo_ta nam trong JSON schema (khong tinh vao tran 24100); tren Groq/retry, describe_ticket_format() duoc noi vao system (tool_selector.py:3321-3326, claude_client.py:309-311) — bo khoi system van tiet kiem that vi mo_ta von da o do.
- Tiet kiem them: parameters 245 (D12 171 + D13 32 + D14 42). Tong tiet kiem system 583.
- Sau khi cong P1/P2: system 23839/24100 (du 261), parameters 3770/4041 (du 271), sentence_kind 3189/3245 (du 56).
- DU rong. D15 (+65) KHONG tinh vao C: mo_ta cong_cu qua chung chung, can GS quyet rieng.
- Test ghim se doi: dot13_gon:67 (_NEW dims_mode: mat cau dims_mode trong system). D13/D14 khong cham ghim tim thay.
- KHONG chuyen duoc: R3.3 chia_theo/sap_xep (mo_ta chi noi "only when asked", thieu dieu kien cu the); R2.1 detail (mo_ta detail chi noi dieu kien, khong noi ke thua tool/factory/period).

## 4. Khuyen nghi

- Ngon nhat theo ty le rui ro/du tru: **B** (du 402 system, chi 1 ghim can GS sua neu giu D10; bo D10 thi B van du 343 system nho D11). **C** du 261 va giu vi du, nhung mat dinh nghia dims_mode khoi system (LLM chi doc schema) — chi nen dung neu GS chap nhan dims_mode chi song trong schema.
- **A dung duoc ngay** (khong doi vi du, khong cham ghim) nhung du chi 16 ky tu system — mong manh truoc bat ky them bot nao sau nay; nen kem du tru +41 (R2.4/R3.5/R1.1) neu GS dong y sua ghim.
- Moi phuong an deu can GS duyet van tay prompt moi + cap nhat cac ghim neu o tren truoc khi ap dung; vong nay KHONG sua spec/test/code, KHONG do LLM/MES that (0$).

