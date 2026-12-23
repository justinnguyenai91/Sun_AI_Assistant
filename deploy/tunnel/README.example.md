> EXAMPLE ONLY: placeholders in `<...>`; the real set is kept off the repo.

# Reverse tunnel A ← B (chỉ dùng OpenSSH có sẵn, không phần mềm thứ 3)

```
Người dùng ──HTTPS──► A (Ubuntu, <SERVER_PUBLIC_IP>, IP tĩnh)     B (Windows, MES prod, IP động)
                      ├─ Sun (docker-compose)                          │
                      ├─ MES Test :<SSH_PORT> (local)                        │
                      └─ sshd lắng <DOCKER_BRIDGE_IP>:<PORT_FAC01> ◄══ ssh -R ════════┘  (B tự dial ra)
```

- B **chủ động gọi ra** A nên B không cần IP tĩnh, không mở port nào.
- Listener trên A bind vào `<DOCKER_BRIDGE_IP>` (docker bridge) → **internet không thấy
  MES production**, chỉ container Sun trên A thấy.
- Đứt mạng/đổi IP: watchdog trên B tự nối lại sau 5 giây; ssh keepalive phát
  hiện đứt ngầm trong ~45 giây.

## Các bước

### 1. Trên B (Windows, PowerShell thường)
```powershell
mkdir <TUNNEL_DIR>
ssh-keygen -t ed25519 -f <TUNNEL_DIR>\tunnel_key -N '""'
Get-Content <TUNNEL_DIR>\tunnel_key.pub   # copy dòng này gửi sang bước 2
```

### 2. Trên A (Ubuntu)
```bash
sudo bash setup_server_A.sh "ssh-ed25519 AAAA... (nội dung tunnel_key.pub)"
```
Script tạo user `<TUNNEL_USER>` **không shell**, khóa chỉ được phép mở đúng 1
listener `<DOCKER_BRIDGE_IP>:<PORT_FAC01>` (option `restrict,port-forwarding,permitlisten`),
kèm snippet sshd `Match User` (không TTY, không agent/X11, keepalive 30s).

### 3. Trên B: copy `tunnel_B.ps1` vào `<TUNNEL_DIR>\`, chạy thử
```powershell
powershell -ExecutionPolicy Bypass -File <TUNNEL_DIR>\tunnel_B.ps1
```
Lần đầu sẽ lưu host key của A (`accept-new`). Kiểm tra từ A:
```bash
curl -s -o /dev/null -w "%{http_code}\n" http://<DOCKER_BRIDGE_IP>:<PORT_FAC01>/api/rest/v1/...   # kỳ vọng 200/401
```

### 4. Trên B: chạy nền vĩnh viễn (PowerShell **Admin**, 1 lần)
```powershell
powershell -ExecutionPolicy Bypass -File install_task_B.ps1
```

### 5. Trỏ Sun vào production (trên A, `.env.docker`)
```
MES_FACTORY_BASE_URLS={"FAC01":"http://<SERVER_PUBLIC_IP>:<SSH_PORT>","FAC01_PROD":"http://<DOCKER_BRIDGE_IP>:<PORT_FAC01>"}
```
(Container Docker trên Linux thấy được `<DOCKER_BRIDGE_IP>` vì đó là gateway của bridge
mặc định — không cần `host.docker.internal`.)
Cần thêm token tích hợp do MES **production** cấp (token Test không dùng được);
nên xin service account riêng cho Sun — token phiên admin sẽ bị thu hồi khi
admin đăng nhập lại (đã dính 1 lần với MES Test ngày 24/08).

## Vận hành
- Log phía B: `<TUNNEL_DIR>\tunnel.log` (tự cắt gọn).
- Tạm dừng: `Stop-ScheduledTask SunMesTunnel`; gỡ: `Unregister-ScheduledTask SunMesTunnel`.
- Thu hồi quyền của B: trên A xóa dòng trong `/home/<TUNNEL_USER>/.ssh/authorized_keys`.
- Đổi port MES trên B hoặc bridge IP trên A: sửa biến đầu file `tunnel_B.ps1`
  và `LISTEN_ADDR` trong `setup_server_A.sh` (nhớ chạy lại cả hai phía —
  `permitlisten` phải khớp đúng địa chỉ).
