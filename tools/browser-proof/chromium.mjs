import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, dirname, join, resolve } from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
function which(command) {
  const result = spawnSync('sh', ['-lc', `command -v ${JSON.stringify(command)}`], { encoding: 'utf8' });
  return result.status === 0 ? result.stdout.trim() : null;
}

function findBrowser() {
  const candidates = [
    process.env.ORDAX_CHROME_BIN,
    ...(process.platform === 'win32' ? [join(process.env['PROGRAMFILES'] ?? '', 'Google/Chrome/Application/chrome.exe'), join(process.env['PROGRAMFILES(X86)'] ?? '', 'Google/Chrome/Application/chrome.exe'), join(process.env['LOCALAPPDATA'] ?? '', 'Google/Chrome/Application/chrome.exe'), join(process.env['PROGRAMFILES(X86)'] ?? '', 'Microsoft/Edge/Application/msedge.exe'), join(process.env['PROGRAMFILES'] ?? '', 'Microsoft/Edge/Application/msedge.exe')] : []),
    which('google-chrome'),
    which('google-chrome-stable'),
    which('chromium'),
    which('chromium-browser'),
  ].filter(Boolean);
  for (const candidate of candidates) {
    if (existsSync(candidate)) return candidate;
  }
  throw new Error('Chrome/Chromium not found; set ORDAX_CHROME_BIN to an executable browser');
}

const STARTUP_TIMEOUT_MS = 60_000;
const CDP_PROBE_TIMEOUT_MS = 3_000;
// Default per-command CDP budget. A proof whose single Runtime.evaluate
// legitimately runs a long scenario (first-run: 900+ checks in one
// awaitPromise evaluate) passes an explicit larger timeoutMs instead of
// raising this default for every command.
export const CDP_COMMAND_TIMEOUT_MS = 30_000;
const STDERR_LIMIT = 8_000;

const sleep = (ms) => new Promise((resolvePromise) => setTimeout(resolvePromise, ms));

function appendDiagnostic(current, chunk) {
  const combined = current + chunk;
  return combined.length <= STDERR_LIMIT ? combined : combined.slice(-STDERR_LIMIT);
}

function exitSummary(exitState) {
  if (!exitState) return 'still running';
  const fields = [];
  if (exitState.code !== null) fields.push(`code=${exitState.code}`);
  if (exitState.signal !== null) fields.push(`signal=${exitState.signal}`);
  return fields.length > 0 ? fields.join(', ') : 'exited';
}

export function parseDevToolsActivePort(value) {
  const raw = value.split(/\r?\n/, 1)[0]?.trim() ?? '';
  if (!/^[0-9]{1,5}$/.test(raw)) throw new Error('Chrome DevToolsActivePort is malformed');
  const port = Number(raw);
  if (port < 1 || port > 65535) throw new Error('Chrome DevToolsActivePort is outside TCP range');
  return port;
}

async function waitForDevTools(profile, getExitState, getSpawnError, getStderr, timeoutMs = STARTUP_TIMEOUT_MS) {
  // Windows Chrome may exit the launcher with code 0 while its profile-bound
  // browser remains alive. The browser-owned DevToolsActivePort is authoritative.
  const portFile = join(profile, 'DevToolsActivePort');
  const deadline = Date.now() + timeoutMs;
  let lastError = null;
  while (Date.now() < deadline) {
    const spawnError = getSpawnError();
    if (spawnError) throw new Error('failed to spawn Chromium: ' + spawnError.message);
    const launchExit = getExitState();
    if (launchExit && launchExit.code !== 0 && launchExit.code !== null) {
      throw new Error('Chrome launcher failed before CDP (' + exitSummary(launchExit) + '); stderr=' + JSON.stringify(getStderr()));
    }
    const remaining = deadline - Date.now();
    if (remaining <= 0) break;
    try {
      const port = parseDevToolsActivePort(await readFile(portFile, 'utf8'));
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), Math.min(remaining, CDP_PROBE_TIMEOUT_MS));
      try {
        const response = await fetch('http://127.0.0.1:' + port + '/json/version', {signal: controller.signal});
        if (response.ok) return port;
        lastError = new Error('CDP HTTP ' + response.status);
      } finally {
        clearTimeout(timer);
      }
    } catch (error) {
      lastError = error;
    }
    const pause = Math.min(100, deadline - Date.now());
    if (pause > 0) await sleep(pause);
  }
  throw new Error('timed out waiting for Chrome-owned DevToolsActivePort/CDP; launcher='
    + exitSummary(getExitState()) + '; last=' + (lastError?.message ?? 'none')
    + '; stderr=' + JSON.stringify(getStderr()));
}

export class CdpClient {
  constructor(url) {
    this.socket = new WebSocket(url);
    this.nextId = 1;
    this.pending = new Map();
    this.events = [];
  }

  async open() {
    await new Promise((resolvePromise, reject) => {
      const timer = setTimeout(() => reject(new Error('timed out opening DevTools WebSocket')), 10_000);
      this.socket.addEventListener('open', () => {
        clearTimeout(timer);
        resolvePromise();
      }, { once: true });
      this.socket.addEventListener('error', (event) => {
        clearTimeout(timer);
        reject(new Error(`DevTools WebSocket error: ${event?.message ?? 'unknown error'}`));
      }, { once: true });
    });
    this.socket.addEventListener('message', (event) => {
      const message = JSON.parse(event.data);
      if (message.id) {
        const pending = this.pending.get(message.id);
        if (!pending) return;
        this.pending.delete(message.id);
        clearTimeout(pending.timer);
        if (message.error) pending.reject(new Error(`${pending.method}: ${message.error.message}`));
        else pending.resolve(message.result ?? {});
        return;
      }
      this.events.push(message);
    });
    this.socket.addEventListener('close', () => this.rejectPending(new Error('DevTools connection closed before proof completion')));
    this.socket.addEventListener('error', () => this.rejectPending(new Error('DevTools connection failed')));
  }

  rejectPending(error) {
    for (const pending of this.pending.values()) {
      clearTimeout(pending.timer);
      pending.reject(error);
    }
    this.pending.clear();
  }

  send(method, params = {}, options = {}) {
    const timeoutMs = options.timeoutMs ?? CDP_COMMAND_TIMEOUT_MS;
    if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) {
      throw new TypeError(
        `DevTools command timeout must be a positive number of ms: ${method}`,
      );
    }
    const id = this.nextId;
    this.nextId += 1;
    return new Promise((resolvePromise, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error(
          `DevTools command timed out after ${timeoutMs}ms: ${method}`,
        ));
      }, timeoutMs);
      this.pending.set(id, { resolve: resolvePromise, reject, method, timer });
      try { this.socket.send(JSON.stringify({ id, method, params })); }
      catch (error) { clearTimeout(timer); this.pending.delete(id); reject(error); }
    });
  }

  close() {
    this.rejectPending(new Error('DevTools proof client disposed'));
    this.socket.close();
  }
}

export { sleep };

/**
 * On Windows a Chrome launcher can exit while other browser processes remain.
 * Identify only the unique temporary profile created by this harness.
 *
 * After the kill loop, a process that was already asked to exit can still
 * be visible to Get-Process for a moment on a loaded machine. Before
 * declaring it stuck, poll for up to five seconds; only a process that is
 * still there after that grace window fails the cleanup.
 */
async function stopOwnedWindowsProfile(profile) {
  const p = resolve(profile);
  if (dirname(p) !== resolve(tmpdir()) || !basename(p).startsWith('ordax-browser-smoke-')) {
    throw new Error('Refusing Chromium cleanup outside a disposable proof profile');
  }
  const safe = p.replaceAll("'", "''");
  const script = [
    "$ErrorActionPreference='Stop'",
    "$ProgressPreference='SilentlyContinue'",
    "$profile='"+safe+"'",
    "$pattern='(?i)(?:^|\\s)\"?--user-data-dir=\"?'+[regex]::Escape($profile)+'\"?(?=\\s|$)'",
    "$owned={ @(Get-CimInstance Win32_Process -Filter \"Name='chrome.exe' OR Name='msedge.exe'\" | Where-Object { $_.CommandLine -match $pattern }) }",
    "for($attempt=0;$attempt -lt 8;$attempt++){ $items=@(& $owned); if($items.Count -eq 0){exit 0}; foreach($item in $items){ $live=Get-Process -Id $item.ProcessId -ErrorAction SilentlyContinue; if(!$live){continue}; try{ $live.Kill(); [void]$live.WaitForExit(1000) } catch { if(!$live.HasExited){throw} } }; Start-Sleep -Milliseconds 400 }",
    "$graceDeadline=(Get-Date).AddSeconds(5); $remaining=@(); do{ $remaining=@(& $owned | Where-Object { Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue }); if($remaining.Count -eq 0){exit 0}; Start-Sleep -Milliseconds 250 }while((Get-Date) -lt $graceDeadline); if($remaining.Count -gt 0){throw ('Test-owned Chrome processes still running: '+($remaining.ProcessId -join ','))}",
  ].join('; ');
  const encoded = Buffer.from(script, 'utf16le').toString('base64');
  await new Promise((resolvePromise, reject) => {
    const process = spawn('powershell.exe', ['-NoProfile', '-NonInteractive', '-EncodedCommand', encoded], {
      windowsHide: true, stdio: ['ignore','ignore','pipe'],
    });
    let stderr = '';
    let timedOut = false;
    const timer = setTimeout(() => { timedOut = true; process.kill(); }, 25_000);
    process.stderr.setEncoding('utf8');
    process.stderr.on('data', chunk => { stderr = appendDiagnostic(stderr, chunk); });
    process.once('error', error => {
      clearTimeout(timer);
      reject(new Error('Unable to inspect test-owned Chromium: ' + error.message));
    });
    process.once('close', code => {
      clearTimeout(timer);
      if (timedOut || code !== 0) {
        reject(new Error('Profile-scoped Chromium cleanup failed: ' + (timedOut ? 'timeout' : code) + ' ' + stderr.slice(-1000)));
      } else resolvePromise();
    });
  });
}

/**
 * Stop only the process tree created by this browser proof.
 *
 * On Windows, child.kill() stops the Chrome parent without necessarily
 * releasing descendants that hold its disposable profile lockfile.
 * taskkill /T targets the owned PID and its children, never all Chrome
 * instances or another user profile. The caller waits before deleting data.
 */
export async function stopOwnedBrowser(child, getExitState, platform = process.platform, profile = null) {
  if (platform === 'win32' && profile !== null) {
    await stopOwnedWindowsProfile(profile);
    // Chromium may close its own profile-scoped processes before Node emits
    // the launcher child's `exit` event. Give that event a moment to arrive
    // before taskkill targets the already-closed PID and reports a false error.
    const exitDeadline = Date.now() + 750;
    while (!getExitState() && Date.now() < exitDeadline) await sleep(30);
  }
  const launcherExited = () => Boolean(getExitState()) ||
    child.exitCode != null || child.signalCode != null;
  if (launcherExited() || !Number.isSafeInteger(child.pid) || child.pid <= 0) return;
  if (platform === 'win32') {
    await new Promise((resolvePromise, reject) => {
      const killer = spawn('taskkill.exe', ['/PID', String(child.pid), '/T', '/F'], {
        windowsHide: true,
        stdio: 'ignore',
      });
      let finished = false;
      const settle = (error) => {
        if (finished) return;
        finished = true;
        clearTimeout(watchdog);
        if (error) reject(error);
        else resolvePromise();
      };
      const watchdog = setTimeout(() => {
        killer.kill();
        settle(new Error('Timed out terminating test-owned Chromium process tree'));
      }, 10_000);
      killer.once('error', settle);
      killer.once('close', async (code) => {
        clearTimeout(watchdog);
        // taskkill can race an already exiting Chrome. A nonzero exit is
        // not evidence of a live process; wait for Node's actual exit event.
        const deadline = Date.now() + 2000;
        while (code !== 0 && !launcherExited() && Date.now() < deadline) await sleep(30);
        if (code !== 0 && !launcherExited()) {
          if (profile !== null) {
            try {
              await stopOwnedWindowsProfile(profile);
              // ChildProcess.kill uses its own process handle, not a newly
              // looked-up PID. Never terminate unrelated Chrome instances.
              if (!launcherExited()) child.kill('SIGKILL');
              settle();
            } catch (error) { settle(error); }
          } else settle(new Error('Could not terminate test-owned Chromium process tree'));
        } else settle();
      });
    });
  } else {
    child.kill('SIGTERM');
  }
  let deadline = Date.now() + 3000;
  while (!getExitState() && Date.now() < deadline) await sleep(30);
  if (!getExitState()) {
    child.kill('SIGKILL');
    deadline = Date.now() + 2000;
    while (!getExitState() && Date.now() < deadline) await sleep(30);
  }
  if (!getExitState()) throw new Error('Test-owned Chromium did not exit; refusing to remove its profile');
}

export async function runBrowser(proof) {
  if (typeof WebSocket !== 'function') throw new Error('Node >=22.18 is required by browser proof');
  const browser = findBrowser();
  const profile = await mkdtemp(join(tmpdir(), 'ordax-browser-smoke-'));
  const args = [
    '--headless=new',
    // Full Chrome reports the CDP-driven, never-foregrounded page as
    // hidden (chrome-headless-shell reports it visible), and hidden pages
    // get background timer throttling: a 1s clamp on nested timers, then
    // minute-aligned intensive throttling. Timer-paced in-page proof
    // scenarios (the first-run slices advance on setTimeout) starve under
    // that cadence and die as slice stalls. The driven page is the proof's
    // foreground; keep its timers at foreground cadence.
    '--disable-background-timer-throttling',
    '--disable-gpu',
    '--disable-background-networking',
    '--disable-component-update',
    '--disable-default-apps',
    '--disable-sync',
    '--metrics-recording-only',
    '--no-first-run',
    '--no-default-browser-check',
    '--remote-debugging-address=127.0.0.1',
    '--remote-debugging-port=0',
    `--user-data-dir=${profile}`,
    'about:blank',
  ];
  if (typeof process.getuid === 'function' && process.getuid() === 0) args.unshift('--no-sandbox');

  const child = spawn(browser, args, { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
  let stderr = '';
  let exitState = null;
  let spawnError = null;
  let passed = false;
  let proofError = null;
  child.stderr.setEncoding('utf8');
  child.stderr.on('data', (chunk) => { stderr = appendDiagnostic(stderr, chunk); });
  child.once('exit', (code, signal) => { exitState = { code, signal }; });
  child.once('error', (error) => { spawnError = error; });
  let client = null;
  try {
    const startupStartedAt = Date.now();
    const cdpPort = await waitForDevTools(
      profile,
      () => exitState,
      () => spawnError,
      () => stderr,
    );
    const startupMs = Date.now() - startupStartedAt;
    console.log(`SURFACE_BROWSER_STARTUP_MS=${startupMs}`);
    const pagesResponse = await fetch(`http://127.0.0.1:${cdpPort}/json/list`);
    if (!pagesResponse.ok) {
      throw new Error(`Chromium CDP target list failed with HTTP ${pagesResponse.status}`);
    }
    const pages = await pagesResponse.json();
    const page = pages.find((item) => item.type === 'page');
    if (!page) throw new Error('Chromium did not expose a page target');
    client = new CdpClient(page.webSocketDebuggerUrl);
    await client.open();
    await client.send('Runtime.enable');
    await client.send('Page.enable');
    await client.send('Log.enable');
    const result = await proof(client);
    if (client.events.some(event => event.method === 'Runtime.exceptionThrown'))
      throw new Error('Browser emitted a JavaScript exception');
    passed = true;
    return result;
  } catch (error) {
    proofError = error;
    throw error;
  } finally {
    // Graceful CDP shutdown first; then verify the exact disposable profile
    // owns no surviving process before deleting its on-disk state.
    if (client) {
      await Promise.race([
        client.send('Browser.close').catch(() => {}),
        sleep(1800),
      ]);
    }
    client?.close();
    try {
      await stopOwnedBrowser(child, () => exitState, process.platform, profile);
      await rm(profile, { recursive: true, force: true, maxRetries: 25, retryDelay: 250 });
    } catch (cleanupError) {
      if (proofError) {
        throw new AggregateError([proofError, cleanupError],
          'Browser proof and its disposable-profile cleanup both failed');
      }
      throw cleanupError;
    } finally {
      if (!passed && stderr) {
        process.stderr.write(`CHROMIUM_STDERR_BEGIN\n${stderr}\nCHROMIUM_STDERR_END\n`);
      }
    }
  }
}
