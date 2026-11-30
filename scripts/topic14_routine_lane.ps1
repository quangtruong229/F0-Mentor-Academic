param([ValidateSet('Verify','Plan')][string]$Action='Plan')
$ErrorActionPreference='Stop'
$identity=[Security.Principal.WindowsIdentity]::GetCurrent()
$principal=$identity.Name
$trusted=@($identity.User.Value,'S-1-5-18','S-1-5-32-544','S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464')
$profilePath=[Environment]::GetFolderPath('LocalApplicationData')
$lane=Join-Path $profilePath 'F0-Mentor-EOD'
$file=Join-Path $lane 'EOD_ROUTINE_AUTHORIZATION.json'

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
if(Test-Path -LiteralPath $lane){$original[$lane]=(Check-PathAcl $lane).Sddl}
if(Test-Path -LiteralPath $file){$original[$file]=(Check-PathAcl $file).Sddl}

if($Action -eq 'Plan'){
    [pscustomobject]@{principal=$principal; lane=$lane; profileAncestorCount=$paths.Count; exists=(Test-Path -LiteralPath $file)}
    exit 0
}
if($Action -eq 'Verify'){
    if(-not (Test-Path -LiteralPath $file -PathType Leaf)){exit 2}
    $task=Get-ScheduledTask -TaskPath '\' -TaskName 'F0Mentor-STT14-EOD-V2'
    $repo=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
    $taskUser=[Security.Principal.NTAccount]::new($task.Principal.UserId).Translate([Security.Principal.SecurityIdentifier])
    if($taskUser.Value -ne $identity.User.Value -or $task.Principal.LogonType -ne 'Interactive' -or
       $task.Actions.Count -ne 1 -or $task.Actions[0].WorkingDirectory -ne $repo -or
       $task.Actions[0].Arguments -ne '-B -m data_acquisition_v4.topic14_launcher eod --source scheduled --scope all'){
        exit 3
    }
    exit 0
}

