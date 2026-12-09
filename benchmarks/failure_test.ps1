# Redis failure test: kills or freezes Redis in the middle of a load test and shows what the
# redirect path does. Three scenarios, 1 worker, cache on:
#   redis_stop_breaker     docker stop  (connection refused: fails fast), breaker on
#   redis_pause_nobreaker  docker pause (Redis hangs: every call waits for the timeout), breaker off
#   redis_pause_breaker    docker pause, breaker on
# Usage (venv active, Docker Desktop running), from the project root:
#   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
#   .\benchmarks\failure_test.ps1
# Takes about 6-7 minutes. Results go to benchmarks/results/failure/.
param([int]$Users = 50, [int]$Seconds = 90, [int]$FaultAt = 28, [int]$RestoreAt = 58)

$scenarios = @(
    @{ Name = "redis_stop_breaker";    Fault = "stop";  Threshold = 3 },
    @{ Name = "redis_pause_nobreaker"; Fault = "pause"; Threshold = 1000000 },
    @{ Name = "redis_pause_breaker";   Fault = "pause"; Threshold = 3 }
)
$outDir = "benchmarks/results/failure"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

function Show-Windows($path, $name) {
    $rows = Import-Csv $path | Where-Object { $_.Name -eq "GET /[code]" -and $_.'50%' -match '^\d' }
    if (-not $rows) { Write-Host "no data in $path"; return }
    $t0 = [long]($rows | Select-Object -First 1).Timestamp
    $table = $rows | Group-Object { [math]::Floor(([long]$_.Timestamp - $t0) / 10) } |
        Sort-Object { [int]$_.Name } | ForEach-Object {
            $w = [int]$_.Name
            $start = $w * 10 + 5   # history starts about 5 s after Locust starts
            $phase = "normal"
            if ($start + 10 -gt $FaultAt -and $start -lt $RestoreAt) { $phase = "REDIS DOWN" }
            elseif ($start -ge $RestoreAt) { $phase = "recovered" }
            [pscustomobject]@{
                Window  = "{0}-{1}s" -f $start, ($start + 10)
                Phase   = $phase
                'Req/s' = [math]::Round(($_.Group | ForEach-Object { [double]$_.'Requests/s' } | Measure-Object -Average).Average, 0)
                p50     = [math]::Round(($_.Group | ForEach-Object { [double]$_.'50%' } | Measure-Object -Average).Average, 0)
                p95max  = ($_.Group | ForEach-Object { [double]$_.'95%' } | Measure-Object -Maximum).Maximum
                'Fail/s' = [math]::Round(($_.Group | ForEach-Object { [double]$_.'Failures/s' } | Measure-Object -Average).Average, 1)
            }
        }
    Write-Host "`n--- $name ---" -ForegroundColor Yellow
    $table | Format-Table -AutoSize
    "--- $name ---" | Out-File "$outDir/summary.txt" -Append
    $table | Format-Table -AutoSize | Out-String | Out-File "$outDir/summary.txt" -Append
}

Remove-Item "$outDir/summary.txt" -ErrorAction SilentlyContinue

foreach ($s in $scenarios) {
    Write-Host "=== $($s.Name) ===" -ForegroundColor Cyan
    $env:WORKERS = 1
    $env:CACHE_ENABLED = "true"
    $env:ANALYTICS_ENABLED = "false"
    $env:BREAKER_FAILURE_THRESHOLD = $s.Threshold

    docker compose down 2>&1 | Out-Null
    docker compose -f docker-compose.yml -f docker-compose.bench.yml up -d --build 2>&1 | Out-Null

    $ready = $false
    for ($i = 0; $i -lt 90; $i++) {
        try {
            if ((Invoke-WebRequest http://localhost:8000/health -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) { $ready = $true; break }
        } catch {}
        Start-Sleep -Seconds 1
    }
    if (-not $ready) { throw "API did not become healthy for $($s.Name)" }
    docker compose exec -T redis redis-cli flushall 2>&1 | Out-Null

    $rid = (docker compose ps -q redis).Trim()
    $faultJob = Start-Job -ScriptBlock {
        param($rid, $fault, $a, $b)
        Start-Sleep -Seconds $a
        if ($fault -eq "stop") { docker stop $rid | Out-Null } else { docker pause $rid | Out-Null }
        Start-Sleep -Seconds ($b - $a)
        if ($fault -eq "stop") { docker start $rid | Out-Null } else { docker unpause $rid | Out-Null }
    } -ArgumentList $rid, $s.Fault, $FaultAt, $RestoreAt

    locust -f tests/load/locustfile.py --host http://localhost:8000 --headless `
        -u $Users -r $Users -t "${Seconds}s" --reset-stats --only-summary `
        --csv "$outDir/$($s.Name)" --csv-full-history

    Receive-Job -Job $faultJob -Wait | Out-Null
    Remove-Job $faultJob
    docker unpause $rid 2>&1 | Out-Null   # make sure Redis is back whatever happened
    docker start $rid 2>&1 | Out-Null

    Show-Windows "$outDir/$($s.Name)_stats_history.csv" $s.Name
}

docker compose down 2>&1 | Out-Null
Write-Host "`nSaved to $outDir/. Send me summary.txt." -ForegroundColor Green
