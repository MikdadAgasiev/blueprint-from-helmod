$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'BFH-Worker-170'
$mods = Join-Path $root 'mods'
$source = Join-Path $env:APPDATA 'Factorio\mods'
if (!(Test-Path "$source\mod-list.json")) {throw 'Factorio mods folder missing'}
if (Get-Process BFH-Worker -ErrorAction SilentlyContinue) {throw 'Close the running BFH Worker before installation'}
if ((Test-Path $root) -and !(Test-Path "$root\bfh-install.txt")) {throw 'Installation folder already occupied'}
New-Item $mods -ItemType Directory -Force | Out-Null
Set-Content "$root\bfh-install.txt" 'BFH Worker 1.4.170'
Copy-Item "$PSScriptRoot\BFH-Worker" $root -Force -Recurse
Copy-Item "$PSScriptRoot\Launch.cmd","$PSScriptRoot\README.txt" $root -Force
Copy-Item "$PSScriptRoot\blueprint-from-helmod_1.4.170.zip" $root -Force
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Factorio - BFH Worker.lnk'))
$shortcut.TargetPath = "$root\Launch.cmd"
$shortcut.WorkingDirectory = $root
$shortcut.IconLocation = "$root\BFH-Worker\BFH-Worker.exe,0"
$shortcut.Save()
Write-Output $root
