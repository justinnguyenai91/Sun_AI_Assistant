# Đợt 12 — tiêu chí chấp nhận AGG-FOLLOW trên đường phiếu SỐNG (GS E602)

Nguồn: KHOAN-E312-AGG-FOLLOW-XOA-V1 (M3). Patch V1 (outbox, 0001 fix `_aggregate_plan` + 0002 E300) đã DỪNG KHI CHẶN, không AP, gốc giữ hai nhánh đọc chữ.

| mục P đợt 12 | ý người dùng | trường phiếu | phần code khi xanh |
|---|---|---|---|
| (a) P-CHIA-THEO-TUNG | "từng / mỗi / each / 마다 <chiều>" = chia theo chiều đó | `chia_theo` (ticket) → `khung.chieu` | bỏ nhánh `_BREAKDOWN_WORD_RE` + `parse_group_by(question)` trong `tool_selector._aggregate_plan` |
| (b) P-TIEP-NOI-DOI-CONG-CU | câu tiếp nối khi đổi công cụ (có/không từ tiếp nối) | `tham_chieu` → `khung.tham_chieu_cau_truoc` | bỏ `is_follow_up(question)` khi có khung |

Tiêu chí chấp nhận (giữ NGUYÊN kỳ vọng hiện tại của `tests/test_1b_ask_back_unclear.py`, trên đường phiếu sống):
- J3d `J_follow_up_other_tool_breakdown_asks` — chủ SP 6314caaa: đổi công cụ, không từ tiếp nối → hỏi lại.
- `J_no_marker_other_tool_asks` — chủ SP 6314caaa.
- J3f `J_breakdown_word_no_missing` — chia theo line → số theo line.
- J2c `J_each_word_breakdown_*` × 4 (vi/en/ko, GS G4 "cho từng line").

Đo: (1) DO đợt 12 câu khác khuôn vi/en/ko chứng minh LLM điền `chia_theo` / `tham_chieu` đúng; (2) 7 ca xanh khi khung là phiếu LLM thật. Khi xanh mới làm lại vòng xoá 2 nhánh (đề sẵn DE-E312-AGG-FOLLOW-XOA.txt, patch V1 làm điểm bắt đầu, KHÔNG đổi 7 kỳ vọng trên).
