# SPDX-License-Identifier: GPL-3.0-or-later
[CmdletBinding()]
param(
    [Parameter(Mandatory, Position=0)]
    [ValidateSet('Init','Sign','Verify')][string]$Action,
    [Parameter(Position=1)][string]$Apk,
    [string]$Sdk = $env:ANDROID_HOME,
    [string]$Jdk = $env:JAVA_HOME
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected -or
    [Console]::IsErrorRedirected -or $Host.Name -ne 'ConsoleHost') {
    throw 'Use an interactive PowerShell terminal without redirection.'
}
if (!$Jdk) { throw 'Set JAVA_HOME to your JDK 21 directory.' }
$java = Join-Path $Jdk 'bin/java.exe'
$keytool = Join-Path $Jdk 'bin/keytool.exe'
$vault = Join-Path $env:LOCALAPPDATA 'iDroidPixelSigning'
$key = Join-Path $vault 'pixel.p12'
$cert = Join-Path $vault 'pixel.cer'
$aliasName = 'pixel-gpu'
if ($Action -eq 'Init') {
    if (Test-Path -LiteralPath $vault) { throw "Already exists. Never overwrite $vault" }
    # Only the process that created the directory may initialize this key.
    New-Item -ItemType Directory -Path $vault | Out-Null
    & $keytool -genkeypair -keystore $key -storetype PKCS12 -alias $aliasName -keyalg RSA -keysize 3072 -validity 10000 -dname 'CN=iDroid Diagnostics'
    if ($LASTEXITCODE) { throw "Key generation failed. Inspect $vault before retrying." }
    & $keytool -exportcert -keystore $key -storetype PKCS12 -alias $aliasName -file $cert
    if ($LASTEXITCODE) { throw 'Certificate export failed. Keep the keystore and retry export only.' }
    Get-FileHash -LiteralPath $cert -Algorithm SHA256
    return
}
if (!$Apk) { throw 'Specify the APK path.' }
if (!$Sdk) { $Sdk = Join-Path $env:LOCALAPPDATA 'Android/Sdk' }
$bt = Join-Path $Sdk 'build-tools/37.0.0'
$jar = Join-Path $bt 'lib/apksigner.jar'
$aapt = Join-Path $bt 'aapt2.exe'
$inputFile = (Get-Item -LiteralPath $Apk).FullName
if ([IO.Path]::GetExtension($inputFile) -ne '.apk') { throw 'Expected an APK.' }
$expected = (Get-FileHash -LiteralPath $cert -Algorithm SHA256).Hash
function Test-PixelSignature([string]$File) {
    $details = & $java -jar $jar verify --verbose --print-certs $File
    if ($LASTEXITCODE) { throw 'APK verification failed.' }
    $prefix = '^(?:V[0-9.]+ Signer:|Signer #1) certificate SHA-256 digest: '
    $digests = @($details -match $prefix)
    if (!($details -contains 'Number of signers: 1') -or $digests.Count -ne 1 -or
        $digests[0] -notmatch ($prefix + $expected + '$')) {
        throw 'Unexpected signer. Do not install.'
    }
    Write-Host "Verified dev.idroid.trace SHA-256 $expected"
}
$badging = & $aapt dump badging $inputFile
if ($LASTEXITCODE -or !($badging -match "^package: name='dev\.idroid\.trace' ")) {
    throw 'Only dev.idroid.trace is accepted.'
}
if ($Action -eq 'Verify') { Test-PixelSignature $inputFile; return }
& $java -jar $jar verify $inputFile
if ($LASTEXITCODE) { throw 'Invalid input signature.' }
$dest = [IO.Path]::ChangeExtension($inputFile, 'fixed.apk')
if (Test-Path -LiteralPath $dest) { throw "Output already exists: $dest" }
$temp = Join-Path ([IO.Path]::GetDirectoryName($dest)) ([IO.Path]::GetRandomFileName() + '.apk')
try {
    # The native console prompts for the password. PowerShell never reads it.
    & $java -jar $jar sign --ks $key --ks-type PKCS12 --ks-key-alias $aliasName --v4-signing-enabled false --out $temp $inputFile
    if ($LASTEXITCODE) { throw 'Signing failed.' }
    Test-PixelSignature $temp
    [IO.File]::Move($temp, $dest)
    Write-Host "Saved $dest"
} finally {
    if (Test-Path -LiteralPath $temp) { [IO.File]::Delete($temp) }
}
