# Locanda Reels: install (or update) the Premiere Pro panel.
#   powershell -NoProfile -ExecutionPolicy Bypass -File premiere_panel.ps1 [-Uninstall]
# 1. registers locanda://start (the panel starts the engine with it: pythonw app\server.py --engine, no window)
# 2. packs premiere-panel\ into premiere-panel\LocandaReels.ccx (a UXP plugin is a zip with manifest.json at the root)
# 3. installs it with Adobe's Unified Plugin Installer Agent (comes with Creative Cloud); without it, double-click the .ccx
# Premiere Pro 25.6 or newer. Safe to run again (the updater runs it when the panel changed).
param([switch]$Uninstall)

$ErrorActionPreference = "Continue"
$Kit   = Split-Path -Parent $PSScriptRoot
$Panel = Join-Path $Kit "premiere-panel"
$Ccx   = Join-Path $Panel "LocandaReels.ccx"
$Upia  = Join-Path ${env:CommonProgramFiles} "Adobe\Adobe Desktop Common\RemoteComponents\UPI\UnifiedPluginInstallerAgent\UnifiedPluginInstallerAgent.exe"
$Key   = "HKCU:\Software\Classes\locanda"

function Ok($t)   { Write-Host "   OK  $t" -ForegroundColor Green }
function Todo($t) { Write-Host "   --  $t" -ForegroundColor Yellow }

if ($Uninstall) {
    if (Test-Path $Upia) { & $Upia /remove "Locanda Reels" | Out-Null; Ok "panel removed from Premiere" }
    Remove-Item -Recurse -Force $Key -ErrorAction SilentlyContinue
    Ok "locanda:// removed"
    exit 0
}

Write-Host "== Premiere panel" -ForegroundColor Cyan

# 1. locanda://start -> the engine (no window)
$py = Get-Command python -ErrorAction SilentlyContinue
$pyw = if ($py) { Join-Path (Split-Path $py.Source) "pythonw.exe" } else { $null }
if ($pyw -and (Test-Path $pyw)) {
    $srv = Join-Path $Kit "app\server.py"
    New-Item -Force $Key | Out-Null
    Set-ItemProperty $Key "(default)" "URL:Locanda Reels engine"
    Set-ItemProperty $Key "URL Protocol" ""
    New-Item -Force "$Key\shell\open\command" | Out-Null
    Set-ItemProperty "$Key\shell\open\command" "(default)" "`"$pyw`" `"$srv`" --engine"
    Ok "locanda://start registered (engine: $pyw)"
} else { Todo "pythonw.exe not found: run setup first, then this again" }

# 2. pack the plugin
if (-not (Test-Path (Join-Path $Panel "manifest.json"))) { Todo "premiere-panel\manifest.json missing"; exit 1 }
$tmp = Join-Path $env:TEMP "locanda_ccx.zip"
Remove-Item -Force $tmp, $Ccx -ErrorAction SilentlyContinue
$files = Get-ChildItem $Panel | Where-Object { $_.Name -notlike "*.ccx" -and $_.Name -notlike "*.bak*" }
Compress-Archive -Path ($files | ForEach-Object { $_.FullName }) -DestinationPath $tmp -Force
Move-Item $tmp $Ccx -Force
Ok "packed $Ccx"

# 3. install into Premiere
if (Test-Path $Upia) {
    $out = & $Upia /install "$Ccx" 2>&1 | Out-String
    if ($LASTEXITCODE -eq 0 -or $out -match "success|installed") { Ok "Adobe installer: done" }
    else { Todo "the Adobe installer said: $($out.Trim())" }
} else { Todo "Creative Cloud's plugin installer not found" }

# 4. make sure Premiere lists it. On Ziad's PC (2026-10-15) the installer copied the files to UXP\Plugins\External but left
#    PluginsInfo\v1\premierepro.json empty, so the panel never showed in Window > UXP Plugins. Copy + register it ourselves.
$man  = Get-Content (Join-Path $Panel "manifest.json") -Raw | ConvertFrom-Json
$id   = $man.id; $ver = $man.version
$ext  = Join-Path $env:APPDATA "Adobe\UXP\Plugins\External"
$dest = Join-Path $ext "$($id)_$ver"
if (Get-Process "Adobe Premiere Pro" -ErrorAction SilentlyContinue) {
    Todo "Premiere is open: close it and run this again so the panel can be registered"
} else {
    Get-ChildItem $ext -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -like "$($id)_*" -and $_.FullName -ne $dest } | Remove-Item -Recurse -Force
    New-Item -ItemType Directory -Force $dest | Out-Null
    $files | ForEach-Object { Copy-Item $_.FullName $dest -Recurse -Force }
    $infoDir = Join-Path $env:APPDATA "Adobe\UXP\PluginsInfo\v1"
    New-Item -ItemType Directory -Force $infoDir | Out-Null
    $info = Join-Path $infoDir "premierepro.json"
    $data = if (Test-Path $info) { Get-Content $info -Raw | ConvertFrom-Json } else { [pscustomobject]@{ plugins = @() } }
    $list = @($data.plugins | Where-Object { $_.pluginId -ne $id })
    $list += [pscustomobject]@{ hostMinVersion = $man.host.minVersion; name = $man.name; path = "`$localPlugins\External\$($id)_$ver";
                                pluginId = $id; status = "enabled"; type = "uxp"; versionString = $ver }
    $data.plugins = $list
    [IO.File]::WriteAllText($info, ($data | ConvertTo-Json -Depth 5), (New-Object Text.UTF8Encoding $false))
    Ok "registered in Premiere: Window > UXP Plugins > Locanda Reels"
}

# 5. patch 183: Claude's hands inside Premiere = the MCP server scripts\premiere_mcp.py ("locanda-premiere"), for Claude Code on this
#    PC and the app's chat (claude -p reads the user's MCP list). Re-registered every run so a moved kit folder still works.
$claude = Get-Command claude -ErrorAction SilentlyContinue
$mcp = Join-Path $Kit "scripts\premiere_mcp.py"
if ($claude -and $py) {
    & $claude.Source mcp remove --scope user locanda-premiere 2>$null | Out-Null
    $out = & $claude.Source mcp add --scope user locanda-premiere -- $py.Source $mcp 2>&1 | Out-String
    if ($LASTEXITCODE -eq 0) { Ok "Claude can work inside Premiere (MCP locanda-premiere)" } else { Todo "claude mcp add: $($out.Trim())" }
} else { Todo "Claude Code CLI not found: the Premiere tools for Claude are not registered (install Claude Code, run this again)" }
