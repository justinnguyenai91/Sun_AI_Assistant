# DUYET-PROMPT-DOT11-13 — Gói duyệt ứng viên prompt dot 11+12+13 trên ứng viên deploy dot 10

- Gốc chồng: `dc94d3fe7d57` (ws commit `6615389`). Ứng viên deploy dot 10: `653993d9`.
- Vòng: KHOAN-E616-PROMPT-GOP-11-13-V1 (M4, vòng 1). 0$, không DO/LLM/MES thật, không thêm luật mới.
- Trạng thái: ỨNG VIÊN, chưa duyệt. Chỉ có hiệu lực khi giám sát duyệt vân tay.

## (a) Bảng mốc

| Mốc | spec (sections, ký tự) | system prompt (ký tự) | legacy khung+thời gian (ký tự) | legacy mặc định | vân tay |
|---|---|---|---|---|---|
| 653993d9 (dot 10, trước chồng) | không đo được — object không có trong ws này (repo chỉ có 1 commit); S2 điền | — | — | — | S2 tính |
| +dot11 spec (SPEC-SUA, base c11bd15) | 24551 → 23753 | ≈23759 | — | — | 090ab3de2d76 → 73e8a2e4522c |
| +dot12 (P-DOT12, base c0c0853) | 23289 → 23559 | ≈23565 | — | — | 10b66aa07c7e → 7866e38a539c |
| +dot13 V1 (GON-DOT13-V1, base 4931c599) | 23559 → 23074 → 23830 | 23830 | — | — | → e103fa9f7d80 |
| +dot13 V2 (GON-DOT13-V2) | 23824 → 24066 | 23830 → 24072 | — | — | e103fa9f7d80 → 5eff97bff43e |
| +legacy (DOT11-LEGACY M3, base 53c219beb15a) | — | — | 11865 → 11331 | sha e01f2cd8… | — |
| Gốc chồng dc94d3fe7d57 (đo tại ws, 18/11) | 24066 | 24072 | 11331 | 5691, sha e01f2cd8… | sha12 hệ thống 5eff97bff43e; vân tay GS do S2 cung cấp: 3909b54aef2c |

Ghi chú: mỗi bước “trước” là base riêng của vòng đó (các base khác nhau), không phải “sau” của bước trước — S2 chồng patch từ các base khác nhau nên không có dãy tích lũy đo trực tiếp được; chỉ mốc cuối (gốc chồng) đo trực tiếp tại ws này. “System ≈ sections + 6” cho các bước chỉ có số sections. Vân tay: `~/giam_sat` không đọc được từ máy này nên ghi cách tính — sha256(`build_system_prompt()`)[:12] = `5eff97bff43e` (trùng vân tay cuối vòng GON-DOT13-V2); S2 tính vân tay GS (3909b54aef2c).

## (b) Bảng luật theo dot (18 câu + 4206 + legacy)

Nội dung 1 dòng = câu đầu nguyên văn của luật trong `prompt_spec.yaml` hiện tại. Ca bảo vệ lấy nguyên từ XONG các vòng. R3.6/R3.7/R3.9/R3.10 + 4206: cho biến thể M2 `m2_dot13.yaml` (E616).

| id | dot | 1 dòng nội dung | ca bảo vệ |
|---|---|---|---|
| R1.1 | dot11 + dot13 V1 | You read one message from a user of Sun, the Dongjin MES data assistant, from staff of two factories, TMS and DJVN, writing in Vietnamese, Korean or English. | fixtures/hoi_quy_chat_that.yaml:b56b919eb32f4eb7 (vi, TMS, du_lieu/dem_serial) |
| R1.2 | dot11 + dot13 V1 | Your output decides how Sun handles this turn: its kind (`loai_cau`), which data tool runs (`cong_cu`), and the user's own words for period, factory, objects and scope. | cùng ca trên (kỳ vọng loại du_lieu + công cụ dem_serial) |
| R1.3 | dot11 + dot13 V2 (trả) | Copy every span exactly as the user typed it: same characters, no translation, no normalisation, codes digit for digit. | trả nguyên văn từ 4812d243 (+12) |
| R2.1 | dot13 V1 + dot13 V2 (4206) | `du_lieu`: the user wants figures a tool describes. | cùng ca R1.1 (câu mới muốn số liệu tool mô tả) |
| R2.1-4206 | dot13 V2 | After a serial count, a follow-up asking for the serials themselves ('xem tung serial', 'list them', '목록') still asks for data: same tool, factory and period, with `detail` true. (179 ký tự) | cho biến thể M2 m2_dot13.yaml (E616) |
| R2.2 | dot11 + dot13 V2 (trả) | `ve_ket_qua`: a question or request about the answer just shown: explain it, translate it, present or chart it differently, or compute a share or difference on it. | trả (+11) |
| R2.4 | dot13 V2 (trả) | `chao_hoi`: greetings, thanks, acknowledgements, and bare numbers, emoji or other symbols that carry no request. | trả (+10) |
| R2.5 | dot13 V2 (trả) | `gop_y`: praise, complaint or emotion about Sun with no request attached. | trả (+4) |
| R2.6 | dot13 V2 (trả) | `khai_niem`: what a term or metric means, or how two terms differ, or what a named code does. | trả (+3) |
| R2.7 | dot13 V2 (trả) | `ngoai_pham_vi`: a request no tool describes that is not about the MES or Sun either. | trả (+7) |
| R2.8 | dot13 V2 (trả) | `khai_bao`: the user states their own role or area of responsibility. | trả (+4) |
| R2.9 | dot13 V2 (trả) | `lenh_nguong`: the user sets, or describes, an alert threshold. | trả (+12) |
| R3.1 | dot13 V1 | Choose the tool whose contract describes the object asked about. | test_b12_vet_v6.py:bct-SR12-B163 ('line nao' -> danh_muc, khong dem_serial) |
| R3.3 | dot11 (depth+P04) + dot12 (+chia_theo, P-TOPN) + dot13 V1 | Fill `chia_theo` only when the user asks to split, rank or compare by it, using the tool's allowed dimensions. | bien_the/s2_dot10_e593.yaml:v_d10_fac_vi ('theo tung line', group_by [line]) |
| R3.4 | dot11 + dot13 V1 | A follow-up changing one thing keeps the table's tool, factory and filters. | test_b12_vet_v6.py:bct-SR10-B159 (follow-up giữ dem_serial, tham_chieu cau_truoc) |
| R3.6 | dot11 + dot13 V1 | Fill `phep_tinh` only when the user asks for a calculation, using a `phep_tinh.loai` name. | test_b65_3e.py:194 ('giam bao nhieu?' phep_tinh chenh_lech); cho biến thể M2 m2_dot13.yaml (E616) |
| R3.7 | dot11 + dot13 V1 | Put anything you cannot map (an unknown phrase or object) in `chua_hieu` with its exact words. | test_1b_ask_back_unclear.py:238 (chua_hieu 'hello' nguyên văn); cho biến thể M2 m2_dot13.yaml (E616) |
| R3.9 | dot13 V1 | A bare object-type word with no name or code is still an object: keep it in doi_tuong as {loai: its type, nguyen_van: as typed}, so the server can ask which; do not drop it or treat the question as factory-wide. | test_1b_ask_back_unclear.py:364 (doi_tuong {may,'mot may'} không tên/mã -> hỏi lại máy); cho biến thể M2 m2_dot13.yaml (E616) |
| R3.10 | dot11 + dot13 V1 | A negated direction phrase ('not low' style, in any language) means the opposite direction: fill `sap_xep.chieu` with it. | test_e312_sap_xep_llm.py:52 ('not high' -> chiều tăng); cho biến thể M2 m2_dot13.yaml (E616) |
| P02 (legacy) | dot11-legacy M3 | EN sentence for pham_vi.loai_kiem_tra for bien_ban_kiem_tra + ontology cong_cu += bien_ban_kiem_tra (+150: 132 câu + 18 DANH MUC). | test_e312_p_dot11_legacy 23 ca (DAT 0/23) |
| P13 (legacy) | dot11-legacy M3 | EN sentence splitting a line+tram span into 2 objects, at L580 (+141). | cùng bộ 23 ca |
| P03 (ontology) | dot11-legacy M3 | ontology takt_time synonyms += 'tact' (+4, không vào prompt). | cùng bộ 23 ca (đột biến: bỏ synonym -> 1 SAI) |

Ngoài bảng: R1.4 đã xóa ở dot11; R2.10/R3.2/R3.8 giữ nguyên vòng 1; P07/P08/P09 không thêm (trường đã bỏ); dims_mode / phu_dinh / loss_count / P-PHAM-VI chờ ở mục (d).

## (c) Delta ngân sách riêng (E614(2)/E616)

- parameters: 3539 → 4027 (→ 4041 nếu trả R3.7/R3.9 — không trả, giữ 4027).
- TOP_FIELDS (test_ticket_schema): 17 → 19 (V1: +dims_mode → 18; V2: +detail → 19).
- schema: 8252 → 8289 ký tự; DESC 2925 → 2941; 18 → 19 trường.
- Khác (đo tại gốc chồng): sentence_kind 3119 / 3245; role_context 502 / 1200; history_askback 1027 / 1027; sections 24066 / 24100; system 24072.
- Không vượt trần nào (spec ≤ 24100, parameters ≤ 4041, legacy giữ 11331).

## (d) Phụ thuộc code ngoài prompt (ghi rõ, không sửa)

- 'detail' (4206, R2.1): cần `ticket_adapter._build_args` copy ticket detail → args (M1, chưa có); `tools.yaml` common_args không có detail; `hieu_cau.py:510` (_args) đọc được detail khi có trong args.
- dims_mode: cần wiring qua ticket_adapter (M1, chưa có); mô tả đã có trong schema.
- loss_count: ontology không có loss_count; cần thêm metric + mô tả (M3).
- phep_tinh.phu_dinh: cần mô tả + cập nhật test DOT11 (mô tả đề xuất nguyên văn đã ghi trong CAN-S2 vòng DOT12).
- P-PHAM-VI, P07–P09: hết ngân sách parameters (không thêm).

## Kiểm gộp (gốc chồng dc94d3fe7d57, đo 18/11, 0$)

- dot11_spec DAT 0/45; dot12 DAT 0/34; dot13_gon DAT 0/51; pr_prompt_build DAT 0/97; pr_prompt_lint DAT 0/12; ticket_schema DAT 0/37 (schema 8289, DESC 2941); b16 HONG 12/57 (12 SAI y hệt các vòng trước); vet_v3 5/16, vet_v4 4/42, vet_v5 0/16, vet_v9 1/13, vet_v10 0/23, vet_v11 5/16, vet_v13 5/17, vet_v14 0/55; b12b_b_tester 1/91; dot11_legacy DAT 0/23.
- E300 (commit riêng 9c5b228): test_xacnhan_ngan HONG 6/39 → DAT 0/39 (re-pin NEW_ACK theo R2.10 sau SPEC-SUA, BASE_SPEC_LEN 20399 → 23697, BASE_SPEC_SHA256, LEGACY_HASH bb1f7eb8 → e01f2cd8).
- Lệch còn lại — CAN-S2, không sửa luật: vet_v6 crash NameError ở app/columns.py:244 (`_korean_column_labels` không định nghĩa ở đâu trong Backend; chồng không chạm columns.py nên có sẵn trên 653993d9); hieu_cau_thoi_gian HONG 10/26 (5 ghim tat/bong cũ + 1 bat + 4 v3 HoiLai, thuộc M1; ghim gốc đã cũ từ base vòng M3); 653993d9 không có trong ws nên cột trước-chồng lấy từ số liệu từng vòng đã ghi trong XONG/BAO-CAO.
