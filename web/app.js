/* VideoBoost AI — фронтенд */

const $ = (id) => document.getElementById(id);
const state = {
  tools: null,
  videos: [],
  jobs: [],
  probe: null,
  activeId: null,
  shownId: null,
  hiddenJobs: new Set(),
  eta: null,
};

function fmtDuration(value) {
  if (value === null || value === undefined || !isFinite(value)) return '—';
  const total = Math.max(0, Math.round(Number(value)));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  if (hours > 0) return `${hours}:${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
}

function tickEta() {
  if (!state.eta || state.eta.final || $('progressBlock').classList.contains('hidden')) return;
  const passed = (Date.now() - state.eta.at) / 1000;
  $('elapsedTime').textContent = 'Прошло: ' + fmtDuration(state.eta.elapsed + passed);
  if (state.eta.total === null) {
    $('etaTime').textContent = 'Осталось: рассчитываем…';
  } else {
    $('etaTime').textContent = 'Осталось: ~' + fmtDuration(Math.max(0, state.eta.total - passed));
  }
}

const PRESETS = {
  hair: {
    icon: '💇', name: 'Волосы и текстуры', desc: '×4 AI + микрорезкость — виден каждый волосок',
    settings: { model: 'realesr-animevideov3-x4', scale: 4, fpsMultiplier: 1, rifeModel: 'rife-v4.6', finalScale: 2, crf: 12, sharpness: 0.5, detail: 0.6, tune: 'film', preset: 'veryslow', esrganTta: true, rifeSpatialTta: false, rifeTemporalTta: false, rifeUhd: false, denoise: false, autoBright: true, duration: 0 },
  },
  cinema: {
    icon: '🎬', name: 'Кино / реальное видео', desc: '×2 детали, плавность ×2 — быстро',
    settings: { model: 'realesr-animevideov3-x2', scale: 2, fpsMultiplier: 2, rifeModel: 'rife-v4.6', finalScale: 0, crf: 15, sharpness: 0.2, detail: 0.35, tune: 'film', preset: 'slow', esrganTta: false, rifeSpatialTta: false, rifeTemporalTta: false, rifeUhd: false, denoise: false, autoBright: true, duration: 0 },
  },
  max: {
    icon: '💎', name: 'Максимум качества', desc: 'x4plus ×4 + TTA — очень медленно',
    settings: { model: 'realesrgan-x4plus', scale: 4, fpsMultiplier: 2, rifeModel: 'rife-v4.6', finalScale: 0, crf: 12, sharpness: 0.3, detail: 0.45, tune: 'film', preset: 'veryslow', esrganTta: true, rifeSpatialTta: true, rifeTemporalTta: true, rifeUhd: true, denoise: false, autoBright: true, duration: 0 },
  },
  anime: {
    icon: '🌸', name: 'Аниме / мультфильм', desc: 'модель animevideov3, ×4',
    settings: { model: 'realesr-animevideov3-x4', scale: 4, fpsMultiplier: 2, rifeModel: 'rife-v4.6', finalScale: 0, crf: 14, sharpness: 0.15, detail: 0.2, tune: 'animation', preset: 'slow', esrganTta: false, rifeSpatialTta: true, rifeTemporalTta: false, rifeUhd: false, denoise: false, autoBright: true, duration: 0 },
  },
  smooth: {
    icon: '🌊', name: 'Максимум плавности', desc: 'FPS ×4, лёгкое улучшение',
    settings: { model: 'realesr-animevideov3-x2', scale: 2, fpsMultiplier: 4, rifeModel: 'rife-v4.6', finalScale: 2, crf: 16, sharpness: 0.2, detail: 0.3, tune: 'film', preset: 'slow', esrganTta: false, rifeSpatialTta: false, rifeTemporalTta: false, rifeUhd: false, denoise: false, autoBright: true, duration: 0 },
  },
  test: {
    icon: '⚡', name: 'Быстрый тест', desc: '3 секунды, ×2, без TTA',
    settings: { model: 'realesr-animevideov3-x2', scale: 2, fpsMultiplier: 2, rifeModel: 'rife-v4.6', finalScale: 0, crf: 16, sharpness: 0.2, detail: 0.3, tune: 'film', preset: 'medium', esrganTta: false, rifeSpatialTta: false, rifeTemporalTta: false, rifeUhd: false, denoise: false, autoBright: true, duration: 3 },
  },
};

async function api(path, options = {}) {
  const response = await fetch(path, options);
  let data;
  try { data = await response.json(); } catch (_) { data = {}; }
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

function toast(message, isError = false) {
  const el = $('toast');
  el.textContent = message;
  el.classList.toggle('error', isError);
  el.classList.add('show');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => el.classList.remove('show'), 4200);
}

function fmtSize(bytes) {
  if (!bytes && bytes !== 0) return '—';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(0) + ' КБ';
  return (bytes / 1024 / 1024).toFixed(1) + ' МБ';
}

function fmtMinutes(seconds) {
  if (seconds < 90) return `≈ ${Math.round(seconds)} сек`;
  if (seconds < 5400) return `≈ ${(seconds / 60).toFixed(0)} мин`;
  return `≈ ${(seconds / 3600).toFixed(1)} ч`;
}

function fillSelect(el, values, selected) {
  el.innerHTML = '';
  (values || []).forEach((value) => {
    const option = document.createElement('option');
    option.value = String(value);
    option.textContent = String(value).replace('realesrgan-', '').replace('realesr-', '').replace('rife-', 'RIFE ');
    el.appendChild(option);
  });
  if (selected !== undefined) el.value = String(selected);
}

async function loadTools() {
  try {
    state.tools = await api('/api/tools');
    const items = [
      ['FFmpeg', state.tools.ffmpeg],
      ['Real-ESRGAN', state.tools.realesrgan],
      ['RIFE', state.tools.rife],
    ];
    $('toolBadges').innerHTML = items.map(([name, ok]) =>
      `<span class="tool-pill"><span class="dot ${ok ? '' : 'off'}"></span>${name}</span>`
    ).join('');
    fillSelect($('model'), state.tools.esrganModels, state.tools.esrganModels[0]);
    fillSelect($('rifeModel'), state.tools.rifeModels, state.tools.rifeModels[0]);
    if (!state.tools.realesrgan) toast('Real-ESRGAN не найден — увеличение будет через FFmpeg', true);
    if (!state.tools.rife) toast('RIFE не найден — плавность будет через FFmpeg', true);
  } catch (e) { toast('Не удалось получить статус инструментов: ' + e.message, true); }
}

async function loadVideos() {
  try {
    const data = await api('/api/videos');
    state.videos = data.videos;
    const select = $('videoSelect');
    const previous = select.value;
    select.innerHTML = '';
    if (!state.videos.length) {
      const option = document.createElement('option');
      option.textContent = 'Нет видео — загрузите файл';
      option.value = '';
      select.appendChild(option);
    }
    state.videos.forEach((video) => {
      const option = document.createElement('option');
      option.value = video.key;
      option.textContent = (video.uploaded ? '⬆ ' : '🎞 ') + video.name + '  ·  ' + fmtSize(video.size);
      select.appendChild(option);
    });
    if (previous && state.videos.some((v) => v.key === previous)) select.value = previous;
    if (!select.value && state.videos.length) select.value = state.videos[0].key;
    if (select.value) await selectVideo(select.value);
  } catch (e) { toast('Не удалось загрузить список видео: ' + e.message, true); }
}

async function selectVideo(key) {
  if (!key) return;
  $('videoSelect').value = key;
  try {
    state.probe = await api('/api/probe?video=' + encodeURIComponent(key));
    const p = state.probe;
    $('videoInfo').innerHTML = `<div class="row">
      <span><b>${p.width}×${p.height}</b> px</span>
      <span><b>${Number(p.fps).toFixed(2)}</b> FPS</span>
      <span><b>${fmtDuration(p.duration)}</b></span>
      <span><b>${p.frames || '—'}</b> кадров</span>
      <span>${p.audio ? '🔊 звук есть' : '🔇 без звука'}</span>
    </div>`;
    const src = '/api/source?video=' + encodeURIComponent(key);
    if ($('sourceVideo').getAttribute('src') !== src) $('sourceVideo').src = src;
    $('sourceWrap').classList.remove('hidden');
    updateEstimate();
  } catch (e) {
    $('videoInfo').textContent = 'Не удалось прочитать видео: ' + e.message;
  }
}

function renderPresets() {
  $('presets').innerHTML = Object.entries(PRESETS).map(([key, preset]) => `
    <button class="preset" data-preset="${key}">
      <span class="p-icon">${preset.icon}</span>
      <span class="p-name">${preset.name}</span>
      <span class="p-desc">${preset.desc}</span>
    </button>`).join('');
  $('presets').querySelectorAll('.preset').forEach((button) => {
    button.addEventListener('click', () => applyPreset(button.dataset.preset));
  });
}

function applyPreset(key) {
  const preset = PRESETS[key];
  if (!preset) return;
  const s = preset.settings;
  Object.entries(s).forEach(([id, value]) => {
    const el = $(id);
    if (!el) return;
    if (id === 'model' || id === 'rifeModel') {
      if (!Array.from(el.options).some((option) => option.value === String(value))) return;
    }
    if (el.type === 'checkbox') el.checked = !!value;
    else el.value = String(value);
  });
  $('sharpnessVal').textContent = Number(s.sharpness).toFixed(2);
  $('detailVal').textContent = Number(s.detail ?? 0.35).toFixed(2);
  $('start').value = String(s.start ?? 0);
  $('presets').querySelectorAll('.preset').forEach((b) => b.classList.toggle('active', b.dataset.preset === key));
  updateEstimate();
}

function readSettings() {
  return {
    model: $('model').value,
    scale: Number($('scale').value),
    fpsMultiplier: Number($('fpsMultiplier').value),
    rifeModel: $('rifeModel').value,
    esrganTta: $('esrganTta').checked,
    rifeSpatialTta: $('rifeSpatialTta').checked,
    rifeTemporalTta: $('rifeTemporalTta').checked,
    rifeUhd: $('rifeUhd').checked,
    denoise: $('denoise').checked,
    autoBright: $('autoBright').checked,
    keepFrames: $('keepFrames').checked,
    finalScale: Number($('finalScale').value),
    sharpness: Number($('sharpness').value),
    detail: Number($('detail').value),
    tune: $('tune') ? $('tune').value : 'film',
    crf: Number($('crf').value),
    preset: $('preset').value,
    start: Number($('start').value) || 0,
    duration: Number($('duration').value) || 0,
  };
}

function updateEstimate() {
  const p = state.probe;
  const s = readSettings();
  if (!p || !p.frames) { $('estimate').textContent = 'Выберите видео для оценки времени обработки.'; return; }
  const area = Math.max(0.2, (p.width * p.height) / (576 * 576));
  const trimDuration = s.duration > 0 ? Math.min(s.duration, p.duration) : p.duration;
  const frames = Math.round(p.frames * (trimDuration / (p.duration || 1)));
  // Условная «стоимость» модели относительно x4plus (замерено на слабом Intel UHD).
  const modelCost = {
    'realesrgan-x4plus': 1,
    'realesrgan-x4plus-anime': 0.7,
    'realesr-animevideov3-x2': 0.04,
    'realesr-animevideov3-x3': 0.045,
    'realesr-animevideov3-x4': 0.05,
    'realesr-animevideov3': 0.05,
  }[s.model] ?? 0.1;
  const esrgan = s.scale > 1
    ? 80 * modelCost * area * Math.pow(s.scale / 2, 2) * (s.esrganTta ? 2.6 : 1)
    : 0;
  const ttaFactor = (s.rifeSpatialTta ? 1.7 : 1) * (s.rifeTemporalTta ? 1.7 : 1);
  const rife = s.fpsMultiplier > 1 ? 3.1 * (Math.pow(s.scale, 2) / 4) * area * ttaFactor * (s.fpsMultiplier - 1) * 0.55 : 0;
  const total = frames * (esrgan + rife) + 25;
  state.estimateSeconds = total;
  const slow = modelCost > 0.5;
  $('estimate').innerHTML = `⏱ Ориентировочно <b>${fmtMinutes(total)}</b> на этом компьютере. ` +
    `Кадров: ${frames}, разрешение ×${s.scale}, плавность ×${s.fpsMultiplier}.` +
    (slow ? ' <b>x4plus</b> — тяжёлая модель: на слабой видеокарте может идти очень долго, для пробы включите «Быстрый тест».' : '');
}

async function startJob() {
  const video = $('videoSelect').value;
  if (!video) { toast('Сначала выберите или загрузите видео', true); return; }
  if (state.estimateSeconds && state.estimateSeconds > 1200) {
    const ok = confirm(`Оценка времени: ${fmtMinutes(state.estimateSeconds)}. Это очень долго.\nЗапустить обработку всё равно?`);
    if (!ok) return;
  }
  try {
    const data = await api('/api/jobs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ video, settings: readSettings() }),
    });
    state.activeId = data.id;
    state.shownId = null;
    $('emptyState').classList.add('hidden');
    $('resultBlock').classList.add('hidden');
    $('progressBlock').classList.remove('hidden');
    $('startBtn').disabled = true;
    toast('Задача добавлена в очередь');
    pollJobs();
  } catch (e) { toast('Не удалось запустить: ' + e.message, true); }
}

function setStatus(status, text) {
  const el = $('jobStatus');
  el.textContent = text || status;
  el.className = 'status ' + status;
}

function renderProgress(job) {
  $('stageName').textContent = job.stage || job.message || 'Обработка…';
  $('progressPct').textContent = Math.round(job.progress || 0) + '%';
  $('progressBar').style.width = (job.progress || 0) + '%';
  state.eta = {
    elapsed: Number(job.elapsed) || 0,
    total: (job.eta === null || job.eta === undefined) ? null : Number(job.eta),
    at: Date.now(),
    final: ['done', 'error', 'cancelled'].includes(job.status),
  };
  if (state.eta.final) {
    $('elapsedTime').textContent = 'Прошло: ' + fmtDuration(state.eta.elapsed);
    $('etaTime').textContent = job.status === 'done'
      ? 'Готово за ' + fmtDuration(state.eta.elapsed)
      : 'Обработка остановлена';
  }
  tickEta();
  $('progressMeta').textContent = job.message || '';
  $('logBox').textContent = (job.log || []).slice(-45).join('\n');
  const timings = job.timings || {};
  const done = Object.entries(timings).map(([k, v]) => `${({ extract: 'кадры', upscale: 'AI', interpolate: 'RIFE', encode: 'кодирование' })[k] || k}: ${v.toFixed(1)}с`).join(' · ');
  if (done) $('progressMeta').textContent += '   [' + done + ']';
  setStatus(job.status, ({ queued: 'В очереди', running: job.stage || 'Обработка', done: 'Готово', error: 'Ошибка', cancelled: 'Отменено' })[job.status] || job.status);
  $('cancelBtn').classList.toggle('hidden', job.status !== 'running' && job.status !== 'queued');
  $('startBtn').disabled = job.status === 'running' || job.status === 'queued';
}

function showResult(job) {
  $('progressBlock').classList.add('hidden');
  $('resultBlock').classList.remove('hidden');
  $('resultVideo').src = job.output;
  $('resultVideo').poster = job.poster || '';
  $('beforeVideo').src = '/api/source?video=' + encodeURIComponent(job.videoKey);
  $('beforeVideo').poster = '/api/poster?video=' + encodeURIComponent(job.videoKey);
  $('downloadBtn').href = job.output + '&download=1';
  $('resultMeta').textContent = fmtSize(job.outputSize) + ' · ' + job.videoName +
    (job.brightened ? ' · осветлено' : '');
  $('openBtn').onclick = () => window.open(job.output, '_blank');
  const resultName = new URL(job.output, location.href).searchParams.get('name') || '';
  const compareUrl = '/static/compare.html?source=' + encodeURIComponent(job.videoKey) +
    '&result=' + encodeURIComponent(resultName) +
    '&name=' + encodeURIComponent(job.videoName) +
    '&info=' + encodeURIComponent('×' + job.settings.scale + ' детали · ' + job.settings.fpsMultiplier + '× FPS');
  $('comparePageBtn').onclick = () => window.open(compareUrl, '_blank');
  toast('Готово! Улучшенное видео ниже');
}

function renderHistory() {
  const visible = state.jobs.filter((job) => !state.hiddenJobs.has(job.id));
  $('history').innerHTML = visible.length ? visible.map((job) => `
    <div class="history-item" data-id="${job.id}">
      <span class="h-dot h-${job.status}"></span>
      <span class="h-name">${job.videoName}</span>
      <span class="h-meta">×${job.settings.scale} · ${job.settings.fpsMultiplier}×FPS · ${job.status === 'done' ? 'готово' : job.status === 'running' ? Math.round(job.progress) + '%' : job.status}</span>
    </div>`).join('') : '<span class="muted" style="font-size:11px">Пока нет обработок</span>';
  $('history').querySelectorAll('.history-item').forEach((el) => {
    el.addEventListener('click', () => {
      const job = state.jobs.find((j) => j.id === el.dataset.id);
      if (!job) return;
      if (job.status === 'done') { showResult(job); setStatus('done', 'Готово'); }
      else { $('progressBlock').classList.remove('hidden'); $('resultBlock').classList.add('hidden'); renderProgress(job); }
    });
  });
}

async function pollJobs() {
  try {
    const data = await api('/api/jobs');
    state.jobs = data.jobs;
    renderHistory();
    let active = state.activeId ? state.jobs.find((j) => j.id === state.activeId) : null;
    if (!active) active = state.jobs.find((j) => j.status === 'running' || j.status === 'queued');
    if (active && active.status !== 'done' && active.status !== 'error' && active.status !== 'cancelled') {
      state.activeId = active.id;
      renderProgress(active);
    } else if (active && state.shownId !== active.id) {
      state.shownId = active.id;
      state.activeId = null;
      renderProgress(active);
      if (active.status === 'done') showResult(active);
      else toast('Ошибка: ' + active.message, true);
    } else {
      $('startBtn').disabled = false;
    }
  } catch (e) { /* сеть временно недоступна — следующая попытка */ }
}

function setupUpload() {
  const zone = $('dropZone');
  const input = $('fileInput');
  $('browseBtn').addEventListener('click', (e) => { e.stopPropagation(); input.click(); });
  zone.addEventListener('click', () => input.click());
  zone.addEventListener('dragover', (e) => { e.preventDefault(); zone.classList.add('drag'); });
  zone.addEventListener('dragleave', () => zone.classList.remove('drag'));
  zone.addEventListener('drop', (e) => {
    e.preventDefault(); zone.classList.remove('drag');
    if (e.dataTransfer.files.length) uploadFile(e.dataTransfer.files[0]);
  });
  input.addEventListener('change', () => { if (input.files.length) uploadFile(input.files[0]); });
}

async function uploadFile(file) {
  if (!file) return;
  toast('Загружаем ' + file.name + '…');
  try {
    const data = await new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', '/api/upload?name=' + encodeURIComponent(file.name));
      xhr.setRequestHeader('Content-Type', 'application/octet-stream');
      xhr.upload.onprogress = (event) => {
        if (!event.lengthComputable) return;
        const percent = Math.round((event.loaded / event.total) * 100);
        toast(`Загружаем ${file.name}: ${percent}%`);
      };
      xhr.onload = () => {
        let payload = {};
        try { payload = JSON.parse(xhr.responseText || '{}'); } catch (_) { payload = {}; }
        if (xhr.status >= 200 && xhr.status < 300) resolve(payload);
        else reject(new Error(payload.error || `HTTP ${xhr.status}`));
      };
      xhr.onerror = () => reject(new Error('Сетевая ошибка при загрузке'));
      xhr.send(file);
    });
    await loadVideos();
    $('videoSelect').value = data.video;
    await selectVideo(data.video);
    toast('Файл загружен: ' + data.name);
  } catch (e) { toast('Ошибка загрузки: ' + e.message, true); }
}

function setupCompare() {
  $('compareToggle').addEventListener('click', () => {
    const split = $('players').classList.toggle('split');
    $('beforeWrap').classList.toggle('hidden', !split);
    $('syncToggle').classList.toggle('hidden', !split);
    $('compareToggle').textContent = split ? '◫ Только результат' : '◧ Сравнить «до / после»';
  });
  let syncing = false;
  $('syncToggle').addEventListener('click', () => {
    const a = $('beforeVideo'), b = $('resultVideo');
    if (!syncing) {
      a.currentTime = 0; b.currentTime = 0;
      a.play(); b.play();
      syncing = true;
      $('syncToggle').textContent = '⏸ Пауза';
    } else {
      a.pause(); b.pause();
      syncing = false;
      $('syncToggle').textContent = '▶ Воспроизвести синхронно';
    }
  });
}

async function cancelJob() {
  if (!state.activeId) return;
  try {
    await api('/api/jobs/' + state.activeId + '/cancel', { method: 'POST' });
    toast('Отмена запрошена');
    pollJobs();
  } catch (e) { toast('Не удалось отменить: ' + e.message, true); }
}

function bind() {
  $('videoSelect').addEventListener('change', (e) => selectVideo(e.target.value));
  $('refreshVideos').addEventListener('click', loadVideos);
  $('startBtn').addEventListener('click', startJob);
  $('cancelBtn').addEventListener('click', cancelJob);
  $('advancedToggle').addEventListener('click', () => {
    const el = $('advanced');
    el.classList.toggle('hidden');
    $('advancedToggle').textContent = el.classList.contains('hidden') ? 'Дополнительно ▾' : 'Свернуть ▴';
  });
  ['scale', 'fpsMultiplier', 'esrganTta', 'rifeSpatialTta', 'rifeTemporalTta', 'duration', 'start'].forEach((id) => {
    $(id).addEventListener('change', updateEstimate);
  });
  $('sharpness').addEventListener('input', () => {
    $('sharpnessVal').textContent = Number($('sharpness').value).toFixed(2);
  });
  $('detail').addEventListener('input', () => {
    $('detailVal').textContent = Number($('detail').value).toFixed(2);
  });
  $('clearHistory').addEventListener('click', () => {
    state.jobs.filter((j) => j.status !== 'running').forEach((j) => state.hiddenJobs.add(j.id));
    renderHistory();
  });
  setupUpload();
  setupCompare();
}

async function init() {
  bind();
  renderPresets();
  await loadTools();
  await loadVideos();
  applyPreset('cinema');
  pollJobs();
  setInterval(pollJobs, 1200);
  setInterval(tickEta, 250);
  setInterval(() => { if (!state.activeId) loadVideos(); }, 15000);
}

init();
