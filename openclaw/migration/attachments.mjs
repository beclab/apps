// Run offline in the imported profile, before the Gateway opens its store.
import { lstatSync, realpathSync, readdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { randomUUID } from 'node:crypto';
import { filename, readKey, regular } from './attachment-read.mjs';
import { resolve } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { zstdCompressSync, zstdDecompressSync } from 'node:zlib';

// Use the persistent attachment copy instead of a temporary staging name.
// Match the collision handling in prepare_workspace().
const id = readFileSync('.offline-id', 'utf8');
if (!/^[a-f0-9]{64}$/.test(id)) throw new Error('Invalid import ID');
const alternate = 'imported-attachments-' + id.slice(0, 20);
const folder = lstatSync('workspace/' + alternate, { throwIfNoEntry: false })?.isDirectory()
  ? alternate : 'imported-attachments';

// Only change the model projection. Keep visible messages and media:// URLs intact.
// Consume URLs intact, including query values like ?path=/home/...
const manual = /:\/\/[^\s<>"']+|(?<![A-Za-z0-9._~:/\\%+-])(?:file:)?\/home\/node\/\.openclaw\/media\/inbound\//g;
const root = 'workspace/' + folder;
const names = new Set();
if (lstatSync(root, { throwIfNoEntry: false })?.isDirectory() && realpathSync(root) === resolve(root)) {
  for (const name of readdirSync(root)) {
    if (!/[\\\x00-\x1f\x7f]/.test(name)) names.add(name);
  }
}

function remap(text) {
  if (!names.size) return text;
  return text.replace(manual, (prefix, offset) => {
    if (prefix.includes('://')) return prefix;
    const start = offset + prefix.length;
    // Longest direct filename first. Bound work per path by Linux NAME_MAX,
    // independent of the number of imported files.
    const tail = text.slice(start, start + 255).split(/[/\\\r\n]/, 1)[0];
    for (let n = tail.length; n > 0; n--) {
      const name = tail.slice(0, n);
      if (!names.has(name)) continue;
      const after = text.slice(start + n, start + n + 2);
      if (/^[A-Za-z0-9_~:/\\%+-]|^\.[A-Za-z0-9._/\\_-]/.test(after)) return prefix;
      if (!regular('media/inbound/' + name) || !regular(root + '/' + name)) return prefix;
      return folder + '/';
    }
    return prefix;
  });
}

const legacy = /^(\[media attached: )\/home\/node\/\.openclaw\/workspace\/(media\/inbound\/openclaw-staged-[\da-f-]{36}\/input-([\w.-]+))(?= \([^)\n]+\) \| media:\/\/inbound\/\3(?: |]))/gm;
function corrected(message) {
  const meta = message?.__openclaw;
  const hint = meta?.modelPromptProjection;
  if (message?.role !== 'user' || typeof message.content !== 'string') return;
  if (meta !== undefined && (!meta || typeof meta !== 'object' || Array.isArray(meta))) return;
  if (hint !== undefined && (hint?.version !== 1 || typeof hint.text !== 'string')) return;
  const text = hint?.text ?? message.content;
  if (text === message.content) {
    const mapped = remap(text);
    if (mapped !== text) return mapped;
    return;
  }
  if (!Array.isArray(meta.media)) return;
  const boundary = text.indexOf('\n' + message.content);
  if (boundary < 0) return;
  const header = text.slice(0, boundary);
  const fixed = header.replace(legacy, (full, label, relative, name) => {
    if (!meta.media.some(m => m?.url === 'media://inbound/' + name)) return full;
    if (name === '.' || name === '..') return full;
    const copy = folder + '/' + name;
    for (const path of [copy, relative]) {
      if (regular('workspace/' + path)) return label + 'workspace path for read: ' + path;
    }
    return full;
  });
  const mapped = fixed + '\n' + remap(message.content) + text.slice(boundary + 1 + message.content.length);
  if (mapped !== text) return mapped;
}

// Assistant tool arguments have no model prompt projection. Keep the event
// verbatim and index exact session/file pairs for the native read hook.
const keys = new Set();
function remember(session, message) {
  if (!session || !Array.isArray(message.content)) return;
  for (const block of message.content) {
    if (block?.type !== 'toolCall' || block.name !== 'read') continue;
    const name = filename(block.arguments);
    if (name && names.has(name) && regular('media/inbound/' + name) && regular(root + '/' + name)) {
      keys.add(readKey(session, name));
    }
  }
}

const maxEventBytes = 4 * 1024 * 1024;
const store = 'agents/main/agent/openclaw-agent.sqlite';
if (!regular(store)) throw new Error('Missing or unsafe imported store');
const db = new DatabaseSync(store);
try {
  db.exec('PRAGMA trusted_schema=OFF; BEGIN IMMEDIATE');
  const rows = db.prepare(
    "SELECT session_id, seq, event_json, event_zstd FROM transcript_events WHERE message_role IN ('user','assistant') " +
    "AND (instr(event_json, '/home/node/.openclaw/workspace/media/inbound/') OR " +
    "instr(event_json, '/home/node/.openclaw/media/inbound/') OR event_zstd IS NOT NULL)");
  const patch = db.prepare("SELECT json_set(?, '$.message.__openclaw.modelPromptProjection.version', 1, '$.message.__openclaw.modelPromptProjection.text', ?) AS body");
  const save = db.prepare('UPDATE transcript_events SET event_json=?, event_zstd=?, event_utf8_bytes=? WHERE session_id=? AND seq=?');
  let count = 0, oversized = 0;
  for (const row of rows.iterate()) {
    const raw = row.event_json ?? zstdDecompressSync(row.event_zstd, { maxOutputLength: maxEventBytes }).toString();
    const { message } = JSON.parse(raw);
    if (message?.role === 'assistant') {
      remember(row.session_id, message);
      continue;
    }
    const text = corrected(message);
    if (text === undefined) continue;
    const { body } = patch.get(raw, text);
    const bytes = Buffer.byteLength(body);
    if (bytes > maxEventBytes) {
      oversized++;
      continue;
    }
    save.run(row.event_zstd ? null : body, row.event_zstd ? zstdCompressSync(body) : null,
             bytes, row.session_id, row.seq);
    count++;
  }
  db.exec('COMMIT');
  if (keys.size) {
    const tmp = '.attachment-reads-' + randomUUID();
    writeFileSync(tmp, JSON.stringify({ id, folder, keys: [...keys] }), { flag: 'wx', mode: 0o600, flush: true });
    renameSync(tmp, '.attachment-reads-v1.json');
  }
  if (oversized) console.warn('Skipped oversized attachment hints:', oversized);
  console.log('Updated migrated attachment hints:', count);
} finally {
  db.close();
}
