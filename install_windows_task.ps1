# Register Whop Clipping Automation in Windows Task Scheduler (runs every 1 hour automatically)
$TaskName = "WhopClippingAutomation"
$WorkDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonExe = Join-Path $WorkDir ".venv\Scripts\python.exe"
$MainScript = Join-Path $WorkDir "main.py"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Virtualenv not found. Run setup.bat first."
    exit 1
}

$Action = New-ScheduledTaskAction -Execute $PythonExe -Argument "`"$MainScript`" run" -WorkingDirectory $WorkDir
$Trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Hours 1)
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force
Write-Host "Scheduled Task '$TaskName' installed! Runs every 1 hour automatically."
