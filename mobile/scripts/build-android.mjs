import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const mobileRoot = path.resolve(__dirname, '..');
const androidRoot = path.join(mobileRoot, 'android');

const allowedTasks = new Set([
  'assembleDebug',
  'assembleRelease',
  'bundleRelease',
]);

const args = process.argv.slice(2);
const skipSync = args.includes('--skip-sync');
const task = args.find((arg) => !arg.startsWith('--')) || 'assembleDebug';

if (!allowedTasks.has(task)) {
  console.error(`[build-android] Unsupported Gradle task: ${task}`);
  console.error('[build-android] Supported tasks: assembleDebug, assembleRelease, bundleRelease');
  process.exit(1);
}

function getJavaMajorVersion(javaHome) {
  if (!javaHome) return null;
  const javaBin = path.join(
    javaHome,
    'bin',
    process.platform === 'win32' ? 'java.exe' : 'java'
  );
  if (!fs.existsSync(javaBin)) return null;
  const probe = spawnSync(javaBin, ['-version'], { encoding: 'utf8' });
  const text = `${probe.stdout || ''}\n${probe.stderr || ''}`;
  const match = text.match(/version\s+"(\d+)(?:\.\d+)?/);
  return match ? Number(match[1]) : null;
}

function resolveJavaHome() {
  const candidates = [];
  if (process.env.JAVA_HOME) candidates.push(process.env.JAVA_HOME);

  const jdksDir = path.join(os.homedir(), '.jdks');
  if (fs.existsSync(jdksDir)) {
    for (const entry of fs.readdirSync(jdksDir).sort().reverse()) {
      candidates.push(path.join(jdksDir, entry));
    }
  }

  if (process.platform === 'win32') {
    candidates.push('C:\\Program Files\\Android\\Android Studio\\jbr');
  }

  for (const candidate of candidates) {
    const major = getJavaMajorVersion(candidate);
    // Gradle 8.11.1 + AGP 8.7 requires JDK 17-23 (JDK 25 causes class version 69 error)
    if (major !== null && major >= 17 && major <= 23) {
      return { javaHome: candidate, major };
    }
  }
  return { javaHome: process.env.JAVA_HOME || '', major: null };
}

function resolveAndroidSdk() {
  if (process.env.ANDROID_HOME && fs.existsSync(process.env.ANDROID_HOME)) {
    return process.env.ANDROID_HOME;
  }
  if (process.env.ANDROID_SDK_ROOT && fs.existsSync(process.env.ANDROID_SDK_ROOT)) {
    return process.env.ANDROID_SDK_ROOT;
  }
  if (process.platform === 'win32' && process.env.LOCALAPPDATA) {
    const winDefault = path.join(process.env.LOCALAPPDATA, 'Android', 'Sdk');
    if (fs.existsSync(winDefault)) return winDefault;
  }
  const unixDefault =
    process.platform === 'darwin'
      ? path.join(os.homedir(), 'Library', 'Android', 'sdk')
      : path.join(os.homedir(), 'Android', 'Sdk');
  return fs.existsSync(unixDefault) ? unixDefault : '';
}

function runOrExit(command, cmdArgs, cwd, env) {
  const isWin = process.platform === 'win32';
  const result = isWin
    ? spawnSync(process.env.ComSpec || 'cmd.exe', ['/d', '/s', '/c', [command, ...cmdArgs].join(' ')], {
        cwd,
        env,
        stdio: 'inherit',
      })
    : spawnSync(command, cmdArgs, {
        cwd,
        env,
        stdio: 'inherit',
      });
  if (result.status !== 0) {
    process.exit(result.status || 1);
  }
}

const { javaHome, major } = resolveJavaHome();
const androidHome = resolveAndroidSdk();
const env = { ...process.env };
const pathKey = Object.keys(env).find((k) => k.toUpperCase() === 'PATH') || 'PATH';
if (javaHome) {
  env.JAVA_HOME = javaHome;
  env[pathKey] = `${path.join(javaHome, 'bin')}${path.delimiter}${env[pathKey] || ''}`;
}
if (androidHome) {
  env.ANDROID_HOME = androidHome;
  env.ANDROID_SDK_ROOT = androidHome;
}

console.log(`[build-android] Task: ${task}`);
console.log(`[build-android] JAVA_HOME: ${env.JAVA_HOME || '(unset)'}${major ? ` (JDK ${major})` : ''}`);
console.log(`[build-android] ANDROID_HOME: ${env.ANDROID_HOME || '(unset)'}`);

if (!skipSync) {
  const syncRes = spawnSync(process.execPath, ['scripts/sync-www.mjs'], {
    cwd: mobileRoot,
    env,
    stdio: 'inherit',
  });
  if (syncRes.status !== 0) {
    process.exit(syncRes.status || 1);
  }
  runOrExit('npx', ['cap', 'sync', 'android'], mobileRoot, env);
}

const gradlew = process.platform === 'win32' ? 'gradlew.bat' : './gradlew';
runOrExit(gradlew, [task, '--no-daemon'], androidRoot, env);

const artifactCandidates = {
  assembleDebug: [path.join(androidRoot, 'app', 'build', 'outputs', 'apk', 'debug', 'app-debug.apk')],
  assembleRelease: [
    path.join(androidRoot, 'app', 'build', 'outputs', 'apk', 'release', 'app-release.apk'),
    path.join(androidRoot, 'app', 'build', 'outputs', 'apk', 'release', 'app-release-unsigned.apk'),
  ],
  bundleRelease: [path.join(androidRoot, 'app', 'build', 'outputs', 'bundle', 'release', 'app-release.aab')],
};

for (const candidate of artifactCandidates[task] || []) {
  if (fs.existsSync(candidate)) {
    const sizeMb = (fs.statSync(candidate).size / (1024 * 1024)).toFixed(2);
    console.log(`[build-android] Output: ${candidate} (${sizeMb} MB)`);
  }
}

