# Tool Bid - bộ cài cho Windows 10/11 (không cần quyền quản trị)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Src  = Join-Path $PSScriptRoot 'app'
$Dest = Join-Path $env:LOCALAPPDATA 'ToolBid'
$PlaywrightVersion = '1.63.0'

function Buoc($n, $t) { Write-Host ""; Write-Host "[$n/5] $t" -ForegroundColor Cyan }
function Loi($t) { Write-Host ""; Write-Host "LOI: $t" -ForegroundColor Red; Read-Host "Nhan Enter de dong"; exit 1 }

Write-Host "==============================================" -ForegroundColor White
Write-Host "  TOOL BID - CAI DAT" -ForegroundColor White
Write-Host "  Thu muc cai: $Dest"
Write-Host "==============================================" -ForegroundColor White
if (-not (Test-Path (Join-Path $Src 'toolbid_app.py'))) { Loi "Khong thay thu muc 'app' canh file cai dat. Hay giai nen day du file zip roi chay lai." }

# 1. Python
Buoc 1 "Kiem tra Python"
function Tim-Python {
    $cands = @()
    try { $p = & py -3 -c "import sys; print(sys.executable if sys.version_info >= (3,9) else '')" 2>$null; if ($p) { $cands += $p.Trim() } } catch {}
    foreach ($v in '313','312','311','310') {
        $x = Join-Path $env:LOCALAPPDATA "Programs\Python\Python$v\python.exe"; if (Test-Path $x) { $cands += $x }
        $y = Join-Path $env:ProgramFiles "Python$v\python.exe"; if (Test-Path $y) { $cands += $y }
    }
    return ($cands | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1)
}
$Py = Tim-Python
if (-not $Py) {
    Write-Host "  Chua co Python. Dang cai Python 3.12 (khoang 1-2 phut)..."
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { Loi "May khong co 'winget'. Hay cai Python 3.12 tu https://www.python.org/downloads/ (tick 'Add python.exe to PATH') roi chay lai file nay." }
    winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements | Out-Null
    $Py = Tim-Python
    if (-not $Py) { Loi "Cai Python khong thanh cong. Hay cai tay tu https://www.python.org/downloads/ roi chay lai." }
}
Write-Host "  Python: $Py" -ForegroundColor Green

# 2. Google Chrome
Buoc 2 "Kiem tra Google Chrome"
$ChromePaths = @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe", "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe", "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe")
$Chrome = $ChromePaths | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Chrome) {
    Write-Host "  Chua co Chrome. Dang cai Google Chrome..."
    if (Get-Command winget -ErrorAction SilentlyContinue) { winget install -e --id Google.Chrome --silent --accept-package-agreements --accept-source-agreements | Out-Null }
    $Chrome = $ChromePaths | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $Chrome) { Loi "Chua cai duoc Chrome. Hay cai tu https://www.google.com/chrome/ roi chay lai." }
}
Write-Host "  Chrome: $Chrome" -ForegroundColor Green

# 3. Chép phần mềm
Buoc 3 "Chep phan mem vao $Dest"
New-Item -ItemType Directory -Force -Path $Dest | Out-Null
if (Test-Path (Join-Path $Dest 'app')) { Remove-Item -Recurse -Force (Join-Path $Dest 'app') }
Copy-Item -Recurse -Force $Src (Join-Path $Dest 'app')
Copy-Item -Force (Join-Path $PSScriptRoot 'go_bo.ps1') $Dest -ErrorAction SilentlyContinue

# 4. Môi trường chạy riêng + Playwright
Buoc 4 "Cai thanh phan dieu khien trinh duyet (khoang 1 phut)"
$Venv = Join-Path $Dest 'venv'
if (-not (Test-Path (Join-Path $Venv 'Scripts\python.exe'))) { & $Py -m venv $Venv; if ($LASTEXITCODE) { Loi "Khong tao duoc moi truong Python." } }
$VPy = Join-Path $Venv 'Scripts\python.exe'
& $VPy -m pip install --disable-pip-version-check -q --upgrade pip | Out-Null
& $VPy -m pip install --disable-pip-version-check -q "playwright==$PlaywrightVersion" "cryptography>=42" "openpyxl>=3.1"
if ($LASTEXITCODE) { Loi "Khong cai duoc Playwright. Kiem tra ket noi Internet roi chay lai." }
& $VPy -c "import playwright.sync_api, cryptography, openpyxl; print('  Playwright OK')"

# 5. Lối tắt
Buoc 5 "Tao bieu tuong ngoai man hinh va menu Start"
$W = New-Object -ComObject WScript.Shell
$PyW = Join-Path $Venv 'Scripts\pythonw.exe'
$Icon = Join-Path $Dest 'app\toolbid.ico'
$StartDir = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Tool Bid'
New-Item -ItemType Directory -Force -Path $StartDir | Out-Null
function Tao-LoiTat($path, $script, $desc) {
    $s = $W.CreateShortcut($path)
    $s.TargetPath = $PyW
    $s.Arguments = '"' + (Join-Path $Dest "app\$script") + '"'
    $s.WorkingDirectory = Join-Path $Dest 'app'
    $s.IconLocation = $Icon
    $s.Description = $desc
    $s.Save()
}
$Desktop = [Environment]::GetFolderPath('Desktop')
Tao-LoiTat (Join-Path $Desktop 'Tool Bid.lnk') 'toolbid_app.py' 'Tool Bid - tu dong chao gia truc tuyen'
Tao-LoiTat (Join-Path $StartDir 'Tool Bid.lnk') 'toolbid_app.py' 'Tool Bid - tu dong chao gia truc tuyen'
Tao-LoiTat (Join-Path $StartDir 'Tool Bid - chạy thử (trang giả lập).lnk') 'chay_thu.pyw' 'Lam quen Tool Bid tren trang gia lap'
$u = $W.CreateShortcut((Join-Path $StartDir 'Gỡ bỏ Tool Bid.lnk'))
$u.TargetPath = 'powershell.exe'
$u.Arguments = '-ExecutionPolicy Bypass -File "' + (Join-Path $Dest 'go_bo.ps1') + '"'
$u.Save()

Write-Host ""
Write-Host "==============================================" -ForegroundColor Green
Write-Host "  DA CAI XONG TOOL BID" -ForegroundColor Green
Write-Host "  Mo bang bieu tuong 'Tool Bid' ngoai man hinh."
Write-Host "  Lam quen truoc: menu Start > Tool Bid > Tool Bid - chay thu"
Write-Host "==============================================" -ForegroundColor Green
$ans = Read-Host "Mo Tool Bid ngay bay gio? (C/k)"
if ($ans -ne 'k' -and $ans -ne 'K') { Start-Process -FilePath $PyW -ArgumentList ('"' + (Join-Path $Dest 'app\toolbid_app.py') + '"') -WorkingDirectory (Join-Path $Dest 'app') }
