# VideoBoost AI — установка за один запуск (Windows, без прав администратора).
# Скачивает Python (если нет), VC++ Redistributable, FFmpeg, Real-ESRGAN, RIFE,
# создаёт ярлыки и запускает приложение.
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$log = Join-Path $root 'install_log.txt'
$tmp = Join-Path $env:TEMP ('videoboost_install_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
'' | Set-Content -Path $log -Encoding UTF8

function Say($message) {
    $line = '[{0}] {1}' -f (Get-Date -Format 'HH:mm:ss'), $message
    Write-Host $line
    Add-Content -Path $log -Value $line -Encoding UTF8
}

function Find-Python {
    $paths = @()
    try {
        $viaLauncher = & py -3 -c "import sys; print(sys.executable)" 2>$null
        if ($viaLauncher) { $paths += $viaLauncher.Trim() }
    } catch { }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { $paths += $cmd.Source }
    $roots = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python'),
        'C:\Python*',
        (Join-Path $env:ProgramFiles 'Python*')
    )
    foreach ($r in $roots) {
        Get-ChildItem -Path $r -Filter python.exe -Recurse -ErrorAction SilentlyContinue | ForEach-Object { $paths += $_.FullName }
    }
    return ($paths | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1)
}

function Download($url, $out) {
    Say "Скачивание: $url"
    Invoke-WebRequest -Uri $url -OutFile $out -UseBasicParsing
}

try {
    Say '=== Установка VideoBoost AI ==='
    Say "Папка проекта: $root"

    # 1. Python
    $pythonInstalledByUs = $false
    $vcInstalledByUs = $false
    $python = Find-Python
    if ($python) {
        Say "Python уже есть: $python"
    } else {
        Say 'Python не найден — устанавливаю Python 3.12 (только для этого пользователя)...'
        $pyInstaller = Join-Path $tmp 'python-3.12.7-amd64.exe'
        Download 'https://www.python.org/ftp/python/3.12.7/python-3.12.7-amd64.exe' $pyInstaller
        $pyArgs = @('/quiet', 'InstallAllUsers=0', 'PrependPath=1', 'Include_pip=0', 'Include_launcher=1', 'Include_test=0')
        $process = Start-Process -FilePath $pyInstaller -ArgumentList $pyArgs -Wait -PassThru
        if ($process.ExitCode -ne 0) { throw "Установщик Python завершился с кодом $($process.ExitCode)" }
        $python = Find-Python
        if (-not $python) { throw 'Python установлен, но не найден. Перезагрузите ПК и запустите скрипт ещё раз.' }
        $pythonInstalledByUs = $true
        Say "Python установлен: $python"
    }
    $pythonPathFile = Join-Path $root 'python_path.txt'
    [IO.File]::WriteAllText($pythonPathFile, $python, (New-Object Text.UTF8Encoding $false))

    # 2. Visual C++ Redistributable (нужен ncnn / Vulkan-бинарникам)
    $vcInstalled = Get-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\X64' -ErrorAction SilentlyContinue
    if ($vcInstalled -and $vcInstalled.Installed -eq 1) {
        Say 'Visual C++ Redistributable уже установлен — пропускаем'
    } else {
        Say 'Устанавливаю Visual C++ Redistributable...'
        $vc = Join-Path $tmp 'vc_redist.x64.exe'
        Download 'https://aka.ms/vs/17/release/vc_redist.x64.exe' $vc
        $process = Start-Process -FilePath $vc -ArgumentList '/quiet', '/norestart' -Wait -PassThru
        $vcInstalledByUs = $true
        Say "VC++ завершён с кодом $($process.ExitCode)"
    }

    # 3. FFmpeg, Real-ESRGAN, RIFE
    Say 'Устанавливаю FFmpeg, Real-ESRGAN и RIFE (это самая большая часть, ~600 МБ)...'
    & (Join-Path $root 'setup_windows.ps1')

    # Сохраняем информацию об установке — пригодится при удалении
    $state = @(
        "PYTHON_INSTALLED_BY_US=$pythonInstalledByUs",
        "VC_INSTALLED_BY_US=$vcInstalledByUs",
        "PYTHON_PATH=$python",
        "INSTALLED_AT=$(Get-Date -Format o)"
    )
    [IO.File]::WriteAllLines((Join-Path $root 'install_state.txt'), $state, (New-Object Text.UTF8Encoding $false))

    # 4. Проверка
    $bin = Join-Path $root 'bin'
    $checks = [ordered]@{
        'FFmpeg'       = Join-Path $bin 'ffmpeg\ffmpeg.exe'
        'FFprobe'      = Join-Path $bin 'ffmpeg\ffprobe.exe'
        'Real-ESRGAN'  = Join-Path $bin 'realesrgan\realesrgan-ncnn-vulkan.exe'
        'RIFE'         = Join-Path $bin 'rife\rife-ncnn-vulkan.exe'
        'Python'       = $python
        'Приложение'   = Join-Path $root 'app.py'
    }
    foreach ($name in $checks.Keys) {
        if (Test-Path $checks[$name]) { Say "OK: $name" } else { throw "Не найден компонент: $name" }
    }

    # 5. Ярлыки
    Say 'Создаю ярлыки на рабочем столе и в меню Пуск...'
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
        $sc.TargetPath = $target
        $sc.WorkingDirectory = $root
        $sc.Description = 'VideoBoost AI — улучшение качества и плавности видео'
        $sc.IconLocation = "$env:SystemRoot\System32\shell32.dll,167"
        $sc.Save()
    }
    Say 'Ярлыки готовы.'

    # 6. Запуск
    Say 'УСТАНОВКА ЗАВЕРШЕНА. Запускаю приложение...'
    Start-Process -FilePath $target -WorkingDirectory $root
    Say 'Если браузер не открылся, откройте http://127.0.0.1:8000 вручную.'
} catch {
    Say ('ОШИБКА: ' + $_.Exception.Message)
    Say 'Подробности смотрите в install_log.txt'
    exit 1
} finally {
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}
