param(
    [Parameter(Mandatory)]
    [string]$Client
)

$ErrorActionPreference = 'Stop'
$Client = (Resolve-Path $Client).Path
$installed = Join-Path $env:ProgramFiles 'RustDesk\rustdesk.exe'
$registry = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\RustDesk'

function Invoke-Client([string]$Executable, [string]$Argument, [switch]$CaptureCredential) {
    $start = [Diagnostics.ProcessStartInfo]::new($Executable, $Argument)
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $process = [Diagnostics.Process]::Start($start)
    try {
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $null = $process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit(180000)) {
            $process.Kill()
            throw "Time limit exceeded for $Argument"
        }
        if ($CaptureCredential) {
            if ($process.ExitCode -ne 0 -or -not $stdout.Wait(5000)) {
                throw 'The installed service did not complete password enrollment.'
            }
            return $stdout.Result
        }
        if ($process.ExitCode -ne 0 -or ($stdout.Wait(5000) -and $stdout.Result.Contains('Failed with error:'))) {
            throw "Command failed: $Argument"
        }
    } finally {
        $process.Dispose()
    }
}

function Read-Enrollment([string]$Output) {
    $credential = [regex]::Match($Output, '(?m)^DIALO_PASSWORD_CREATED ([A-Za-z0-9_-]+) ([A-Za-z0-9_-]{9})\r?$')
    if (-not $credential.Success) {
        throw 'The installer did not return a valid ID and a nine-character password.'
    }
    return $credential.Groups[2].Value
}

function Assert-NoEnrollment {
    $result = Invoke-Client $installed '--dialo-provision-password' -CaptureCredential
    if ($result -cnotmatch '(?m)^DIALO_PASSWORD_EXISTS\r?$') {
        throw 'An existing installation allowed password enrollment a second time.'
    }
}

if (Test-Path $installed) {
    throw 'This test requires a clean, disposable Windows runner.'
}
New-NetFirewallRule -DisplayName 'Diálo installer test isolation' -Direction Outbound -Program $installed -Action Block | Out-Null

Invoke-Client $Client '--silent-install'
$first = Read-Enrollment (Invoke-Client $installed '--dialo-provision-password' -CaptureCredential)
Assert-NoEnrollment
Write-Host 'Fresh installation provisioned a nine-character password once.'

Invoke-Client $Client '--silent-install'
Assert-NoEnrollment
Write-Host 'Installing over an existing installation preserved the enrollment.'

# The native uninstaller stops its own process before the elevated cleanup ends.
Start-Process -FilePath $installed -ArgumentList '--uninstall'
$deadline = [DateTime]::UtcNow.AddSeconds(120)
while ((Test-Path (Split-Path $installed)) -or (Test-Path $registry)) {
    if ([DateTime]::UtcNow -ge $deadline) {
        throw 'The native uninstaller did not remove the program and its registration.'
    }
    Start-Sleep -Milliseconds 500
}

Invoke-Client $Client '--silent-install'
$second = Read-Enrollment (Invoke-Client $installed '--dialo-provision-password' -CaptureCredential)
if ($second -ceq $first) {
    throw 'Reinstalling after uninstall did not rotate the permanent password.'
}
Assert-NoEnrollment
Write-Host 'The native uninstall and reinstall provisioned a new nine-character password once.'
