# Synthetic inputs only. The disposable runner retains no binaries.
$ErrorActionPreference = "Stop"
if ($env:GITHUB_ACTIONS -ne "true" -or $env:RUNNER_ENVIRONMENT -ne "github-hosted" -or
    $env:GITHUB_REPOSITORY -ne "Litju/DynamisScience" -or -not $env:DYNAMISSCIENCE_QA_RUN_ROOT) {
    throw "Use the isolated candidate job on the hosted Windows runner."
}
$root = $env:DYNAMISSCIENCE_QA_RUN_ROOT
# This hosted process uses the QA-owned project environment throughout both builds.
# The parent uv launcher also exported its unrelated checkout environment.
if (-not $env:UV_PROJECT_ENVIRONMENT) { throw "Missing isolated project environment" }
$env:VIRTUAL_ENV = $null
# Set before either the packaged process or the independent CLI imports NumPy.
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
$env:MKL_NUM_THREADS = "1"
$env:POLARS_MAX_THREADS = "1"
if ((git rev-parse HEAD) -ne $env:GITHUB_SHA -or (git status --porcelain)) { throw "Require clean exact source." }
if (-not (Get-Command ISCC.exe -ErrorAction SilentlyContinue)) {
    $inno = Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6"
    if (-not (Test-Path -LiteralPath (Join-Path $inno "ISCC.exe"))) { throw "Preinstalled Inno Setup is unavailable." }
    $env:PATH = "$inno;$env:PATH"
}
& "$PSScriptRoot/build_windows.ps1" | Out-Host
$receipt = @(Get-ChildItem -LiteralPath "$root/build" -Filter "packaging-measurements.json" -Recurse -File)
if ($receipt.Count -ne 1) { throw "Missing or ambiguous packaging receipt." }
$package = Get-Content -LiteralPath $receipt[0].FullName -Raw | ConvertFrom-Json
Copy-Item -LiteralPath $receipt[0].FullName -Destination "$root/packaging-measurements.json"
if ($package.source_commit -ne $env:GITHUB_SHA -or $package.source_status.Count -or
    (Get-FileHash -LiteralPath $package.installer).Hash -ne $package.installer_sha256 -or
    (Get-FileHash -LiteralPath $package.executable).Hash -ne $package.executable_sha256) {
    throw "Candidate source or package differs."
}
$paths = @{source=$env:GITHUB_SHA; tree=(git rev-parse 'HEAD^{tree}'); installer_sha256=$package.installer_sha256;
    executable_sha256=$package.executable_sha256; bundle_bytes=$package.bundle_bytes; installer_bytes=$package.installer_bytes;
    installer_path=$package.installer; executable_path=$package.executable; fingerprint=$package.source_state_receipt.sha256}
$paths | ConvertTo-Json | Set-Content -LiteralPath "$root/build-hashes.json" -Encoding utf8
$install = Join-Path $root "installed"
$exe = Join-Path $install "DynamisScience.exe"
$privateRoot = Join-Path $root "private"
$env:QT_QPA_PLATFORM = "offscreen"
$env:DYNAMISSCIENCE_SETTINGS_FILE = Join-Path $root "settings.json"
# Keep the browser driver outside both packaged environments.
$driver = Join-Path $root "browser-tools"
$python = Join-Path $env:UV_PROJECT_ENVIRONMENT "Scripts/python.exe"
uv pip install --python $python --target $driver "playwright==1.51.0"
if ($LASTEXITCODE) { throw "Browser driver setup failed" }
$env:NO_PROXY = "127.0.0.1,localhost"
$env:HTTP_PROXY = $env:HTTPS_PROXY = "http://127.0.0.1:9"
$env:UV_OFFLINE = "1"
$steps = [System.Collections.Generic.List[object]]::new()
function Invoke-CandidateProcess([string]$Label, [string]$Program, [string[]]$Parameters) {
    Write-Host "Starting $Label"
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $process = Start-Process -FilePath $Program -ArgumentList $Parameters -PassThru -WindowStyle Hidden
    $peak = 0L
    while (-not $process.WaitForExit(100)) {
        $process.Refresh()
        if (-not $process.HasExited) { $peak = [Math]::Max($peak, $process.PeakWorkingSet64) }
        if ($timer.Elapsed.TotalSeconds -gt 240) { throw "$Label timed out" }
    }
    if ($process.ExitCode -ne 0) {
        if ($Label -eq "lab-recovery" -and (Test-Path -LiteralPath "$root/lab.json.failure.json")) {
            Get-Content -LiteralPath "$root/lab.json.failure.json" -Raw | Write-Host
        }
        throw "$Label failed with exit $($process.ExitCode)"
    }
    $steps.Add(@{step=$Label; wall_ms=$timer.ElapsedMilliseconds; sampled_peak_bytes=$peak})
}
$settings = @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", ('/DIR="{0}"' -f $install))
Invoke-CandidateProcess "clean-install" $package.installer $settings
if ((Get-FileHash -LiteralPath $exe).Hash -ne $package.executable_sha256) { throw "Installed binary mismatch" }
& $python -B "$PSScriptRoot/windows_inventory.py" ($receipt[0].FullName) $install "$root/windows.cdx.json"
if ($LASTEXITCODE) { throw "Installed inventory verification failed" }
$paths.inventory_sha256 = (Get-FileHash -LiteralPath "$root/windows.cdx.json").Hash
foreach ($phase in @("cold", "warm")) {
    $workspace = Join-Path $root "$phase-studio"
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $previousRoot = $env:DYNAMISSCIENCE_DATA_ROOT
    try {
        $env:DYNAMISSCIENCE_DATA_ROOT = Join-Path $root "synthetic-archive"
        $studio = Start-Process -FilePath $exe -ArgumentList @("--studio", $workspace, "--quiet", "--write-ready") -PassThru -WindowStyle Hidden
    } finally { $env:DYNAMISSCIENCE_DATA_ROOT = $previousRoot }
    try {
        while (-not (Test-Path -LiteralPath "$workspace/studio-ready.txt")) {
            if ($studio.HasExited -or $timer.Elapsed.TotalSeconds -gt 240) { throw "Studio did not open ($phase)." }
            Start-Sleep -Milliseconds 100
        }
        $studio.Refresh()
        $steps.Add(@{step=$phase; wall_ms=$timer.ElapsedMilliseconds; sampled_peak_bytes=$studio.PeakWorkingSet64})
        if ($phase -eq "warm") {
            & $python -B "$PSScriptRoot/verify_installed_studio.py" $workspace "$root/studio.json" --registry
            if ($LASTEXITCODE) { throw "Installed scientific parity failed" }
            $previousPythonPath = $env:PYTHONPATH
            try {
                $env:PYTHONPATH = $driver
                & $python -B "$PSScriptRoot/walk_installed_studio.py" $workspace "$root/studio.json"
                if ($LASTEXITCODE) { throw "Installed Studio browser journey failed" }
            } finally { $env:PYTHONPATH = $previousPythonPath }
        }
    }
    finally { if (-not $studio.HasExited) { $studio.Kill(); $studio.WaitForExit() } }
}
Invoke-CandidateProcess "research-recovery" $exe @("--database-smoke", $privateRoot, "$root/research.json")
Invoke-CandidateProcess "lab-recovery" $exe @("--lab-recovery-smoke", "$root/trial", "$root/lab.json")
$lab = Get-Content -LiteralPath "$root/lab.json" -Raw | ConvertFrom-Json
$db = Get-Content -LiteralPath "$root/research.json" -Raw | ConvertFrom-Json
if (-not $lab.replay -or $db.restore.restored.logical_sha256 -ne $db.verification.logical_sha256) {
    throw "Recovery evidence differs."
}
$files = @("$root/trial/restored/lab.sqlite3", "$privateRoot/research/research.db", "$root/trial/fixture.dsbackup")
$before = @($files | ForEach-Object { (Get-FileHash -LiteralPath $_).Hash })
# Simulate loss of one resource in the disposable install.
$asset = Join-Path $install "_internal/dynamis_science/lab/studio/research.js"
$expected = (Get-FileHash -LiteralPath $asset).Hash
Move-Item -LiteralPath $asset -Destination "$root/removed-resource.js"
Invoke-CandidateProcess "same-version-repair" $package.installer $settings
if ((Get-FileHash -LiteralPath $asset).Hash -ne $expected) { throw "Repair failed" }
Invoke-CandidateProcess "restore-after-repair" $exe @("--lab-restore", "$root/trial/fixture.dsbackup", "$root/postrepair", "$root/postrepair.json")
if (-not (Test-Path -LiteralPath "$root/postrepair/lab.sqlite3")) { throw "Restore after repair failed." }
Invoke-CandidateProcess "uninstall" "$install/unins000.exe" @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")
if (Test-Path -LiteralPath $exe) { throw "Uninstall left the program behind." }
$after = @($files | ForEach-Object { (Get-FileHash -LiteralPath $_).Hash })
if (($before -join ",") -ne ($after -join ",")) { throw "Private data changed." }
$clean = $paths + @{studio=(Get-Content -LiteralPath "$root/studio.json" -Raw | ConvertFrom-Json); installed_path=$exe; steps=$steps; lab=$lab; research=$db.verification.logical_sha256;
    records=$db.verification.record_counts; preserved=$after;
    limits="Closed HTTP and HTTPS loopback proxy. No air gap. Peak memory samples cover only the launched process."}
$clean | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath "$root/rehearsal.json" -Encoding utf8

# Exercise two distinct source trees. 0.0.99 is a rehearsal label only.
$previous = "330acaf53a5728b1c88966836a23ea034867603f"
$prior = Join-Path $env:RUNNER_TEMP "ds-baseline"
git worktree add --detach $prior $previous
if ($LASTEXITCODE -or (git -C $prior rev-parse HEAD) -ne $previous) { throw "Missing baseline" }
Remove-Item Env:UV_OFFLINE, Env:HTTP_PROXY, Env:HTTPS_PROXY
& "$prior/services/science/scripts/build_windows.ps1" -AppVersion "0.0.99" | Out-Null
$env:HTTP_PROXY = $env:HTTPS_PROXY = "http://127.0.0.1:9"
$env:UV_OFFLINE = "1"
$old = @(Get-ChildItem -LiteralPath "$root/build" -Filter "packaging-measurements.json" -Recurse -File |
    Where-Object FullName -ne $receipt[0].FullName | ForEach-Object { Get-Content -LiteralPath $_.FullName -Raw | ConvertFrom-Json })
if ($old.Count -ne 1 -or $old[0].source_commit -ne $previous -or $old[0].source_status.Count) { throw "Invalid baseline build" }
$previousHash = (Get-FileHash -LiteralPath $old[0].executable).Hash
$legacy = Join-Path $root "legacy"
# Seed via the prior version's own project API. The installed executables
# must subsequently reopen and recover the same non-empty database.
$env:DYNAMISSCIENCE_DATA_ROOT = $legacy
Push-Location "$prior/services/science"
try {
    & "$env:UV_PROJECT_ENVIRONMENT/Scripts/python.exe" -c 'from dynamis_science import researchstore; researchstore.create_project("Synthetic upgrade", "Version transition fixture")'
    if ($LASTEXITCODE -ne 0) { throw "Could not seed baseline project" }
}
finally {
    Pop-Location
    Remove-Item Env:DYNAMISSCIENCE_DATA_ROOT
}
$logical = @()
foreach ($phase in @("baseline", "upgrade", "rollback")) {
    $target = if ($phase -eq "upgrade") { $package.installer } else { $old[0].installer }
    $expected = if ($phase -eq "upgrade") { $package.executable_sha256 } else { $previousHash }
    Invoke-CandidateProcess $phase $target $settings
    if ((Get-FileHash -LiteralPath $exe).Hash -ne $expected) { throw "Unexpected installed executable after $phase" }
    Invoke-CandidateProcess "$phase-reopen" $exe @("--database-smoke", $legacy, "$root/$phase.json")
    $test = Get-Content -LiteralPath "$root/$phase.json" -Raw | ConvertFrom-Json
    if ($test.verification.record_counts.projects -ne 1 -or $test.restore.restored.record_counts.projects -ne 1 -or
        !$test.verification.logical_sha256 -or $test.restore.restored.logical_sha256 -ne $test.verification.logical_sha256) {
        throw "Reopen or recovery differed after $phase"
    }
    $logical += $test.verification.logical_sha256
}
if (($logical | Select-Object -Unique | Measure-Object).Count -ne 1) { throw "Prior research records changed" }
Invoke-CandidateProcess "rollback-uninstall" "$install/unins000.exe" @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")
if ((Test-Path -LiteralPath $exe) -or !(Test-Path -LiteralPath "$legacy/research/research.db")) { throw "Rollback removal failed" }
@{baseline=$previous; label="0.0.99 synthetic"; prior_executable_sha256=$previousHash;
    prior_installer_sha256=(Get-FileHash -LiteralPath $old[0].installer).Hash; source=$env:GITHUB_SHA;
    steps=$steps; logical_hashes=$logical; records=$test.verification.record_counts} |
    ConvertTo-Json -Depth 10 | Set-Content -LiteralPath "$root/upgrade.json" -Encoding utf8

if ($env:GITHUB_REF -eq "refs/heads/v2/qualification") {
    & $python -B "$PSScriptRoot/seal_candidate.py" $root $env:GITHUB_SHA
    if ($LASTEXITCODE) { throw "Private candidate retention failed" }
}
