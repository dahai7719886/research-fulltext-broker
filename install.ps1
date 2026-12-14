$ErrorActionPreference = 'Stop'

$pluginName = 'research-fulltext-broker'
$marketplaceName = 'local-research-plugins'
$source = $PSScriptRoot
$marketplaceRoot = Join-Path $env:USERPROFILE '.agents\plugins'
$pluginTarget = Join-Path $env:USERPROFILE ".codex\plugins\$pluginName"
$marketplaceFile = Join-Path $marketplaceRoot 'marketplace.json'

New-Item -ItemType Directory -Force -Path (Split-Path $pluginTarget -Parent) | Out-Null
New-Item -ItemType Directory -Force -Path $marketplaceRoot | Out-Null

if (Test-Path -LiteralPath $pluginTarget) {
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    Move-Item -LiteralPath $pluginTarget -Destination "$pluginTarget.backup-$stamp"
}
Copy-Item -LiteralPath $source -Destination $pluginTarget -Recurse -Force

$catalog = $null
if (Test-Path -LiteralPath $marketplaceFile) {
    try {
        $catalog = Get-Content -LiteralPath $marketplaceFile -Raw | ConvertFrom-Json
    }
    catch {
        Copy-Item -LiteralPath $marketplaceFile -Destination "$marketplaceFile.backup" -Force
        $catalog = $null
    }
}
if ($null -eq $catalog) {
    $catalog = [pscustomobject]@{
        name = $marketplaceName
        interface = [pscustomobject]@{ displayName = 'Local Research Plugins' }
        plugins = @()
    }
}

$entry = [pscustomobject]@{
    name = $pluginName
    source = [pscustomobject]@{
        source = 'local'
        path = "./.codex/plugins/$pluginName"
    }
    policy = [pscustomobject]@{
        installation = 'AVAILABLE'
        authentication = 'ON_INSTALL'
    }
    category = 'Research'
}

$others = @($catalog.plugins | Where-Object { $_.name -ne $pluginName })
$catalog.plugins = @($others + $entry)
$catalogJson = $catalog | ConvertTo-Json -Depth 10
[System.IO.File]::WriteAllText(
    $marketplaceFile,
    $catalogJson,
    (New-Object System.Text.UTF8Encoding($false))
)

Write-Host 'Plugin files installed.' -ForegroundColor Green
Write-Host "Marketplace: $marketplaceFile"
Write-Host 'Restart Codex, open Plugins, choose Local Research Plugins, then install Research Fulltext Broker.'
