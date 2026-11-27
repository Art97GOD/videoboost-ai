#!/usr/bin/env bash
# Скачивает portable-инструменты (без sudo и без установки в систему).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
BIN="$ROOT/bin"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

mkdir -p "$BIN/ffmpeg" "$BIN/realesrgan" "$BIN/rife"

echo ">> FFmpeg ( ~40 МБ )"
curl -L --fail --retry 3 -o "$TMP/ffmpeg.tar.xz" \
  "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz"
tar -xJf "$TMP/ffmpeg.tar.xz" -C "$BIN/ffmpeg" --strip-components=1

echo ">> Real-ESRGAN ( ~45 МБ )"
curl -L --fail --retry 3 -o "$TMP/esrgan.zip" \
  "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesrgan-ncnn-vulkan-20220424-ubuntu.zip"
unzip -oq "$TMP/esrgan.zip" -d "$BIN/realesrgan"
chmod +x "$BIN/realesrgan/realesrgan-ncnn-vulkan"

echo ">> RIFE ( ~411 МБ, содержит все модели )"
curl -L --fail --retry 3 -o "$TMP/rife.zip" \
  "https://github.com/nihui/rife-ncnn-vulkan/releases/download/20221029/rife-ncnn-vulkan-20221029-ubuntu.zip"
unzip -oq "$TMP/rife.zip" -d "$BIN/rife"
chmod +x "$BIN/rife/rife-ncnn-vulkan-20221029-ubuntu/rife-ncnn-vulkan"

echo "Готово. Запуск: ./start.sh"
