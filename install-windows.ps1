# Renamerr installer for Windows 10 / 11.
# Run it from PowerShell with:
#   powershell -ExecutionPolicy Bypass -File install-windows.ps1
$ErrorActionPreference = "Stop"
$Branch = if ($env:RENAMERR_BRANCH) { $env:RENAMERR_BRANCH } else { "main" }
$Zip = "https://github.com/jeheencan-commits/Renamerr/archive/refs/heads/$Branch.zip"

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

Write-Host "== 2/4  Installing Renamerr =="
py -m pip install --user --upgrade pipx
py -m pipx ensurepath
py -m pipx install --force $Zip
Refresh-Path

Write-Host "== 3/4  Adding Renamerr to the Start menu and desktop =="
$Exe = Join-Path $env:USERPROFILE ".local\bin\renamerr.exe"
$Shell = New-Object -ComObject WScript.Shell
foreach ($Folder in @([Environment]::GetFolderPath("Programs"), [Environment]::GetFolderPath("Desktop"))) {
    $Link = $Shell.CreateShortcut((Join-Path $Folder "Renamerr.lnk"))
    $Link.TargetPath = $Exe
    $Link.WorkingDirectory = $env:USERPROFILE
    $Link.Description = "Rename movies, TV shows and audiobooks"
    $Link.Save()
}

Write-Host "== 4/4  Done! =="
& $Exe --version
Write-Host "Double-click 'Renamerr' on your desktop. It opens in your web browser."
Write-Host "A small black window also opens: keep it open while you use Renamerr."
