param(
    [string]$Device = "192.168.1.65:5555",
    [string]$ApkPath = "$PSScriptRoot\..\tv-app\app\build\outputs\apk\release\app-release.apk",
    [string]$ServerUrl = "http://192.168.1.22:8091",
    [string]$TvToken = "",
    # A paired TV ignores ServerUrl/TvToken. Use this to erase the app data and pair it again.
    [switch]$ResetPairing
)

$ErrorActionPreference = "Stop"

$adb = Get-Command adb -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source
if (-not $adb) {
    $sdkAdb = "C:\Users\mouri\AppData\Local\Android\Sdk\platform-tools\adb.exe"
    if (Test-Path $sdkAdb) {
        $adb = $sdkAdb
    } else {
        throw "adb not found in PATH or Android SDK platform-tools."
    }
}

if (-not (Test-Path $ApkPath)) {
    throw "APK not found: $ApkPath"
}

Write-Host "Connecting ADB to $Device..."
& $adb connect $Device | Out-Host

if ($ResetPairing) {
    Write-Host "Erasing PIPO KidTV data so the TV can be paired again..."
    & $adb -s $Device shell pm clear com.pipo.kidtv | Out-Host
}

Write-Host "Installing $ApkPath..."
& $adb -s $Device install -r -g $ApkPath | Out-Host
if ($LASTEXITCODE -ne 0) {
    throw "adb install failed with exit code $LASTEXITCODE"
}

Write-Host "Granting overlay, usage stats, and battery whitelist permissions..."
& $adb -s $Device shell appops set com.pipo.kidtv SYSTEM_ALERT_WINDOW allow | Out-Host
& $adb -s $Device shell appops set com.pipo.kidtv GET_USAGE_STATS allow | Out-Host
& $adb -s $Device shell appops set com.pipo.kidtv REQUEST_INSTALL_PACKAGES allow | Out-Host
& $adb -s $Device shell dumpsys deviceidle whitelist +com.pipo.kidtv | Out-Host

Write-Host "Enabling KidTvAccessibilityService (preserving existing services)..."
$svc = "com.pipo.kidtv/com.pipo.kidtv.guard.KidTvAccessibilityService"
$current = (& $adb -s $Device shell settings get secure enabled_accessibility_services).Trim()
if ($current -eq "null" -or [string]::IsNullOrWhiteSpace($current)) {
    $updated = $svc
} elseif ($current -notlike "*$svc*") {
    $updated = "$current`:$svc"
} else {
    $updated = $current
}
& $adb -s $Device shell settings put secure enabled_accessibility_services "$updated" | Out-Host
& $adb -s $Device shell settings put secure accessibility_enabled 1 | Out-Host

if (-not [string]::IsNullOrWhiteSpace($TvToken)) {
    Write-Host "Launching PIPO KidTV with provisioned ServerUrl & TvToken (ignored if already paired; use -ResetPairing)..."
    & $adb -s $Device shell am start -n com.pipo.kidtv/.MainActivity --es server_url "$ServerUrl" --es tv_token "$TvToken" | Out-Host
} else {
    Write-Host "Launching PIPO KidTV..."
    & $adb -s $Device shell am start -n com.pipo.kidtv/.MainActivity | Out-Host
}

Write-Host "Done! PIPO KidTV is installed and configured on $Device."
