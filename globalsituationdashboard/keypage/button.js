(() => {
  const origin = document.currentScript.dataset.keys;
  const button = document.createElement('button');
  button.type = 'button';
  button.id = 'olares-api-key';
  button.setAttribute('aria-haspopup', 'dialog');
  button.innerHTML = '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M9 3v5m6-5v5M5 8h14M6 8v4a6 6 0 0 0 12 0V8m-6 10v3"/></svg><span></span>';
  button.lang = 'en';
  button.title = button.lastChild.textContent = 'MCP Setup';
  button.setAttribute('aria-label', button.title);
  const css = document.createElement('style');
  css.textContent = `
    #olares-api-key { display:inline-flex; align-items:center; justify-content:center; gap:5px; flex:none;
      height:28px; padding:0 8px; color:var(--text,#ddd); background:transparent; border:1px solid var(--border,#555);
      border-radius:5px; font:600 12px system-ui; cursor:pointer; white-space:nowrap }
    #olares-api-key:hover { color:#35bda2; border-color:currentColor }
    @media(max-width:1280px) { #olares-api-key span { display:none } #olares-api-key { padding:0 5px } }
    #olares-key-dialog { position:fixed; inset:0; margin:auto; padding:0; width:min(700px,94vw); height:min(680px,92dvh);
      border:1px solid #354756; border-radius:16px; background:#0b111b; overflow:hidden; color:white }
    #olares-key-dialog::backdrop { background:#020711ad }
    #olares-key-dialog iframe { width:100%; height:100%; border:0 }
    #olares-key-dialog button { position:absolute; right:10px; top:10px; color:white; background:#213644;
      border:0; border-radius:50%; width:32px; height:32px; font:22px/1 system-ui; cursor:pointer }
  `;
  document.head.append(css);
  button.onclick = () => {
    const label = 'Connect Lares or other MCP clients';
    const dialog = document.createElement('dialog');
    dialog.lang = 'en';
    dialog.id = 'olares-key-dialog';
    dialog.setAttribute('aria-label', label);
    const close = document.createElement('button');
    close.textContent = '×';
    close.setAttribute('aria-label', 'Close');
    close.onclick = () => dialog.close();
    const frame = document.createElement('iframe');
    frame.title = label;
    frame.allow = 'clipboard-write';
    frame.src = origin;
    dialog.append(close, frame);
    dialog.onclose = () => dialog.remove();
    dialog.onclick = event => { if (event.target === dialog) dialog.close(); };
    document.body.append(dialog);
    dialog.showModal();
  };
  // The SPA rebuilds the toolbar on layout changes.
  function mount() {
    const slot = document.querySelector('#unifiedSettingsMount');
    const mobile = document.querySelector('#mobileSettingsBtn');
    const target = mobile?.getClientRects().length ? mobile : slot;
    if (target && button.nextElementSibling !== target) target.before(button);
  }
  new MutationObserver(() => { if (!button.isConnected) mount(); })
    .observe(document.body, { childList: true, subtree: true });
  window.addEventListener('resize', mount);
  mount();
})();
