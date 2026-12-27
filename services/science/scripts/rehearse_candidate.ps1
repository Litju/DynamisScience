# Synthetic inputs only. The disposable runner retains no binaries.
$ErrorActionPreference = "Stop"
if ($env:GITHUB_ACTIONS -ne "true" -or $env:RUNNER_ENVIRONMENT -ne "github-hosted" -or
    $env:GITHUB_REPOSITORY -ne "Litju/DynamisScience" -or -not $env:DYNAMISSCIENCE_QA_RUN_ROOT) {
    throw "Use the isolated candidate job on the hosted Windows runner."
}
$root = $env:DYNAMISSCIENCE_QA_RUN_ROOT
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
if ($package.source_commit -ne $env:GITHUB_SHA -or $package.source_status.Count -or
    (Get-FileHash -LiteralPath $package.installer).Hash -ne $package.installer_sha256 -or
    (Get-FileHash -LiteralPath $package.executable).Hash -ne $package.executable_sha256) {
    throw "Candidate source or package differs."
}
$install = Join-Path $root "installed"
$exe = Join-Path $install "DynamisScience.exe"
$privateRoot = Join-Path $root "private"
$env:QT_QPA_PLATFORM = "offscreen"
$env:DYNAMISSCIENCE_SETTINGS_FILE = Join-Path $root "settings.json"
$env:HTTP_PROXY = $env:HTTPS_PROXY = "http://127.0.0.1:9"
$env:UV_OFFLINE = "1"
$steps = [System.Collections.Generic.List[object]]::new()
function Invoke-CandidateProcess([string]$Label, [string]$Program, [string[]]$Parameters) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $process = Start-Process -FilePath $Program -ArgumentList $Parameters -PassThru -WindowStyle Hidden
    $peak = 0L
    while (-not $process.WaitForExit(100)) {
        $process.Refresh()
        if (-not $process.HasExited) { $peak = [Math]::Max($peak, $process.PeakWorkingSet64) }
        if ($timer.Elapsed.TotalSeconds -gt 240) { throw "$Label timed out" }
    }
    if ($process.ExitCode -ne 0) { throw "$Label failed with exit $($process.ExitCode)" }
    $steps.Add(@{step=$Label; wall_ms=$timer.ElapsedMilliseconds; sampled_peak_bytes=$peak})
}
$settings = @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", ('/DIR="{0}"' -f $install))
Invoke-CandidateProcess "clean-install" $package.installer $settings
if ((Get-FileHash -LiteralPath $exe).Hash -ne $package.executable_sha256) { throw "Installed binary mismatch" }
foreach ($phase in @("cold", "warm")) {
    $ready = Join-Path $root "$phase-ready.txt"
    Invoke-CandidateProcess $phase $exe @("--data-root", $privateRoot, "--benchmark-ready-file", $ready, "--benchmark-exit-after-ready")
    if (-not (Test-Path -LiteralPath $ready)) { throw "Catalogue did not open." }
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
@{source=$env:GITHUB_SHA; tree=(git rev-parse 'HEAD^{tree}'); installer_sha256=$package.installer_sha256;
  executable_sha256=$package.executable_sha256; bundle_bytes=$package.bundle_bytes; installer_bytes=$package.installer_bytes;
  steps=$steps; lab=$lab; research=$db.verification.logical_sha256; preserved=$after;
  limits="HTTP and HTTPS point to a closed loopback proxy. No air gap or previous-version upgrade proof."} |
  ConvertTo-Json -Depth 10 | Set-Content -LiteralPath "$root/rehearsal.json" -Encoding utf8
