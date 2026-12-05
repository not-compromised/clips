# Builds the Clips installer: Clips-win-Setup.exe and the update packages, in $Out\releases.
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\installer\build.ps1 -Version 1.0.0
# Needs Python 3.12 with clips\requirements.txt and tools\installer\requirements-build.txt installed,
# and Velopack's vpk (dotnet tool install -g vpk --version 1.2.161). Earlier releases already in
# $Out\releases become the base for smaller (delta) updates.
param(
  [Parameter(Mandatory)][string]$Version,
  [string]$Out = "$PSScriptRoot\out",
  [string]$Python = 'python'
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$here = $PSScriptRoot
$bin = Join-Path $here 'bin'
$cache = Join-Path $Out 'downloads'
New-Item -ItemType Directory -Force $bin, $cache | Out-Null

# FFmpeg and yt-dlp go inside the app, at the versions tested with it, checked by their published SHA-256.
$pinned = @(
  @{ url = 'https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip'
     sha = 'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd' },
  @{ url = 'https://github.com/yt-dlp/yt-dlp/releases/download/2026.11.23/yt-dlp.exe'
     sha = '622ed48023cac1daa52a3bf3a6ac38f03514de214b5f0fa069389fd0f6d17e5c' }
)
foreach ($p in $pinned) {
  $file = Join-Path $cache (Split-Path -Leaf $p.url)
  if (-not (Test-Path $file) -or (Get-FileHash $file -Algorithm SHA256).Hash -ne $p.sha) {
    Invoke-WebRequest $p.url -OutFile $file
  }
  $got = (Get-FileHash $file -Algorithm SHA256).Hash
  if ($got -ne $p.sha) { throw "$(Split-Path -Leaf $file): SHA-256 is $got, expected $($p.sha)" }
}
Copy-Item (Join-Path $cache 'yt-dlp.exe') $bin -Force
$unzipped = Join-Path $cache 'ffmpeg'
Remove-Item -Recurse -Force $unzipped -ErrorAction SilentlyContinue
Expand-Archive (Join-Path $cache 'ffmpeg-9.1-essentials_build.zip') $unzipped
foreach ($exe in 'ffmpeg.exe', 'ffprobe.exe') {
  Copy-Item (Get-ChildItem $unzipped -Recurse -Filter $exe | Select-Object -First 1).FullName $bin -Force
}
Copy-Item (Get-ChildItem $unzipped -Recurse -Filter 'LICENSE' | Select-Object -First 1).FullName (Join-Path $bin 'FFmpeg-LICENSE.txt') -Force

& $Python -m PyInstaller --noconfirm --clean --distpath "$Out\dist" --workpath "$Out\work" "$here\clips.spec"
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }

& vpk pack --packId Clips --packVersion $Version --packTitle Clips --packAuthors 'Clips' `
  --packDir "$Out\dist\Clips" --mainExe Clips.exe --framework webview2 --outputDir "$Out\releases"
if ($LASTEXITCODE -ne 0) { throw 'vpk pack failed' }
"BUILT  Clips $Version in $Out\releases"
