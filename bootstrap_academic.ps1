[CmdletBinding()]
param([string]$InstallRoot = (Join-Path $env:LOCALAPPDATA 'F0-Mentor-Academic'))

$ErrorActionPreference = 'Stop'
$release = 'academic-one-command-2026-12-01-v2'
$archiveUrl = "https://github.com/quangtruong229/F0-Mentor-Academic/releases/download/$release/F0-Mentor-Complete-Submission.zip"
$archiveSeal = '0ae93e800035d0f03306b5bb90cd1e1dc3c59ce014f24c6df4646a65e05ea6b3'
$listSeal = '0917b136200315b27614c8a4fd1fb868d6712bae51b0de91c64ef3dbfe9bef4c'

function Test-Python312([string]$Path) {
    if (!$Path -or !(Test-Path -LiteralPath $Path -PathType Leaf)) { return $false }
    $ErrorActionPreference = 'Continue'
    & $Path -I -B -c 'import sys; raise SystemExit(sys.version_info[:2] != (3,12))' 2>$null | Out-Null
    return $LASTEXITCODE -eq 0
}

function Find-Python312 {
    $ErrorActionPreference = 'Continue'
    $candidates = @()
    foreach ($commandName in @('py.exe', 'python.exe')) {
        $command = Get-Command $commandName -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (!$command) { continue }
        if ($commandName -eq 'py.exe') {
            $located = & $command.Source -3.12 -I -B -c 'import sys; print(sys.executable)' 2>$null
            if ($LASTEXITCODE -eq 0 -and $located) { $candidates += [string]($located | Select-Object -Last 1) }
        } elseif ($command.Source -notlike '*\Microsoft\WindowsApps\*') {
            $candidates += $command.Source
        }
    }
    foreach ($key in @(
        'HKCU:\Software\Python\PythonCore\3.12\InstallPath',
        'HKLM:\Software\Python\PythonCore\3.12\InstallPath',
        'HKLM:\Software\WOW6432Node\Python\PythonCore\3.12\InstallPath'
    )) {
        if (Test-Path -LiteralPath $key) {
            $item = Get-Item -LiteralPath $key
            $exe = $item.GetValue('ExecutablePath')
            $install = $item.GetValue('')
            if ($exe) { $candidates += [string]$exe }
            if ($install) { $candidates += Join-Path $install 'python.exe' }
        }
    }
    foreach ($base in @($env:LOCALAPPDATA, $env:ProgramFiles, [Environment]::GetEnvironmentVariable('ProgramFiles(x86)'))) {
        if ($base) { $candidates += Join-Path $base 'Programs\Python\Python312\python.exe' }
    }
    if ($env:ProgramFiles) { $candidates += Join-Path $env:ProgramFiles 'Python312\python.exe' }
    foreach ($candidate in ($candidates | Select-Object -Unique)) {
        if (Test-Python312 $candidate) { return $candidate }
    }
    return $null
}

function Get-ProductPython {
    $python = Find-Python312
    if ($python) { return $python }
    $winget = Get-Command winget.exe -CommandType Application -ErrorAction SilentlyContinue
    if (!$winget) {
        throw 'Python 3.12 va winget chua san sang. Hay cai Python 3.12 tu python.org, sau do chay lai cung cau lenh.'
    }
    $consent = Read-Host 'Can Python 3.12. Cho phep winget cai cho tai khoan hien tai va chap nhan dieu khoan nguon/goi? Go Y de dong y'
    if ($consent -notmatch '^(y|yes)$') {
        throw 'Da huy cai Python. Hay tu cai Python 3.12 hoac chay lai va dong y.'
    }
    & $winget.Source install --id Python.Python.3.12 --exact --source winget --scope user --no-upgrade --disable-interactivity --accept-package-agreements --accept-source-agreements | Out-Host
    $result = $LASTEXITCODE
    $python = Find-Python312
    if (!$python) {
        throw "Khong tim thay Python 3.12 sau winget (ma $result). Hay cai tu python.org, sau do chay lai cung cau lenh."
    }
    return $python
}

function Assert-DiskSpace([string]$Root) {
    $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($Root))
    if (!$drive.IsReady -or $drive.AvailableFreeSpace -lt 2GB) {
        throw "Khong du dung luong o $($drive.Name). Can it nhat 2 GiB trong cho lan cai dau."
    }
}

function Receive-Archive([string]$Uri, [string]$Path, [string]$Expected) {
    $curl = Get-Command curl.exe -CommandType Application -ErrorAction SilentlyContinue
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            if ($curl) {
                & $curl.Source --fail --silent --show-error --location --connect-timeout 15 --max-time 150 --output $Path $Uri
                if ($LASTEXITCODE -ne 0) { throw "curl exited $LASTEXITCODE" }
            } else {
                Invoke-WebRequest -UseBasicParsing -Uri $Uri -OutFile $Path -TimeoutSec 150
            }
            if ((Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -ine $Expected) {
                throw [IO.InvalidDataException]::new('SHA-256 cua ZIP sai. Goi tai ve da bi tu choi.')
            }
            return
        } catch [IO.InvalidDataException] {
            throw
        } catch {
            if ($attempt -eq 3) { throw 'Tai ZIP that bai sau 3 lan. Hay kiem tra Internet va chay lai.' }
            Write-Host "Tai bi gian doan. Dang thu lai ($attempt/3)..."
            Start-Sleep -Seconds $attempt
        }
    }
}

function Assert-ProductLayout([string]$Root, [string]$Expected) {
    $list = Join-Path $Root 'SHA256SUMS.txt'
    if (!(Test-Path -LiteralPath $list -PathType Leaf) -or
        (Get-FileHash -LiteralPath $list -Algorithm SHA256).Hash -ine $Expected) {
        throw 'Danh sach SHA-256 cua san pham khong hop le.'
    }
    foreach ($line in (Get-Content -LiteralPath $list)) {
        if ($line -notmatch '^([a-f0-9]{64})  ([^:]+)$') { throw 'Dong checksum khong hop le.' }
        $expectedFile, $relative = $Matches[1], $Matches[2]
        if ([IO.Path]::IsPathRooted($relative) -or ($relative -split '[\\/]') -contains '..') {
            throw 'Duong dan checksum khong hop le.'
        }
        $file = Join-Path $Root $relative
        if (!(Test-Path -LiteralPath $file -PathType Leaf) -or
            (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ine $expectedFile) {
            throw "Tep san pham bi thieu hoac thay doi: $relative"
        }
    }
    foreach ($name in @(
        'START_ACADEMIC.bat','RUN_VERIFICATION.bat','INSTALL_REQUIREMENTS.bat','F0-Mentor-Final\requirements.txt',
        'F0-Mentor-Academic-Full-Data\manifest.json','F0-Mentor-Academic-Full-Data\academic_full.sqlite3'
    )) {
        if (!(Test-Path -LiteralPath (Join-Path $Root $name) -PathType Leaf)) { throw "Thieu $name" }
    }
}

try {
    if ($env:OS -ne 'Windows_NT') { throw 'Bo cai nay chay tren Windows.' }
    $InstallRoot = [IO.Path]::GetFullPath($InstallRoot)
    $product = Join-Path $InstallRoot $release
    $marker = Join-Path $product '.f0-release-sha256'
    $reuse = $false
    if (Test-Path -LiteralPath $product) {
        if (!(Test-Path -LiteralPath $marker -PathType Leaf) -or (Get-Content -LiteralPath $marker -Raw).Trim() -ine $archiveSeal) {
            throw "Thu muc co san chua duoc nhan dien la ban cai F0-Mentor nay: $product"
        }
        try {
            Assert-ProductLayout $product $listSeal
            $reuse = $true
        } catch {
            Assert-DiskSpace $InstallRoot
            $backup = "$product-backup-$([guid]::NewGuid().ToString('N'))"
            [IO.Directory]::Move($product, $backup)
            Write-Host "Da giu lai ban cai cu tai $backup"
        }
    }
    $candidate = Join-Path $product 'F0-Mentor-Final\.venv\Scripts\python.exe'
    if (Test-Python312 $candidate) {
        $env:F0_PYTHON312 = $candidate
    } else {
        if (!$reuse) { Assert-DiskSpace $InstallRoot }
        $env:F0_PYTHON312 = Get-ProductPython
    }
    [IO.Directory]::CreateDirectory($InstallRoot) | Out-Null
    if ($reuse) {
        Write-Host "Using verified installed release: $release"
    } else {
        $nonce = [guid]::NewGuid().ToString('N')
        $archive = Join-Path $InstallRoot ".download-$nonce.zip"
        $stage = Join-Path $InstallRoot ".extract-$nonce"
        try {
            Write-Host "Downloading release: $release"
            Receive-Archive $archiveUrl $archive $archiveSeal
            Expand-Archive -LiteralPath $archive -DestinationPath $stage
            $extracted = Join-Path $stage 'F0-Mentor-Complete-Submission'
            Assert-ProductLayout $extracted $listSeal
            [IO.File]::WriteAllText((Join-Path $extracted '.f0-release-sha256'), $archiveSeal)
            [IO.Directory]::Move($extracted, $product)
        } finally {
            if (Test-Path -LiteralPath $archive -PathType Leaf) { Remove-Item -LiteralPath $archive -Force }
            if ((Test-Path -LiteralPath $stage -PathType Container) -and !(Get-ChildItem -LiteralPath $stage -Force)) {
                Remove-Item -LiteralPath $stage -Force
            }
        }
    }
    $env:TEMP = Join-Path $InstallRoot 'setup-temp'
    $env:TMP = $env:TEMP
    [IO.Directory]::CreateDirectory($env:TEMP) | Out-Null
    & (Join-Path $product 'START_ACADEMIC.bat')
    exit $LASTEXITCODE
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
