[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $Checkout,
    [Parameter(Mandatory)][string] $StateDirectory,
    [Parameter(Mandatory)][string] $OutputApk
)

$ErrorActionPreference = 'Stop'
$config = Get-Content -Raw -LiteralPath (Join-Path $StateDirectory 'local-android.json') | ConvertFrom-Json
$reference = $config.referenceApk
if ((Get-FileHash -LiteralPath $reference -Algorithm SHA256).Hash -cne $config.referenceSha256) {
    throw 'The reference APK does not match its configured hash'
}
if ($config.referenceCommit -cnotmatch '^[a-f0-9]{40}$') { throw 'Invalid reference Android commit' }

$env:ANDROID_HOME = $config.androidSdk
$env:ANDROID_SDK_ROOT = $config.androidSdk
if ($config.javaHome) { $env:JAVA_HOME = $config.javaHome }
$env:CI = '1'
$env:NODE_ENV = 'production'
$buildTools = Get-ChildItem -LiteralPath (Join-Path $config.androidSdk 'build-tools') -Directory |
    Where-Object { $_.Name -match '^\d+\.\d+\.\d+$' } |
    Sort-Object { [version] $_.Name } -Descending | Select-Object -First 1 -ExpandProperty FullName
if (!$buildTools) { throw 'Android SDK build tools are unavailable' }

function Invoke-BuildCommand {
    param([string] $Command, [string[]] $Arguments)
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Command failed with exit code $LASTEXITCODE" }
}

function Read-BundleAssets {
    param([string] $Directory)
    Get-ChildItem -LiteralPath $Directory -File -Recurse |
        ForEach-Object {
            $name = $_.FullName.Substring($Directory.Length + 1).Replace('\', '/')
            "$name $((Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash)"
        } | Sort-Object
}

$stateRoot = (Resolve-Path -LiteralPath $StateDirectory).Path
$buildDirectory = Join-Path $stateRoot ('local-' + [guid]::NewGuid().ToString('N'))
$assets = Join-Path $buildDirectory 'res'
$null = New-Item -ItemType Directory -Path $buildDirectory, $assets
$mobile = Join-Path $Checkout 'mobile'

Push-Location -LiteralPath $mobile
try {
    $current = Invoke-BuildCommand 'git' @('rev-parse', 'HEAD')
    Invoke-BuildCommand 'git' @('fetch', '--quiet', '--depth=1', 'origin', $config.referenceCommit)
    $nativeInputs = Invoke-BuildCommand 'git' @('diff', '--name-only', $config.referenceCommit, $current, '--', '.') |
        Where-Object { $_ -notmatch '^mobile/(src/.+\.(tsx|ts)|scripts/.+\.(mjs|ps1|py)|README\.md)$' }

    if (!$nativeInputs) {
        $entry = Invoke-BuildCommand 'node' @('-e', "require('expo/scripts/resolveAppEntry')", $mobile, 'android', 'absolute')
        $js = Join-Path $buildDirectory 'index.android.js'
        $bytecode = Join-Path $buildDirectory 'index.android.bundle'
        Invoke-BuildCommand 'node' @('node_modules/expo/bin/cli', 'export:embed', '--platform', 'android',
            '--dev', 'false', '--minify', 'false', '--entry-file', $entry, '--bundle-output', $js,
            '--assets-dest', $assets, '--max-workers', '2')
        $baselineAssets = Get-Content -LiteralPath (Join-Path $StateDirectory 'android-template-assets.txt')
        if (((Read-BundleAssets $assets) -join '|') -ceq ($baselineAssets -join '|')) {
            $hermes = Join-Path $mobile 'node_modules/hermes-compiler/hermesc/win64-bin/hermesc.exe'
            Invoke-BuildCommand $hermes @('-w', '-emit-binary', '-O', '-out', $bytecode, $js)
            $unsigned = Join-Path $buildDirectory 'unsigned.apk'
            Invoke-BuildCommand 'python' @((Join-Path $PSScriptRoot 'pack-local-android.py'), $reference, $bytecode, $unsigned)
            $aligned = Join-Path $buildDirectory 'aligned.apk'
            Invoke-BuildCommand (Join-Path $buildTools 'zipalign.exe') @('-P', '16', '-f', '4', $unsigned, $aligned)
            [IO.File]::Delete($unsigned)
        }
    }

    if (!$aligned) {
        Invoke-BuildCommand 'node' @('node_modules/expo/bin/cli', 'prebuild', '--clean', '--no-install', '--platform', 'android')
        Push-Location -LiteralPath (Join-Path $mobile 'android')
        try {
            Invoke-BuildCommand '.\gradlew.bat' @(':app:assembleRelease', '--no-daemon', '--max-workers=2', '--console=plain')
        } finally {
            Pop-Location
            Invoke-BuildCommand 'git' @('restore', '--source=HEAD', '--', 'package.json')
        }
        $aligned = Join-Path $mobile 'android/app/build/outputs/apk/release/app-release.apk'
    }

    $signing = @{
        InputApk = $aligned
        OutputApk = $OutputApk
        AndroidBuildTools = $buildTools
        SigningFile = Join-Path $StateDirectory 'android-signing.dpapi'
        ReferenceApk = $reference
    }
    & (Join-Path $PSScriptRoot 'sign-local-apk.ps1') @signing
} finally {
    Pop-Location
    $actual = (Resolve-Path -LiteralPath $buildDirectory).Path
    if ($actual -eq $buildDirectory -and $actual.StartsWith($stateRoot + '\local-', [StringComparison]::OrdinalIgnoreCase)) {
        Remove-Item -LiteralPath $actual -Recurse -Force
    }
}
