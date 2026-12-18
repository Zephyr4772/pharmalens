# Home relay: fetch the sources that block the cloud server and upload them to it over Tailscale.
# Runs from Windows Task Scheduler (daily, and at logon); harmless when the server or the source is unreachable.
$ErrorActionPreference = "SilentlyContinue"
$server = "https://srv1.tailf3b6bc.ts.net/api/v1/admin/relay"
$log = "D:\pharmacopy\tmp\relay.log"
$ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
$sources = $null
foreach ($try in 1..4) {   # right after logon or wake, Tailscale can take a minute or two to connect
    try { $sources = Invoke-RestMethod -Uri $server -TimeoutSec 30; break } catch { Start-Sleep -Seconds 40 }
}
if (-not $sources) { Add-Content $log "$(Get-Date -Format s) server unreachable"; exit 0 }
foreach ($p in $sources.PSObject.Properties) {
    try {
        $page = Invoke-WebRequest -Uri $p.Value -UserAgent $ua -UseBasicParsing -TimeoutSec 60
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($page.Content)
        $r = Invoke-RestMethod -Method Post -Uri "$server/$($p.Name)" -Body $bytes -ContentType "text/html; charset=utf-8" -TimeoutSec 60
        Add-Content $log "$(Get-Date -Format s) $($p.Name) ok $($r.bytes) bytes"
    } catch {
        Add-Content $log "$(Get-Date -Format s) $($p.Name) failed: $($_.Exception.Message)"
    }
}

# Off-site copy: pull the newest server backup to D: when the local copy is a week old (keeps 4)
$bdir = "D:\pharmacopy\backups"
New-Item -ItemType Directory -Force $bdir | Out-Null
# A copy counts only if it is complete (a pull cut off by sleep once left a 22 MB file that passed for a week's copy).
$latest = Get-ChildItem $bdir -Filter "pharmalens-*.tgz" | Where-Object { $_.Length -gt 500MB } |
          Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $latest -or $latest.LastWriteTime -lt (Get-Date).AddDays(-6)) {
    # "srv1" is mapped to its Tailscale address in ~/.ssh/config, so this works without MagicDNS
    $key = "$env:USERPROFILE\.ssh\azure_srv"
    $info = (& ssh -i $key -o BatchMode=yes -o ConnectTimeout=20 azureuser@srv1 'f=$(ls -t /srv/backups/pharmalens-*.tgz | head -1); echo "$f $(stat -c %s "$f")"') 2>$null
    if ($info) {
        $name, $size = $info.Trim() -split " "
        $part = Join-Path $bdir ((Split-Path $name -Leaf) + ".part")
        & scp -q -i $key -o BatchMode=yes -o ServerAliveInterval=30 "azureuser@srv1:$name" $part 2>$null
        $got = if (Test-Path $part) { (Get-Item $part).Length } else { 0 }
        if ($got -eq [int64]$size) {
            Move-Item -Force $part (Join-Path $bdir (Split-Path $name -Leaf))
            Add-Content $log "$(Get-Date -Format s) backup pulled: $name ($size bytes)"
            Get-ChildItem $bdir -Filter "pharmalens-*.tgz" | Sort-Object LastWriteTime -Descending | Select-Object -Skip 4 | Remove-Item -Force
        } else {
            Remove-Item -Force $part
            Add-Content $log "$(Get-Date -Format s) backup pull incomplete ($got of $size bytes); will retry next run"
        }
    } else { Add-Content $log "$(Get-Date -Format s) backup pull skipped (server unreachable)" }
}
