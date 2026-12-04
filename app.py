#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VideoBoost AI — локальное приложение для улучшения качества видео.

Особенности:
  * Real-ESRGAN (Vulkan/ncnn) — нейросетевое увеличение разрешения и деталей;
  * RIFE (Vulkan/ncnn) — нейросетевая интерполяция кадров (более плавное видео);
  * FFmpeg — извлечение кадров, финальная доводка и кодирование в H.264/AAC;
  * веб-интерфейс на standard library (без внешних зависимостей Python).

Запуск:  python3 app.py    (Windows: python app.py)
"""

from __future__ import annotations

import errno
import fractions
import hashlib
import html
import json
import mimetypes
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
VIDEOS = ROOT / "videos"
RESULTS = ROOT / "results"
WORK = ROOT / "work"

for directory in (VIDEOS, RESULTS, WORK, WEB):
    directory.mkdir(parents=True, exist_ok=True)

EXE = ".exe" if os.name == "nt" else ""


# ---------------------------------------------------------------------------
# Поиск инструментов
# ---------------------------------------------------------------------------

def _first(paths):
    for p in paths:
        if p and Path(p).exists():
            return str(p)
    return None


def find_ffmpeg():
    return _first([
        ROOT / "bin" / "ffmpeg" / ("ffmpeg" + EXE),
        ROOT / "bin" / "ffmpeg" / "bin" / ("ffmpeg" + EXE),
        shutil.which("ffmpeg"),
    ])


def find_ffprobe():
    return _first([
        ROOT / "bin" / "ffmpeg" / ("ffprobe" + EXE),
        ROOT / "bin" / "ffmpeg" / "bin" / ("ffprobe" + EXE),
        shutil.which("ffprobe"),
    ])


def find_realesrgan():
    return _first([
        ROOT / "bin" / "realesrgan" / ("realesrgan-ncnn-vulkan" + EXE),
        shutil.which("realesrgan-ncnn-vulkan"),
    ])


def find_rife():
    candidates = [ROOT / "bin" / "rife" / ("rife-ncnn-vulkan" + EXE)]
    candidates.extend(sorted((ROOT / "bin" / "rife").glob("*/" + ("rife-ncnn-vulkan" + EXE)), reverse=True))
    return _first(candidates)


FFMPEG = find_ffmpeg()
FFPROBE = find_ffprobe()
ESRGAN = find_realesrgan()
RIFE = find_rife()


# Модели ищем по реально установленным файлам, а не по жёсткому списку:
# так интерфейс не предложит модель, которой нет, и не сломается после обновления.
def _tool_dir(exe):
    return Path(exe).resolve().parent if exe else None


def discover_esrgan_models():
    base = _tool_dir(ESRGAN)
    folders = [base / "models", base] if base else []
    found = []
    for folder in folders:
        if folder and folder.is_dir():
            for param in sorted(folder.glob("*.param")):
                if param.stem not in found:
                    found.append(param.stem)
    # Лёгкие модели animevideov3 идут первыми: на слабых GPU они в десятки раз быстрее.
    preferred = [
        "realesr-animevideov3-x2", "realesr-animevideov3-x3", "realesr-animevideov3-x4",
        "realesrgan-x4plus", "realesrgan-x4plus-anime", "realesr-animevideov3",
    ]
    found.sort(key=lambda name: (preferred.index(name) if name in preferred else len(preferred), name))
    return found or preferred


def discover_rife_models():
    base = _tool_dir(RIFE)
    found = []
    if base and base.is_dir():
        for folder in sorted(base.iterdir()):
            try:
                if folder.is_dir() and any(folder.glob("*.param")):
                    found.append(folder.name)
            except OSError:
                continue
    if not found:
        fallback = ROOT / "bin" / "rife"
        if fallback.is_dir():
            for folder in sorted(fallback.rglob("*")):
                try:
                    if folder.is_dir() and folder.name.startswith("rife") and any(folder.glob("*.param")):
                        if folder.name not in found:
                            found.append(folder.name)
                except OSError:
                    continue
    preferred = ["rife-v4.6", "rife-v4", "rife-v3.1", "rife-v3.0", "rife-v2.4", "rife-v2.3", "rife-anime", "rife-HD", "rife"]
    found.sort(key=lambda name: (preferred.index(name) if name in preferred else len(preferred), name))
    return found or ["rife-v4.6"]


ESRGAN_MODELS = discover_esrgan_models()
RIFE_MODELS = discover_rife_models()


def tools_status():
    return {
        "ffmpeg": bool(FFMPEG),
        "ffprobe": bool(FFPROBE),
        "realesrgan": bool(ESRGAN),
        "rife": bool(RIFE),
        "esrganModels": ESRGAN_MODELS,
        "rifeModels": RIFE_MODELS,
        "cpu": os.cpu_count() or 4,
        "platform": sys.platform,
        "gpuHint": "llvmpipe (CPU)" if sys.platform.startswith("linux") else "GPU/Vulkan",
    }


def thread_counts():
    """Оптимальные потоки load:proc:save для ncnn."""
    n = os.cpu_count() or 4
    if n <= 2:
        return "1:1:1"
    if n <= 4:
        return "1:2:1"
    if n <= 8:
        return "2:4:2"
    return f"2:{min(12, n - 4)}:2"


# ---------------------------------------------------------------------------
# Видео: список, поиск, метаданные
# ---------------------------------------------------------------------------

VIDEO_EXTS = (".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".ts", ".wmv", ".flv")

VIDEO_MIME = {
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm",
    ".mkv": "video/x-matroska", ".mov": "video/quicktime", ".avi": "video/x-msvideo",
    ".ts": "video/mp2t", ".wmv": "video/x-ms-wmv", ".flv": "video/x-flv",
}


def video_mime(path: Path) -> str:
    return VIDEO_MIME.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def safe_name(name: str) -> str:
    return Path(str(name)).name


def resolve_video(key: str) -> Path | None:
    key = str(key)
    if key.startswith("upload:"):
        path = VIDEOS / safe_name(key[7:])
    else:
        path = ROOT / safe_name(key)
    if path.is_file() and path.suffix.lower() in VIDEO_EXTS:
        return path
    return None


def list_videos():
    items = []
    seen = set()
    for folder, prefix in ((VIDEOS, "upload:"), (ROOT, "")):
        for path in sorted(folder.iterdir(), key=lambda p: p.stat().st_mtime if p.is_file() else 0, reverse=True):
            if not path.is_file() or path.suffix.lower() not in VIDEO_EXTS:
                continue
            key = prefix + path.name
            if key in seen:
                continue
            seen.add(key)
            items.append({
                "key": key,
                "name": path.name,
                "size": path.stat().st_size,
                "uploaded": bool(prefix),
            })
    return items


_probe_cache = {}
_probe_lock = threading.Lock()


def probe(path: Path):
    stat = path.stat()
    cache_key = (str(path), stat.st_mtime_ns, stat.st_size)
    with _probe_lock:
        cached = _probe_cache.get(cache_key)
    if cached:
        return cached

    if not FFPROBE:
        raise RuntimeError("FFprobe не найден. Запустите setup.")

    raw = subprocess.check_output([
        FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)
    ], text=True, stderr=subprocess.DEVNULL)
    data = json.loads(raw)
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    if not video:
        raise RuntimeError("В файле нет видеодорожки")

    fps_text = video.get("avg_frame_rate") or "30/1"
    try:
        fps = float(fractions.Fraction(fps_text))
    except Exception:
        fps = 30.0
    if not (0.5 <= fps <= 240):
        fps = 30.0
        fps_text = "30/1"

    frames = video.get("nb_frames")
    try:
        frames = int(frames) if frames else 0
    except Exception:
        frames = 0
    duration = float(data.get("format", {}).get("duration") or video.get("duration") or 0)
    if not frames and duration and fps:
        frames = int(round(duration * fps))

    result = {
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "fps": round(fps, 4),
        "fpsText": fps_text,
        "frames": frames,
        "duration": round(duration, 3),
        "codec": video.get("codec_name", ""),
        "audio": any(s.get("codec_type") == "audio" for s in data.get("streams", [])),
        "size": stat.st_size,
    }
    with _probe_lock:
        _probe_cache[cache_key] = result
    return result


def output_fps(fps_text: str, multiplier: float) -> str:
    try:
        value = fractions.Fraction(fps_text) * fractions.Fraction(str(multiplier)).limit_denominator(1000)
        return str(value.limit_denominator(100000))
    except Exception:
        return str(round(float(fps_text.split("/")[0]) * multiplier, 4))


def average_luma(video: Path) -> float:
    """Средняя яркость видео (0..255) через ffmpeg, без внешних библиотек."""
    if not FFMPEG or not video.is_file():
        return 0.0
    try:
        cmd = [FFMPEG, "-v", "error", "-i", str(video),
               "-vf", "fps=2,scale=16:16,format=gray", "-frames:v", "40",
               "-f", "rawvideo", "-"]
        raw = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=30, check=True).stdout
        return round(sum(raw) / len(raw), 1) if raw else 0.0
    except Exception:
        return 0.0


def bright_filter(luma: float) -> str | None:
    """Подбирает мягкое осветление для очень тёмного исходника.

    Важно: используем curves, а не eq с brightness. Прибавка яркости (brightness)
    поднимает и чёрный уровень — картинка становится мутной, «в белой дымке».
    Кривая же оставляет чистый чёрный (0 -> 0), осветляя только полутона.
    """
    if luma < 24:
        return "curves=all='0/0 0.10/0.26 0.30/0.52 0.60/0.78 1/1'"
    if luma < 45:
        return "curves=all='0/0 0.10/0.22 0.30/0.46 0.60/0.72 1/1'"
    if luma < 70:
        return "curves=all='0/0 0.10/0.18 0.30/0.40 0.60/0.68 1/1'"
    return None


def make_poster(video: Path, out: Path, seek: float = 0.4) -> bool:
    """Создаёт JPEG-кадр, чтобы плеер не показывал чёрный экран до нажатия Play."""
    if not FFMPEG or not video.is_file():
        return False
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        cmd = [FFMPEG, "-y", "-v", "error", "-ss", str(seek), "-i", str(video),
               "-frames:v", "1", "-q:v", "3", str(out)]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=30, check=True)
        return out.is_file() and out.stat().st_size > 100
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Задачи
# ---------------------------------------------------------------------------

jobs = {}
jobs_lock = threading.Lock()
job_queue = queue.Queue()
LOG_LIMIT = 160


def init_job(video_key, settings):
    job_id = uuid.uuid4().hex[:12]
    job = {
        "id": job_id,
        "videoKey": video_key,
        "videoName": Path(video_key.replace("upload:", "")).name,
        "settings": settings,
        "status": "queued",
        "stage": "В очереди",
        "progress": 0.0,
        "message": "Ожидание очереди…",
        "log": [],
        "error": None,
        "output": None,
        "outputName": None,
        "outputSize": None,
        "poster": None,
        "luma": None,
        "brightened": False,
        "created": time.time(),
        "started": None,
        "finished": None,
        "timings": {},
        "cancel": False,
        "proc": None,
    }
    with jobs_lock:
        jobs[job_id] = job
    job_queue.put(job_id)
    return job


def job_public(job):
    public = {k: v for k, v in job.items() if k not in ("proc", "cancel")}
    started = job.get("started")
    if started:
        finished = job.get("finished")
        elapsed = max(0.0, float((finished or time.time()) - started))
        public["elapsed"] = round(elapsed, 1)
        progress = float(job.get("progress") or 0.0)
        if job.get("status") == "done":
            public["eta"] = 0.0
        elif 0 < progress < 100:
            public["eta"] = round(elapsed / progress * (100.0 - progress), 1)
        else:
            public["eta"] = None
    else:
        public["elapsed"] = 0.0
        public["eta"] = None
    return public


def log(job, line):
    line = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", str(line)).rstrip()
    if not line:
        return
    with jobs_lock:
        job["log"].append(line)
        if len(job["log"]) > LOG_LIMIT:
            del job["log"][:-LOG_LIMIT]
        job["message"] = line


def set_stage(job, stage, progress=None, message=None):
    with jobs_lock:
        if stage is not None:
            job["stage"] = stage
        if progress is not None:
            job["progress"] = round(float(progress), 2)
        if message:
            job["message"] = message


def count_frames(directory: Path, pattern="*.png"):
    try:
        return sum(1 for _ in directory.glob(pattern))
    except Exception:
        return 0


class ProgressWatcher(threading.Thread):
    """Следит за числом кадров в папке и обновляет прогресс этапа."""

    def __init__(self, job, directory, total, base, span):
        super().__init__(daemon=True)
        self.job = job
        self.directory = Path(directory) if directory else None
        self.total = max(1, int(total or 1))
        self.base = base
        self.span = span
        self.stop = threading.Event()

    def run(self):
        while not self.stop.wait(0.8):
            if self.job.get("cancel"):
                return
            n = count_frames(self.directory) if self.directory else 0
            pct = min(0.99, n / self.total)
            set_stage(self.job, None, self.base + self.span * pct)

    def finish(self):
        self.stop.set()
        self.join(timeout=2)


def run_command(job, cmd, stage, base, span, progress_dir=None, progress_total=None, progress_time=None, cwd=None):
    """Запускает процесс, читает вывод и обновляет прогресс."""
    log(job, "$ " + " ".join(str(c) for c in cmd[:10]) + (" …" if len(cmd) > 10 else ""))
    if job.get("cancel"):
        raise InterruptedError("Отменено пользователем")

    popen_kwargs = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    if cwd:
        popen_kwargs["cwd"] = str(cwd)
    if os.name == "posix":
        popen_kwargs["start_new_session"] = True
    elif os.name == "nt":
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

    proc = subprocess.Popen(cmd, **popen_kwargs)
    with jobs_lock:
        job["proc"] = proc

    watcher = None
    if not progress_time and progress_dir:
        watcher = ProgressWatcher(job, progress_dir, progress_total, base, span)
        watcher.start()

    start = time.time()
    last_pct = base
    try:
        assert proc.stdout is not None
        for raw in proc.stdout:
            if job.get("cancel"):
                # Не ждём, пока процесс доработает сам — останавливаем сразу.
                terminate(proc)
                break
            line = raw.rstrip("\n")
            log(job, line)
            if progress_time:
                m = re.search(r"out_time_ms=(\d+)", line)
                if m:
                    elapsed = int(m.group(1)) / 1_000_000.0
                    pct = min(0.99, elapsed / float(progress_time))
                    last_pct = base + span * pct
                    set_stage(job, None, last_pct)
            else:
                # У ncnn-инструментов проценты в выводе относятся к пачке/плитке,
                # а не ко всему ролику, поэтому общий прогресс считаем по числу кадров.
                if progress_dir is None:
                    m = re.search(r"(\d+(?:\.\d+)?)%", line)
                    if m:
                        pct = min(0.99, float(m.group(1)) / 100.0)
                        last_pct = base + span * pct
                        set_stage(job, None, last_pct)
        proc.wait()
    except Exception:
        terminate(proc)
        proc.wait()
        raise
    finally:
        if watcher:
            watcher.finish()
        with jobs_lock:
            job["proc"] = None
        if not job.get("cancel"):
            set_stage(job, None, base + span)

    if job.get("cancel"):
        terminate(proc)
        raise InterruptedError("Отменено пользователем")
    if proc.returncode not in (0, None):
        raise RuntimeError(f"{stage}: процесс завершился с кодом {proc.returncode}")
    return time.time() - start


def terminate(proc):
    try:
        if os.name == "posix":
            os.killpg(os.getpgid(proc.pid), 15)
        else:
            proc.terminate()
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass
    try:
        proc.wait(timeout=4)
    except Exception:
        try:
            if os.name == "posix":
                os.killpg(os.getpgid(proc.pid), 9)
            else:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], check=False)
        except Exception:
            pass


def safe_output_stem(name, scale, mult):
    stem = Path(name).stem
    stem = re.sub(r"[^\wА-Яа-яЁё.-]+", "_", stem)[:70].strip("._") or "video"
    mult_text = ("%g" % float(mult))
    return f"{stem}_AI_x{scale}_{mult_text}xfps"


def clear_dir(directory):
    if directory.exists():
        shutil.rmtree(directory, ignore_errors=True)
    directory.mkdir(parents=True, exist_ok=True)


def link_or_copy(src, dst):
    """Жёсткая ссылка экономит место и время; если нельзя — обычное копирование."""
    try:
        if dst.exists():
            dst.unlink()
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def stage_frames(source_dir, target_dir):
    """Готовит кадры с именами 00000001.png — единый формат для RIFE и FFmpeg."""
    clear_dir(target_dir)
    files = sorted(source_dir.glob("frame_*.png"))
    for index, src in enumerate(files, 1):
        link_or_copy(src, target_dir / f"{index:08d}.png")
    return len(files)


def normalize_frame_names(directory):
    """Переименовывает кадры Real-ESRGAN (frame_00000001.png) в 00000001.png."""
    files = sorted(p for p in directory.iterdir() if p.is_file() and p.suffix.lower() == ".png")
    if not files:
        return 0
    moved = []
    for index, src in enumerate(files, 1):
        tmp = directory / f"__norm_{index:08d}.png"
        src.replace(tmp)
        moved.append((tmp, directory / f"{index:08d}.png"))
    for tmp, dst in moved:
        tmp.replace(dst)
    return len(moved)


def even(value, minimum=2):
    return max(minimum, int(round(float(value) / 2.0)) * 2)


def ffmpeg_scale_frames(job, frames_dir, out_dir, width, height, fps_text, total):
    """Запасное увеличение без нейросети — заметно быстрее и работает везде."""
    clear_dir(out_dir)
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-framerate", fps_text, "-start_number", "1",
        "-i", str(frames_dir / "frame_%08d.png"),
        "-vf", f"scale={even(width)}:{even(height)}:flags=lanczos",
        "-start_number", "1", str(out_dir / "%08d.png"),
    ]
    return run_command(
        job, cmd, "Увеличение (FFmpeg)", 10, 52,
        progress_dir=out_dir, progress_total=total,
    )


def process_job(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
    if not job:
        return
    s = job["settings"]
    if job.get("cancel"):
        raise InterruptedError("Отменено пользователем")
    video_path = resolve_video(job["videoKey"])
    if not video_path:
        raise RuntimeError("Исходное видео не найдено")

    job["started"] = time.time()
    with jobs_lock:
        job["status"] = "running"
    set_stage(job, "Анализ видео", 1, "Читаю параметры исходника…")

    info = probe(video_path)
    job["luma"] = average_luma(video_path) if s.get("autoBright", True) else None
    if job.get("cancel"):
        raise InterruptedError("Отменено пользователем")
    bright = bright_filter(job["luma"]) if job["luma"] is not None else None
    job["brightened"] = bool(bright)
    if bright:
        log(job, f"Тёмное исходное видео (яркость {job['luma']}/255) — включаю осветление")
    fps_text = info["fpsText"]
    scale = int(s.get("scale", 2))
    mult = float(s.get("fpsMultiplier", 2))
    start = float(s.get("start", 0) or 0)
    duration = float(s.get("duration", 0) or 0)
    expected_duration = duration if duration > 0 else max(0.1, info["duration"] - start)

    # AI-увеличение используем только если бинарник реально есть.
    use_esrgan = scale > 1 and bool(s.get("aiUpscale", True)) and bool(ESRGAN)
    pre_scale = scale > 1 and not use_esrgan
    if scale > 1 and not use_esrgan:
        if s.get("aiUpscale", True):
            log(job, "Real-ESRGAN не найден — увеличение разрешения через FFmpeg (Lanczos).")
        else:
            log(job, f"AI-увеличение отключено — масштабирую ×{scale} через FFmpeg.")

    outdir = WORK / job_id
    if outdir.exists():
        shutil.rmtree(outdir, ignore_errors=True)
    frames_dir = outdir / "frames"
    up_dir = outdir / "upscaled"
    smooth_dir = outdir / "smooth"
    for d in (frames_dir, up_dir, smooth_dir):
        d.mkdir(parents=True, exist_ok=True)

    try:
        # 1. Извлечение кадров (без потерь)
        set_stage(job, "Извлечение кадров", 2, "Декодирую видео в PNG…")
        if not FFMPEG:
            raise RuntimeError("FFmpeg не найден. Запустите setup.")

        vf = []
        if s.get("denoise"):
            vf.append("hqdn3d=1.2:1.2:3:3")
        if bright:
            vf.append(bright)
        if pre_scale:
            vf.append(f"scale=iw*{scale}:ih*{scale}:flags=lanczos")
        vf.append(f"fps={fps_text}")
        cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error"]
        if start > 0:
            cmd += ["-ss", str(start)]
        cmd += ["-i", str(video_path)]
        if duration > 0:
            cmd += ["-t", str(duration)]
        cmd += [
            "-map", "0:v:0", "-vf", ",".join(vf), "-start_number", "1",
            "-compression_level", "3", str(frames_dir / "frame_%08d.png"),
        ]
        expected_frames = max(1, int(round(expected_duration * info["fps"])))
        job["timings"]["extract"] = run_command(
            job, cmd, "Извлечение кадров", 2, 8,
            progress_dir=frames_dir, progress_total=expected_frames,
        )
        nframes = count_frames(frames_dir)
        if nframes == 0:
            raise RuntimeError("Не удалось извлечь кадры")
        log(job, f"Извлечено кадров: {nframes}")

        # 2. Увеличение разрешения: Real-ESRGAN, а при проблеме — FFmpeg.
        if use_esrgan:
            set_stage(job, "Улучшение деталей (Real-ESRGAN)", 10, f"Увеличиваю до ×{scale}…")
            model = s.get("model") if s.get("model") in ESRGAN_MODELS else ESRGAN_MODELS[0]
            # У animevideov3 отдельные файлы под ×2/×3/×4 — берём подходящий масштаб.
            if model.startswith("realesr-animevideov3") and scale in (2, 3, 4):
                variant = f"realesr-animevideov3-x{scale}"
                if variant in ESRGAN_MODELS:
                    model = variant
            cmd = [
                ESRGAN, "-i", str(frames_dir), "-o", str(up_dir),
                "-n", model, "-s", str(scale), "-f", "png", "-j", thread_counts(),
            ]
            if s.get("esrganTta"):
                cmd.append("-x")
            try:
                job["timings"]["upscale"] = run_command(
                    job, cmd, "Real-ESRGAN", 10, 52,
                    progress_dir=up_dir, progress_total=nframes,
                    cwd=_tool_dir(ESRGAN),
                )
                if count_frames(up_dir) == 0:
                    raise RuntimeError("Real-ESRGAN не создал кадры")
                normalize_frame_names(up_dir)
            except InterruptedError:
                raise
            except Exception as exc:
                log(job, "Real-ESRGAN не справился: " + str(exc))
                log(job, "Переключаюсь на увеличение FFmpeg (Lanczos) — результат всё равно будет готов.")
                job["timings"]["upscale"] = ffmpeg_scale_frames(
                    job, frames_dir, up_dir,
                    info["width"] * scale, info["height"] * scale,
                    fps_text, nframes,
                )
        else:
            job["timings"]["upscale"] = 0.0
            stage_frames(frames_dir, up_dir)
            if count_frames(up_dir) == 0:
                raise RuntimeError("Не удалось подготовить кадры для обработки")

        # 3. RIFE — интерполяция кадров
        target_frames = max(nframes, int(round(nframes * mult)))
        rife_ok = False
        if mult > 1:
            set_stage(job, "Интерполяция кадров (RIFE)", 62, f"Делаю {mult}× плавнее…")
            model = s.get("rifeModel") if s.get("rifeModel") in RIFE_MODELS else RIFE_MODELS[0]
            model_dir = (_tool_dir(RIFE) / model) if RIFE else None
            if RIFE and model_dir and model_dir.is_dir():
                cmd = [
                    RIFE, "-i", str(up_dir), "-o", str(smooth_dir),
                    "-m", model, "-n", str(target_frames), "-j", thread_counts(),
                    "-f", "%08d.png",
                ]
                if s.get("rifeSpatialTta"):
                    cmd.append("-x")
                if s.get("rifeTemporalTta"):
                    cmd.append("-z")
                if s.get("rifeUhd"):
                    cmd.append("-u")
                try:
                    job["timings"]["interpolate"] = run_command(
                        job, cmd, "RIFE", 62, 30,
                        progress_dir=smooth_dir, progress_total=target_frames,
                        cwd=_tool_dir(RIFE),
                    )
                    rife_ok = count_frames(smooth_dir) >= target_frames
                    if not rife_ok:
                        log(job, "RIFE создал меньше кадров, чем нужно — использую FFmpeg minterpolate.")
                except InterruptedError:
                    raise
                except Exception as exc:
                    log(job, "RIFE не справился: " + str(exc))
                    log(job, "Пробую запасной метод интерполяции FFmpeg (minterpolate)…")
                    rife_ok = False
            elif RIFE:
                log(job, f"Модель RIFE «{model}» не найдена — использую FFmpeg minterpolate")
            else:
                log(job, "RIFE не найден — использую FFmpeg minterpolate")

        source_dir = smooth_dir if rife_ok else up_dir

        # 4. Финальное кодирование
        set_stage(job, "Кодирование", 92, "Собираю итоговое видео…")
        base_name = safe_output_stem(video_path.name, scale, mult)
        out_name = base_name + ".mp4"
        out_path = RESULTS / out_name
        suffix = 2
        while out_path.exists():
            out_name = f"{base_name}_{suffix}.mp4"
            out_path = RESULTS / out_name
            suffix += 1

        out_fps = output_fps(fps_text, mult) if rife_ok else output_fps(fps_text, 1)
        cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error"]
        cmd += ["-framerate", out_fps, "-start_number", "1",
                "-i", str(source_dir / "%08d.png")]
        if start > 0:
            cmd += ["-ss", str(start)]
        cmd += ["-i", str(video_path), "-map", "0:v:0", "-map", "1:a:0?"]

        filters = []
        if mult > 1 and not rife_ok:
            # RIFE недоступен/не справился — интерполяция FFmpeg (медленнее, но без GPU)
            fallback_fps = str(round(info["fps"] * mult, 4))
            filters.append(f"minterpolate=fps={fallback_fps}:mi_mode=mci:mc_mode=aobmc:vsbmc=1")
        final_scale = int(s.get("finalScale", 0))
        if final_scale > 0 and final_scale != scale:
            w = even(info["width"] * final_scale)
            h = even(info["height"] * final_scale)
            filters.append(f"scale={w}:{h}:flags=lanczos")
        # Детализация: CAS подчёркивает микроконтраст (волоски, ткань, кожу)
        # без грубых ореолов, а два unsharp разных радиусов возвращают
        # мелкую текстуру после нейросети. Фильтры считаем в 4:4:4,
        # чтобы не потерять цветовые переходы на тонких деталях.
        sharpness = float(s.get("sharpness", 0.2))
        detail = float(s.get("detail", 0.35))
        if sharpness > 0 or detail > 0:
            filters.append("format=yuv444p")
            if detail > 0:
                filters.append(f"cas=strength={detail:.2f}")
            if sharpness > 0:
                filters.append(f"unsharp=5:5:{sharpness * 0.55:.3f}:5:5:0")
                filters.append(f"unsharp=3:3:{sharpness * 0.85:.3f}:3:3:0")
        filters.append("format=yuv420p")

        # tune film сохраняет зерно и мелкую текстуру при сжатии,
        # tune animation — чистые контуры для аниме. Режим приходит из пресета:
        # модель animevideov3 используется и для реального видео, поэтому
        # определять по имени файла модели нельзя.
        tune = str(s.get("tune") or "")
        if tune not in ("film", "animation", "grain"):
            tune = "animation" if "x4plus-anime" in str(s.get("model") or "") else "film"
        cmd += [
            "-vf", ",".join(filters),
            "-c:v", "libx264", "-preset", s.get("preset", "slow"),
            "-crf", str(int(s.get("crf", 16))), "-tune", tune,
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k",
            "-movflags", "+faststart", "-shortest",
        ]
        cmd += ["-progress", "pipe:1", "-nostats", str(out_path)]

        job["timings"]["encode"] = run_command(
            job, cmd, "Кодирование", 92, 8, progress_time=expected_duration,
        )

        if not out_path.exists() or out_path.stat().st_size < 1024:
            raise RuntimeError("FFmpeg не создал итоговый файл")

        poster_name = out_path.stem + ".jpg"
        if make_poster(out_path, RESULTS / poster_name):
            job["poster"] = "/api/poster?name=" + urllib.parse.quote(poster_name)

        with jobs_lock:
            job["status"] = "done"
            job["stage"] = "Готово"
            job["progress"] = 100.0
            job["message"] = "Улучшение завершено"
            job["output"] = "/api/result?name=" + urllib.parse.quote(out_name)
            job["outputName"] = out_name
            job["outputSize"] = out_path.stat().st_size
            job["finished"] = time.time()

    finally:
        if not s.get("keepFrames", False):
            shutil.rmtree(outdir, ignore_errors=True)


def worker():
    while True:
        job_id = job_queue.get()
        try:
            process_job(job_id)
        except InterruptedError as exc:
            with jobs_lock:
                job = jobs.get(job_id, {})
                job["status"] = "cancelled"
                job["stage"] = "Отменено"
                job["message"] = str(exc)
                job["finished"] = time.time()
        except Exception as exc:
            with jobs_lock:
                job = jobs.get(job_id, {})
                job["status"] = "error"
                job["stage"] = "Ошибка"
                job["message"] = str(exc)
                job["error"] = traceback.format_exc()
                job["finished"] = time.time()
            log(jobs.get(job_id, {}), "ОШИБКА: " + str(exc))
        finally:
            job_queue.task_done()


threading.Thread(target=worker, daemon=True, name="video-worker").start()


# ---------------------------------------------------------------------------
# HTTP-сервер
# ---------------------------------------------------------------------------

class AppServer(ThreadingHTTPServer):
    daemon_threads = True
    # На Windows SO_REUSEADDR позволяет «занять» уже используемый порт,
    # поэтому там его отключаем — так второй запуск честно получит «порт занят».
    allow_reuse_address = os.name != "nt"


class Handler(BaseHTTPRequestHandler):
    server_version = "VideoBoostAI/1.0"

    def log_message(self, fmt, *args):
        if os.environ.get("VERBOSE"):
            super().log_message(fmt, *args)

    def _json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _error(self, message, code=400):
        self._json({"error": str(message)}, code)

    def _body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        return self.rfile.read(length) if length else b""

    def _parse(self):
        parsed = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(parsed.query)
        return parsed.path, {k: v[0] for k, v in query.items()}

    def _serve_file(self, path: Path, content_type=None, download=False, allow_range=True):
        if not path.is_file():
            self._error("Файл не найден", 404)
            return
        size = path.stat().st_size
        content_type = content_type or video_mime(path)
        start, end = 0, size - 1
        status = 200
        range_header = self.headers.get("Range") if allow_range else None
        if range_header:
            m = re.match(r"bytes=(\d+)-(\d*)", range_header)
            if m:
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
                end = min(end, size - 1)
                status = 206
        length = max(0, end - start + 1)
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if download:
            # Кириллица в имени файла допустима только в filename*=UTF-8.
            ascii_name = path.name.encode("ascii", "ignore").decode("ascii") or "video.mp4"
            ascii_name = ascii_name.replace('"', "").replace("\\", "").replace("/", "")
            quoted = urllib.parse.quote(path.name)
            self.send_header("Content-Disposition",
                             f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{quoted}')
        self.end_headers()
        try:
            with path.open("rb") as f:
                f.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = f.read(min(1024 * 256, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def do_GET(self):
        path, query = self._parse()
        try:
            if path in ("/", "/index.html"):
                self._serve_file(WEB / "index.html", "text/html; charset=utf-8", allow_range=False)
            elif path.startswith("/static/"):
                rel = path[len("/static/"):]
                target = (WEB / rel).resolve()
                if WEB.resolve() not in target.parents and target != WEB.resolve():
                    self._error("Недопустимый путь", 403)
                    return
                self._serve_file(target, allow_range=False)
            elif path == "/api/tools":
                self._json(tools_status())
            elif path == "/api/videos":
                self._json({"videos": list_videos()})
            elif path == "/api/probe":
                video = resolve_video(query.get("video", ""))
                if not video:
                    self._error("Видео не найдено", 404)
                    return
                self._json(probe(video))
            elif path == "/api/jobs":
                with jobs_lock:
                    self._json({"jobs": [job_public(j) for j in sorted(jobs.values(), key=lambda x: x["created"], reverse=True)]})
            elif path.startswith("/api/jobs/"):
                job_id = path.split("/")[3].split("?")[0]
                with jobs_lock:
                    job = jobs.get(job_id)
                if not job:
                    self._error("Задача не найдена", 404)
                    return
                self._json(job_public(job))
            elif path == "/api/result":
                name = safe_name(query.get("name", ""))
                self._serve_file(RESULTS / name, download="download" in query)
            elif path == "/api/poster":
                if query.get("name"):
                    target = RESULTS / safe_name(query["name"])
                    if target.suffix.lower() != ".jpg":
                        self._error("Неверный формат постера", 400)
                        return
                    self._serve_file(target, "image/jpeg", allow_range=False)
                else:
                    video = resolve_video(query.get("video", ""))
                    if not video:
                        self._error("Видео не найдено", 404)
                        return
                    key = hashlib.md5(str(video).encode("utf-8")).hexdigest()[:16]
                    poster = WORK / "posters" / (key + ".jpg")
                    if not poster.is_file() or poster.stat().st_mtime < video.stat().st_mtime:
                        make_poster(video, poster)
                    if not poster.is_file():
                        self._error("Не удалось создать превью", 500)
                        return
                    self._serve_file(poster, "image/jpeg", allow_range=False)
            elif path == "/api/source":
                video = resolve_video(query.get("video", ""))
                if not video:
                    self._error("Видео не найдено", 404)
                    return
                self._serve_file(video, video_mime(video))
            elif path == "/api/ping":
                self._json({"ok": True, "time": time.time()})
            elif path == "/compare":
                job_id = query.get("job", "")
                with jobs_lock:
                    job = jobs.get(job_id)
                if not job or not job.get("output"):
                    self._error("Готовое видео для этой задачи не найдено", 404)
                    return
                source_url = "/api/source?video=" + urllib.parse.quote(job["videoKey"])
                result_url = job["output"]
                safe_title = html.escape(str(job.get("videoName") or ""))
                page = f"""<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8">
<title>Сравнение: до и после — VideoBoost AI</title>
<style>
body{{margin:0;background:#080a12;color:#eef1fb;font-family:Inter,system-ui,sans-serif;padding:28px}}
h1{{font-size:20px;margin:0 0 4px}} p{{color:#9aa3be;font-size:12px;margin:0 0 20px}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:16px;max-width:1400px}}
.card{{background:#141726;border:1px solid rgba(255,255,255,.08);border-radius:16px;padding:14px}}
.card h2{{font-size:13px;margin:0 0 10px}} video{{width:100%;border-radius:10px;background:#000}}
.bar{{margin-top:14px;display:flex;gap:8px}} button{{padding:9px 14px;border-radius:10px;border:1px solid rgba(255,255,255,.1);background:#1c2034;color:#fff;cursor:pointer;font:inherit;font-size:12px}}
a{{color:#a99cff}} @media(max-width:800px){{.grid{{grid-template-columns:1fr}}}}
</style></head><body>
<h1>✦ VideoBoost AI — сравнение «до / после»</h1>
<p>{safe_title} · {job['settings']['scale']}× разрешение · {job['settings']['fpsMultiplier']}× FPS · CRF {job['settings']['crf']}</p>
<div class="grid">
<div class="card"><h2>До — оригинал</h2><video id="a" controls playsinline src="{source_url}"></video></div>
<div class="card"><h2>После — AI</h2><video id="b" controls playsinline src="{result_url}"></video></div>
</div><div class="bar"><button id="sync">▶ Воспроизвести синхронно</button><a href="{result_url}&download=1" class="button"><button>⬇ Скачать результат</button></a><a href="/"><button>← В приложение</button></a></div>
<script>
const a=document.getElementById('a'),b=document.getElementById('b'),btn=document.getElementById('sync');let on=false;
btn.onclick=()=>{{if(!on){{a.currentTime=0;b.currentTime=0;a.play();b.play();btn.textContent='⏸ Пауза';on=true;}}else{{a.pause();b.pause();btn.textContent='▶ Воспроизвести синхронно';on=false;}}}};
</script></body></html>"""
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self._error("Страница не найдена", 404)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as exc:
            self._error(str(exc), 500)

    def do_HEAD(self):
        path, query = self._parse()
        if path == "/api/result":
            name = safe_name(query.get("name", ""))
            file = RESULTS / name
            if file.is_file():
                self.send_response(200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Length", str(file.stat().st_size))
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()
                return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        path, query = self._parse()
        try:
            if path == "/api/upload":
                name = safe_name(query.get("name") or self.headers.get("X-File-Name") or "video.mp4")
                if not name.lower().endswith(VIDEO_EXTS):
                    self._error("Неподдерживаемый формат видео", 400)
                    return
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = 0
                if length <= 0:
                    self._error("Пустой файл", 400)
                    return
                suffix = Path(name).suffix
                tmp = VIDEOS / (".upload-" + uuid.uuid4().hex + suffix)
                try:
                    remaining = length
                    with tmp.open("wb") as handle:
                        while remaining > 0:
                            chunk = self.rfile.read(min(1024 * 1024, remaining))
                            if not chunk:
                                raise RuntimeError("Загрузка прервана")
                            handle.write(chunk)
                            remaining -= len(chunk)
                    if tmp.stat().st_size == 0:
                        raise RuntimeError("Пустой файл")
                    target = VIDEOS / name
                    stem, ext = target.stem, target.suffix
                    counter = 1
                    while target.exists():
                        target = VIDEOS / f"{stem}_{counter}{ext}"
                        counter += 1
                    tmp.replace(target)
                except Exception:
                    tmp.unlink(missing_ok=True)
                    raise
                self._json({"video": "upload:" + target.name, "name": target.name, "size": target.stat().st_size})

            elif path == "/api/jobs":
                body = json.loads(self._body().decode("utf-8") or "{}")
                video_key = str(body.get("video", ""))
                if not resolve_video(video_key):
                    self._error("Видео не найдено", 404)
                    return
                raw_settings = body.get("settings") or {}
                model = str(raw_settings.get("model") or "")
                if model not in ESRGAN_MODELS:
                    alias = {"realesr-animevideov3": "realesr-animevideov3-x4"}
                    model = alias.get(model, ESRGAN_MODELS[0])
                    if model not in ESRGAN_MODELS:
                        model = ESRGAN_MODELS[0]
                rife_model = str(raw_settings.get("rifeModel") or "")
                if rife_model not in RIFE_MODELS:
                    rife_model = RIFE_MODELS[0]
                preset = str(raw_settings.get("preset") or "slow")
                if preset not in ("ultrafast", "veryfast", "fast", "medium", "slow", "slower", "veryslow"):
                    preset = "slow"
                tune = str(raw_settings.get("tune") or "film")
                if tune not in ("film", "animation", "grain"):
                    tune = "film"
                settings = {
                    "model": model,
                    "scale": max(1, min(4, int(raw_settings.get("scale", 2)))),
                    "fpsMultiplier": max(1.0, min(4.0, float(raw_settings.get("fpsMultiplier", 2)))),
                    "rifeModel": rife_model,
                    "esrganTta": bool(raw_settings.get("esrganTta", False)),
                    "rifeSpatialTta": bool(raw_settings.get("rifeSpatialTta", False)),
                    "rifeTemporalTta": bool(raw_settings.get("rifeTemporalTta", False)),
                    "rifeUhd": bool(raw_settings.get("rifeUhd", False)),
                    "denoise": bool(raw_settings.get("denoise", False)),
                    "autoBright": bool(raw_settings.get("autoBright", True)),
                    "aiUpscale": bool(raw_settings.get("aiUpscale", True)),
                    "finalScale": max(0, min(4, int(raw_settings.get("finalScale", 0)))),
                    "sharpness": max(0.0, min(1.0, float(raw_settings.get("sharpness", 0.2)))),
                    "detail": max(0.0, min(1.0, float(raw_settings.get("detail", 0.35)))),
                    "tune": tune,
                    "crf": max(10, min(28, int(raw_settings.get("crf", 16)))),
                    "preset": preset,
                    "start": max(0.0, float(raw_settings.get("start", 0) or 0)),
                    "duration": max(0.0, float(raw_settings.get("duration", 0) or 0)),
                    "keepFrames": bool(raw_settings.get("keepFrames", False)),
                }
                if not tools_status()["ffmpeg"]:
                    self._error("FFmpeg не найден", 500)
                    return
                job = init_job(video_key, settings)
                self._json(job_public(job), 201)

            elif path.startswith("/api/jobs/") and path.endswith("/cancel"):
                job_id = path.split("/")[3]
                with jobs_lock:
                    job = jobs.get(job_id)
                    if not job:
                        self._error("Задача не найдена", 404)
                        return
                    job["cancel"] = True
                    proc = job.get("proc")
                if proc and proc.poll() is None:
                    terminate(proc)
                self._json({"ok": True})

            else:
                self._error("Страница не найдена", 404)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as exc:
            self._error(str(exc), 500)


def main():
    port = int(os.environ.get("PORT", "8000"))
    host = os.environ.get("HOST", "127.0.0.1")
    open_page = "--open" in sys.argv or os.environ.get("OPEN_BROWSER") == "1"
    browser_host = "127.0.0.1" if host in ("0.0.0.0", "", "::") else host
    url = f"http://{browser_host}:{port}"

    def open_browser():
        try:
            webbrowser.open(url)
        except Exception:
            pass

    print("=" * 58)
    print("  VideoBoost AI — улучшение качества и плавности видео")
    print("=" * 58)
    print(f"  Адрес:     {url}")
    print(f"  Папка:     {ROOT}")
    status = tools_status()
    print(f"  FFmpeg:    {'OK' if status['ffmpeg'] else 'НЕ НАЙДЕН'}")
    print(f"  Real-ESRGAN: {'OK' if status['realesrgan'] else 'НЕ НАЙДЕН'}")
    print(f"  RIFE:      {'OK' if status['rife'] else 'НЕ НАЙДЕН'}")
    print(f"  CPU:       {status['cpu']} потоков")
    print("  Ctrl+C — остановить")
    print("=" * 58)

    try:
        server = AppServer((host, port), Handler)
    except OSError as exc:
        busy_codes = {errno.EADDRINUSE, 48, 98, 10048}
        winerror = getattr(exc, "winerror", None)
        if exc.errno in busy_codes or winerror in busy_codes:
            print(f"  Порт {port} уже занят — приложение, похоже, уже запущено.")
            print(f"  Открываю {url}")
            if open_page:
                open_browser()
            return
        raise

    if open_page:
        threading.Timer(0.8, open_browser).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nОстановлено.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
