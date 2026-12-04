[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[a-z][a-z0-9_-]{0,30}$')]
    [string]$User,

    [Parameter(Mandatory = $true)]
    [string]$Server,

    [Parameter(Mandatory = $true)]
    [ValidatePattern('^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$')]
    [string]$Domain,

    [string]$BackupFile,
    [switch]$InitializeEmpty,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
if ($User -eq 'root' -or ($BackupFile -and $InitializeEmpty)) {
    throw 'Use a non-root account and at most one first-deployment option.'
}
if ($Server -match ':') {
    $address = $null
    if ($Server -notmatch '^[0-9a-f:.]+$' -or -not [Net.IPAddress]::TryParse($Server, [ref]$address)) {
        throw 'Invalid IPv6 server address.'
    }
    $copyHost = "[$Server]"
}
else {
    if ($Server -notmatch '^[a-z0-9][a-z0-9.-]*$') {
        throw 'Invalid server address.'
    }
    $copyHost = $Server
}
$Domain = $Domain.ToLowerInvariant()
$connection = "$User@$Server"
$sshOptions = @('-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes')
$repoRoot = Split-Path -Parent $PSScriptRoot

$backupHash = ''
if ($BackupFile) {
    $BackupFile = (Resolve-Path -LiteralPath $BackupFile).Path
    $manifest = Get-Content -Raw -LiteralPath "$BackupFile.manifest.json" | ConvertFrom-Json
    $backupHash = (Get-FileHash -LiteralPath $BackupFile -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($manifest.sha256 -ne $backupHash -or $manifest.integrity_check -ne 'ok') {
        throw 'Backup manifest does not match the database or has no successful integrity check.'
    }
}

$revision = git -C $repoRoot rev-parse --verify HEAD
if ($LASTEXITCODE -ne 0 -or $revision -notmatch '^[0-9a-f]{40}$') {
    throw 'Could not determine the committed revision.'
}
if ($DryRun) {
    Write-Output "Revision $revision -> $connection, HTTPS domain $Domain"
    if ($BackupFile) { Write-Output "First deployment with verified backup $backupHash" }
    elseif ($InitializeEmpty) { Write-Output 'First deployment with an empty database' }
    else { Write-Output 'Routine deployment with a pre-migration database backup' }
    return
}

$nonce = [Guid]::NewGuid().ToString('N')
$archive = Join-Path ([IO.Path]::GetTempPath()) "rogue-trader-$nonce.tar"
$incoming = '/opt/rogue-trader/incoming'
$remoteArchive = "$incoming/$nonce.tar"
$remoteBackup = ''
$allowEmpty = if ($InitializeEmpty) { 'yes' } else { 'no' }

try {
    git -C $repoRoot -c core.autocrlf=false -c core.eol=lf archive '--format=tar' -o $archive $revision
    if ($LASTEXITCODE -ne 0) { throw 'git archive failed.' }

    scp @sshOptions $archive "${User}@${copyHost}:$remoteArchive"
    if ($LASTEXITCODE -ne 0) { throw 'Could not upload the release archive.' }
    if ($BackupFile) {
        $remoteBackup = "$incoming/$nonce.sqlite3"
        scp @sshOptions $BackupFile "${User}@${copyHost}:$remoteBackup"
        if ($LASTEXITCODE -ne 0) { throw 'Could not upload the initial database backup.' }
    }

    $remoteCommand = "set -o pipefail; tar -xOf '$remoteArchive' scripts/server/apply-release.sh | " +
        "bash -s -- '$remoteArchive' '$revision' '$Domain' '$remoteBackup' '$backupHash' '$allowEmpty'"
    ssh @sshOptions $connection $remoteCommand
    if ($LASTEXITCODE -ne 0) { throw "Server deployment failed (SSH exit code $LASTEXITCODE)." }

    $health = Invoke-RestMethod -Uri "https://$Domain/healthz/" -TimeoutSec 15
    if ($health.status -ne 'ok') { throw 'The public health endpoint did not return status ok.' }
    Write-Output "Public HTTPS health check passed for $Domain."
}
finally {
    if (Test-Path -LiteralPath $archive) {
        Remove-Item -LiteralPath $archive
    }
}
