#requires -version 7
<#
.SYNOPSIS
Provisions Windows + WSL prerequisites for the Agentic AI project.

.DESCRIPTION
Runs idempotent checks to ensure:
  * Windows Subsystem for Linux (WSL) and Virtual Machine Platform are enabled
  * The requested WSL distribution is installed and defaulted to version 2
  * Core Windows tooling (Python, Git) are available via winget
  * The project repo is cloned & ready for WSL bootstrap

This script must be executed from an elevated PowerShell session (Run as Administrator).

.PARAMETER Distro
WSL distribution name to install (defaults to Ubuntu).

.PARAMETER ProjectDir
Target directory for the project checkout. Defaults to "$env:USERPROFILE\agentic-ai-system".

.EXAMPLE
PS> .\scripts\install_windows_wsl.ps1 -Distro "Ubuntu-22.04"
#>

param(
    [string]$Distro = "Ubuntu",
    [string]$ProjectDir = "$env:USERPROFILE\agentic-ai-system",
    [string]$RepoUrl,
    [switch]$SkipWingetUpdates
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Assert-Elevation {
    $currentIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal $currentIdentity
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "This script requires an elevated PowerShell session. Right-click PowerShell and select 'Run as administrator'."
    }
}

function Enable-WindowsFeature {
    param(
        [Parameter(Mandatory=$true)]
        [string]$FeatureName
    )

    $feature = dism.exe /Online /Get-FeatureInfo /FeatureName:$FeatureName | Select-String "State :"
    if ($feature -and $feature.ToString().Trim().EndsWith("Enabled")) {
        Write-Host "Feature $FeatureName already enabled."
        return
    }

    Write-Host "Enabling Windows feature $FeatureName..."
    dism.exe /Online /Enable-Feature /FeatureName:$FeatureName /All /NoRestart | Out-Null
}

function Ensure-Winget {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        throw "winget not detected. Install the Windows Package Manager (App Installer) from the Microsoft Store."
    }
}

function Ensure-WingetPackage {
    param(
        [Parameter(Mandatory=$true)]
        [string]$Id,
        [string]$OverrideArgs
    )

    $installed = winget list --id $Id --source winget --accept-source-agreements 2>$null
    if ($LASTEXITCODE -eq 0 -and $installed) {
        Write-Host "winget package $Id already installed."
        return
    }

    Write-Host "Installing $Id via winget..."
    $args = @("install","--exact","--id",$Id,"--accept-package-agreements","--accept-source-agreements","--silent")
    if ($OverrideArgs) {
        $args += "--override"
        $args += $OverrideArgs
    }

    winget @args
}

function Ensure-WSL {
    Write-Host "Enabling mandatory Windows features for WSL..."
    Enable-WindowsFeature -FeatureName "Microsoft-Windows-Subsystem-Linux"
    Enable-WindowsFeature -FeatureName "VirtualMachinePlatform"

    $kernelStatus = wsl --update 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "WSL kernel update failed or not applicable. Continuing."
    }

    Write-Host "Ensuring default WSL version is set to 2..."
    wsl --set-default-version 2 | Out-Null

    $existingDistros = & wsl.exe --list --online 2>$null | Select-String $Distro
    if (-not $existingDistros) {
        Write-Host "Installing WSL distribution $Distro..."
        wsl --install -d $Distro
        Write-Host "A reboot may be required to finish WSL installation. Re-run this script after reboot if prompted."
    } else {
        $registeredDistros = & wsl.exe --list --verbose 2>$null | Select-String $Distro
        if (-not $registeredDistros) {
            Write-Host "Registering WSL distribution $Distro..."
            wsl.exe --install -d $Distro
        } else {
            Write-Host "WSL distribution $Distro already installed."
        }
    }

    Write-Host "Ensuring $Distro uses WSL version 2..."
    try {
        wsl --set-version $Distro 2 | Out-Null
    } catch {
        Write-Warning "Unable to force $Distro to WSL version 2. It might already be version 2 or installation pending."
    }
}

Assert-Elevation
Ensure-Winget

if (-not $SkipWingetUpdates) {
    Write-Host "Refreshing winget sources..."
    winget source update | Out-Null
}

Write-Host "Installing baseline Windows tooling..."
Ensure-WingetPackage -Id "Git.Git"
Ensure-WingetPackage -Id "Python.Python.3.12" -OverrideArgs 'InstallAllUsers=1 PrependPath=1'
Ensure-WingetPackage -Id "Microsoft.VisualStudioCode" -OverrideArgs 'AddToPath=1'

Ensure-WSL

if ($RepoUrl) {
    if (Test-Path $ProjectDir) {
        Write-Host "Project directory $ProjectDir already exists. Skipping clone."
    } else {
        Write-Host "Cloning project repository from $RepoUrl to $ProjectDir..."
        git clone $RepoUrl $ProjectDir
    }
}

Write-Host ""
Write-Host "Windows provisioning complete."
Write-Host "Next steps:"
Write-Host "  1. Launch your WSL distro ($Distro) and complete first-time setup (username/password)."
Write-Host "  2. Inside WSL, run: ./scripts/install_wsl_requirements.sh"
Write-Host "  3. Reboot Windows if you have not already done so after WSL installation."
