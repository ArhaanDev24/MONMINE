<#
  MONMINE for Windows 10/11 (64-bit) — Monero miner node.

  Usage (in an Administrator PowerShell, from the MONMINE folder):
    powershell -ExecutionPolicy Bypass -File windows\monmine.ps1 <command>

  Commands: init | install | start | stop | restart | status | logs | tune [sec] | uninstall | enable-ssh

  Windows uses the official XMRig release (verified by SHA-256), whose
  compiled-in minimum dev fee is 1%. Everything else matches the Mac/Linux nodes:
  same monmine.conf, same wallet, same dashboard.
  Compatible with Windows PowerShell 5.1 (no PS7-only syntax).
#>
param(
  [Parameter(Position = 0)][string]$Command = "help",
  [Parameter(Position = 1)][string]$Arg = ""
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # makes Invoke-WebRequest fast on PS 5.1
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Root      = Split-Path -Parent $PSScriptRoot
$Conf      = Join-Path $Root "monmine.conf"
$LocalConf = Join-Path $Root "monmine.local.conf"
$BuildDir  = Join-Path $Root "build"
$RunDir    = Join-Path $Root "run"
$LogDir    = Join-Path $Root "logs"
$XmrigExe  = Join-Path $BuildDir "xmrig.exe"
$XmrigCfg  = Join-Path $RunDir "config.json"
$LogFile   = Join-Path $LogDir "xmrig.log"
$TaskName  = "MONMINE Miner"

function Info($m) { Write-Host "==> $m" -ForegroundColor Green }
function Warn($m) { Write-Host "!!  $m" -ForegroundColor Yellow }
function Die($m)  { Write-Host "ERROR: $m" -ForegroundColor Red; exit 1 }

function Test-Admin {
  $p = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
  return $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}
function Need-Admin {
  if (-not (Test-Admin)) { Die "Run this from an Administrator PowerShell (right-click > Run as administrator)." }
}

# ── configuration (same KEY="value" file as the bash version) ───────────────
function Read-ConfFile($path, $h) {
  if (-not (Test-Path $path)) { return }
  foreach ($line in Get-Content $path) {
    if ($line -match '^\s*([A-Z_][A-Z0-9_]*)=(.*)$') {
      $v = $Matches[2].Trim()
      $v = ($v -replace '\s+#.*$', '')           # trailing comment
      if ($v -match '^"(.*)"$' -or $v -match "^'(.*)'$") { $v = $Matches[1] }
      $h[$Matches[1]] = $v
    }
  }
}
function Get-Conf {
  if (-not (Test-Path $Conf)) { Die "No monmine.conf. Run: windows\monmine.ps1 init (or copy it from your controller)." }
  $c = @{
    POOL_URL = "pool.supportxmr.com:443"; POOL_TLS = "true"; BACKUP_POOL_URL = ""; BACKUP_POOL_TLS = "true"
    THREADS = "auto"; CPU_PRIORITY = "3"; DONATE_LEVEL = "1"; API_PORT = "18088"; API_TOKEN = ""
    XMRIG_VERSION = "v6.27.0"; RX_MODE = "auto"; WORKER_NAME = ""
  }
  Read-ConfFile $Conf $c
  Read-ConfFile $LocalConf $c
  if (-not $c.WORKER_NAME) { $c.WORKER_NAME = ($env:COMPUTERNAME -replace '[^A-Za-z0-9_.-]', '-') }
  if ($c.WALLET -notmatch '^([48][1-9A-HJ-NP-Za-km-z]{94}|4[1-9A-HJ-NP-Za-km-z]{105})$') {
    Die "WALLET in monmine.conf does not look like a Monero address."
  }
  # The release binary cannot go below its built-in 1% minimum.
  if ([int]$c.DONATE_LEVEL -lt 1) { $c.DONATE_LEVEL = "1" }
  return $c
}
function Set-ConfValue($path, $key, $value) {
  $lines = @()
  if (Test-Path $path) { $lines = @(Get-Content $path | Where-Object { $_ -notmatch "^$key=" }) }
  $lines += "$key=`"$value`""
  [IO.File]::WriteAllLines($path, [string[]]$lines)
}
function Get-TotalRamMB { [int]((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1MB) }

function New-Pool($url, $tls, $c) {
  return [ordered]@{
    algo = "rx/0"; coin = "monero"; url = $url; user = $c.WALLET; pass = $c.WORKER_NAME
    "rig-id" = $c.WORKER_NAME; keepalive = $true; enabled = $true; tls = ($tls -eq "true")
    "tls-fingerprint" = $null; daemon = $false; nicehash = $false
  }
}
function Write-XmrigConfig($c) {
  New-Item -ItemType Directory -Force $RunDir, $LogDir | Out-Null
  $mode = $c.RX_MODE
  if ($mode -eq "auto") { if ((Get-TotalRamMB) -ge 3500) { $mode = "fast" } else { $mode = "light" } }
  $pools = @(New-Pool $c.POOL_URL $c.POOL_TLS $c)
  if ($c.BACKUP_POOL_URL) { $pools += New-Pool $c.BACKUP_POOL_URL $c.BACKUP_POOL_TLS $c }
  $cpu = [ordered]@{
    enabled = $true; "huge-pages" = $true; "huge-pages-jit" = $false; "hw-aes" = $null
    priority = [int]$c.CPU_PRIORITY; "memory-pool" = $false; yield = $false
    "max-threads-hint" = 100; asm = $true
  }
  if ($c.THREADS -ne "auto") { $cpu.rx = [int[]](@(-1) * [int]$c.THREADS) }
  $cfg = [ordered]@{
    api = [ordered]@{ id = $null; "worker-id" = $c.WORKER_NAME }
    http = [ordered]@{ enabled = $true; host = "0.0.0.0"; port = [int]$c.API_PORT
      "access-token" = $(if ($c.API_TOKEN) { $c.API_TOKEN } else { $null }); restricted = $true }
    autosave = $false; background = $false; colors = $false; title = $false
    randomx = [ordered]@{ init = -1; "init-avx2" = -1; mode = $mode; "1gb-pages" = $false
      rdmsr = $true; wrmsr = $true; cache_qos = $false; numa = $true; scratchpad_prefetch_mode = 1 }
    cpu = $cpu
    opencl = [ordered]@{ enabled = $false }; cuda = [ordered]@{ enabled = $false }
    "donate-level" = [int]$c.DONATE_LEVEL; "donate-over-proxy" = [int]$c.DONATE_LEVEL
    "log-file" = $LogFile; "print-time" = 60; "health-print-time" = 300
    retries = 5; "retry-pause" = 5; "pause-on-battery" = $false; "pause-on-active" = $false
    pools = $pools
  }
  $json = $cfg | ConvertTo-Json -Depth 6
  # UTF-8 without BOM (XMRig's JSON parser rejects a BOM)
  [IO.File]::WriteAllText($XmrigCfg, $json, (New-Object Text.UTF8Encoding $false))
}

# ── install XMRig (official release, checksum-verified) ─────────────────────
function Install-Xmrig($c) {
  $ver = $c.XMRIG_VERSION.TrimStart("v")
  if ((Test-Path $XmrigExe) -and ((& $XmrigExe --version | Select-Object -First 1) -match [regex]::Escape($ver))) { return }
  if (-not [Environment]::Is64BitOperatingSystem) { Die "64-bit Windows is required (RandomX does not run on 32-bit)." }
  $arch = "x64"; if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { $arch = "arm64" }
  $zip = "xmrig-$ver-windows-$arch.zip"
  $base = "https://github.com/xmrig/xmrig/releases/download/v$ver"
  New-Item -ItemType Directory -Force $BuildDir | Out-Null
  $tmp = Join-Path $BuildDir "dl"; Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
  New-Item -ItemType Directory -Force $tmp | Out-Null
  Info "Downloading $zip"
  Invoke-WebRequest "$base/$zip" -OutFile (Join-Path $tmp $zip) -UseBasicParsing
  Invoke-WebRequest "$base/SHA256SUMS" -OutFile (Join-Path $tmp "SHA256SUMS") -UseBasicParsing
  $expected = (Select-String -Path (Join-Path $tmp "SHA256SUMS") -Pattern ([regex]::Escape($zip)) |
               Select-Object -First 1).Line.Split(" ")[0].ToLower()
  $actual = (Get-FileHash (Join-Path $tmp $zip) -Algorithm SHA256).Hash.ToLower()
  if (-not $expected -or $expected -ne $actual) { Die "Checksum mismatch for $zip — not installing." }
  Expand-Archive (Join-Path $tmp $zip) -DestinationPath $tmp -Force
  Copy-Item (Join-Path $tmp "xmrig-$ver\*") $BuildDir -Force   # xmrig.exe + WinRing0 driver (MSR boost)
  Remove-Item -Recurse -Force $tmp
  Info "Installed $(& $XmrigExe --version | Select-Object -First 1)"
}

# ── service: scheduled task as SYSTEM at boot ────────────────────────────────
function Register-MinerTask {
  $action = New-ScheduledTaskAction -Execute $XmrigExe -Argument "--config=`"$XmrigCfg`"" -WorkingDirectory $RunDir
  $trigger = New-ScheduledTaskTrigger -AtStartup
  # SYSTEM holds "Lock pages in memory" (huge pages) and can load the MSR driver.
  $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
  $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
      -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
      -StartWhenAvailable -MultipleInstances IgnoreNew -Priority 4
  Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal `
      -Settings $settings -Force | Out-Null
}

function Cmd-Init {
  if (-not (Test-Path $Conf)) { Copy-Item (Join-Path $Root "monmine.conf.example") $Conf }
  $w = Read-Host "Monero wallet address"
  if ($w -notmatch '^([48][1-9A-HJ-NP-Za-km-z]{94}|4[1-9A-HJ-NP-Za-km-z]{105})$') { Die "Not a Monero address." }
  Set-ConfValue $Conf "WALLET" $w
  $h = @{}; Read-ConfFile $Conf $h
  if (-not $h.API_TOKEN) {
    $chars = [char[]]"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    $rng = New-Object Security.Cryptography.RNGCryptoServiceProvider
    $bytes = New-Object byte[] 32; $rng.GetBytes($bytes)
    Set-ConfValue $Conf "API_TOKEN" (-join ($bytes | ForEach-Object { $chars[$_ % $chars.Length] }))
  }
  Info "Saved $Conf. Next: windows\monmine.ps1 install"
}

function Cmd-Install {
  Need-Admin
  $c = Get-Conf
  Info "Installing MONMINE on $($c.WORKER_NAME)"
  # Antivirus flags every miner as "potentially unwanted"; exclude only this folder.
  try { Add-MpPreference -ExclusionPath $Root; Info "Windows Defender exclusion added for $Root" }
  catch { Warn "Could not add a Defender exclusion; if xmrig.exe disappears, exclude $Root in your antivirus." }
  Install-Xmrig $c
  Write-XmrigConfig $c
  Info "Power: never sleep or hibernate on AC power"
  powercfg /change standby-timeout-ac 0 | Out-Null
  powercfg /change hibernate-timeout-ac 0 | Out-Null
  try {
    Get-NetFirewallRule -DisplayName "MONMINE API" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    New-NetFirewallRule -DisplayName "MONMINE API" -Direction Inbound -Protocol TCP -LocalPort ([int]$c.API_PORT) `
      -Action Allow -Profile Private, Domain | Out-Null
  } catch { Warn "Could not add the firewall rule for the dashboard (port $($c.API_PORT))." }
  Register-MinerTask
  Cmd-Start
  Info "Done. This PC mines at every boot (no login needed) until: windows\monmine.ps1 stop"
}

function Cmd-Start {
  Need-Admin
  $c = Get-Conf
  Install-Xmrig $c
  Write-XmrigConfig $c
  if (-not (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue)) { Register-MinerTask }
  if ((Test-Path $LogFile) -and (Get-Item $LogFile).Length -gt 50MB) { Move-Item -Force $LogFile "$LogFile.1" }
  Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
  Get-Process xmrig -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $XmrigExe } | Stop-Process -Force
  Enable-ScheduledTask -TaskName $TaskName | Out-Null
  Start-ScheduledTask -TaskName $TaskName
  Info "Miner started on $($c.WORKER_NAME) -> $($c.POOL_URL)"
}

function Cmd-Stop {
  Need-Admin
  if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName $TaskName
    Disable-ScheduledTask -TaskName $TaskName | Out-Null   # stays off after reboot
  }
  Get-Process xmrig -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $XmrigExe } | Stop-Process -Force
  Info "Miner stopped on $env:COMPUTERNAME (stays off after reboot)"
}

function Cmd-Status {
  $c = Get-Conf
  try {
    $s = Invoke-RestMethod "http://127.0.0.1:$($c.API_PORT)/2/summary" -Headers @{ Authorization = "Bearer $($c.API_TOKEN)" } -TimeoutSec 4
  } catch { Write-Host "$($c.WORKER_NAME): OFFLINE (miner not running)"; exit 1 }
  $hr = $s.hashrate.total
  "{0}: {1} H/s (10s)  {2} H/s (60s)  {3} H/s (15m)  shares {4}/{5}  pool {6}  up {7} min" -f `
    $s.worker_id, $hr[0], $hr[1], $hr[2], $s.results.shares_good, $s.results.shares_total, `
    $s.connection.pool, [int]($s.uptime / 60)
}

function Cmd-Logs {
  New-Item -ItemType Directory -Force $LogDir | Out-Null
  if (-not (Test-Path $LogFile)) { New-Item -ItemType File $LogFile | Out-Null }
  Get-Content $LogFile -Tail 50 -Wait
}

function Cmd-Tune($secs) {
  Need-Admin
  $c = Get-Conf
  Install-Xmrig $c
  if (-not $secs) { $secs = 75 }
  $cpus = @(Get-CimInstance Win32_Processor)
  $phys = ($cpus | Measure-Object NumberOfCores -Sum).Sum
  $logical = ($cpus | Measure-Object NumberOfLogicalProcessors -Sum).Sum
  $l3 = [int](($cpus | Measure-Object L3CacheSize -Sum).Sum / 2048)    # RandomX: ~2 MB of L3 per thread
  $cands = @($phys, [int](($phys + $logical) / 2), $logical, $l3) | Where-Object { $_ -gt 0 -and $_ -le $logical } |
           Sort-Object -Unique
  $wasRunning = (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue).State -eq "Running"
  if ($wasRunning) { Info "Pausing the miner while benchmarking"; Stop-ScheduledTask -TaskName $TaskName }
  Info "Benchmarking thread counts ($secs s each)"
  $best = 0.0; $bestT = 0
  foreach ($t in $cands) {
    $log = Join-Path $env:TEMP "monmine-bench-$t.log"; Remove-Item $log -ErrorAction SilentlyContinue
    $p = Start-Process $XmrigExe -ArgumentList "--bench=10M --threads=$t --print-time=10 --no-color --log-file=`"$log`"" `
         -WindowStyle Hidden -PassThru
    Start-Sleep -Seconds $secs
    Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    $hr = 0.0
    $line = Select-String -Path $log -Pattern 'speed 10s/60s/15m ([0-9.]+)' -ErrorAction SilentlyContinue | Select-Object -Last 1
    if ($line) { $hr = [double]$line.Matches[0].Groups[1].Value }
    "    {0,3} threads : {1,10} H/s" -f $t, $hr
    if ($hr -gt $best) { $best = $hr; $bestT = $t }
  }
  if ($bestT -eq 0) { Die "Benchmark produced no results." }
  Set-ConfValue $LocalConf "THREADS" "$bestT"
  Info "Best: $bestT threads at $best H/s - saved to monmine.local.conf"
  if ($wasRunning) { Cmd-Start }
}

function Cmd-Uninstall {
  Need-Admin
  Cmd-Stop
  Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
  Get-NetFirewallRule -DisplayName "MONMINE API" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
  Info "Removed the MONMINE task. Delete the $Root folder to remove everything."
}

function Cmd-EnableSsh {
  Need-Admin
  Info "Installing and starting the OpenSSH server so your controller can manage this PC"
  Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0 | Out-Null
  Set-Service sshd -StartupType Automatic
  Start-Service sshd
  if (-not (Get-NetFirewallRule -Name "OpenSSH-Server-In-TCP" -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -Name "OpenSSH-Server-In-TCP" -DisplayName "OpenSSH Server (sshd)" -Enabled True `
      -Direction Inbound -Protocol TCP -Action Allow -LocalPort 22 | Out-Null
  }
  Info "SSH ready. On the controller add this PC as: win:$env:USERNAME@$env:COMPUTERNAME"
}

switch ($Command) {
  "init"       { Cmd-Init }
  "install"    { Cmd-Install }
  "start"      { Cmd-Start }
  "restart"    { Cmd-Start }
  "stop"       { Cmd-Stop }
  "status"     { Cmd-Status }
  "logs"       { Cmd-Logs }
  "tune"       { Cmd-Tune $Arg }
  "uninstall"  { Cmd-Uninstall }
  "enable-ssh" { Cmd-EnableSsh }
  default {
    Write-Host "MONMINE for Windows - commands: init | install | start | stop | restart | status | logs | tune [sec] | uninstall | enable-ssh"
  }
}
