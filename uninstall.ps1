# VideoBoost AI — удаление приложения с Windows.
# По умолчанию сохраняет папки videos/ и results/ с вашими файлами.
# Параметры для запуска без вопросов: -Yes [-RemoveData | -KeepData]
[CmdletBinding()]
param(
    [switch]$Yes,        # не спрашивать подтверждение удаления
    [switch]$RemoveData, # удалить videos/ и results/
    [switch]$KeepData    # сохранить videos/ и results/ без вопроса
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$log  = Join-Path $root 'uninstall_log.txt'
'' | Set-Content -LiteralPath $log -Encoding UTF8

function Say([string]$message) {
    $line = '[{0}] {1}' -f (Get-Date -Format 'HH:mm:ss'), $message
    Write-Host $line
    Add-Content -LiteralPath $log -Value $line -Encoding UTF8
}

try {
    Say '=== Удаление VideoBoost AI ==='
    Say "Папка проекта: $root"

    # --- 1. Подтверждение ---------------------------------------------------
    if (-not $Yes) {
        $answer = Read-Host 'Удалить приложение? (Y/N)'
        if ($answer -notmatch '^[YyДд]') {
            Say 'Отменено пользователем.'
            exit 0
        }
    }

    if ($RemoveData) {
        $removeData = $true
    } elseif ($KeepData) {
        $removeData = $false
    } else {
        $answerData = Read-Host 'Удалить также videos/ и results/ с вашими видео? (Y/N, по умолчанию N)'
        $removeData = $answerData -match '^[YyДд]'
    }
    if ($removeData) {
        Say 'ВНИМАНИЕ: ваши видео и результаты будут удалены.'
    } else {
        Say 'Папки videos/ и results/ будут сохранены.'
    }

    # --- 2. Останавливаем связанные процессы --------------------------------
    $processes = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
        $_.ProcessId -ne $PID -and $_.CommandLine -and
        $_.CommandLine -like "*$root*" -and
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

    # --- 3. Удаляем ярлыки --------------------------------------------------
    $folders = @()
    $desktop = [Environment]::GetFolderPath('Desktop')
    $programs = [Environment]::GetFolderPath('Programs')
    if ($desktop)  { $folders += $desktop }
    if ($programs) { $folders += $programs }
    if ($env:PUBLIC) { $folders += (Join-Path $env:PUBLIC 'Desktop') }
    foreach ($folder in $folders) {
        $shortcut = Join-Path $folder 'VideoBoost AI.lnk'
        if (Test-Path -LiteralPath $shortcut) {
            Remove-Item -LiteralPath $shortcut -Force
            Say "Удалён ярлык: $shortcut"
        }
    }
    if ($programs) {
        $menuDir = Join-Path $programs 'VideoBoost AI'
        if (Test-Path -LiteralPath $menuDir) {
            Remove-Item -LiteralPath $menuDir -Recurse -Force -ErrorAction SilentlyContinue
            Say "Удалена папка меню «Пуск»: $menuDir"
        }
    }

    # --- 4. Информация об установке -----------------------------------------
    $statePath = Join-Path $root 'install_state.txt'
    if (Test-Path -LiteralPath $statePath) {
        Say 'Записанная информация об установке:'
        foreach ($line in (Get-Content -LiteralPath $statePath)) { Say "  $line" }
    }

    # --- 5. Удаляем файлы программы -----------------------------------------
    # README и журналы оставляем; videos/ и results/ — по выбору пользователя.
    $keep = @('README.md', 'install_log.txt', 'uninstall_log.txt')
    if (-not $removeData) { $keep += @('videos', 'results') }

    $items = @(Get-ChildItem -Force -LiteralPath $root)
    foreach ($item in $items) {
        if ($keep -contains $item.Name) { continue }
        try {
            Remove-Item -LiteralPath $item.FullName -Recurse -Force -ErrorAction Stop
            Say "Удалено: $($item.Name)"
        } catch {
            Say "НЕ удалено: $($item.Name) — $($_.Exception.Message)"
        }
    }

    Say 'Python и Visual C++ Redistributable НЕ удаляются — это общие компоненты системы.'
    Say 'При желании удалите их через «Параметры Windows → Приложения».'
    if (-not $removeData) { Say 'Ваши видео остались в папках videos/ и results/.' }
    Say 'УДАЛЕНИЕ ЗАВЕРШЕНО.'
} catch {
    Say ('ОШИБКА: ' + $_.Exception.Message)
    exit 1
}
