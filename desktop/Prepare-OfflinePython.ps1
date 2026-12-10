[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string] $PythonEmbedZip,
    [Parameter(Mandatory)] [string] $Wheelhouse,
    [Parameter(Mandatory)] [string] $LockedRequirements,
    [Parameter(Mandatory)] [string] $Destination,
    [string] $BuilderPython = 'python'
)
$ErrorActionPreference = 'Stop'
if (Test-Path -LiteralPath $Destination) { throw 'Use a new Python staging directory.' }
$assets = [IO.Path]::GetFullPath($Destination)
$zip = (Resolve-Path -LiteralPath $PythonEmbedZip).Path
$wheels = (Resolve-Path -LiteralPath $Wheelhouse).Path
$lock = (Resolve-Path -LiteralPath $LockedRequirements).Path
Expand-Archive -LiteralPath $zip -DestinationPath $assets

if (-not (Test-Path -LiteralPath (Join-Path $assets 'python312._pth'))) {
    throw 'Provide the x64 Python 3.12 embeddable distribution.'
}
$pipArguments = @('-m', 'pip', 'install', '--no-index', '--find-links', $wheels, '--only-binary', ':all:',
                  '--require-hashes', '--target', (Join-Path $assets 'Lib/site-packages'), '-r', $lock)
& $BuilderPython @pipArguments
if ($LASTEXITCODE -ne 0) { throw 'Installing from the offline wheelhouse failed.' }
