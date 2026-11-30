# Switch the saved version of the clip program in: the copy the person runs, in ~/apps/clips.
#   powershell -NoProfile -ExecutionPolicy Bypass -File %USERPROFILE%\stream\tools\release-clips.ps1
# Agents work on clips/ in the stream folder. The Start menu's "Clips" and the watcher task run the
# copy in ~/apps/clips, which changes only here, in this order: pick the newest commit, export it,
# run the tests on that export, build a new Python when the packages changed, then copy the code in.
# A failure before the copy leaves the running version as it was; if the copy itself stops partway,
# running the release again finishes it. One release runs at a time for each copy. Its own data stays: state/ (seen clips, log,
# scores), models/ and .venv/ are never copied over, and nothing else should be kept in that folder.
# Every step checks its own exit code: Windows PowerShell would treat any program's error output
# as fatal under 'Stop', even for a question like "is there a watcher task?".
$ErrorActionPreference = 'Continue'
$repo = Split-Path -Parent $PSScriptRoot
$dev = Join-Path $repo 'clips'
$userHome = Split-Path -Parent $repo
$live = Join-Path $userHome 'apps\clips'
$git = 'C:\Program Files\Git\cmd\git.exe'
if (-not (Test-Path $git)) { $git = 'git' }
# One release at a time for each copy: a Windows file lock, released by Windows if a release dies.
New-Item -ItemType Directory -Force (Split-Path $live) | Out-Null
function Stop-Release($why) { "NOT RELEASED  $why"; exit 1 }
$got = $false
for ($i = 0; $i -lt 50 -and -not $got; $i++) {
  try { $held = [IO.File]::Open("$live.release-lock.v2", 'OpenOrCreate', 'ReadWrite', 'None'); $got = $true }
  catch { Start-Sleep -Milliseconds 200 }
}
if (-not $got) { "NOT RELEASED  another release of this copy is running"; exit 1 }

# 1. One commit, fixed now: what is tested is what is installed.
$sha = (& $git -C $repo rev-parse --verify --short HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or -not $sha) { Stop-Release 'git could not name the newest commit' }
$staged = Join-Path $env:TEMP "clips-release-$sha-$PID"
$zip = "$staged.zip"
Remove-Item -Recurse -Force $staged, $zip -ErrorAction SilentlyContinue
& $git -C $repo archive --format=zip -o $zip "${sha}:clips"
if ($LASTEXITCODE -ne 0) { Stop-Release "git could not export $sha" }
try { Expand-Archive $zip $staged -ErrorAction Stop } catch { Stop-Release "could not unpack $sha" }

# 2. The tests, on that export, with the project folder's Python.
& "$dev\.venv\Scripts\python.exe" -B -W ignore::ResourceWarning -m unittest discover -s "$staged\tests"
if ($LASTEXITCODE -ne 0) { Stop-Release "the tests failed on $sha" }

# 3. Its own Python. When the packages change, a new one is built beside the old and swapped in
# whole, so a failed install never touches the one Clips is using.
$py = "$live\.venv\Scripts\python.exe"
$stamp = "$live\.venv\installed-requirements.txt"
if (-not (Test-Path $stamp) -or (Get-FileHash "$staged\requirements.txt").Hash -ne (Get-FileHash $stamp).Hash) {
  $base = ((Get-Content "$dev\.venv\pyvenv.cfg" | Where-Object { $_ -match '^home\s*=' }) -replace '^home\s*=\s*', '').Trim()
  $next = "$live\.venv.new"
  if (Test-Path $next) { Remove-Item -Recurse -Force $next }
  & "$base\python.exe" -m venv $next
  if ($LASTEXITCODE -ne 0) { Remove-Item -Recurse -Force $next -ErrorAction SilentlyContinue; Stop-Release 'could not make a new Python for it; the running version is unchanged' }
  & "$next\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r "$staged\requirements.txt"
  if ($LASTEXITCODE -ne 0) { Remove-Item -Recurse -Force $next -ErrorAction SilentlyContinue; Stop-Release 'installing its Python packages failed; the running version is unchanged' }
  Copy-Item "$staged\requirements.txt" "$next\installed-requirements.txt" -Force
  $old = "$live\.venv.old-$PID"
  try {
    if (Test-Path "$live\.venv") { Rename-Item "$live\.venv" (Split-Path -Leaf $old) -ErrorAction Stop }
    Rename-Item $next '.venv' -ErrorAction Stop
  } catch {
    if ((Test-Path $old) -and -not (Test-Path "$live\.venv")) { Rename-Item $old '.venv' }
    Stop-Release 'Clips is open, so its Python cannot be swapped. Close the Clips window and run this again.'
  }
  Remove-Item -Recurse -Force $old -ErrorAction SilentlyContinue
}

# 4. The speech model and the data, the first time only; the data folder appears only when complete.
if (-not (Test-Path "$live\models") -and (Test-Path "$dev\models")) {
  & robocopy "$dev\models" "$live\models.new" /E /NFL /NDL /NJH /NJS /NP | Out-Null
  if ($LASTEXITCODE -ge 8) { Stop-Release 'copying the speech model failed' }
  try { Rename-Item "$live\models.new" 'models' -ErrorAction Stop } catch { Stop-Release 'could not put the speech model in place' }
}
if (-not (Test-Path "$live\state")) {
  try {
    New-Item -ItemType Directory -Force "$live\state.new" -ErrorAction Stop | Out-Null
    foreach ($f in 'seen.json', 'log.txt', 'drops.json') { if (Test-Path "$dev\state\$f") { Copy-Item "$dev\state\$f" "$live\state.new\$f" -ErrorAction Stop } }
    Rename-Item "$live\state.new" 'state' -ErrorAction Stop
  } catch { Stop-Release "copying the data failed: $($_.Exception.Message)" }
}

# 5. Swap the code in. If this stops partway, running the release again finishes it.
& robocopy $staged $live /MIR /XD .venv models state work __pycache__ /XF RELEASED.txt /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { Stop-Release "copying to $live failed (robocopy $LASTEXITCODE)" }
Remove-Item -Recurse -Force $staged, $zip -ErrorAction SilentlyContinue

# 6. Judging saved by a window still open from before the copy existed: that older code wrote
# clips\scores.json in the project folder. (Its state\ folder holds agents' test judging: never that.)
$oldScores = "$dev\scores.json"
$open = Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' or Name='python.exe'" | Where-Object { $_.ExecutablePath -like "$live\*" -or $_.CommandLine -like "*$live*" }
if ((Test-Path $oldScores) -and $open) { "scores: not brought in from $oldScores while Clips is open; close it and run this again" }
elseif (Test-Path $oldScores) {
  Push-Location $live
  $n = & $py -c "import sys, app; print(app.import_scores(sys.argv[1]))" $oldScores | Select-Object -Last 1
  Pop-Location
  if ($LASTEXITCODE -ne 0) { "RELEASED, BUT  the judging in $oldScores could not be brought in" }
  elseif ([int]$n -gt 0) { "scores: brought in $n from $oldScores" }
}

# 7. The Start menu's "Clips", and the watcher task if it is on, run this copy.
$lnk = Join-Path $userHome 'AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Clips.lnk'
$sc = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$sc.TargetPath = "$live\.venv\Scripts\pythonw.exe"; $sc.Arguments = "`"$live\app.py`""; $sc.WorkingDirectory = $live
$sc.Save()
$task = 'Inviser clip watcher'
& schtasks /query /tn $task 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) {
  & schtasks /change /tn $task /tr "`"$live\.venv\Scripts\pythonw.exe`" `"$live\shorts.py`" watch" | Out-Null
  if ($LASTEXITCODE -ne 0) { "RELEASED, BUT  the watcher task still runs the old copy: schtasks /change failed" }
}
"$sha  $(Get-Date -Format 'yyyy-MM-dd HH:mm')  tests passed" | Add-Content "$live\RELEASED.txt"
"RELEASED  $sha into $live (tests passed on the exported commit). A Clips window that is already open runs the old version until it is closed and opened again from the Start menu."
