/* Mobph editor front-end.  Plain ES2020, no build step. */
(function () {
  'use strict';

  // Useful for automated smoke tests and for diagnosing WebView2 issues.
  window.__mobphErrors = window.__mobphErrors || [];
  window.addEventListener('error', function (ev) {
    window.__mobphErrors.push({
      type: 'error', message: ev.message || String(ev.error),
      source: ev.filename || '', line: ev.lineno || 0, col: ev.colno || 0,
    });
  });
  window.addEventListener('unhandledrejection', function (ev) {
    window.__mobphErrors.push({
      type: 'rejection',
      message: ev.reason && ev.reason.message ? ev.reason.message : String(ev.reason),
    });
  });

  const App = {
    boot: null,
    version: '',
    settings: {},
    lang: 'zh',
    theme: 'dark',
    fontSize: 14,
    initialPath: '',
    projectRoot: '',
    treeCache: new Map(),
    treeLoading: new Set(),
    expanded: new Set(),
    selectedNode: null,
    tabs: [],
    tabCounter: 0,
    activeTabId: null,
    cm: null,
    activeDiagLines: [],
    problems: [],
    panelOpen: false,
    panelTab: 'problems',
    currentJob: null,
    env: null,
    envChecking: false,
    envPromise: null,
    envNotified: false,
    plugins: { plugins: [], commands: [], snippets: {}, completions: [], keywords: [], error: '' },
    recentFiles: [],
    recentProjects: [],
    examples: [],
    allowInstall: true,
    modals: [],
    openMenu: null,
    contextMenu: null,
    lastApk: '',
    openers: new Set([
      'page', 'fun', 'if', 'else', 'when', 'repeat', 'while', 'for', 'try',
      'catch', 'type', 'strings',
    ]),
    _suppressDirty: false,
    _initialized: false,
  };

  const byId = (id) => document.getElementById(id);

  function make(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function iconEl(name, className) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', className || 'icon');
    const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
    use.setAttribute('href', '#' + name);
    svg.appendChild(use);
    return svg;
  }

  function t(key, vars) {
    const lang = App.lang === 'en' ? 'en' : 'zh';
    const table = (window.I18N && window.I18N[lang]) || {};
    const zh = (window.I18N && window.I18N.zh) || {};
    let value = table[key] !== undefined ? table[key] : (zh[key] !== undefined ? zh[key] : key);
    if (vars) {
      value = String(value).replace(/\{(\w+)\}/g, (_, k) => (vars[k] !== undefined ? String(vars[k]) : ''));
    }
    return value;
  }

  /* ------------------------------------------------------------- path utils */
  function normPath(p) {
    return String(p || '').replace(/\\/g, '/').replace(/\/+$/, '').toLowerCase();
  }
  function samePath(a, b) {
    return normPath(a) === normPath(b);
  }
  function isWithin(child, parent) {
    if (!child || !parent) return false;
    const c = normPath(child), p = normPath(parent);
    return c === p || c.startsWith(p.endsWith('/') ? p : p + '/');
  }
  function baseName(p) {
    const s = String(p || '');
    const i = Math.max(s.lastIndexOf('/'), s.lastIndexOf('\\'));
    return i >= 0 ? s.slice(i + 1) : s;
  }
  function parentPath(p) {
    const s = String(p || '');
    const i = Math.max(s.lastIndexOf('/'), s.lastIndexOf('\\'));
    return i > 0 ? s.slice(0, i) : s;
  }
  function sepOf(p) {
    return String(p || '').includes('\\') ? '\\' : '/';
  }
  function stemOf(name) {
    const s = String(name || '');
    const i = s.lastIndexOf('.');
    return i > 0 ? s.slice(0, i) : s;
  }
  function joinPath(a, b) {
    if (!a) return b;
    const sep = sepOf(a);
    return a.replace(/[\\/]+$/, '') + sep + b;
  }

  function rememberLocal(listName, path, limit) {
    const arr = App[listName];
    const p = String(path || '');
    if (!p) return;
    const filtered = arr.filter((x) => !samePath(x, p));
    filtered.unshift(p);
    App[listName] = filtered.slice(0, limit || 20);
  }

  /* ------------------------------------------------------------- bridge */
  function waitForBridge() {
    return new Promise((resolve, reject) => {
      if (window.pywebview && window.pywebview.api) {
        resolve();
        return;
      }
      let done = false;
      const timer = setTimeout(() => {
        if (done) return;
        done = true;
        reject(new Error('pywebview bridge timeout'));
      }, 15000);
      window.addEventListener('pywebviewready', () => {
        if (done) return;
        done = true;
        clearTimeout(timer);
        resolve();
      }, { once: true });
    });
  }

  async function apiCall(method, ...args) {
    try {
      const api = window.pywebview && window.pywebview.api;
      if (!api || typeof api[method] !== 'function') {
        throw new Error('Mobph API is not ready: ' + method);
      }
      return await api[method](...args);
    } catch (err) {
      console.error('[Mobph API]', method, err);
      return { ok: false, error: String(err && err.message ? err.message : err) };
    }
  }

  function toastError(titleKey, detail, opts) {
    showToast(t(titleKey), Object.assign({
      type: 'error',
      text: detail || '',
    }, opts || {}));
  }

  /* ------------------------------------------------------------- toasts */
  function showToast(title, opts) {
    opts = opts || {};
    const root = byId('toastRoot');
    if (!root) return null;
    const type = opts.type || 'info';
    const toast = make('div', 'toast ' + type);
    const iconName = type === 'success' ? 'i-check-circle'
      : type === 'error' ? 'i-x-circle'
        : type === 'warning' ? 'i-alert' : 'i-info';
    const iconWrap = make('span', 'toast-icon');
    iconWrap.appendChild(iconEl(iconName));
    const body = make('div', 'toast-body');
    const titleEl = make('div', 'toast-title', title);
    body.appendChild(titleEl);
    if (opts.text) body.appendChild(make('div', 'toast-text', opts.text));
    if (opts.actions && opts.actions.length) {
      const actionsEl = make('div', 'toast-actions');
      opts.actions.forEach((action) => {
        if (!action || !action.label) return;
        const b = make('button', 'btn' + (action.primary ? ' btn-primary' : ''), action.label);
        b.type = 'button';
        b.addEventListener('click', () => {
          dismiss();
          try {
            const result = action.onClick();
            if (result && typeof result.catch === 'function') result.catch((err) => console.error(err));
          } catch (err) { console.error(err); }
        });
        actionsEl.appendChild(b);
      });
      body.appendChild(actionsEl);
    }
    const close = make('button', 'toast-close', '');
    close.type = 'button';
    close.setAttribute('aria-label', 'close');
    close.appendChild(iconEl('i-close'));
    close.addEventListener('click', () => dismiss());
    toast.appendChild(iconWrap);
    toast.appendChild(body);
    toast.appendChild(close);
    root.appendChild(toast);
    while (root.children.length > 5) root.removeChild(root.firstElementChild);

    let timer = null;
    function dismiss() {
      if (timer) clearTimeout(timer);
      if (toast.parentNode) toast.parentNode.removeChild(toast);
    }
    if (!opts.sticky) {
      const timeout = opts.timeout || (opts.actions && opts.actions.length ? 15000 : 4500);
      timer = setTimeout(dismiss, timeout);
    }
    return { el: toast, dismiss };
  }

  /* ------------------------------------------------------------- modal */
  function createModal(title, opts) {
    opts = opts || {};
    const root = byId('modalRoot');
    const backdrop = make('div', 'modal-backdrop');
    const modal = make('div', 'modal' + (opts.wide ? ' wide' : '') + (opts.className ? ' ' + opts.className : ''));
    const head = make('div', 'modal-head');
    const titleEl = make('h3', 'modal-title', title);
    const closeBtn = make('button', 'modal-close');
    closeBtn.type = 'button';
    closeBtn.setAttribute('aria-label', t('dialog.cancel'));
    closeBtn.appendChild(iconEl('i-close'));
    head.appendChild(titleEl);
    head.appendChild(closeBtn);
    const body = make('div', 'modal-body');
    const footer = make('div', 'modal-actions');
    footer.hidden = true;
    modal.appendChild(head);
    modal.appendChild(body);
    modal.appendChild(footer);
    backdrop.appendChild(modal);
    root.appendChild(backdrop);

    const entry = { backdrop, modal, body, footer, titleEl, closed: false };
    function destroy() {
      if (entry.closed) return;
      entry.closed = true;
      if (backdrop.parentNode) backdrop.parentNode.removeChild(backdrop);
      const idx = App.modals.indexOf(entry);
      if (idx >= 0) App.modals.splice(idx, 1);
      if (opts.onClose) {
        try { opts.onClose(); } catch (err) { console.error(err); }
      }
    }
    entry.destroy = destroy;
    closeBtn.addEventListener('click', () => destroy());
    if (!opts.disableBackdropClose) {
      backdrop.addEventListener('mousedown', (ev) => {
        if (ev.target === backdrop) destroy();
      });
    }
    App.modals.push(entry);
    if (opts.focus) {
      setTimeout(() => { try { opts.focus.focus(); } catch (e) { /* ignore */ } }, 20);
    }
    return entry;
  }

  function addModalButton(modal, label, className, onClick) {
    modal.footer.hidden = false;
    const b = make('button', 'btn' + (className ? ' ' + className : ''), label);
    b.type = 'button';
    b.addEventListener('click', async () => {
      try { await onClick(b); } catch (err) { console.error(err); }
    });
    modal.footer.appendChild(b);
    return b;
  }

  function dialogInfo(title, message) {
    return new Promise((resolve) => {
      const modal = createModal(title, { onClose: resolve });
      const box = make('div', '', message || '');
      box.style.whiteSpace = 'pre-wrap';
      box.style.userSelect = 'text';
      modal.body.appendChild(box);
      addModalButton(modal, t('dialog.ok'), 'btn-primary', () => { modal.destroy(); });
    });
  }

  function dialogConfirm(title, message, confirmLabel, danger) {
    return new Promise((resolve) => {
      let settled = false;
      const finish = (v) => { if (settled) return; settled = true; modal.destroy(); resolve(v); };
      const modal = createModal(title, { onClose: () => { if (!settled) { settled = true; resolve(false); } } });
      const text = make('div', '', message);
      text.style.whiteSpace = 'pre-wrap';
      modal.body.appendChild(text);
      addModalButton(modal, t('dialog.cancel'), '', () => finish(false));
      addModalButton(modal, confirmLabel || t('dialog.ok'), danger ? 'btn-primary' : 'btn-primary', () => finish(true));
    });
  }

  function dialogPrompt(title, initial, placeholder) {
    return new Promise((resolve) => {
      let settled = false;
      const finish = (v) => { if (settled) return; settled = true; modal.destroy(); resolve(v); };
      const modal = createModal(title, {
        onClose: () => { if (!settled) { settled = true; resolve(null); } },
      });
      const input = make('input', 'modal-input');
      input.type = 'text';
      input.value = initial || '';
      input.placeholder = placeholder || '';
      modal.body.appendChild(input);
      const note = make('div', 'modal-note', t('dialog.enterName'));
      note.style.marginTop = '8px';
      modal.body.appendChild(note);
      modal.footer.hidden = false;
      const cancel = make('button', 'btn', t('dialog.cancel'));
      cancel.type = 'button';
      cancel.addEventListener('click', () => finish(null));
      const ok = make('button', 'btn btn-primary', t('dialog.ok'));
      ok.type = 'button';
      ok.addEventListener('click', () => {
        const v = input.value.trim();
        if (!v) { input.focus(); return; }
        finish(v);
      });
      input.addEventListener('keydown', (ev) => {
        if (ev.key === 'Enter') {
          ev.preventDefault();
          ok.click();
        }
      });
      modal.footer.appendChild(cancel);
      modal.footer.appendChild(ok);
      setTimeout(() => {
        try { input.focus(); input.select(); } catch (e) { /* ignore */ }
      }, 20);
    });
  }

  function dialogUnsaved(tab) {
    return new Promise((resolve) => {
      let settled = false;
      const finish = (v) => { if (settled) return; settled = true; modal.destroy(); resolve(v); };
      const modal = createModal(t('dialog.unsaved'), {
        onClose: () => { if (!settled) { settled = true; resolve('cancel'); } },
      });
      const text = make('div', '', t('dialog.unsavedMessage', { name: tab.name }));
      text.style.whiteSpace = 'pre-wrap';
      modal.body.appendChild(text);
      modal.footer.hidden = false;
      const cancel = make('button', 'btn', t('dialog.cancel'));
      const discard = make('button', 'btn', t('dialog.dontSave'));
      const save = make('button', 'btn btn-primary', t('dialog.save'));
      [cancel, discard, save].forEach((b) => { b.type = 'button'; modal.footer.appendChild(b); });
      cancel.addEventListener('click', () => finish('cancel'));
      discard.addEventListener('click', () => finish('discard'));
      save.addEventListener('click', () => finish('save'));
    });
  }

  /* ------------------------------------------------------------- language/theme */
  function resolveSystemTheme() {
    try {
      return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    } catch (e) {
      return 'dark';
    }
  }

  function applyTheme(theme, opts) {
    opts = opts || {};
    if (theme !== 'light' && theme !== 'dark') theme = resolveSystemTheme();
    App.theme = theme;
    document.documentElement.setAttribute('data-theme', theme);
    try { localStorage.setItem('mobph.editor.theme', theme); } catch (e) { /* ignore */ }
    const use = document.querySelector('#themeIcon use');
    if (use) use.setAttribute('href', theme === 'dark' ? '#i-sun' : '#i-moon');
    const btn = byId('btnTheme');
    if (btn) btn.title = t('top.theme');
    if (opts.save) apiCall('save_settings', { theme });
  }

  function toggleTheme() {
    applyTheme(App.theme === 'dark' ? 'light' : 'dark', { save: true });
  }

  function applyStaticI18n() {
    document.querySelectorAll('[data-i18n]').forEach((el) => {
      el.textContent = t(el.getAttribute('data-i18n'));
    });
    document.querySelectorAll('[data-i18n-title]').forEach((el) => {
      el.title = t(el.getAttribute('data-i18n-title'));
    });
    document.querySelectorAll('[data-i18n-placeholder]').forEach((el) => {
      el.placeholder = t(el.getAttribute('data-i18n-placeholder'));
    });
    document.title = t('app.title');
    const langShort = byId('langShort');
    if (langShort) langShort.textContent = App.lang === 'zh' ? '中' : 'EN';
    document.documentElement.lang = App.lang === 'zh' ? 'zh-CN' : 'en';
  }

  function applyLanguage(lang, opts) {
    opts = opts || {};
    App.lang = lang === 'en' ? 'en' : 'zh';
    try { localStorage.setItem('mobph.editor.language', App.lang); } catch (e) { /* ignore */ }
    applyStaticI18n();
    renderMenubar();
    renderProjectLine();
    renderTree();
    renderWelcome();
    renderEnvChip();
    renderWelcomeEnv();
    renderPluginBar();
    renderTabs();
    updateStatus();
    syncWindowTitle();
    if (opts.save) apiCall('save_settings', { language: App.lang });
  }

  function toggleLanguage() {
    applyLanguage(App.lang === 'zh' ? 'en' : 'zh', { save: true });
  }

  function applyFontSize(size, opts) {
    opts = opts || {};
    let value = Number(size) || 14;
    value = Math.max(10, Math.min(30, Math.round(value)));
    App.fontSize = value;
    document.documentElement.style.setProperty('--editor-font-size', value + 'px');
    if (App.cm) App.cm.refresh();
    if (opts.save) apiCall('save_settings', { fontSize: value });
  }

  function changeFontSize(delta) {
    applyFontSize(App.fontSize + delta, { save: true });
  }

  function resetFontSize() {
    applyFontSize(14, { save: true });
  }

  /* ------------------------------------------------------------- environment */
  function envItemLabel(item) {
    const key = 'env.' + item.key;
    const table = (window.I18N && window.I18N[App.lang]) || {};
    return Object.prototype.hasOwnProperty.call(table, key) ? t(key) : (item.label || item.key);
  }

  function renderEnvItems(container, opts) {
    if (!container) return;
    opts = opts || {};
    container.textContent = '';
    if (App.envChecking && !opts.keep) {
      const row = make('div', 'env-item');
      row.appendChild(make('span', 'spinner tiny'));
      row.appendChild(make('span', 'env-label', t('top.envChecking')));
      container.appendChild(row);
      return;
    }
    if (!App.env) {
      const row = make('div', 'env-item');
      row.appendChild(make('span', 'env-mark')).appendChild(iconEl('i-info'));
      row.appendChild(make('span', 'env-label', t('top.envChecking')));
      container.appendChild(row);
      return;
    }
    if (!opts.all && App.env.ok && !App.env.error) {
      const row = make('div', 'env-item ok');
      row.appendChild(make('span', 'env-mark')).appendChild(iconEl('i-check-circle'));
      row.appendChild(make('span', 'env-label', t('env.done')));
      container.appendChild(row);
      return;
    }
    const items = App.env.items || [];
    if (App.env.error) {
      const row = make('div', 'env-item missing');
      row.appendChild(make('span', 'env-mark')).appendChild(iconEl('i-alert'));
      const text = make('div', '');
      text.appendChild(make('span', 'env-label', t('top.envMissing')));
      text.appendChild(make('span', 'env-detail', App.env.error));
      row.appendChild(text);
      container.appendChild(row);
      return;
    }
    for (const item of items) {
      if (!opts.all && item.ok) continue;
      const row = make('div', 'env-item ' + (item.ok ? 'ok' : 'missing'));
      row.appendChild(make('span', 'env-mark')).appendChild(iconEl(item.ok ? 'i-check-circle' : 'i-x-circle'));
      const text = make('div', '');
      text.appendChild(make('span', 'env-label', envItemLabel(item)));
      if (item.detail) text.appendChild(make('span', 'env-detail', ' — ' + item.detail));
      if (!item.ok && item.fix && opts.all) text.appendChild(make('span', 'env-fix', item.fix));
      row.appendChild(text);
      container.appendChild(row);
    }
  }

  function renderEnvChip() {
    const chip = byId('btnEnv');
    if (!chip) return;
    const label = byId('envChipText');
    chip.classList.remove('checking', 'ready', 'missing');
    let cls = 'checking';
    let text = t('top.envChecking');
    if (App.currentJob && App.currentJob.kind === 'env') {
      cls = 'checking';
      text = t('env.installing');
    } else if (App.envChecking) {
      cls = 'checking';
      text = t('top.envChecking');
    } else if (App.env) {
      if (App.env.ok) { cls = 'ready'; text = t('top.envReady'); }
      else { cls = 'missing'; text = t('top.envMissing'); }
    }
    chip.classList.add(cls);
    chip.title = text;
    if (label) label.textContent = text;
  }

  function renderWelcomeEnv() {
    const card = byId('welcomeEnvCard');
    if (!card) return;
    const badge = byId('welcomeEnvBadge');
    const list = byId('welcomeEnvList');
    const install = byId('welcomeInstallEnv');
    const recheck = byId('welcomeRecheckEnv');
    renderEnvItems(list, { all: false });
    if (badge) {
      badge.className = 'env-badge';
      if (App.envChecking) badge.textContent = t('top.envChecking');
      else if (App.env && App.env.ok) {
        badge.classList.add('ok');
        badge.textContent = t('welcome.envReady');
      } else if (App.env) {
        badge.classList.add('missing');
        badge.textContent = t('welcome.envMissing');
      } else {
        badge.textContent = t('top.envChecking');
      }
    }
    if (install) {
      install.hidden = !!(App.env && App.env.ok);
      install.disabled = App.envChecking;
    }
    if (recheck) recheck.disabled = App.envChecking;
  }

  async function refreshEnv(opts) {
    opts = opts || {};
    if (App.envPromise) return App.envPromise;
    App.envChecking = true;
    renderEnvChip();
    renderWelcomeEnv();
    if (App.envModal) App.envModal.update();
    App.envPromise = (async () => {
      const res = await apiCall('get_env');
      App.envChecking = false;
      if (res && res.ok !== undefined && Array.isArray(res.items)) {
        App.env = res;
      } else if (res && res.ok === false) {
        App.env = { ok: false, items: [], error: res.error || '' };
      } else {
        App.env = { ok: false, items: [], error: 'invalid environment response' };
      }
      renderEnvChip();
      renderWelcomeEnv();
      if (App.envModal) App.envModal.update();
      if (App.env && !App.env.ok && !App.envNotified && !opts.silent) {
        App.envNotified = true;
        showToast(t('toast.noEnv'), {
          type: 'warning',
          text: t('env.installHint'),
          actions: [{ label: t('welcome.installEnv'), onClick: () => openEnvModal({ autoInstall: true }) }],
          timeout: 8000,
        });
      }
      return App.env;
    })();
    try {
      return await App.envPromise;
    } finally {
      App.envPromise = null;
    }
  }

  function openEnvModal(opts) {
    opts = opts || {};
    if (App.envModal) App.envModal.close();
    const modal = createModal(t('envModal.title'), {
      wide: false,
      onClose: () => { if (App.envModal && App.envModal.modal === modal) App.envModal = null; },
    });
    const desc = make('p', '', t('envModal.desc'));
    modal.body.appendChild(desc);
    if (opts.note) {
      const note = make('p', '', opts.note);
      modal.body.appendChild(note);
    }
    const list = make('div', 'env-modal-list');
    modal.body.appendChild(list);
    const hint = make('div', 'modal-note', t('env.installHint'));
    modal.body.appendChild(hint);
    const log = make('pre', 'modal-log');
    log.hidden = true;
    modal.body.appendChild(log);
    const installBtn = addModalButton(modal, t('envModal.install'), 'btn-primary', () => {
      startEnvInstallFromModal();
    });
    const recheckBtn = addModalButton(modal, t('envModal.recheck'), '', () => {
      refreshEnv({ silent: true }).then(() => { if (App.envModal) App.envModal.update(); });
    });
    addModalButton(modal, t('envModal.close'), '', () => modal.destroy());

    const ctx = {
      modal,
      list,
      log,
      installBtn,
      recheckBtn,
      update: () => {
        if (modal.closed) return;
        renderEnvItems(list, { all: true });
        const busy = !!App.currentJob;
        installBtn.disabled = busy || App.envChecking || !!(App.env && App.env.ok);
        recheckBtn.disabled = busy || App.envChecking;
        if (App.currentJob && App.currentJob.kind === 'env') {
          installBtn.disabled = true;
        }
      },
      close: () => modal.destroy(),
    };
    App.envModal = ctx;
    ctx.update();
    if (App.envChecking) {
      renderEnvItems(list, { all: true });
    } else if (!App.env) {
      refreshEnv({ silent: true }).then(() => ctx.update());
    }
    if (opts.autoInstall) {
      setTimeout(() => {
        if (!modal.closed && !(App.env && App.env.ok) && !App.currentJob) {
          installBtn.click();
        }
      }, 80);
    }
    return ctx;
  }

  async function startEnvInstallFromModal() {
    if (App.currentJob) {
      showToast(t('toast.jobBusy'), { type: 'warning' });
      return;
    }
    const ctx = App.envModal;
    if (ctx) {
      if (ctx.installBtn) ctx.installBtn.disabled = true;
      if (ctx.recheckBtn) ctx.recheckBtn.disabled = true;
      if (ctx.log) {
        ctx.log.hidden = false;
        ctx.log.textContent = '';
      }
    }
    const start = await apiCall('start_env_install');
    if (!start || !start.ok) {
      if (ctx) ctx.update();
      toastError('toast.envFailed', start && start.error);
      return;
    }
    if (ctx) ctx.log.hidden = false;
    await trackJob(start, {
      kind: 'env',
      openPanel: false,
      errorTitle: 'toast.envFailed',
      onStatus: (st) => {
        if (ctx && !ctx.modal.closed && ctx.log) {
          setPreLines(ctx.log, st.lines || []);
        }
      },
    });
    await refreshEnv({ silent: true });
    const ok = !!(App.env && App.env.ok);
    if (ctx && !ctx.modal.closed) ctx.update();
    showToast(ok ? t('toast.envDone') : t('toast.envFailed'), {
      type: ok ? 'success' : 'error',
      text: ok ? '' : t('env.installing'),
      timeout: ok ? 5000 : 8000,
    });
  }

  /* ------------------------------------------------------------- welcome */
  function renderWelcome() {
    renderWelcomeEnv();
    const files = byId('recentFilesList');
    const projects = byId('recentProjectsList');
    if (files) {
      files.textContent = '';
      if (!App.recentFiles.length) {
        files.appendChild(make('div', 'recent-empty', t('welcome.noRecent')));
      } else {
        for (const p of App.recentFiles) {
          files.appendChild(recentRow(p, false));
        }
      }
    }
    if (projects) {
      projects.textContent = '';
      if (!App.recentProjects.length) {
        projects.appendChild(make('div', 'recent-empty', t('welcome.noRecentProjects')));
      } else {
        for (const p of App.recentProjects) {
          projects.appendChild(recentRow(p, true));
        }
      }
    }
  }

  function recentRow(path, isProject) {
    const b = make('button', 'recent-row');
    b.type = 'button';
    b.title = path;
    const icon = make('span', 'recent-icon');
    icon.appendChild(iconEl(isProject ? 'i-folder' : 'i-file'));
    const text = make('span', 'recent-text');
    text.appendChild(make('span', 'recent-name', baseName(path)));
    text.appendChild(make('span', 'recent-path', path));
    b.appendChild(icon);
    b.appendChild(text);
    b.addEventListener('click', async () => {
      if (isProject) await openProject(path, { quiet: true });
      else await openFile(path);
    });
    return b;
  }

  function showWelcome() {
    const welcome = byId('welcome');
    const editor = byId('editorContainer');
    if (welcome) welcome.classList.remove('hidden');
    if (editor) editor.classList.remove('active');
  }

  function hideWelcome() {
    const welcome = byId('welcome');
    const editor = byId('editorContainer');
    if (welcome) welcome.classList.add('hidden');
    if (editor) editor.classList.add('active');
  }

  /* ------------------------------------------------------------- environment for build */
  async function ensureEnvForBuild() {
    if (!App.env) await refreshEnv({ silent: true });
    if (App.env && App.env.ok) return true;
    openEnvModal({ note: t('toast.noEnv') });
    return false;
  }

  /* ------------------------------------------------------------- menus */
  function hasActive() {
    return !!activeTab();
  }

  function buildMenus() {
    const active = activeTab();
    const selection = !!(App.cm && App.cm.somethingSelected());
    const pluginCommands = (App.plugins && App.plugins.commands) || [];
    const pluginItems = pluginCommands.map((cmd) => ({
      label: cmd.name,
      shortcut: cmd.shortcut || '',
      action: () => runPluginCommand(cmd.name),
    }));
    if (!pluginItems.length) {
      pluginItems.push({ label: t('sidebar.noPlugins'), disabled: true });
    }
    return [
      {
        key: 'file',
        label: t('menu.file'),
        items: [
          { label: t('menu.newFile'), shortcut: 'Ctrl+N', action: newUntitledFile },
          { label: t('menu.openFile'), shortcut: 'Ctrl+O', action: openFileDialog },
          { label: t('menu.openFolder'), shortcut: 'Ctrl+Shift+O', action: openFolderDialog },
          { sep: true },
          { label: t('menu.save'), shortcut: 'Ctrl+S', action: saveActive, disabled: !active },
          { label: t('menu.saveAs'), shortcut: 'Ctrl+Shift+S', action: saveActiveAs, disabled: !active },
          { sep: true },
          { label: t('menu.closeTab'), shortcut: 'Ctrl+W', action: closeActiveTab, disabled: !active },
          { sep: true },
          { label: t('menu.quit'), action: quitApp },
        ],
      },
      {
        key: 'edit',
        label: t('menu.edit'),
        items: [
          { label: t('menu.undo'), shortcut: 'Ctrl+Z', action: () => runCMCommand('undo'), disabled: !active },
          { label: t('menu.redo'), shortcut: 'Ctrl+Y', action: () => runCMCommand('redo'), disabled: !active },
          { sep: true },
          { label: t('menu.cut'), shortcut: 'Ctrl+X', action: () => runCMCommand('cut'), disabled: !active || !selection },
          { label: t('menu.copy'), shortcut: 'Ctrl+C', action: () => runCMCommand('copy'), disabled: !active || !selection },
          { label: t('menu.paste'), shortcut: 'Ctrl+V', action: pasteIntoEditor, disabled: !active },
          { label: t('menu.selectAll'), shortcut: 'Ctrl+A', action: () => runCMCommand('selectAll'), disabled: !active },
          { sep: true },
          { label: t('menu.find'), shortcut: 'Ctrl+F', action: findInEditor, disabled: !active },
          { label: t('menu.replace'), shortcut: 'Ctrl+H', action: () => runCMCommand('replace'), disabled: !active },
        ],
      },
      {
        key: 'view',
        label: t('menu.view'),
        items: [
          { label: t('menu.commandPalette'), shortcut: 'Ctrl+Shift+P', action: openPalette },
          { sep: true },
          { label: t('menu.toggleSidebar'), action: toggleSidebar },
          { label: t('menu.togglePanel'), action: togglePanel },
          { sep: true },
          { label: t('menu.zoomIn'), shortcut: 'Ctrl+=', action: () => changeFontSize(1) },
          { label: t('menu.zoomOut'), shortcut: 'Ctrl+-', action: () => changeFontSize(-1) },
          { label: t('menu.resetZoom'), shortcut: 'Ctrl+0', action: resetFontSize },
          { sep: true },
          { label: t('menu.theme'), action: toggleTheme },
          { label: t('menu.language'), action: toggleLanguage },
          { sep: true },
          { label: t('menu.problems'), action: () => openPanel('problems') },
          { label: t('menu.output'), action: () => openPanel('output') },
        ],
      },
      {
        key: 'run',
        label: t('menu.run'),
        items: [
          { label: t('menu.check'), shortcut: 'F5', action: runCheck },
          { label: t('menu.build'), shortcut: 'F7', action: runBuild },
          { label: t('menu.install'), shortcut: 'F8', action: runInstall },
          { sep: true },
          { label: t('menu.env'), action: () => openEnvModal() },
          { label: t('menu.openBuildDir'), action: openBuildDirectory },
        ],
      },
      {
        key: 'plugins',
        label: t('menu.plugins'),
        items: [
          { label: t('menu.reloadPlugins'), action: reloadPlugins },
          { label: t('menu.pluginsManager'), action: openPluginsModal },
          { label: t('menu.insertSnippet'), action: openSnippetsModal },
          { sep: true },
          { label: t('menu.pluginCommands'), disabled: true },
          ...pluginItems,
        ],
      },
      {
        key: 'help',
        label: t('menu.help'),
        items: [
          { label: t('menu.docs'), action: () => openExternal('https://yistarline.icu/Mobph.html') },
          { label: t('menu.changelog'), action: () => openExternal('https://github.com/STDEgood/Mobph/releases') },
          { label: t('menu.github'), action: () => openExternal('https://github.com/STDEgood/Mobph') },
          { sep: true },
          { label: t('menu.about'), action: showAbout },
        ],
      },
    ];
  }

  function closeMenus() {
    document.querySelectorAll('.menu-entry.open').forEach((entry) => entry.classList.remove('open'));
    document.querySelectorAll('.menu-entry .dropdown').forEach((d) => d.remove());
    App.openMenu = null;
  }

  function openMenu(key) {
    closeMenus();
    const menus = buildMenus();
    const spec = menus.find((m) => m.key === key);
    if (!spec) return;
    const entry = document.querySelector('.menu-entry[data-menu-key="' + key + '"]');
    if (!entry) return;
    const dropdown = make('div', 'dropdown');
    for (const item of spec.items) {
      if (item.sep) {
        dropdown.appendChild(make('div', 'dropdown-sep'));
        continue;
      }
      const b = make('button', 'dropdown-item' + (item.disabled ? ' disabled' : ''));
      b.type = 'button';
      b.appendChild(make('span', '', item.label));
      if (item.shortcut) b.appendChild(make('span', 'dropdown-shortcut', item.shortcut));
      if (item.disabled) {
        b.disabled = true;
      } else {
        b.addEventListener('click', (ev) => {
          ev.stopPropagation();
          closeMenus();
          try {
            const result = item.action();
            if (result && typeof result.catch === 'function') result.catch((err) => console.error(err));
          } catch (err) {
            console.error(err);
            toastError('toast.failed', String(err));
          }
        });
      }
      dropdown.appendChild(b);
    }
    entry.appendChild(dropdown);
    entry.classList.add('open');
    App.openMenu = { key, entry, dropdown };
  }

  function renderMenubar() {
    const bar = byId('menubar');
    if (!bar) return;
    closeMenus();
    bar.textContent = '';
    const menus = buildMenus();
    for (const spec of menus) {
      const entry = make('div', 'menu-entry');
      entry.dataset.menuKey = spec.key;
      const button = make('button', 'menu-button', spec.label);
      button.type = 'button';
      button.addEventListener('click', (ev) => {
        ev.stopPropagation();
        if (App.openMenu && App.openMenu.key === spec.key) closeMenus();
        else openMenu(spec.key);
      });
      button.addEventListener('mouseenter', () => {
        if (App.openMenu && App.openMenu.key !== spec.key) openMenu(spec.key);
      });
      entry.appendChild(button);
      bar.appendChild(entry);
    }
  }

  /* ------------------------------------------------------------- context menu */
  function closeContextMenu() {
    if (App.contextMenu && App.contextMenu.parentNode) App.contextMenu.parentNode.removeChild(App.contextMenu);
    App.contextMenu = null;
  }

  function showContextMenu(items, x, y) {
    closeContextMenu();
    const menu = make('div', 'context-menu');
    for (const item of items) {
      if (item.sep) {
        menu.appendChild(make('div', 'ctx-sep'));
        continue;
      }
      const b = make('button', 'ctx-item' + (item.disabled ? ' disabled' : ''));
      b.type = 'button';
      b.appendChild(make('span', '', item.label));
      if (item.shortcut) b.appendChild(make('span', 'ctx-key', item.shortcut));
      if (item.disabled) {
        b.disabled = true;
      } else {
        b.addEventListener('click', (ev) => {
          ev.stopPropagation();
          closeContextMenu();
          try {
            const result = item.action();
            if (result && typeof result.catch === 'function') result.catch((err) => console.error(err));
          } catch (err) {
            console.error(err);
            toastError('toast.failed', String(err));
          }
        });
      }
      menu.appendChild(b);
    }
    menu.style.visibility = 'hidden';
    byId('contextMenuRoot').appendChild(menu);
    const rect = menu.getBoundingClientRect();
    const left = Math.min(x, window.innerWidth - rect.width - 8);
    const top = Math.min(y, window.innerHeight - rect.height - 8);
    menu.style.left = Math.max(4, left) + 'px';
    menu.style.top = Math.max(4, top) + 'px';
    menu.style.visibility = 'visible';
    App.contextMenu = menu;
  }

  /* ------------------------------------------------------------- tree */
  function selectedTargetFolder() {
    if (!App.projectRoot) return null;
    const node = App.selectedNode;
    if (!node) return App.projectRoot;
    return node.isDir ? node.path : parentPath(node.path);
  }

  async function ensureTreeDir(path, force) {
    if (!path) return;
    if (!force && App.treeCache.has(path)) return;
    App.treeLoading.add(path);
    const res = await apiCall('list_dir', path);
    App.treeLoading.delete(path);
    if (res && res.ok) {
      App.treeCache.set(path, { entries: res.entries || [] });
    } else {
      App.treeCache.set(path, { entries: [], error: (res && res.error) || t('toast.failed') });
    }
  }

  async function loadProjectTree(path) {
    App.treeCache.clear();
    App.treeLoading.clear();
    App.expanded.clear();
    App.selectedNode = null;
    if (!path) { renderTree(); return; }
    await ensureTreeDir(path, true);
    renderTree();
  }

  async function refreshTree() {
    if (!App.projectRoot) { renderTree(); return; }
    const paths = [App.projectRoot, ...Array.from(App.expanded)];
    App.treeCache.clear();
    await Promise.all(paths.map((p) => ensureTreeDir(p, true)));
    renderTree();
  }

  function treeRow(entry, depth) {
    const row = make('div', 'tree-row' + (entry.isDir ? ' dir' : '') +
      (App.selectedNode && samePath(App.selectedNode.path, entry.path) ? ' selected' : ''));
    row.style.setProperty('--depth', String(depth));
    row.title = entry.path;
    row.dataset.path = entry.path;
    const twisty = make('span', 'tree-twisty');
    if (entry.isDir) {
      twisty.appendChild(iconEl(App.expanded.has(entry.path) ? 'i-chevron-down' : 'i-chevron-right'));
    }
    row.appendChild(twisty);
    const icon = make('span', 'tree-icon');
    if (entry.isDir) icon.appendChild(iconEl(App.expanded.has(entry.path) ? 'i-folder-open' : 'i-folder'));
    else icon.appendChild(iconEl(entry.name.toLowerCase().endsWith('.mob') ? 'i-code' : 'i-file'));
    row.appendChild(icon);
    row.appendChild(make('span', 'tree-label', entry.name));
    row.addEventListener('click', async (ev) => {
      ev.stopPropagation();
      App.selectedNode = { path: entry.path, isDir: entry.isDir };
      if (entry.isDir) await toggleTreeDir(entry.path);
      else await openFile(entry.path);
    });
    row.addEventListener('contextmenu', (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      App.selectedNode = { path: entry.path, isDir: entry.isDir };
      renderTree();
      showTreeContextMenu(entry, ev.clientX, ev.clientY);
    });
    return row;
  }

  function treeChildren(path, depth, container) {
    const cached = App.treeCache.get(path);
    if (!cached) {
      if (App.treeLoading.has(path)) {
        const row = make('div', 'tree-loading');
        row.style.setProperty('--depth', String(depth));
        row.appendChild(make('span', 'spinner tiny'));
        row.appendChild(make('span', '', t('tree.loading')));
        container.appendChild(row);
      }
      return;
    }
    if (cached.error) {
      const row = make('div', 'tree-row');
      row.style.setProperty('--depth', String(depth));
      row.appendChild(make('span', 'tree-twisty'));
      row.appendChild(make('span', 'tree-error', cached.error));
      container.appendChild(row);
      return;
    }
    for (const entry of cached.entries) {
      container.appendChild(treeRow(entry, depth));
      if (entry.isDir && App.expanded.has(entry.path)) {
        treeChildren(entry.path, depth + 1, container);
      }
    }
  }

  function renderTree() {
    const tree = byId('tree');
    if (!tree) return;
    tree.textContent = '';
    if (!App.projectRoot) {
      const empty = make('div', 'tree-empty');
      empty.appendChild(make('p', '', t('sidebar.noProject')));
      const b = make('button', 'btn', t('sidebar.openFolder'));
      b.type = 'button';
      b.addEventListener('click', () => openFolderDialog());
      empty.appendChild(b);
      tree.appendChild(empty);
      return;
    }
    treeChildren(App.projectRoot, 0, tree);
  }

  function renderProjectLine() {
    const line = byId('projectLine');
    if (!line) return;
    line.textContent = '';
    if (!App.projectRoot) {
      line.hidden = true;
      return;
    }
    line.hidden = false;
    const span = make('span', '', baseName(App.projectRoot));
    span.title = App.projectRoot;
    line.appendChild(span);
    line.appendChild(document.createTextNode('  '));
    const btn = make('button', '', '…');
    btn.type = 'button';
    btn.title = t('sidebar.openFolder');
    btn.addEventListener('click', () => openProjectDialogAtRoot());
    line.appendChild(btn);
  }

  function openProjectDialogAtRoot() {
    openFolderDialog();
  }

  async function toggleTreeDir(path) {
    if (App.expanded.has(path)) {
      App.expanded.delete(path);
    } else {
      App.expanded.add(path);
      if (!App.treeCache.has(path)) {
        renderTree();
        await ensureTreeDir(path);
      }
    }
    renderTree();
  }

  function showTreeContextMenu(entry, x, y) {
    const isRoot = samePath(entry.path, App.projectRoot);
    const items = [];
    if (!entry.isDir) {
      items.push({ label: t('tree.openFile'), action: () => openFile(entry.path) });
      items.push({ sep: true });
    } else {
      items.push({ label: t('tree.newFile'), action: () => createFileInFolder(entry.path) });
      items.push({ label: t('tree.newFolder'), action: () => createFolderInFolder(entry.path) });
      items.push({ sep: true });
    }
    items.push({ label: t('tree.reveal'), action: () => revealPath(entry.path) });
    items.push({ label: t('tree.copyPath'), action: () => copyText(entry.path) });
    items.push({ sep: true });
    items.push({ label: t('tree.rename'), action: () => renameTreeEntry(entry), disabled: isRoot });
    items.push({ label: t('tree.delete'), action: () => deleteTreeEntry(entry), disabled: isRoot });
    showContextMenu(items, x, y);
  }

  function renderPluginBar() {
    const count = byId('pluginCount');
    if (!count) return;
    const n = (App.plugins && App.plugins.plugins) ? App.plugins.plugins.length : 0;
    count.textContent = n ? t('sidebar.pluginCount', { count: n }) : '';
  }

  /* ------------------------------------------------------------- project/file */
  function updateLanguageData(language) {
    if (!language) return;
    if (window.setMobphLanguageData) window.setMobphLanguageData(language);
    if (App.cm) {
      try { App.cm.setOption('mode', 'mobph'); } catch (e) { /* ignore */ }
    }
  }

  function updatePlugins(payload) {
    if (payload && typeof payload === 'object') {
      App.plugins = payload;
    }
    renderPluginBar();
    renderMenubar();
  }

  async function openProject(path, opts) {
    opts = opts || {};
    const res = await apiCall('set_project', path);
    if (!res || !res.ok) {
      toastError('toast.openFailed', res && res.error);
      return false;
    }
    App.projectRoot = res.projectRoot || path;
    if (res.language) updateLanguageData(res.language);
    if (res.plugins) updatePlugins(res.plugins);
    rememberLocal('recentProjects', App.projectRoot, 12);
    App.problems = [];
    renderProblems();
    clearActiveDiagnosticMarks();
    await loadProjectTree(App.projectRoot);
    renderProjectLine();
    renderWelcome();
    return true;
  }

  async function ensureProjectForFile(path) {
    if (App.projectRoot) return true;
    return openProject(parentPath(path), { quiet: true });
  }

  async function openFile(path, opts) {
    opts = opts || {};
    if (!path) return false;
    const existing = App.tabs.find((tab) => tab.path && samePath(tab.path, path));
    if (existing) {
      await activateTab(existing.id);
      return true;
    }
    const res = await apiCall('read_file', path);
    if (!res || !res.ok) {
      toastError('toast.openFailed', res && res.error);
      return false;
    }
    const p = res.path || path;
    if (!App.projectRoot) {
      await ensureProjectForFile(p);
    }
    const tab = createTab({
      path: p,
      name: baseName(p),
      content: res.content || '',
      encoding: res.encoding || 'utf-8',
    });
    rememberLocal('recentFiles', p, 20);
    await activateTab(tab.id);
    if (App.projectRoot && isWithin(p, App.projectRoot)) {
      App.selectedNode = { path: p, isDir: false };
      renderTree();
    }
    renderWelcome();
    return true;
  }

  function createTab(options) {
    const id = 'tab-' + (++App.tabCounter);
    const doc = CodeMirror.Doc(options.content || '', 'mobph');
    const tab = {
      id,
      path: options.path || '',
      name: options.name || (options.path ? baseName(options.path) : t('file.untitled')),
      doc,
      dirty: false,
      encoding: options.encoding || 'utf-8',
      cursor: { line: 0, ch: 0 },
      scroll: 0,
    };
    App.tabs.push(tab);
    renderTabs();
    return tab;
  }

  function newUntitledFile() {
    const n = ++App.tabCounter;
    const name = t('file.untitled') + '-' + n + '.mob';
    const tab = createTab({ path: '', name, content: '', encoding: 'utf-8' });
    activateTab(tab.id);
  }

  function activeTab() {
    return App.tabs.find((tab) => tab.id === App.activeTabId) || null;
  }

  function tabElement(id) {
    return document.querySelector('.tab[data-tab-id="' + id + '"]');
  }

  function renderTabs() {
    const bar = byId('tabbar');
    if (!bar) return;
    bar.textContent = '';
    for (const tab of App.tabs) {
      const el = make('div', 'tab' + (tab.id === App.activeTabId ? ' active' : '') + (tab.dirty ? ' dirty' : ''));
      el.dataset.tabId = tab.id;
      el.title = tab.path || tab.name;
      el.setAttribute('role', 'tab');
      const icon = make('span', 'tab-icon');
      icon.appendChild(iconEl(tab.path && tab.path.toLowerCase().endsWith('.mob') ? 'i-code' : 'i-file'));
      el.appendChild(icon);
      el.appendChild(make('span', 'tab-title', tab.name));
      el.appendChild(make('span', 'tab-dirty'));
      const close = make('button', 'tab-close');
      close.type = 'button';
      close.title = t('menu.closeTab');
      close.appendChild(iconEl('i-close'));
      close.addEventListener('click', (ev) => {
        ev.stopPropagation();
        closeTab(tab.id);
      });
      el.appendChild(close);
      el.addEventListener('click', () => activateTab(tab.id));
      el.addEventListener('contextmenu', (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        showTabContextMenu(tab, ev.clientX, ev.clientY);
      });
      bar.appendChild(el);
    }
  }

  function updateTabDirty(tab) {
    const el = tabElement(tab.id);
    if (!el) { renderTabs(); return; }
    el.classList.toggle('dirty', !!tab.dirty);
  }

  function setTabDirty(tab, dirty) {
    if (!tab) return;
    if (tab.dirty === dirty) return;
    tab.dirty = dirty;
    updateTabDirty(tab);
    if (tab.id === App.activeTabId) syncWindowTitle();
  }

  function saveActiveView() {
    const tab = activeTab();
    if (!tab || !App.cm) return;
    tab.cursor = App.cm.getCursor();
    tab.scroll = App.cm.getScrollInfo().top;
  }

  function clearActiveDiagnosticMarks() {
    if (!App.cm) return;
    try {
      App.cm.clearGutter('mobph-gutter');
      for (const line of App.activeDiagLines) {
        App.cm.removeLineClass(line, 'background', 'cm-problem-line');
      }
    } catch (e) { /* ignore */ }
    App.activeDiagLines = [];
  }

  async function activateTab(id, opts) {
    opts = opts || {};
    const tab = App.tabs.find((x) => x.id === id);
    if (!tab || !App.cm) return;
    if (App.activeTabId === id) {
      hideWelcome();
      if (opts.focus !== false) App.cm.focus();
      return;
    }
    saveActiveView();
    clearActiveDiagnosticMarks();
    App._suppressDirty = true;
    try {
      App.cm.swapDoc(tab.doc);
      App.cm.setOption('mode', 'mobph');
      if (tab.cursor) App.cm.setCursor(tab.cursor);
      App.cm.scrollTo(null, tab.scroll || 0);
    } finally {
      App._suppressDirty = false;
    }
    App.activeTabId = id;
    hideWelcome();
    renderTabs();
    applyActiveDiagnostics();
    updateStatus();
    syncWindowTitle();
    requestAnimationFrame(() => {
      if (App.cm) {
        App.cm.refresh();
        if (opts.focus !== false) App.cm.focus();
      }
    });
  }

  function showTabContextMenu(tab, x, y) {
    showContextMenu([
      { label: t('menu.closeTab'), action: () => closeTab(tab.id), disabled: false },
      { sep: true },
      { label: t('menu.closeOthers'), action: () => closeOtherTabs(tab.id) },
      { label: t('menu.closeAll'), action: () => closeAllTabs() },
      { sep: true },
      { label: t('tree.copyPath'), action: () => copyText(tab.path || tab.name) },
      { label: t('tree.reveal'), action: () => revealPath(tab.path), disabled: !tab.path },
    ], x, y);
  }

  async function closeTab(id) {
    const index = App.tabs.findIndex((x) => x.id === id);
    if (index < 0) return false;
    const tab = App.tabs[index];
    if (tab.dirty) {
      const choice = await dialogUnsaved(tab);
      if (choice === 'cancel') return false;
      if (choice === 'save') {
        const ok = await saveTab(tab, { silent: true });
        if (!ok) return false;
      }
    }
    const wasActive = App.activeTabId === id;
    if (wasActive) {
      const next = App.tabs[index + 1] || App.tabs[index - 1] || null;
      if (next) {
        await activateTab(next.id, { focus: false });
      } else {
        clearActiveDiagnosticMarks();
        App.activeTabId = null;
        showWelcome();
      }
    }
    const idx = App.tabs.findIndex((x) => x.id === id);
    if (idx >= 0) App.tabs.splice(idx, 1);
    renderTabs();
    if (!App.tabs.length) {
      App.activeTabId = null;
      showWelcome();
    }
    updateStatus();
    syncWindowTitle();
    renderWelcome();
    return true;
  }

  function closeActiveTab() {
    const tab = activeTab();
    if (!tab) return;
    closeTab(tab.id);
  }

  async function closeOtherTabs(keepId) {
    const others = App.tabs.filter((tab) => tab.id !== keepId);
    for (const tab of others) {
      const ok = await closeTab(tab.id);
      if (ok === false) return;
    }
    await activateTab(keepId, { focus: false });
  }

  async function closeAllTabs() {
    const all = App.tabs.slice();
    for (const tab of all) {
      const ok = await closeTab(tab.id);
      if (ok === false) return;
    }
  }

  /* ------------------------------------------------------------- saving */
  async function saveTab(tab, opts) {
    opts = opts || {};
    if (!tab) return false;
    let target = tab.path;
    if (!target || opts.forceDialog) {
      const initialFile = target ? baseName(target) : tab.name;
      const initialDir = target ? parentPath(target) : (App.projectRoot || '');
      const res = await apiCall('save_file_dialog', initialFile, initialDir, App.lang);
      if (!res || !res.ok) {
        if (res && !res.canceled) toastError('toast.saveFailed', res && res.error);
        return false;
      }
      if (!res.path) return false;
      target = res.path;
    }
    const content = tab.doc.getValue();
    setStatusSaving();
    const res = await apiCall('write_file', target, content);
    if (!res || !res.ok) {
      updateStatus();
      syncWindowTitle();
      toastError('toast.saveFailed', res && res.error);
      return false;
    }
    tab.path = res.path || target;
    tab.name = baseName(tab.path);
    tab.dirty = false;
    tab.encoding = 'utf-8';
    updateTabDirty(tab);
    renderTabs();
    rememberLocal('recentFiles', tab.path, 20);
    if (App.projectRoot && isWithin(tab.path, App.projectRoot)) {
      App.selectedNode = { path: tab.path, isDir: false };
      await refreshTree();
    } else if (!App.projectRoot) {
      await openProject(parentPath(tab.path), { quiet: true });
    }
    if (res.hookErrors && res.hookErrors.length) {
      const text = res.hookErrors.join('\n');
      showToast(t('toast.pluginFailed'), {
        type: 'error',
        text,
        timeout: 8000,
      });
    }
    if (!opts.silent) {
      showToast(t('toast.saved', { name: tab.name }), { type: 'success', timeout: 3000 });
    }
    updateStatus();
    syncWindowTitle();
    renderWelcome();
    return true;
  }

  async function saveActive() {
    const tab = activeTab();
    if (!tab) { showToast(t('toast.noFile'), { type: 'warning' }); return false; }
    return saveTab(tab, {});
  }

  async function saveActiveAs() {
    const tab = activeTab();
    if (!tab) { showToast(t('toast.noFile'), { type: 'warning' }); return false; }
    return saveTab(tab, { forceDialog: true });
  }

  async function ensureActiveSaved() {
    const tab = activeTab();
    if (!tab) {
      showToast(t('toast.noFile'), { type: 'warning' });
      return null;
    }
    if (tab.path && !tab.dirty) return tab;
    const ok = await saveTab(tab, { silent: true, forceDialog: !tab.path });
    return ok ? tab : null;
  }

  function setStatusSaving() {
    const el = byId('statusJob');
    if (el) el.textContent = t('status.saving');
  }

  /* ------------------------------------------------------------- status/title */
  function updateStatus() {
    const tab = activeTab();
    const fileEl = byId('statusFile');
    if (fileEl) {
      if (!tab) {
        fileEl.textContent = t('status.noFile');
        fileEl.title = '';
      } else {
        let display = tab.name;
        if (tab.path && App.projectRoot && isWithin(tab.path, App.projectRoot)) {
          const rootNorm = App.projectRoot.replace(/[\\/]+$/, '');
          if (tab.path.startsWith(rootNorm)) {
            display = tab.path.slice(rootNorm.length).replace(/^[\\/]/, '') || tab.name;
          }
        } else if (tab.path) {
          display = tab.path;
        }
        fileEl.textContent = display + (tab.dirty ? ' •' : '');
        fileEl.title = tab.path || tab.name;
      }
    }
    if (!App.currentJob) {
      const jobEl = byId('statusJob');
      if (jobEl) {
        if (App.envChecking) jobEl.textContent = t('top.envChecking');
        else jobEl.textContent = t('status.ready');
      }
    }
    updateCursorStatus();
    updateJobProgressLabel();
  }

  function updateCursorStatus() {
    const el = byId('statusPos');
    if (!el) return;
    const tab = activeTab();
    if (!tab || !App.cm) {
      el.textContent = '';
      return;
    }
    const cur = App.cm.getCursor();
    el.textContent = t('status.lineCol', { line: cur.line + 1, col: cur.ch + 1 });
  }

  function syncWindowTitle() {
    const tab = activeTab();
    let title = t('app.title');
    if (tab) title = tab.name + (tab.dirty ? ' •' : '') + ' — ' + title;
    apiCall('set_title', title);
  }

  function buildVersionLabel() {
    const el = byId('statusVersion');
    if (el) el.textContent = App.version ? ('Mobph ' + App.version) : 'Mobph';
  }

  /* ------------------------------------------------------------- problems */
  function parseDiagnostics(lines) {
    const out = [];
    const re = /^(.+?):(\d+):(\d+):\s*(error|warning):\s*(.*)$/;
    for (const raw of lines || []) {
      const line = String(raw).trim();
      const m = re.exec(line);
      if (!m) continue;
      out.push({
        file: m[1],
        line: parseInt(m[2], 10),
        col: parseInt(m[3], 10),
        severity: m[4],
        message: m[5],
      });
    }
    return out;
  }

  function renderProblems() {
    const view = byId('problemsView');
    const count = byId('problemCount');
    if (count) {
      count.textContent = String(App.problems.length);
      count.classList.toggle('has-error', App.problems.some((p) => p.severity === 'error'));
    }
    if (!view) return;
    view.textContent = '';
    if (!App.problems.length) {
      const note = make('div', 'empty-note', t('panel.noProblems'));
      view.appendChild(note);
      return;
    }
    for (const problem of App.problems) {
      const row = make('button', 'problem-row' + (problem.severity === 'warning' ? ' warning' : ''));
      row.type = 'button';
      const icon = make('span', 'problem-icon');
      icon.appendChild(iconEl(problem.severity === 'warning' ? 'i-alert' : 'i-x-circle'));
      const text = make('span', 'problem-text');
      text.appendChild(make('span', 'problem-msg', problem.message));
      text.appendChild(make('span', 'problem-location',
        problem.file + ':' + problem.line + ':' + problem.col));
      row.appendChild(icon);
      row.appendChild(text);
      row.addEventListener('click', () => jumpToProblem(problem));
      view.appendChild(row);
    }
  }

  function problemMatchesTab(problem, tab) {
    if (!tab || !tab.path) return false;
    if (samePath(problem.file, tab.path)) return true;
    // 编译器有时输出相对路径
    if (!/^[A-Za-z]:[\\/]/.test(problem.file) && !problem.file.startsWith('/')) {
      const candidate = joinPath(App.projectRoot || parentPath(tab.path), problem.file);
      if (samePath(candidate, tab.path)) return true;
      const candidate2 = joinPath(parentPath(tab.path), problem.file);
      if (samePath(candidate2, tab.path)) return true;
    }
    return false;
  }

  function applyActiveDiagnostics() {
    if (!App.cm) return;
    clearActiveDiagnosticMarks();
    const tab = activeTab();
    if (!tab) return;
    const byLine = new Map();
    for (const problem of App.problems) {
      if (!problemMatchesTab(problem, tab)) continue;
      const line = Math.max(0, problem.line - 1);
      const severity = problem.severity === 'warning' ? 'warning' : 'error';
      const current = byLine.get(line);
      if (!current || severity === 'error') byLine.set(line, severity);
    }
    for (const [line, severity] of byLine.entries()) {
      if (line >= App.cm.lineCount()) continue;
      App.cm.addLineClass(line, 'background', 'cm-problem-line');
      const marker = make('span', 'diag-mark ' + severity, severity === 'warning' ? '▲' : '●');
      App.cm.setGutterMarker(line, 'mobph-gutter', marker);
      App.activeDiagLines.push(line);
    }
  }

  async function jumpToProblem(problem) {
    let target = problem.file;
    if (!/^[A-Za-z]:[\\/]/.test(target) && !target.startsWith('/')) {
      const guess = App.projectRoot ? joinPath(App.projectRoot, target) : '';
      if (guess) target = guess;
    }
    const ok = await openFile(target);
    if (!ok) return;
    const tab = activeTab();
    if (!tab || !App.cm) return;
    const line = Math.max(0, problem.line - 1);
    const ch = Math.max(0, problem.col - 1);
    App.cm.setCursor({ line, ch });
    App.cm.scrollIntoView({ line, ch }, 150);
    App.cm.focus();
  }

  /* ------------------------------------------------------------- panel */
  function switchPanelTab(tab) {
    App.panelTab = tab === 'problems' ? 'problems' : 'output';
    const problemsTab = byId('panelProblemsTab');
    const outputTab = byId('panelOutputTab');
    const problemsView = byId('problemsView');
    const outputView = byId('outputView');
    if (problemsTab) problemsTab.classList.toggle('active', App.panelTab === 'problems');
    if (outputTab) outputTab.classList.toggle('active', App.panelTab === 'output');
    if (problemsView) problemsView.classList.toggle('active', App.panelTab === 'problems');
    if (outputView) outputView.classList.toggle('active', App.panelTab === 'output');
  }

  function updatePanelLayout() {
    const panel = byId('panel');
    const splitter = byId('panelSplitter');
    if (panel) panel.classList.toggle('closed', !App.panelOpen);
    if (splitter) splitter.classList.toggle('hidden', !App.panelOpen);
    if (App.cm) requestAnimationFrame(() => { try { App.cm.refresh(); } catch (e) { /* ignore */ } });
  }

  function openPanel(tab) {
    if (tab) switchPanelTab(tab);
    App.panelOpen = true;
    updatePanelLayout();
    if (App.settings) apiCall('save_settings', { panelOpen: true });
  }

  function closePanel() {
    App.panelOpen = false;
    updatePanelLayout();
    if (App.settings) apiCall('save_settings', { panelOpen: false });
  }

  function togglePanel() {
    if (App.panelOpen) closePanel();
    else openPanel(App.panelTab);
  }

  function clearPanel() {
    if (App.panelTab === 'problems') {
      App.problems = [];
      renderProblems();
      applyActiveDiagnostics();
    } else {
      const out = byId('outputView');
      if (out) out.textContent = '';
    }
  }

  function setPreLines(pre, lines) {
    if (!pre) return;
    const nearBottom = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 40;
    pre.textContent = (lines || []).join('\n');
    if (nearBottom) pre.scrollTop = pre.scrollHeight;
  }

  function setOutput(lines) {
    const out = byId('outputView');
    if (out) setPreLines(out, lines);
  }

  /* ------------------------------------------------------------- jobs */
  function updateJobProgressLabel() {
    const label = byId('jobProgressLabel');
    if (!label) return;
    label.textContent = '';
    if (!App.currentJob) return;
    const job = App.currentJob;
    if (job.kind === 'check') label.textContent = t('status.checking');
    else if (job.kind === 'install') label.textContent = t('status.installing');
    else if (job.kind === 'env') label.textContent = t('status.installing');
    else if (job.kind === 'build') {
      let step = 0;
      for (const line of job.lines || []) {
        const m = /\[(\d+)\/(\d+)\]/.exec(String(line));
        if (m) step = parseInt(m[1], 10);
      }
      label.textContent = step ? t('panel.step', { step }) : t('status.building');
    }
  }

  function refreshJobUI() {
    setButtonBusy(byId('btnCheck'), !!(App.currentJob && App.currentJob.kind === 'check'));
    setButtonBusy(byId('btnBuild'), !!(App.currentJob && App.currentJob.kind === 'build'));
    const check = byId('btnCheck');
    const build = byId('btnBuild');
    if (check) check.disabled = !!App.currentJob;
    if (build) build.disabled = !!App.currentJob;
    const cancel = byId('panelCancel');
    if (cancel) cancel.hidden = !App.currentJob;
    const statusEl = byId('statusJob');
    if (statusEl) {
      if (App.currentJob) {
        if (App.currentJob.kind === 'check') statusEl.textContent = t('status.checking');
        else if (App.currentJob.kind === 'install') statusEl.textContent = t('status.installing');
        else if (App.currentJob.kind === 'env') statusEl.textContent = t('env.installing');
        else statusEl.textContent = t('status.building');
      } else {
        statusEl.textContent = App.envChecking ? t('top.envChecking') : t('status.ready');
      }
    }
    updateJobProgressLabel();
    renderEnvChip();
    if (App.envModal) App.envModal.update();
  }

  function setButtonBusy(btn, busy) {
    if (!btn) return;
    btn.classList.toggle('busy', busy);
    const existing = btn.querySelector('.btn-spinner');
    if (busy) {
      if (!existing) {
        const sp = make('span', 'spinner tiny btn-spinner');
        btn.insertBefore(sp, btn.firstChild);
      }
    } else if (existing) {
      existing.remove();
    }
  }

  function updateStatusFromJob() {
    if (App.currentJob) {
      if (App.currentJob.kind === 'build') {
        updateJobProgressLabel();
        const label = byId('jobProgressLabel');
        if (label) {
          let step = 0;
          for (const line of App.currentJob.lines || []) {
            const m = /\[(\d+)\/(\d+)\]/.exec(String(line));
            if (m) step = parseInt(m[1], 10);
          }
          label.textContent = step ? t('panel.step', { step }) : t('status.building');
        }
      }
    }
  }

  function openOutputForJob(kind) {
    if (kind === 'env') return;
    if (kind === 'check' || kind === 'build') {
      App.problems = [];
      renderProblems();
      clearActiveDiagnosticMarks();
    }
    const out = byId('outputView');
    if (out) out.textContent = '';
    openPanel('output');
  }

  async function trackJob(start, opts) {
    opts = opts || {};
    if (!start || !start.ok) {
      if (opts.errorTitle) toastError(opts.errorTitle, start && start.error);
      else toastError('toast.failed', start && start.error);
      return null;
    }
    const kind = opts.kind || 'job';
    const jobId = start.jobId;
    App.currentJob = {
      id: jobId,
      kind,
      startResult: start,
      lines: [],
      logCount: -1,
      title: start.title || '',
    };
    if (opts.openPanel !== false) openOutputForJob(kind);
    refreshJobUI();
    const job = App.currentJob;
    return new Promise((resolve) => {
      async function poll() {
        const st = await apiCall('job_status', jobId);
        if (!st || !st.ok) {
          App.currentJob = null;
          refreshJobUI();
          toastError('toast.failed', st && st.error);
          resolve(null);
          return;
        }
        if (st.lines && (st.lines.length !== job.logCount)) {
          job.lines = st.lines.slice();
          job.logCount = st.lines.length;
          if (opts.onStatus) opts.onStatus(st, { done: false });
          if (opts.openPanel !== false) setOutput(st.lines);
          updateJobProgressLabel();
        }
        if (st.status === 'done') {
          App.currentJob = null;
          if (opts.onStatus) opts.onStatus(st, { done: true });
          refreshJobUI();
          updateStatus();
          const result = Object.assign({}, st, { startResult: start });
          resolve(result);
          return;
        }
        setTimeout(poll, 120);
      }
      poll();
    });
  }

  async function startCheckOrBuild(kind) {
    if (App.currentJob) {
      showToast(t('toast.jobBusy'), { type: 'warning' });
      return null;
    }
    if (kind === 'build') {
      if (!activeTab()) { showToast(t('toast.noFile'), { type: 'warning' }); return null; }
      const envOk = await ensureEnvForBuild();
      if (!envOk) return null;
    }
    const tab = await ensureActiveSaved();
    if (!tab) return null;
    if (!tab.path) return null;
    const start = await apiCall(kind === 'build' ? 'start_build' : 'start_check', tab.path);
    const result = await trackJob(start, {
      kind,
      errorTitle: kind === 'build' ? 'toast.buildFailed' : 'toast.checkFailed',
      onStatus: (st) => { if (st.kind) { /* placeholder */ } },
    });
    if (!result) return null;
    await handleFinishedJob(kind, result);
    return result;
  }

  async function runCheck() {
    await startCheckOrBuild('check');
  }

  async function runBuild() {
    await startCheckOrBuild('build');
  }

  async function handleFinishedJob(kind, st) {
    const lines = st.lines || [];
    if (kind === 'check' || kind === 'build') {
      App.problems = parseDiagnostics(lines);
      renderProblems();
      applyActiveDiagnostics();
      if (st.exitCode === 0) {
        if (kind === 'build') {
          const apk = (st.result && st.result.apk) || (st.startResult && st.startResult.apk) || '';
          if (apk) App.lastApk = apk;
          showToast(t('panel.buildSuccess'), {
            type: 'success',
            text: apk || '',
            timeout: 15000,
            actions: apk ? [
              { label: t('panel.openFolder'), onClick: () => revealPath(apk) },
              { label: t('panel.installApk'), onClick: () => startInstall(apk), primary: true },
            ] : [],
          });
        } else {
          showToast(t('toast.checkOk'), { type: 'success', timeout: 3500 });
        }
        if (App.problems.length) {
          App.panelOpen = true;
          switchPanelTab('problems');
          updatePanelLayout();
        } else {
          openPanel('output');
        }
      } else {
        const detail = st.error || (lines.length ? lines[lines.length - 1] : '');
        toastError(kind === 'build' ? 'toast.buildFailed' : 'toast.checkFailed', detail);
        if (App.problems.length) {
          openPanel('problems');
        } else {
          openPanel('output');
        }
      }
    }
  }

  async function runInstall() {
    if (App.currentJob) { showToast(t('toast.jobBusy'), { type: 'warning' }); return; }
    let apk = '';
    const tab = activeTab();
    if (tab && tab.path) {
      apk = joinPath(joinPath(parentPath(tab.path), '.mobph-build'), stemOf(baseName(tab.path)) + '.apk');
    } else if (App.lastApk) {
      apk = App.lastApk;
    }
    if (!apk) {
      showToast(t('toast.apkMissing'), {
        type: 'warning',
        actions: [{ label: t('menu.build'), onClick: runBuild }],
      });
      return;
    }
    await startInstall(apk);
  }

  async function startInstall(apk) {
    if (App.currentJob) { showToast(t('toast.jobBusy'), { type: 'warning' }); return; }
    if (!apk) return;
    const start = await apiCall('start_install', apk);
    if (!start || !start.ok) {
      showToast(t('toast.installFailed'), {
        type: 'error',
        text: (start && start.error) || '',
        actions: [{ label: t('menu.build'), onClick: runBuild }],
      });
      return;
    }
    const result = await trackJob(start, { kind: 'install', errorTitle: 'toast.installFailed' });
    if (!result) return;
    if (result.exitCode === 0) {
      showToast(t('toast.installOk'), { type: 'success', timeout: 5000 });
    } else {
      const detail = result.error || (result.lines && result.lines.length ? result.lines[result.lines.length - 1] : '');
      toastError('toast.installFailed', detail);
    }
  }

  function cancelCurrentJob() {
    if (!App.currentJob) return;
    const cancel = byId('panelCancel');
    if (cancel) cancel.disabled = true;
    apiCall('cancel_job', App.currentJob.id);
  }

  async function openBuildDirectory() {
    const tab = activeTab();
    let dir = '';
    if (tab && tab.path) dir = joinPath(parentPath(tab.path), '.mobph-build');
    else if (App.lastApk) dir = parentPath(App.lastApk);
    if (!dir) {
      showToast(t('toast.noFile'), { type: 'warning' });
      return;
    }
    await revealPath(dir);
  }

  /* ------------------------------------------------------------- clipboard */
  async function copyText(text) {
    const value = String(text || '');
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(value);
        showToast(t('toast.copied'), { type: 'success', timeout: 2500 });
        return true;
      }
    } catch (e) { /* fall through */ }
    try {
      const ta = document.createElement('textarea');
      ta.value = value;
      ta.style.position = 'fixed';
      ta.style.left = '-9999px';
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand('copy');
      ta.remove();
      if (ok) {
        showToast(t('toast.copied'), { type: 'success', timeout: 2500 });
        return true;
      }
    } catch (e) { /* ignore */ }
    showToast(t('toast.failed'), { type: 'error', text: value });
    return false;
  }

  async function pasteIntoEditor() {
    if (!activeTab() || !App.cm) {
      showToast(t('toast.noFile'), { type: 'warning' });
      return;
    }
    App.cm.focus();
    try {
      if (navigator.clipboard && navigator.clipboard.readText) {
        const text = await navigator.clipboard.readText();
        if (text) App.cm.replaceSelection(text, 'end');
        return;
      }
    } catch (e) { /* fall through */ }
    const ok = (() => { try { return document.execCommand('paste'); } catch (e) { return false; } })();
    if (!ok) showToast(t('toast.pasteUnavailable'), { type: 'warning' });
  }

  /* ------------------------------------------------------------- files dialogs */
  function initialDialogDir() {
    const tab = activeTab();
    if (tab && tab.path) return parentPath(tab.path);
    return App.projectRoot || '';
  }

  async function openFileDialog() {
    const res = await apiCall('open_file_dialog', initialDialogDir(), App.lang);
    if (!res || !res.ok) {
      if (res && !res.canceled) toastError('toast.openFailed', res.error);
      return;
    }
    if (res.path) await openFile(res.path);
  }

  async function openFolderDialog() {
    const res = await apiCall('open_folder_dialog', App.projectRoot || '', App.lang);
    if (!res || !res.ok) {
      if (res && !res.canceled) toastError('toast.openFailed', res.error);
      return;
    }
    if (res.path) await openProject(res.path);
  }

  async function createFileInFolder(folder) {
    if (!folder) {
      await openFolderDialog();
      return;
    }
    const name = await dialogPrompt(t('tree.newFile'), '', t('dialog.nameLabel'));
    if (!name) return;
    const res = await apiCall('create_file', folder, name);
    if (!res || !res.ok) {
      toastError('toast.failed', res && res.error);
      return;
    }
    App.expanded.add(folder);
    await ensureTreeDir(folder, true);
    await refreshTree();
    App.selectedNode = { path: res.path, isDir: false };
    renderTree();
    await openFile(res.path);
    showToast(t('toast.created', { name: name }), { type: 'success', timeout: 2500 });
  }

  async function createFolderInFolder(folder) {
    if (!folder) {
      await openFolderDialog();
      return;
    }
    const name = await dialogPrompt(t('tree.newFolder'), '', t('dialog.nameLabel'));
    if (!name) return;
    const res = await apiCall('create_folder', folder, name);
    if (!res || !res.ok) {
      toastError('toast.failed', res && res.error);
      return;
    }
    App.expanded.add(folder);
    await ensureTreeDir(folder, true);
    await refreshTree();
    App.expanded.add(res.path);
    renderTree();
    showToast(t('toast.created', { name: name }), { type: 'success', timeout: 2500 });
  }

  async function renameTreeEntry(entry) {
    const newName = await dialogPrompt(t('tree.rename'), entry.name, t('dialog.nameLabel'));
    if (!newName || newName === entry.name) return;
    const res = await apiCall('rename_path', entry.path, newName);
    if (!res || !res.ok) {
      toastError('toast.failed', res && res.error);
      return;
    }
    const newPath = res.path || '';
    for (const tab of App.tabs) {
      if (!tab.path) continue;
      if (samePath(tab.path, entry.path)) {
        tab.path = newPath;
        tab.name = baseName(newPath);
      } else if (entry.isDir && isWithin(tab.path, entry.path)) {
        const oldNorm = entry.path;
        if (tab.path.startsWith(oldNorm)) {
          tab.path = newPath + tab.path.slice(oldNorm.length);
          tab.name = baseName(tab.path);
        }
      }
    }
    App.recentFiles = App.recentFiles.map((p) => {
      if (samePath(p, entry.path)) return newPath;
      if (entry.isDir && isWithin(p, entry.path)) return newPath + p.slice(entry.path.length);
      return p;
    });
    App.recentProjects = App.recentProjects.map((p) => {
      if (samePath(p, entry.path)) return newPath;
      if (entry.isDir && isWithin(p, entry.path)) return newPath + p.slice(entry.path.length);
      return p;
    });
    App.selectedNode = { path: newPath, isDir: entry.isDir };
    await refreshTree();
    renderTabs();
    renderWelcome();
    updateStatus();
    syncWindowTitle();
    showToast(t('toast.renamed'), { type: 'success', timeout: 2500 });
  }

  async function deleteTreeEntry(entry) {
    const ok = await dialogConfirm(t('dialog.delete'), t('dialog.deleteConfirm', { name: entry.name }), t('dialog.delete'), true);
    if (!ok) return;
    const res = await apiCall('delete_path', entry.path);
    if (!res || !res.ok) {
      toastError('toast.failed', res && res.error);
      return;
    }
    const removeIds = new Set();
    for (const tab of App.tabs) {
      if (tab.path && (samePath(tab.path, entry.path) || (entry.isDir && isWithin(tab.path, entry.path)))) {
        removeIds.add(tab.id);
      }
    }
    for (const id of removeIds) {
      const tab = App.tabs.find((x) => x.id === id);
      if (!tab) continue;
      if (App.activeTabId === id) {
        const index = App.tabs.indexOf(tab);
        const next = App.tabs[index + 1] || App.tabs[index - 1] || null;
        if (next) await activateTab(next.id, { focus: false });
        else {
          clearActiveDiagnosticMarks();
          App.activeTabId = null;
          showWelcome();
        }
      }
      App.tabs = App.tabs.filter((x) => x.id !== id);
    }
    if (!App.tabs.length) {
      App.activeTabId = null;
      showWelcome();
    }
    App.recentFiles = App.recentFiles.filter((p) => !samePath(p, entry.path) && !(entry.isDir && isWithin(p, entry.path)));
    App.recentProjects = App.recentProjects.filter((p) => !samePath(p, entry.path) && !(entry.isDir && isWithin(p, entry.path)));
    if (App.selectedNode && (samePath(App.selectedNode.path, entry.path) ||
      (entry.isDir && isWithin(App.selectedNode.path, entry.path)))) {
      App.selectedNode = null;
    }
    await refreshTree();
    renderTabs();
    renderWelcome();
    updateStatus();
    syncWindowTitle();
    showToast(t('toast.deleted'), { type: 'success', timeout: 2500 });
  }

  async function revealPath(path) {
    const res = await apiCall('reveal_path', path);
    if (!res || !res.ok) toastError('toast.failed', res && res.error);
  }

  /* ------------------------------------------------------------- editor helpers */
  function runCMCommand(command) {
    if (!App.cm) return;
    try { App.cm.execCommand(command); } catch (err) { console.error(err); }
    App.cm.focus();
  }

  function findInEditor() {
    if (!App.cm) return;
    App.cm.focus();
    App.cm.execCommand('find');
  }

  function openFind() {
    findInEditor();
  }

  function smartEnter(cm) {
    const cur = cm.getCursor();
    const line = cm.getLine(cur.line);
    const before = line.slice(0, cur.ch);
    const indent = (before.match(/^\s*/) || [''])[0];
    const stripped = before.trim();
    const head = stripped.split(/\s+/)[0] || '';
    const opens = App.openers.has(head) || stripped.endsWith(':');
    cm.replaceSelection('\n' + indent + (opens ? '  ' : ''), 'end');
  }

  function setupCodeMirror() {
    App.cm = CodeMirror.fromTextArea(byId('code'), {
      mode: 'mobph',
      theme: 'mobph',
      lineNumbers: true,
      gutters: ['CodeMirror-linenumbers', 'mobph-gutter'],
      lineWrapping: false,
      indentUnit: 2,
      tabSize: 2,
      indentWithTabs: false,
      smartIndent: true,
      autoCloseBrackets: true,
      matchBrackets: true,
      styleActiveLine: true,
      extraKeys: {
        Tab: (cm) => {
          if (cm.somethingSelected()) cm.indentSelection('add');
          else cm.replaceSelection('  ', 'end');
        },
        'Shift-Tab': (cm) => cm.indentSelection('subtract'),
        Enter: smartEnter,
        'Ctrl-/': 'toggleComment',
        'Cmd-/': 'toggleComment',
        'Alt-G': 'jumpToLine',
      },
    });
    const wrapper = App.cm.getWrapperElement();
    wrapper.addEventListener('contextmenu', (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      showEditorContextMenu(ev.clientX, ev.clientY);
    });
    App.cm.on('change', () => {
      if (App._suppressDirty) return;
      const tab = activeTab();
      if (tab) setTabDirty(tab, true);
    });
    App.cm.on('cursorActivity', () => {
      updateCursorStatus();
    });
    App.cm.on('scroll', () => { /* no-op */ });
    App.cm.refresh();
  }

  function showEditorContextMenu(x, y) {
    if (!App.cm) return;
    const tab = activeTab();
    if (!tab) return;
    const selection = App.cm.somethingSelected();
    showContextMenu([
      { label: t('menu.cut'), shortcut: 'Ctrl+X', action: () => runCMCommand('cut'), disabled: !selection },
      { label: t('menu.copy'), shortcut: 'Ctrl+C', action: () => runCMCommand('copy'), disabled: !selection },
      { label: t('menu.paste'), shortcut: 'Ctrl+V', action: pasteIntoEditor },
      { label: t('menu.selectAll'), shortcut: 'Ctrl+A', action: () => runCMCommand('selectAll') },
      { sep: true },
      { label: t('menu.undo'), shortcut: 'Ctrl+Z', action: () => runCMCommand('undo') },
      { label: t('menu.redo'), shortcut: 'Ctrl+Y', action: () => runCMCommand('redo') },
      { sep: true },
      { label: t('menu.check'), shortcut: 'F5', action: runCheck },
      { label: t('menu.build'), shortcut: 'F7', action: runBuild },
      { label: t('menu.install'), shortcut: 'F8', action: runInstall },
      { sep: true },
      { label: t('menu.find'), shortcut: 'Ctrl+F', action: findInEditor },
      { label: t('menu.commandPalette'), shortcut: 'Ctrl+Shift+P', action: openPalette },
    ], x, y);
  }

  /* ------------------------------------------------------------- completion */
  function showCompletionHint(cm) {
    if (!cm || !activeTab()) return;
    const cur = cm.getCursor();
    const lineText = cm.getLine(cur.line).slice(0, cur.ch);
    const match = lineText.match(/[A-Za-z_]\w*$/);
    const prefix = match ? match[0] : '';
    const from = { line: cur.line, ch: cur.ch - prefix.length };
    const to = cur;
    CodeMirror.showHint(cm, function (editor, callback, options) {
      apiCall('complete', editor.getValue(), cur.line + 1, cur.ch).then((items) => {
        const list = (items || [])
          .filter((pair) => {
            if (!prefix) return true;
            return String(pair[0]).toLowerCase().startsWith(prefix.toLowerCase());
          })
          .map((pair) => ({
            text: pair[0],
            displayText: pair[0],
            className: 'hint-kind-' + pair[1],
          }));
        callback({ list, from, to });
      }).catch(() => callback({ list: [], from, to }));
    }, {
      async: true,
      completeSingle: false,
      alignWithWord: true,
    });
  }

  /* ------------------------------------------------------------- plugins */
  async function reloadPlugins() {
    const res = await apiCall('reload_plugins');
    if (!res || !res.ok) {
      toastError('toast.failed', res && res.error);
      return;
    }
    if (res.language) updateLanguageData(res.language);
    if (res.plugins) updatePlugins(res.plugins);
    showToast(t('menu.reloadPlugins'), { type: 'success', timeout: 2500 });
  }

  function openPluginsModal() {
    const modal = createModal(t('pluginsModal.title'), { wide: true });
    const body = modal.body;
    function renderBody() {
      body.textContent = '';
      const payload = App.plugins || {};
      if (payload.error) {
        const err = make('pre', 'modal-log', payload.error);
        body.appendChild(make('h4', '', t('pluginsModal.error')));
        body.appendChild(err);
      }
      const plugins = payload.plugins || [];
      if (!plugins.length) {
        body.appendChild(make('p', '', t('pluginsModal.noPlugins')));
      } else {
        const list = make('div', 'modal-list');
        for (const plugin of plugins) {
          const row = make('div', 'modal-list-item');
          const main = make('div', 'item-main');
          main.appendChild(make('span', 'item-title', plugin.name));
          main.appendChild(make('span', 'item-note', plugin.path + (plugin.error ? ' — ' + plugin.error : '')));
          row.appendChild(main);
          row.appendChild(make('span', 'item-key', plugin.ok ? 'OK' : '—'));
          list.appendChild(row);
        }
        body.appendChild(list);
      }
      const commands = payload.commands || [];
      if (commands.length) {
        body.appendChild(make('h4', '', t('pluginsModal.commands')));
        const list = make('div', 'modal-list');
        for (const cmd of commands) {
          const b = make('button', 'modal-list-item');
          b.type = 'button';
          const main = make('div', 'item-main');
          main.appendChild(make('span', 'item-title', cmd.name));
          if (cmd.shortcut) main.appendChild(make('span', 'item-note', cmd.shortcut));
          b.appendChild(main);
          b.addEventListener('click', () => { modal.destroy(); runPluginCommand(cmd.name); });
          list.appendChild(b);
        }
        body.appendChild(list);
      }
      const snippets = Object.keys(payload.snippets || {});
      if (snippets.length) {
        body.appendChild(make('h4', '', t('pluginsModal.snippets')));
        const list = make('div', 'modal-list');
        for (const name of snippets) {
          const b = make('button', 'modal-list-item');
          b.type = 'button';
          const main = make('div', 'item-main');
          main.appendChild(make('span', 'item-title', name));
          b.appendChild(main);
          b.addEventListener('click', () => { modal.destroy(); insertSnippet(name); });
          list.appendChild(b);
        }
        body.appendChild(list);
      }
    }
    renderBody();
    addModalButton(modal, t('pluginsModal.reload'), '', async () => {
      await reloadPlugins();
      renderBody();
    });
    addModalButton(modal, t('pluginsModal.close'), '', () => modal.destroy());
  }

  function openSnippetsModal() {
    const snippets = (App.plugins && App.plugins.snippets) || {};
    const names = Object.keys(snippets);
    const modal = createModal(t('snippetsModal.title'), { wide: true });
    if (!names.length) {
      modal.body.appendChild(make('p', '', t('snippetsModal.empty')));
    } else {
      const list = make('div', 'modal-list');
      for (const name of names) {
        const b = make('button', 'modal-list-item');
        b.type = 'button';
        const main = make('div', 'item-main');
        main.appendChild(make('span', 'item-title', name));
        const preview = String(snippets[name] || '').split('\n')[0].slice(0, 90);
        main.appendChild(make('span', 'item-note', preview));
        b.appendChild(main);
        b.addEventListener('click', () => {
          modal.destroy();
          insertSnippet(name);
        });
        list.appendChild(b);
      }
      modal.body.appendChild(list);
    }
    addModalButton(modal, t('pluginsModal.close'), '', () => modal.destroy());
  }

  function insertSnippet(name) {
    const tab = activeTab();
    if (!tab || !App.cm) { showToast(t('toast.noFile'), { type: 'warning' }); return; }
    const text = (App.plugins && App.plugins.snippets && App.plugins.snippets[name]) || '';
    if (!text) return;
    App.cm.replaceSelection(text, 'end');
    App.cm.focus();
  }

  async function runPluginCommand(name) {
    const tab = activeTab();
    if (!tab || !App.cm) {
      showToast(t('toast.noFile'), { type: 'warning' });
      return;
    }
    const doc = tab.doc;
    const cursorPos = App.cm.getCursor();
    const cursor = doc.indexFromPos(cursorPos);
    let selStart = -1, selEnd = -1;
    if (App.cm.somethingSelected()) {
      const sels = App.cm.listSelections();
      if (sels && sels.length) {
        selStart = doc.indexFromPos(sels[0].anchor);
        selEnd = doc.indexFromPos(sels[0].head);
        if (selEnd < selStart) { const tmp = selStart; selStart = selEnd; selEnd = tmp; }
      }
    }
    const text = doc.getValue();
    const res = await apiCall('run_plugin_command', name, text, tab.path || '', cursor, selStart, selEnd);
    if (!res) {
      toastError('toast.pluginFailed');
      return;
    }
    if (typeof res.text === 'string' && res.text !== text)
      if (App.activeTabId === tab.id && App.cm) {
        App.cm.replaceRange(res.text, { line: 0, ch: 0 },
          { line: App.cm.lineCount() - 1, ch: App.cm.getLine(App.cm.lineCount() - 1).length }, '+plugin');
        const pos = App.cm.posFromIndex(Math.max(0, Math.min(res.cursor || 0, res.text.length)));
        App.cm.setCursor(pos);
        App.cm.scrollIntoView(pos);
      } else {
        tab.doc.setValue(res.text);
        tab.dirty = true;
        updateTabDirty(tab);
      }
    if (res.logs && res.logs.length) {
      const output = res.logs.join('\n');
      const outView = byId('outputView');
      const existing = outView ? outView.textContent : '';
      if (outView) outView.textContent = (existing ? existing + '\n' : '') + output;
      openPanel('output');
    }
    if (res.dialogs && res.dialogs.length) {
      for (const d of res.dialogs) {
        await dialogInfo(d.title || t('app.title'), d.message || '');
      }
    }
    if (res.error) {
      await dialogInfo(t('toast.pluginFailed'), res.error);
    } else if (!res.logs || !res.logs.length) {
      if (!res.dialogs || !res.dialogs.length) {
        showToast(t('toast.pluginDone'), { type: 'success', timeout: 2500 });
      }
    }
  }

  /* ------------------------------------------------------------- command palette */
  function openPalette() {
    const commands = [];
    commands.push({ label: t('menu.newFile'), key: 'Ctrl+N', run: newUntitledFile });
    commands.push({ label: t('menu.openFile'), key: 'Ctrl+O', run: openFileDialog });
    commands.push({ label: t('menu.openFolder'), key: 'Ctrl+Shift+O', run: openFolderDialog });
    commands.push({ label: t('menu.save'), key: 'Ctrl+S', run: saveActive });
    commands.push({ label: t('menu.saveAs'), key: 'Ctrl+Shift+S', run: saveActiveAs });
    commands.push({ label: t('menu.check'), key: 'F5', run: runCheck });
    commands.push({ label: t('menu.build'), key: 'F7', run: runBuild });
    commands.push({ label: t('menu.install'), key: 'F8', run: runInstall });
    commands.push({ label: t('menu.env'), run: () => openEnvModal() });
    commands.push({ label: t('menu.theme'), run: toggleTheme });
    commands.push({ label: t('menu.language'), run: toggleLanguage });
    commands.push({ label: t('menu.reloadPlugins'), run: reloadPlugins });
    commands.push({ label: t('menu.pluginsManager'), run: openPluginsModal });
    commands.push({ label: t('menu.insertSnippet'), run: openSnippetsModal });
    for (const cmd of (App.plugins.commands || [])) {
      commands.push({ label: cmd.name, key: cmd.shortcut || '', hint: t('menu.plugins'), run: () => runPluginCommand(cmd.name) });
    }
    for (const name of Object.keys(App.plugins.snippets || {})) {
      commands.push({ label: name, hint: t('menu.insertSnippet'), run: () => insertSnippet(name) });
    }
    const modal = createModal(t('menu.commandPalette'), { wide: true, className: 'palette-modal' });
    const input = make('input', 'modal-input');
    input.type = 'text';
    input.placeholder = t('palette.placeholder');
    modal.body.appendChild(input);
    const listEl = make('div', 'modal-list palette-list');
    listEl.style.marginTop = '10px';
    modal.body.appendChild(listEl);
    const hint = make('div', 'modal-note', t('palette.hint'));
    hint.style.marginTop = '8px';
    modal.body.appendChild(hint);
    let filtered = commands.slice();
    let activeIndex = 0;
    function renderList() {
      listEl.textContent = '';
      if (!filtered.length) {
        listEl.appendChild(make('div', 'empty-note', t('palette.empty')));
        return;
      }
      filtered.forEach((cmd, index) => {
        const b = make('button', 'modal-list-item' + (index === activeIndex ? ' active' : ''));
        b.type = 'button';
        const main = make('div', 'item-main');
        main.appendChild(make('span', 'item-title', cmd.label));
        if (cmd.hint) main.appendChild(make('span', 'item-note', cmd.hint));
        b.appendChild(main);
        if (cmd.key) b.appendChild(make('span', 'item-key', cmd.key));
        b.addEventListener('mouseenter', () => { activeIndex = index; });
        b.addEventListener('click', () => {
          modal.destroy();
          try {
            const r = cmd.run();
            if (r && r.catch) r.catch((err) => console.error(err));
          } catch (err) { console.error(err); }
        });
        listEl.appendChild(b);
      });
    }
    function filterList() {
      const q = input.value.trim().toLowerCase();
      filtered = commands.filter((cmd) => {
        if (!q) return true;
        return String(cmd.label).toLowerCase().includes(q) ||
          String(cmd.key || '').toLowerCase().includes(q) ||
          String(cmd.hint || '').toLowerCase().includes(q);
      });
      activeIndex = 0;
      renderList();
    }
    input.addEventListener('input', filterList);
    input.addEventListener('keydown', (ev) => {
      if (ev.key === 'ArrowDown') {
        ev.preventDefault();
        if (filtered.length) { activeIndex = (activeIndex + 1) % filtered.length; renderList(); }
      } else if (ev.key === 'ArrowUp') {
        ev.preventDefault();
        if (filtered.length) { activeIndex = (activeIndex - 1 + filtered.length) % filtered.length; renderList(); }
      } else if (ev.key === 'Enter') {
        ev.preventDefault();
        const cmd = filtered[activeIndex];
        if (cmd) {
          modal.destroy();
          try {
            const r = cmd.run();
            if (r && r.catch) r.catch((err) => console.error(err));
          } catch (err) { console.error(err); }
        }
      }
    });
    renderList();
    setTimeout(() => { try { input.focus(); } catch (e) { /* ignore */ } }, 20);
  }

  function openExamplesModal() {
    const modal = createModal(t('examplesModal.title'), { wide: true });
    if (!App.examples.length) {
      modal.body.appendChild(make('p', '', t('examplesModal.empty')));
    } else {
      const list = make('div', 'modal-list');
      for (const ex of App.examples) {
        const b = make('button', 'modal-list-item');
        b.type = 'button';
        const main = make('div', 'item-main');
        main.appendChild(make('span', 'item-title', ex.name));
        main.appendChild(make('span', 'item-note', ex.path));
        b.appendChild(main);
        b.addEventListener('click', () => {
          modal.destroy();
          openFile(ex.path);
        });
        list.appendChild(b);
      }
      modal.body.appendChild(list);
    }
    addModalButton(modal, t('pluginsModal.close'), '', () => modal.destroy());
  }

  function showAbout() {
    const modal = createModal(t('about.title'));
    const pre = make('div', '', t('about.body').replace('1.9.0', App.version || '1.9.0'));
    pre.style.whiteSpace = 'pre-wrap';
    pre.style.userSelect = 'text';
    modal.body.appendChild(pre);
    addModalButton(modal, t('dialog.ok'), 'btn-primary', () => modal.destroy());
  }

  /* ------------------------------------------------------------- misc functions */
  async function openExternal(url) {
    const res = await apiCall('open_url', url);
    if (!res || !res.ok) toastError('toast.failed', res && res.error);
  }

  async function quitApp() {
    const tabs = App.tabs.slice();
    for (const tab of tabs) {
      if (!tab.dirty) continue;
      const choice = await dialogUnsaved(tab);
      if (choice === 'cancel') return;
      if (choice === 'save') {
        const ok = await saveTab(tab, { silent: true });
        if (!ok) return;
      }
    }
    await apiCall('quit');
  }

  function toggleSidebar() {
    const sidebar = byId('sidebar');
    const splitter = byId('sidebarSplitter');
    if (!sidebar) return;
    const collapsed = sidebar.classList.toggle('collapsed');
    if (splitter) splitter.classList.toggle('hidden', collapsed);
    if (App.cm) requestAnimationFrame(() => { try { App.cm.refresh(); } catch (e) { /* ignore */ } });
  }

  function setupResizers() {
    const root = document.documentElement;
    const sidebar = byId('sidebar');
    const sidebarSplitter = byId('sidebarSplitter');
    const panelSplitter = byId('panelSplitter');
    const panel = byId('panel');
    if (sidebarSplitter && sidebar) {
      sidebarSplitter.addEventListener('mousedown', (ev) => {
        ev.preventDefault();
        const startX = ev.clientX;
        const startWidth = sidebar.getBoundingClientRect().width;
        sidebarSplitter.classList.add('dragging');
        function move(e) {
          const width = Math.max(180, Math.min(520, startWidth + (e.clientX - startX)));
          root.style.setProperty('--sidebar-width', width + 'px');
        }
        function up() {
          document.removeEventListener('mousemove', move);
          document.removeEventListener('mouseup', up);
          sidebarSplitter.classList.remove('dragging');
          if (App.cm) App.cm.refresh();
          const width = Math.round(sidebar.getBoundingClientRect().width);
          apiCall('save_settings', { sidebarWidth: width });
        }
        document.addEventListener('mousemove', move);
        document.addEventListener('mouseup', up);
      });
    }
    if (panelSplitter && panel) {
      panelSplitter.addEventListener('mousedown', (ev) => {
        ev.preventDefault();
        const startY = ev.clientY;
        const startHeight = panel.getBoundingClientRect().height;
        panelSplitter.classList.add('dragging');
        function move(e) {
          const maxHeight = Math.max(120, window.innerHeight - 220);
          const height = Math.max(90, Math.min(maxHeight, startHeight + (startY - e.clientY)));
          root.style.setProperty('--panel-height', height + 'px');
        }
        function up() {
          document.removeEventListener('mousemove', move);
          document.removeEventListener('mouseup', up);
          panelSplitter.classList.remove('dragging');
          if (App.cm) App.cm.refresh();
          const height = Math.round(panel.getBoundingClientRect().height);
          apiCall('save_settings', { panelHeight: height });
        }
        document.addEventListener('mousemove', move);
        document.addEventListener('mouseup', up);
      });
    }
  }

  function matchShortcut(e, spec) {
    if (!spec) return false;
    const parts = String(spec).replace(/\s+/g, '').split('+').filter(Boolean);
    if (!parts.length) return false;
    const key = parts.pop();
    let ctrl = false, shift = false, alt = false, meta = false;
    for (const p of parts) {
      const x = p.toLowerCase();
      if (x === 'ctrl' || x === 'control') ctrl = true;
      else if (x === 'shift') shift = true;
      else if (x === 'alt') alt = true;
      else if (x === 'meta' || x === 'command' || x === 'cmd') meta = true;
    }
    if (e.ctrlKey !== ctrl || e.shiftKey !== shift || e.altKey !== alt || e.metaKey !== meta) return false;
    const want = key.toLowerCase();
    const got = String(e.key || '').toLowerCase();
    if (want === got) return true;
    // Tk uses Control-K / F6; be forgiving about punctuation and named keys.
    if (want === 'space' && got === ' ') return true;
    if (want === 'enter' && got === 'enter') return true;
    if (want === 'tab' && got === 'tab') return true;
    return false;
  }

  function handleGlobalKey(ev) {
    if (ev.key === 'Escape') {
      if (App.modals.length) {
        ev.preventDefault();
        ev.stopPropagation();
        App.modals[App.modals.length - 1].destroy();
        return;
      }
      if (App.contextMenu) {
        ev.preventDefault();
        ev.stopPropagation();
        closeContextMenu();
        return;
      }
      if (App.openMenu) {
        ev.preventDefault();
        ev.stopPropagation();
        closeMenus();
        return;
      }
      return;
    }
    if (App.modals.length) return;
    if (ev.defaultPrevented) return;
    if (ev.altKey && !ev.ctrlKey && !ev.metaKey) {
      // Alt-G is handled by CodeMirror's jump-to-line addon.
      return;
    }
    if (ev.key === 'F5') { ev.preventDefault(); runCheck(); return; }
    if (ev.key === 'F7') { ev.preventDefault(); runBuild(); return; }
    if (ev.key === 'F8') { ev.preventDefault(); runInstall(); return; }
    const ctrl = ev.ctrlKey || ev.metaKey;
    if (ctrl && ev.shiftKey && ev.key.toLowerCase() === 'p') {
      ev.preventDefault(); openPalette(); return;
    }
    if (ctrl && ev.shiftKey && ev.key.toLowerCase() === 'b') {
      ev.preventDefault(); runBuild(); return;
    }
    if (ctrl && ev.shiftKey && ev.key.toLowerCase() === 's') {
      ev.preventDefault(); saveActiveAs(); return;
    }
    if (ctrl && !ev.shiftKey && ev.key.toLowerCase() === 's') {
      ev.preventDefault(); saveActive(); return;
    }
    if (ctrl && !ev.shiftKey && ev.key.toLowerCase() === 'o') {
      ev.preventDefault(); openFileDialog(); return;
    }
    if (ctrl && ev.shiftKey && ev.key.toLowerCase() === 'o') {
      ev.preventDefault(); openFolderDialog(); return;
    }
    if (ctrl && !ev.shiftKey && ev.key.toLowerCase() === 'n') {
      ev.preventDefault(); newUntitledFile(); return;
    }
    if (ctrl && !ev.shiftKey && ev.key.toLowerCase() === 'w') {
      ev.preventDefault(); closeActiveTab(); return;
    }
    if (ctrl && ev.key === 'Tab') {
      ev.preventDefault();
      if (App.tabs.length) {
        const index = App.tabs.findIndex((tab) => tab.id === App.activeTabId);
        const next = App.tabs[(index + (ev.shiftKey ? -1 : 1) + App.tabs.length) % App.tabs.length];
        if (next) activateTab(next.id);
      }
      return;
    }
    if (ctrl && ev.key === ' ') {
      ev.preventDefault();
      if (App.cm) { App.cm.focus(); showCompletionHint(App.cm); }
      return;
    }
    if (ctrl && !ev.shiftKey && (ev.key === '=' || ev.key === '+')) {
      ev.preventDefault(); changeFontSize(1); return;
    }
    if (ctrl && !ev.shiftKey && ev.key === '-') {
      ev.preventDefault(); changeFontSize(-1); return;
    }
    if (ctrl && !ev.shiftKey && ev.key === '0') {
      ev.preventDefault(); resetFontSize(); return;
    }
    if (ctrl && !ev.shiftKey && ev.key.toLowerCase() === 'f') {
      ev.preventDefault(); findInEditor(); return;
    }
    if (ctrl && !ev.shiftKey && ev.key.toLowerCase() === 'h') {
      ev.preventDefault(); if (App.cm) { App.cm.focus(); App.cm.execCommand('replace'); } return;
    }
    // Plugin commands with a shortcut (Tk style: Control-K, F6, ...).
    for (const cmd of (App.plugins.commands || [])) {
      if (cmd.shortcut && matchShortcut(ev, cmd.shortcut)) {
        ev.preventDefault();
        runPluginCommand(cmd.name);
        return;
      }
    }
  }

  function setupEvents() {
    byId('btnCheck').addEventListener('click', () => runCheck());
    byId('btnBuild').addEventListener('click', () => runBuild());
    byId('btnEnv').addEventListener('click', () => openEnvModal());
    byId('btnTheme').addEventListener('click', () => toggleTheme());
    byId('btnLang').addEventListener('click', () => toggleLanguage());

    byId('welcomeOpenFolder').addEventListener('click', () => openFolderDialog());
    byId('welcomeOpenFile').addEventListener('click', () => openFileDialog());
    byId('welcomeNewFile').addEventListener('click', () => newUntitledFile());
    byId('welcomeOpenExample').addEventListener('click', () => openExamplesModal());
    byId('welcomeInstallEnv').addEventListener('click', () => openEnvModal({ autoInstall: true }));
    byId('welcomeRecheckEnv').addEventListener('click', () => refreshEnv({ silent: true }));

    byId('treeNewFile').addEventListener('click', () => {
      const folder = selectedTargetFolder();
      if (folder) createFileInFolder(folder);
      else openFolderDialog();
    });
    byId('treeNewFolder').addEventListener('click', () => {
      const folder = selectedTargetFolder();
      if (folder) createFolderInFolder(folder);
      else openFolderDialog();
    });
    byId('treeRefresh').addEventListener('click', () => {
      if (App.projectRoot) refreshTree();
      else openFolderDialog();
    });
    byId('treeCollapse').addEventListener('click', () => {
      App.expanded.clear();
      renderTree();
    });
    byId('pluginBar').addEventListener('click', () => openPluginsModal());

    byId('panelProblemsTab').addEventListener('click', () => switchPanelTab('problems'));
    byId('panelOutputTab').addEventListener('click', () => switchPanelTab('output'));
    byId('panelClear').addEventListener('click', () => clearPanel());
    byId('panelHide').addEventListener('click', () => closePanel());
    byId('panelCancel').addEventListener('click', () => cancelCurrentJob());

    document.addEventListener('mousedown', (ev) => {
      if (App.contextMenu && !App.contextMenu.contains(ev.target)) closeContextMenu();
      if (App.openMenu && !ev.target.closest('.menu-entry')) closeMenus();
    });
    document.addEventListener('keydown', handleGlobalKey, true);
    window.addEventListener('resize', () => {
      if (App.cm) App.cm.refresh();
    });
    // CodeMirror has already registered Ctrl-F etc.; our capture handler covers
    // global invocations. Allow the editor to use its own search dialog too.
    document.addEventListener('contextmenu', (ev) => {
      // 只接管编辑器、标签、文件树的右键菜单；其他地方保留原生行为。
      if (ev.defaultPrevented) return;
    });
    setupResizers();
  }

  /* ------------------------------------------------------------- boot */
  function applyBootstrapData(boot) {
    App.boot = boot;
    App.version = boot.version || '';
    App.settings = boot.settings || {};
    App.initialPath = boot.initialPath || '';
    App.allowInstall = boot.allowInstall !== false;
    App.projectRoot = boot.projectRoot || '';
    App.recentFiles = boot.recentFiles || [];
    App.recentProjects = boot.recentProjects || [];
    App.examples = boot.examples || [];
    App.plugins = boot.plugins || App.plugins;
    updateLanguageData(boot.language);
    if (App.settings.sidebarWidth) {
      document.documentElement.style.setProperty('--sidebar-width', Number(App.settings.sidebarWidth) + 'px');
    }
    if (App.settings.panelHeight) {
      document.documentElement.style.setProperty('--panel-height', Number(App.settings.panelHeight) + 'px');
    }
    if (App.settings.fontSize) App.fontSize = Number(App.settings.fontSize) || 14;
    applyFontSize(App.fontSize, { save: false });

    let savedLang = App.settings.language;
    if (savedLang !== 'zh' && savedLang !== 'en') {
      try { savedLang = localStorage.getItem('mobph.editor.language'); } catch (e) { savedLang = null; }
    }
    if (savedLang !== 'zh' && savedLang !== 'en') {
      const nav = (navigator.language || 'zh').toLowerCase();
      savedLang = nav.startsWith('zh') ? 'zh' : (nav.startsWith('en') ? 'en' : 'zh');
    }
    App.lang = savedLang;
    applyStaticI18n();

    let savedTheme = App.settings.theme;
    if (savedTheme !== 'light' && savedTheme !== 'dark') {
      savedTheme = document.documentElement.getAttribute('data-theme');
      if (savedTheme !== 'light' && savedTheme !== 'dark') savedTheme = resolveSystemTheme();
    }
    App.theme = savedTheme;
    applyTheme(App.theme, { save: false });

    App.panelOpen = !!(App.settings.panelOpen);
    switchPanelTab('output');
    buildVersionLabel();
    renderPluginBar();
    setupCodeMirror();
    setupEvents();
    renderMenubar();
    renderTabs();
    renderProblems();
    renderWelcome();
    renderEnvChip();
    renderProjectLine();
    updateStatus();
    syncWindowTitle();
    if (App.panelOpen) updatePanelLayout();
    else updatePanelLayout();
  }

  async function bootApp() {
    try {
      await waitForBridge();
      const boot = await apiCall('get_bootstrap');
      if (!boot || !boot.version) {
        throw new Error((boot && boot.error) || '无法读取 Mobph 编辑器配置');
      }
      applyBootstrapData(boot);
      hideLoading();
      if (App.projectRoot) {
        await loadProjectTree(App.projectRoot);
      } else {
        renderTree();
      }
      if (boot.initialPath && boot.initialExists && !boot.initialIsDir) {
        await openFile(boot.initialPath, { focus: false });
      }
      if (App.projectRoot) {
        renderProjectLine();
        renderWelcome();
      }
      App.panelOpen = App.tabs.length > 0 && !!App.settings.panelOpen;
      updatePanelLayout();
      if (App.tabs.length) activateTab(App.tabs[0].id, { focus: false });
      await refreshEnv({ silent: false });
      App._initialized = true;
      if (App.cm) App.cm.refresh();
    } catch (err) {
      console.error(err);
      showFatalError(err);
    }
  }

  function hideLoading() {
    document.body.classList.remove('loading');
  }

  function showFatalError(err) {
    hideLoading();
    const message = String(err && err.message ? err.message : err);
    try {
      showToast(t('app.bridgeError'), { type: 'error', text: message, timeout: 12000 });
    } catch (e) {
      // ignore
    }
    const loading = byId('loading');
    if (loading) {
      loading.style.display = 'flex';
      loading.classList.remove('hidden');
      const text = loading.querySelector('[data-i18n]');
      if (text) text.textContent = t('app.bridgeError');
    }
  }

  // Public for debugging and a possible future native close handler.
  window.MobphEditor = {
    state: App,
    t,
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bootApp);
  } else {
    bootApp();
  }
})();
