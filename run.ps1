param(
    [switch]$Demo,
    [string]$DataDir = (Join-Path $PSScriptRoot 'data')
)
$ErrorActionPreference = 'Stop'
$candidates = @(
    (Join-Path $PSScriptRoot '.venv\Scripts\python.exe'),
    (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'),
    (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'),
    (Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe')
)
$launcher = Get-Command py -ErrorAction SilentlyContinue
if ($launcher) {
    $candidates += $launcher.Source
}
$command = Get-Command python -ErrorAction SilentlyContinue
if ($command -and $command.Source -notlike '*\WindowsApps\*') {
    $candidates += $command.Source
}
$pythonPath = $null
foreach ($candidate in $candidates) {
    if (Test-Path -LiteralPath $candidate) {
        & $candidate -c "import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 11) else 1)" 2>$null
        if ($LASTEXITCODE -eq 0) {
            $pythonPath = $candidate
            break
        }
    }
}
if (-not $pythonPath) {
    throw 'Python 3.11+ with Tkinter is required. Install Python from python.org.'
}
$appArgs = @((Join-Path $PSScriptRoot 'main.py'), '--data-dir', $DataDir)
$pythonDirectory = Split-Path -Parent $pythonPath
if (-not $env:TCL_LIBRARY -and (Test-Path -LiteralPath (Join-Path $pythonDirectory 'tcl/tcl8.6/init.tcl'))) {
    $env:TCL_LIBRARY = Join-Path $pythonDirectory 'tcl/tcl8.6'
    $env:TK_LIBRARY = Join-Path $pythonDirectory 'tcl/tk8.6'
}
if ($Demo) { $appArgs += '--demo' }
& $pythonPath @appArgs
exit $LASTEXITCODE
