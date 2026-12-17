'use strict';
/*
 * Buddy Companion (Phase 14.4) — read-only local bridge for Buddy (JARVIS).
 *
 * Sirf padhta hai: active file path, selection text, open editors, diagnostics,
 * workspace folders, terminal shell-integration output (agar stable API ho),
 * installed/active agent extensions (approval source hint).
 *
 * Kabhi nahi karta: file edit, terminal command, chat send, POST route.
 * Server sirf 127.0.0.1 par random port, har request par random token (X-Buddy-Token).
 * Port/token settings.json mein NAHI — user profile ke ~/.buddy/ folder mein
 * (env BUDDY_COMPANION_DIR se badla ja sakta hai).
 */
const vscode = require('vscode');
const http = require('http');
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');

const VERSION = '0.1.0';
const DIR = process.env.BUDDY_COMPANION_DIR || path.join(os.homedir(), '.buddy');
const PORT_FILE = path.join(DIR, 'vscode_companion.port');
const TOKEN_FILE = path.join(DIR, 'vscode_companion.token');
const MAX_TEXT = 4000;
const MAX_ITEMS = 200;
const MAX_EDITORS = 50;
const MAX_TERMINAL = 5;
const SEVERITY = ['error', 'warning', 'info', 'hint'];
const AGENT_EXT = {
  'github.copilot-chat': 'copilot',
  'github.copilot': 'copilot',
  'saoudrizwan.claude-dev': 'cline',
  'anthropic.claude-code': 'claude-code',
};

let server = null;
let token = '';
let port = 0;
let output = null;
let terminalSupported = false;
let terminalItems = [];
let terminalSubs = [];

// ---------------------------------------------------------------- files
function writeEndpointFiles() {
  fs.mkdirSync(DIR, { recursive: true });
  fs.writeFileSync(TOKEN_FILE, token, { encoding: 'utf8', mode: 0o600 });
  fs.writeFileSync(PORT_FILE, String(port), { encoding: 'utf8', mode: 0o600 });
}

function removeEndpointFiles() {
  for (const f of [PORT_FILE, TOKEN_FILE]) {
    try { fs.unlinkSync(f); } catch (e) { /* already gone */ }
  }
}

// ---------------------------------------------------------------- readers
function safePath(uri) {
  if (!uri || uri.scheme !== 'file') return '';
  return uri.fsPath || '';
}

function activeFile() {
  let ed = null;
  try { ed = vscode.window.activeTextEditor; } catch (e) { return null; }
  if (!ed || !ed.document) return null;
  const doc = ed.document;
  const p = safePath(doc.uri);
  if (!p) return null;
  const sel = ed.selection || {};
  const start = sel.start || { line: 0, character: 0 };
  const end = sel.end || start;
  const active = sel.active || start;
  let text = '';
  try { text = doc.getText(sel) || ''; } catch (e) { text = ''; }
  if (text.length > MAX_TEXT) text = text.slice(0, MAX_TEXT);
  return {
    path: p,
    language: doc.languageId || '',
    dirty: !!doc.isDirty,
    line: (active.line || 0) + 1,
    col: (active.character || 0) + 1,
    selection: {
      text,
      empty: sel.isEmpty !== undefined ? !!sel.isEmpty : text.length === 0,
      start: { line: (start.line || 0) + 1, col: (start.character || 0) + 1 },
      end: { line: (end.line || 0) + 1, col: (end.character || 0) + 1 },
    },
  };
}

function openEditors() {
  const out = [];
  try {
    const groups = (vscode.window.tabGroups && vscode.window.tabGroups.all) || [];
    for (const g of groups) {
      for (const tab of (g.tabs || [])) {
        const input = tab && tab.input;
        if (!input || !input.uri || input.uri.scheme !== 'file') continue;
        out.push({
          path: input.uri.fsPath || '',
          active: !!tab.isActive,
          dirty: !!tab.isDirty,
          pinned: !!tab.isPinned,
          group: g.viewColumn || 1,
        });
        if (out.length >= MAX_EDITORS) return out;
      }
    }
  } catch (e) { /* API badal jaye to khali list */ }
  return out;
}

function diagnostics() {
  const out = [];
  try {
    for (const [uri, list] of vscode.languages.getDiagnostics()) {
      const p = safePath(uri);
      if (!p) continue;
      for (const d of (list || [])) {
        const r = d.range || {};
        const s = r.start || {};
        const e = r.end || {};
        let code = '';
        try {
          if (d.code !== undefined && d.code !== null) {
            code = String(typeof d.code === 'object' ? (d.code.value !== undefined ? d.code.value : '') : d.code);
          }
        } catch (err) { code = ''; }
        out.push({
          path: p,
          severity: SEVERITY[d.severity] || 'info',
          line: (s.line || 0) + 1,
          col: (s.character || 0) + 1,
          end_line: (e.line || 0) + 1,
          end_col: (e.character || 0) + 1,
          message: String(d.message || '').slice(0, 500),
          source: d.source ? String(d.source) : '',
          code: code,
        });
        if (out.length >= MAX_ITEMS) return out;
      }
    }
  } catch (e) { /* ignore */ }
  return out;
}

function workspaceFolders() {
  const out = [];
  try {
    for (const f of (vscode.workspace.workspaceFolders || [])) {
      out.push({ name: f.name || '', path: safePath(f.uri) });
    }
  } catch (e) { /* ignore */ }
  return out;
}

function agents() {
  const found = [];
  try {
    for (const ext of (vscode.extensions && vscode.extensions.all) || []) {
      const id = String(ext.id || '').toLowerCase();
      const src = AGENT_EXT[id];
      if (!src) continue;
      const pkg = ext.packageJSON || {};
      found.push({
        id: ext.id,
        name: pkg.displayName || ext.id,
        active: !!ext.isActive,
        source: src,
      });
    }
  } catch (e) { /* ignore */ }
  const active = Array.from(new Set(found.filter((a) => a.active).map((a) => a.source)));
  return { agents: found, source: active.length === 1 ? active[0] : '' };
}

// ---------------------------------------------------------------- terminal (stable API only)
function setupTerminal() {
  terminalSupported = false;
  try {
    const onEnd = vscode.window.onDidEndTerminalShellExecution;
    if (typeof onEnd !== 'function') return;
    terminalSubs.push(onEnd((ev) => {
      try {
        const ex = ev && ev.execution;
        if (!ex || typeof ex.read !== 'function') return;
        let cmd = '';
        try { cmd = (ex.commandLine && ex.commandLine.value) || ''; } catch (e) { cmd = ''; }
        let exitCode = null;
        try { exitCode = typeof ev.exitCode === 'number' ? ev.exitCode : null; } catch (e) { exitCode = null; }
        const chunks = [];
        let total = 0;
        let it = null;
        try { it = ex.read(); } catch (e) { return; }
        if (!it || typeof it.next !== 'function') return;
        const finish = () => {
          const text = chunks.join('').slice(-MAX_TEXT);
          terminalItems.push({
            command: String(cmd).slice(0, 300),
            exit_code: exitCode,
            output_tail: text,
          });
          while (terminalItems.length > MAX_TERMINAL) terminalItems.shift();
        };
        const pump = () => Promise.resolve(it.next()).then((step) => {
          if (!step || step.done) { finish(); return null; }
          const v = typeof step.value === 'string' ? step.value : '';
          if (total < MAX_TEXT * 2) { chunks.push(v); total += v.length; }
          return pump();
        }).catch(() => { finish(); });
        pump();
      } catch (e) { /* ignore */ }
    }));
    terminalSupported = true;
  } catch (e) { terminalSupported = false; }
}

// ---------------------------------------------------------------- http (GET only)
function sendJson(res, code, obj) {
  const body = JSON.stringify(obj);
  res.writeHead(code, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
    'Content-Length': Buffer.byteLength(body),
  });
  res.end(body);
}

function authOk(req) {
  const got = String(req.headers['x-buddy-token'] || '');
  const a = Buffer.from(got);
  const b = Buffer.from(token);
  if (!b.length || a.length !== b.length) return false;
  return crypto.timingSafeEqual(a, b);
}

function route(p) {
  switch (p) {
    case '/health':
      return {
        ok: true, name: 'buddy-companion', version: VERSION,
        vscode: vscode.version || '', pid: process.pid,
        terminal_supported: terminalSupported,
      };
    case '/active_file':
      return { ok: true, active_file: activeFile() };
    case '/editors':
      return { ok: true, editors: openEditors() };
    case '/diagnostics':
      return { ok: true, diagnostics: diagnostics() };
    case '/workspace':
      return { ok: true, folders: workspaceFolders() };
    case '/terminal':
      return { ok: true, supported: terminalSupported, items: terminalItems.slice() };
    case '/agents': {
      const a = agents();
      return { ok: true, agents: a.agents, source: a.source };
    }
    case '/state': {
      const d = diagnostics();
      const counts = { error: 0, warning: 0, info: 0, hint: 0 };
      for (const x of d) counts[x.severity] = (counts[x.severity] || 0) + 1;
      const a = agents();
      return {
        ok: true, version: VERSION, vscode: vscode.version || '',
        active_file: activeFile(), editors: openEditors(), folders: workspaceFolders(),
        diagnostics_counts: counts, diagnostics_total: d.length,
        terminal_supported: terminalSupported, agents: a.agents, source: a.source,
      };
    }
    default:
      return null;
  }
}

function handle(req, res) {
  try {
    const host = String(req.headers.host || '');
    if (host !== '127.0.0.1:' + port) return sendJson(res, 403, { ok: false, error: 'host' });
    if (req.method !== 'GET') return sendJson(res, 405, { ok: false, error: 'read-only: sirf GET' });
    if (!authOk(req)) return sendJson(res, 401, { ok: false, error: 'token' });
    const p = String(req.url || '/').split('?')[0];
    const body = route(p);
    if (!body) return sendJson(res, 404, { ok: false, error: 'not found' });
    return sendJson(res, 200, body);
  } catch (e) {
    return sendJson(res, 500, { ok: false, error: String((e && e.message) || e) });
  }
}

function startServer() {
  return new Promise((resolve, reject) => {
    try { removeEndpointFiles(); } catch (e) { /* ignore */ }
    token = crypto.randomBytes(24).toString('hex');
    server = http.createServer(handle);
    server.on('error', (e) => reject(e));
    server.listen(0, '127.0.0.1', () => {
      try {
        port = server.address().port;
        writeEndpointFiles();
        resolve(port);
      } catch (e) { reject(e); }
    });
  });
}

function stopServer() {
  for (const s of terminalSubs) {
    try { s.dispose(); } catch (e) { /* ignore */ }
  }
  terminalSubs = [];
  try { removeEndpointFiles(); } catch (e) { /* ignore */ }
  if (server) {
    try { server.close(); } catch (e) { /* ignore */ }
    server = null;
  }
  port = 0;
}

// ---------------------------------------------------------------- lifecycle
async function activate(context) {
  setupTerminal();
  try {
    await startServer();
    output = vscode.window.createOutputChannel('Buddy Companion');
    output.appendLine(`Buddy Companion ${VERSION}: http://127.0.0.1:${port} (read-only) — endpoint files: ${DIR}`);
  } catch (e) {
    vscode.window.showWarningMessage(`Buddy Companion start nahi hua: ${(e && e.message) || e}`);
  }
  context.subscriptions.push(
    vscode.commands.registerCommand('buddyCompanion.status', () => {
      const ok = !!(server && port > 0);
      const msg = ok ? `Buddy Companion chal raha hai: 127.0.0.1:${port} (read-only)` : 'Buddy Companion band hai';
      if (output) output.appendLine(msg);
      vscode.window.showInformationMessage(msg);
    }),
    vscode.commands.registerCommand('buddyCompanion.restart', async () => {
      stopServer();
      try {
        await startServer();
        vscode.window.showInformationMessage(`Buddy Companion restarted: 127.0.0.1:${port}`);
      } catch (e) {
        vscode.window.showWarningMessage(`Buddy Companion restart fail: ${(e && e.message) || e}`);
      }
    }),
    { dispose: () => stopServer() }
  );
}

function deactivate() {
  stopServer();
}

module.exports = { activate, deactivate };
