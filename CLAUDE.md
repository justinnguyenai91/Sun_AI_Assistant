# Sun — hướng dẫn cho phiên Claude Code

Sun là chatbox AI cắm vào MES Dongjin (hai nhà máy: TMS = `FAC01`, DJVN = `DJVN1`). Chủ sản phẩm: Tuấn Anh (nói tiếng Việt — trả lời tiếng Việt).

**Đọc trước khi làm bất cứ việc gì:** `docs/CACH-LAM-VIEC.md` (cơ chế `/tiep`), `docs/BACKLOG.md` (bảng việc — nguồn sự thật), `docs/ROADMAP.md` (vì sao), `docs/kho-du-lieu-MES.md` (quy tắc nghiệp vụ của kho — mọi quyết định của chủ sản phẩm nằm ở đây).

## Nơi chạy

Phiên này chạy trên **server 113** dưới user `sun_agent`, trong tmux. Server chạy 24/24 và dùng chung với ~45 container của các dự án khác.

## Kiểm tra truy cập — làm ĐẦU MỖI PHIÊN

Chỉ chủ sản phẩm được dùng phiên Claude này. Đọc `tail -50 /var/log/sun_agent_access.log` (cron 5 phút/lần ghi mọi lần vào user `sun_agent`).
- **Hợp lệ:** `Accepted publickey for sun_agent ... ED25519 SHA256:R0Rirzn/awsPzkMpfqydv3CmJ5VEzGY+xGUKNTUfiNs` (khoá của chủ sản phẩm), các lệnh `sudo` lúc cài đặt trước `2026-09-21T03:41` UTC, và `sudo ... root : PWD=/ ; USER=sun_agent ; ... COMMAND=/usr/share/rustdesk/rustdesk --server` (RustDesk của chủ sản phẩm, xác nhận 22/09 — giữ nguyên), và `sudo: sun_agent : user NOT in sudoers ; PWD=/ ; USER=sun_agent ; ... COMMAND=/usr/share/rustdesk/rustdesk --tray` ngay sau dòng `--server` (RustDesk tự gọi bản tray, bị từ chối — xác nhận 23/09), và `sudo: sun_agent : ... USER=muse_dev ; COMMAND=...` (S2 chạy lệnh dưới quyền `muse_dev` theo `/etc/sudoers.d/sun-muse` = `sun_agent ALL=(muse_dev) NOPASSWD: ALL`, chủ SP cấp 25/10 16:14 UTC để sửa làn Muse — xác nhận 26/10; chỉ `USER=muse_dev`, sudo của sun_agent sang user khác vẫn là đáng ngờ; dưới quyền muse_dev KHÔNG chép khoá, dữ liệu thật, snapshot hay câu trả lời Sun vào vùng muse_dev).
- **Đáng ngờ — báo chủ sản phẩm NGAY, trước khi làm việc khác:** bất kỳ `USER=sun_agent` (sudo), `su`, hoặc `Accepted` với vân tay khoá khác, xảy ra sau mốc trên.

## Quy tắc cứng (chủ sản phẩm đặt, không có ngoại lệ)

1. **Không thêm công nghệ mới** (thư viện, image, dịch vụ, container, cổng, extension Postgres) mà không hỏi trước.
2. **Chỉ đụng container có tên `sun_*`**. Không bao giờ `docker compose up/down` trơn — luôn ghi tên service. Không `docker system prune`, không đụng container/volume/image của dự án khác.
3. **Không xoá** dữ liệu hay file ngoài thư mục tạm do chính mình tạo bằng `tempfile.mkdtemp()`. Đã có sự cố agent xoá nhầm 8 GB khi "dọn dẹp".
4. **Không bao giờ nối vào DB MES đang chạy.** Số hiện tại lấy qua API MES; kho (`sun_dw`) chỉ dùng bản sao ngoại tuyến từ backup.
5. **Số liệu luôn từ dữ liệu**, không bao giờ từ LLM. Thấy số vô lý thì báo đúng số rồi bình luận, không giấu.
6. **Hỏi lại khi thiếu dữ kiện**, không đoán (ví dụ câu hỏi không có mốc thời gian).
7. **Deploy Sun** (container `sun_backend`, `sun_frontend`) được phép khi eval đạt; mọi thay đổi khác trên server phải hỏi.
8. Sửa file có regex bằng Write/Edit, **không** dùng heredoc shell (escape bị biến thành byte điều khiển vô hình).
9. Mỗi việc xong: commit trên nhánh `sun/<mã việc>`, không merge `main`, không push — chủ sản phẩm xem rồi quyết. **Không commit `Backend/.env.docker`** (chứa khoá thật).

## Kiểm thử

`cd Backend && ../.venv/bin/python tests/run_all.py` (tầng 1, không tốn quota Groq). **Phải dùng python của `.venv`** — `python3` hệ thống thiếu `httpx` nên 12 bộ báo HONG giả. `--eval` và `--legacy` tốn quota — chỉ khi được phép.
