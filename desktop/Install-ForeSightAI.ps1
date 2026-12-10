[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath $PSScriptRoot).Path.TrimEnd('\')
$manifestPath = Join-Path $root 'SHA256.json'
$manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
if (-not $manifest) { throw 'The installation manifest is empty.' }

foreach ($entry in $manifest) {
    $file = [IO.Path]::GetFullPath((Join-Path $root $entry.path))
    if (-not $file.StartsWith("$root\", [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The installation manifest includes a path outside the bundle.'
    }
    if (-not (Test-Path -LiteralPath $file -PathType Leaf) -or
        (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $entry.sha256) {
        throw "Bundle verification failed: $($entry.path)"
    }
}

$programs = Join-Path $env:LOCALAPPDATA 'Programs'
$channel = Join-Path $programs 'ForeSightAI'
New-Item -ItemType Directory -Path $channel -Force | Out-Null
$version = (Get-FileHash -LiteralPath $manifestPath -Algorithm SHA256).Hash.Substring(0, 12)
$destination = Join-Path $channel "$version-$([Guid]::NewGuid().ToString('N').Substring(0, 6))"
New-Item -ItemType Directory -Path $destination | Out-Null
foreach ($entry in $manifest) {
    $target = Join-Path $destination $entry.path
    New-Item -ItemType Directory -Path (Split-Path -Parent $target) -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $root $entry.path) -Destination $target
}

$exe = Join-Path $destination 'ForeSightAI.exe'
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'The launcher is missing.' }
$start = Join-Path ([Environment]::GetFolderPath('Programs')) 'ForeSightAI.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($start)
$shortcut.TargetPath = $exe
$shortcut.WorkingDirectory = $destination
$shortcut.Description = 'Local customer impact assessments'
$shortcut.Save()
Write-Output 'Installed ForeSightAI. Open it from the Windows Start menu.'
