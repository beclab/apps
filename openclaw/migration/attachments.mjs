// Run offline in the imported profile, before the Gateway opens its store.
import { lstatSync, realpathSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { zstdCompressSync, zstdDecompressSync } from 'node:zlib';

function regular(path) {
  const stat = lstatSync(path, { throwIfNoEntry: false });
  return stat?.isFile() && stat.nlink === 1 && realpathSync(path) === resolve(path);
}

// Use the persistent attachment copy instead of a temporary staging name.
// Match the collision handling in prepare_workspace().
const id = readFileSync('.offline-id', 'utf8');
if (!/^[a-f0-9]{64}$/.test(id)) throw new Error('Invalid import ID');
const alternate = 'imported-attachments-' + id.slice(0, 20);
const folder = lstatSync('workspace/' + alternate, { throwIfNoEntry: false })?.isDirectory()
  ? alternate : 'imported-attachments';

// Change only generated attachment lines before the user's message. Keep
// user content, inline file text and the UI's media:// references intact.
const legacy = /^(\[media attached: )\/home\/node\/\.openclaw\/workspace\/(media\/inbound\/openclaw-staged-[\da-f-]{36}\/input-([\w.-]+))(?= \([^)\n]+\) \| media:\/\/inbound\/\3(?: |]))/gm;
function corrected(message) {
  const meta = message?.__openclaw;
  const hint = meta?.modelPromptProjection;
  if (message?.role !== 'user' || hint?.version !== 1 || typeof hint.text !== 'string'
      || !Array.isArray(meta.media) || typeof message.content !== 'string') return;
  const boundary = hint.text.indexOf('\n' + message.content);
  if (boundary < 0) return;
  const header = hint.text.slice(0, boundary);
  const fixed = header.replace(legacy, (full, label, relative, name) => {
    if (!meta.media.some(m => m?.url === 'media://inbound/' + name)) return full;
    if (name === '.' || name === '..') return full;
    const copy = folder + '/' + name;
    for (const path of [copy, relative]) {
      if (regular('workspace/' + path)) return label + 'workspace path for read: ' + path;
    }
    return full;
  });
  if (fixed !== header) return fixed + hint.text.slice(boundary);
}

const store = 'agents/main/agent/openclaw-agent.sqlite';
if (!regular(store)) throw new Error('Missing or unsafe imported store');
const db = new DatabaseSync(store);
try {
  db.exec('PRAGMA trusted_schema=OFF; BEGIN IMMEDIATE');
  const rows = db.prepare(
    "SELECT session_id, seq, event_json, event_zstd FROM transcript_events WHERE message_role='user' " +
    "AND (instr(event_json, '/home/node/.openclaw/workspace/media/inbound/') OR event_zstd IS NOT NULL)");
  const patch = db.prepare("SELECT json_replace(?, '$.message.__openclaw.modelPromptProjection.text', ?) AS body");
  const save = db.prepare('UPDATE transcript_events SET event_json=?, event_zstd=?, event_utf8_bytes=? WHERE session_id=? AND seq=?');
  let count = 0;
  for (const row of rows.iterate()) {
    const raw = row.event_json ?? zstdDecompressSync(row.event_zstd, { maxOutputLength: 4194304 }).toString();
    const text = corrected(JSON.parse(raw).message);
    if (text === undefined) continue;
    const { body } = patch.get(raw, text);
    save.run(row.event_zstd ? null : body, row.event_zstd ? zstdCompressSync(body) : null,
             Buffer.byteLength(body), row.session_id, row.seq);
    count++;
  }
  db.exec('COMMIT');
  console.log('Updated migrated attachment hints:', count);
} finally {
  db.close();
}
