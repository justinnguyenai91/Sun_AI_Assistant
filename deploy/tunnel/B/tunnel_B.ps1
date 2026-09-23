# ============================================================================
# Watchdog tunnel phía B (Windows, MES production, IP động).
# Dùng ssh.exe CÓ SẴN của Windows 10/11 — không cài phần mềm nào.
#
# B chủ động dial ra A và giữ reverse tunnel:
#   A:172.17.0.1:19083 ──► B:127.0.0.1:8082 (FAC01)   A:...:19084 ──► B:...:8083 (DJVN1)
# Đứt mạng / đổi IP → tự nối lại sau 5 giây, vô hạn.
#
# Chuẩn bị (chạy 1 lần trong PowerShell trên B):
#   ssh-keygen -t ed25519 -f C:\SunTunnel\tunnel_key -N '""'
#   -> gửi nội dung C:\SunTunnel\tunnel_key.pub cho phía A (setup_server_A.sh)
# ============================================================================

$KeyFile    = "C:\SunTunnel\tunnel_key"
$ServerA    = "113.161.32.179"
$TunnelUser = "suntunnel"
# 2 nhà máy: A lắng nghe trên docker bridge (không public) -> MES local trên B
$Forwards = @(
    @{ Remote = "172.17.0.1:19083"; Local = "127.0.0.1:8082" }   # FAC01
    @{ Remote = "172.17.0.1:19084"; Local = "127.0.0.1:8083" }   # DJVN1
)
$LogFile    = "C:\SunTunnel\tunnel.log"
$SshErrLog  = "C:\SunTunnel\ssh_err.log"   # stderr cua ssh.exe de rieng, tranh tron encoding

New-Item -ItemType Directory -Force (Split-Path $LogFile) | Out-Null

function Log($msg) {
    $line = "{0} {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
    # -Encoding utf8 co dinh: PS 5.1 mac dinh ghi UTF-16, tron voi output ssh se doc ra "chu Trung"
    Add-Content -Path $LogFile -Value $line -Encoding utf8
    # Giữ log gọn: cắt còn 2000 dòng cuối khi vượt 5000
    if ((Get-Content $LogFile | Measure-Object -Line).Lines -gt 5000) {
        Get-Content $LogFile -Tail 2000 | Set-Content $LogFile
    }
}

Log "=== Sun tunnel watchdog started ==="
while ($true) {
    $rArgs = @()
    foreach ($f in $Forwards) { $rArgs += @("-R", "$($f.Remote):$($f.Local)") }
    Log ("Connecting: " + (($Forwards | ForEach-Object { "$($_.Remote)->$($_.Local)" }) -join ", "))
    # -N: không chạy lệnh; ExitOnForwardFailure: bind fail thì thoát ngay để thử lại;
    # ServerAlive*: phát hiện đứt ngầm trong ~45 giây.
    & ssh.exe -N -T `
        -o ExitOnForwardFailure=yes `
        -o ServerAliveInterval=15 `
        -o ServerAliveCountMax=3 `
        -o ConnectTimeout=10 `
        -o StrictHostKeyChecking=accept-new `
        -i $KeyFile `
        @rArgs `
        "${TunnelUser}@${ServerA}" 2>> $SshErrLog
    Log "Tunnel dropped (exit=$LASTEXITCODE). Reconnecting in 5s..."
    Start-Sleep -Seconds 5
}
