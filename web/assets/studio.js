/* 组态智构 · 工作台前端逻辑
 * 单页应用：工程库、新建/生成、页面切换、实时运行时、点位交互、嵌入与交付。
 * 依赖：window.ZI / ZCharts / ZRuntime / ZRender（见 static 资产）
 */
(function () {
  'use strict';

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const esc = (v) => String(v == null ? '' : v).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const zi = (name, size) => ZI.icon(name, size == null ? 16 : size);
  const enc = encodeURIComponent;
  const pad2 = (n) => String(n).padStart(2, '0');

  const TYPE_CN = { monitor: '监测展示', alarm: '阈值告警', control: '控制调节', integration: '嵌入集成', reuse: '跨场景复用' };
  const KIND_CN = { overview: '总览仪表盘', scene: '组态监控画面', trend: '趋势曲线分析' };
  const SCENE_CN = { electrical: '电气一次图', process: '工艺监控图' };
  const CHECK_FAIL = '#ff8b93';

  const state = {
    view: null,
    openRequest: 0,
    projects: [],
    current: null,
    pageId: null,
    live: true,
    engine: null,
    viewObj: null,
    lastSnap: null,
    selectedWidgetId: null,
    selectedWidget: null,
    selectedDevice: null,
    inspRefs: null,
    pending: new Set(),
    inspectorDrafts: new Map(),
    draggingPid: null,
    health: null,
    samples: [],
    sampleDetails: {},
    modal: null,
    np: null,
  };

  /* ============================================================
   * 基础工具
   * ============================================================ */
  function mountStaticIcons(root) {
    (root || document).querySelectorAll('[data-zi]').forEach((n) => {
      n.innerHTML = zi(n.dataset.zi, Number(n.dataset.size) || 16);
      n.removeAttribute('data-zi');
    });
  }

  async function api(path, opts) {
    opts = opts || {};
    if((opts.method || 'GET')!=='GET' && window.ZConnection?.offline)throw new Error('本机服务尚未恢复连接，输入已保留；请先点击“重新连接”。');
    const init = { method: opts.method || 'GET', headers: Object.assign({ 'Accept': 'application/json' }, opts.body !== undefined ? { 'Content-Type': 'application/json' } : {}), cache: 'no-store' };
    if (opts.body !== undefined) init.body = typeof opts.body === 'string' ? opts.body : JSON.stringify(opts.body);
    if(typeof AbortSignal!=='undefined' && AbortSignal.timeout)init.signal=AbortSignal.timeout(45000);
    let res;
    try { res = await fetch(path, init); }
    catch (e) { window.ZConnection?.setOnline(false);throw new Error(e.name==='TimeoutError'?'请求超时，结果尚未确认。请恢复连接后核对项目，勿重复提交。':'本次请求因连接中断未完成，输入已保留。恢复连接后请核对状态再重试。'); }
    let data = null;
    try { data = await res.json(); } catch (e) { /* ignore */ }
    if (!res.ok || !data || data.ok === false) {
      let msg = (data && data.error) || ('请求失败（HTTP ' + res.status + '）');
      const details = (data && Array.isArray(data.details)) ? data.details : [];
      if (details.length) msg += '：' + details.join('；');
      const err = new Error(msg);
      err.details = details;
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function toast(msg, type) {
    const root = $('#toastRoot');
    const el = document.createElement('div');
    el.className = 'toast' + (type === 'err' ? ' err' : type === 'info' ? ' info' : '');
    el.innerHTML = zi(type === 'err' ? 'alert' : type === 'info' ? 'info' : 'check', 14) + '<span>' + esc(msg) + '</span>';
    root.appendChild(el);
    setTimeout(() => {
      el.classList.add('out');
      setTimeout(() => el.remove(), 240);
    }, 3200);
  }

  async function copyText(text, okMsg) {
    okMsg = okMsg || '已复制到剪贴板';
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        toast(okMsg);
        return true;
      }
    } catch (e) { /* fall through to execCommand fallback */ }
    try {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.left = '-9999px';
      ta.style.top = '0';
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      const ok = document.execCommand('copy');
      ta.remove();
      if (ok) { toast(okMsg); return true; }
    } catch (e) { /* ignore */ }
    toast('复制失败，请手动选择文本复制', 'err');
    return false;
  }

  function openModal(html, opts) {
    opts = opts || {};
    const initialFocus=document.activeElement;
    if (!closeModal()) return {wrap:state.modal.wrap, modal:state.modal.modal, blocked:true};
    const opener=initialFocus?.isConnected?initialFocus:document.activeElement;
    const root = $('#modalRoot');
    root.innerHTML = '<div class="modal-backdrop"><div class="modal ' + (opts.size || '') + '" role="dialog" aria-modal="true" aria-labelledby="zcModalTitle">' + html + '</div></div>';
    const wrap = root.firstElementChild;
    const modal = wrap.firstElementChild;
    state.modal = { wrap, modal, opener };
    wrap.addEventListener('mousedown', (e) => { if (e.target === wrap && !opts.static) closeModal(); });
    modal.addEventListener('click', (e) => { if (e.target.closest('[data-close]')) closeModal(); });
    if (opts.onMount) {
      try { const cleanup=opts.onMount(modal, wrap);if(typeof cleanup==='function' && state.modal?.modal===modal)state.modal.cleanup=cleanup; }
      catch (err) { console.error('[modal]', err); toast('弹窗初始化失败：' + err.message, 'err'); }
    }
    modal.addEventListener('keydown',event=>{
      if(event.key!=='Tab')return;
      const items=Array.from(modal.querySelectorAll('button,input,select,textarea,a[href],[tabindex="0"]')).filter(n=>!n.disabled && n.offsetParent!==null);
      const first=items[0],last=items[items.length-1];
      if(!first)return;
      if(event.shiftKey && document.activeElement===first){event.preventDefault();last.focus();}
      else if(!event.shiftKey && document.activeElement===last){event.preventDefault();first.focus();}
    });
    const focus=Array.from(modal.querySelectorAll('input:not([type=file]),select,textarea')).find(n=>!n.disabled && n.offsetParent!==null) || modal.querySelector('button[data-close]');
    if(focus)focus.focus({preventScroll:true});
    return { wrap, modal };
  }

  function closeModal(force) {
    if (!state.modal) return true;
    if (!force && state.modal.beforeClose && state.modal.beforeClose() === false) return false;
    if(state.modal.cleanup)state.modal.cleanup();
    const opener=state.modal.opener;
    const root = $('#modalRoot');
    if (root) root.innerHTML = '';
    if(opener?.isConnected)opener.focus({preventScroll:true});
    state.modal = null;
    state.np = null;
    return true;
  }

  function guardModal(modal, opts) {
    state.modal.isDirty=opts.dirty;
    state.modal.beforeClose=()=>{
      if(opts.busy?.()){toast('正在处理，请稍候。');return false;}
      if(!opts.dirty())return true;
      let guard=modal.querySelector('.unsaved-guard');
      if(!guard){
        guard=document.createElement('div');guard.className='unsaved-guard';guard.setAttribute('role','alert');
        guard.innerHTML='<span>有未保存的修改。关闭会放弃这些修改。</span><button type="button" class="primary-btn" data-continue-edit>继续编辑</button><button type="button" class="ghost-btn" data-discard-edit>放弃修改</button>';
        (modal.querySelector('.modal-body') || modal).prepend(guard);
        guard.querySelector('[data-continue-edit]').onclick=()=>guard.remove();
        guard.querySelector('[data-discard-edit]').onclick=()=>closeModal(true);
      }
      guard.scrollIntoView({block:'nearest'});guard.querySelector('button').focus();return false;
    };
  }

  function modalHead(eyebrow, title, desc) {
    return '<div class="modal-head"><div>' +
      '<div class="modal-eyebrow">' + zi('dot', 8) + esc(eyebrow) + '</div>' +
      '<h2 id="zcModalTitle">' + title + '</h2>' +
      '<p>' + desc + '</p>' +
      '</div><button class="modal-close" type="button" data-close aria-label="关闭">' + zi('close', 15) + '</button></div>';
  }

  function showBusy(title, sub) {
    const root = $('#modalRoot');
    root.innerHTML = '<div class="modal-backdrop"><div style="display:flex;flex-direction:column;align-items:center;gap:14px;text-align:center;padding:24px">' +
      '<div class="spinner"></div><div style="font-size:14px;font-weight:600;color:#e4f4fb">' + esc(title) + '</div>' +
      '<div style="font-size:11px;color:#7e9bb0">' + esc(sub || '') + '</div></div></div>';
    state.modal = { busy: true };
  }

  function pointById(pid) {
    return state.current ? (state.current.points || []).find((p) => p.id === pid) || null : null;
  }

  function fmtValHtml(p, v) {
    if (!p) return '--';
    const text = ZRuntime.fmt(p, v);
    if (p.kind === 'status') return esc(text);
    return esc(text) + (p.unit ? '<small>' + esc(p.unit) + '</small>' : '');
  }

  function pageKindLabel(pg) {
    if (!pg) return '';
    if (pg.kind === 'scene') return SCENE_CN[pg.scene] || '组态监控画面';
    return KIND_CN[pg.kind] || '组态页面';
  }

  function pageCountLabel(pg) {
    if (!pg) return '';
    if (pg.kind === 'scene') return (pg.widgets || []).length + ' 个对象';
    if (pg.kind === 'trend') return (pg.series || []).length + ' 条曲线';
    return (pg.kpis || []).length + ' 项指标';
  }

  function pageIcon(pg) {
    if (!pg) return 'page';
    if (pg.icon && ZI.has(pg.icon)) return pg.icon;
    if (pg.kind === 'overview') return 'grid';
    if (pg.kind === 'trend') return 'trend';
    return 'page';
  }

  function sampleIcon(s) {
    const id = String((s && s.id) || '');
    if (id.indexOf('cold') >= 0) return 'chiller';
    if (id.indexOf('building') >= 0) return 'transformer';
    return 'pump';
  }

  let clockTimer = null;
  function startClock() {
    const tick = () => {
      const el = $('#stageClock');
      if (el) el.textContent = new Date().toLocaleTimeString('zh-CN', { hour12: false });
    };
    tick();
    if (!clockTimer) clockTimer = setInterval(tick, 1000);
  }

  /* ============================================================
   * 侧栏 / 顶栏 / 引擎状态
   * ============================================================ */
  function renderEngineStatus() {
    const card = $('#engineCard');
    const dot = $('#engineDot');
    const ai = state.health && state.health.ai;
    if (!state.health) {
      $('#engineLabel').textContent = '等待本地服务';
      $('#engineVer').textContent = 'OFFLINE';
      $('#engineDesc').textContent = '未能读取服务健康状态，请确认服务已启动。';
      dot.classList.add('offline');
      card.classList.remove('tone-llm');
      return;
    }
    if (ai && ai.configured) {
      card.classList.add('tone-llm');
      dot.classList.remove('offline');
      $('#engineLabel').textContent = ai.label || '大模型增强引擎';
      $('#engineVer').textContent = (ai.model || 'LLM').toUpperCase().slice(0, 18);
      $('#engineDesc').textContent = '已配置 ' + (ai.model || '云端大模型') + ' · 大模型增强需求理解，知识规则引擎保底并完成校验。';
    } else {
      card.classList.remove('tone-llm');
      dot.classList.remove('offline');
      $('#engineLabel').textContent = '生成方式：本地规则';
      $('#engineVer').textContent = 'LOCAL';
      $('#engineDesc').textContent = '事件驱动仿真 · 内置规则与领域知识，未配置云端大模型时自动降级。';
    }
  }

  function renderProjectList() {
    const projs = state.projects || [];
    const cnt = $('#projCount');
    if (cnt) cnt.textContent = String(projs.length);
    const list = $('#projectList');
    if (!list) return;
    if (!projs.length) {
      list.innerHTML = '<div class="project-empty">暂无项目。点击“新建项目”开始。</div>';
      return;
    }
    const curId = state.view === 'studio' && state.current ? state.current.id : null;
    list.innerHTML = projs.map((p) => {
      const pages = p.pages ? p.pages.length : 0;
      const devs = p.counts ? p.counts.devices : 0;
      return '<div class="proj-item' + (p.id === curId ? ' active' : '') + '" role="button" tabindex="0" data-pid="' + esc(p.id) + '">' +
        '<div class="pi-name"><span class="pi-ico">' + zi('folder', 13) + '</span><span>' + esc(p.title || '未命名工程') + '</span></div>' +
        '<div class="pi-meta"><span>' + pages + ' 页</span><span>·</span><span>' + devs + ' 台设备</span></div>' +
        '<button class="pi-del" type="button" data-del="' + esc(p.id) + '" title="删除工程" aria-label="删除工程">' + zi('trash', 12) + '</button>' +
        '</div>';
    }).join('');
  }

  async function refreshProjects() {
    try {
      const data = await api('/api/projects');
      state.projects = data.projects || [];
    } catch (e) {
      state.projects = state.projects || [];
      toast(e.message, 'err');
    }
    renderProjectList();
    document.dispatchEvent(new CustomEvent('zc:projects'));
  }

  async function refreshSamples() {
    try {
      const data = await api('/api/samples');
      state.samples = data.samples || [];
      const c = $('#sampleCount');
      if (c) c.textContent = String(state.samples.length);
    } catch (e) { state.samples = state.samples || []; }
  }

  async function loadSampleDetail(id) {
    if (state.sampleDetails[id]) return state.sampleDetails[id];
    const data = await api('/api/samples/' + enc(id));
    state.sampleDetails[id] = data.sample;
    return data.sample;
  }

  function updateLiveUI() {
    const pill = $('#livePill');
    if (!pill) return;
    pill.classList.toggle('paused', !state.live);
    pill.innerHTML = '<span class="pulse"></span><span>' + (state.live ? '模拟运行' : '已暂停') + '</span>' +
      '<button class="live-toggle" type="button" data-live-toggle>' + zi(state.live ? 'pause' : 'play', 10) + '<span>' + (state.live ? '暂停' : '继续') + '</span></button>';
  }

  function toggleLive() {
    if (!state.engine) return;
    state.live = !state.live;
    if (state.live) state.engine.start(); else state.engine.stop();
    updateLiveUI();
  }

  function setChrome(view) {
    state.view = view;
    const inStudio = view === 'studio';
    $('#welcome').classList.toggle('hidden', view !== 'welcome');
    $('#studio').classList.toggle('hidden', !inStudio);
    ['#btnReset', '#btnExport', '#btnEmbed', '#btnReview', '#btnEvidence', '#btnDeliverable', '#simpleEdit', '#easyHome', '#livePill'].forEach((sel) => $(sel).classList.toggle('hidden', !inStudio));
    $('#btnHelp').classList.remove('hidden');
    $('#navStudio').classList.toggle('active', view === 'welcome' || view === 'studio');
    $('#navSamples').classList.remove('active');
    $('#navEmbed').classList.remove('active');
    const crumb = $('#crumbCur');
    if (crumb) crumb.textContent = inStudio && state.current ? state.current.title : (view === 'studio' ? '工作台' : '工作台');
    document.title = inStudio && state.current ? (state.current.title + ' · 组态智构') : '组态智构 · 项目工作台';
    $('#app').classList.remove('sidebar-open');
  }

  /* ============================================================
   * 欢迎页 / 打开工程 / 运行时
   * ============================================================ */
  function destroyView() {
    if (state.viewObj) {
      try { state.viewObj.destroy(); } catch (e) { /* ignore */ }
      state.viewObj = null;
    }
  }

  function destroyEngine() {
    destroyView();
    if (state.engine) {
      try { state.engine.destroy(); } catch (e) { /* ignore */ }
      state.engine = null;
    }
    state.lastSnap = null;
    state.pending.clear();
    state.draggingPid = null;
  }

  function closeInspector() {
    state.inspectorDrafts.clear();
    state.selectedWidgetId = null;
    state.selectedWidget = null;
    state.selectedDevice = null;
    state.inspRefs = null;
    state.draggingPid = null;
    const studio = $('#studio');
    if (studio) studio.classList.remove('inspecting');
    const insp = $('#inspector');
    if (insp) insp.innerHTML = '';
    if (state.viewObj && state.viewObj.select) state.viewObj.select(null);
  }

  function showWelcome() {
    state.openRequest += 1;
    destroyEngine();
    closeInspector();
    state.current = null;
    state.pageId = null;
    try { sessionStorage.removeItem('zc.currentId'); } catch (e) { /* ignore */ }
    setChrome('welcome');
    renderProjectList();
    $('#viewRoot').innerHTML = '';
    $('#pageList').innerHTML = '';
    document.dispatchEvent(new CustomEvent('zc:home'));
  }

  async function openProject(id, opts) {
    const request=++state.openRequest;
    opts = opts || {};
    let project = opts.project || null;
    if (!project) {
      try {
        const data = await api('/api/projects/' + enc(id));
        project = data.project;
      } catch (e) {
        toast(e.message, 'err');
        await refreshProjects();
        if (state.current && state.current.id === id) { showWelcome(); }
        return false;
      }
    }
    if(request!==state.openRequest)return false;
    destroyEngine();
    closeInspector();
    state.current = project;
    state.pageId = (project.pages && project.pages.length) ? project.pages[0].id : null;
    state.live = true;
    if (opts.pageId && (project.pages || []).some((pg) => pg.id === opts.pageId)) state.pageId = opts.pageId;
    try { sessionStorage.setItem('zc.currentId', project.id); } catch (e) { /* ignore */ }
    setChrome('studio');
    renderProjectList();
    renderPagesPanel();
    bootEngine(project);
    mountPage();
    updateLiveUI();
    $('#stageScroll').scrollTop = 0;
    document.dispatchEvent(new CustomEvent('zc:project', { detail: project }));
    return true;
  }

  function bootEngine(project) {
    state.engine = new ZRuntime.Engine(project, {
      onUpdate: (snap) => {
        state.lastSnap = snap;
        if (state.view === 'studio' && state.viewObj) {
          try { state.viewObj.update(snap); } catch (e) { console.error('[render update]', e); }
        }
        updateInspectorDynamic(snap);
        document.dispatchEvent(new CustomEvent('zc:live', {detail:snap}));
      },
    });
    state.lastSnap = state.engine.snapshot();
  }

  function mountPage() {
    const project = state.current;
    if (!project) return;
    if (!project.pages || !project.pages.length) {
      $('#viewRoot').innerHTML = '<div class="stage-loading">该工程没有可显示的组态页面</div>';
      return;
    }
    let page = (project.pages || []).find((pg) => pg.id === state.pageId);
    if (!page) { page = project.pages[0]; state.pageId = page.id; }
    destroyView();
    const root = $('#viewRoot');
    root.innerHTML = '';
    try {
      state.viewObj = ZRender.createPageView(root, project, page, state.engine, {
        mode: 'studio',
        onSelectWidget: (wid, w, dev) => selectWidget(wid, w, dev),
      });
    } catch (e) {
      console.error('[createPageView]', e);
      root.innerHTML = '<div class="stage-loading">页面渲染失败：' + esc(e.message) + '</div>';
      state.viewObj = null;
      return;
    }
    if (state.selectedWidgetId && state.viewObj.select) state.viewObj.select(state.selectedWidgetId);
    renderPagesPanel();
    renderStageBar(page);
    if (state.engine) {
      if (state.live && !state.engine.running) state.engine.start();
      if (!state.live && state.engine.running) state.engine.stop();
    }
  }

  function renderStageBar(page) {
    const tag = $('#stageTag');
    if (!tag) return;
    tag.innerHTML = zi('page', 13) + '<span>实时预览 · <b>' + esc(page.name) + '</b></span>';
  }

  function renderPagesPanel() {
    const project = state.current;
    if (!project) return;
    const pages = project.pages || [];
    $('#pageCount').textContent = pages.length + ' PAGES';
    $('#pageList').innerHTML = pages.map((pg, i) => {
      const on = pg.id === state.pageId;
      return '<button class="page-item' + (on ? ' active' : '') + '" type="button" data-page="' + esc(pg.id) + '">' +
        '<span class="page-num">' + pad2(i + 1) + '</span>' +
        '<span class="page-ico">' + zi(pageIcon(pg), 15) + '</span>' +
        '<span class="page-txt"><b>' + esc(pg.name) + '</b><span>' + esc(pageKindLabel(pg)) + ' · ' + esc(pageCountLabel(pg)) + '</span></span>' +
        '</button>';
    }).join('');

    const v = project.validation || {};
    const counts = { devices: (project.devices || []).length, points: (project.points || []).length, connections: (project.connections || []).length, pages: pages.length };
    const req = project.requirement || '';
    $('#infoBlock').innerHTML =
      '<div class="info-title">' + esc(project.title) + '</div>' +
      '<span class="info-tag">' + esc(project.industry || '工业监控') + '</span>' +
      '<div class="info-stats">' +
        '<div class="info-stat"><b>' + counts.devices + '</b><span>设备对象</span></div>' +
        '<div class="info-stat"><b>' + counts.points + '</b><span>数据点位</span></div>' +
        '<div class="info-stat"><b>' + counts.connections + '</b><span>拓扑连接</span></div>' +
        '<div class="info-stat"><b>' + counts.pages + '</b><span>组态页面</span></div>' +
      '</div>' +
      '<div class="req-label"><span>需求原文</span><button type="button" id="btnTraceA">生成追溯 ' + zi('arrowRight', 10) + '</button></div>' +
      '<div class="req-box">' + (req ? esc(req) : '（本工程未提供自然语言需求，页面由对象与点位表自动规划）') + '</div>' +
      '<button type="button" class="text-link" id="btnTraceB">' + zi('flow', 12) + ' 查看推理链路与复用设计</button>';

    const btn = $('#btnHealth');
    const checks = v.checks || [];
    const dots = checks.map((c) => {
      const color = c.status === 'pass' ? '#2ee6c5' : c.status === 'warn' ? '#ffc16b' : CHECK_FAIL;
      return '<i style="background:' + color + '"></i>';
    }).join('');
    const passed = checks.filter((c) => c.status === 'pass').length;
    const warned = checks.filter((c) => c.status === 'warn').length;
    const other = checks.length - passed - warned;
    btn.innerHTML =
      '<div class="health-top"><b>' + zi('shield', 12) + ' 质量体检</b><em>' + (v.score == null ? '--' : v.score) + ' 分</em></div>' +
      '<div class="health-dots">' + dots + '</div>' +
      '<small>' + checks.length + ' 项自动校验 · ' + passed + ' 项通过' + (warned ? ' · ' + warned + ' 项提示' : '') + (other ? ' · ' + other + ' 项异常' : '') + ' ›</small>';
  }

  async function switchPage(pageId) {
    if (!state.current || pageId === state.pageId) return;
    const pg = (state.current.pages || []).find((p) => p.id === pageId);
    if (!pg) return;
    closeInspector();
    state.pageId = pageId;
    mountPage();
    const sc = $('#stageScroll');
    if (sc) sc.scrollTop = 0;
    renderProjectList();
    document.dispatchEvent(new CustomEvent('zc:page', {detail:{projectId:state.current.id,pageId:state.pageId}}));
  }

  async function resetScenario() {
    if (!state.engine || !state.current) return;
    const engine=state.engine;
    try {
      await engine.reset();
      if(state.engine!==engine)return true;
      state.lastSnap = engine.snapshot();
      updateInspectorDynamic(state.lastSnap);
      state.inspectorDrafts.clear();
      if(state.engine)updateInspectorDynamic(state.engine.snapshot());
      document.dispatchEvent(new CustomEvent('zc:reset'));
      toast('仿真运行值已重置。');
      return true;
    } catch (e) { toast('重置失败：' + e.message, 'err'); return false; }
  }

  function exportProject() {
    if (!state.current) return;
    try {
      const data = JSON.stringify(Object.assign({}, state.current, { exportedAt: new Date().toISOString() }), null, 2);
      const blob = new Blob([data], { type: 'application/json;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = '组态智构-' + state.current.id + '.json';
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1500);
      toast('工程已导出：包含对象模型、页面编排与实时绑定配置');
    } catch (e) { toast('导出失败：' + e.message, 'err'); }
  }

  /* ============================================================
   * 设备检查器与点位控制
   * ============================================================ */
  function selectWidget(widgetId, w, dev) {
    if (!state.current) return;
    state.selectedWidgetId = widgetId;
    state.selectedWidget = w;
    state.selectedDevice = dev || (state.current.devices || []).find((d) => d.id === w.deviceId) || { id: w.deviceId, name: w.deviceId, type: 'generic', typeLabel: '设备' };
    if (state.viewObj && state.viewObj.select) state.viewObj.select(widgetId);
    $('#studio').classList.add('inspecting');
    renderInspector();
  }

  function setRangeVisual(el, p, val) {
    const min = Number(p.min), max = Number(p.max);
    const span = max - min;
    let pct = span > 0 ? ((Number(val) - min) / span) * 100 : 0;
    pct = Math.max(0, Math.min(100, pct));
    el.style.setProperty('--fill', pct.toFixed(1) + '%');
  }

  function rangeStep(p) {
    const span = Math.abs(Number(p.max) - Number(p.min)) || 1;
    if (span <= 2) return 0.01;
    if (p.precision >= 2) return span > 50 ? 0.5 : 0.05;
    if (p.precision === 1) return span > 20 ? 0.5 : 0.1;
    return 1;
  }

  function renderInspector() {
    state.inspectorDrafts.clear();
    const insp = $('#inspector');
    const dev = state.selectedDevice;
    const project = state.current;
    if (!insp || !dev || !project) { if (insp) insp.innerHTML = ''; state.inspRefs = null; return; }
    const pts = (project.points || []).filter((p) => p.deviceId === dev.id);
    const writable = pts.filter((p) => p.writable).slice().sort((a, b) => {
      const rank = (p) => p.kind === 'status' ? 0 : 1;
      return rank(a) - rank(b);
    });
    const icon = (dev.icon && ZI.has(dev.icon)) ? dev.icon : (ZI.has(dev.type) ? dev.type : 'generic');
    const sub = [dev.id, dev.typeLabel || dev.type || '设备', dev.group].filter(Boolean).join(' · ');
    const snap = state.lastSnap || (state.engine ? state.engine.snapshot() : { values: {} });
    const vals = snap.values || {};

    let html = '';
    html += '<div class="insp-head"><span class="insp-eyebrow">设备详情</span><button class="insp-close" type="button" id="inspClose" aria-label="关闭检查器">' + zi('close', 14) + '</button></div>';
    html += '<div class="insp-device"><div class="insp-device-ico">' + zi(icon, 22) + '</div><div><h3>' + esc(dev.name) + '</h3><p>' + esc(sub) + '</p></div></div>';
    html += '<p class="insp-desc">查看当前读数，也可以在这里调节模拟运行。</p>';

    html += '<div class="insp-section-label">调节运行<span>' + writable.length + ' 项可调节</span></div>';
    if (!writable.length) {
      html += '<div class="insp-nolive">' + zi('shield', 14) + '<span>这台设备只展示读数，无需操作。</span></div>';
    } else {
      html += '<div class="insp-card">';
      writable.forEach((p) => {
        const val = Number(vals[p.id]);
        const pid = esc(p.id);
        if (p.kind === 'status') {
          const on = val >= 0.5;
          html += '<div class="ctrl-row"><div class="ctrl-line">' +
            '<div><div class="ctrl-name">' + esc(p.name) + '</div><div class="ctrl-pid">' + pid + ' · 可写状态点</div></div>' +
            '<span class="ctrl-state-text" data-state="' + pid + '">' + esc(ZRuntime.stateText(p, val)) + '</span>' +
            '<button type="button" class="toggle' + (on ? ' on' : '') + '" data-toggle="' + pid + '" role="switch" aria-checked="' + (on ? 'true' : 'false') + '" aria-label="' + esc(p.name) + '"></button>' +
            '</div></div>';
        } else {
          const min = Number(p.min), max = Number(p.max), step = rangeStep(p);
          const unit = esc(p.unit || '');
          html += '<div class="ctrl-row">' +
            '<div class="ctrl-line"><div><div class="ctrl-name">' + esc(p.name) + '</div><div class="ctrl-pid">' + pid + ' · 可写设定点</div></div>' +
            '<span class="ctrl-value" data-val="' + pid + '">' + fmtValHtml(p, val) + '</span></div>' +
            '<div class="ctrl-slider-row"><input type="range" class="ctrl-range" data-range="' + pid + '" min="' + min + '" max="' + max + '" step="' + step + '" value="' + (isFinite(val) ? val : min) + '" style="--fill:50%" aria-label="' + esc(p.name) + '"></div>' +
            '<div class="ctrl-minmax"><span>' + min + ' ' + unit + '</span><span>' + max + ' ' + unit + '</span></div>' +
            '<div class="inspector-command-row"><span data-inspector-message="' + pid + '"></span><button class="primary-btn" type="button" data-inspector-apply="' + pid + '" disabled>应用</button><button class="ghost-btn" type="button" data-inspector-cancel="' + pid + '" disabled>取消</button></div>' +
            '</div>';
        }
      });
      html += '</div>';
      const hasFreq = writable.some((p) => /\.FREQ$/.test(p.id) || /频率/.test(p.name));
      if (hasFreq) {
        html += '<div class="ctrl-hint">' + zi('info', 12) + ' 调整后点击“应用”。频率设置不会自动启动或停止设备。</div>';
      } else {
        html += '<div class="ctrl-hint">' + zi('info', 12) + ' 点击开关，观察设备启停后的模拟效果。</div>';
      }
    }

    html += '<div class="insp-section-label">当前读数<span>' + pts.length + ' 项</span></div>';
    html += '<div class="insp-card subtle">';
    if (!pts.length) {
      html += '<div class="insp-nolive">' + zi('info', 13) + '<span>该设备尚未配置数据点位，画面上会标记为“未配置数据点位”。</span></div>';
    } else {
      pts.forEach((p) => {
        const kind = p.kind === 'measure' ? '测量' : p.kind === 'status' ? '状态' : p.kind === 'setpoint' ? '设定' : p.kind === 'control' ? '控制' : p.kind;
        html += '<div class="pt-row"><div class="pt-name" title="' + esc(p.name + ' · ' + p.id) + '">' + esc(p.name) + '<span class="pt-id">' + esc(p.id) + '</span></div>' +
          '<span class="pt-val" data-ptpid="' + esc(p.id) + '">' + fmtValHtml(p, vals[p.id]) + '<span class="pt-kind">' + esc(kind) + '</span></span></div>';
      });
    }
    html += '</div>';
    html += '<button type="button" class="ghost-btn insp-foot-btn" id="inspTrace">' + zi('flow', 13) + '高级：查看数据来源</button>';
    insp.innerHTML = html;

    const refs = { controls: new Map(), pts: new Map() };
    writable.forEach((p) => {
      const r = insp.querySelector('[data-toggle="' + cssEsc(p.id) + '"]');
      if (r) refs.controls.set(p.id, { type: 'status', p, el: r, stateEl: insp.querySelector('[data-state="' + cssEsc(p.id) + '"]') });
      const sl = insp.querySelector('input[data-range="' + cssEsc(p.id) + '"]');
      if (sl) refs.controls.set(p.id, { type: 'range', p, el: sl, valueEl: insp.querySelector('[data-val="' + cssEsc(p.id) + '"]') });
    });
    pts.forEach((p) => {
      const row = insp.querySelector('[data-ptpid="' + cssEsc(p.id) + '"]');
      if (row) refs.pts.set(p.id, { p, el: row });
    });
    state.inspRefs = refs;
    updateInspectorDynamic(snap);
  }

  function cssEsc(v) {
    if (window.CSS && CSS.escape) return CSS.escape(String(v));
    return String(v).replace(/["\\]/g, '\\$&');
  }

  function updateInspectorDynamic(snap) {
    const refs = state.inspRefs;
    if (!refs || !snap) return;
    const vals = snap.values || {};
    refs.controls.forEach((ref, pid) => {
      const val = Number(vals[pid]);
      const p = ref.p;
      if (ref.type === 'status') {
        const on = val >= 0.5;
        ref.el.classList.toggle('on', on);
        ref.el.setAttribute('aria-checked', on ? 'true' : 'false');
        ref.el.disabled = state.pending.has(pid);
        if (ref.stateEl) ref.stateEl.textContent = ZRuntime.stateText(p, val);
      } else {
        const dragging = state.draggingPid === pid || state.inspectorDrafts.has(pid);
        if (!dragging && isFinite(val)) ref.el.value = String(val);
        const shown = dragging ? Number(ref.el.value) : val;
        setRangeVisual(ref.el, p, shown);
        if (ref.valueEl) ref.valueEl.innerHTML = fmtValHtml(p, shown);
        ref.el.disabled = state.pending.has(pid);
        const draft=state.inspectorDrafts.get(pid),changed=draft!==undefined && Math.abs(draft-val)>.0001;
        const apply=$('[data-inspector-apply="'+cssEsc(pid)+'"]', $('#inspector'));
        const cancel=$('[data-inspector-cancel="'+cssEsc(pid)+'"]', $('#inspector'));
        const message=$('[data-inspector-message="'+cssEsc(pid)+'"]', $('#inspector'));
        if(apply)apply.disabled=state.pending.has(pid) || !changed;
        if(cancel)cancel.disabled=state.pending.has(pid) || draft===undefined;
        if(message)message.textContent=state.pending.has(pid)?'正在应用…':changed?'尚未应用':'';
      }
    });
    refs.pts.forEach((ref, pid) => {
      const p = ref.p;
      // pt-val 内包含 pt-kind 子标签，只替换前面的值部分
      const kind = p.kind === 'measure' ? '测量' : p.kind === 'status' ? '状态' : p.kind === 'setpoint' ? '设定' : p.kind === 'control' ? '控制' : p.kind;
      ref.el.innerHTML = fmtValHtml(p, vals[pid]) + '<span class="pt-kind">' + esc(kind) + '</span>';
    });
  }

  async function applyControl(pid, value) {
    if (!state.engine || state.pending.has(pid)) return;
    const p = pointById(pid);
    if (!p) return;
    const engine=state.engine;
    state.pending.add(pid);
    updateInspectorDynamic(state.lastSnap || state.engine.snapshot());
    try {
      const updates = await engine.setPoint(pid, value);
      if(state.engine!==engine)return false;
      if (p.kind === 'status') {
        const applied = updates && updates[pid] !== undefined ? updates[pid] : value;
        toast('已调整「' + p.name + '」→ ' + ZRuntime.stateText(p, applied));
      }
      return true;
    } catch (e) {
      toast('写入失败：' + e.message, 'err');
      return false;
    } finally {
      if (state.engine===engine) {
        state.pending.delete(pid);
        state.lastSnap = state.engine.snapshot();
        updateInspectorDynamic(state.lastSnap);
      }
    }
  }

  /* 事件委托（绑定一次，检查器内容动态生成） */
  function onInspectorClick(e) {
    if (e.target.closest('#inspClose')) { closeInspector(); return; }
    const apply=e.target.closest('[data-inspector-apply]');
    if(apply){const pid=apply.dataset.inspectorApply;if(state.inspectorDrafts.has(pid))applyControl(pid,state.inspectorDrafts.get(pid)).then(ok=>{if(ok)state.inspectorDrafts.delete(pid);if(state.engine)updateInspectorDynamic(state.engine.snapshot());});return;}
    const cancel=e.target.closest('[data-inspector-cancel]');
    if(cancel){state.inspectorDrafts.delete(cancel.dataset.inspectorCancel);state.draggingPid=null;if(state.engine)updateInspectorDynamic(state.engine.snapshot());return;}

    const tg = e.target.closest('[data-toggle]');
    if (tg && state.inspRefs) {
      const pid = tg.dataset.toggle;
      const ref = state.inspRefs.controls.get(pid);
      if (!ref) return;
      const cur = state.lastSnap && state.lastSnap.values ? Number(state.lastSnap.values[pid]) : Number(ref.el.classList.contains('on'));
      const next = cur >= 0.5 ? 0 : 1;
      ref.el.classList.toggle('on', next === 1);
      ref.el.setAttribute('aria-checked', next === 1 ? 'true' : 'false');
      applyControl(pid, next);
      return;
    }
    if (e.target.closest('#inspTrace')) { openTraceModal(); }
  }

  function onInspectorInput(e) {
    const el = e.target.closest ? e.target.closest('input[data-range]') : null;
    if (!el || !state.inspRefs) return;
    const pid = el.dataset.range;
    const ref = state.inspRefs.controls.get(pid);
    if (!ref) return;
    state.draggingPid = pid;
    const v = Number(el.value);
    setRangeVisual(el, ref.p, v);
    if (ref.valueEl) ref.valueEl.innerHTML = fmtValHtml(ref.p, v);
    state.inspectorDrafts.set(pid,v);
    if(state.engine)updateInspectorDynamic(state.engine.snapshot());
  }

  function onInspectorChange(e) {
    const el = e.target.closest ? e.target.closest('input[data-range]') : null;
    if (!el) return;
    const pid = el.dataset.range;
    state.draggingPid = null;
    state.inspectorDrafts.set(pid,Number(el.value));
    if(state.engine)updateInspectorDynamic(state.engine.snapshot());
  }

  /* 占位：后续分节在同文件内继续实现 */
  /* ============================================================
   * 生成追溯 / 质量体检
   * ============================================================ */
  function openTraceModal() {
    if (!state.current) return;
    const p = state.current;
    const trace = p.trace || [];
    const reqs = p.requirementItems || [];
    const reuse = p.reuse || {};
    const traceHtml = trace.map((t, i) => (
      '<div class="trace-item">' +
        '<span class="trace-tag">' + pad2(i + 1) + ' · ' + esc(t.tag || 'STEP') + '</span>' +
        '<div class="trace-title">' + esc(t.title || '') + '</div>' +
        '<div class="trace-detail">' + esc(t.detail || '') + '</div>' +
        '<span class="trace-ms">' + Number(t.ms || 0).toFixed(2) + ' ms</span>' +
      '</div>'
    )).join('');
    const reqHtml = reqs.length ? reqs.map((r) => (
      '<div class="req-item"><b>' + esc(r.id) + '</b><span class="req-type">' + esc(TYPE_CN[r.type] || r.type || '需求') + '</span>' +
      '<span>' + esc(r.text) + '</span>' +
      (r.targets && r.targets.length ? '<span style="display:block;width:100%;opacity:.62;font-size:11px;margin-top:3px">映射页面：' + esc(r.targets.join(' / ')) + '</span>' : '') +
      '</div>'
    )).join('') : '<div class="reuse-note">本工程未提供需求原文，因此未生成逐条需求映射。</div>';
    const modules = reuse.modules || [];
    const assets = reuse.scenarioAssets || [];
    const moduleHtml = modules.map((m, i) => (
      '<div class="trace-item trace-item-plain">' +
        '<div class="trace-title"><span class="trace-tag">M' + (i + 1) + '</span>' + esc(m.name || '') + '</div>' +
        '<div class="trace-detail">' + esc(m.desc || '') + '</div>' +
      '</div>'
    )).join('');
    const assetHtml = assets.map((a) => {
      const t = typeof a === 'string' ? a : (a.name || a.title || a.text || JSON.stringify(a));
      const d = (typeof a === 'object' && a && (a.desc || a.description)) ? '<div class="trace-detail">' + esc(a.desc || a.description) + '</div>' : '';
      return '<div class="trace-item trace-item-plain"><div class="trace-title">' + esc(t) + '</div>' + d + '</div>';
    }).join('');
    let html = modalHead('GENERATION TRACE', '生成追溯与可复用设计',
      '每一次生成都保留推理步骤、需求映射与复用资产说明。此处展示「' + esc(p.title) + '」的配置来源，总耗时 ' + Number(p.traceTotalMs || 0).toFixed(2) + ' ms。');
    html += '<div class="modal-body">';
    html += '<div class="section-title">推理链路</div><div class="trace-list">' + (traceHtml || '<div class="reuse-note">暂无推理记录</div>') + '</div>';
    html += '<div class="section-title">需求 → 工程映射</div><div class="req-list">' + reqHtml + '</div>';
    html += '<div class="section-title">跨场景复用资产</div><div class="trace-list">' + (moduleHtml || '<div class="reuse-note">暂无复用模块信息</div>') + '</div>';
    if (assetHtml) html += '<div class="trace-list" style="margin-top:8px">' + assetHtml + '</div>';
    if (reuse.note) html += '<div class="reuse-note">' + zi('shield', 13) + '<span>' + esc(reuse.note) + '</span></div>';
    html += '</div><div class="modal-foot"><span class="foot-note">' + zi('shield', 12) + ' 可追溯性：页面、点位绑定与需求映射均由同一对象模型派生</span><span class="spacer"></span><button type="button" class="ghost-btn" data-close>关闭</button></div>';
    openModal(html, { size: 'medium' });
  }

  function openHealthModal() {
    if (!state.current) return;
    const p = state.current;
    const v = p.validation || {};
    const m = v.metrics || {};
    const checks = v.checks || [];
    const score = Math.max(0, Math.min(100, Number(v.score) || 0));
    const passed = checks.filter((c) => c.status === 'pass').length;
    const r = 52;
    const circ = 2 * Math.PI * r;
    const ringColor = score >= 95 ? '#2ee6c5' : score >= 80 ? '#ffc16b' : '#ff8b93';
    const pct = (x) => (x == null ? '--' : (Number(x).toFixed(1).replace(/\.0$/, '')) + '%');
    const cells = [
      ['设备覆盖', pct(m.deviceCoverage), (m.devicesOnPages == null ? '--' : m.devicesOnPages) + ' / ' + (m.deviceCount == null ? '--' : m.deviceCount) + ' 台进入画面'],
      ['点位绑定', pct(m.pointBindingRate), (m.boundPoints == null ? '--' : m.boundPoints) + ' / ' + (m.pointCount == null ? '--' : m.pointCount) + ' 个已挂载'],
      ['连接映射', pct(m.connectionMappingRate), (m.connectionCount == null ? '--' : m.connectionCount) + ' 条拓扑连接'],
      ['自动页面', String(m.pageCount == null ? '--' : m.pageCount), '总览 / 组态 / 趋势'],
      ['告警规则', String(m.alarmCount == null ? '--' : m.alarmCount), '按阈值自动编译'],
      ['当前读数', String(m.pointCount == null ? '--' : m.pointCount), '每 1 秒仿真刷新'],
    ];
    const cellsHtml = cells.map((c) => '<div class="metric-cell"><b>' + esc(c[1]) + '</b><span>' + esc(c[0]) + '</span><i style="display:block;height:1px"></i><small style="display:block;opacity:.56;font-size:10px;margin-top:3px">' + esc(c[2]) + '</small></div>').join('');
    const checkHtml = checks.map((c) => {
      const ok = c.status === 'pass';
      return '<div class="check-row' + (ok ? '' : ' warn') + '">' +
        '<span class="check-ico">' + zi(ok ? 'check' : 'alert', 13) + '</span>' +
        '<div class="check-body"><b>' + esc(c.name || c.id) + '</b><span>' + esc(c.detail || '') + '</span></div>' +
        '<span style="margin-left:auto;font-size:10px;letter-spacing:.08em;color:' + (ok ? '#2ee6c5' : '#ffc16b') + ';white-space:nowrap">' + (ok ? 'PASS' : '注意') + '</span>' +
      '</div>';
    }).join('');
    const warns = (p.warnings || []).filter(Boolean);
    const warnHtml = warns.length
      ? '<div class="eval-note" style="border-color:rgba(255,193,107,.28);color:#ffd8a0">' + zi('alert', 13) + '<span>输入提示：' + esc(warns.join('；')) + '</span></div>'
      : '';
    const html = modalHead('CONFIG QUALITY', '组态质量体检',
      '规则引擎对对象模型、页面覆盖、拓扑连接、点位绑定、告警编译与发布能力逐项检查，结果可回查到生成配置。') +
      '<div class="modal-body">' +
        '<div class="score-hero">' +
          '<div class="score-ring"><svg viewBox="0 0 120 120"><circle cx="60" cy="60" r="' + r + '" fill="none" stroke="rgba(110,180,220,.14)" stroke-width="8"></circle>' +
            '<circle cx="60" cy="60" r="' + r + '" fill="none" stroke="' + ringColor + '" stroke-width="8" stroke-linecap="round" stroke-dasharray="' + circ.toFixed(2) + '" stroke-dashoffset="' + (circ * (1 - score / 100)).toFixed(2) + '" transform="rotate(-90 60 60)"></circle></svg>' +
            '<b>' + score + '</b></div>' +
          '<div class="score-copy"><h3>工程配置通过 ' + passed + ' / ' + checks.length + ' 项校验</h3>' +
            '<p>校验对象为刚生成的配置：' + String(m.deviceCount == null ? '--' : m.deviceCount) + ' 台设备、' + String(m.pointCount == null ? '--' : m.pointCount) + ' 个点位、' + String(m.connectionCount == null ? '--' : m.connectionCount) + ' 条连接，自动编排 ' + String(m.pageCount == null ? '--' : m.pageCount) + ' 个页面。' +
            '评分反映结构完整性；画面美观度、工程适用性仍需人工评审。</p></div>' +
        '</div>' +
        '<div class="metric-grid">' + cellsHtml + '</div>' +
        '<div class="section-title">逐项校验</div><div class="check-list">' + checkHtml + '</div>' +
        warnHtml +
        '<div class="eval-note">' + zi('info', 13) + '<span>' + esc(v.evalNote || '以上为系统基于规则的自动检查结果，不能替代专家评审。') + '</span></div>' +
      '</div>' +
      '<div class="modal-foot"><span class="foot-note">' + zi('shield', 12) + ' 自动校验由生成引擎在页面编排后立即执行</span><span class="spacer"></span><button type="button" class="ghost-btn" data-close>关闭</button></div>';
    openModal(html, { size: 'medium' });
  }

  /* ============================================================
   * 帮助
   * ============================================================ */
  function openHelpModal() {
    const steps = [
      ['输入', '准备自然语言需求原文与设备 / 连接 / 点位三张对象表；也可以直接从示例场景开始，所有字段都可修改。'],
      ['理解与建模', '解析需求中的监测、告警、控制与复用意图，对设备字段做类型归一化，识别可写设定点与状态点。'],
      ['生成与编排', '依据对象类型与上下游关系规划总览仪表盘、一次图 / 工艺图、趋势页，自动排版并完成点位数据绑定。'],
      ['运行与交互', '打开实时预览：仿真引擎每秒刷新数据；点击画面中的设备可在右侧检查器开关、设定并观察工艺参数联动。'],
      ['校验与交付', '质量体检给出逐项校验；支持暂停 / 复位 / 导出工程 JSON，以及把页面只读嵌入到其他 Web 应用。'],
    ];
    const stepHtml = steps.map((s, i) => (
      '<div class="trace-item"><span class="trace-tag">STEP ' + (i + 1) + '</span><div class="trace-title">' + esc(s[0]) + '</div><div class="trace-detail">' + esc(s[1]) + '</div></div>'
    )).join('');
    const example = [
      '设备对象  {"id":"P01","name":"1# 给水泵","type":"pump","area":"泵房"}',
      '拓扑连接  {"from":"BUS01","to":"VFD01","label":"母线供电"}',
      '数据点位  {"id":"P01.RUN","deviceId":"P01","name":"运行状态","kind":"status","writable":true,"init":1}',
      '',
      '可写数值点需提供范围：{"id":"P01.FREQ","deviceId":"P01","name":"频率","kind":"setpoint","unit":"Hz","min":0,"max":50,"writable":true,"init":45}',
    ].join('\n');
    const html = modalHead('', '使用说明',
      '组态智构面向工业监控组态工程生成：输入需求与对象表，自动产出设备模型、页面编排、可视化预览与实时数据绑定。') +
      '<div class="modal-body">' +
        '<div class="trace-list">' + stepHtml + '</div>' +
        '<div class="section-title">输入约定（JSON 数组）</div>' +
        '<div class="schema-hint"><code>devices</code> 设备对象 · <code>connections</code> 拓扑连接 · <code>points</code> 数据点位。设备字段至少包含 <code>id / name / type</code>；点位至少包含 <code>id / deviceId / name / kind</code>。' +
        '未知设备类型会按通用对象处理并给出提示，而不是直接丢弃。</div>' +
        '<div class="code-block"><pre>' + esc(example) + '</pre></div>' +
        '<div class="section-title">操作提示</div>' +
        '<div class="reuse-note">' + zi('info', 13) + '<span>点击设备查看详情；配置修改后保存，频率调整后应用；<b>Esc</b> 关闭弹窗或设备详情。在左侧“模型接口设置”添加接口，在新建窗口选择生成方式。Key 仅保存在本机配置文件，未配置接口时使用本地规则。</span></div>' +
      '</div>' +
      '<div class="modal-foot"><span class="foot-note">' + zi('sparkles', 12) + ' 需求原文 + 对象表 → 可运行组态工程</span><span class="spacer"></span><button type="button" class="ghost-btn" data-close>关闭</button><button type="button" class="primary-btn" data-open-samples>' + zi('grid', 13) + ' 载入示例场景</button></div>';
    openModal(html, { size: 'medium' });
  }

  /* ============================================================
   * 示例库
   * ============================================================ */
  async function openSamplesModal() {
    showBusy('正在载入示例场景…', '三个行业案例由同一生成引擎直接复用');
    try { await refreshSamples(); }
    catch (e) { closeModal(); toast(e.message, 'err'); return; }
    if (!state.samples.length) { closeModal(); toast('示例数据尚未准备', 'err'); return; }
    const cards = state.samples.map((s) => {
      const c = s.counts || {};
      return '<article class="sample-card">' +
        '<div class="sc-top"><div class="sc-ico">' + zi(sampleIcon(s), 22) + '</div><span class="sc-industry">' + esc(s.industry || '工业监控') + '</span></div>' +
        '<h3>' + esc(s.name) + '</h3>' +
        '<div class="sc-tag">' + esc(s.tagline || '') + '</div>' +
        '<p class="sc-sum">' + esc(s.summary || '') + '</p>' +
        '<div class="sc-stats">' +
          '<span><b>' + (c.devices == null ? '--' : c.devices) + '</b> 设备对象</span>' +
          '<span><b>' + (c.points == null ? '--' : c.points) + '</b> 数据点位</span>' +
          '<span><b>' + (c.connections == null ? '--' : c.connections) + '</b> 拓扑连接</span>' +
        '</div>' +
        '<div class="sc-req"><div class="sc-req-label">需求原文</div><p>' + esc(s.requirement || '') + '</p></div>' +
        '<div style="display:flex;gap:8px;flex-wrap:wrap">' +
          '<button type="button" class="primary-btn" data-use-sample="' + esc(s.id) + '">' + zi('sparkles', 13) + ' 生成并打开</button>' +
          '<button type="button" class="ghost-btn" data-view-sample="' + esc(s.id) + '">' + zi('code', 13) + ' 查看输入</button>' +
        '</div>' +
      '</article>';
    }).join('');
    const html = modalHead('SCENARIO LIBRARY', '示例场景',
      '三个行业案例分别覆盖流程工业、暖通冷源与建筑配电。它们共用同一套对象模型与生成引擎，仅输入不同的设备、连接与点位表。') +
      '<div class="modal-body"><div class="sample-grid">' + cards + '</div>' +
      '<div class="foot-note" style="margin-top:14px">' + zi('shield', 12) + ' 示例数据为团队自建的演示数据，用于验证同一方案在不同工程场景下的复用能力；不接入真实设备。</div></div>' +
      '<div class="modal-foot"><span class="spacer"></span><button type="button" class="ghost-btn" data-close>关闭</button></div>';
    openModal(html, { size: 'medium' });
  }

  async function generateFromSample(id) {
    return openNewProject(id);
  }

  async function openSampleInput(id) {
    let s;
    try { s = await loadSampleDetail(id); }
    catch (e) { toast(e.message, 'err'); return; }
    const raw = JSON.stringify({ name: s.name, requirement: s.requirement, devices: s.devices, connections: s.connections, points: s.points }, null, 2);
    const html = modalHead('INPUT DATA', esc(s.name) + ' · 输入数据',
      '以下为该案例的原始输入。生成过程不依赖任何预置画面或固定答案。') +
      '<div class="modal-body">' +
        '<div class="sc-req" style="margin-top:0"><div class="sc-req-label">需求原文</div><p style="-webkit-line-clamp:unset">' + esc(s.requirement) + '</p></div>' +
        '<div class="field-label-row" style="margin-top:12px"><span class="field-label">对象表原始 JSON</span></div>' +
        '<div class="code-block"><pre id="sampleInputJson" style="max-height:300px;overflow:auto">' + esc(raw) + '</pre>' +
          '<button type="button" id="copySampleInput">' + zi('copy', 12) + ' 复制</button></div>' +
      '</div>' +
      '<div class="modal-foot"><span class="foot-note">' + zi('info', 12) + ' 三张对象表均可在新建工程中继续修改</span><span class="spacer"></span>' +
        '<button type="button" class="ghost-btn" data-close>关闭</button>' +
        '<button type="button" class="primary-btn" data-use-sample="' + esc(s.id) + '">' + zi('sparkles', 13) + ' 用此输入生成</button></div>';
    openModal(html, { size: 'medium', onMount: (modal) => {
      const btn = modal.querySelector('#copySampleInput');
      if (btn) btn.addEventListener('click', () => copyText(raw, '输入 JSON 已复制'));
    } });
  }

  /* ============================================================
   * 新建工程
   * ============================================================ */
  async function openNewProject(presetId, advanced) {
    if (!advanced && window.ZSimpleUI) return window.ZSimpleUI.create(presetId);
    showBusy('正在准备组态工作台…', '加载领域知识库与场景模板');
    try { await refreshSamples(); } catch (e) { /* 允许在无模板时手动填写 */ }
    closeModal();
    renderNewProjectModal(presetId);
  }

  function renderNewProjectModal(presetId) {
    const samples = state.samples || [];
    const chips = samples.map((s) => (
      '<button type="button" class="tpl-chip" data-tpl="' + esc(s.id) + '">' + zi(sampleIcon(s), 13) + ' ' + esc(s.shortName || s.name) + '</button>'
    )).join('');
    const ai = state.health && state.health.ai;
    const engineNote = (ai && ai.configured)
      ? zi('sparkles', 12) + ' 大模型增强模式 · ' + esc(ai.model || 'LLM') + ' 辅助需求理解；规则引擎保底与校验'
      : zi('shield', 12) + ' 离线知识引擎 · 未配置云端大模型时自动降级，结果完全本地可复现';
    const html = modalHead('NEW CONFIGURATION PROJECT', '从需求开始，生成一个组态工程',
      '填写需求原文并选择对象表模板。系统按设备、连接、点位自动规划页面并建立实时数据绑定，不使用任何预置画面。') +
      '<div class="modal-body">' +
        '<div class="tpl-row"><span class="tpl-label">模板</span>' + (chips || '<span class="foot-note">示例服务未就绪，可直接填写下方对象表</span>') + '</div>' +
        '<div class="np-grid">' +
          '<div class="np-left">' +
            '<div class="field"><label class="field-label" for="npTitle">工程名称 <small>用于工作台列表与导出文件</small></label>' +
              '<input class="input" id="npTitle" maxlength="60" placeholder="例如：星海智造园 · 能源泵站" autocomplete="off"></div>' +
            '<div class="field"><label class="field-label" for="npRequirement">自然语言需求原文 <small>监控对象、参数、告警、页面与复用要求</small></label>' +
              '<textarea class="textarea" id="npRequirement" rows="11" placeholder="例如：为园区泵站建立配电—供水一体化监控。展示 10kV 进线、回线电流与功率因数，监视水泵运行状态和频率，频率可在 0–50Hz 给定；出口压力低于 0.25MPa 时告警，并生成趋势曲线。"></textarea></div>' +
          '</div>' +
          '<div class="np-right">' +
            '<div class="field-label-row"><span class="field-label">设备 / 连接 / 点位输入 <small>JSON 数组</small></span></div>' +
            '<div class="seg" id="npTabs">' +
              '<button type="button" data-tab="devices" class="active">设备对象</button>' +
              '<button type="button" data-tab="connections">拓扑连接</button>' +
              '<button type="button" data-tab="points">数据点位</button>' +
            '</div>' +
            '<textarea class="textarea json-area" id="npJson" spellcheck="false" wrap="off" style="height:286px"></textarea>' +
            '<div class="np-meta" id="npMeta"></div>' +
            '<div class="np-error" id="npError"></div>' +
          '</div>' +
        '</div>' +
        '<div class="schema-hint">' + zi('info', 12) + ' 对象表按 <code>devices / connections / points</code> 三个数组分别填写。可直接修改 JSON 增减设备；系统会按字段名、单位与需求关键词自动建模。</div>' +
        '<div class="np-error" id="npGlobalError" style="margin-top:8px"></div>' +
      '</div>' +
      '<div class="modal-foot"><span class="foot-note">' + engineNote + '</span><span class="spacer"></span>' +
        '<button type="button" class="ghost-btn" data-close>取消</button>' +
        '<button type="button" class="primary-btn" id="npSubmit">' + zi('sparkles', 13) + ' 生成组态工程</button></div>';
    const ctx = { draft: { devices: '[]', connections: '[]', points: '[]' }, tab: 'devices', sampleId: null, busy: false };
    state.np = ctx;
    const { modal } = openModal(html, { size: 'medium' });
    state.np = ctx;
    const titleEl = modal.querySelector('#npTitle');
    const reqEl = modal.querySelector('#npRequirement');
    const jsonEl = modal.querySelector('#npJson');
    const metaEl = modal.querySelector('#npMeta');
    const errEl = modal.querySelector('#npError');
    const globalEl = modal.querySelector('#npGlobalError');
    const tabs = modal.querySelector('#npTabs');
    const submitBtn = modal.querySelector('#npSubmit');
    const TAB_CN = { devices: '设备对象', connections: '拓扑连接', points: '数据点位' };

    function updateMeta() {
      let parsed = null, bad = false;
      try { parsed = JSON.parse(jsonEl.value || '[]'); } catch (e) { bad = true; }
      if (!bad && !Array.isArray(parsed)) { bad = true; }
      if (bad) {
        metaEl.innerHTML = '<span style="color:#ffc16b">' + zi('alert', 11) + ' JSON 暂不合法，请检查逗号、引号与括号</span>';
        jsonEl.classList.add('bad');
      } else {
        jsonEl.classList.remove('bad');
        metaEl.textContent = '当前编辑：' + TAB_CN[ctx.tab] + ' · 已识别 ' + parsed.length + ' 条 · JSON 合法';
      }
    }
    function syncDraft() { ctx.draft[ctx.tab] = jsonEl.value; }
    function showTab(tab) {
      syncDraft();
      ctx.tab = tab;
      tabs.querySelectorAll('button').forEach((b) => b.classList.toggle('active', b.dataset.tab === tab));
      jsonEl.value = ctx.draft[tab] || '[]';
      errEl.classList.remove('show');
      updateMeta();
    }
    function showErr(msg) {
      errEl.textContent = msg;
      errEl.classList.add('show');
    }
    tabs.addEventListener('click', (e) => {
      const b = e.target.closest('button[data-tab]');
      if (b && b.dataset.tab !== ctx.tab) showTab(b.dataset.tab);
    });
    jsonEl.addEventListener('input', () => {
      ctx.draft[ctx.tab] = jsonEl.value;
      errEl.classList.remove('show');
      updateMeta();
    });
    async function applyTemplate(sid) {
      if (!sid) return;
      modal.querySelectorAll('.tpl-chip').forEach((c) => c.classList.toggle('active', c.dataset.tpl === sid));
      try {
        const s = await loadSampleDetail(sid);
        if (state.np !== ctx || ctx.busy) return;
        ctx.sampleId = sid;
        titleEl.value = s.name || '';
        reqEl.value = s.requirement || '';
        ctx.draft = {
          devices: JSON.stringify(s.devices || [], null, 2),
          connections: JSON.stringify(s.connections || [], null, 2),
          points: JSON.stringify(s.points || [], null, 2),
        };
        ctx.tab = 'devices';
        tabs.querySelectorAll('button').forEach((b) => b.classList.toggle('active', b.dataset.tab === 'devices'));
        jsonEl.value = ctx.draft.devices;
        errEl.classList.remove('show');
        globalEl.classList.remove('show');
        updateMeta();
      } catch (e) { toast('模板加载失败：' + e.message, 'err'); }
    }
    modal.querySelectorAll('.tpl-chip').forEach((chip) => {
      chip.addEventListener('click', () => applyTemplate(chip.dataset.tpl));
    });

    async function submit() {
      if (ctx.busy) return;
      syncDraft();
      globalEl.classList.remove('show');
      let parsed = {};
      for (const tab of ['devices', 'connections', 'points']) {
        try { parsed[tab] = JSON.parse(ctx.draft[tab] || '[]'); }
        catch (err) {
          ctx.tab = tab;
          tabs.querySelectorAll('button').forEach((b) => b.classList.toggle('active', b.dataset.tab === tab));
          jsonEl.value = ctx.draft[tab] || '[]';
          updateMeta();
          showErr('「' + TAB_CN[tab] + '」不是合法 JSON：' + err.message);
          jsonEl.focus();
          return;
        }
        if (!Array.isArray(parsed[tab])) {
          ctx.tab = tab;
          tabs.querySelectorAll('button').forEach((b) => b.classList.toggle('active', b.dataset.tab === tab));
          jsonEl.value = ctx.draft[tab] || '[]';
          showErr('「' + TAB_CN[tab] + '」必须是 JSON 数组（用 [ ] 包裹）');
          jsonEl.focus();
          return;
        }
      }
      const name = titleEl.value.trim();
      const requirement = reqEl.value.trim();
      if (!name) { globalEl.textContent = '请填写工程名称'; globalEl.classList.add('show'); titleEl.focus(); return; }
      if (!requirement) { globalEl.textContent = '请填写自然语言需求原文，至少描述监控对象与关注参数'; globalEl.classList.add('show'); reqEl.focus(); return; }
      if (!parsed.devices.length) { ctx.tab = 'devices'; jsonEl.value = ctx.draft.devices; updateMeta(); showErr('至少需要 1 个设备对象才能生成组态工程'); jsonEl.focus(); return; }
      ctx.busy = true;
      submitBtn.disabled = true;
      const oldHtml = submitBtn.innerHTML;
      submitBtn.innerHTML = '<span class="spinner" style="width:13px;height:13px;border-width:2px"></span> 正在生成…';
      try {
        const data = await api('/api/generate', { method: 'POST', body: { name, requirement, devices: parsed.devices, connections: parsed.connections, points: parsed.points, mode: 'auto' } });
        ctx.busy = false;
        await refreshProjects();
        closeModal();
        await openProject(null, { project: data.project });
        toast('已生成「' + data.project.title + '」· 配置校验 ' + (data.project.validation ? data.project.validation.score : '--') + ' 分');
      } catch (err) {
        ctx.busy = false;
        submitBtn.disabled = false;
        submitBtn.innerHTML = oldHtml;
        const details = (err.details || []).map((x) => '· ' + x).join('  ');
        globalEl.textContent = '生成失败：' + err.message + (details ? ' ' + details : '');
        globalEl.classList.add('show');
      }
    }
    submitBtn.addEventListener('click', submit);
    if (presetId) applyTemplate(presetId);
    else if (samples.length) applyTemplate(samples[0].id);
    else updateMeta();
    setTimeout(() => { try { titleEl.focus(); } catch (e) { /* ignore */ } }, 60);
  }

  /* ============================================================
   * 嵌入 / 删除工程
   * ============================================================ */
  async function openEmbedModal() {
    if (!state.current) { toast('请先打开一个组态工程，再查看嵌入方式', 'info'); return; }
    const pid = state.current.id;
    showBusy('正在准备嵌入信息…', '生成只读访问地址与 iframe 集成代码');
    let e;
    try { e = await api('/api/projects/' + enc(pid) + '/embed'); }
    catch (err) { closeModal(); toast(err.message, 'err'); return; }
    const origin = location.origin || e.origin;
    const abs = (u) => {
      let s = String(u || '');
      if (e.origin) s = s.split(e.origin).join(origin);
      return s.startsWith('http') ? s : (origin + (s.startsWith('/') ? '' : '/') + s);
    };
    const snip = String(e.snippet || '').split(e.origin || '\u0000').join(origin);
    const pages = (e.pages || []).map((pg) => {
      const url = abs(pg.url);
      return '<div class="embed-row">' +
        '<div class="embed-row-name">' + zi(pg.kind === 'scene' ? 'flow' : pg.kind === 'trend' ? 'trend' : 'grid', 14) + '<span>' + esc(pg.name) + '</span></div>' +
        '<div class="embed-url" title="' + esc(url) + '">' + esc(url) + '</div>' +
        '<div class="embed-row-actions"><a href="' + esc(url) + '" target="_blank" rel="noopener">打开 ' + zi('external', 11) + '</a>' +
        '<button type="button" data-copy-url="' + esc(url) + '">' + zi('copy', 11) + ' 复制</button></div>' +
        '</div>';
    }).join('');
    const portalHref = e.portalDemo ? abs(e.portalDemo) : '';
    const notes = (e.notes || []).map((n) => '<li>' + esc(n) + '</li>').join('');
    const html = modalHead('EMBED &amp; INTEGRATE', '嵌入到其他 Web 应用',
      '生成的监控页面可独立访问，也可通过 iframe 只读嵌入既有业务系统。嵌入模式隐藏工作台能力，仅保留实时监控与设备数据展示。') +
      '<div class="modal-body">' +
        '<div class="embed-origin">' + zi('link', 13) + '<span>访问源</span><code>' + esc(origin) + '</code><span class="badge-ro">' + zi('shield', 11) + ' 只读嵌入</span></div>' +
        '<div class="embed-block-title">可嵌入页面 · ' + (e.pages || []).length + ' 个</div>' +
        '<div class="embed-list">' + pages + '</div>' +
        '<div class="embed-block-title">iframe 集成代码</div>' +
        '<div class="code-block"><pre id="embSnippet">' + esc(snip) + '</pre><button type="button" data-copy-snippet>' + zi('copy', 12) + ' 复制</button></div>' +
        (notes ? '<div class="embed-block-title">嵌入说明</div><ul class="embed-notes">' + notes + '</ul>' : '') +
        '<div class="embed-cta-row">' +
          (portalHref ? '<a class="primary-btn" href="' + esc(portalHref) + '" target="_blank" rel="noopener">' + zi('external', 13) + ' 打开宿主页集成示例</a>' : '') +
          '<button type="button" class="ghost-btn" data-copy-snippet>' + zi('copy', 13) + ' 复制 iframe 代码</button>' +
        '</div>' +
      '</div>' +
      '<div class="modal-foot"><span class="foot-note">' + zi('shield', 12) + ' 嵌入页面为只读视图；控制操作仍在工作台完成</span><span class="spacer"></span><button type="button" class="ghost-btn" data-close>关闭</button></div>';
    openModal(html, { size: 'medium', onMount: (modal) => {
      modal.addEventListener('click', (ev) => {
        const cu = ev.target.closest('[data-copy-url]');
        if (cu) { ev.preventDefault(); copyText(cu.dataset.copyUrl, '页面地址已复制'); return; }
        if (ev.target.closest('[data-copy-snippet]')) { copyText(snip, 'iframe 集成代码已复制'); }
      });
    } });
  }

  function confirmDelete(id) {
    const p = state.current && state.current.id === id ? state.current : (state.projects || []).find((x) => x.id === id);
    const title = (p && p.title) || '该工程';
    const html = modalHead('REMOVE PROJECT', '删除这个组态工程？',
      '将永久移除「' + esc(title) + '」的对象模型、页面配置与持久化文件，操作不可撤销。') +
      '<div class="modal-body"><div class="eval-note" style="border-color:rgba(255,139,147,.32);color:#ffc3c8">' + zi('alert', 13) + '<span>删除操作不会影响其他工程，也不能通过“撤销”恢复。</span></div></div>' +
      '<div class="modal-foot"><span class="spacer"></span><button type="button" class="ghost-btn" data-close>取消</button>' +
      '<button type="button" class="primary-btn" id="delConfirm" style="background:#ff8b93;color:#2b0b10;box-shadow:none">' + zi('trash', 13) + ' 确认删除</button></div>';
    openModal(html, { size: 'small', onMount: (modal) => {
      const btn = modal.querySelector('#delConfirm');
      btn.addEventListener('click', async () => {
        btn.disabled = true;
        try {
          await api('/api/projects/' + enc(id), { method: 'DELETE' });
          closeModal();
          if (state.current && state.current.id === id) showWelcome();
          await refreshProjects();
          toast('已删除工程');
        } catch (e) {
          btn.disabled = false;
          toast('删除失败：' + e.message, 'err');
        }
      });
    } });
  }

  /* ============================================================
   * 事件绑定与启动
   * ============================================================ */
  function bindEvents() {
    const on = (sel, ev, fn) => { const el = $(sel); if (el) el.addEventListener(ev, fn); };
    on('#btnNew', 'click', () => openNewProject());
    on('#heroNew', 'click', () => openNewProject());
    on('#heroSamples', 'click', () => openSamplesModal());
    on('#navSamples', 'click', () => openSamplesModal());
    on('#navStudio', 'click', () => { if(window.ZWorkspace) window.ZWorkspace.showProjects(); else {closeModal();showWelcome();} });
    on('#navEmbed', 'click', () => openEmbedModal());
    on('#btnMenu', 'click', () => { const app = $('#app'); if (app) app.classList.toggle('sidebar-open'); });
    on('#sidebarBackdrop','click',()=>$('#app').classList.remove('sidebar-open'));
    window.addEventListener('beforeunload',event=>{if(state.modal?.isDirty?.()){event.preventDefault();event.returnValue='';}});
    on('#btnReset', 'click', () => window.ZWorkspace ? window.ZWorkspace.requestReset() : resetScenario());
    on('#btnExport', 'click', exportProject);
    on('#btnEmbed', 'click', () => openEmbedModal());
    on('#btnHelp', 'click', openHelpModal);
    on('#btnHealth', 'click', openHealthModal);
    on('#livePill', 'click', (e) => { if (e.target.closest('[data-live-toggle]')) toggleLive(); });
    on('#inspector', 'click', onInspectorClick);
    on('#inspector', 'input', onInspectorInput);
    on('#inspector', 'change', onInspectorChange);

    const projectList = $('#projectList');
    if (projectList) {
      projectList.addEventListener('click', (e) => {
        const del = e.target.closest('[data-del]');
        if (del) { e.stopPropagation(); confirmDelete(del.dataset.del); return; }
        if (e.target.closest('.pi-del')) return;
        const item = e.target.closest('.proj-item');
        if (item) openProject(item.dataset.pid);
      });
      projectList.addEventListener('keydown', (e) => {
        if ((e.key === 'Enter' || e.key === ' ') && e.target.classList && e.target.classList.contains('proj-item')) {
          e.preventDefault();
          openProject(e.target.dataset.pid);
        }
      });
    }
    const pageList = $('#pageList');
    if (pageList) pageList.addEventListener('click', (e) => {
      const item = e.target.closest('.page-item');
      if (item) switchPage(item.dataset.page);
    });
    const infoBlock = $('#infoBlock');
    if (infoBlock) infoBlock.addEventListener('click', (e) => {
      if (e.target.closest('#btnTraceA') || e.target.closest('#btnTraceB')) openTraceModal();
    });

    document.addEventListener('click', (e) => {
      const useBtn = e.target.closest('[data-use-sample]');
      if (useBtn) { e.preventDefault(); generateFromSample(useBtn.dataset.useSample); return; }
      const viewBtn = e.target.closest('[data-view-sample]');
      if (viewBtn) { e.preventDefault(); openSampleInput(viewBtn.dataset.viewSample); return; }
      if (e.target.closest('[data-open-samples]')) { e.preventDefault(); openSamplesModal(); return; }
    });
    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape') return;
      if (state.modal) { closeModal(); return; }
      const studio = $('#studio');
      if (studio && studio.classList.contains('inspecting')) closeInspector();
      const app = $('#app');
      if (app) app.classList.remove('sidebar-open');
    });
  }

  async function init() {
    mountStaticIcons(document);
    startClock();
    bindEvents();
    try { state.health = await api('/api/health'); }
    catch (e) { state.health = null; }
    renderEngineStatus();
    updateLiveUI();
    await refreshSamples().catch(() => {});
    await refreshProjects();
    let opened = false;
    try {
      const route=location.hash.match(/^#\/project\/(pjt_[a-f0-9]{10})(?:\/([A-Za-z0-9_-]+))?$/);
      const saved=route?route[1]:(!location.hash?sessionStorage.getItem('zc.currentId'):null);
      if (saved && state.projects.some((p) => p.id === saved)) opened = await openProject(saved, {pageId:route&&route[2]});
    } catch (e) { opened = false; }
    if (!opened) showWelcome();
    document.body.classList.add('app-ready');
    document.dispatchEvent(new CustomEvent('zc:ready'));
  }

  window.ZStudio = { state, api, toast, openModal, closeModal, guardModal, modalHead, openProject, refreshProjects, renderEngineStatus, esc, openNewProject, showWelcome, selectWidget, switchPage, resetScenario };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();

})();
