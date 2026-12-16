'use strict';
const el = id => document.getElementById(id);
const toggle = el('toggle');
const copies = document.querySelectorAll('[data-copy]');
const statusText = message => { el('status').textContent = message; };
let timer;
let revision = 0;
let copyRevision = 0;

// Some embedded browsers isolate the clipboard of a cross-origin frame.
if (window.self !== window.top) el('popout').hidden = false;

function hide() {
  revision++;
  copyRevision++;
  clearTimeout(timer);
  el('key').value = el('headers').value = '';
  toggle.textContent = 'Show key and JSON';
  toggle.setAttribute('aria-pressed', 'false');
}
hide();
document.addEventListener('visibilitychange', () => { if (document.hidden) hide(); });
window.addEventListener('pagehide', hide);

async function readKey() {
  const res = await fetch('/key.json', { cache: 'no-store', headers: { 'X-Key-Request': 'reveal' } });
  if (!res.ok) throw Error();
  const { key } = await res.json();
  if (!key || typeof key !== 'string') throw Error();
  return { key, headers: JSON.stringify({ 'X-WorldMonitor-Key': key }) };
}

toggle.onclick = async () => {
  statusText('');
  if (el('key').value) return hide();
  const current = ++revision;
  try {
    const values = await readKey();
    if (revision !== current || document.hidden) return;
    el('key').value = values.key;
    el('headers').value = values.headers;
    toggle.textContent = 'Hide key and JSON';
    toggle.setAttribute('aria-pressed', 'true');
    timer = setTimeout(hide, 30000);
  } catch { statusText('Sign in again and reload.'); }
};

for (const button of copies) {
  button.onclick = async () => {
    statusText('');
    // Secret reads can finish after a later click or after the page is hidden.
    const current = ++copyRevision;
    const field = button.dataset.copy;
    try {
      const value = field === 'url' ? el('url').value : (await readKey())[field];
      if (current !== copyRevision || document.hidden) return;
      await navigator.clipboard.writeText(value);
      if (current !== copyRevision) return;
      statusText('Copied · ' + { url: 'MCP URL', key: 'API key', headers: 'JSON' }[field]);
    } catch {
      if (current !== copyRevision) return;
      statusText('Select and copy manually.');
    }
  };
}

async function setup() {
  const response = await fetch('/endpoint.json', { cache: 'no-store' });
  if (!response.ok) throw Error();
  const { mcp, custom } = await response.json();
  if (!mcp) throw Error();
  el('url').value = mcp;
  el('source').textContent = custom
    ? 'Showing the first configured operator key.'
    : 'Auto-generated for MCP.';
  for (const b of copies) b.disabled = false;
  toggle.disabled = false;
}
setup().catch(() => statusText('Unable to load the endpoint. Sign in and reload.'));
