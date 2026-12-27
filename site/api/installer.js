import { readFile } from 'node:fs/promises';
import { createReleaseHistory } from '../lib/release-history.js';
import { currentRelease } from '../lib/current-release.js';

const template = () => readFile(new URL('../lib/installer.html', import.meta.url), 'utf8');

// The initial document contains the current number, rather than displaying an
// unavailable state while a browser-side request is still loading.
export function renderCount(page, release) {
  if (!Number.isSafeInteger(release.download_count) || release.download_count < 0) return page;
  const count = release.download_count.toLocaleString('en-US');
  let tracking = 'Recorded download requests';
  const started = typeof release.download_tracking_started_at === 'string'
    ? new Date(release.download_tracking_started_at) : null;
  if (started && Number.isFinite(started.getTime())) {
    tracking += ` since <time datetime="${started.toISOString()}">${started.toUTCString()}</time>`;
  }
  const bootstrap = /(<script type="application\/json" id="release-data">)([\s\S]*?)(<\/script>)/;
  const match = page.match(bootstrap);
  if (!match) return page;
  const data = JSON.parse(match[2]);
  if (!Array.isArray(data.releases)) return page;
  const current = data.releases.find(record => record.build_number === release.build_number
    && record.sha256 === release.sha256);
  if (!current) return page;
  current.download_count = release.download_count;
  current.download_tracking_started_at = started && Number.isFinite(started.getTime()) ? started.toISOString() : null;
  return page
    .replace(/<dd data-current-download-count(?:\s[^>]*)?>[\s\S]*?<\/dd>/,
      `<dd data-current-download-count data-count-state="ready">${count}</dd>`)
    .replace(/<small data-current-tracking>[\s\S]*?<\/small>/, `<small data-current-tracking>${tracking}</small>`)
    .replace(bootstrap, (_, before, value, after) => before + JSON.stringify(data).replaceAll('<', '\\u003c') + after);
}

export function createHandler(history = createReleaseHistory(), current = currentRelease, pageTemplate = template,
  { timeoutMs = 2000 } = {}) {
  return async function handler(request, response) {
    response.setHeader('Cache-Control', 'no-store');
    response.setHeader('Content-Type', 'text/html; charset=utf-8');
    if (!['GET', 'HEAD'].includes(request.method)) {
      response.setHeader('Allow', 'GET, HEAD');
      return response.status(405).end('Use GET or HEAD to read the installer.');
    }
    let page;
    try { page = await pageTemplate(); }
    catch { return response.status(503).end('The installer is unavailable; retry the request.'); }
    try {
      const trusted = await current();
      let timer;
      const deadline = new Promise((resolve, reject) => {
        timer = setTimeout(() => reject(new Error('Count lookup timed out')), timeoutMs);
        timer.unref?.();
      });
      let catalog;
      try { catalog = await Promise.race([history.list(trusted), deadline]); }
      finally { clearTimeout(timer); }
      const record = catalog.releases.find(release => release.build_number === trusted.build_number
        && release.sha256 === trusted.sha256);
      if (record) page = renderCount(page, record);
    } catch {
      // Statistics must not prevent installation. The fallback has an honest
      // pending state, which the browser can retry without losing the page.
    }
    return response.status(200).end(request.method === 'HEAD' ? undefined : page);
  };
}

export default createHandler();
