# EXAMPLE ONLY: placeholders in <...>; the real set is kept off the repo.
﻿# ============================================================================
# Watchdog tunnel phia B (Windows, may chay MES) -> server A (Sun).
# Dung ssh.exe co san cua Windows 10/11, khong cai them phan mem.
#
#   A:<DOCKER_BRIDGE_IP>:<PORT_FAC01>  --->  B:127.0.0.1:<MES_PORT>  (FAC01 / TMS)
#   A:<DOCKER_BRIDGE_IP>:<PORT_DJVN1>  --->  B:127.0.0.1:<MES_PORT_DJVN1>  (DJVN1)
#
# Chay:  powershell -NoExit -ExecutionPolicy Bypass -File <TUNNEL_DIR>\tunnel_B.ps1
# Chay nen vinh vien: install_task_B.ps1 (PowerShell quyen Admin, 1 lan)
#
# File nay CO CHU KY BOM va khong dau tieng Viet: PowerShell 5.1 doc duoc.
# ============================================================================

$ErrorActionPreference = "Continue"

$KeyFile    = "<TUNNEL_DIR>\tunnel_key"
$ServerA    = "<SERVER_PUBLIC_IP>"
$TunnelUser = "<TUNNEL_USER>"
$Forwards = @(
    @{ Remote = "<DOCKER_BRIDGE_IP>:<PORT_FAC01>"; Local = "127.0.0.1:<MES_PORT>" }   # FAC01 / TMS
    @{ Remote = "<DOCKER_BRIDGE_IP>:<PORT_DJVN1>"; Local = "127.0.0.1:<MES_PORT_DJVN1>" }   # DJVN1
)
$LogFile   = "<TUNNEL_DIR>\tunnel.log"
$SshErrLog = "<TUNNEL_DIR>\ssh_err.log"

New-Item -ItemType Directory -Force (Split-Path $LogFile) | Out-Null

function Log($msg) {
    $line = "{0} {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
    Write-Host $line
    try { Add-Content -Path $LogFile -Value $line -Encoding utf8 } catch { }
    try {
        if ((Get-Content $LogFile | Measure-Object -Line).Lines -gt 5000) {
            Get-Content $LogFile -Tail 2000 | Set-Content $LogFile
        }
    } catch { }
}

# --- kiem tra truoc khi dial -------------------------------------------------
Log "=== Sun tunnel watchdog started ==="
Log ("May nay: " + $env:COMPUTERNAME + " / user " + $env:USERNAME)
Log "Dong cua so nay = mat tunnel. Chay nen vinh vien: install_task_B.ps1"

if (-not (Test-Path $KeyFile)) {
    Log "[LOI] Khong thay khoa $KeyFile. Tao bang:"
    Log "      ssh-keygen -t ed25519 -f <TUNNEL_DIR>\tunnel_key -N '\"\"'"
    Log "      roi gui noi dung tunnel_key.pub cho phia A."
    Read-Host "Nhan Enter de thoat"
    exit 1
}
if (-not (Get-Command ssh.exe -ErrorAction SilentlyContinue)) {
    Log "[LOI] May nay khong co ssh.exe. Cai OpenSSH Client trong Settings > Optional features."
    Read-Host "Nhan Enter de thoat"
    exit 1
}

# Tunnel noi duoc KHONG co nghia la dung duoc: neu may nay khong chay MES thi
# 127.0.0.1:<MES_PORT> khong co ai tra loi, Sun se bao "khong ket noi duoc MES".
function Test-LocalMes {
    $allOk = $true
    foreach ($f in $Forwards) {
        $parts = $f.Local.Split(":")
        $h = $parts[0]; $p = [int]$parts[1]
        $ok = $false
        try {
            $cli = New-Object Net.Sockets.TcpClient
            $ok = $cli.ConnectAsync($h, $p).Wait(3000) -and $cli.Connected
            $cli.Close()
        } catch { $ok = $false }
        if ($ok) {
            Log ("  [OK]  MES o " + $f.Local + " co tra loi -> se mo " + $f.Remote)
        } else {
            $allOk = $false
            Log ("  [LOI] Khong co gi lang nghe o " + $f.Local + " tren may nay.")
        }
    }
    if (-not $allOk) {
        Log "        Tunnel van noi duoc nhung Sun se KHONG lay duoc du lieu."
        Log "        Script nay phai chay TREN MAY CHAY MES, hoac sua bien Forwards"
        Log "        o dau file, tro toi dia chi MES trong mang LAN (vd <MES_LAN_IP>:<MES_PORT>)."
    }
}

# --- vong giu ket noi --------------------------------------------------------
while ($true) {
    Test-LocalMes
    $rArgs = @()
    foreach ($f in $Forwards) { $rArgs += @("-R", ($f.Remote + ":" + $f.Local)) }
    Log ("Dang noi toi " + $ServerA + " ...")
    try {
        & ssh.exe -N -T `
            -o ExitOnForwardFailure=yes `
            -o ServerAliveInterval=15 `
            -o ServerAliveCountMax=3 `
            -o ConnectTimeout=10 `
            -o StrictHostKeyChecking=accept-new `
            -i $KeyFile `
            @rArgs `
            "$TunnelUser@$ServerA" 2>> $SshErrLog
        $code = $LASTEXITCODE
    } catch {
        $code = -1
        Log ("[LOI] ssh.exe khong chay duoc: " + $_.Exception.Message)
    }
    Log ("Tunnel dut (ma thoat=" + $code + "). Xem loi chi tiet o " + $SshErrLog)
    Log "Noi lai sau 5 giay..."
    Start-Sleep -Seconds 5
}
