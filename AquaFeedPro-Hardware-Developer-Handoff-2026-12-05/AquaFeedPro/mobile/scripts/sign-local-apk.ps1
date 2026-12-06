[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $InputApk,
    [Parameter(Mandatory)][string] $OutputApk,
    [Parameter(Mandatory)][string] $AndroidBuildTools,
    [Parameter(Mandatory)][string] $SigningFile,
    [Parameter(Mandatory)][string] $ReferenceApk
)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Security
$signer=Join-Path $AndroidBuildTools 'apksigner.bat'
$certificate = {
    param([string] $Path)
    $signature = & $signer verify --print-certs $Path
    if ($LASTEXITCODE -ne 0) { throw 'APK signature verification failed' }
    $matches = @($signature | Select-String 'certificate SHA-256 digest:' | ForEach-Object { $_.Line.Split(':')[-1].Trim().ToLowerInvariant() })
    if ($matches.Count -ne 1) { throw 'Expected one APK signing certificate' }
    $matches[0]
}
$expected = & $certificate $ReferenceApk
$bytes=[Security.Cryptography.ProtectedData]::Unprotect(
    [IO.File]::ReadAllBytes($SigningFile), $null, [Security.Cryptography.DataProtectionScope]::CurrentUser
)
$key = [Text.Encoding]::UTF8.GetString($bytes) | ConvertFrom-Json
$temporaryKey = [IO.Path]::GetTempFileName()
$temporaryApk = "$OutputApk.partial"
try {
    [IO.File]::WriteAllBytes($temporaryKey, [Convert]::FromBase64String($key.keystore))
    $env:AQUAFEED_APK_STORE_PASSWORD=$key.storePassword
    $env:AQUAFEED_APK_KEY_PASSWORD=$key.keyPassword
    $signArguments = @('sign','--ks',$temporaryKey,'--ks-key-alias',$key.keyAlias,'--ks-pass',
        'env:AQUAFEED_APK_STORE_PASSWORD','--key-pass','env:AQUAFEED_APK_KEY_PASSWORD','--out',$temporaryApk,$InputApk)
    & $signer @signArguments
    if ($LASTEXITCODE -ne 0) { throw 'Could not sign the local APK' }
    if ((& $certificate $temporaryApk) -cne $expected) { throw 'APK certificate differs from the installed release series' }
    Move-Item -LiteralPath $temporaryApk -Destination $OutputApk
    Write-Output "Saved signed APK to $OutputApk"
} finally {
    Remove-Item Env:AQUAFEED_APK_STORE_PASSWORD,Env:AQUAFEED_APK_KEY_PASSWORD -ErrorAction SilentlyContinue
    [IO.File]::Delete($temporaryKey)
    [IO.File]::Delete($temporaryApk)
}
