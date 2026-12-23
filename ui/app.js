/* 雲更新 - 前端逻辑
   无框架，一个状态对象 + 几个渲染函数。
   所有耗时操作都返回 task id，靠轮询 /api/tasks 拿进度。 */

const VIEWS = ['discover', 'installed', 'updates', 'winget', 'drivers', 'settings'];
const _qv = new URLSearchParams(location.search).get('view') || '';

const S = {
  view: VIEWS.includes(_qv) ? _qv : 'discover',
  q: '',
  catalog: [],
  catalogTotal: 0,
  installed: null,
  instTab: 'open',
  updates: null,
  winget: null,
  tasks: {},
  seenDone: new Set(),
  silent: true,
  busy: {},
};

const el = (id) => document.getElementById(id);

/* ---------- 基础 ---------- */

function esc(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function fmtSize(n) {
  n = Number(n) || 0;
  const u = ['B', 'KB', 'MB', 'GB'];
  let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return n.toFixed(i === 0 ? 0 : 1) + ' ' + u[i];
}

function fmtStars(n) {
  n = Number(n) || 0;
  return n >= 1000 ? (n / 1000).toFixed(n >= 10000 ? 0 : 1) + 'k' : String(n);
}

async function api(path, body) {
  const opt = body === undefined
    ? {}
    : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  const r = await fetch(path, opt);
  const j = await r.json().catch(() => ({ ok: false, error: '返回不是 JSON' }));
  if (!j.ok) throw new Error(j.error || '请求失败');
  return j;
}

function toast(msg, type = '') {
  const d = document.createElement('div');
  d.className = 'toast ' + type;
  d.textContent = msg;
  el('toasts').appendChild(d);
  setTimeout(() => d.remove(), 4200);
}

function avatarHtml(icon, name, cls = 'avatar') {
  const ch = esc((name || '?').trim().charAt(0).toUpperCase());
  if (icon && /^https?:/.test(icon)) {
    // 走后端的磁盘缓存代理，首次下载后本地直出，避免每次启动重拉 254 张头像
    const local = '/api/icon?src=' + encodeURIComponent(icon);
    return `<div class="${cls}"><img src="${esc(local)}" alt="" loading="lazy"
      decoding="async" onerror="this.parentNode.textContent='${ch}'"></div>`;
  }
  return `<div class="${cls}">${ch}</div>`;
}

function skeleton(n = 6) {
  return `<div class="grid">${'<div class="skel"></div>'.repeat(n)}</div>`;
}

/* ---------- 导航 ---------- */

document.querySelectorAll('.nav-item').forEach((b) => {
  b.addEventListener('click', () => {
    S.view = b.dataset.view;
    document.querySelectorAll('.nav-item').forEach((x) =>
      x.classList.toggle('active', x === b));
    el('search').value = '';
    S.q = '';
    try { history.replaceState(null, '', '?view=' + S.view); } catch (e) {}
    render();
  });
});

el('search').addEventListener('input', (e) => {
  S.q = e.target.value.trim();
  clearTimeout(S._st);
  S._st = setTimeout(() => {
    if (S.view === 'discover') renderDiscover();
    else if (S.view === 'installed') renderInstalled();
    else render();
  }, 220);
});

el('btn-refresh').addEventListener('click', async () => {
  try {
    const r = await api('/api/catalog/refresh', {});
    openTaskbar();
    toast('已开始刷新开源目录', 'ok');
  } catch (e) { toast(e.message, 'error'); }
});

el('btn-check').addEventListener('click', startCheck);

async function startCheck() {
  if (S.busy.check) return toast('正在检查中…');
  S.busy.check = true;
  try {
    await api('/api/updates');
    openTaskbar();
    S.view = 'updates';
    document.querySelectorAll('.nav-item').forEach((x) =>
      x.classList.toggle('active', x.dataset.view === 'updates'));
    render();
  } catch (e) { toast(e.message, 'error'); }
  finally { S.busy.check = false; }
}

/* ---------- 任务轮询 ---------- */

el('taskbar-close').addEventListener('click', () => {
  el('taskbar').classList.add('hidden');
  refreshToggle();
});
el('taskbar-toggle').addEventListener('click', openTaskbar);

function openTaskbar() {
  el('taskbar').classList.remove('hidden');
  el('taskbar-toggle').classList.add('hidden');
}

function refreshToggle() {
  const running = Object.values(S.tasks).filter((t) => t.status === 'running').length;
  const btn = el('taskbar-toggle');
  if (!running) { btn.classList.add('hidden'); return; }
  btn.classList.remove('hidden');
  el('task-count').textContent = running;
}

function setBadge(id, n) {
  const b = el(id);
  if (!b) return;
  if (n > 0) { b.textContent = n; b.style.display = ''; }
  else { b.style.display = 'none'; }
}

/* ---------- 忽略某个版本 ---------- */

async function ignoreVersion(kind, key, version, label) {
  try {
    await api('/api/ignore', { kind, id: key, version });
    if (kind === 'winget') {
      const d = wingetState();
      d.items = d.items.filter((x) => x.id !== key);
      d.ignored = (d.ignored || 0) + 1;
      setBadge('badge-winget', d.items.length);
      drawWinget();
    } else if (S.drivers) {
      S.drivers.items = (S.drivers.items || []).filter((x) => x.id !== key);
      S.drivers.ignored = (S.drivers.ignored || 0) + 1;
      setBadge('badge-drivers', S.drivers.items.length);
      drawDrivers();
    }
    const who = label ? '「' + label + '」' : '';
    toast('已忽略' + who + (version ? ' ' + version : '') + '，出新版本时会再提示', 'ok');
  } catch (e) { toast(e.message, 'error'); }
}

function syncIgnoreBtn(kind) {
  const b = el(kind === 'winget' ? 'wg-ig-btn' : 'drv-ig-btn');
  if (!b) return;
  const n = kind === 'winget'
    ? ((S.winget && S.winget.ignored) || 0)
    : ((S.drivers && S.drivers.ignored) || 0);
  b.textContent = n ? '已忽略 ' + n + ' 项' : '忽略设置';
}

async function toggleIgnoredBox(kind) {
  const box = el(kind === 'winget' ? 'wg-ig-box' : 'drv-ig-box');
  if (!box) return;
  if (box.style.display === 'block') { box.style.display = 'none'; return; }

  try {
    const j = await api('/api/ignore/list', {});
    const map = j[kind] || {};
    const keys = Object.keys(map);

    if (!keys.length) {
      box.innerHTML = '<div class="empty" style="margin-bottom:12px">还没有忽略任何条目。'
        + '点列表里的「忽略」可以把某个版本移出列表。</div>';
      box.style.display = 'block';
      return;
    }

    box.innerHTML = '<div style="margin:0 0 12px;padding:10px 14px;background:var(--panel);border-radius:8px">'
      + '<div class="sub" style="margin-bottom:8px">已忽略的版本（上游出新版本会自动放回列表）</div>'
      + '<div class="rows">' + keys.map((k) => `
        <div class="row" style="background:transparent;border:none;padding:6px 0">
          <div class="row-main">
            <h4 style="font-size:13px">${esc(k)}</h4>
            <div class="sub">忽略版本 ${esc(map[k] || '—')}</div>
          </div>
          <button class="btn ghost tiny" data-unig="${esc(k)}">恢复</button>
        </div>`).join('') + '</div></div>';
    box.style.display = 'block';

    box.querySelectorAll('[data-unig]').forEach((b) => {
      b.onclick = async () => {
        try {
          await api('/api/ignore/remove', { kind, id: b.dataset.unig });
          toast('已恢复，重新检查后会回到列表', 'ok');
          box.style.display = 'none';
          box.innerHTML = '';
          if (kind === 'winget') { S.winget = null; renderWinget(); }
          else { S.drivers = null; renderDrivers(); }
        } catch (e) { toast(e.message, 'error'); }
      };
    });
  } catch (e) { toast(e.message, 'error'); }
}

async function pollTasks() {
  try {
    const j = await api('/api/tasks');
    const list = j.tasks || [];
    S.tasks = {};
    list.forEach((t) => { S.tasks[t.id] = t; });
    renderTasks();

    if (!S.tasksReady) {
      // 页面刚打开：历史里已完成的任务只记为已知，不重放，
      // 否则上一次扫描的旧结果会把刚拿到的新数据覆盖掉。
      list.forEach((t) => { if (t.status !== 'running') S.seenDone.add(t.id); });
      S.tasksReady = true;
    } else {
      for (const t of list) {
        if (t.status !== 'running' && !S.seenDone.has(t.id)) {
          S.seenDone.add(t.id);
          onTaskFinished(t);
        }
      }
    }
    refreshToggle();
  } catch (e) { /* 服务重启中，忽略 */ }
}

function renderTasks() {
  const rows = Object.values(S.tasks)
    .sort((a, b) => b.started - a.started).slice(0, 12);
  if (!rows.length) { el('tasklist').innerHTML = '<div class="empty">暂无任务</div>'; return; }

  el('tasklist').innerHTML = rows.map((t) => {
    const pct = t.total ? Math.min(100, (t.progress / t.total) * 100)
      : (t.status === 'done' ? 100 : 12);
    const label = t.status === 'running' ? '进行中'
      : t.status === 'done' ? '完成' : '失败';
    return `<div class="task ${t.status}">
      <div class="tt"><b>${esc(t.title)}</b><i>${label}</i></div>
      <div class="msg">${esc(t.error || t.message || '')}</div>
      <div class="bar"><span style="width:${pct}%"></span></div>
    </div>`;
  }).join('');
}

function onTaskFinished(t) {
  if (t.status === 'error') {
    toast(t.title + ' 失败：' + (t.error || ''), 'error');
  } else {
    toast(t.title + ' 完成', 'ok');
  }

  if (t.kind === 'check') {
    S.updates = t.result;
    if (S.view !== 'updates') { S.view = 'updates'; syncNav(); }
    renderUpdates();
  } else if (t.kind === 'scan' || t.kind === 'refresh') {
    S.installed = null;
    loadStatus();
    if (S.view === 'installed') renderInstalled();
    if (S.view === 'discover') renderDiscover();
  } else if (t.kind === 'winget' || t.kind === 'wscan') {
    const r = t.result || {};
    S.winget = { tab: 'upgradable', items: r.items || [], loaded: true,
                 scanning: false, ignored: r.ignored || 0 };
    setBadge('badge-winget', (r.items || []).length);
    if (S.view === 'winget') renderWinget();
  } else if (t.kind === 'wdo') {
    // 升级/安装/卸载跑完了，重扫一次，列表和角标就跟着更新
    S.winget = null;
    if (S.view === 'winget') renderWinget();
  } else if (t.kind === 'drvscan') {
    const r = t.result || {};
    S.drivers = {
      items: r.items || [],
      checked: r.checked || Math.floor(Date.now() / 1000),
      scanning: false,
      error: r.error || '',
      ignored: r.ignored || 0,
    };
    setBadge('badge-drivers', (r.items || []).length);
    if (S.view === 'drivers') renderDrivers();
  } else if (t.kind === 'uninstall') {
    S.installed = null;
    S.updates = null;
    setTimeout(() => { if (S.view === 'installed') renderInstalled(); }, 1500);
  }
}

setInterval(pollTasks, 700);

function syncNav() {
  document.querySelectorAll('.nav-item').forEach((x) =>
    x.classList.toggle('active', x.dataset.view === S.view));
}

/* ---------- 视图分发 ---------- */

function render() {
  if (S.view === 'discover') return renderDiscover();
  if (S.view === 'installed') return renderInstalled();
  if (S.view === 'updates') return renderUpdates();
  if (S.view === 'winget') return renderWinget();
  if (S.view === 'drivers') return renderDrivers();
  if (S.view === 'settings') return renderSettings();
}

/* ---------- 发现 ---------- */

async function renderDiscover() {
  const v = el('view');
  if (!S.catalog.length) {
    v.innerHTML = skeleton(9);
    try {
      const j = await api('/api/catalog?limit=300' + (S.q ? '&q=' + encodeURIComponent(S.q) : ''));
      S.catalog = j.items;
      S.catalogTotal = j.total;
    } catch (e) {
      v.innerHTML = `<div class="empty"><b>目录加载失败</b>${esc(e.message)}</div>`;
      return;
    }
  } else if (S.q) {
    v.innerHTML = skeleton(6);
    try {
      const j = await api('/api/catalog?limit=300&q=' + encodeURIComponent(S.q));
      S.catalog = j.items;
    } catch (e) { toast(e.message, 'error'); }
  }

  const items = S.catalog;
  if (!items.length) {
    v.innerHTML = `<div class="empty"><b>没找到匹配的软件</b>换个关键词试试</div>`;
    return;
  }

  v.innerHTML = `
    <div class="section-head">
      <h2>开源软件</h2>
      <span>共 ${S.catalogTotal} 款，已显示 ${items.length} 款 · 安装包直达各项目 GitHub Release</span>
    </div>
    <div class="grid">${items.map(catalogCard).join('')}</div>`;

  v.querySelectorAll('[data-detail]').forEach((b) => {
    b.addEventListener('click', () => openDetail(b.dataset.detail));
  });
}

function catalogCard(it) {
  const ver = it.version ? `<span class="tag ver">${esc(it.version)}</span>` : '';
  return `<div class="card">
    <div class="card-top">
      ${avatarHtml(it.icon, it.title)}
      <div class="card-title">
        <h3 title="${esc(it.fullName)}">${esc(it.title)}</h3>
        <div class="sub">${esc(it.fullName)}</div>
      </div>
    </div>
    <div class="card-desc">${esc(it.description || '暂无简介')}</div>
    <div class="card-meta">
      <span class="tag star">★ ${fmtStars(it.stars)}</span>
      ${it.license ? `<span class="tag">${esc(it.license)}</span>` : ''}
      ${it.language ? `<span class="tag">${esc(it.language)}</span>` : ''}
      ${ver}
    </div>
    <div class="card-actions">
      <button class="btn ghost tiny" data-detail="${esc(it.fullName)}">查看详情</button>
    </div>
  </div>`;
}

/* ---------- 详情弹窗 ---------- */

async function openDetail(fullName) {
  const it = S.catalog.find((x) => x.fullName === fullName) || {};
  const m = el('modal');
  m.classList.remove('hidden');
  el('modal-card').innerHTML = `
    <div class="modal-head">
      ${avatarHtml(it.icon, it.title)}
      <div>
        <h2>${esc(it.title || fullName)}</h2>
        <div class="sub">${esc(fullName)}</div>
      </div>
      <button class="modal-close" id="m-close">×</button>
    </div>
    <div class="modal-desc">${esc(it.description || '')}</div>
    <dl class="kv">
      <dt>星标</dt><dd>★ ${fmtStars(it.stars)}</dd>
      <dt>许可证</dt><dd>${esc(it.license || '未知')}</dd>
      <dt>语言</dt><dd>${esc(it.language || '—')}</dd>
      <dt>最近提交</dt><dd>${esc((it.pushedAt || '').slice(0, 10) || '—')}</dd>
      <dt>仓库</dt><dd>${esc(it.repo || '')}</dd>
    </dl>
    <div id="m-body"><div class="empty"><span class="spin"></span> 正在获取最新版本…</div></div>`;
  el('m-close').onclick = closeModal;

  try {
    const j = await api('/api/release?repo=' + encodeURIComponent(fullName));
    renderRelease(fullName, it, j.release, j.assets, j.recommended);
  } catch (e) {
    el('m-body').innerHTML =
      `<div class="empty"><b>获取失败</b>${esc(e.message)}</div>`;
  }
}

function renderRelease(fullName, it, rel, assets, rec) {
  const chosen = rec ? rec.name : (assets[0] && assets[0].name);
  const rows = (assets || []).map((a) => `
    <div class="asset ${a.name === chosen ? 'sel' : ''}" data-asset="${esc(a.name)}">
      <span class="an">${esc(a.name)}</span>
      ${a.name === chosen ? '<span class="rec">推荐</span>' : ''}
      <span class="asz">${fmtSize(a.size)}</span>
    </div>`).join('');

  el('m-body').innerHTML = `
    <dl class="kv">
      <dt>最新版本</dt><dd><b style="color:var(--accent-2)">${esc(rel.tag)}</b></dd>
      <dt>发布时间</dt><dd>${esc((rel.published || '').slice(0, 10) || '—')}</dd>
      <dt>安装包</dt><dd>${assets.length} 个可选</dd>
    </dl>
    ${assets.length ? `<div class="asset-list" id="m-assets">${rows}</div>` : '<div class="empty">这个版本没有 .exe / .msi 安装包</div>'}
    <div class="card-actions">
      <button class="btn ghost" id="m-dl" ${assets.length ? '' : 'disabled'}>仅下载</button>
      <button class="btn primary" id="m-inst" ${assets.length ? '' : 'disabled'}>下载并安装</button>
    </div>`;

  let sel = assets.find((a) => a.name === chosen);
  el('m-body').querySelectorAll('.asset').forEach((d) => {
    d.addEventListener('click', () => {
      el('m-body').querySelectorAll('.asset').forEach((x) => x.classList.remove('sel'));
      d.classList.add('sel');
      sel = assets.find((a) => a.name === d.dataset.asset);
    });
  });

  el('m-dl').onclick = async () => {
    if (!sel) return;
    try {
      await api('/api/download', { asset: sel, title: it.title });
      openTaskbar();
      closeModal();
    } catch (e) { toast(e.message, 'error'); }
  };

  el('m-inst').onclick = async () => {
    if (!sel) return;
    try {
      await api('/api/install', { asset: sel, title: it.title, silent: S.silent });
      openTaskbar();
      closeModal();
      toast('已开始下载并安装，见右下角任务', 'ok');
    } catch (e) { toast(e.message, 'error'); }
  };
}

function closeModal() {
  el('modal').classList.add('hidden');
  el('modal-card').innerHTML = '';
}

el('modal').addEventListener('click', (e) => {
  if (e.target === el('modal')) closeModal();
});
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  if (!el('pwd').classList.contains('hidden')) { closePwd(); return; }
  closeModal();
});

/* ---------- 隐藏入口：连点品牌图标 5 次 → 密码 → 设计系统 ---------- */
/* 只是把开发者入口藏起来，不是安全边界；密码在本地明文比对。 */

const SHOWCASE_PW = '123456';

function openPwd() {
  el('pwd').classList.remove('hidden');
  el('pwd-err').hidden = true;
  const i = el('pwd-input');
  i.value = '';
  setTimeout(() => i.focus(), 30);
}

function closePwd() {
  el('pwd').classList.add('hidden');
}

function submitPwd() {
  if (el('pwd-input').value.trim() === SHOWCASE_PW) {
    closePwd();
    location.href = '/showcase';
    return;
  }
  el('pwd-err').hidden = false;
  el('pwd-input').value = '';
  el('pwd-input').focus();
}

function bindSecretEntry() {
  const mark = document.querySelector('.brand-mark');
  if (!mark) return;
  let hits = 0;
  let timer = 0;
  mark.addEventListener('click', () => {
    hits += 1;
    clearTimeout(timer);
    timer = setTimeout(() => { hits = 0; }, 900);
    if (hits >= 5) {
      hits = 0;
      clearTimeout(timer);
      openPwd();
    }
  });
  el('pwd-cancel').onclick = closePwd;
  el('pwd-ok').onclick = submitPwd;
  el('pwd').addEventListener('click', (e) => {
    if (e.target === el('pwd')) closePwd();
  });
  el('pwd-input').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') submitPwd();
  });
}

/* ---------- 已安装 ---------- */

async function renderInstalled() {
  const v = el('view');
  if (!S.installed) {
    v.innerHTML = skeleton(8);
    try {
      S.installed = await api('/api/installed');
    } catch (e) {
      v.innerHTML = `<div class="empty"><b>扫描失败</b>${esc(e.message)}</div>`;
      return;
    }
  }

  const d = S.installed;
  const kw = S.q.toLowerCase();
  const filter = (arr) => kw
    ? arr.filter((x) => (x.name + ' ' + (x.publisher || '')).toLowerCase().includes(kw))
    : arr;

  const openSrc = filter(d.open_source || []);
  const others = filter(d.others || []);

  const tab = S.instTab;
  const rows = (tab === 'open' ? openSrc : others).map((x) => rowHtml(x, tab)).join('');

  v.innerHTML = `
    <div class="section-head"><h2>已安装</h2>
      <span>共 ${(d.counts.others + d.counts.open_source)} 个程序，其中
      ${d.counts.open_source} 个对应 GitHub 开源项目</span></div>
    <div class="filter-bar">
      <div class="chip ${tab === 'open' ? 'active' : ''}" data-tab="open">开源软件 ${openSrc.length}</div>
      <div class="chip ${tab === 'other' ? 'active' : ''}" data-tab="other">其他软件 ${others.length}</div>
      <button class="btn ghost tiny" id="btn-rescan" style="margin-left:auto">重新扫描</button>
    </div>
    <div class="rows">${rows || '<div class="empty">没有匹配项</div>'}</div>`;

  v.querySelectorAll('[data-tab]').forEach((c) => {
    c.addEventListener('click', () => { S.instTab = c.dataset.tab; renderInstalled(); });
  });
  el('btn-rescan').onclick = async () => {
    S.installed = null;
    try { await api('/api/scan', {}); openTaskbar(); renderInstalled(); }
    catch (e) { toast(e.message, 'error'); }
  };
  v.querySelectorAll('[data-uninst]').forEach((b) => {
    b.addEventListener('click', () => confirmUninstall(b.dataset.uninst));
  });
}

function rowHtml(x, tab) {
  const c = x.catalog;
  const icon = c ? c.icon : '';
  const title = x.name;
  const sub = tab === 'open'
    ? `${c.fullName} · 本机 ${esc(x.version || '未知版本')}`
    : `${esc(x.publisher || '未知发布者')} · ${esc(x.version || '未知版本')}`;
  const badge = tab === 'open'
    ? `<span class="tag ok">开源</span>`
    : '';
  return `<div class="row">
    ${avatarHtml(icon, title)}
    <div class="row-main">
      <h4>${esc(title)} ${badge}</h4>
      <div class="sub">${sub}</div>
    </div>
    ${tab === 'open' ? `<button class="btn ghost tiny" data-detail="${esc(c.fullName)}">详情</button>` : ''}
    <button class="btn danger tiny" data-uninst="${esc(x.name)}">卸载</button>
  </div>`;
}

async function confirmUninstall(name) {
  const d = S.installed;
  const all = [...(d.open_source || []), ...(d.others || [])];
  const inst = all.find((x) => x.name === name);
  if (!inst) return;
  if (!confirm(`确定卸载「${name}」？\n\n将执行注册表里的卸载命令，可能需要你在安装向导里确认。`)) return;
  try {
    await api('/api/uninstall', { installed: inst, silent: S.silent });
    openTaskbar();
    toast('已发起卸载：' + name, 'ok');
  } catch (e) { toast(e.message, 'error'); }
}

// 已安装页的"详情"按钮（事件委托）
el('view').addEventListener('click', (e) => {
  const t = e.target.closest('[data-detail]');
  if (t && S.view === 'installed') openDetail(t.dataset.detail);
});

/* ---------- 更新 ---------- */

function renderUpdates() {
  const v = el('view');
  if (!S.updates) {
    const running = Object.values(S.tasks).some((t) => t.kind === 'check' && t.status === 'running');
    v.innerHTML = `<div class="empty">
      <b>${running ? '正在检查更新…' : '还没有检查过更新'}</b>
      ${running ? '<span class="spin"></span> 正在比对本机版本与 GitHub 最新 Release'
        : '点右上角「检查全部更新」开始'}
    </div>`;
    return;
  }

  const items = S.updates.items || [];
  const up = items.filter((x) => x.update_available);
  const ok = items.filter((x) => !x.update_available && !x.error);
  const bad = items.filter((x) => x.error);

  const card = (x) => {
    const c = x;
    const ver = x.update_available
      ? `<div class="ver-line"><span>${esc(c.version || '未知')}</span>
           <span class="arrow">→</span><b>${esc(c.latest)}</b></div>`
      : `<div class="ver-line"><span>已是最新 ${esc(c.version || c.latest)}</span></div>`;
    return `<div class="card ${x.update_available ? 'upgradable' : ''}">
      <div class="card-top">
        ${avatarHtml(c.icon, c.title)}
        <div class="card-title">
          <h3>${esc(c.title)}</h3>
          <div class="sub">${esc(c.repo)}</div>
        </div>
        ${x.update_available ? '<span class="tag new">有新版本</span>' : ''}
      </div>
      ${ver}
      <div class="card-meta">
        <span class="tag">本机 ${esc(c.version || '未知')}</span>
        ${x.error ? `<span class="tag">${esc(x.error)}</span>` : ''}
      </div>
      <div class="card-actions">
        ${x.update_available
          ? `<button class="btn primary tiny" data-upd="${esc(c.repo)}">更新到 ${esc(c.latest)}</button>`
          : ''}
        <button class="btn ghost tiny" data-detail2="${esc(c.repo)}">详情</button>
      </div>
    </div>`;
  };

  v.innerHTML = `
    <div class="section-head">
      <h2>更新</h2>
      <span>已检查 ${S.updates.checked} 个开源软件，${S.updates.upgradable} 个可更新</span>
    </div>
    ${up.length ? `<div class="grid">${up.map(card).join('')}</div>`
      : '<div class="empty"><b>全部都是最新版本</b>没有需要更新的开源软件</div>'}
    ${ok.length ? `<div class="section-head"><h2>已是最新</h2><span>${ok.length} 个</span></div>
      <div class="grid">${ok.map(card).join('')}</div>` : ''}
    ${bad.length ? `<div class="section-head"><h2>检查失败</h2><span>${bad.length} 个</span></div>
      <div class="grid">${bad.map(card).join('')}</div>` : ''}`;

  v.querySelectorAll('[data-upd]').forEach((b) => {
    b.addEventListener('click', () => doUpdate(b.dataset.upd));
  });
  v.querySelectorAll('[data-detail2]').forEach((b) => {
    b.addEventListener('click', () => openDetail(b.dataset.detail2));
  });
}

async function doUpdate(repo) {
  const item = (S.updates.items || []).find((x) => x.repo === repo);
  if (!item || !item.asset) return toast('没有可用的安装包', 'error');
  if (!confirm(`更新「${item.title}」\n\n${item.version} → ${item.latest}\n安装包：${item.asset.name}`
    + `\n大小：${fmtSize(item.asset.size)}\n\n${S.silent ? '静默安装' : '会弹出安装向导'}，继续？`)) return;
  try {
    await api('/api/install', {
      asset: item.asset, title: item.title, silent: S.silent, repo,
    });
    openTaskbar();
    toast('已开始更新：' + item.title, 'ok');
  } catch (e) { toast(e.message, 'error'); }
}

/* ---------- 应用升级（直接驱动 winget，不再依赖 UniGetUI） ---------- */

function wingetState() {
  if (!S.winget) S.winget = { tab: 'upgradable', items: [], loaded: false };
  return S.winget;
}

function renderWinget() {
  const v = el('view');
  const d = wingetState();

  v.innerHTML = `
    <div class="section-head">
      <h2>应用升级</h2>
      <span>直接调用本机的 winget（微软官方包管理器），不用另装工具</span>
    </div>

    <div class="filter-bar">
      <button class="btn primary tiny" id="wg-scan">检查可升级</button>
      <button class="btn ghost tiny" id="wg-all">全部升级</button>
      <input id="wg-q" placeholder="搜索并安装任意应用，例如 7zip" style="flex:1;max-width:340px;padding:8px 12px;background:var(--panel);border:1px solid var(--border);border-radius:8px;color:var(--text);font-family:inherit;outline:none">
      <button class="btn ghost tiny" id="wg-go">搜索</button>
      <button class="btn ghost tiny" id="wg-ig-btn" style="margin-left:auto">忽略设置</button>
    </div>

    <div id="wg-ig-box" style="display:none"></div>
    <div id="wg-body"></div>`;

  el('wg-scan').onclick = () => wingetScan(true);
  el('wg-all').onclick = wingetUpgradeAll;
  el('wg-go').onclick = wingetSearch;
  el('wg-ig-btn').onclick = () => toggleIgnoredBox('winget');
  el('wg-q').addEventListener('keydown', (e) => { if (e.key === 'Enter') wingetSearch(); });

  drawWinget();
  if (!d.loaded) {
    d.loaded = true;
    // 先把上次扫描的落盘结果点亮，再在后台重新查一遍
    api('/api/winget/cached', {}).then((j) => {
      if (!S.winget) return;
      const items = j.items || [];
      if (!items.length) return;
      S.winget.items = items;
      S.winget.tab = 'upgradable';
      S.winget.ignored = j.ignored || 0;
      setBadge('badge-winget', items.length);
      if (S.view === 'winget') drawWinget();
    }).catch(() => {});
    wingetScan(false);
  }
}

function drawWinget() {
  const body = el('wg-body');
  if (!body) return;
  syncIgnoreBtn('winget');
  const d = wingetState();

  if (d.scanning && !d.items.length) {
    body.innerHTML = '<div class="empty"><span class="spin"></span> 正在向 winget 查询…</div>';
    return;
  }
  if (!d.items.length) {
    body.innerHTML = '<div class="empty">' + (d.tab === 'search'
      ? '没搜到，换个关键词'
      : '没有可升级的应用。') + '</div>';
    return;
  }

  body.innerHTML = '<div class="rows">' + d.items.map((x) => {
    if (d.tab === 'search') {
      return `<div class="row">
        <div class="row-main">
          <h4>${esc(x.name)}</h4>
          <div class="sub">${esc(x.id)} · ${esc(x.version || '—')}</div>
        </div>
        <button class="btn ghost tiny" data-wg-inst="${esc(x.id)}">安装</button>
      </div>`;
    }
    return `<div class="row">
      <div class="row-main">
        <h4>${esc(x.name)}</h4>
        <div class="sub">${esc(x.id)} · ${esc(x.current)} → <b style="color:#35a0f5">${esc(x.available)}</b></div>
      </div>
      <button class="btn ghost tiny" data-wg-ig="${esc(x.id)}" data-ver="${esc(x.available)}" data-name="${esc(x.name)}">忽略</button>
      <button class="btn primary tiny" data-wg-up="${esc(x.id)}">升级</button>
    </div>`;
  }).join('') + '</div>';

  body.querySelectorAll('[data-wg-up]').forEach((b) => {
    b.onclick = () => wingetUpgrade([b.dataset.wgUp]);
  });
  body.querySelectorAll('[data-wg-ig]').forEach((b) => {
    b.onclick = () => ignoreVersion('winget', b.dataset.wgIg, b.dataset.ver, b.dataset.name);
  });
  syncIgnoreBtn('winget');
  body.querySelectorAll('[data-wg-inst]').forEach((b) => {
    b.onclick = () => wingetInstall(b.dataset.wgInst);
  });
}

async function wingetScan(showTaskbar) {
  const d = wingetState();
  d.scanning = true;
  d.loaded = true;
  drawWinget();
  if (showTaskbar) openTaskbar();
  try {
    await api('/api/winget/upgradable', {});
  } catch (e) {
    d.scanning = false;
    drawWinget();
    toast(e.message, 'error');
  }
}

async function wingetSearch() {
  const q = el('wg-q').value.trim();
  if (!q) return toast('请输入关键词', 'error');
  const d = wingetState();
  d.scanning = true;
  drawWinget();
  try {
    const j = await api('/api/winget/search', { q });
    S.winget = { tab: 'search', items: j.items || [], loaded: true, scanning: false };
    drawWinget();
  } catch (e) {
    S.winget = { tab: 'search', items: [], loaded: true, scanning: false };
    drawWinget();
    toast(e.message, 'error');
  }
}

async function wingetUpgrade(ids) {
  try {
    await api('/api/winget/upgrade', { ids });
    openTaskbar();
    toast('已开始升级 ' + ids.length + ' 个应用', 'ok');
  } catch (e) { toast(e.message, 'error'); }
}

async function wingetUpgradeAll() {
  const d = wingetState();
  const n = d.items.length;
  if (!confirm('升级全部 ' + (n || '') + ' 个可升级应用？\n\n机器级安装的包会弹 UAC 提权。')) return;
  try {
    await api('/api/winget/upgrade', { all: true });
    openTaskbar();
    toast('已开始全部升级', 'ok');
  } catch (e) { toast(e.message, 'error'); }
}

async function wingetInstall(id) {
  if (!confirm('安装「' + id + '」？')) return;
  try {
    await api('/api/winget/install', { id });
    openTaskbar();
    toast('已开始安装：' + id, 'ok');
  } catch (e) { toast(e.message, 'error'); }
}

/* ---------- 驱动更新（Windows Update） ---------- */

function renderDrivers() {
  const v = el('view');
  if (!S.drivers) S.drivers = { items: [], checked: 0 };
  const d = S.drivers;
  const when = d.checked ? new Date(d.checked * 1000).toLocaleString('zh-CN') : '还没查过';

  v.innerHTML = `
    <div class="section-head">
      <h2>驱动更新</h2>
      <span>来源是 Windows 更新，和「设置 → Windows 更新 → 高级选项 → 可选更新 → 驱动程序」同一来源</span>
    </div>

    <div class="filter-bar">
      <button class="btn primary tiny" id="drv-scan">检查驱动更新</button>
      <button class="btn ghost tiny" id="drv-all">全部安装</button>
      <span class="sub" style="align-self:center">上次检查：${esc(when)}</span>
      <button class="btn ghost tiny" id="drv-ig-btn" style="margin-left:auto">忽略设置</button>
    </div>

    <div class="empty" style="padding:10px 14px;background:var(--panel);border-radius:8px;margin-bottom:12px;text-align:left">
      装驱动要管理员权限，点「安装」会弹 UAC。装完可能要重启才生效。首次查询约 30 秒。
    </div>

    <div id="drv-ig-box" style="display:none"></div>
    <div id="drv-body"></div>
    <div id="drv-log"></div>`;

  el('drv-scan').onclick = driverScan;
  el('drv-all').onclick = driverInstallAll;
  el('drv-ig-btn').onclick = () => toggleIgnoredBox('drivers');
  drawDrivers();

  // 没查过就先读后端缓存（只读，不触发新的 Windows 更新查询）
  if (!d.loaded) {
    d.loaded = true;
    api('/api/drivers', {}).then((j) => {
      if (!S.drivers || S.drivers.scanning) return;
      if (!(j.items || []).length && !j.checked) return;
      S.drivers = { items: j.items || [], checked: j.checked || 0, loaded: true,
                    scanning: false, ignored: j.ignored || 0 };
      setBadge('badge-drivers', (j.items || []).length);
      // 整页重画：「上次检查」那句也要跟着更新，只重画列表会让它停在旧文案
      if (S.view === 'drivers') renderDrivers();
    }).catch(() => {});
  }
}

function drawDrivers() {
  const body = el('drv-body');
  if (!body) return;
  syncIgnoreBtn('drivers');
  const d = S.drivers || {};

  if (d.scanning) {
    body.innerHTML = '<div class="empty"><span class="spin"></span> 正在向 Windows 更新查询，首次约 30 秒…</div>';
    return;
  }
  if (!d.items || !d.items.length) {
    body.innerHTML = '<div class="empty">' + (d.checked ? '没有可用的驱动更新。' : '点「检查驱动更新」开始。') + '</div>';
    return;
  }

  body.innerHTML = '<div class="rows">' + d.items.map((x) => `
    <div class="row">
      <div class="row-main">
        <h4>${esc(x.title)}</h4>
        <div class="sub">${esc(x.klass || '')} · ${esc(x.vendor || '')} · ${esc(x.date || '')}${x.size ? ' · ' + fmtSize(x.size) : ''}</div>
      </div>
      <button class="btn ghost tiny" data-drv-ig="${esc(x.id)}" data-ver="${esc(x.title)}">忽略</button>
      <button class="btn primary tiny" data-drv="${esc(x.id)}">安装</button>
    </div>`).join('') + '</div>';

  body.querySelectorAll('[data-drv]').forEach((b) => {
    b.onclick = () => driverInstall([b.dataset.drv]);
  });
  body.querySelectorAll('[data-drv-ig]').forEach((b) => {
    b.onclick = () => ignoreVersion('drivers', b.dataset.drvIg, b.dataset.ver, b.dataset.ver);
  });
}

async function driverScan() {
  if (!S.drivers) S.drivers = { items: [], checked: 0 };
  S.drivers.scanning = true;
  drawDrivers();
  openTaskbar();
  try {
    await api('/api/drivers/check', { force: true });
  } catch (e) {
    S.drivers.scanning = false;
    drawDrivers();
    toast(e.message, 'error');
  }
}

async function driverInstall(ids) {
  if (!ids || !ids.length) return;
  if (!confirm('安装选中的 ' + ids.length + ' 个驱动？\n\n会弹 UAC 要管理员权限。')) return;
  try {
    const j = await api('/api/drivers/install', { ids });
    toast(j.message || '已开始安装', 'ok');
    startDriverLog();
  } catch (e) { toast(e.message, 'error'); }
}

function driverInstallAll() {
  const ids = ((S.drivers && S.drivers.items) || []).map((x) => x.id);
  if (!ids.length) return toast('没有可安装的驱动', 'error');
  driverInstall(ids);
}

let _drvLogTimer = null;
function startDriverLog() {
  const box = el('drv-log');
  if (!box) return;
  box.innerHTML = '<div class="sub" style="margin:12px 0 6px">安装日志（在管理员窗口里执行）</div>'
    + '<pre class="raw" id="drv-log-pre">正在等待管理员窗口…</pre>';
  if (_drvLogTimer) clearInterval(_drvLogTimer);
  _drvLogTimer = setInterval(async () => {
    try {
      const j = await api('/api/drivers/log', {});
      const pre = el('drv-log-pre');
      if (pre) pre.textContent = j.log || '（等待管理员窗口…）';
      const log = j.log || '';
      if (/\[OK\]/.test(log) || /\[X\]/.test(log)) {
        clearInterval(_drvLogTimer);
        _drvLogTimer = null;
      }
    } catch (e) { /* 忽略 */ }
  }, 1500);
}

/* ---------- 设置 ---------- */

function renderSettings() {
  const v = el('view');
  v.innerHTML = `
    <div class="section-head"><h2>设置</h2><span>改动立即生效</span></div>

    <div class="setting">
      <div class="si">
        <h4>静默安装</h4>
        <p>开启后安装包带静默参数运行（Inno /S、NSIS /S、MSI /qn），不弹安装向导。
        关闭则走交互界面，适合需要选安装路径的软件。</p>
      </div>
      <button class="switch ${S.silent ? 'on' : ''}" id="sw-silent"
              role="switch" aria-checked="${S.silent ? 'true' : 'false'}"
              aria-label="静默安装"></button>
    </div>

    <div class="setting">
      <div class="si">
        <h4>重新抓取开源目录</h4>
        <p>目录缓存 12 小时。想立刻拿到 getfoss.space 的最新收录，点这里强制刷新。</p>
      </div>
      <button class="btn ghost tiny" id="set-refresh">立即刷新</button>
    </div>

    <div class="setting">
      <div class="si">
        <h4>重新扫描已安装软件</h4>
        <p>从注册表重新读取程序列表，并重新匹配开源项目。</p>
      </div>
      <button class="btn ghost tiny" id="set-scan">重新扫描</button>
    </div>

    <div class="setting">
      <div class="si">
        <h4>打开下载目录</h4>
        <p>已下载的安装包保存在 data/downloads，装完可以手动清理。</p>
      </div>
      <button class="btn ghost tiny" id="set-open">打开</button>
    </div>

    <div class="setting">
      <div class="si">
        <h4>软件更新</h4>
        <p id="self-up-text">当前版本 v${window.__APP_VERSION__ || '…'}，检查一下有没有新版。</p>
      </div>
      <div style="display:flex;gap:8px;flex:0 0 auto">
        <button class="btn ghost tiny" id="set-selfcheck">检查更新</button>
        <button class="btn primary tiny" id="set-selfdl" style="display:none">下载新版</button>
      </div>
    </div>

    <div class="setting">
      <div class="si">
        <h4>关于</h4>
        <p>雲更新 v${window.__APP_VERSION__ || '…'} · 目录来自 getfoss.space，
        安装包来自各项目 GitHub Release；常规应用走 winget，驱动走 Windows 更新。
        本软件不托管任何安装包，也不上传你的任何数据。</p>
      </div>
    </div>`;

  el('sw-silent').onclick = () => {
    S.silent = !S.silent;
    el('sw-silent').classList.toggle('on', S.silent);
    el('sw-silent').setAttribute('aria-checked', S.silent ? 'true' : 'false');
    toast('静默安装：' + (S.silent ? '开启' : '关闭'));
  };
  el('set-refresh').onclick = () => el('btn-refresh').click();
  el('set-scan').onclick = async () => {
    S.installed = null;
    try { await api('/api/scan', {}); openTaskbar(); toast('已开始重新扫描', 'ok'); }
    catch (e) { toast(e.message, 'error'); }
  };
  el('set-open').onclick = async () => {
    try { await api('/api/open', {}); } catch (e) { toast(e.message, 'error'); }
  };

  el('set-selfcheck').onclick = async () => {
    const b = el('set-selfcheck');
    const label = b.textContent;
    b.disabled = true;
    b.textContent = '检查中…';
    try {
      paintSelfUpdate(await api('/api/self-update?force=1'));
    } catch (e) {
      el('self-up-text').textContent = '检查失败：' + e.message;
    } finally {
      b.disabled = false;
      b.textContent = label;
    }
  };
  el('set-selfdl').onclick = async () => {
    const u = (S.selfUpdate && S.selfUpdate.url) || '';
    if (!u) return;
    try {
      await api('/api/open-url', { url: u });
      toast('已在浏览器打开下载页', 'ok');
    } catch (e) { toast(e.message, 'error'); }
  };
}

/* ---------- 自身更新 ---------- */

function paintSelfUpdate(j) {
  if (!j) return;
  S.selfUpdate = j;
  const txt = el('self-up-text');
  const dl = el('set-selfdl');
  const badge = el('badge-self');
  if (j.has_update && badge) badge.style.display = '';

  if (!txt) return;
  if (j.error) {
    txt.textContent = '检查失败（' + j.error + '），网络不通时可以手动去 GitHub Releases 看。';
    if (dl) dl.style.display = '';
    return;
  }
  if (j.has_update) {
    txt.innerHTML = `发现新版本 <b style="color:#35a0f5">v${esc(j.latest)}</b>，当前 v${esc(j.current)}。`;
    if (dl) dl.style.display = '';
  } else {
    txt.textContent = `已是最新版本 v${esc(j.current)}。`;
    if (dl) dl.style.display = 'none';
  }
}

/* ---------- 启动 ---------- */

async function loadStatus() {
  try {
    const j = await api('/api/status');
    window.__APP_VERSION__ = j.version;
    const bv = el('brand-ver');
    if (bv && j.version) bv.textContent = 'v' + String(j.version).replace(/^v/, '');
    el('badge-catalog').textContent = j.catalog.count;
    el('badge-installed').textContent = j.installed;
    el('foot-stat').innerHTML =
      `开源目录 <b>${j.catalog.count}</b> 款<br>` +
      `已装程序 <b>${j.installed}</b> 个（开源 <b>${j.open_source}</b>）<br>` +
      `winget <b>${j.winget ? 'v' + esc((j.winget_version || '').replace(/^v/, '')) : '未检测到'}</b>`;
    const bu = el('badge-updates');
    if (S.updates) {
      bu.textContent = S.updates.upgradable || 0;
      bu.style.display = '';
    } else {
      bu.style.display = 'none';
    }
  } catch (e) {
    el('foot-stat').textContent = '后端未就绪';
  }
}

/* 作者署名：交给系统默认浏览器打开，避免 WebView 自己跳走回不来 */
function bindAuthorLink() {
  document.querySelectorAll('.author-link').forEach(a => {
    a.addEventListener('click', async (e) => {
      e.preventDefault();
      const u = a.dataset.url;
      if (!u) return;
      try {
        await api('/api/open-url', { url: u });
      } catch (err) {
        toast('打开链接失败：' + err.message, 'error');
      }
    });
  });
}

(async function boot() {
  bindAuthorLink();
  bindSecretEntry();
  await loadStatus();
  render();
  // 延迟几秒静默查一次自身更新，有新版就在侧栏「设置」上点个「新」
  setTimeout(async () => {
    try {
      const j = await api('/api/self-update');
      if (j && j.has_update) paintSelfUpdate(j);
    } catch (e) {}
  }, 5000);
})();