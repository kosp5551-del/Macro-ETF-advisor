# Daily job entry point, called by Windows Task Scheduler (task "MacroETF-Daily").
#   -Check : verify the environment only (uv, package import, Claude Code); no analysis.
# This file is ASCII-only on purpose: Windows PowerShell 5.1 misreads UTF-8 scripts without a BOM.
param([switch]$Check)

$ErrorActionPreference = "Continue"
$repo = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $repo "logs"
New-Item -ItemType Directory -Force $logDir | Out-Null
$log = Join-Path $logDir ("daily_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))

# Task Scheduler may start with a short PATH; add the folder that holds uv and claude.
$env:PATH = "$env:USERPROFILE\.local\bin;$env:PATH"
# Python prints UTF-8; make PowerShell decode it as UTF-8 so Korean text in the log is readable.
$env:PYTHONIOENCODING = "utf-8"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Set-Location $repo

"==== $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') start (check=$Check) ====" | Out-File $log -Append -Encoding utf8
if ($Check) {
    (uv --version) 2>&1 | Out-File $log -Append -Encoding utf8
    (claude --version) 2>&1 | Out-File $log -Append -Encoding utf8
    (uv run python -c "import macro_etf.news.daily, macro_etf.config as c; print('import ok:', c.UNIVERSE['GLD'][0])") 2>&1 | Out-File $log -Append -Encoding utf8
} else {
    (uv run python -m macro_etf.news.daily) 2>&1 | Out-File $log -Append -Encoding utf8
}
$code = $LASTEXITCODE
"==== $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') end (exit $code) ====" | Out-File $log -Append -Encoding utf8
exit $code
