# Reverse tunnel A ← B (chỉ dùng OpenSSH có sẵn, không phần mềm thứ 3)

```
Người dùng ──HTTPS──► A (Ubuntu, 113.161.32.179, IP tĩnh)     B (Windows, MES prod, IP động)
                      ├─ Sun (docker-compose)                          │
                      ├─ MES Test :9082 (local)                        │
                      └─ sshd lắng 172.17.0.1:19083 ◄══ ssh -R ════════┘  (B tự dial ra)
```

- B **chủ động gọi ra** A nên B không cần IP tĩnh, không mở port nào.
- Listener trên A bind vào `172.17.0.1` (docker bridge) → **internet không thấy
  MES production**, chỉ container Sun trên A thấy.
- Đứt mạng/đổi IP: watchdog trên B tự nối lại sau 5 giây; ssh keepalive phát
  hiện đứt ngầm trong ~45 giây.

## Các bước

### 1. Trên B (Windows, PowerShell thường)
```powershell
mkdir C:\SunTunnel
ssh-keygen -t ed25519 -f C:\SunTunnel\tunnel_key -N '""'
Get-Content C:\SunTunnel\tunnel_key.pub   # copy dòng này gửi sang bước 2
```

### 2. Trên A (Ubuntu)
```bash
sudo bash setup_server_A.sh "ssh-ed25519 AAAA... (nội dung tunnel_key.pub)"
```
Script tạo user `suntunnel` **không shell**, khóa chỉ được phép mở đúng 1
listener `172.17.0.1:19083` (option `restrict,port-forwarding,permitlisten`),
kèm snippet sshd `Match User` (không TTY, không agent/X11, keepalive 30s).

### 3. Trên B: copy `tunnel_B.ps1` vào `C:\SunTunnel\`, chạy thử
```powershell
powershell -ExecutionPolicy Bypass -File C:\SunTunnel\tunnel_B.ps1
```
Lần đầu sẽ lưu host key của A (`accept-new`). Kiểm tra từ A:
```bash
curl -s -o /dev/null -w "%{http_code}\n" http://172.17.0.1:19083/api/rest/v1/...   # kỳ vọng 200/401
```

### 4. Trên B: chạy nền vĩnh viễn (PowerShell **Admin**, 1 lần)
```powershell
powershell -ExecutionPolicy Bypass -File install_task_B.ps1
```

### 5. Trỏ Sun vào production (trên A, `.env.docker`)
```
MES_FACTORY_BASE_URLS={"FAC01":"http://113.161.32.179:9082","FAC01_PROD":"http://172.17.0.1:19083"}
```
(Container Docker trên Linux thấy được `172.17.0.1` vì đó là gateway của bridge
mặc định — không cần `host.docker.internal`.)
Cần thêm token tích hợp do MES **production** cấp (token Test không dùng được);
nên xin service account riêng cho Sun — token phiên admin sẽ bị thu hồi khi
admin đăng nhập lại (đã dính 1 lần với MES Test ngày 24/08).

## Vận hành
- Log phía B: `C:\SunTunnel\tunnel.log` (tự cắt gọn).
- Tạm dừng: `Stop-ScheduledTask SunMesTunnel`; gỡ: `Unregister-ScheduledTask SunMesTunnel`.
- Thu hồi quyền của B: trên A xóa dòng trong `/home/suntunnel/.ssh/authorized_keys`.
- Đổi port MES trên B hoặc bridge IP trên A: sửa biến đầu file `tunnel_B.ps1`
  và `LISTEN_ADDR` trong `setup_server_A.sh` (nhớ chạy lại cả hai phía —
  `permitlisten` phải khớp đúng địa chỉ).
