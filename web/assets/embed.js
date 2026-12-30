/* 组态智构 · 只读嵌入视图
 * 地址：/embed/<工程编号>?page=<页面编号>&theme=dark
 * 仅使用公开只读接口取工程，实时运行态来自 Engine 的本地仿真与写入回传。
 */
(function () {
  'use strict';
  var $ = function (sel) { return document.querySelector(sel); };
  var state = { project: null, engine: null, view: null, snap: null, pageId: null, alive: true };
  var clockTimer = null;

  function esc(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function refreshIcons(root) {
    if (!window.ZI) return;
    Array.prototype.forEach.call((root || document).querySelectorAll('[data-zi]'), function (n) {
      n.innerHTML = ZI.icon(n.dataset.zi, Number(n.dataset.size) || 16);
      n.removeAttribute('data-zi');
    });
  }

  function projectId() {
    var m = location.pathname.match(/\/(?:embed|preview)\/(pjt_[a-z0-9]+)/i);
    return m ? m[1] : '';
  }

  function tickClock() {
    var el = $('#embedClock');
    if (el) el.textContent = new Date().toLocaleTimeString('zh-CN', { hour12: false });
  }

  function fatal(title, detail) {
    var stage = $('#embedStage');
    if (stage) {
      stage.innerHTML = '<div class="embed-error">' + (window.ZI ? ZI.icon('alert', 30) : '') +
        '<h2>' + esc(title) + '</h2><p>' + esc(detail) + '</p>' +
        '<a href="/" target="_blank" rel="noopener">打开组态智构工作台</a></div>';
    }
    var live = $('#embedLive');
    if (live) { live.style.opacity = '.45'; live.querySelector('i').style.animation = 'none'; }
  }

  function iconFor(page) {
    if (page && page.icon && window.ZI && ZI.has(page.icon)) return page.icon;
    if (page.kind === 'overview') return 'grid';
    if (page.kind === 'trend') return 'trend';
    return 'flow';
  }

  function renderTabs(activeId) {
    var host = $('#embedTabs');
    if (!host) return;
    host.innerHTML = '';
    (state.project.pages || []).forEach(function (pg, i) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'embed-tab' + (pg.id === activeId ? ' active' : '');
      b.setAttribute('aria-current', pg.id === activeId ? 'page' : 'false');
      b.dataset.page = pg.id;
      b.innerHTML = '<span data-zi="' + esc(iconFor(pg)) + '" data-size="13"></span><span>' + esc(pg.name) + '</span><small>' + String(i + 1).padStart(2, '0') + '</small>';
      host.appendChild(b);
    });
    refreshIcons(host);
  }

  function showPage(pageId, updateUrl) {
    var project = state.project;
    var pages = project.pages || [];
    var page = pages.filter(function (p) { return p.id === pageId; })[0] || pages[0];
    if (!page) return;
    if (state.view) {
      try { state.view.destroy(); } catch (e) { /* ignore */ }
      state.view = null;
    }
    state.pageId = page.id;
    var stage = $('#embedStage');
    stage.innerHTML = '';
    try {
      state.view = ZRender.createPageView(stage, project, page, state.engine, { mode: 'embed' });
    } catch (err) {
      console.error('[embed render]', err);
      fatal('组态画面暂时无法显示', '渲染生成的页面时出现错误：' + err.message + '。请刷新页面重试。');
      return;
    }
    if (state.snap) {
      try { state.view.update(state.snap); } catch (e) { console.error('[embed update]', e); }
    }
    renderTabs(page.id);
    var main = $('#embedMain');
    if (main) main.scrollTop = 0;
    if (updateUrl) {
      try {
        var url = new URL(location.href);
        url.searchParams.set('page', page.id);
        history.replaceState(null, '', url.toString());
      } catch (e) { /* ignore */ }
    }
  }

  function bind() {
    var tabs = $('#embedTabs');
    if (tabs) tabs.addEventListener('click', function (e) {
      var b = e.target.closest('.embed-tab');
      if (b && b.dataset.page && b.dataset.page !== state.pageId) showPage(b.dataset.page, true);
    });
    document.addEventListener('visibilitychange', function () {
      if (!state.engine) return;
      if (document.hidden) { if (state.engine.running) state.engine.stop(); }
      else if (!state.engine.running) state.engine.start();
    });
    window.addEventListener('beforeunload', function () {
      state.alive = false;
      if (clockTimer) clearInterval(clockTimer);
      if (state.view) { try { state.view.destroy(); } catch (e) { /* ignore */ } state.view = null; }
      if (state.engine) { try { state.engine.destroy(); } catch (e) { /* ignore */ } state.engine = null; }
    });
  }

  async function boot() {
    var pid = projectId();
    if (!pid) { fatal('嵌入地址无效', '缺少工程编号。请从组态智构工作台重新生成嵌入代码。'); return; }
    var res;
    try {
      res = await fetch('/api/projects/' + encodeURIComponent(pid), { cache: 'no-store', headers: { Accept: 'application/json' } });
    } catch (e) {
      fatal('无法连接组态服务', '请确认组态智构本地服务仍在运行，然后刷新本页面。');
      return;
    }
    var data = null;
    try { data = await res.json(); } catch (e) { /* ignore */ }
    if (!res.ok || !data || !data.ok || !data.project) {
      fatal('没有找到这个组态工程', (data && data.error) || '工程可能已被删除，或嵌入地址中的工程编号有误。');
      return;
    }
    state.project = data.project;
    if (!state.project.pages || !state.project.pages.length) {
      fatal('该工程暂无可显示的页面', '请回到组态智构重新生成工程后再嵌入。');
      return;
    }
    document.title = state.project.title + ' · 组态监控';
    $('#embedTitle').textContent = state.project.title;
    var meta = [state.project.industry, '仿真数据 · 只读'].filter(Boolean).join(' · ');
    $('#embedMeta').textContent = meta;
    refreshIcons(document);
    tickClock();
    clockTimer = setInterval(tickClock, 1000);
    bind();
    state.engine = new ZRuntime.Engine(state.project, {
      onUpdate: function (snap) {
        if (!state.alive) return;
        state.snap = snap;
        if (state.view) {
          try { state.view.update(snap); } catch (e) { console.error('[embed update]', e); }
        }
      },
    });
    state.snap = state.engine.snapshot();
    var wanted = new URLSearchParams(location.search).get('page') || '';
    if (!state.project.pages.some(function (p) { return p.id === wanted; })) wanted = state.project.pages[0].id;
    showPage(wanted, false);
    state.engine.start();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
