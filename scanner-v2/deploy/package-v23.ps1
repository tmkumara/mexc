param(
    [Parameter(Mandatory)][string]$Output,
    [string]$Commit = 'HEAD'
)
$ErrorActionPreference = 'Stop'
$repository = git -C $PSScriptRoot rev-parse --show-toplevel
if ($LASTEXITCODE -ne 0) { throw 'Cannot locate the Git checkout' }
$target = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Output)
git -C $repository archive --format=tar.gz "--output=$target" "${Commit}:scanner-v2"
if ($LASTEXITCODE -ne 0) { throw 'Release archive creation failed' }
Get-FileHash -Algorithm SHA256 -LiteralPath $target
