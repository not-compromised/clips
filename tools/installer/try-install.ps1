# Tries the installer the way a new PC would get it, on a Windows machine with nothing of Clips on it
# (GitHub's Windows runners in CI). Never run it on a PC that uses Clips: it installs, updates and
# uninstalls Clips for this Windows user.
#   1. A copy of Clips from tools/release-clips.ps1 is faked in ~\apps\clips with one note in it.
#   2. Setup.exe for the first version installs silently, and Clips opens with only Windows on PATH.
#   3. The installed clips-cli.exe makes a short from a video with speech in it.
#   4. In the window, Clips downloads the second version. Removing the short's big text remakes it, and
#      Restart now is greyed out until that is done; then Restart now puts the update in and reopens Clips.
#   5. A third version is added to the feed; Clips downloads it, and it goes in when Clips is next opened,
#      straight after closing.
#   6. Uninstalling removes the program and its watcher and backup tasks, and keeps the shorts and the data.
# The window is pressed through Windows UI Automation, as a screen reader would. Screenshots and logs
# go to -Evidence. Any failed check stops it with "FAILED". Runs in PowerShell 7 (pwsh), with vpk.
param(
  [Parameter(Mandatory)][string]$Setup,
  [Parameter(Mandatory)][string]$Feed,
  [Parameter(Mandatory)][string]$Dist,
  [Parameter(Mandatory)][string]$Ffmpeg,
  [Parameter(Mandatory)][string]$Evidence
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing, UIAutomationClient, UIAutomationTypes
Add-Type -Namespace Win -Name User32 -MemberDefinition '[DllImport("user32.dll")] public static extern bool MoveWindow(IntPtr h, int x, int y, int w, int ht, bool repaint);'
New-Item -ItemType Directory -Force $Evidence | Out-Null
$root = Join-Path $env:LOCALAPPDATA 'Clips'
$current = Join-Path $root 'current'
$data = Join-Path $env:LOCALAPPDATA 'Clips data'
$shortsDir = Join-Path $env:USERPROFILE 'Videos\shorts to post'
$log = Join-Path $data 'state\log.txt'
$A = [Windows.Automation.AutomationElement]

function Fail($why) { Copy-Logs; Shot 'failed'; throw "FAILED  $why" }
function Pass($what) { "PASS  $what" | Tee-Object -Append (Join-Path $Evidence 'checks.txt') }
function Copy-Logs {
  if (Test-Path $log) { Copy-Item $log (Join-Path $Evidence 'clips-log.txt') -Force }
  Get-ChildItem $root -Filter '*.log' -ErrorAction SilentlyContinue | Copy-Item -Destination $Evidence -Force
}
function Shot($name) {
  $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
  $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
  $bmp.Save((Join-Path $Evidence "$name.png"))
  $g.Dispose(); $bmp.Dispose()
}
function Wait-Until($seconds, $what, [scriptblock]$test) {
  $until = (Get-Date).AddSeconds($seconds)
  while ((Get-Date) -lt $until) { if (& $test) { return }; Start-Sleep -Seconds 2 }
  Fail "$what (waited $seconds s)"
}
function Window { Get-Process Clips -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1 }
function Fit-Window {
  $b = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
  [void][Win.User32]::MoveWindow((Window).MainWindowHandle, $b.X, $b.Y, $b.Width, $b.Height, $true)
}
function Open-Clips {
  Start-Process (Join-Path $current 'Clips.exe')
  Wait-Until 90 'the Clips window opened' { Window }
  Fit-Window
  Start-Sleep -Seconds 8
}
function Close-Clips {
  Get-Process Clips -ErrorAction SilentlyContinue | ForEach-Object { [void]$_.CloseMainWindow() }
  Wait-Until 60 'Clips closed' { -not (Get-Process Clips -ErrorAction SilentlyContinue) }
}
function Installed-Version { if (Test-Path "$current\sq.version") { ([xml](Get-Content "$current\sq.version")).package.metadata.version } }
function Find($name) {
  $w = Window
  if (-not $w) { return $null }
  $cond = New-Object Windows.Automation.PropertyCondition($A::NameProperty, $name)
  $A::FromHandle($w.MainWindowHandle).FindFirst([Windows.Automation.TreeScope]::Descendants, $cond)
}
function Press($name) {
  $script:found = $null
  Wait-Until 30 "a '$name' button in the window" { $script:found = Find $name; $script:found }
  $script:found.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
}
function Log-Count($text) { if (Test-Path $log) { @(Select-String -Path $log -SimpleMatch $text).Count } else { 0 } }
function Pack($version) {
  $clean = $env:PATH
  $env:PATH = $fullPath
  & $vpk pack --packId Clips --packVersion $version --packTitle Clips --packAuthors Clips --packDir $Dist `
    --mainExe Clips.exe --framework webview2 --outputDir $Feed
  $code = $LASTEXITCODE
  $env:PATH = $clean
  if ($code -ne 0) { Fail "vpk pack $version failed" }
}
function Shorts-Left { @(Get-ChildItem $shortsDir -Filter '*.mp4' -ErrorAction SilentlyContinue).Count }

# 1. The copy tools/release-clips.ps1 would have left on a PC that used Clips before.
$old = Join-Path $env:USERPROFILE 'apps\clips\state'
New-Item -ItemType Directory -Force $old | Out-Null
'{"Abc-123": {"note": "brought over from the old copy"}}' | Set-Content -Encoding utf8 (Join-Path $old 'scores.json')

# A ten-second video of someone talking, for the installed app to make a short from.
$wav = Join-Path $Evidence 'speech.wav'
& "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -Command "Add-Type -AssemblyName System.Speech; `$v = New-Object System.Speech.Synthesis.SpeechSynthesizer; `$v.SetOutputToWaveFile('$wav'); `$v.Speak('No way. Did you see that? That was the cleanest clutch I have ever hit. Clip it, clip it right now.'); `$v.Dispose()"
if (-not (Test-Path $wav)) { Fail 'Windows could not speak the test line' }
$clip = Join-Path $env:TEMP 'installer test clip.mp4'
& $Ffmpeg -v error -y -f lavfi -i 'testsrc2=size=1920x1080:rate=30' -i $wav -shortest -c:v libx264 -pix_fmt yuv420p -c:a aac $clip
if ($LASTEXITCODE -ne 0) { Fail 'could not make the test video' }

# 2. Install with nothing but Windows on PATH: no Python, FFmpeg or yt-dlp to lean on.
$vpk = (Get-Command vpk).Source
$fullPath = $env:PATH
$env:PATH = "$env:SystemRoot\system32;$env:SystemRoot;$env:SystemRoot\System32\WindowsPowerShell\v1.0"
$env:CLIPS_UPDATE_FEED = $Feed
foreach ($t in 'python', 'python3', 'ffmpeg', 'ffprobe', 'yt-dlp') { if (Get-Command $t -CommandType Application -ErrorAction SilentlyContinue) { Fail "$t is still on PATH" } }
Pass 'no Python, FFmpeg or yt-dlp on PATH'
$p = Start-Process $Setup -ArgumentList '--silent' -Wait -PassThru
if ($p.ExitCode -ne 0) { Fail "Setup.exe ended with $($p.ExitCode)" }
if ((Installed-Version) -ne '0.1.0' -or -not (Test-Path "$current\Clips.exe")) { Fail 'Clips 0.1.0 is not installed' }
Pass "Setup.exe installed Clips 0.1.0 in $current"
$lnk = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Clips.lnk'
if (-not (Test-Path $lnk)) { Fail 'no Clips in the Start menu' }
Pass 'Clips is in the Start menu'
if (-not (Test-Path "$current\_internal\bin\ffmpeg.exe")) { Fail 'FFmpeg is not where the T3 task prompts say' }
Pass 'FFmpeg is in _internal\bin, where the T3 task prompts look'
Pack '0.1.1'

# The watcher and daily backup tasks the old copy made, switched off so they never run on this runner.
$task = 'Inviser clip watcher'
$backupTask = 'Inviser clips backup'
& schtasks /create /tn $task /sc minute /mo 15 /tr 'C:\old\pythonw.exe C:\old\shorts.py watch' /f | Out-Null
& schtasks /change /tn $task /disable | Out-Null
& schtasks /create /tn $backupTask /sc hourly /tr 'C:\old\pythonw.exe C:\old\backup.py' /f | Out-Null
& schtasks /change /tn $backupTask /disable | Out-Null
function Task-Xml($name = $task) { [xml]((& schtasks /query /tn $name /xml 2>$null) -join "`n") }
function Task-Runs($name = $task) { $x = Task-Xml $name; "$($x.Task.Actions.Exec.Command) $($x.Task.Actions.Exec.Arguments)".Trim() }
$backupWas = Task-Xml $backupTask

# 3. A short made by the installed program, with its own FFmpeg and the speech model it downloads.
$started = Get-Date
& "$current\clips-cli.exe" make $clip --title 'Installer test' *>&1 | Tee-Object (Join-Path $Evidence 'make.txt')
if ($LASTEXITCODE -ne 0) { Fail "clips-cli.exe make ended with $LASTEXITCODE" }
$made = Get-ChildItem $shortsDir -Filter '*.mp4' -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $made) { Fail "no short in $shortsDir" }
Pass "clips-cli.exe made $($made.Name) in $([int]((Get-Date) - $started).TotalSeconds) s"
& $Ffmpeg -v error -y -ss 4 -i $made.FullName -frames:v 1 (Join-Path $Evidence '01-short-frame.png')

# 4. The window: the old copy's judging, an update downloaded, a remake, and Restart now.
Open-Clips
Shot '02-first-start'
# 0.1.1 comes as a delta: the download runs Update.exe patch to rebuild it, which stops nothing, so
# Clips commands keep working meanwhile (they took it for an update going in and stopped with 75).
$until = (Get-Date).AddSeconds(180); $patching = $null
$updater = Join-Path $root 'Update.exe'
while (-not $patching -and (Get-Date) -lt $until -and (Log-Count 'update 0.1.1 downloaded') -lt 1) {
  $patching = Get-CimInstance Win32_Process -Filter "Name='Update.exe'" | Where-Object { $_.ExecutablePath -eq $updater -and $_.CommandLine -match '\spatch\s' } | Select-Object -First 1
  if (-not $patching) { Start-Sleep -Milliseconds 250 }
}
$overlap = $false
if ($patching) {
  & "$current\clips-cli.exe" make --help *> $null
  $code = $LASTEXITCODE
  $overlap = [bool](Get-CimInstance Win32_Process -Filter "ProcessId=$($patching.ProcessId)" | Where-Object { $_.ExecutablePath -eq $updater })
  if ($code -ne 0) { Fail "clips-cli.exe make --help ended with $code, started while Update.exe patch rebuilt the download" }
}
if ($overlap) { Pass "a Clips command ran while this install's Update.exe patch (pid $($patching.ProcessId)) rebuilt the download, and it was still running after" } else { "SKIP  no Clips command ran wholly inside Update.exe patch" | Tee-Object -Append (Join-Path $Evidence 'checks.txt') }
if (-not (Select-String -Quiet -Path (Join-Path $data 'state\scores.json') -Pattern 'brought over from the old copy')) { Fail 'the old copy''s judging was not brought in' }
if (-not (Test-Path (Join-Path $old 'scores.json'))) { Fail 'the old copy''s judging was moved instead of copied' }
Pass 'the first start copied the old copy''s judging into Clips data and left the old copy'
if ((Task-Runs).Trim('"') -notin "$current\Clips.exe watch", "$current\Clips.exe`" watch") { Fail "the watcher task still runs $(Task-Runs)" }
if ((Task-Xml).Task.Settings.Enabled -ne 'false') { Fail 'pointing the watcher task at the installed Clips switched it on' }
Pass 'the window pointed the old copy''s watcher task at the installed Clips, and it stayed off'
if ((Task-Runs $backupTask).Trim('"') -notin "$current\Clips.exe backup", "$current\Clips.exe`" backup") { Fail "the backup task still runs $(Task-Runs $backupTask)" }
$backupNow = Task-Xml $backupTask
if ($backupNow.Task.Settings.Enabled -ne 'false') { Fail 'pointing the backup task at the installed Clips switched it on' }
if ($backupNow.Task.Triggers.OuterXml -ne $backupWas.Task.Triggers.OuterXml -or $backupNow.Task.Principals.OuterXml -ne $backupWas.Task.Principals.OuterXml) { Fail 'pointing the backup task at the installed Clips changed when or as whom it runs' }
Pass 'the window pointed the old copy''s backup task at the installed Clips, with its times, account and off kept'
$backupLog = Join-Path $data 'state\backup.log'
$b = Start-Process (Join-Path $current 'Clips.exe') -ArgumentList 'backup', '--again', '--to', 'ssh://127.0.0.1:1' -PassThru
$null = $b.Handle  # without it PowerShell may report no exit code
if (-not $b.WaitForExit(180000)) { Fail 'Clips.exe backup did not finish in 3 minutes' }
$last = if (Test-Path $backupLog) { Get-Content -LiteralPath $backupLog -Tail 1 } else { '(no backup.log)' }
Copy-Item $backupLog (Join-Path $Evidence 'backup-log.txt') -ErrorAction SilentlyContinue
if ($b.ExitCode -ne 1 -or $last -notmatch '  NOT BACKED UP  the other PC did not answer') { Fail "Clips.exe backup --again ended with $($b.ExitCode) and wrote '$last' to $backupLog" }
Pass "Clips.exe backup zipped Clips data and asked the other PC over ssh (a port where nothing listens): $last"
Wait-Until 180 'Clips downloaded 0.1.1' { (Log-Count 'update 0.1.1 downloaded') -ge 1 }
Pass 'Clips 0.1.0 downloaded 0.1.1 while open'
$ready = Log-Count 'ready: '
if (-not (Find 'Remove')) {
  $folds = $A::FromHandle((Window).MainWindowHandle).FindAll([Windows.Automation.TreeScope]::Descendants,
    (New-Object Windows.Automation.PropertyCondition($A::IsExpandCollapsePatternAvailableProperty, $true)))
  $more = @($folds) | Where-Object { $_.Current.Name -match '^More' } | Select-Object -First 1
  if (-not $more) { Fail "no More fold in the window (folds: $((@($folds) | ForEach-Object { $_.Current.Name }) -join ' | '))" }
  $more.GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern).Expand()
}
$confirmed = $false
for ($try = 0; $try -lt 5 -and -not $confirmed; $try++) {
  Press 'Remove'
  $until = (Get-Date).AddSeconds(4)
  while ((Get-Date) -lt $until -and -not $confirmed) {
    $yes = Find 'Yes, remove it'
    if ($yes) { $yes.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke(); $confirmed = $true }
    else { Start-Sleep -Milliseconds 300 }
  }
}
if (-not $confirmed) { Fail 'Remove never asked "Yes, remove it"' }
Wait-Until 30 'the window started clips-cli.exe to remake the short' { Get-Process clips-cli -ErrorAction SilentlyContinue }
Pass 'Remove started a remake in clips-cli.exe from the window'
Shot '03-remaking'
Start-Sleep -Seconds 3
Shot '04-restart-waits-while-making'
if (-not (Get-Process clips-cli -ErrorAction SilentlyContinue)) { Fail 'the remake ended before Restart now could be looked at during it' }
$restart = Find 'Restart now'
if (-not $restart -or $restart.Current.IsEnabled) { Fail 'Restart now could be pressed while a short was being made' }
if (-not (Find "Finish the current short before restarting.")) { Fail 'the update row did not say it waits for the short' }
if ((Installed-Version) -ne '0.1.0' -or -not (Window)) { Fail 'Clips updated while a short was being made' }
Pass 'during the remake, Restart now was greyed out and the row said it waits for the short'
Wait-Until 300 'the remake finished' { (Log-Count 'ready: ') -gt $ready -and -not (Get-Process clips-cli -ErrorAction SilentlyContinue) }
Pass 'the remake from the window finished'
Start-Sleep -Seconds 4
Shot '05-update-ready'
$cli = Start-Process "$current\clips-cli.exe" -ArgumentList "make `"$clip`" --title `"Made outside the window`"" -PassThru -WindowStyle Hidden
Wait-Until 30 'a make started outside the window' { Get-Process clips-cli -ErrorAction SilentlyContinue }
Press 'Restart now'
Wait-Until 20 'Restart now said why it waits' { Find "A short is being made or Twitch is being checked. Restart once it's done." }
Shot '05b-restart-waits-for-a-make-outside-the-window'
if ((Installed-Version) -ne '0.1.0' -or -not (Window) -or $cli.HasExited) { Fail 'Restart now updated while a make started outside the window ran' }
Pass 'Restart now waited for a make started outside the window, and said why'
Wait-Until 300 'the make outside the window finished' { $cli.HasExited }
if ($cli.ExitCode -ne 0 -or -not (Test-Path (Join-Path $shortsDir 'Made outside the window.mp4'))) { Fail "the make outside the window ended with $($cli.ExitCode) and no short" }
Pass 'the make outside the window finished its short'
Start-Sleep -Seconds 3
Press 'Restart now'
Wait-Until 120 'Restart now put in 0.1.1' { (Installed-Version) -eq '0.1.1' }
Wait-Until 90 'Clips opened again after Restart now' { Window }
Pass 'Restart now put in 0.1.1 and opened Clips again'
& "$current\clips-cli.exe" make --help *> $null
if ($LASTEXITCODE -ne 0) { Fail "straight after the update, clips-cli.exe still refused to start ($LASTEXITCODE)" }
Pass 'straight after the update, Clips commands start again'
Fit-Window
Start-Sleep -Seconds 8
Wait-Until 30 'the window names the installed version' { Find 'Clips 0.1.1 installed' }
Shot '06-after-restart'
Close-Clips

# 5. A newer version in the feed, downloaded while open and put in the next time Clips opens.
Pack '0.1.2'
Open-Clips
Wait-Until 180 'Clips downloaded 0.1.2' { (Log-Count 'update 0.1.2 downloaded') -ge 1 }
Close-Clips
if ((Installed-Version) -ne '0.1.1') { Fail 'closing Clips changed the version' }
Open-Clips
if ((Installed-Version) -ne '0.1.2' -or (Log-Count 'update 0.1.2 goes in as Clips opens') -lt 1) { Fail 'opening Clips again did not put in 0.1.2' }
Pass 'Clips 0.1.1 downloaded 0.1.2, and opening it again straight after closing put it in and showed the window'
Shot '07-after-update-on-open'
if ((Shorts-Left) -lt 1) { Fail 'the short is gone after the updates' }
if (-not (Select-String -Quiet -Path (Join-Path $data 'state\scores.json') -Pattern 'brought over from the old copy')) { Fail 'the judging is gone after the updates' }
Pass 'the short and the judging are still there after both updates'
Close-Clips

# 6. Uninstalling removes the program and nothing of the person's.
Start-Process (Join-Path $root 'Update.exe') -ArgumentList 'uninstall', '--silent' -Wait | Out-Null
Wait-Until 60 'the program was removed' { -not (Test-Path "$current\Clips.exe") }
if (Test-Path $lnk) { Fail 'the Start menu entry is still there' }
if ((Shorts-Left) -lt 1) { Fail 'uninstalling deleted the short' }
if (-not (Test-Path (Join-Path $data 'state\scores.json'))) { Fail 'uninstalling deleted the judging' }
Pass 'uninstalling removed Clips and kept the shorts and the judging'
& schtasks /query /tn $task 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) { Fail 'the watcher task still points at the uninstalled Clips' }
& schtasks /query /tn $backupTask 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) { Fail 'the backup task still points at the uninstalled Clips' }
Pass 'uninstalling removed the watcher and backup tasks that ran the installed Clips'
Copy-Logs
'ALL PASSED'
exit 0
