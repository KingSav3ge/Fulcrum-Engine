param(
    [ValidateRange(1, 65535)][int]$Port = 8765,
    [switch]$NoBrowser,
    [ValidateRange(2, 60)][int]$StartupWaitSeconds = 25,
    [string]$AppRoot = ''
)

$ErrorActionPreference = 'Stop'

function Read-IrgsHealthJson([string]$Url) {
    $response = $null
    $reader = $null
    try {
        $request = [System.Net.HttpWebRequest]::Create($Url)
        $request.Method = 'GET'
        $request.Proxy = $null
        $request.Timeout = 1200
        $request.ReadWriteTimeout = 1200
        $response = $request.GetResponse()
        $reader = New-Object System.IO.StreamReader($response.GetResponseStream())
        return ($reader.ReadToEnd() | ConvertFrom-Json)
    } catch {
        return $null
    } finally {
        if ($null -ne $reader) { $reader.Dispose() }
        if ($null -ne $response) { $response.Dispose() }
    }
}

function Get-IrgsHostState([int]$HostPort) {
    $baseUrl = "http://127.0.0.1:$HostPort"
    $catalogue = Read-IrgsHealthJson "$baseUrl/api/catalog"
    if ($null -ne $catalogue -and $catalogue.core.id -eq 'IRGS-CORE-3.3' -and
        [string]$catalogue.core.version -eq '3.3' -and $catalogue.core.single_world_per_campaign -eq $true) {
        $session = Read-IrgsHealthJson "$baseUrl/api/campaigns"
        if ($null -ne $session -and $session.PSObject.Properties.Name -contains 'campaigns' -and
            $session.token -is [string] -and $session.token.Length -ge 16) {
            return 'Ready'
        }
    }
    $connection = New-Object System.Net.Sockets.TcpClient
    $pending = $null
    try {
        $pending = $connection.BeginConnect('127.0.0.1', $HostPort, $null, $null)
        if ($pending.AsyncWaitHandle.WaitOne(300)) {
            $connection.EndConnect($pending)
            return 'Occupied'
        }
    } catch {
        # An absent listener is the only condition that permits a new host.
    } finally {
        if ($null -ne $pending) { $pending.AsyncWaitHandle.Close() }
        $connection.Close()
    }
    return 'Stopped'
}

function Confirm-IrgsRelease([string]$PythonPath, [string]$SuiteFolder) {
    $verification = & $PythonPath -B (Join-Path $SuiteFolder 'runtime\irgs.py') verify 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "IRGS could not verify its installed files. No new host was started. Restore the complete release package and try again.`n$($verification -join [Environment]::NewLine)"
    }
}

function Test-IrgsPython([string]$Command, [string[]]$Prefix) {
    # Returns the interpreter path only when it actually runs and is Python 3.12+.
    # The Microsoft Store "python" alias and older installations fail this probe.
    try {
        $probe = & $Command @Prefix -c 'import sys; print(sys.version_info[:2] >= (3, 12)); print(sys.executable)' 2>$null
    } catch {
        return $null
    }
    if ($LASTEXITCODE -ne 0) { return $null }
    $lines = @($probe)
    if ($lines.Count -lt 2 -or ([string]$lines[0]).Trim() -ne 'True') { return $null }
    $path = ([string]$lines[1]).Trim()
    if (-not $path -or -not (Test-Path -LiteralPath $path)) { return $null }
    return $path
}

function Resolve-IrgsPython {
    # A Python packaged with WorldWard (runtime\python beside FulcrumEngine, or beside the App
    # folder in the standalone App) comes first. It must still pass the 3.12+ probe.
    $roots = @(Split-Path $PSScriptRoot -Parent)
    if ($AppRoot) { $roots += (Split-Path $AppRoot -Parent) }
    foreach ($root in $roots) {
        $packaged = Join-Path $root 'runtime\python\python.exe'
        if (Test-Path -LiteralPath $packaged) {
            $path = Test-IrgsPython $packaged @()
            if ($path) { return $path }
        }
    }
    $bundled = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
    if (Test-Path -LiteralPath $bundled) { return $bundled }
    $candidates = @(
        @{Command = 'python'; Prefix = @()},
        @{Command = 'python3'; Prefix = @()},
        @{Command = 'py'; Prefix = @('-3')}
    )
    foreach ($candidate in $candidates) {
        $found = Get-Command $candidate.Command -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $found) { continue }
        $path = Test-IrgsPython $found.Source $candidate.Prefix
        if ($path) { return $path }
    }
    throw ("IRGS needs Python 3.12 or newer, and none was found. No host was started.`n" +
        "Install Python from https://www.python.org/downloads/ and tick 'Add python.exe to PATH', " +
        "then run Start-WorldWard.cmd again. The Microsoft Store 'python' shortcut alone is not enough. " +
        "In a WorldWard folder you can instead run tools\fetch_windows_python.cmd to add a packaged Python.")
}

function Stop-IrgsPreviousHost([int]$HostPort, [string]$LiveFolder) {
    # Every launch starts a fresh host. Stop an earlier WorldWard host only: the one this
    # launcher recorded, or the listener on this port once it answers as an IRGS host.
    # Either way its command line must name server.py; other programs are never stopped.
    $ids = @()
    $metadataPath = Join-Path $LiveFolder 'host_process.json'
    if (Test-Path -LiteralPath $metadataPath) {
        try { $ids += [int]((Get-Content -LiteralPath $metadataPath -Raw | ConvertFrom-Json).process_id) } catch { }
    }
    if ((Get-IrgsHostState $HostPort) -eq 'Ready') {
        try {
            $ids += [int](Get-NetTCPConnection -LocalPort $HostPort -State Listen -ErrorAction Stop |
                Select-Object -First 1 -ExpandProperty OwningProcess)
        } catch { }
    }
    $stopped = $false
    foreach ($id in ($ids | Where-Object { $_ -gt 0 } | Select-Object -Unique)) {
        $process = Get-CimInstance Win32_Process -Filter "ProcessId = $id" -ErrorAction SilentlyContinue
        if ($process -and $process.CommandLine -like '*server.py*') {
            Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
            $stopped = $true
        }
    }
    Remove-Item -LiteralPath $metadataPath -Force -ErrorAction SilentlyContinue
    if ($stopped) {
        $deadline = [DateTime]::UtcNow.AddSeconds(10)
        while ((Get-IrgsHostState $HostPort) -ne 'Stopped' -and [DateTime]::UtcNow -lt $deadline) { Start-Sleep -Milliseconds 200 }
        Write-Host 'Stopped an earlier WorldWard host.'
    }
}

function Start-IrgsWebsite([int]$HostPort, [bool]$OpenBrowser, [int]$WaitSeconds) {
    $suiteFolder = $PSScriptRoot
    $hostFolder = Join-Path (Split-Path $suiteFolder -Parent) 'WorldWard'
    if ($AppRoot) { $hostFolder = $AppRoot }
    $hostEntry = Join-Path $hostFolder 'server.py'
    $liveFolder = Join-Path $suiteFolder 'live'
    $suitePython = Resolve-IrgsPython
    $mutex = New-Object System.Threading.Mutex($false, "Local\IRGS-Core-3.3-Port-$HostPort")
    $held = $false
    $hostProcess = $null
    $metadataPath = Join-Path $liveFolder 'host_process.json'
    try {
        try { $held = $mutex.WaitOne(45000) }
        catch [System.Threading.AbandonedMutexException] { $held = $true }
        if (-not $held) { throw 'IRGS is already starting in another window. Please try again shortly.' }
        [System.IO.Directory]::CreateDirectory($liveFolder) | Out-Null
        Stop-IrgsPreviousHost $HostPort $liveFolder
        if ((Get-IrgsHostState $HostPort) -ne 'Stopped') {
            throw "Another application is using port $HostPort. IRGS has left it running. Close that application or choose a different IRGS port, then try again."
        }
        Confirm-IrgsRelease $suitePython $suiteFolder
        if ((Get-IrgsHostState $HostPort) -ne 'Stopped') {
            throw "Another application is using port $HostPort. IRGS has left it running. Close that application or choose a different IRGS port, then try again."
        }
        $stamp = [DateTime]::UtcNow.ToString('yyyyMMdd-HHmmss-fff') + "-$PID"
        $stdout = Join-Path $liveFolder "host-$stamp-stdout.log"
        $stderr = Join-Path $liveFolder "host-$stamp-stderr.log"
        # The host shares this console, so closing this window ends it. It also ends itself
        # when no WorldWard page has checked in for two minutes.
        $arguments = @('-B', ('"' + $hostEntry + '"'), '--port', [string]$HostPort, '--exit-when-idle', '120')
        $hostProcess = Start-Process -FilePath $suitePython -ArgumentList $arguments -WorkingDirectory $hostFolder `
            -NoNewWindow -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru
        $deadline = [DateTime]::UtcNow.AddSeconds($WaitSeconds)
        $state = 'Stopped'
        do {
            $state = Get-IrgsHostState $HostPort
            if ($state -eq 'Ready') { break }
            $hostProcess.Refresh()
            if ($hostProcess.HasExited) { break }
            Start-Sleep -Milliseconds 250
        } while ([DateTime]::UtcNow -lt $deadline)
        if ($state -ne 'Ready') {
            throw "IRGS did not become ready. Details are in $stderr"
        }
        $metadataTemp = $metadataPath + '.tmp'
        $metadata = @{entry = $hostEntry; process_id = $hostProcess.Id; port = $HostPort} | ConvertTo-Json
        [System.IO.File]::WriteAllText($metadataTemp, $metadata, (New-Object System.Text.UTF8Encoding($false)))
        Move-Item -LiteralPath $metadataTemp -Destination $metadataPath -Force
    } catch {
        if ($null -ne $hostProcess -and -not $hostProcess.HasExited) { Stop-Process -Id $hostProcess.Id -Force -ErrorAction SilentlyContinue }
        throw
    } finally {
        if ($held) { $mutex.ReleaseMutex() }
        $mutex.Dispose()
    }
    $url = "http://127.0.0.1:$HostPort"
    if ($OpenBrowser) { Start-Process -FilePath $url }
    Write-Host "WorldWard is running at $url"
    Write-Host 'Close this window (or press Ctrl+C) to stop it. It also stops by itself about two minutes after the last WorldWard tab closes.'
    try {
        $hostProcess.WaitForExit()
    } finally {
        if (-not $hostProcess.HasExited) { Stop-Process -Id $hostProcess.Id -Force -ErrorAction SilentlyContinue }
        Remove-Item -LiteralPath $metadataPath -Force -ErrorAction SilentlyContinue
    }
    Write-Host 'WorldWard has stopped.'
}

# Dot-sourcing exposes the read-only probe for launcher fixture tests.
if ($MyInvocation.InvocationName -ne '.') {
    try {
        Start-IrgsWebsite -HostPort $Port -OpenBrowser (-not $NoBrowser) -WaitSeconds $StartupWaitSeconds
        exit 0
    } catch {
        Write-Host ''
        Write-Host ('IRGS could not open: ' + $_.Exception.Message) -ForegroundColor Red
        exit 1
    }
}
