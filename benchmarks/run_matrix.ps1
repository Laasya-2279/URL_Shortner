# Runs 4 benchmarks back to back: no-cache and cache, each with 1 and 4 workers.
# Usage (venv active, Docker Desktop running), from the project root:
#   Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
#   .\benchmarks\run_matrix.ps1
# Takes about 8-10 minutes. Results go to benchmarks/results/.
param([int]$Users = 50, [int]$Seconds = 60)

$runs = @(
    @{ Name = "nocache_1w"; Cache = "false"; Workers = 1 },
    @{ Name = "cache_1w";   Cache = "true";  Workers = 1 },
    @{ Name = "nocache_4w"; Cache = "false"; Workers = 4 },
    @{ Name = "cache_4w";   Cache = "true";  Workers = 4 }
)
New-Item -ItemType Directory -Force -Path benchmarks/results | Out-Null

foreach ($r in $runs) {
    Write-Host "=== $($r.Name) ===" -ForegroundColor Cyan
    $env:WORKERS = $r.Workers
    $env:CACHE_ENABLED = $r.Cache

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

    # one docker stats sample taken mid-run
    $statsJob = Start-Job -ScriptBlock { param($s) Start-Sleep -Seconds $s; docker stats --no-stream } -ArgumentList ([int]($Seconds / 2 + 10))

    locust -f tests/load/locustfile.py --host http://localhost:8000 --headless `
        -u $Users -r $Users -t "${Seconds}s" --reset-stats --only-summary `
        --csv "benchmarks/results/$($r.Name)"

    Receive-Job -Job $statsJob -Wait | Out-File "benchmarks/results/$($r.Name)_docker_stats.txt"
    Remove-Job $statsJob
    docker compose exec -T redis redis-cli info stats | Select-String "keyspace" | Out-File "benchmarks/results/$($r.Name)_redis.txt"
}

docker compose down 2>&1 | Out-Null

$rows = foreach ($r in $runs) {
    $row = Import-Csv "benchmarks/results/$($r.Name)_stats.csv" | Where-Object { $_.Name -eq "GET /[code]" }
    [pscustomobject]@{
        Run   = $r.Name
        Reqs  = $row.'Request Count'
        Fails = $row.'Failure Count'
        'Req/s' = [math]::Round([double]$row.'Requests/s', 1)
        p50   = $row.'50%'
        p95   = $row.'95%'
        p99   = $row.'99%'
    }
}
$rows | Format-Table -AutoSize
$rows | Format-Table -AutoSize | Out-String | Out-File benchmarks/results/summary.txt
Write-Host "Saved to benchmarks/results/. Send me summary.txt and the *_docker_stats.txt / *_redis.txt files." -ForegroundColor Green
