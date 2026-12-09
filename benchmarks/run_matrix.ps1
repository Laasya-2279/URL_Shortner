# Runs a set of benchmark cases back to back and prints a summary table.
# Usage (venv active, Docker Desktop running), from the project root:
#   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
#   .\benchmarks\run_matrix.ps1                 # -Set core      (no-cache / cache x 1 / 4 workers)
#   .\benchmarks\run_matrix.ps1 -Set analytics  # -Set analytics (click analytics off / on x 1 / 4 workers)
# Each set takes about 8-10 minutes. Results go to benchmarks/results/ (core) or
# benchmarks/results/<set>/.
param([int]$Users = 50, [int]$Seconds = 60, [string]$Set = "core")

if ($Set -eq "core") {
    $outDir = "benchmarks/results"
    $runs = @(
        @{ Name = "nocache_1w"; Cache = "false"; Workers = 1; Analytics = "false" },
        @{ Name = "cache_1w";   Cache = "true";  Workers = 1; Analytics = "false" },
        @{ Name = "nocache_4w"; Cache = "false"; Workers = 4; Analytics = "false" },
        @{ Name = "cache_4w";   Cache = "true";  Workers = 4; Analytics = "false" }
    )
} elseif ($Set -eq "analytics") {
    $outDir = "benchmarks/results/analytics"
    $runs = @(
        @{ Name = "an_off_1w"; Cache = "true"; Workers = 1; Analytics = "false" },
        @{ Name = "an_on_1w";  Cache = "true"; Workers = 1; Analytics = "true" },
        @{ Name = "an_off_4w"; Cache = "true"; Workers = 4; Analytics = "false" },
        @{ Name = "an_on_4w";  Cache = "true"; Workers = 4; Analytics = "true" }
    )
} else {
    throw "Unknown -Set '$Set' (use core or analytics)"
}
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

foreach ($r in $runs) {
    Write-Host "=== $($r.Name) ===" -ForegroundColor Cyan
    $env:WORKERS = $r.Workers
    $env:CACHE_ENABLED = $r.Cache
    $env:ANALYTICS_ENABLED = $r.Analytics

    docker compose down 2>&1 | Out-Null
    docker compose -f docker-compose.yml -f docker-compose.bench.yml up -d --build 2>&1 | Out-Null

    $ready = $false
    for ($i = 0; $i -lt 90; $i++) {
        try {
            if ((Invoke-WebRequest http://localhost:8000/health -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) { $ready = $true; break }
        } catch {}
        Start-Sleep -Seconds 1
    }
    if (-not $ready) { throw "API did not become healthy for $($r.Name)" }

    docker compose exec -T redis redis-cli flushall 2>&1 | Out-Null
    docker compose exec -T redis redis-cli config resetstat 2>&1 | Out-Null
    docker compose exec -T db psql -U shortener -c "truncate click_events" 2>&1 | Out-Null

    $statsJob = Start-Job -ScriptBlock { param($s) Start-Sleep -Seconds $s; docker stats --no-stream } -ArgumentList ([int]($Seconds / 2 + 10))

    locust -f tests/load/locustfile.py --host http://localhost:8000 --headless `
        -u $Users -r $Users -t "${Seconds}s" --reset-stats --only-summary `
        --csv "$outDir/$($r.Name)"

    Receive-Job -Job $statsJob -Wait | Out-File "$outDir/$($r.Name)_docker_stats.txt"
    Remove-Job $statsJob
    docker compose exec -T redis redis-cli info stats | Select-String "keyspace" | Out-File "$outDir/$($r.Name)_redis.txt"

    if ($r.Analytics -eq "true") {
        Start-Sleep -Seconds 4   # let the background writers flush
        $clicks = docker compose exec -T db psql -U shortener -t -A -c "select count(*) from click_events"
        "clicks_written: $clicks" | Out-File "$outDir/$($r.Name)_clicks.txt"
    }
}

docker compose down 2>&1 | Out-Null

$rows = foreach ($r in $runs) {
    $row = Import-Csv "$outDir/$($r.Name)_stats.csv" | Where-Object { $_.Name -eq "GET /[code]" }
    $clicks = ""
    if (Test-Path "$outDir/$($r.Name)_clicks.txt") { $clicks = (Get-Content "$outDir/$($r.Name)_clicks.txt") -replace "clicks_written: ", "" }
    [pscustomobject]@{
        Run   = $r.Name
        Reqs  = $row.'Request Count'
        Fails = $row.'Failure Count'
        'Req/s' = [math]::Round([double]$row.'Requests/s', 1)
        p50   = $row.'50%'
        p95   = $row.'95%'
        p99   = $row.'99%'
        Clicks = $clicks
    }
}
$rows | Format-Table -AutoSize
$rows | Format-Table -AutoSize | Out-String | Out-File "$outDir/summary.txt"
Write-Host "Saved to $outDir/. Send me summary.txt and the *_docker_stats.txt / *_redis.txt / *_clicks.txt files." -ForegroundColor Green
