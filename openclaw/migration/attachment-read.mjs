// Only translate a read already recorded in this imported main-agent session.
// OpenClaw still resolves and opens the relative path through the SSH sandbox.
import { createHash } from 'node:crypto';
import { lstatSync, readFileSync, realpathSync } from 'node:fs';
import { resolve } from 'node:path';

const prefix = '/home/node/.openclaw/media/inbound/';
export function filename(params) {
  const path = params?.path;
  if (typeof path !== 'string' || !path.startsWith(prefix) || 'file_path' in params || 'filePath' in params) return;
  const name = path.slice(prefix.length);
  if (!name || name === '.' || name === '..' || /[/\\\x00-\x1f\x7f]/.test(name) || Buffer.byteLength(name) > 255) return;
  return name;
}

export function readKey(session, name) {
  return createHash('sha256').update(JSON.stringify([session, name])).digest('hex');
}

export function regular(path) {
  try {
    const stat = lstatSync(path, { throwIfNoEntry: false });
    return stat?.isFile() && stat.nlink === 1 && realpathSync(path) === resolve(path);
  } catch (err) {
    if (['ENOENT', 'ENOTDIR', 'ENAMETOOLONG', 'ELOOP'].includes(err.code)) return false;
    // Offline indexing must fail so the next startup can retry.
    throw err;
  }
}

export default {
  id: 'olares-attachment-read',
  name: 'Olares imported attachment paths',
  register(api) {
    const root = process.env.OPENCLAW_STATE_DIR;
    if (!root) return;
    let folder, keys;
    api.on('before_tool_call', (event, ctx) => {
      if (event.toolName !== 'read' || ctx.agentId !== 'main' || !ctx.sessionId) return;
      const name = filename(event.params);
      if (!name) return;
      try {
        if (!keys) {
          const file = resolve(root, '.attachment-reads-v1.json');
          if (!regular(file)) return;
          const index = JSON.parse(readFileSync(file, 'utf8'));
          const id = readFileSync(resolve(root, '.offline-id'), 'utf8');
          if (!/^[a-f0-9]{64}$/.test(id) || index.id !== id ||
              !['imported-attachments', 'imported-attachments-' + id.slice(0, 20)].includes(index.folder)) return;
          folder = index.folder;
          keys = new Set(index.keys);
        }
        if (!keys.has(readKey(ctx.sessionId, name))) return;
        const path = folder + '/' + name;
        if (!regular(resolve(root, 'workspace', path))) return;
        return { params: { ...event.params, path } };
      } catch {
        // At runtime leave the original parameters to the sandbox.
        return;
      }
    }, { matcher: ['read'] });
  },
};
