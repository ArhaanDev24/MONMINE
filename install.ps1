# MONMINE installer for Windows 10/11. In PowerShell, run:
#   irm https://monmine.vercel.app/install.ps1 | iex
# (same file as https://raw.githubusercontent.com/ArhaanDev24/MONMINE/HEAD/install.ps1)
# Downloads the latest MONMINE into %USERPROFILE%\MONMINE and starts the setup.
# Already installed? It just opens MONMINE (which offers updates by itself).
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

  if (Test-Path (Join-Path $Dest "lib\mm.py")) {
    Say "MONMINE is already installed in $Dest - opening it"
  } else {
    Say "Downloading MONMINE into $Dest"
    $tmp = Join-Path $env:TEMP ("monmine-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Force $tmp | Out-Null
    try {
      $zip = Join-Path $tmp "monmine.zip"
      $ProgressPreference = "SilentlyContinue"   # the progress bar makes downloads very slow in PS 5.1
      Invoke-WebRequest "https://github.com/$Repo/archive/HEAD.zip" -OutFile $zip -UseBasicParsing
      Expand-Archive $zip -DestinationPath $tmp -Force
      $src = Get-ChildItem $tmp -Directory | Select-Object -First 1
      Move-Item $src.FullName $Dest
    } finally {
      Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
    }
    # downloaded files are marked "from the internet"; MONMINE's own scripts must run
    Get-ChildItem $Dest -Recurse -File | Unblock-File
    Say "Downloaded"
  }
  & (Join-Path $Dest "monmine.cmd")
}
