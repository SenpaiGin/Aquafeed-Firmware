[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $OutputDirectory,
    [Parameter(Mandatory)][string] $StateDirectory,
    [switch] $CheckOnly
)

$ErrorActionPreference = 'Stop'
$repo = 'kin2001/AquaFeedPro'

function Invoke-Checked {
    param([string] $Command, [string[]] $Arguments)
    $result = & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Command failed with exit code $LASTEXITCODE" }
    $result
}

function Read-GitHub {
    param([string] $Endpoint)
    Invoke-Checked 'gh' @('api', $Endpoint) | ConvertFrom-Json
}

$null = New-Item -ItemType Directory -Force -Path $StateDirectory, $OutputDirectory
$checkout = Join-Path $StateDirectory 'checkout'
$lastRunLog = Join-Path $StateDirectory 'last-run.log'
Start-Transcript -Path $lastRunLog | Out-Null

try {
    $endpoints = @(
        "repos/$repo/pulls/79",
        "repos/$repo/pulls?state=open&base=feat%2Fbackend-improvement&per_page=100"
    )
    $pullRequests = foreach ($endpoint in $endpoints) { Read-GitHub $endpoint }

    foreach ($pr in $pullRequests) {
        if ($pr.state -ne 'open' -or $pr.draft -or
            $pr.head.repo.full_name -ne $repo -or $pr.user.login -ne 'kin2001' -or
            ($pr.number -eq 79 -and $pr.head.ref -ne 'feat/backend-improvement')) { continue }

        $head = $pr.head.sha
        if ($head -cnotmatch '^[0-9a-f]{40}$') { throw 'Invalid PR commit' }
        $runs = Read-GitHub "repos/$repo/actions/workflows/ci.yml/runs?event=pull_request&head_sha=$head&per_page=20"
        $run = $runs.workflow_runs | Where-Object {
            $_.head_repository.full_name -eq $repo -and
            ($_.pull_requests.number -contains $pr.number)
        } | Select-Object -First 1
        if (!$run -or $run.conclusion -ne 'success') { continue }

        $artifactName = "android-preview-request-$($run.run_attempt)"
        $artifacts = Read-GitHub "repos/$repo/actions/runs/$($run.id)/artifacts?name=$artifactName"
        if (!($artifacts.artifacts | Where-Object { $_.name -eq $artifactName -and !$_.expired })) { continue }

        $requestDirectory = Join-Path $StateDirectory "request-$($run.id)-$($run.run_attempt)"
        if (!(Test-Path -LiteralPath (Join-Path $requestDirectory 'preview-request.json'))) {
            Invoke-Checked 'gh' @('run', 'download', "$($run.id)", '--repo', $repo, '--name', $artifactName, '--dir', $requestDirectory)
        }
        $request = Get-Content -Raw -LiteralPath (Join-Path $requestDirectory 'preview-request.json') | ConvertFrom-Json
        $commit = $request.commit
        if ($request.number -ne $pr.number -or $request.head -cne $head -or
            $commit -cnotmatch '^[0-9a-f]{40}$' -or $commit -cne $pr.merge_commit_sha) {
            Write-Output "PR #$($pr.number) is waiting for CI on its current merge commit"
            continue
        }

        $apk = Join-Path $OutputDirectory "AquaFeedPro-PR$($pr.number)-$commit-local.apk"
        if (Test-Path -LiteralPath $apk -PathType Leaf) { continue }
        Write-Output "PR #$($pr.number) passed CI for $commit"
        if ($CheckOnly) { continue }

        if (!(Test-Path -LiteralPath (Join-Path $checkout '.git'))) {
            Invoke-Checked 'git' @('init', '--quiet', $checkout)
            Invoke-Checked 'git' @('-C', $checkout, 'remote', 'add', 'origin', "https://github.com/$repo.git")
        }
        # Only build the merge commit that CI validated and GitHub still advertises.
        Invoke-Checked 'git' @('-C', $checkout, 'fetch', '--quiet', '--depth=2', 'origin', "refs/pull/$($pr.number)/merge")
        $tested = Invoke-Checked 'git' @('-C', $checkout, 'rev-parse', 'FETCH_HEAD', 'FETCH_HEAD^2')
        if ($tested[0] -cne $commit -or $tested[1] -cne $head) { continue }
        Invoke-Checked 'git' @('-C', $checkout, 'checkout', '--quiet', '--detach', $commit)

        Push-Location -LiteralPath (Join-Path $checkout 'mobile')
        try {
            $lockHash = (Get-FileHash -LiteralPath 'package-lock.json' -Algorithm SHA256).Hash
            $installedLock = Join-Path $StateDirectory 'mobile-lock.sha256'
            if (!(Test-Path -LiteralPath 'node_modules/expo-router/package.json') -or
                !(Test-Path -LiteralPath $installedLock) -or
                (Get-Content -LiteralPath $installedLock) -ne $lockHash) {
                Invoke-Checked 'npm.cmd' @('ci', '--no-audit', '--no-fund', '--cache', (Join-Path $StateDirectory 'npm-cache'))
                Set-Content -LiteralPath $installedLock -Value $lockHash -Encoding ascii
            }
            $buildInput = @{
                Checkout = $checkout
                StateDirectory = $StateDirectory
                OutputApk = $apk
            }
            & (Join-Path $PSScriptRoot 'build-local-preview-apk.ps1') @buildInput
        } finally {
            Pop-Location
        }
    }
} finally {
    Stop-Transcript | Out-Null
}
