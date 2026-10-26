# Cách làm việc từ giai đoạn 2 (19/09/2026)

Chủ sản phẩm yêu cầu một cơ chế tự chạy: lập kế hoạch → viết mã → kiểm thử → duyệt, cho tới khi hết ROADMAP. Cơ chế nằm trong repo, không cần công cụ ngoài.

## Các mảnh

| Mảnh | Ở đâu | Việc |
|---|---|---|
| Bảng việc | `docs/BACKLOG.md` | Nguồn sự thật: việc nào, trạng thái, xong khi, test |
| 4 agent | `.claude/agents/sun-{planner,coder,tester,reviewer}.md` | Mỗi agent một vai, có ranh giới riêng (planner/reviewer chỉ đọc; tester chỉ sửa `tests/`; coder không deploy/xóa/thêm công nghệ) |
| Vòng làm việc | `.claude/skills/tiep/SKILL.md` | `/tiep` điều phối 4 agent cho một việc, ghi BACKLOG, commit trên nhánh riêng |

## Cách dùng

```
/tiep            # làm việc kế tiếp trong BACKLOG
/tiep B06        # làm đúng việc B06
/tiep het        # làm liên tiếp tới khi hết việc, gặp câu hỏi, hoặc đủ 6 việc
/tiep B09 eval   # cho phép chạy eval (tốn quota Groq) ở bước kiểm thử
/tiep B09 deploy # sau khi eval đạt, được deploy lên 113
```

Muốn chạy dài không cần ngồi canh: `/loop /tiep het` — Claude Code tự gọi lại sau mỗi khoảng nghỉ.

## Điều cơ chế KHÔNG tự làm (dừng và hỏi, gom thành một tin nhắn)
- Xóa dữ liệu hay file ngoài thư mục tạm; đổi gì trên 113 ngoài deploy Sun.
- Thêm thư viện, image, dịch vụ, cổng.
- Gọi Groq/MES quá 20 lượt ngoài eval.
- Sửa nguyên tắc (ROADMAP mục 0).
- Merge vào `main` hay push: mỗi việc xong nằm trên nhánh `sun/<mã việc>`, chủ sản phẩm xem rồi quyết.

## Mỗi việc xong để lại gì
- Mã + test (không tốn quota) chạy được bằng `python tests/run_all.py`.
- Một dòng trong nhật ký BACKLOG: ngày, việc, kết quả test trước/sau.
- Một commit trên nhánh riêng, thông điệp nêu *vì sao*.
- Báo cáo ≤ 15 dòng trong chat.

## Vì sao tách 4 vai thay vì một
Người viết mã tự kiểm thử thì hay chỉ kiểm điều mình nghĩ tới. Tester đọc diff với nhiệm vụ "làm hỏng nó", reviewer đọc với danh sách 8 quy tắc cố định — hai góc nhìn này đã bắt được 3 lỗi thật ngày 19/09 mà eval không thấy.

## Kiểm sau deploy (danh sách tối thiểu)

- Prod chạy đúng commit mới, 0 traceback trong log `sun_backend`.
- Chạy `kiem_bi_mat.sh`.
- **Hỏi thử 1 câu số liệu từ FE MES Production** (thật, bằng token đăng nhập của người hỏi): phải ra số liệu, không ra "cần đăng nhập"; log có đường "có token" và có gọi MES (HOTFIX messToken 26/10: FE gửi sai tên khoá, chỉ thử từ FE thật mới thấy).
