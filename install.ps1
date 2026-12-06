# MONMINE installer for Windows 10/11. In PowerShell, run:
#   irm https://monmine.vercel.app/install.ps1 | iex
# (same file as https://raw.githubusercontent.com/ArhaanDev24/MONMINE/HEAD/install.ps1)
# Downloads the latest MONMINE into %USERPROFILE%\MONMINE and starts the setup.
# Already installed? It updates MONMINE (keeping your settings) and opens it.
& {
  $ErrorActionPreference = "Stop"
  $Repo = if ($env:MONMINE_REPO) { $env:MONMINE_REPO } else { "ArhaanDev24/MONMINE" }
  $Dest = if ($env:MONMINE_DIR) { $env:MONMINE_DIR } else { Join-Path $env:USERPROFILE "MONMINE" }
  function Say($m) { Write-Host "==> $m" -ForegroundColor DarkYellow }

  if (-not [Environment]::Is64BitOperatingSystem) {
    Write-Host "MONMINE needs 64-bit Windows." -ForegroundColor Red
    return
  }
  # Windows PowerShell 5.1 may default to old TLS versions that GitHub refuses
  [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

  $Update = Test-Path (Join-Path $Dest "lib\mm.py")
  if ($Update) {
    Say "Updating MONMINE in $Dest (your settings are kept)"
  } else {
    Say "Downloading MONMINE into $Dest"
  }
  $tmp = Join-Path $env:TEMP ("monmine-" + [guid]::NewGuid().ToString("N"))
  New-Item -ItemType Directory -Force $tmp | Out-Null
  try {
    $zip = Join-Path $tmp "monmine.zip"
    $ProgressPreference = "SilentlyContinue"   # the progress bar makes downloads very slow in PS 5.1
    Invoke-WebRequest "https://github.com/$Repo/archive/HEAD.zip" -OutFile $zip -UseBasicParsing
    Expand-Archive $zip -DestinationPath (Join-Path $tmp "x") -Force
    $src = Get-ChildItem (Join-Path $tmp "x") -Directory | Select-Object -First 1
    if (-not (Test-Path (Join-Path $src.FullName "lib\mm.py"))) { throw "The download doesn't look like MONMINE." }
    if ($Update) {
      # settings, the compiled miner, logs and git data stay as they are
      $keep = @("monmine.conf", "monmine.local.conf", "build", "run", "logs", ".git")
      Get-ChildItem $src.FullName -Force | Where-Object { $keep -notcontains $_.Name } |
        ForEach-Object { Copy-Item $_.FullName -Destination $Dest -Recurse -Force }
    } else {
      New-Item -ItemType Directory -Force (Split-Path $Dest) | Out-Null
      Move-Item $src.FullName $Dest
    }
  } finally {
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
  }
  # downloaded files are marked "from the internet"; MONMINE's own scripts must run
  Get-ChildItem $Dest -Recurse -File | Unblock-File
  Say $(if ($Update) { "Updated" } else { "Downloaded" })
  # `monmine` works in every new terminal, and in this one right away
  $scope = if (([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)) { "Machine" } else { "User" }
  $path = [Environment]::GetEnvironmentVariable("Path", $scope)
  if ((($path -split ";") -notcontains $Dest)) {
    [Environment]::SetEnvironmentVariable("Path", (($path.TrimEnd(";")) + ";" + $Dest), $scope)
  }
  if ((($env:Path -split ";") -notcontains $Dest)) { $env:Path = $env:Path.TrimEnd(";") + ";" + $Dest }
  Say "From now on, just type: monmine"
  & (Join-Path $Dest "monmine.cmd")
}
