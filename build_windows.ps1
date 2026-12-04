[CmdletBinding()]
param(
    [switch]$CleanEnvironment
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$VirtualEnvironment = Join-Path $ProjectRoot ".venv-windows"
$Python = Join-Path $VirtualEnvironment "Scripts\python.exe"
$OutputExe = Join-Path $ProjectRoot "dist\Light Assist RKBX.exe"
$VersionFile = Join-Path $ProjectRoot "build\windows-version-info.txt"

Set-Location $ProjectRoot

if ($CleanEnvironment -and (Test-Path $VirtualEnvironment)) {
    Remove-Item -Recurse -Force $VirtualEnvironment
}

if (-not (Test-Path $Python)) {
    $SystemPython = Get-Command "python.exe" -ErrorAction SilentlyContinue
    if ($null -eq $SystemPython) {
        $SystemPython = Get-Command "python" -ErrorAction SilentlyContinue
    }
    if ($null -eq $SystemPython) {
        throw "Python 3.12 is required and was not found in PATH."
    }

    $PythonVersion = (& $SystemPython.Source -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')").Trim()
    if ($PythonVersion -ne "3.12") {
        throw "Python 3.12 is required (found $PythonVersion)."
    }
    & $SystemPython.Source -m venv $VirtualEnvironment
}

& $Python -m pip install --upgrade pip
& $Python -m pip install -e ".[windows-app]"

$AppVersion = (& $Python -c "import tomllib; from pathlib import Path; print(tomllib.loads(Path('pyproject.toml').read_text(encoding='utf-8'))['project']['version'])").Trim()
$RuntimeVersion = (& $Python -c "from simulator.version import APP_VERSION; print(APP_VERSION)").Trim()
if ($AppVersion -ne $RuntimeVersion) {
    throw "Version mismatch: pyproject.toml=$AppVersion, simulator/version.py=$RuntimeVersion"
}

$VersionParts = @($AppVersion.Split('.') | ForEach-Object { [int]$_ })
while ($VersionParts.Count -lt 4) { $VersionParts += 0 }
if ($VersionParts.Count -gt 4) { throw "Invalid Windows version: $AppVersion" }
$VersionTuple = $VersionParts -join ", "
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $VersionFile) | Out-Null
$VersionResource = @"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($VersionTuple), prodvers=($VersionTuple), mask=0x3f,
    flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable(u'040904B0', [
    StringStruct(u'CompanyName', u'Light Assist RKBX contributors'),
    StringStruct(u'FileDescription', u'Light Assist RKBX'),
    StringStruct(u'FileVersion', u'$AppVersion'),
    StringStruct(u'InternalName', u'Light Assist RKBX'),
    StringStruct(u'OriginalFilename', u'Light Assist RKBX.exe'),
    StringStruct(u'ProductName', u'Light Assist RKBX'),
    StringStruct(u'ProductVersion', u'$AppVersion')
  ])]), VarFileInfo([VarStruct(u'Translation', [1033, 1200])])]
)
"@
Set-Content -Path $VersionFile -Value $VersionResource -Encoding UTF8

foreach ($Required in @("simulator\frontend\vendor\three\three.module.js", "3D models\pioneer.glb", "images\RekordLight.icns", "Gobos\all.svg")) {
    if (-not (Test-Path $Required)) { throw "Required resource is missing: $Required" }
}

$env:PYINSTALLER_CONFIG_DIR = Join-Path $ProjectRoot ".pyinstaller-windows"
$Arguments = @(
    "--noconfirm", "--clean", "--onefile", "--windowed",
    "--name", "Light Assist RKBX",
    "--icon", "images\RekordLight.icns",
    "--version-file", $VersionFile,
    "--add-data", "simulator\frontend;simulator\frontend",
    "--add-data", "images;images",
    "--add-data", "Gobos;Gobos",
    "--add-data", "3D models;3D models",
    "--add-data", "simulator\assets;simulator\assets",
    "--copy-metadata", "light-assist-rkbx",
    "--collect-all", "webview",
    "--hidden-import", "webview.platforms.winforms",
    "--hidden-import", "webview.platforms.edgechromium",
    "simulator\desktop.py"
)

& $Python -m PyInstaller @Arguments
if (-not (Test-Path $OutputExe)) {
    throw "PyInstaller did not produce the expected executable."
}
Write-Host "Executable created: $OutputExe"
