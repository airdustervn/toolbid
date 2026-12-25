# Ký số file .exe bằng chứng chỉ trong secret (nếu có). Không có chứng chỉ thì bỏ qua êm.
param([Parameter(Mandatory=$true)][string]$File)
$ErrorActionPreference = "Stop"
if (-not $env:CODE_SIGN_PFX_BASE64) {
  Write-Host "Chưa cấu hình chứng chỉ ký số (secret CODE_SIGN_PFX_BASE64) - bỏ qua ký số: $File"
  exit 0
}
$pfx = Join-Path $env:RUNNER_TEMP "toolbid_sign.pfx"
[IO.File]::WriteAllBytes($pfx, [Convert]::FromBase64String($env:CODE_SIGN_PFX_BASE64))
$st = Get-Command signtool.exe -ErrorAction SilentlyContinue
if (-not $st) {
  $st = Get-ChildItem "C:\Program Files (x86)\Windows Kits\10\bin\*\x64\signtool.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
}
if (-not $st) { throw "Không tìm thấy signtool.exe" }
& $st sign /f $pfx /p $env:CODE_SIGN_PASSWORD /fd SHA256 `
  /tr http://timestamp.digicert.com /td SHA256 /v $File
if ($LASTEXITCODE -ne 0) { throw "Ký số thất bại: $File" }
Remove-Item $pfx -Force
Write-Host "Đã ký số: $File"
