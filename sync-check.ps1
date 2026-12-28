# Thin wrapper around `python -m repo_tools.sync_check`.
param(
    [switch]$Yes,
    [switch]$Ci,
    [switch]$UvSync,
    [switch]$Autostash
)

$project = $PSScriptRoot
$root = Split-Path $PSScriptRoot -Parent

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Error 'sync-check: uv was not found on PATH'
    exit 2
}

$argsList = @('--root', $root)
if ($Yes) { $argsList += '--yes' }
if ($Ci) { $argsList += '--ci' }
if ($UvSync) { $argsList += '--uv-sync' }
if ($Autostash) { $argsList += '--autostash' }

uv run --project $project python -m repo_tools.sync_check @argsList
exit $LASTEXITCODE
