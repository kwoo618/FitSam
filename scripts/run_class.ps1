# 핏샘 수업 서버 — 학생 기기가 같은 와이파이로 붙을 수 있게 모든 주소에서 받는다.
#
#   powershell -ExecutionPolicy Bypass -File scripts\run_class.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\run_class.ps1 -Port 8000
#   (어느 폴더에서 불러도 된다 — 맨 앞에서 저장소 루트로 옮긴다)
#
# - 교사 PC 자신(127.0.0.1)이 아닌 기기는 학생 경로만 쓸 수 있다. 로봇손 구동 · 승인 ·
#   기록은 교사 PC 에서만 된다 (DECISIONS §67). 혼자 연습할 때는 이 스크립트 대신
#   README 의 `--port 8000` 명령(127.0.0.1 에서만 받음)을 쓴다.
# - 이 스크립트는 방화벽을 건드리지 않는다. 처음 한 번 아래 안내대로 직접 허용한다.
# - DEVICE_MODE 는 바꾸지 않는다. 기본은 mock 이다.
param([int]$Port = 8000)

# 어느 폴더에서 불러도 저장소 루트에서 띄운다 — `.venv`, `server` 패키지, 기본 DB(`station.db`)가 거기 있다.
Set-Location (Join-Path $PSScriptRoot "..")
Write-Host ("저장소 폴더: {0}" -f (Get-Location).Path)

$PY = ".\.venv\Scripts\python.exe"

# 교사 화면이 "학생 기기가 접속할 수 없는 실행" 경고를 끄는 표시 — 이 스크립트로 띄웠다는 뜻 (DECISIONS §80)
$env:FITSAM_CLASS_RUN = "1"

# 학생 접속 주소(QR)의 첫째 — 기본 게이트웨이가 있는 어댑터의 IPv4. 학생 기기와 같은 망일 가능성이 가장 크다.
# 이미 정해 두었으면($env:FITSAM_JOIN_HOST) 그대로 쓴다. 찾지 못하면 서버가 스스로 고른다.
if (-not $env:FITSAM_JOIN_HOST) {
    $gateway = Get-NetIPConfiguration -ErrorAction SilentlyContinue |
        Where-Object { $_.IPv4DefaultGateway -ne $null -and $_.NetAdapter.Status -eq "Up" } |
        Select-Object -First 1
    if ($gateway -and $gateway.IPv4Address) {
        $env:FITSAM_JOIN_HOST = @($gateway.IPv4Address)[0].IPAddress
    }
}
if ($env:FITSAM_JOIN_HOST) { Write-Host ("QR 에 넣을 주소: {0}" -f $env:FITSAM_JOIN_HOST) }

if (-not $env:FITSAM_TEACHER_PASSWORD) {
    Write-Host "주의: FITSAM_TEACHER_PASSWORD 가 없습니다. 교사 PC 에서는 비밀번호 확인 없이 교사로 들어갑니다."
    Write-Host '      정하려면:  $env:FITSAM_TEACHER_PASSWORD = "..."  (이 창에서만 유효)'
}

Write-Host ""
Write-Host "학생 접속 주소 (같은 와이파이):"
Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } |
    ForEach-Object { Write-Host ("  http://{0}:{1}/join" -f $_.IPAddress, $Port) }
Write-Host ""
Write-Host "학생이 접속하지 못하면 - Windows 방화벽에서 $Port 번 포트를 처음 한 번 허용합니다."
Write-Host "  관리자 PowerShell 에서 (직접 실행):"
Write-Host ("    New-NetFirewallRule -DisplayName ""FITSAM {0}"" -Direction Inbound -Protocol TCP -LocalPort {0} -Action Allow -Profile Private" -f $Port)
Write-Host "  와이파이 네트워크 프로필이 '개인(Private)' 이어야 합니다. 학교 와이파이가 기기끼리의 연결을 막으면 휴대용 공유기를 씁니다."
Write-Host ""

& $PY -m uvicorn server.routes:app --host 0.0.0.0 --port $Port
