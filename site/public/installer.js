export function formatLocalDate(value, locale, timeZone) {
  if (typeof value !== 'string' || !value.trim()) return null;
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return null;
  return new Intl.DateTimeFormat(locale, {
    dateStyle: 'medium', timeStyle: 'short', ...(timeZone ? { timeZone } : {}),
  }).format(date);
}

export function formatFileSize(value, locale) {
  if (!Number.isSafeInteger(value) || value < 0) return null;
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let amount = value, unit = 0;
  while (amount >= 1000 && unit < units.length - 1) { amount /= 1000; unit += 1; }
  const digits = unit > 0 ? 1 : 0;
  return `${new Intl.NumberFormat(locale, { maximumFractionDigits: digits }).format(amount)} ${units[unit]}`;
}

export function formatDownloadCount(value, locale) {
  return Number.isSafeInteger(value) && value >= 0 ? new Intl.NumberFormat(locale).format(value) : 'Unavailable';
}

export function mergeReleases(initial, incoming) {
  const records = new Map(initial.map(release => [String(release.build_number), release]));
  for (const release of incoming) records.set(String(release.build_number), release);
  return sortReleases([...records.values()]);
}

export function sortReleases(releases) {
  return [...releases].sort((a, b) => {
    const left = String(a.build_number).split('.').map(Number);
    const right = String(b.build_number).split('.').map(Number);
    for (let i = 0; i < Math.max(left.length, right.length); i += 1) {
      const delta = (right[i] || 0) - (left[i] || 0);
      if (delta) return delta;
    }
    return 0;
  });
}

function element(tag, text, className, doc = document) {
  const result = doc.createElement(tag);
  if (text !== undefined) result.textContent = text;
  if (className) result.className = className;
  return result;
}

function localizeTimes(root = document) {
  for (const time of root.querySelectorAll('time[datetime]')) {
    const formatted = formatLocalDate(time.dateTime);
    if (formatted) {
      time.textContent = formatted;
      time.title = time.dateTime;
    }
  }
}

function notesFor(release, className, doc = document) {
  const notes = Array.isArray(release.notes) ? release.notes.filter(note => typeof note === 'string' && note.trim()) : [];
  if (!notes.length) return element('p', 'No release notes were recorded for this build.', 'empty-notes', doc);
  const list = element('ul', undefined, className, doc);
  for (const note of notes) list.append(element('li', note, undefined, doc));
  return list;
}

function dated(value, doc = document) {
  const formatted = formatLocalDate(value);
  if (!formatted) return element('span', 'Release date unavailable', undefined, doc);
  const time = element('time', formatted, undefined, doc);
  time.dateTime = value;
  time.title = value;
  return time;
}

function trackingText(release) {
  const date = typeof release.download_tracking_started_at === 'string' && formatLocalDate(release.download_tracking_started_at);
  return date ? `Recorded download requests since ${date}` : 'Tracking not recorded for this build';
}

function setCurrentDetails(release, doc, previous) {
  const count = doc.querySelector('[data-current-download-count]');
  if (count && Number.isSafeInteger(release.download_count) && release.download_count >= 0) {
    const text = formatDownloadCount(release.download_count);
    if (count.textContent !== text) count.textContent = text;
    count.dataset.countState = 'ready';
  }
  const tracking = doc.querySelector('[data-current-tracking]');
  if (tracking && previous?.download_tracking_started_at !== release.download_tracking_started_at) {
    const date = release.download_tracking_started_at;
    if (formatLocalDate(date)) tracking.replaceChildren('Recorded download requests since ', dated(date, doc));
    else tracking.textContent = trackingText(release);
  }
  const notes = doc.querySelector('[data-current-notes]');
  if (notes && JSON.stringify(previous?.notes) !== JSON.stringify(release.notes)) {
    notes.replaceChildren(notesFor(release, '', doc));
  }
}

function historySignature(releases, currentBuild) {
  return JSON.stringify(sortReleases(releases).filter(release => String(release.build_number) !== currentBuild)
    .map(release => [release.build_number, release.version, release.published_at, release.size_bytes,
      release.download_count ?? null, release.download_tracking_started_at ?? null, release.notes]));
}

function renderHistory(releases, currentBuild, doc) {
  const history = doc.getElementById('release-history');
  if (!history) return;
  const older = sortReleases(releases).filter(release => String(release.build_number) !== currentBuild);
  const fragment = doc.createDocumentFragment();
  for (const release of older) {
    const item = element('article', undefined, 'history-item', doc);
    const heading = element('h3', `Version ${release.version} `, undefined, doc);
    heading.append(element('span', `· Build ${release.build_number}`, 'build-label', doc));
    item.append(heading);
    const metadata = element('p', undefined, 'history-meta', doc);
    metadata.append(dated(release.published_at, doc));
    const size = element('span', formatFileSize(release.size_bytes) ?? 'File size unavailable', undefined, doc);
    if (Number.isSafeInteger(release.size_bytes)) size.title = `${new Intl.NumberFormat().format(release.size_bytes)} bytes`;
    metadata.append(size);
    const downloads = element('span', `Downloads: ${formatDownloadCount(release.download_count)}`, undefined, doc);
    downloads.title = trackingText(release);
    metadata.append(downloads);
    item.append(metadata, notesFor(release, 'history-notes', doc));
    fragment.append(item);
  }
  if (!older.length) fragment.append(element('p', 'Earlier builds will appear here.', 'history-empty', doc));
  history.replaceChildren(fragment);
}

// Server-rendered metrics stay visible while background reads run. A refresh never
// guesses an increment: the download endpoint's durable count remains authoritative.
export function startInstaller({ document: doc = globalThis.document, window: win = globalThis.window,
  fetch: read = globalThis.fetch.bind(globalThis), timers = win } = {}) {
  localizeTimes(doc);
  const note = doc.getElementById('timezone-note');
  if (note) note.textContent = `Times shown in ${new Intl.DateTimeFormat().resolvedOptions().timeZone || 'your local time zone'}.`;
  const currentBuild = doc.body.dataset.currentBuild;
  let releases = [];
  try {
    const initial = JSON.parse(doc.getElementById('release-data')?.textContent || '{}').releases;
    if (Array.isArray(initial)) releases = initial;
  } catch {}
  let current = releases.find(release => String(release.build_number) === currentBuild);
  let signature = historySignature(releases, currentBuild);
  const count = doc.querySelector('[data-current-download-count]');
  if (count && count.dataset.countState !== 'ready') {
    count.textContent = '—';
    count.dataset.countState = 'pending';
  }
  let stopped = false, suspended = false, inFlight = null, controller = null, queued = false;
  let interval = null;
  const downloads = new Set();
  const visible = () => !stopped && !suspended && doc.visibilityState !== 'hidden';
  function unavailable() {
    if (count && count.dataset.countState !== 'ready') {
      count.textContent = 'Unavailable';
      count.dataset.countState = 'unavailable';
      const tracking = doc.querySelector('[data-current-tracking]');
      if (tracking) tracking.textContent = 'Download statistics temporarily unavailable.';
    }
  }
  function refresh() {
    if (!visible()) return Promise.resolve();
    if (inFlight) { queued = true; return inFlight; }
    // Start on a microtask so even a synchronous fetch failure clears the assigned flight.
    inFlight = Promise.resolve().then(async () => {
      if (!visible()) { inFlight = null; return; }
      controller = new win.AbortController();
      const timeout = timers.setTimeout(() => controller?.abort(), 10000);
      try {
        const response = await read('/api/releases', { cache: 'no-store', credentials: 'omit', signal: controller.signal });
        if (!response.ok) throw new Error('Release history unavailable');
        const value = await response.json();
        if (!Array.isArray(value.releases)) throw new Error('Invalid release history');
        const next = value.releases.find(release => String(release.build_number) === currentBuild);
        if (!next || !Number.isSafeInteger(next.download_count) || next.download_count < 0) {
          throw new Error('Current download count unavailable');
        }
        if (stopped) return;
        setCurrentDetails(next, doc, current);
        const merged = mergeReleases(releases, value.releases);
        const nextSignature = historySignature(merged, currentBuild);
        if (nextSignature !== signature) renderHistory(merged, currentBuild, doc);
        signature = nextSignature;
        releases = merged;
        current = next;
      } catch {
        if (visible()) unavailable();
      } finally {
        timers.clearTimeout(timeout);
        controller = null;
        inFlight = null;
        if (queued) { queued = false; refresh(); }
      }
    });
    return inFlight;
  }
  function clearDownloads() {
    for (const timer of downloads) timers.clearTimeout(timer);
    downloads.clear();
  }
  function pause() {
    if (interval !== null) timers.clearInterval(interval);
    interval = null;
    clearDownloads();
    queued = false;
    controller?.abort();
  }
  function resume() {
    if (!visible()) { pause(); return; }
    if (interval === null) interval = timers.setInterval(refresh, 15000);
    refresh();
  }
  function downloaded(event) {
    if (event.defaultPrevented) return;
    const link = event.target?.closest?.('a.download[href], a.install[href]');
    if (!link) return;
    const url = new URL(link.href, doc.baseURI);
    const download = url.origin === win.location.origin && url.pathname === '/api/download'
      && url.searchParams.get('build') === currentBuild;
    const install = link.classList.contains('install') && url.protocol === 'itms-services:'
      && url.searchParams.get('action') === 'download-manifest';
    if (!download && !install) return;
    clearDownloads();
    // The navigation starts the server write. Retry shortly afterward, without
    // intercepting the link or counting a click as a completed server request.
    for (const delay of [750, 2500]) {
      const timer = timers.setTimeout(() => { downloads.delete(timer); refresh(); }, delay);
      downloads.add(timer);
    }
  }
  const focus = () => { if (visible()) refresh(); };
  const hide = () => { suspended = true; pause(); };
  const show = () => { if (suspended) { suspended = false; resume(); } };
  doc.addEventListener('click', downloaded);
  doc.addEventListener('visibilitychange', resume);
  win.addEventListener('focus', focus);
  win.addEventListener('pagehide', hide);
  win.addEventListener('pageshow', show);
  resume();
  return {
    refresh,
    dispose() {
      stopped = true;
      pause();
      doc.removeEventListener('click', downloaded);
      doc.removeEventListener('visibilitychange', resume);
      win.removeEventListener('focus', focus);
      win.removeEventListener('pagehide', hide);
      win.removeEventListener('pageshow', show);
    },
  };
}

if (typeof document !== 'undefined') startInstaller();
