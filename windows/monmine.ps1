<#
  MONMINE for Windows 10/11 (64-bit).

  You normally don't run this directly: double-click monmine.cmd (or type
  `monmine` in a terminal after the first setup). It
    * asks for administrator rights (needed for the background service),
    * installs Python if it's missing (MONMINE's interface and daemon),
    * downloads the official XMRig and verifies its SHA-256 checksum,
  and then opens the same MONMINE terminal UI as on Mac and Linux.

  Service commands used by the UI: install | start | stop | restart | logs |
  tune [sec] | update | uninstall | remove.  Compatible with Windows PowerShell 5.1.
#>
param([Parameter(ValueFromRemainingArguments = $true)][string[]]$CliArgs)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # makes downloads fast on PowerShell 5.1
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

$Root      = Split-Path -Parent $PSScriptRoot
$Conf      = Join-Path $Root "monmine.conf"
$LocalConf = Join-Path $Root "monmine.local.conf"
$BinDir    = Join-Path $Root "build\bin"
$XmrigExe  = Join-Path $BinDir "xmrig.exe"
$LogDir    = Join-Path $Root "logs"
$LogFile   = Join-Path $LogDir "xmrig.log"
$DaemonLog = Join-Path $LogDir "daemon.log"
$TaskName  = "MONMINE"
if (-not $CliArgs) { $CliArgs = @() }
$Command   = if ($CliArgs.Count -gt 0) { $CliArgs[0] } else { "" }
$Rest      = if ($CliArgs.Count -gt 1) { $CliArgs[1..($CliArgs.Count - 1)] } else { @() }

function Ok($m)   { Write-Host "  [OK] $m" -ForegroundColor Green }
function Step($m) { Write-Host "  --> $m" -ForegroundColor DarkYellow }
function Warn($m) { Write-Host "  [!] $m" -ForegroundColor Yellow }
function Die($m)  { Write-Host "  [X] $m" -ForegroundColor Red; Read-Host "  Press Enter to close" | Out-Null; exit 1 }

# -- admin --------------------------------------------------------------------
function Test-Admin {
  $p = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
  return $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}
if (-not (Test-Admin)) {
  # Re-open this script elevated (UAC prompt), with the same arguments.
  $argList = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$PSCommandPath`"") + ($CliArgs | ForEach-Object { "`"$_`"" })
  try { Start-Process powershell -Verb RunAs -ArgumentList $argList -Wait }
  catch { Write-Host "MONMINE needs administrator rights to install its background service." -ForegroundColor Red }
  exit
}
if (-not [Environment]::Is64BitOperatingSystem) { Die "Monero mining needs 64-bit Windows." }

# -- config helpers -----------------------------------------------------------
function Read-Conf {
  $h = @{ XMRIG_VERSION = "v6.27.0"; THREADS = "auto"; HUB_PORT = "8080"; ROLE = "" }
  foreach ($path in @($Conf, $LocalConf)) {
    if (-not (Test-Path $path)) { continue }
    foreach ($line in Get-Content $path) {
      if ($line -match '^\s*([A-Z_][A-Z0-9_]*)=(.*)$') {
        $v = $Matches[2].Trim()
        if ($v -match '^"(.*)"$') { $v = $Matches[1] }
        $h[$Matches[1]] = $v
      }
    }
  }
  return $h
}
function Set-LocalValue($key, $value) {
  $lines = @()
  if (Test-Path $LocalConf) { $lines = @(Get-Content $LocalConf | Where-Object { $_ -notmatch "^$key=" }) }
  $lines += "$key=`"$value`""
  [IO.File]::WriteAllLines($LocalConf, [string[]]$lines)
}

# -- Python -------------------------------------------------------------------
function Test-Python($exe) {
  if (-not $exe -or -not (Test-Path $exe)) { return $false }
  if ($exe -like "*\WindowsApps\*") { return $false }   # Store alias: not usable by the SYSTEM service
  try { $v = & $exe -c "import sys; print(sys.version_info >= (3, 7))" 2>$null; return ($v -eq "True") } catch { return $false }
}
function Find-Python {
  $c = Read-Conf
  if (Test-Python $c.PYTHON) { return $c.PYTHON }
  $cands = @()
  try { $cands += (& py -3 -c "import sys; print(sys.executable)" 2>$null) } catch {}
  foreach ($n in "python", "python3") { $cmd = Get-Command $n -ErrorAction SilentlyContinue; if ($cmd) { $cands += $cmd.Source } }
  $cands += Get-ChildItem "$env:ProgramFiles\Python3*\python.exe" -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName }
  foreach ($p in $cands) { if (Test-Python $p) { return $p } }
  return $null
}
function Ensure-Python {
  $py = Find-Python
  if ($py) { Set-LocalValue "PYTHON" $py; return $py }
  Step "Installing Python (MONMINE's interface and background service use it)"
  $installed = $false
  if (Get-Command winget -ErrorAction SilentlyContinue) {
    Step "Using winget (this can take a few minutes)..."
    try {
      winget install -e --id Python.Python.3.12 --scope machine --silent --accept-package-agreements --accept-source-agreements | Out-Null
      $installed = $true
    } catch { $installed = $false }
  }
  $py = Find-Python
  if (-not $py) {
    $url = "https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe"
    $tmp = Join-Path $env:TEMP "python-installer.exe"
    Step "Downloading Python from python.org"
    Invoke-WebRequest $url -OutFile $tmp -UseBasicParsing
    Start-Process $tmp -ArgumentList "/quiet InstallAllUsers=1 PrependPath=1 Include_test=0" -Wait
    Remove-Item $tmp -ErrorAction SilentlyContinue
    $py = Find-Python
  }
  if (-not $py) { Die "Couldn't install Python. Install it from python.org (tick 'Install for all users'), then run monmine again." }
  Set-LocalValue "PYTHON" $py
  Ok "Python ready"
  return $py
}

# -- XMRig (official release, checksum-verified) -----------------------------
function Install-Xmrig {
  $c = Read-Conf
  $ver = $c.XMRIG_VERSION.TrimStart("v")
  Remove-WinRing0
  if ((Test-MinerPresent) -and ((& $XmrigExe --version 2>$null | Select-Object -First 1) -match [regex]::Escape($ver))) { return }
  $arch = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "arm64" } else { "x64" }
  $zip = "xmrig-$ver-windows-$arch.zip"
  $base = "https://github.com/xmrig/xmrig/releases/download/v$ver"
  $tmp = Join-Path $env:TEMP "monmine-xmrig"
  Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
  New-Item -ItemType Directory -Force $tmp, $BinDir | Out-Null
  Step "Downloading the official XMRig $ver"
  Invoke-WebRequest "$base/$zip" -OutFile (Join-Path $tmp $zip) -UseBasicParsing
  Invoke-WebRequest "$base/SHA256SUMS" -OutFile (Join-Path $tmp "SHA256SUMS") -UseBasicParsing
  $line = Select-String -Path (Join-Path $tmp "SHA256SUMS") -Pattern ([regex]::Escape($zip)) | Select-Object -First 1
  $expected = if ($line) { $line.Line.Split(" ")[0].ToLower() } else { "" }
  $actual = (Get-FileHash (Join-Path $tmp $zip) -Algorithm SHA256).Hash.ToLower()
  if (-not $expected -or $expected -ne $actual) { Die "Checksum mismatch for $zip - not installing." }
  Ok "Checksum verified"
  Expand-Archive (Join-Path $tmp $zip) -DestinationPath $tmp -Force
  Get-Process xmrig -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $XmrigExe } | Stop-Process -Force
  # Only xmrig.exe: the WinRing0 driver in the ZIP is a known-vulnerable kernel driver
  # that Windows Security blocks (HackTool:Win64/WinRing0). It only gave a small speed-up.
  Copy-Item (Join-Path $tmp "xmrig-$ver\xmrig.exe") $BinDir -Force
  Remove-Item -Recurse -Force $tmp
  Set-LocalValue "MIN_DONATE" "1"   # the official binary has a 1% minimum dev fee
  Start-Sleep -Seconds 3            # give Windows Security its look at the new file
  if (-not (Test-MinerPresent)) { Open-WindowsSecurity; Die "Windows Security removed the miner. Allow it (steps above), then type: monmine" }
  Ok "XMRig ready"
}

# -- Windows Security ----------------------------------------------------------
function Remove-WinRing0 {
  # earlier versions installed the WinRing0 driver next to xmrig.exe; Windows Security flags it
  Get-ChildItem $BinDir -Filter "WinRing0*" -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
}

function Test-MinerPresent {
  if (-not (Test-Path $XmrigExe)) { return $false }
  try { $v = & $XmrigExe --version 2>$null | Select-Object -First 1 } catch { return $false }
  return [bool]($v -match "XMRig")
}

function Show-DefenderHelp {
  Write-Host ""
  Warn "Windows Security reports every Monero miner as a threat (Trojan/CoinMiner)."
  Write-Host "      To let MONMINE's miner run on this PC:"
  Write-Host "        1. Open Windows Security > Virus & threat protection > Protection history"
  Write-Host "        2. Click the entry for xmrig.exe (CoinMiner) > Actions > Allow on device"
  Write-Host "           (if it says Quarantined, choose Restore)"
  Write-Host "        3. Open a new terminal and type: monmine"
  Write-Host ""
}

# MONMINE never changes Windows Security settings itself. If Windows removes the
# miner, the user allows it in Windows Security (we open the page for them).
function Open-WindowsSecurity {
  Show-DefenderHelp
  try { Start-Process "windowsdefender://threat" } catch {}
}

# -- background service: scheduled task as SYSTEM at boot ---------------------
function Register-Daemon {
  $py = Ensure-Python
  $pyw = Join-Path (Split-Path $py) "pythonw.exe"      # no console window
  if (-not (Test-Path $pyw)) { $pyw = $py }
  $daemon = Join-Path $Root "lib\daemon.py"
  $action = New-ScheduledTaskAction -Execute $pyw -Argument "`"$daemon`" --logfile `"$DaemonLog`"" -WorkingDirectory $Root
  $trigger = New-ScheduledTaskTrigger -AtStartup
  # SYSTEM holds "Lock pages in memory" (huge pages) and can load the MSR driver.
  $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
  $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
      -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
      -StartWhenAvailable -MultipleInstances IgnoreNew -Priority 4
  Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal `
      -Settings $settings -Force | Out-Null
}

function Stop-Miners {
  Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
  Get-Process xmrig -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $XmrigExe } | Stop-Process -Force
  # the daemon itself (pythonw running our daemon.py)
  Get-CimInstance Win32_Process -Filter "Name like 'python%'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*$Root\lib\daemon.py*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

function Add-ToPath {
  $path = [Environment]::GetEnvironmentVariable("Path", "Machine")
  if (($path -split ";") -notcontains $Root) {
    [Environment]::SetEnvironmentVariable("Path", "$path;$Root", "Machine")
    Ok "You can now type 'monmine' in any new terminal"
  }
}

function Set-PrivateNetwork {
  # Windows blocks PCs from finding each other on networks marked "Public".
  try {
    $public = @(Get-NetConnectionProfile -ErrorAction Stop | Where-Object { $_.NetworkCategory -eq "Public" })
  } catch { return }
  if ($public.Count -eq 0) { return }
  Write-Host ""
  Warn "Your network '$($public[0].Name)' is set to Public, which stops your PCs from finding each other."
  $ans = Read-Host "  Switch it to Private? Recommended for your home Wi-Fi (Y/n)"
  if ($ans -eq "" -or $ans -match "^[yY]") {
    foreach ($p in $public) { Set-NetConnectionProfile -InterfaceIndex $p.InterfaceIndex -NetworkCategory Private }
    Ok "Network set to Private"
  } else {
    Warn "Left as Public: if PCs can't connect, change it in Settings > Network > Properties > Private."
  }
}

function Set-Firewall($c) {
  # A "Cancel" on an old Windows firewall prompt leaves a Block rule for Python,
  # which beats any Allow rule: PCs would never hear the hub. Remove those.
  $py = Find-Python
  if ($py) {
    $progs = @($py, (Join-Path (Split-Path $py) "pythonw.exe"))
    try {
      Get-NetFirewallApplicationFilter -ErrorAction Stop | Where-Object { $progs -contains $_.Program } |
        Get-NetFirewallRule | Where-Object { $_.Action -eq "Block" -and $_.Direction -eq "Inbound" } |
        Remove-NetFirewallRule -ErrorAction SilentlyContinue
    } catch {}
  }
  Get-NetFirewallRule -DisplayName "MONMINE hub*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
  if ($c.ROLE -ne "hub") { return }
  Step "Firewall: allowing PCs on your network to reach this hub"
  # LocalSubnet only (never the internet), on every network type, so it also works
  # if the network stays "Public". 8080-8089: the hub moves up if 8080 is busy.
  New-NetFirewallRule -DisplayName "MONMINE hub (TCP)" -Direction Inbound -Protocol TCP -LocalPort "8080-8089" `
    -RemoteAddress LocalSubnet -Action Allow -Profile Any | Out-Null
  New-NetFirewallRule -DisplayName "MONMINE hub discovery (UDP)" -Direction Inbound -Protocol UDP -LocalPort 18089 `
    -RemoteAddress LocalSubnet -Action Allow -Profile Any | Out-Null
}

function Cmd-Install {
  $c = Read-Conf
  New-Item -ItemType Directory -Force $LogDir | Out-Null
  Install-Xmrig
  Step "Power: never sleep or hibernate while plugged in (battery settings unchanged)"
  powercfg /change standby-timeout-ac 0 | Out-Null
  powercfg /change hibernate-timeout-ac 0 | Out-Null
  if ($c.LAPTOP -eq "1") {
    # Closing the lid does nothing while charging, so the laptop keeps mining.
    # On battery the lid works as before (and MONMINE rests on battery anyway).
    Step "Laptop: keeps mining with the lid closed while plugged in"
    powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0 | Out-Null
    powercfg /setactive SCHEME_CURRENT | Out-Null
  }
  Set-PrivateNetwork
  Set-Firewall $c
  Register-Daemon
  Cmd-Start
  Add-ToPath
}

function Cmd-Start {
  if (-not (Test-Path $XmrigExe)) { Install-Xmrig }
  if (-not (Test-MinerPresent)) { Open-WindowsSecurity; Die "The miner can't run: Windows Security removed or blocked it. Allow it (steps above), then type: monmine" }
  if (-not (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue)) { Register-Daemon }
  Stop-Miners
  Enable-ScheduledTask -TaskName $TaskName | Out-Null
  Start-ScheduledTask -TaskName $TaskName
  Ok "MONMINE is running on this PC (starts automatically at boot)"
}

function Cmd-Stop {
  if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Stop-Miners
    Disable-ScheduledTask -TaskName $TaskName | Out-Null   # stays off after reboot
  }
  Ok "Stopped on this PC (stays off after reboot until you start it again)"
}

function Cmd-Logs {
  New-Item -ItemType Directory -Force $LogDir | Out-Null
  Write-Host "-- daemon --"; if (Test-Path $DaemonLog) { Get-Content $DaemonLog -Tail 15 }
  Write-Host "-- miner (Ctrl+C to exit) --"
  if (-not (Test-Path $LogFile)) { New-Item -ItemType File $LogFile | Out-Null }
  Get-Content $LogFile -Tail 40 -Wait
}

function Cmd-Tune($secs) {
  if (-not $secs) { $secs = 75 }
  Install-Xmrig
  $cpus = @(Get-CimInstance Win32_Processor)
  $phys = ($cpus | Measure-Object NumberOfCores -Sum).Sum
  $logical = ($cpus | Measure-Object NumberOfLogicalProcessors -Sum).Sum
  $l3 = [int](($cpus | Measure-Object L3CacheSize -Sum).Sum / 2048)    # RandomX: ~2 MB of L3 per thread
  $cands = @($phys, [int](($phys + $logical) / 2), $logical, $l3) | Where-Object { $_ -gt 0 -and $_ -le $logical } |
           Sort-Object -Unique
  $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
  $wasRunning = $task -and $task.State -eq "Running"
  if ($wasRunning) { Step "Pausing mining while benchmarking"; Stop-Miners }
  Step "Benchmarking thread counts ($secs s each)"
  $best = 0.0; $bestT = 0
  foreach ($t in $cands) {
    $log = Join-Path $env:TEMP "monmine-bench-$t.log"; Remove-Item $log -ErrorAction SilentlyContinue
    $p = Start-Process $XmrigExe -ArgumentList "--bench=10M --threads=$t --print-time=10 --no-color --log-file=`"$log`"" `
         -WindowStyle Hidden -PassThru
    Start-Sleep -Seconds $secs
    Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    $hr = 0.0
    $m = Select-String -Path $log -Pattern 'speed 10s/60s/15m ([0-9.]+)' -ErrorAction SilentlyContinue | Select-Object -Last 1
    if ($m) { $hr = [double]$m.Matches[0].Groups[1].Value }
    Write-Host ("      {0,3} threads  {1,10} H/s" -f $t, $hr)
    if ($hr -gt $best) { $best = $hr; $bestT = $t }
  }
  if ($bestT -eq 0) { Die "Benchmark produced no results." }
  Set-LocalValue "THREADS" "$bestT"
  Ok "Fastest: $bestT threads at $best H/s (saved)"
  if ($wasRunning) { Cmd-Start }
}

function Cmd-Update {
  Step "Updating MONMINE"
  $py = Ensure-Python
  & $py (Join-Path $Root "lib\update.py")
  if ($LASTEXITCODE -ne 0) { Die "Update failed (see above). Check the internet connection and try again." }
  Install-Xmrig
  $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
  if ($task -and $task.State -ne "Disabled") { Cmd-Start }
  Ok "Up to date"
}

function Cmd-Uninstall {
  Stop-Miners
  Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
  Get-NetFirewallRule -DisplayName "MONMINE hub*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
  $path = [Environment]::GetEnvironmentVariable("Path", "Machine")
  [Environment]::SetEnvironmentVariable("Path", (($path -split ";") | Where-Object { $_ -and $_ -ne $Root }) -join ";", "Machine")
  powercfg /change standby-timeout-dc 15 | Out-Null   # undo "stay awake: until switched off"
  if ((Read-Conf).LAPTOP -eq "1") {   # lid closes = sleep again while charging
    powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 1 | Out-Null
    powercfg /setdcvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 1 | Out-Null
    powercfg /setactive SCHEME_CURRENT | Out-Null
  }
  Ok "MONMINE removed from this PC. Delete the $Root folder to remove everything."
}

function Cmd-Remove {
  # Everything MONMINE put on this PC, then the folder itself (monmine's menu asked first).
  $ok = (Test-Path (Join-Path $Root "lib\mm.py")) -and (Test-Path (Join-Path $Root "monmine.conf.example")) -and
        ($Root -ne $env:USERPROFILE) -and ($Root.TrimEnd("\").Length -gt 3)
  if (-not $ok) { Die "$Root doesn't look like a MONMINE folder; not deleting anything." }
  Step "Stopping mining and removing the background service"
  Stop-Miners
  Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
  Get-NetFirewallRule -DisplayName "MONMINE hub*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
  Step "Removing the monmine command"
  foreach ($scope in @("Machine", "User")) {
    $path = [Environment]::GetEnvironmentVariable("Path", $scope)
    if ($path) {
      $new = (($path -split ";") | Where-Object { $_ -and ($_.TrimEnd("\") -ne $Root.TrimEnd("\")) }) -join ";"
      if ($new -ne $path) { [Environment]::SetEnvironmentVariable("Path", $new, $scope) }
    }
  }
  Step "Power settings back to Windows defaults (sleep after 30 min when plugged in)"
  powercfg /change standby-timeout-ac 30 | Out-Null
  powercfg /change hibernate-timeout-ac 0 | Out-Null
  powercfg /change standby-timeout-dc 15 | Out-Null
  if ((Read-Conf).LAPTOP -eq "1") {   # closing the lid sleeps again while charging
    powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 1 | Out-Null
    powercfg /setdcvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 1 | Out-Null
    powercfg /setactive SCHEME_CURRENT | Out-Null
  }
  # MONMINE 3.2 and older added a Windows Security folder exclusion: take it away again
  try { Remove-MpPreference -ExclusionPath $Root, $BinDir -ErrorAction SilentlyContinue } catch {}
  Step "Deleting $Root"
  Set-Location $env:TEMP
  # this window runs from inside the folder: delete it a few seconds after MONMINE closes
  Start-Process cmd.exe -ArgumentList "/c timeout /t 4 /nobreak >nul & rmdir /s /q `"$Root`"" -WindowStyle Hidden
  Ok "MONMINE is completely removed from this PC (the folder disappears in a few seconds)."
  Write-Host "    Left alone (other apps may use it): Python. To remove it too:"
  Write-Host "    Settings > Apps > Installed apps > Python 3.12 > Uninstall."
  exit 0
}

# Already set up? Before the menu opens: drop the old driver, ask about Windows
# Security once, and bring the miner back if Windows Security removed it.
function Repair-Miner {
  if (-not (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue)) { return }   # not set up yet
  Add-ToPath
  Remove-WinRing0
  if (-not (Test-MinerPresent)) {
    Warn "The miner (xmrig.exe) is missing or blocked. Getting it again."
    Install-Xmrig
    Cmd-Start
  }
}

function Open-UI {
  if ($Command -eq "" -or $Command -eq "menu") { Repair-Miner }
  $py = Ensure-Python
  & $py (Join-Path $Root "lib\tui.py") @CliArgs
  exit $LASTEXITCODE
}

switch ($Command) {
  "install"   { Cmd-Install }
  "build"     { Install-Xmrig }
  "defender"  { Open-WindowsSecurity }
  "start"     { Cmd-Start }
  "xmrig"     { Install-Xmrig }   # used by the background service after an update
  "firewall"  { Set-Firewall (Read-Conf); Ok "Done. Check with: monmine doctor" }
  "restart"   { Cmd-Start }
  "stop"      { Cmd-Stop }
  "logs"      { Cmd-Logs }
  "tune"      { Cmd-Tune ($Rest | Select-Object -First 1) }
  "update"    { Cmd-Update }
  "uninstall" { Cmd-Uninstall }
  "remove"    { if ($Rest -contains "--confirmed") { Cmd-Remove } else { Open-UI } }
  "delete"    { if ($Rest -contains "--confirmed") { Cmd-Remove } else { Open-UI } }
  default     { Open-UI }   # menu, setup, dashboard, status, code, wallet, group ...
}
