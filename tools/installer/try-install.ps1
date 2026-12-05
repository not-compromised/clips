# Tries the installer the way a new PC would get it, on a Windows machine with nothing of Clips on it
# (GitHub's Windows runners in CI). Never run it on a PC that uses Clips: it installs, updates and
# uninstalls Clips for this Windows user.
#   1. A copy of Clips from tools/release-clips.ps1 is faked in ~\apps\clips with one note in it.
#   2. Setup.exe for the first version installs silently, and Clips opens with only Windows on PATH.
#   3. The installed clips-cli.exe makes a short from a video with speech in it.
#   4. Clips finds the second version in -Feed, downloads it, and puts it in when its window closes.
#   5. Uninstalling removes the program and keeps the shorts and the data.
# Screenshots and logs go to -Evidence. Any failed check stops it with "FAILED". Runs in PowerShell 7 (pwsh).
param(
  [Parameter(Mandatory)][string]$Setup,
  [Parameter(Mandatory)][string]$Feed,
  [Parameter(Mandatory)][string]$NextVersion,
  [Parameter(Mandatory)][string]$Ffmpeg,
  [Parameter(Mandatory)][string]$Evidence
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
New-Item -ItemType Directory -Force $Evidence | Out-Null
$root = Join-Path $env:LOCALAPPDATA 'Clips'
$current = Join-Path $root 'current'
$data = Join-Path $env:LOCALAPPDATA 'Clips data'
$shortsDir = Join-Path $env:USERPROFILE 'Videos\shorts to post'
$log = Join-Path $data 'state\log.txt'

function Fail($why) { Copy-Logs; throw "FAILED  $why" }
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
function Open-Clips {
  Start-Process (Join-Path $current 'Clips.exe')
  Wait-Until 90 'the Clips window opened' { Get-Process Clips -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } }
  Start-Sleep -Seconds 8
}
function Close-Clips {
  Get-Process Clips -ErrorAction SilentlyContinue | ForEach-Object { [void]$_.CloseMainWindow() }
  Wait-Until 60 'Clips closed' { -not (Get-Process Clips -ErrorAction SilentlyContinue) }
}
function Installed-Version { if (Test-Path "$current\sq.version") { ([xml](Get-Content "$current\sq.version")).package.metadata.version } }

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
$env:PATH = "$env:SystemRoot\system32;$env:SystemRoot;$env:SystemRoot\System32\WindowsPowerShell\v1.0"
$env:CLIPS_UPDATE_FEED = $Feed
foreach ($t in 'python', 'python3', 'ffmpeg', 'ffprobe', 'yt-dlp') { if (Get-Command $t -ErrorAction SilentlyContinue) { Fail "$t is still on PATH" } }
Pass 'no Python, FFmpeg or yt-dlp on PATH'
$p = Start-Process $Setup -ArgumentList '--silent' -Wait -PassThru
if ($p.ExitCode -ne 0) { Fail "Setup.exe ended with $($p.ExitCode)" }
$first = Installed-Version
if (-not (Test-Path "$current\Clips.exe")) { Fail 'Clips.exe is not installed' }
Pass "Setup.exe installed Clips $first in $current"
$lnk = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Clips.lnk'
if (-not (Test-Path $lnk)) { Fail 'no Clips in the Start menu' }
Pass 'Clips is in the Start menu'

Open-Clips
Shot '01-first-start'
if (-not (Select-String -Quiet -Path (Join-Path $data 'state\scores.json') -Pattern 'brought over from the old copy')) { Fail 'the old copy''s judging was not brought in' }
if (-not (Test-Path (Join-Path $old 'scores.json'))) { Fail 'the old copy''s judging was moved instead of copied' }
Pass 'the first start copied the old copy''s judging into Clips data and left the old copy'

# 3. A short made by the installed program, with its own FFmpeg and the speech model it downloads.
$started = Get-Date
& "$current\clips-cli.exe" make $clip --title 'Installer test' *>&1 | Tee-Object (Join-Path $Evidence 'make.txt')
if ($LASTEXITCODE -ne 0) { Fail "clips-cli.exe make ended with $LASTEXITCODE" }
$made = Get-ChildItem $shortsDir -Filter '*.mp4' -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $made) { Fail "no short in $shortsDir" }
Pass "made $($made.Name) in $([int]((Get-Date) - $started).TotalSeconds) s"
& $Ffmpeg -v error -y -ss 4 -i $made.FullName -frames:v 1 (Join-Path $Evidence '02-short-frame.png')
Start-Sleep -Seconds 6
Shot '03-short-in-the-window'

# 4. The update: found in the feed, downloaded while the window is open, put in when it closes.
Wait-Until 180 "Clips downloaded $NextVersion" { (Test-Path $log) -and (Select-String -Quiet -Path $log -SimpleMatch "update $NextVersion downloaded") }
Start-Sleep -Seconds 4
Shot '04-update-ready'
Pass "Clips $first downloaded $NextVersion while open"
Close-Clips
Wait-Until 120 "Clips $NextVersion was put in" { (Installed-Version) -eq $NextVersion }
Pass "closing Clips put in $NextVersion"
Open-Clips
Shot '05-after-update'
if (-not (Test-Path $made.FullName)) { Fail 'the short is gone after the update' }
if (-not (Select-String -Quiet -Path (Join-Path $data 'state\scores.json') -Pattern 'brought over from the old copy')) { Fail 'the judging is gone after the update' }
Pass 'the short and the judging are still there after the update'
Close-Clips

# 5. Uninstalling removes the program and nothing of the person's.
$p = Start-Process (Join-Path $root 'Update.exe') -ArgumentList 'uninstall', '--silent' -Wait -PassThru
Wait-Until 60 'the program was removed' { -not (Test-Path "$current\Clips.exe") }
if (Test-Path $lnk) { Fail 'the Start menu entry is still there' }
if (-not (Test-Path $made.FullName)) { Fail 'uninstalling deleted the short' }
if (-not (Test-Path (Join-Path $data 'state\scores.json'))) { Fail 'uninstalling deleted the judging' }
Pass 'uninstalling removed Clips and kept the shorts and the judging'
Copy-Logs
'ALL PASSED'
