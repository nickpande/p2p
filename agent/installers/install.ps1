# Phase 1 One-Step Installer for Windows Provider Machines
$ErrorActionPreference = "Stop"

$InstallDir = if ($env:P2P_INSTALL_DIR) { $env:P2P_INSTALL_DIR } else { Join-Path $env:LOCALAPPDATA "p2p-ai-compute" }
$BinDir = Join-Path $InstallDir "bin"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Resolve-Path (Join-Path $ScriptDir "..\..")

Write-Host "[p2p-agent] Checking Python 3.11+..."
$pyVersion = & python --version 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Error "Python 3.11+ is required."
    exit 1
}

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

$SrcDir = $ProjectRoot.Path
if (-not (Test-Path (Join-Path $SrcDir "pyproject.toml"))) {
    if (-not $env:P2P_REPO_URL) {
        Write-Error "Set P2P_REPO_URL when running outside the repository."
        exit 1
    }
    $SrcDir = Join-Path $InstallDir "repo"
    git clone --depth 1 $env:P2P_REPO_URL $SrcDir
}

& python -m venv (Join-Path $InstallDir "venv")
$PipExe = Join-Path $InstallDir "venv\Scripts\pip.exe"
$AgentExe = Join-Path $InstallDir "venv\Scripts\p2p-agent.exe"

& $PipExe install --upgrade pip | Out-Null
& $PipExe install $SrcDir

$WrapperCmd = "@echo off`r`n`"$AgentExe`" %*`r`n"
Set-Content -Path (Join-Path $BinDir "p2p-agent.cmd") -Value $WrapperCmd -Encoding ASCII

$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($UserPath -notlike "*$BinDir*") {
    [Environment]::SetEnvironmentVariable("Path", "$UserPath;$BinDir", "User")
    Write-Host "[p2p-agent] Added $BinDir to User PATH (restart terminal to apply)."
}

Write-Host "[p2p-agent] Installed! Next steps:"
Write-Host "  p2p-agent link --server <PLATFORM_URL> --code <ONE_TIME_CODE>"
Write-Host "  p2p-agent limits --cpu-pct 50 --ram-mb 4096 --gpu-pct 50 --vram-mb 4096"
Write-Host "  p2p-agent run"
