[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string] $Assets,
    [Parameter(Mandatory)] [string] $Output,
    [string] $Dotnet = 'dotnet',
    [string] $Version = '0.1.0'
)
$ErrorActionPreference = 'Stop'
if ($Version -notmatch '^[0-9]+\.[0-9]+\.[0-9]+(?:-[a-zA-Z0-9.-]+)?$') {
    throw 'Specify a valid bundle version.'
}

$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$assetsRoot = (Resolve-Path -LiteralPath $Assets).Path
$out = [IO.Path]::GetFullPath($Output)
foreach ($asset in @(
    'python/python.exe', 'python/Lib/site-packages/django', 'postgres/bin/postgres.exe',
    'postgres/bin/pg_ctl.exe', 'postgres/bin/initdb.exe', 'postgres/lib/vector.dll',
    'postgres/share/extension/vector.control', 'llama/llama-server.exe',
    'webview2/msedgewebview2.exe', 'models/qwen3-4b-q4-k-m.gguf',
    'models/all-MiniLM-L6-v2/config.json', 'models/all-MiniLM-L6-v2/model.safetensors',
    'licenses'
)) {
    if (-not (Test-Path -LiteralPath (Join-Path $assetsRoot $asset))) {
        throw "Missing curated offline asset: $asset"
    }
}

New-Item -ItemType Directory -Path $out -Force | Out-Null
$bundleName = "ForeSightAI-Offline-$Version-win-x64"
$bundle = Join-Path $out $bundleName
$archive = "$bundle.zip"
if ((Test-Path -LiteralPath $bundle) -or (Test-Path -LiteralPath $archive)) {
    throw 'The release folder or archive already exists. Choose a new output path or version.'
}

New-Item -ItemType Directory -Path $bundle | Out-Null
$env:DOTNET_CLI_TELEMETRY_OPTOUT = '1'
$env:DOTNET_GENERATE_ASPNET_CERTIFICATE = 'false'
$project = Join-Path $PSScriptRoot 'ForeSightAI.Desktop/ForeSightAI.Desktop.csproj'
$buildArtifacts = Join-Path $out 'dotnet-artifacts'
& $Dotnet publish $project -c Release -r win-x64 --self-contained true --artifacts-path $buildArtifacts -o $bundle
if ($LASTEXITCODE -ne 0) { throw 'Desktop publish failed.' }

foreach ($component in @('python', 'postgres', 'llama', 'webview2', 'models', 'licenses')) {
    Copy-Item -LiteralPath (Join-Path $assetsRoot $component) -Destination $bundle -Recurse
}
$crt = Join-Path $assetsRoot 'crt'
if (Test-Path -LiteralPath $crt -PathType Container) {
    foreach ($target in '.', 'postgres/bin', 'python', 'llama') {
        $destination = Join-Path $bundle $target
        Get-ChildItem -LiteralPath $crt -Filter '*.dll' -File | ForEach-Object {
            if (-not (Test-Path -LiteralPath (Join-Path $destination $_.Name))) {
                Copy-Item -LiteralPath $_.FullName -Destination $destination
            }
        }
    }
}
$app = Join-Path $bundle 'app'
New-Item -ItemType Directory -Path $app, (Join-Path $app 'backend'), (Join-Path $app 'src'), (Join-Path $app 'prompts') | Out-Null
Copy-Item -LiteralPath (Join-Path $repo 'backend/manage.py') -Destination (Join-Path $app 'backend')
Copy-Item -LiteralPath (Join-Path $repo 'backend/foreSightAI') -Destination (Join-Path $app 'backend') -Recurse
Copy-Item -LiteralPath (Join-Path $repo 'src/foresightai') -Destination (Join-Path $app 'src') -Recurse
Copy-Item -LiteralPath (Join-Path $repo 'prompts/feature_extraction') -Destination (Join-Path $app 'prompts') -Recurse
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'README.md') -Destination (Join-Path $bundle 'OFFLINE-README.md')
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'Install-ForeSightAI.ps1') -Destination $bundle

$embedded = Join-Path $bundle 'python'
$pathFile = Join-Path $embedded 'python312._pth'
if (-not (Test-Path -LiteralPath $pathFile)) { throw 'Provide the Python 3.12 x64 embeddable distribution.' }
@('python312.zip', '.', 'Lib/site-packages', '../app/backend', '../app/src', 'import site') |
    Set-Content -LiteralPath $pathFile -Encoding ascii

& (Join-Path $embedded 'python.exe') -B (Join-Path $PSScriptRoot 'Archive-OfflineBundle.py') $bundle $archive
if ($LASTEXITCODE -ne 0) { throw 'Creating the verified ZIP archive failed.' }
