# VideoBoost AI — установка за один запуск (Windows).
# Устанавливает: Python 3.12 (если нет), Visual C++ Redistributable,
# FFmpeg, Real-ESRGAN, RIFE; создаёт ярлыки и запускает приложение.
# Права администратора не нужны (для VC++ может появиться окно UAC).
[CmdletBinding()]
param(
    [switch]$SkipLaunch,   # не запускать приложение после установки
    [switch]$ForceTools    # перескачать bin/ даже если файлы уже есть
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # сильно ускоряет Invoke-WebRequest
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$log  = Join-Path $root 'install_log.txt'
$tmp  = Join-Path $env:TEMP ('videoboost_install_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
'' | Set-Content -LiteralPath $log -Encoding UTF8

function Say([string]$message) {
    $line = '[{0}] {1}' -f (Get-Date -Format 'HH:mm:ss'), $message
    Write-Host $line
    Add-Content -LiteralPath $log -Value $line -Encoding UTF8
}

function Download-File {
    param([string]$Url, [string]$Out, [int]$MinBytes = 1024)
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            Invoke-WebRequest -Uri $Url -OutFile $Out -UseBasicParsing -ErrorAction Stop
            $size = (Get-Item -LiteralPath $Out).Length
            if ($size -lt $MinBytes) { throw "файл подозрительно маленький: $size байт" }
            Say ("  скачано: {0:N1} МБ" -f ($size / 1MB))
            return
        } catch {
            Say "  попытка $attempt не удалась: $($_.Exception.Message)"
            Remove-Item -LiteralPath $Out -Force -ErrorAction SilentlyContinue
            if ($attempt -eq 3) { throw }
        }
    }
}

function Test-Python {
    param([string]$Exe)
    if (-not $Exe -or -not (Test-Path -LiteralPath $Exe -PathType Leaf)) { return $false }
    # Заглушка Microsoft Store из WindowsApps — не настоящий Python.
    if ($Exe -like '*WindowsApps*') { return $false }
    try {
        $major = & $Exe -c "import sys; print(sys.version_info[0])" 2>$null
        return ($LASTEXITCODE -eq 0 -and (($major -join '') -match '3'))
    } catch { return $false }
}

function Find-Python {
    $candidates = @()
    try {
        $viaLauncher = & py -3 -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $viaLauncher) { $candidates += ($viaLauncher -join '').Trim() }
    } catch { }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { $candidates += $cmd.Source }
    $roots = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python'),
        'C:\Python*',
        (Join-Path ${env:ProgramFiles} 'Python*'),
        (Join-Path ${env:ProgramFiles(x86)} 'Python*')
    )
    foreach ($r in $roots) {
        if (-not $r) { continue }
        Get-ChildItem -Path $r -Filter python.exe -Recurse -ErrorAction SilentlyContinue |
            ForEach-Object { $candidates += $_.FullName }
    }
    foreach ($c in ($candidates | Where-Object { $_ } | Select-Object -Unique)) {
        if (Test-Python $c) { return $c }
    }
    return $null
}

try {
    Say '=== Установка VideoBoost AI ==='
    Say "Папка проекта: $root"
    if (-not (Test-Path -LiteralPath (Join-Path $root 'app.py'))) {
        throw 'Не найден app.py — похоже, скопирована не вся папка проекта.'
    }

    # --- 1. Python ----------------------------------------------------------
    $pythonInstalledByUs = $false
    $python = Find-Python
    if ($python) {
        Say "Python уже установлен: $python"
    } else {
        Say 'Python не найден — устанавливаю Python 3.12 (только для этого пользователя)...'
        $pyInstaller = Join-Path $tmp 'python-3.12.7-amd64.exe'
        Download-File 'https://www.python.org/ftp/python/3.12.7/python-3.12.7-amd64.exe' $pyInstaller
        $pyArgs = @('/quiet', '/norestart', 'InstallAllUsers=0', 'PrependPath=1',
                    'Include_pip=0', 'Include_launcher=1', 'Include_test=0', 'Shortcuts=0')
        $process = Start-Process -FilePath $pyInstaller -ArgumentList $pyArgs -Wait -PassThru
        if ($process.ExitCode -ne 0) { throw "Установщик Python завершился с кодом $($process.ExitCode)" }
        # Обновляем PATH в текущем процессе, иначе свежий python не найдётся.
        $env:Path = ([Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
                     [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + $env:Path)
        $python = Find-Python
        if (-not $python) { throw 'Python установлен, но не найден. Перезагрузите ПК и запустите скрипт ещё раз.' }
        $pythonInstalledByUs = $true
        Say "Python установлен: $python"
    }
    $pythonPathFile = Join-Path $root 'python_path.txt'
    [IO.File]::WriteAllText($pythonPathFile, $python, (New-Object Text.UTF8Encoding $false))

    # --- 2. Visual C++ Redistributable --------------------------------------
    $vcInstalledByUs = $false
    $vcKey = 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\X64'
    $vcInfo = Get-ItemProperty -Path $vcKey -ErrorAction SilentlyContinue
    if ($vcInfo -and $vcInfo.Installed -eq 1) {
        Say 'Visual C++ Redistributable уже установлен — пропускаем'
    } else {
        Say 'Устанавливаю Visual C++ Redistributable (нужен нейросетевым бинарникам)...'
        $vcInstaller = Join-Path $tmp 'vc_redist.x64.exe'
        Download-File 'https://aka.ms/vs/17/release/vc_redist.x64.exe' $vcInstaller
        $isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
            [Security.Principal.WindowsBuiltInRole]::Administrator)
        $vcArgs = @('/quiet', '/norestart')
        try {
            if ($isAdmin) {
                $process = Start-Process -FilePath $vcInstaller -ArgumentList $vcArgs -Wait -PassThru
            } else {
                Say '  появится окно UAC — согласитесь на установку'
                $process = Start-Process -FilePath $vcInstaller -ArgumentList $vcArgs -Verb RunAs -Wait -PassThru
            }
            $vcInstalledByUs = $true
            if ($process.ExitCode -in 0, 3010) {
                Say 'Visual C++ Redistributable установлен'
            } else {
                Say "ВНИМАНИЕ: VC++ завершился с кодом $($process.ExitCode). Если нейросети не запустятся, переустановите VC++ вручную."
            }
        } catch {
            Say "ВНИМАНИЕ: не удалось установить VC++ ($($_.Exception.Message)). Продолжаем — бинарники могут не запуститься."
        }
    }

    # --- 3. FFmpeg / Real-ESRGAN / RIFE -------------------------------------
    Say 'Устанавливаю FFmpeg, Real-ESRGAN и RIFE (самая большая часть, ~650 МБ)...'
    $setup = Join-Path $root 'setup_windows.ps1'
    if (-not (Test-Path -LiteralPath $setup)) { throw "Не найден $setup" }
    if ($ForceTools) {
        & $setup -Force
    } else {
        & $setup
    }
    if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne $null) {
        throw "setup_windows.ps1 завершился с кодом $LASTEXITCODE"
    }

    # --- 4. Сохраняем состояние и проверяем результат -----------------------
    $state = @(
        "PYTHON_INSTALLED_BY_US=$pythonInstalledByUs",
        "VC_INSTALLED_BY_US=$vcInstalledByUs",
        "PYTHON_PATH=$python",
        "INSTALLED_AT=$(Get-Date -Format o)"
    )
    [IO.File]::WriteAllLines((Join-Path $root 'install_state.txt'), $state, (New-Object Text.UTF8Encoding $false))

    $bin = Join-Path $root 'bin'
    $checks = [ordered]@{
        'FFmpeg'      = Join-Path $bin 'ffmpeg\ffmpeg.exe'
        'FFprobe'     = Join-Path $bin 'ffmpeg\ffprobe.exe'
        'Real-ESRGAN' = Join-Path $bin 'realesrgan\realesrgan-ncnn-vulkan.exe'
        'RIFE'        = Join-Path $bin 'rife\rife-ncnn-vulkan.exe'
        'Python'      = $python
        'Приложение'  = Join-Path $root 'app.py'
    }
    foreach ($name in $checks.Keys) {
        if (-not (Test-Path -LiteralPath $checks[$name])) { throw "Не найден компонент: $name" }
        Say "OK: $name"
    }

    # --- 5. Ярлыки ----------------------------------------------------------
    Say 'Создаю ярлыки на рабочем столе и в меню «Пуск»...'
    $ws = New-Object -ComObject WScript.Shell
    $target = Join-Path $root 'start.bat'
    $folders = @(
        [Environment]::GetFolderPath('Desktop'),
        [Environment]::GetFolderPath('Programs')
    )
    foreach ($folder in $folders) {
        if (-not $folder) { continue }
        $shortcut = Join-Path $folder 'VideoBoost AI.lnk'
        $sc = $ws.CreateShortcut($shortcut)
        $sc.TargetPath       = $target
        $sc.WorkingDirectory = $root
        $sc.Description      = 'VideoBoost AI — улучшение качества и плавности видео'
        $sc.IconLocation     = "$env:SystemRoot\System32\shell32.dll,167"
        $sc.Save()
    }
    Say 'Ярлыки готовы.'

    # --- 6. Запуск ----------------------------------------------------------
    Say 'УСТАНОВКА ЗАВЕРШЕНА.'
    if ($SkipLaunch) {
        Say 'Запуск пропущен (параметр -SkipLaunch). Откройте приложение через ярлык VideoBoost AI.'
    } else {
        Say 'Запускаю приложение...'
        Start-Process -FilePath $target -WorkingDirectory $root
        Say 'Если браузер не открылся, откройте http://127.0.0.1:8000 вручную.'
    }
} catch {
    Say ('ОШИБКА: ' + $_.Exception.Message)
    Say 'Подробности — в install_log.txt'
    exit 1
} finally {
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
