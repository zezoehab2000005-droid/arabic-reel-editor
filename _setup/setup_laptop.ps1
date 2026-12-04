# Locanda Reels: set up a new Windows machine (laptop) from the USB copy.
# Run through SETUP_LAPTOP.bat. Safe to run again: every step checks first.
param([switch]$Check, [switch]$NoAppShortcut, [string]$OfflineKit = "")   # -Check: only report, change nothing; -NoAppShortcut: Premiere panel only (no Desktop icon)
# -OfflineKit: the offline-kit folder somewhere else (the installer passes the one next to Setup.exe on the USB)

$ErrorActionPreference = "Continue"
$Kit   = Split-Path -Parent $PSScriptRoot                 # ...\LOCANDA REELS
$Prod  = Split-Path -Parent $Kit                          # ...\LOCANDA PRODUCTION (where you copied it)
$Ws    = Join-Path $Prod "AI EDIT"
$Link  = Join-Path $env:USERPROFILE ".claude\skills\locanda-reel-editor"
$Off   = Join-Path $Prod "offline-kit"                    # installers, wheels, whisper-models, hyperframes-cache
if ($OfflineKit -and (Test-Path -LiteralPath $OfflineKit)) { $Off = (Resolve-Path -LiteralPath $OfflineKit).Path }
Write-Host "Offline kit: $Off $(if (Test-Path $Off) { '(found)' } else { '(none: downloads from the internet)' })"
$Model = Join-Path $Off "whisper-models"
$HfHub = Join-Path $env:USERPROFILE ".cache\huggingface\hub"

function Step($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }
function Ok($t)   { Write-Host "   OK  $t" -ForegroundColor Green }
function Todo($t) { Write-Host "   --  $t" -ForegroundColor Yellow }
function Has($c)  { [bool](Get-Command $c -ErrorAction SilentlyContinue) }
function Refresh-Path { $env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User") }

Write-Host "Locanda Reels setup" -ForegroundColor Cyan
Write-Host "Program:   $Kit"
Write-Host "Workspace: $Ws"
if ($Check) { Write-Host "(check only: nothing will be changed)" -ForegroundColor Yellow }

# 1. Programs: Python 3.12, Node.js, ffmpeg. Offline from ..\offline-kit\installers first, winget only as a fallback.
Step "1. Python, Node.js, ffmpeg"
$Inst = Join-Path $Off "installers"
function Add-UserPath($dir) {
    $u = [Environment]::GetEnvironmentVariable("Path", "User")
    if (-not ($u -split ";" | Where-Object { $_ -eq $dir })) { [Environment]::SetEnvironmentVariable("Path", ($u.TrimEnd(";") + ";" + $dir), "User") }
    Refresh-Path
}
# Python. $Py = the full path of the python.exe everything below uses. A fresh Windows has a fake "python" (the Microsoft Store
# stub in WindowsApps) that only opens the Store, so a bare `python` on PATH is not trusted.
$PkgTest = "import faster_whisper, cv2, numpy, PIL, playwright, webview"
function Real-Python {
    foreach ($c in @(Get-Command python -All -ErrorAction SilentlyContinue)) {
        if ($c.Source -like "*\WindowsApps\*") { continue }
        & $c.Source -c "import sys" 2>$null; if ($LASTEXITCODE -eq 0) { return $c.Source }
    }
    $p = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"; if (Test-Path $p) { return $p }
    return $null
}
$Py = Real-Python
$pyk = Join-Path $Off "python312"         # whole Python folder copied from the owner's PC (every package already inside)
$pkgOk = $false; if ($Py) { & $Py -c $PkgTest 2>$null; $pkgOk = ($LASTEXITCODE -eq 0) }
if ($Py -and $pkgOk) { Ok "python + packages found: $Py" }
elseif ($Check) { Todo "python or its packages missing (will copy from offline-kit\python312, else install)" }
elseif (Test-Path (Join-Path $pyk "python.exe")) {
    # no python, or one without the packages: our own Python 3.12 with everything inside (it does not touch another Python)
    $dst = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312"
    if ($Py -and ((Split-Path $Py) -eq $dst)) { $dst = Join-Path $env:LOCALAPPDATA "Programs\LocandaPython312" }   # never overwrite their own 3.12
    Write-Host "   copying Python 3.12 (with every package) from offline-kit (a few minutes) ..."
    robocopy $pyk $dst /E /R:1 /W:1 /NFL /NDL /NP /MT:8 | Out-Null
    Add-UserPath $dst; Add-UserPath (Join-Path $dst "Scripts")
    $Py = Join-Path $dst "python.exe"
    if (Test-Path $Py) { Ok "python copied: $Py" } else { Todo "python copy failed" }
}
elseif (-not $Py) {
    $exe = Get-ChildItem $Inst -Filter "python-3.12*-amd64.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($exe) { Write-Host "   installing $($exe.Name) ..."; Start-Process $exe.FullName -ArgumentList "/quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_tcltk=1 Include_pip=1" -Wait }
    else { winget install --id Python.Python.3.12 -e --accept-package-agreements --accept-source-agreements --silent }
    Refresh-Path; $Py = Real-Python
    if ($Py) { Ok "python installed: $Py" } else { Todo "python installed but not found yet. Close this window and run SETUP_LAPTOP.bat again." }
}
else { Ok "python found: $Py (packages come in step 2)" }
function Has-Py { [bool]($Py -and (Test-Path $Py)) }
# Node.js
if (Has node) { Ok "node found" }
elseif ($Check) { Todo "node missing (will install from installers\ or winget)" }
else {
    $msi = Get-ChildItem $Inst -Filter "node-v*-x64.msi" -ErrorAction SilentlyContinue | Select-Object -First 1
    $ndk = Join-Path $Off "nodejs"        # Node folder copied by COPY_TO_USB
    if (Test-Path (Join-Path $ndk "node.exe")) {
        $dst = Join-Path $env:LOCALAPPDATA "Programs\nodejs"
        Write-Host "   copying Node.js from offline-kit ..."
        robocopy $ndk $dst /E /R:1 /W:1 /NFL /NDL /NP /MT:8 | Out-Null
        Add-UserPath $dst; Add-UserPath (Join-Path $env:APPDATA "npm")
    }
    elseif ($msi) { Write-Host "   installing $($msi.Name) (Windows may ask for permission) ..."; Start-Process msiexec.exe -ArgumentList "/i `"$($msi.FullName)`" /passive" -Wait }
    else { winget install --id OpenJS.NodeJS.LTS -e --accept-package-agreements --accept-source-agreements --silent }
    Refresh-Path
    if (Has node) { Ok "node installed" } else { Todo "node installed but not on PATH yet. Close this window and run SETUP_LAPTOP.bat again." }
}
# ffmpeg (two exe files, no installer)
if (Has ffmpeg) { Ok "ffmpeg found" }
elseif ($Check) { Todo "ffmpeg missing (will copy from installers\ffmpeg or winget)" }
else {
    $src = Join-Path $Inst "ffmpeg"
    if (Test-Path (Join-Path $src "ffmpeg.exe")) {
        $dst = Join-Path $env:LOCALAPPDATA "Programs\ffmpeg\bin"
        New-Item -ItemType Directory -Force $dst | Out-Null
        Copy-Item (Join-Path $src "*.exe") $dst -Force
        Add-UserPath $dst
    } else { winget install --id Gyan.FFmpeg -e --accept-package-agreements --accept-source-agreements --silent; Refresh-Path }
    if (Has ffmpeg) { Ok "ffmpeg installed" } else { Todo "ffmpeg not on PATH yet. Close this window and run SETUP_LAPTOP.bat again." }
}
if (Has node) { $nv = (node --version).TrimStart("v").Split(".")[0]; if ([int]$nv -lt 22) { Todo "Node $nv is too old: needs 22+ (winget upgrade OpenJS.NodeJS)" } }

# 2. Python packages (+ CUDA libraries only with an NVIDIA GPU)
Step "2. Python packages"
$gpu = $false
if (Has nvidia-smi) { $gpu = $true; Ok "NVIDIA GPU found: GPU transcription + NVENC" } else { Todo "no NVIDIA GPU: everything works on CPU (transcription and render are slower)" }
if (Has-Py) {
    & $Py -c $PkgTest 2>$null
    if ($LASTEXITCODE -eq 0) { Ok "packages already present (copied with Python): nothing to download" }
    elseif ($Check) { Todo "packages missing" }
    else {
        $wh = Join-Path $Off "wheels"
        if (Test-Path $wh) {
            Write-Host "   installing from offline-kit\wheels (no internet needed) ..."
            & $Py -m pip install --no-index --find-links $wh -r (Join-Path $PSScriptRoot "requirements-lock.txt")
            if ($gpu) { & $Py -m pip install --no-index --find-links $wh -r (Join-Path $PSScriptRoot "requirements-gpu-lock.txt") }
        } else {
            & $Py -m pip install --upgrade pip --quiet
            & $Py -m pip install -r (Join-Path $PSScriptRoot "requirements.txt")
            if ($gpu) { & $Py -m pip install nvidia-cublas-cu12 nvidia-cudnn-cu12 }
            & $Py -m playwright install chromium
        }
        & $Py -c $PkgTest 2>$null
        if ($LASTEXITCODE -eq 0) { Ok "packages installed" } else { Todo "some packages failed to install (internet?): run SETUP_LAPTOP.bat again" }
    }
}

# 3. Whisper model from the USB (saves a 3 GB download)
Step "3. Whisper model (large-v3)"
$m = Join-Path $Model "models--Systran--faster-whisper-large-v3"
$have = Test-Path (Join-Path $HfHub "models--Systran--faster-whisper-large-v3")
if ($have) { Ok "model already on this machine" }
elseif (-not (Test-Path $m)) { Todo "no whisper-models folder next to LOCANDA REELS: it will download on the first analysis (~3 GB)" }
elseif ($Check) { Todo "will copy the model from $Model" }
else { New-Item -ItemType Directory -Force $HfHub | Out-Null; robocopy $m (Join-Path $HfHub "models--Systran--faster-whisper-large-v3") /E /NFL /NDL /NP | Out-Null; Ok "model copied" }

# 4. Claude finds the skill (a junction, not a copy)
Step "4. Claude skill link"
$cur = Get-Item $Link -ErrorAction SilentlyContinue
if ($cur -and $cur.LinkType -eq "Junction" -and ($cur.Target -contains $Kit -or $cur.Target -eq $Kit)) { Ok "linked: $Link -> $Kit" }
elseif ($Check) { Todo "will link $Link -> $Kit" }
else {
    if ($cur) {
        if ($cur.LinkType) { $cur.Delete() } else { $bak = "$Link.old-" + (Get-Date -Format yyyyMMddHHmm); Rename-Item $Link $bak; Todo "an old copy of the skill was renamed to $bak" }
    }
    New-Item -ItemType Directory -Force (Split-Path $Link) | Out-Null
    New-Item -ItemType Junction -Path $Link -Target $Kit | Out-Null
    Ok "linked: $Link -> $Kit"
}

# 5. Workspace root (clients and reels)
Step "5. Workspace (AI EDIT)"
if (-not (Test-Path $Ws)) { if ($Check) { Todo "will create $Ws" } else { New-Item -ItemType Directory -Force $Ws | Out-Null; Ok "created $Ws" } } else { Ok "found $Ws" }
if (-not $Check -and (Has-Py)) { & $Py (Join-Path $Kit "scripts\locanda.py") root "$Ws" | Out-Null; Ok "workspace set" }
# client profiles from the USB (taste, identity, rules, old reels as text; no videos): only ADDS missing files, never overwrites
$cl = Join-Path $Off "clients"
if (Test-Path $cl) {
    $names = (Get-ChildItem $cl -Directory | ForEach-Object Name) -join ", "
    if ($Check) { Todo "will add client profiles: $names" }
    else { robocopy $cl $Ws /E /XC /XN /XO /R:1 /W:1 /NFL /NDL /NP | Out-Null; Ok "client profiles added: $names" }
}

# 6. Shortcuts: Desktop + workspace (+ analyze.bat)
Step "6. Shortcuts"
$pyw = $null; if (Has-Py) { $pyw = Join-Path (Split-Path $Py) "pythonw.exe" }
if ($Check) { Todo "will create 'Locanda Reels' on the Desktop and in AI EDIT" }
elseif ($pyw -and (Test-Path $pyw)) {
    $app = Join-Path $Kit "app"; $ws = New-Object -ComObject WScript.Shell
    $dests = if ($NoAppShortcut) { @($Ws) } else { @([Environment]::GetFolderPath("Desktop"), $Ws) }
    foreach ($d in $dests) {
        $l = $ws.CreateShortcut((Join-Path $d "Locanda Reels.lnk")); $l.TargetPath = $pyw; $l.Arguments = "`"$app\server.py`" --app"
        $l.WorkingDirectory = $app; $l.IconLocation = "$app\brand\app.ico,0"; $l.Save()
    }
    $bat = "@echo off`r`nchcp 65001 >nul`r`nif `"%~1`"==`"`" (`r`n  echo Drag a reel folder onto this file to analyse it.`r`n  pause`r`n  exit /b`r`n)`r`n`"$Py`" `"$Kit\scripts\analyze.py`" `"%~1`"`r`npause`r`n"
    [IO.File]::WriteAllText((Join-Path $Ws "analyze.bat"), $bat, (New-Object Text.UTF8Encoding $false))
    Ok "shortcuts created"
} else { Todo "pythonw.exe not found: run again after Python is installed" }

# 7. HyperFrames (render engine): unzip the local engine + its browser (zip files: thousands of small files are very slow on a USB stick)
Step "7. HyperFrames + check"
$hfv  = Join-Path $Kit "vendor\hyperframes"
$hfvz = Join-Path $PSScriptRoot "vendor-hyperframes.zip"
$hfc  = Join-Path $env:USERPROFILE ".cache\hyperframes"
$hfcz = Join-Path $Off "hyperframes-cache.zip"
if (Test-Path (Join-Path $hfv "node_modules\.bin\hyperframes.cmd")) { Ok "HyperFrames engine ready" }
elseif (Test-Path $hfvz) {
    if ($Check) { Todo "will unzip the HyperFrames engine" }
    else { New-Item -ItemType Directory -Force $hfv | Out-Null; Expand-Archive $hfvz $hfv -Force; Ok "HyperFrames engine unzipped" }
} else { Todo "HyperFrames engine zip missing: it will download with npx on the first render (internet needed)" }
$hfcd = Join-Path $Off "hyperframes-cache"   # folder copied by COPY_TO_USB (browser + fonts + background-removal model)
if (Test-Path (Join-Path $hfc "chrome")) { Ok "HyperFrames browser already on this machine" }
elseif (Test-Path (Join-Path $hfcd "chrome")) {
    if ($Check) { Todo "will copy the HyperFrames cache to $hfc" }
    else { robocopy $hfcd $hfc /E /R:1 /W:1 /NFL /NDL /NP /MT:8 | Out-Null; Ok "HyperFrames cache copied" }
}
elseif (Test-Path $hfcz) {
    if ($Check) { Todo "will unzip the HyperFrames browser to $hfc" }
    else { New-Item -ItemType Directory -Force $hfc | Out-Null; Expand-Archive $hfcz $hfc -Force; Ok "HyperFrames browser unzipped" }
} else { Todo "the HyperFrames browser will download on the first render" }

# 8. Claude extras from COPY_TO_USB: Claude's memory about this project, other skills, your fonts
Step "8. Claude memory, skills, fonts"
$mem = Join-Path $Off "claude-memory"
if (Test-Path $mem) {
    $slug = ($Kit -replace '[^A-Za-z0-9]', '-')
    $md = Join-Path $env:USERPROFILE ".claude\projects\$slug\memory"
    if (Test-Path (Join-Path $md "MEMORY.md")) { Ok "Claude memory already here" }
    elseif ($Check) { Todo "will copy Claude memory to $md" }
    else { robocopy $mem $md /E /R:1 /W:1 /NFL /NDL /NP | Out-Null; Ok "Claude memory copied" }
}
$sk = Join-Path $Off "claude-skills"
if (Test-Path $sk) {
    foreach ($d in Get-ChildItem $sk -Directory) {
        $t = Join-Path $env:USERPROFILE ".claude\skills\$($d.Name)"
        if (Test-Path $t) { Ok "skill $($d.Name) already here" }
        elseif (-not $Check) { robocopy $d.FullName $t /E /R:1 /W:1 /NFL /NDL /NP | Out-Null; Ok "skill $($d.Name) copied" }
    }
}
$fk = Join-Path $Off "fonts"
if ((Test-Path $fk) -and -not $Check) {
    $fd = Join-Path $env:LOCALAPPDATA "Microsoft\Windows\Fonts"; New-Item -ItemType Directory -Force $fd | Out-Null
    $rk = "HKCU:\Software\Microsoft\Windows NT\CurrentVersion\Fonts"; if (-not (Test-Path $rk)) { New-Item $rk -Force | Out-Null }
    $n = 0
    foreach ($f in Get-ChildItem $fk -File | Where-Object { $_.Extension -match '^\.(ttf|otf|ttc)$' }) {
        $t = Join-Path $fd $f.Name
        if (-not (Test-Path $t)) { Copy-Item $f.FullName $t; $n++ }
        $kind = if ($f.Extension -eq ".otf") { "OpenType" } else { "TrueType" }
        Set-ItemProperty $rk -Name "$($f.BaseName) ($kind)" -Value $t
    }
    Ok "fonts installed for this user ($n new)"
}

if (Has-Py) { $env:PYTHONIOENCODING = "utf-8"; & $Py (Join-Path $Kit "scripts\doctor.py") }

Write-Host ""
Write-Host "Done. Open 'Locanda Reels' from the Desktop. In Claude: /locanda-reel-editor" -ForegroundColor Cyan
