# Установка portable-инструментов на Windows (без прав администратора).
# Повторный запуск пропускает уже установленные компоненты.
# Параметр -Force — перескачать и перезаписать всё.
param([switch]$Force)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$bin  = Join-Path $root 'bin'
$tmp  = Join-Path $env:TEMP ('videoboost_setup_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $bin, $tmp | Out-Null

function Get-File($url, $out) {
    Write-Host ">> Скачивание: $url"
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            Invoke-WebRequest -Uri $url -OutFile $out -UseBasicParsing -ErrorAction Stop
            $size = (Get-Item -LiteralPath $out).Length
            if ($size -lt 1MB) { throw "файл подозрительно маленький: $size байт" }
            Write-Host ("   готово: {0:N1} МБ" -f ($size / 1MB))
            return
        } catch {
            Write-Host "   ошибка (попытка $attempt): $($_.Exception.Message)"
            Remove-Item -LiteralPath $out -Force -ErrorAction SilentlyContinue
            if ($attempt -eq 3) { throw }
        }
    }
}

function Expand-To($zip, $target) {
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    Expand-Archive -LiteralPath $zip -DestinationPath $target -Force
}

try {
    # --- FFmpeg ---
    $ffmpegExe = Join-Path $bin 'ffmpeg\ffmpeg.exe'
    if ((Test-Path -LiteralPath $ffmpegExe) -and -not $Force) {
        Write-Host '>> FFmpeg уже установлен — пропускаем'
    } else {
        $ffmpegZip = Join-Path $tmp 'ffmpeg.zip'
        Get-File 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' $ffmpegZip
        $ffmpegTmp = Join-Path $tmp 'ffmpeg'
        Expand-To $ffmpegZip $ffmpegTmp
        $ffmpegInner = (Get-ChildItem -Directory -LiteralPath $ffmpegTmp | Select-Object -First 1).FullName
        New-Item -ItemType Directory -Force -Path (Join-Path $bin 'ffmpeg') | Out-Null
        Copy-Item (Join-Path $ffmpegInner 'bin\ffmpeg.exe')  $ffmpegExe -Force
        Copy-Item (Join-Path $ffmpegInner 'bin\ffprobe.exe') (Join-Path $bin 'ffmpeg\ffprobe.exe') -Force
    }

    # --- Real-ESRGAN ---
    $esrganExe = Join-Path $bin 'realesrgan\realesrgan-ncnn-vulkan.exe'
    if ((Test-Path -LiteralPath $esrganExe) -and -not $Force) {
        Write-Host '>> Real-ESRGAN уже установлен — пропускаем'
    } else {
        $esrganZip = Join-Path $tmp 'esrgan.zip'
        Get-File 'https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesrgan-ncnn-vulkan-20220424-windows.zip' $esrganZip
        $esrganTmp = Join-Path $tmp 'esrgan'
        Expand-To $esrganZip $esrganTmp
        # В архиве Real-ESRGAN exe и DLL лежат в КОРНЕ, папка models/ — рядом.
        # Копируем всё содержимое корня, а не первую попавшуюся папку.
        Remove-Item -LiteralPath (Join-Path $bin 'realesrgan') -Recurse -Force -ErrorAction SilentlyContinue
        New-Item -ItemType Directory -Force -Path (Join-Path $bin 'realesrgan') | Out-Null
        Copy-Item (Join-Path $esrganTmp '*') (Join-Path $bin 'realesrgan') -Recurse -Force
        if (-not (Test-Path -LiteralPath $esrganExe)) { throw 'Real-ESRGAN: exe не скопировался' }
    }

    # --- RIFE ---
    $rifeExe = Join-Path $bin 'rife\rife-ncnn-vulkan.exe'
    if ((Test-Path -LiteralPath $rifeExe) -and -not $Force) {
        Write-Host '>> RIFE уже установлен — пропускаем'
    } else {
        $rifeZip = Join-Path $tmp 'rife.zip'
        Get-File 'https://github.com/nihui/rife-ncnn-vulkan/releases/download/20221029/rife-ncnn-vulkan-20221029-windows.zip' $rifeZip
        $rifeTmp = Join-Path $tmp 'rife'
        Expand-To $rifeZip $rifeTmp
        $rifeInner = (Get-ChildItem -Directory -LiteralPath $rifeTmp | Select-Object -First 1).FullName
        New-Item -ItemType Directory -Force -Path (Join-Path $bin 'rife') | Out-Null
        Copy-Item (Join-Path $rifeInner '*') (Join-Path $bin 'rife') -Recurse -Force
    }

    Write-Host ''
    Write-Host 'ГОТОВО: FFmpeg, Real-ESRGAN и RIFE установлены в папку bin.'
} finally {
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
