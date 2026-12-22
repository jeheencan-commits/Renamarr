# Renamarr installer for Windows 10 / 11.
# Run it from PowerShell with:
#   powershell -ExecutionPolicy Bypass -File install-windows.ps1
$ErrorActionPreference = "Stop"
$Branch = if ($env:RENAMARR_BRANCH) { $env:RENAMARR_BRANCH } else { "main" }
$Zip = "https://github.com/jeheencan-commits/Renamarr/archive/refs/heads/$Branch.zip"

function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                [Environment]::GetEnvironmentVariable("Path", "User")
}

Write-Host "== 1/4  Installing Python and ffmpeg (this can take a few minutes) =="
if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    winget install --id Python.Python.3.12 -e --silent --accept-package-agreements --accept-source-agreements
}
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    winget install --id Gyan.FFmpeg -e --silent --accept-package-agreements --accept-source-agreements
}
Refresh-Path

Write-Host "== 2/4  Installing Renamarr =="
py -m pip install --user --upgrade pipx
py -m pipx ensurepath
cmd /c "py -m pipx uninstall renamerr >nul 2>&1"   # remove the older "Renamerr" spelling, if installed
# Close Renamarr if it is still running, so the new version is the one you see.
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*pipx*venvs*renam*" -or $_.Name -in @("renamarr.exe", "renamerr.exe") } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
py -m pipx install --force $Zip
Refresh-Path

Write-Host "== 3/4  Adding Renamarr to the Start menu and desktop =="
$Exe = Join-Path $env:USERPROFILE ".local\bin\renamarr.exe"
$Icon = Join-Path $env:USERPROFILE ".local\share\renamarr\renamarr.ico"
New-Item -ItemType Directory -Force -Path (Split-Path $Icon) | Out-Null
try { Invoke-WebRequest "https://raw.githubusercontent.com/jeheencan-commits/Renamarr/$Branch/packaging/windows/renamarr.ico" -OutFile $Icon } catch {}
$Shell = New-Object -ComObject WScript.Shell
foreach ($Old in @([Environment]::GetFolderPath("Programs"), [Environment]::GetFolderPath("Desktop"))) {
    Remove-Item (Join-Path $Old "Renamerr.lnk") -ErrorAction SilentlyContinue
}
foreach ($Folder in @([Environment]::GetFolderPath("Programs"), [Environment]::GetFolderPath("Desktop"))) {
    $Link = $Shell.CreateShortcut((Join-Path $Folder "Renamarr.lnk"))
    $Link.TargetPath = $Exe
    $Link.WorkingDirectory = $env:USERPROFILE
    $Link.Description = "Rename movies, TV shows and audiobooks"
    if (Test-Path $Icon) { $Link.IconLocation = $Icon }
    $Link.Save()
}

Write-Host "== 4/4  Done! =="
& $Exe --version
Write-Host "Double-click 'Renamarr' on your desktop. It opens in your web browser."
Write-Host "A small black window also opens: keep it open while you use Renamarr."
