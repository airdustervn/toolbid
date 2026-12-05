# Gỡ bỏ Tool Bid. Lịch sử phiên và nhật ký (%APPDATA%\ToolBid) được GIỮ LẠI để đối chiếu.
$Dest = Join-Path $env:LOCALAPPDATA 'ToolBid'
Write-Host "Go bo Tool Bid khoi may nay."
$ans = Read-Host "Ban chac chan? (c/K)"
if ($ans -ne 'c' -and $ans -ne 'C') { exit 0 }
Get-Process pythonw, python -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$Dest*" } | Stop-Process -Force -ErrorAction SilentlyContinue
Remove-Item -Force (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Tool Bid.lnk') -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Tool Bid') -ErrorAction SilentlyContinue
Set-Location $env:TEMP
Remove-Item -Recurse -Force $Dest -ErrorAction SilentlyContinue
Write-Host "Da go bo. Lich su va nhat ky phien van con o: $env:APPDATA\ToolBid" -ForegroundColor Green
Read-Host "Nhan Enter de dong"
