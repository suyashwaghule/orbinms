/* ==========================================================================
   OrbiNMS Mobile Asset Sync Script (mobile/scripts/sync-www.mjs)
   Copies frontend assets into mobile/www/ and injects capacitor-bridge.js
   before auth.js across bundled HTML screens.
   ========================================================================== */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const mobileRoot = path.resolve(__dirname, '..');
const repoRoot = path.resolve(mobileRoot, '..');
const wwwDir = path.join(mobileRoot, 'www');

const BRIDGE_TAG = '<script src="/assets/js/mobile/capacitor-bridge.js?v=1.0.0"></script>';

function copyRecursive(src, dest) {
  if (!fs.existsSync(src)) return;
  const stat = fs.statSync(src);
  if (stat.isDirectory()) {
    fs.mkdirSync(dest, { recursive: true });
    for (const entry of fs.readdirSync(src)) {
      if (entry === '__pycache__' || entry === '.DS_Store') continue;
      copyRecursive(path.join(src, entry), path.join(dest, entry));
    }
  } else {
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    fs.copyFileSync(src, dest);
  }
}

function injectBridgeInHtml(dirPath) {
  for (const entry of fs.readdirSync(dirPath)) {
    const full = path.join(dirPath, entry);
    const stat = fs.statSync(full);
    if (stat.isDirectory()) {
      injectBridgeInHtml(full);
      continue;
    }
    if (!entry.endsWith('.html')) continue;
    let html = fs.readFileSync(full, 'utf8');
    if (html.includes('capacitor-bridge.js')) continue;
    // Inject right before auth.js (matching /assets/js/auth.js or ../../assets/js/auth.js)
    const authRe = /(<script\s+[^>]*src=["'][^"']*assets\/js\/auth\.js[^"']*["'][^>]*><\/script>)/i;
    if (authRe.test(html)) {
      html = html.replace(authRe, `${BRIDGE_TAG}\n    $1`);
    } else if (html.includes('</head>')) {
      html = html.replace('</head>', `    ${BRIDGE_TAG}\n</head>`);
    }
    fs.writeFileSync(full, html, 'utf8');
  }
}

fs.rmSync(wwwDir, { recursive: true, force: true });
fs.mkdirSync(wwwDir, { recursive: true });

for (const file of ['index.html', 'manifest.json', 'site.webmanifest', 'service-worker.js']) {
  const src = path.join(repoRoot, file);
  if (fs.existsSync(src)) {
    fs.copyFileSync(src, path.join(wwwDir, file));
  }
}

for (const folder of ['assets', 'portals', 'favicon_io']) {
  copyRecursive(path.join(repoRoot, folder), path.join(wwwDir, folder));
}

injectBridgeInHtml(wwwDir);
console.log('[sync-www] Synced frontend bundle and injected capacitor-bridge.js into', wwwDir);
