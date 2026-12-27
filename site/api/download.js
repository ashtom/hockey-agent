import { createReleaseHistory, releaseMetadata, ReleaseError } from '../lib/release-history.js';
import { currentRelease } from '../lib/current-release.js';

export function createHandler(history = createReleaseHistory(), current = currentRelease) {
  return async function handler(request, response) {
    response.setHeader('Cache-Control', 'no-store');
    const send = (status, error) => response.status(status).json({ error });
    if (!['GET', 'HEAD'].includes(request.method)) {
      response.setHeader('Allow', 'GET, HEAD');
      return send(405, 'Use GET or HEAD to download the current build.');
    }
    const build = request.query?.build;
    if (typeof build !== 'string' || !/^[1-9]\d{0,3}$/.test(build)) {
      return send(400, 'Specify one valid build number.');
    }
    const platform = request.query?.platform;
    if (platform !== undefined && platform !== 'mac') return send(400, 'Unknown download platform.');
    try {
      const trusted = releaseMetadata(await current());
      if (build !== trusted.build_number) return send(404, 'This build is not available from the current installer.');
      if (platform !== 'mac' && trusted.ios === false) return send(404, 'No iOS download is available for this build.');
      if (platform === 'mac' && !trusted.macos) return send(404, 'No Mac download is available for this build.');
      // Count server-side download starts, not clicks, completed transfers or
      // installations. HEAD probes never increment the number.
      if (request.method === 'GET') {
        try {
          await history.recordDownload(trusted);
          response.setHeader('X-Download-Tracking', 'recorded');
        } catch {
          // Analytics must not prevent an otherwise valid app download. No
          // credentials or storage diagnostics are exposed on this path.
          response.setHeader('X-Download-Tracking', 'unavailable');
        }
      }
      response.setHeader('Location', '/' + (platform === 'mac' ? trusted.macos.zip : trusted.ipa));
      return response.status(302).end();
    } catch (error) {
      return send(error instanceof ReleaseError ? error.status : 503,
        error instanceof ReleaseError ? error.message : 'Download is unavailable; retry the request.');
    }
  };
}

export default createHandler();
