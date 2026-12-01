param(
    [ValidateSet('Verify','Plan','Register')][string]$Action='Plan',
    [switch]$FullConnected,
    [string]$LocalTime='17:15',
    [switch]$EnableMaintenance
)
$ErrorActionPreference='Stop'
$identity=[Security.Principal.WindowsIdentity]::GetCurrent()
$principal=$identity.Name
$trusted=@($identity.User.Value,'S-1-5-18','S-1-5-32-544','S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464')
$profilePath=[Environment]::GetFolderPath('LocalApplicationData')
$product=Join-Path $profilePath 'F0-Mentor-Full-Connected'
$lane=if($FullConnected){Join-Path $product 'config'}else{Join-Path $profilePath 'F0-Mentor-EOD'}
$file=Join-Path $lane 'EOD_ROUTINE_AUTHORIZATION.json'
$taskName=if($FullConnected){'F0Mentor-Full-Connected-EOD'}else{'F0Mentor-STT14-EOD-V2'}
$arguments=if($FullConnected){'-B -m scripts.full_connected scheduled'}else{'-B -m data_acquisition_v4.topic14_launcher eod --source scheduled --scope all'}
$repo=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$python=Join-Path $repo '.venv\Scripts\python.exe'

function Check-PathAcl([string]$Path,[bool]$AllowCreationByOtherUsers=$false) {
    $element=Get-Item -LiteralPath $Path -Force
    if ($element.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Reparse point in authorization path' }
    $acl=Get-Acl -LiteralPath $Path
    $account=[Security.Principal.NTAccount]::new($acl.Owner)
    if ($account.Translate([Security.Principal.SecurityIdentifier]).Value -notin $trusted) { throw ('Untrusted owner in authorization path: ' + $Path) }
    $mutable=0x500D0150
    if (-not $AllowCreationByOtherUsers) { $mutable=$mutable -bor 0x00000006 }
    foreach($rule in $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])){
        if ($rule.AccessControlType -eq 'Allow' -and (($rule.PropagationFlags -band
            [Security.AccessControl.PropagationFlags]::InheritOnly) -eq 0) -and
            (([int]$rule.FileSystemRights -band $mutable) -ne 0) -and $rule.IdentityReference.Value -notin $trusted){
            throw "Untrusted write or replacement rights in path: $Path"
        }
    }
    return $acl
}

# Check delete-child, delete, write-ACL and ownership through all parent directories.
$paths=@()
for($p=$profilePath; $p; $p=Split-Path -Parent $p){ $paths+=$p }
$original=@{}
foreach($path in $paths){$original[$path]=(Check-PathAcl $path ($path -ne $profilePath)).Sddl}
if($FullConnected -and (Test-Path -LiteralPath $product)){$original[$product]=(Check-PathAcl $product).Sddl}
if(Test-Path -LiteralPath $lane){$original[$lane]=(Check-PathAcl $lane).Sddl}
if(Test-Path -LiteralPath $file){$original[$file]=(Check-PathAcl $file).Sddl}

if($Action -eq 'Plan'){
    [pscustomobject]@{principal=$principal; lane=$lane; profileAncestorCount=$paths.Count; exists=(Test-Path -LiteralPath $file)}
    exit 0
}
if($Action -eq 'Verify'){
    if(-not (Test-Path -LiteralPath $file -PathType Leaf)){exit 2}
    $task=Get-ScheduledTask -TaskPath '\' -TaskName $taskName
    $taskUser=[Security.Principal.NTAccount]::new($task.Principal.UserId).Translate([Security.Principal.SecurityIdentifier])
    if($taskUser.Value -ne $identity.User.Value -or $task.Principal.LogonType -ne 'Interactive' -or
       $task.Actions.Count -ne 1 -or $task.Actions[0].WorkingDirectory -ne $repo -or
       $task.Actions[0].Arguments -ne $arguments -or
       ($FullConnected -and ($task.Actions[0].Execute -ne $python -or $task.Principal.RunLevel -ne 'Limited' -or $task.Settings.MultipleInstances -ne 'IgnoreNew'))){
        exit 3
    }
    exit 0
}

if($Action -eq 'Register'){
    if(!$FullConnected){throw 'Register is available only for Full Connected.'}
    if((Test-Path -LiteralPath $file) -or (Get-ScheduledTask -TaskPath '\' -TaskName $taskName -ErrorAction SilentlyContinue)){
        throw 'Remove the existing Full Connected authorization and task before registering again.'
    }
    if(!(Test-Path -LiteralPath $python -PathType Leaf) -or !(Test-Path -LiteralPath $lane -PathType Container)){
        throw 'Launch Full Connected and configure SSI REST DATA first.'
    }
    Push-Location -LiteralPath $repo
    try { $output=& $python -B -m scripts.full_connected check; $code=$LASTEXITCODE }
    finally { Pop-Location }
    if($code -ne 0){throw 'Full Connected preflight failed.'}
    $status=$output | ConvertFrom-Json
    if(!$status.rest_credentials_configured){throw 'SSI REST DATA credentials are missing.'}
    if((Read-Host "Enable daily SSI EOD for $principal at $LocalTime local time? Type YES") -cne 'YES'){return}
    $time=[datetime]::ParseExact($LocalTime,'HH:mm',[Globalization.CultureInfo]::InvariantCulture)
    $trigger=New-ScheduledTaskTrigger -Daily -At $time
    $settings=New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 12)
    $runAs=New-ScheduledTaskPrincipal -UserId $principal -LogonType Interactive -RunLevel Limited
    $entry=New-ScheduledTaskAction -Execute $python -Argument $arguments -WorkingDirectory $repo
    Register-ScheduledTask -TaskPath '\' -TaskName $taskName -Action $entry -Trigger $trigger -Principal $runAs -Settings $settings | Out-Null
    try {
        $record=[ordered]@{
            enabled=$true; task=$taskName; policy='stt14-sequential-eod-v2'; revision=$status.revision
            principal=$principal; approved_by=$principal; approval_id=[guid]::NewGuid().ToString()
            approved_at=[DateTimeOffset]::Now.ToString('o'); maintenance=$EnableMaintenance.IsPresent
        }
        [IO.File]::WriteAllText($file, ($record | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
        $verification=Start-Process -WindowStyle Hidden -FilePath 'powershell.exe' -ArgumentList @(
            '-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',('"' + $PSCommandPath + '"'),
            '-Action','Verify','-FullConnected'
        ) -Wait -PassThru
        if($verification.ExitCode -ne 0){throw 'Local authorization or task failed verification.'}
    } catch {
        Unregister-ScheduledTask -TaskPath '\' -TaskName $taskName -Confirm:$false
        if(Test-Path -LiteralPath $file){Remove-Item -LiteralPath $file}
        throw
    }
    Write-Output 'Full Connected scheduled EOD configured for the current Windows user.'
}

