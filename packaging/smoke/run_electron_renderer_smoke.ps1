$ErrorActionPreference = "Stop"
$repoRoot = (Get-Item -LiteralPath (Join-Path $PSScriptRoot "../..")).FullName
$app = Join-Path $repoRoot ".dist\electron\win-unpacked\Aqua Essence.exe"
$backend = Join-Path (Split-Path $app) "resources\backend\aqua-backend.exe"

function Get-PackagedProcesses {
    # The frozen backend and its solver workers share the same executable.
    # CIM exposes image paths even across 32-bit and 64-bit processes.
    $filter = "Name = 'Aqua Essence.exe' OR Name = 'aqua-backend.exe'"
    Get-CimInstance Win32_Process -Filter $filter -OperationTimeoutSec 5 |
        Where-Object { $_.ExecutablePath -in $app, $backend }
}

if (Get-PackagedProcesses) {
    throw "Close the packaged app from this build before running the renderer smoke."
}

$scratch = Join-Path ([IO.Path]::GetTempPath()) ("aqua-renderer-" + [guid]::NewGuid())
$node = Get-Command node -CommandType Application -TotalCount 1
$startInfo = [Diagnostics.ProcessStartInfo]::new($node.Source)
$startInfo.WorkingDirectory = $repoRoot
$startInfo.RedirectStandardOutput = $true
$startInfo.RedirectStandardError = $true
$startInfo.StandardOutputEncoding = [Text.Encoding]::UTF8
$startInfo.StandardErrorEncoding = [Text.Encoding]::UTF8
foreach ($argument in @(
    (Join-Path $PSScriptRoot "electron_renderer_smoke.cjs"),
    $app
)) {
    $startInfo.ArgumentList.Add($argument)
}

# The shared Electron scenarios create isolated subdirectories under this root.
$startInfo.Environment["TEMP"] = $scratch
$startInfo.Environment["TMP"] = $scratch
$runner = $null
$output = @()
$smokeError = $null
try {
    New-Item -ItemType Directory -Path $scratch | Out-Null
    $runner = [Diagnostics.Process]::Start($startInfo)
    $output = @($runner.StandardOutput.ReadToEndAsync(), $runner.StandardError.ReadToEndAsync())
    # Allow for multiple cold starts and keep teardown inside the workflow's twelve minutes.
    if (-not $runner.WaitForExit(660000)) {
        throw "Packaged renderer smoke exceeded its eleven-minute deadline."
    }
    if ($runner.ExitCode -ne 0) {
        throw "Packaged renderer smoke exited with code $($runner.ExitCode)."
    }
} catch {
    $smokeError = $_
} finally {
    if ($runner -and -not $runner.HasExited) {
        Stop-Process -InputObject $runner -ErrorAction SilentlyContinue
        if (-not $runner.WaitForExit(5000)) {
            Write-Warning "The renderer smoke driver did not exit after termination."
        }
    }

    # Electron normally shuts everything down. On a hang or crash, stop the
    # app first, then keep checking for backend/worker processes during teardown.
    try {
        $grace = [Diagnostics.Stopwatch]::StartNew()
        $leftover = @(Get-PackagedProcesses)
        while ($leftover.Count -and -not $smokeError -and $grace.Elapsed.TotalSeconds -lt 3) {
            Start-Sleep -Milliseconds 200
            $leftover = @(Get-PackagedProcesses)
        }
        if ($leftover.Count) {
            $deadline = [Diagnostics.Stopwatch]::StartNew()
            do {
                $processIds = $leftover | Sort-Object Name | Select-Object -ExpandProperty ProcessId
                Stop-Process -Id $processIds -ErrorAction SilentlyContinue
                Start-Sleep -Milliseconds 200
                $leftover = @(Get-PackagedProcesses)
            } while ($leftover.Count -and $deadline.Elapsed.TotalSeconds -lt 10)
            if ($leftover.Count) {
                throw "Packaged Electron, backend or solver-worker processes survived cleanup."
            }
            if (-not $smokeError) {
                $smokeError = "Packaged renderer smoke required forced process cleanup."
            }
            Write-Warning "Stopped leftover packaged smoke processes."
        }
    } finally {
        try {
            foreach ($stream in $output) {
                if ($stream.Wait(2000) -and $stream.Result) {
                    Write-Host $stream.Result.TrimEnd()
                }
            }
        } finally {
            if (Test-Path -LiteralPath $scratch) {
                Remove-Item -LiteralPath $scratch -Recurse -Force
            }
        }
    }
    Write-Host "Renderer smoke cleanup verified no packaged Electron, backend or solver-worker processes remain."
}

if ($smokeError) {
    throw $smokeError
}
