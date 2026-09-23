#!/usr/bin/env bash
# ============================================================================
# Setup phía A (Ubuntu, IP tĩnh 113.161.32.179) — điểm neo reverse tunnel.
# Chỉ dùng OpenSSH có sẵn, không cài thêm gì.
#
# Chạy:  sudo bash setup_server_A.sh "<nội dung file tunnel_key.pub từ máy B>"
#
# Kết quả: user 'suntunnel' chỉ được phép mở duy nhất listener
# 2 listener trên docker bridge (19083->FAC01, 19084->DJVN1) — không shell, không lệnh.
# MES production vì thế chỉ container Docker trên A thấy được, internet KHÔNG.
# ============================================================================
set -euo pipefail

PUBKEY="${1:?Thiếu tham số: nội dung public key của máy B}"
TUNNEL_USER="suntunnel"
# Docker bridge IP trên A — container truy cập MES prod qua địa chỉ này.
# (bind vào 172.17.0.1 nên KHÔNG routable từ internet; đổi nếu bridge khác.)
LISTEN_FAC01="172.17.0.1:19083"   # -> B:8082 (FAC01)
LISTEN_DJVN1="172.17.0.1:19084"   # -> B:8083 (DJVN1)

# 1) User chuyên dụng, không shell
if ! id "$TUNNEL_USER" &>/dev/null; then
    useradd -m -s /usr/sbin/nologin "$TUNNEL_USER"
fi

# 2) authorized_keys với khóa bị trói chặt: chỉ được port-forward đúng 1 địa chỉ
SSH_DIR="/home/$TUNNEL_USER/.ssh"
mkdir -p "$SSH_DIR"
cat > "$SSH_DIR/authorized_keys" <<EOF
restrict,port-forwarding,permitlisten="$LISTEN_FAC01",permitlisten="$LISTEN_DJVN1" $PUBKEY
EOF
chown -R "$TUNNEL_USER:$TUNNEL_USER" "$SSH_DIR"
chmod 700 "$SSH_DIR"
chmod 600 "$SSH_DIR/authorized_keys"

# 3) sshd: siết riêng cho user tunnel + cho phép bind địa chỉ chỉ định
SNIPPET="/etc/ssh/sshd_config.d/60-sun-tunnel.conf"
cat > "$SNIPPET" <<'EOF'
Match User suntunnel
    AllowTcpForwarding remote
    GatewayPorts clientspecified
    X11Forwarding no
    AllowAgentForwarding no
    PermitTTY no
    ClientAliveInterval 30
    ClientAliveCountMax 3
EOF

sshd -t && systemctl reload ssh
echo "OK. Container trên A gọi MES prod: FAC01 http://$LISTEN_FAC01 | DJVN1 http://$LISTEN_DJVN1"
