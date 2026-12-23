# EXAMPLE ONLY: placeholders in <...>; the real set is kept off the repo.
# ============================================================================
# Đăng ký watchdog thành Scheduled Task trên B: tự chạy khi máy khởi động,
# chạy nền dưới SYSTEM, không cần ai đăng nhập. Chạy 1 lần bằng PowerShell (Admin).
# ============================================================================

$ScriptPath = "<TUNNEL_DIR>\tunnel_B.ps1"
$TaskName   = "SunMesTunnel"

if (-not (Test-Path $ScriptPath)) {
    Write-Error "Chưa có $ScriptPath — copy tunnel_B.ps1 vào đó trước."
    exit 1
}

$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$ScriptPath`""
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit (New-TimeSpan -Days 3650) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
    -Settings $settings -Principal $principal -Force

Start-ScheduledTask -TaskName $TaskName
Write-Host "OK: task '$TaskName' đã chạy và sẽ tự khởi động cùng Windows."
Write-Host "Xem log: <TUNNEL_DIR>\tunnel.log"
