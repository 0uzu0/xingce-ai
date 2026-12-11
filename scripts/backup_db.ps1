# scripts/backup_db.ps1 鈥?Windows wrapper around scripts/backup_db.py
#
# Daily full backup of backend/data/xingce.db (all user learning data:
# user_answers / wrong_questions / favorites live in the same SQLite file)
# with integrity_check + 14-day retention.
#
# Manual run (from repo root):
#   powershell -ExecutionPolicy Bypass -File scripts\backup_db.ps1
#
# Windows Task Scheduler (daily 03:30), run as the user who owns the repo:
#   schtasks /Create /TN "xingce-ai daily db backup" ^
#     /TR "powershell -ExecutionPolicy Bypass -File D:\deepseek-chat\xingce-ai\scripts\backup_db.ps1" ^
#     /SC DAILY /ST 03:30
# Or GUI: Task Scheduler -> Create Task -> Trigger daily 03:30 ->
#   Action: Start a program -> Program: powershell.exe
#   Arguments: -ExecutionPolicy Bypass -File D:\deepseek-chat\xingce-ai\scripts\backup_db.ps1
#
# Log: output is appended to backend\backups\backup_log.txt by this wrapper.

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot   # ...\xingce-ai
$python   = Join-Path $repoRoot "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = "python" }   # fall back to PATH python

$backupScript = Join-Path $repoRoot "scripts\backup_db.py"
$logDir  = Join-Path $repoRoot "backend\backups"
$logFile = Join-Path $logDir "backup_log.txt"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

$stamp   = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
"[$stamp] backup_db.ps1 start" | Out-File -FilePath $logFile -Append -Encoding utf8

& $python $backupScript --include-config *>> $logFile
$exit = $LASTEXITCODE

"[$stamp] backup_db.py exit=$exit" | Out-File -FilePath $logFile -Append -Encoding utf8
if ($exit -ne 0) {
    # Surface failures for Task Scheduler history / email alerts.
    Write-Error "backup_db.py failed (exit=$exit); see $logFile"
}
exit $exit

