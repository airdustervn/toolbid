# Cài Tool Bid, mở lên (kèm node.exe), rồi cài đè, chạy lại và gỡ bỏ trong lúc Tool Bid vẫn đang chạy.
$ErrorActionPreference = 'Stop'
$Goc = Split-Path $PSScriptRoot
$BoCai = (Get-ChildItem "$Goc\dist\ToolBid_Setup_*.exe" | Select-Object -First 1).FullName
$App = "$env:LOCALAPPDATA\Programs\ToolBid"
$env:TOOLBID_NO_UI = '1'; $env:TOOLBID_HEADLESS = '1'; $env:TOOLBID_URL = 'about:blank'
$env:TOOLBID_DATA = "$env:TEMP\toolbid-thu"

function Tien-Trinh { Get-Process ToolBid, node -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$App\*" } }
function Cai($file, $ten) {
    $log = "$env:TEMP\$ten.log"
    $p = Start-Process $file -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/LOG=$log" -PassThru
    if (-not $p.WaitForExit(240000)) { $p.Kill(); Get-Content $log -Tail 30; throw "$ten bị treo" }
    if ($p.ExitCode -ne 0) { Get-Content $log -Tail 30; throw "$ten lỗi, mã $($p.ExitCode)" }
}
function Mo-ToolBid {
    Start-Process "$App\ToolBid.exe"
    $han = (Get-Date).AddSeconds(90); $daMo = $false
    while ((Get-Date) -lt $han) {
        try {
            $s = Invoke-RestMethod http://127.0.0.1:8765/api/state -TimeoutSec 3
            if (-not $daMo) { Invoke-RestMethod http://127.0.0.1:8765/api/browser/open -Method Post -ContentType application/json -Body '{}' -TimeoutSec 20 | Out-Null; $daMo = $true }
            if ($s.browser -eq 'mo') { break }
            if ($s.error) { throw "Tool Bid báo: $($s.error)" }
        } catch [System.Net.Http.HttpRequestException], [System.OperationCanceledException] { }
        Start-Sleep 1
    }
    if ($s.browser -ne 'mo') { throw 'Tool Bid không mở được trình duyệt' }
    $tt = Tien-Trinh
    if (-not ($tt | Where-Object Name -eq 'node')) { throw 'không thấy node.exe của Tool Bid' }
    Write-Host "Tool Bid $($s.version) đang chạy: $(($tt | ForEach-Object { "$($_.Name) [$($_.Description)]" }) -join ', ')"
}

# Hỏng giữa chừng thì tắt các chương trình bài này đã bật, nếu không bước thử sẽ treo theo chúng.
trap { Write-Host "HỎNG: $_"; Tien-Trinh | Stop-Process -Force; if ($nodeNgoai -and -not $nodeNgoai.HasExited) { $nodeNgoai.Kill() }; break }

Cai $BoCai 'cai-moi'
Mo-ToolBid
$nodeNgoai = Start-Process (Get-Command node).Source -ArgumentList '-e', 'setTimeout(()=>{},900000)' -PassThru
Cai $BoCai 'cai-de'
if (Tien-Trinh) { throw 'sau khi cài đè vẫn còn tiến trình cũ' }
if ($nodeNgoai.HasExited) { throw 'bộ cài đã đóng nhầm Node.js khác trên máy' }
Mo-ToolBid
Cai (Get-ChildItem "$App\unins*.exe" | Select-Object -First 1).FullName 'go-bo'
if (Tien-Trinh) { throw 'sau khi gỡ bỏ vẫn còn tiến trình' }
$nodeNgoai.Kill()
# Trình gỡ tự xóa mình sau cùng: chờ xong hẳn để lần thử kế tiếp bắt đầu sạch.
for ($i = 0; $i -lt 60 -and (Test-Path "$App\unins*.exe"); $i++) { Start-Sleep -Milliseconds 500 }
Start-Sleep 2
Write-Host 'Cài đè, chạy lại và gỡ bỏ đều được.'
