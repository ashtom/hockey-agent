#!/usr/bin/env node
// Uploads a build's zipped dSYMs, or one of its symbol maps, to the install site's private
// Blob storage.
//   OTA_BUILD_TOKEN=… node upload-symbols.js <origin> <pathname> <file>
// The token comes from the environment so it never appears in a process list or a log.
import { readFile } from 'node:fs/promises';
import { upload } from '@vercel/blob/client';

const originalFetch = globalThis.fetch;
globalThis.fetch = (input, options = {}) => originalFetch(input, { ...options, redirect: 'error' });

const [origin, pathname, file] = process.argv.slice(2);
const token = process.env.OTA_BUILD_TOKEN;
if (!origin || !pathname || !file || !token) {
  console.error('Usage: OTA_BUILD_TOKEN=… node upload-symbols.js <origin> <pathname> <file>');
  process.exit(2);
}
try {
  const blob = await upload(pathname, await readFile(file), {
    access: 'private', contentType: pathname.endsWith('.gz') ? 'application/gzip' : 'application/zip', multipart: true,
    handleUploadUrl: `${origin}/api/symbols`, headers: { authorization: `Bearer ${token}` },
  });
  const storedURL = new URL(blob.url);
  if (blob.pathname !== pathname || storedURL.protocol !== 'https:' ||
      !storedURL.hostname.endsWith('.private.blob.vercel-storage.com') || storedURL.pathname !== '/' + pathname) {
    throw new Error('The Blob receipt did not confirm the requested private symbols path.');
  }
  console.log(JSON.stringify({ pathname: blob.pathname }));
} catch (error) {
  // The message can quote the request; never print the token with it.
  console.error(`Symbols upload failed: ${String(error?.message ?? error).replaceAll(token, '<token>')}`);
  process.exit(1);
}
