# VideoBoost AI — удаление приложения с Windows.
# По умолчанию сохраняет папки videos/ и results/ с вашими файлами.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$log = Join-Path $root 'uninstall_log.txt'
'' | Set-Content -Path $log -Encoding UTF8

function Say($message) {
    $line = '[{0}] {1}' -f (Get-Date -Format 'HH:mm:ss'), $message
    Write-Host $line
    Add-Content -Path $log -Value $line -Encoding UTF8
}

try {
    Say '=== Удаление VideoBoost AI ==='
    $answer = Read-Host 'Удалить приложение? (Y/N)'
    if ($answer -notmatch '^[YyДд]') {
        Say 'Отменено пользователем.'
        exit 0
    }

    $answerData = Read-Host 'Удалить также videos/ и results/ с вашими видео? (Y/N, по умолчанию N)'
    $removeData = $answerData -match '^[YyДд]'
    if ($removeData) {
        Say 'ВНИМАНИЕ: ваши видео и результаты будут удалены.'
    } else {
        Say 'Папки videos/ и results/ будут сохранены.'
    }

    # 1. Останавливаем связанные процессы
    $processes = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
        $_.CommandLine -and $_.CommandLine -like "*$root*" -and
        $_.Name -match 'python|ffmpeg|ffprobe|realesrgan|rife'
    }
    foreach ($proc in $processes) {
        try {
            Stop-Process -Id $proc.ProcessId -Force -ErrorAction Stop
            Say "Остановлен процесс: $($proc.Name) (PID $($proc.ProcessId))"
        } catch {
            Say "Не удалось остановить процесс $($proc.ProcessId): $($_.Exception.Message)"
        }
    }

    # 2. Удаляем ярлыки
    $folders = @(
        [Environment]::GetFolderPath('Desktop'),
        [Environment]::GetFolderPath('Programs')
    )
    foreach ($folder in $folders) {
        if (-not $folder) { continue }
        $shortcut = Join-Path $folder 'VideoBoost AI.lnk'
        if (Test-Path $shortcut) {
            Remove-Item -LiteralPath $shortcut -Force
            Say "Удалён ярлык: $shortcut"
        }
    }

    # 3. Что установил установщик (для информации)
    $statePath = Join-Path $root 'install_state.txt'
    if (Test-Path $statePath) {
        $state = Get-Content -LiteralPath $statePath
        Say 'Записанная информация об установке:'
        foreach ($line in $state) { Say "  $line" }
    }

    # 4. Удаляем файлы программы, сохраняя данные пользователя
    $keep = @('README.md', 'install_log.txt', 'uninstall_log.txt')
    if (-not $removeData) { $keep += @('videos', 'results') }
    Get-ChildItem -Force -LiteralPath $root | Where-Object { $keep -notcontains $_.Name } | ForEach-Object {
        Remove-Item -LiteralPath $_.FullName -Recurse -Force -ErrorAction SilentlyContinue
        Say "Удалено: $($_.Name)"
    }

    Say 'Python и Visual C++ Redistributable НЕ удаляются — это общие компоненты системы.'
    Say 'Если нужно удалить их, сделайте это через Параметры Windows → Приложения.'
    Say 'УДАЛЕНИЕ ЗАВЕРШЕНО.'
} catch {
    Say ('ОШИБКА: ' + $_.Exception.Message)
    exit 1
}
