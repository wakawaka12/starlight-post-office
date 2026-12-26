#!/usr/bin/env node
/**
 * Lightweight HTTP/1.1 static preview server for 《夏末的星轨邮局》.
 * Supports GET/HEAD, Byte-Range (206 Partial Content) for .ogg audio,
 * Cache-Control: no-cache, path-traversal protection, and unbuffered request logs.
 */

import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const GAME_DIR = path.resolve(__dirname, '..', 'game');
const PORT = Number(process.argv[2] || 8765);
const HOST = '127.0.0.1';

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.svg': 'image/svg+xml',
  '.webp': 'image/webp',
  '.ogg': 'audio/ogg',
  '.mp3': 'audio/mpeg',
  '.wav': 'audio/wav',
  '.webm': 'video/webm',
  '.mp4': 'video/mp4',
  '.ico': 'image/x-icon',
};

function logReq(method, urlPath, status) {
  process.stdout.write(`[REQ] ${method} ${urlPath} -> ${status}\n`);
}

function sendText(req, res, status, message, urlPath) {
  res.writeHead(status, {
    'Content-Type': 'text/plain; charset=utf-8',
    'Cache-Control': 'no-cache',
  });
  if (req.method !== 'HEAD') res.end(message);
  else res.end();
  logReq(req.method, urlPath, status);
}

const server = http.createServer((req, res) => {
  const method = req.method || 'GET';
  const rawUrl = req.url || '/';
  let urlPath = '/';
  try {
    urlPath = decodeURIComponent(rawUrl.split('?')[0]);
  } catch {
    return sendText(req, res, 400, 'Bad Request', rawUrl);
  }

  if (method !== 'GET' && method !== 'HEAD') {
    return sendText(req, res, 405, 'Method Not Allowed', urlPath);
  }

  const rel = urlPath === '/' ? 'index.html' : urlPath.replace(/^\/+/, '');
  const resolved = path.resolve(GAME_DIR, rel);
  if (resolved !== GAME_DIR && !resolved.startsWith(GAME_DIR + path.sep)) {
    return sendText(req, res, 403, 'Forbidden', urlPath);
  }

  fs.stat(resolved, (err, stat) => {
    if (err || !stat.isFile()) {
      return sendText(req, res, 404, 'Not Found', urlPath);
    }

    const ext = path.extname(resolved).toLowerCase();
    const contentType = MIME[ext] || 'application/octet-stream';
    const total = stat.size;
    const range = req.headers.range;

    const baseHeaders = {
      'Content-Type': contentType,
      'Accept-Ranges': 'bytes',
      'Cache-Control': 'no-store, no-cache, must-revalidate',
      ETag: `"${stat.size}-${Math.trunc(stat.mtimeMs)}"`,
      'Last-Modified': stat.mtime.toUTCString(),
    };

    if (range) {
      const m = /^bytes=(\d*)-(\d*)$/.exec(range);
      if (!m) {
        res.writeHead(416, { ...baseHeaders, 'Content-Range': `bytes */${total}` });
        res.end();
        logReq(method, urlPath, 416);
        return;
      }
      const start = m[1] ? Number(m[1]) : 0;
      const end = m[2] ? Math.min(total - 1, Number(m[2])) : total - 1;
      if (Number.isNaN(start) || Number.isNaN(end) || start > end || start >= total) {
        res.writeHead(416, { ...baseHeaders, 'Content-Range': `bytes */${total}` });
        res.end();
        logReq(method, urlPath, 416);
        return;
      }
      const chunkSize = end - start + 1;
      res.writeHead(206, {
        ...baseHeaders,
        'Content-Range': `bytes ${start}-${end}/${total}`,
        'Content-Length': chunkSize,
      });
      logReq(method, urlPath, 206);
      if (method === 'HEAD') return res.end();
      const stream = fs.createReadStream(resolved, { start, end });
      stream.on('error', () => res.destroy());
      stream.pipe(res);
      return;
    }

    res.writeHead(200, { ...baseHeaders, 'Content-Length': total });
    logReq(method, urlPath, 200);
    if (method === 'HEAD') return res.end();
    const stream = fs.createReadStream(resolved);
    stream.on('error', () => res.destroy());
    stream.pipe(res);
  });
});

server.listen(PORT, HOST, () => {
  process.stdout.write(`Starlight Post Office preview server listening at http://${HOST}:${PORT} (root: ${GAME_DIR})\n`);
});
