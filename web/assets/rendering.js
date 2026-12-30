/* 组态智构 · 组态页面渲染器（企业级 B/S HMI · 深色工业监控主题）
 * 统一渲染三种自动生成的页面：overview 运行总览 / scene 组态画面 / trend 趋势分析
 * 既用于工作台预览（支持点选设备进行交互控制），也用于独立部署的嵌入访问（只读监视）。
 */
(function () {
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmtNum = (v, p) => {
    const n = Number(v);
    if (!isFinite(n)) return '--';
    const prec = p == null ? 2 : p;
    return n.toFixed(prec);
  };
  const fmtP = (point, v) => (window.ZRuntime ? window.ZRuntime.fmt(point, v) : fmtNum(v, point && point.precision));
  const fmtPU = (point, v) => (window.ZRuntime ? window.ZRuntime.fmtUnit(point, v) : fmtNum(v, 0));
  const KIND = {
    overview: { cn: '运行总览', en: 'OVERVIEW' },
    scene: { cn: '组态画面', en: 'LIVE HMI' },
    trend: { cn: '趋势分析', en: 'TRENDS' }
  };

  function shortDev(name) {
    return String(name || '').replace(/（.*?）/g, '').replace(/\s+\d+(\.\d+)?kVA/i, '').trim();
  }
  function deviceState(project, engine, devId, values) {
    const pm = engine.pointMap;
    const run = pm.get(devId + '.RUN');
    if (run) return Number(values[run.id]) >= 0.5 ? 'on' : 'off';
    const rt = engine.rt || {};
    const d = (rt.drives || []).find(x => x.runPointId && ((x.freqPointId || '').split('.')[0] === devId || (x.currentPointId || '').split('.')[0] === devId));
    if (d) return Number(values[d.runPointId]) >= 0.5 ? 'on' : 'off';
    const online = pm.get(devId + '.ONLINE');
    if (online) return Number(values[online.id]) >= 0.5 ? 'on' : 'alert';
    return 'idle';
  }

  function buildHeader(page, chips) {
    const k = KIND[page.kind] || { cn: '组态画面', en: 'VIEW' };
    return [
      '<header class="view-head">',
      '  <div class="view-head-main">',
      '    <div class="eyebrow"><span class="eyebrow-dot"></span>' + esc(k.en) + ' <i>·</i> ' + esc(k.cn) + '</div>',
      '    <h1>' + esc(page.name) + '</h1>',
      '    <p>' + esc(page.description || '') + '</p>',
      '  </div>',
      '  <div class="view-meta">' + chips.map(c => '<span class="meta-chip">' + esc(c) + '</span>').join('') + '</div>',
      '</header>'
    ].join('\n');
  }

  /* ============================== 运行总览 ============================== */
  function buildOverview(view, shell, page) {
    const engine = view.engine, project = view.project;
    const chips = [(page.kpis || []).length + ' 项关键指标', (page.groups || []).length + ' 个设备分组'];
    const html = [];
    html.push(buildHeader(page, chips));
    html.push('<div class="kpi-grid">');
    (page.kpis || []).forEach((k, i) => {
      const p = engine.pointMap.get(k.pointId);
      html.push([
        '<article class="kpi-card" data-kpi="' + esc(k.pointId) + '">',
        '  <div class="kpi-top"><span class="kpi-label">' + esc(k.label) + '</span><span class="kpi-state" data-role="state">正常</span></div>',
        '  <div class="kpi-value-row"><span class="kpi-value" data-role="value">--</span><span class="kpi-unit">' + esc(k.unit || '') + '</span></div>',
        '  <div class="kpi-spark"><svg viewBox="0 0 120 34" preserveAspectRatio="none" aria-hidden="true"><path data-role="spark" d=""/></svg></div>',
        '  <div class="kpi-foot"><span class="mono">' + esc(k.pointId) + '</span><span class="kpi-foot-r">' + (p ? esc(p.name) : '') + ' · 实时</span></div>',
        '</article>'
      ].join(''));
    });
    html.push('</div>');
    html.push('<div class="overview-lower">');
    html.push('<section class="panel group-panel">');
    html.push('  <div class="panel-head"><div class="panel-title"><span class="panel-ico">' + ZI.icon('layers', 17) + '</span><div><h2>设备分组与运行状态</h2><p>按工业对象模型组织的设备清单，状态点实时着色</p></div></div><span class="panel-count">' + (project.devices || []).length + ' 台设备</span></div>');
    html.push('  <div class="group-list" data-role="groups">');
    (page.groups || []).forEach((g, gi) => {
      const devs = (g.devices || []).map(id => project.devices.find(d => d.id === id)).filter(Boolean);
      html.push('<div class="group-row">');
      html.push('  <div class="group-label"><span class="group-idx">' + String(gi + 1).padStart(2, '0') + '</span><span>' + esc(g.label) + '</span></div>');
      html.push('  <div class="group-chips">' + devs.map(d => {
        const st = deviceState(project, engine, d.id, engine.values);
        const ico = ZI.has(d.icon || d.type) ? (d.icon || d.type) : 'generic';
        const tag = view.mode === 'embed' ? 'span' : 'button';
        return '<' + tag + (tag === 'button' ? ' type="button" data-open-device="' + esc(d.id) + '"' : '') + ' class="dev-chip" title="' + esc(d.name + ' · ' + (d.typeLabel || '')) + '"><span class="dev-ico">' + ZI.icon(ico, 14) + '</span><span class="dev-nm">' + esc(shortDev(d.name)) + '</span><i class="dev-dot ' + st + '" data-dev="' + esc(d.id) + '"></i></' + tag + '>';
      }).join('') + '</div>');
      html.push('</div>');
    });
    html.push('  </div>');
    html.push('</section>');
    html.push('<section class="panel alarm-panel">');
    html.push('  <div class="panel-head"><div class="panel-title"><span class="panel-ico">' + ZI.icon('bell', 17) + '</span><div><h2>实时告警</h2><p>阈值规则引擎 · 1 s 评估周期</p></div></div><span class="alarm-count" data-role="alarmCount">0</span></div>');
    html.push('  <div class="alarm-list" data-role="alarms"></div>');
    html.push('  <div class="alarm-foot"><span class="foot-dot"></span>共 ' + (project.alarms || []).length + ' 条阈值规则在监 · 仿真数据源</div>');
    html.push('</section>');
    html.push('</div>');
    shell.innerHTML = html.join('\n');

    shell.querySelectorAll('[data-open-device]').forEach(button => {
      button.addEventListener('click', () => {
        const did=button.dataset.openDevice;
        const dev=project.devices.find(d=>d.id===did);
        const widget=project.pages.flatMap(pg=>pg.widgets || []).find(w=>w.deviceId===did) || {id:'device_'+did,deviceId:did};
        if (typeof view.opts.onSelectWidget === 'function') view.opts.onSelectWidget(widget.id,widget,dev);
      });
    });
    const kpiRefs = [];
    shell.querySelectorAll('.kpi-card').forEach(card => {
      kpiRefs.push({
        pid: card.dataset.kpi,
        card,
        value: card.querySelector('[data-role="value"]'),
        state: card.querySelector('[data-role="state"]'),
        spark: card.querySelector('[data-role="spark"]')
      });
    });
    const devDots = Array.from(shell.querySelectorAll('.dev-dot'));
    const alarmList = shell.querySelector('[data-role="alarms"]');
    const alarmCount = shell.querySelector('[data-role="alarmCount"]');
    const alarmSig = { v: null };

    function renderAlarms(snap) {
      const active = snap.alarms || [];
      const sig = active.map(a => a.id + ':' + fmtP(engine.pointMap.get(a.pointId), a.value)).join('|');
      if (sig !== alarmSig.v) {
        alarmSig.v = sig;
        alarmCount.textContent = String(active.length);
        alarmCount.classList.toggle('has', active.length > 0);
        if (!active.length) {
          alarmList.innerHTML = '<div class="alarm-empty"><div><b>暂无活动告警</b><span>按已配置阈值检查仿真数据</span></div></div>';
        } else {
          alarmList.innerHTML = active.map(a => {
            const p = engine.pointMap.get(a.pointId) || { name: a.pointId, unit: '' };
            const secs = Math.max(0, Math.round((Date.now() - (a.since || Date.now())) / 1000));
            const since = secs < 3 ? '刚刚触发' : '持续 ' + secs + ' 秒';
            return '<div class="alarm-item ' + (a.level === 'critical' ? 'critical' : 'warning') + '">' +
              '<span class="alarm-mark">!</span>' +
              '<div class="alarm-body"><div class="alarm-title">' + esc(a.message) + '</div>' +
              '<div class="alarm-meta">' + esc(p.name) + ' · 当前 <b>' + esc(fmtPU(p, a.value)) + '</b></div></div>' +
              '<div class="alarm-side"><span>' + since + '</span><em>' + (a.type === 'high' ? '上限' : '下限') + ' ' + esc(a.threshold) + esc(p.unit || '') + '</em></div>' +
              '</div>';
          }).join('');
        }
      }
    }
    view.update = function (snap) {
      if (!view.alive) return;
      snap = snap || engine.snapshot();
      const activeSet = new Set((snap.alarms || []).map(a => a.pointId));
      kpiRefs.forEach((r, i) => {
        const k = page.kpis[i], p = engine.pointMap.get(k.pointId);
        const v = snap.values[k.pointId];
        r.value.textContent = fmtNum(v, k.precision != null ? k.precision : (p ? p.precision : 2));
        r.spark.setAttribute('d', ZCharts.sparkPath(engine.historyFor(k.pointId, 60), 120, 34, 3));
        const hit = (snap.alarms || []).find(a => a.pointId === k.pointId);
        r.card.classList.toggle('is-alarm', !!hit);
        r.card.classList.toggle('is-warn', !!hit && hit.level !== 'critical');
        r.state.textContent = hit ? (hit.type === 'high' ? '偏高' : '偏低') : '正常';
        r.state.classList.toggle('bad', !!hit);
      });
      devDots.forEach(d => {
        const devId = d.dataset.dev;
        d.className = 'dev-dot ' + deviceState(project, engine, devId, snap.values);
      });
      renderAlarms(snap);
    };
  }

  /* ============================== 组态画面 ============================== */
  function buildScene(view, shell, page) {
    const engine = view.engine, project = view.project;
    const W = page.width || 1280, H = page.height || 600;
    const devMap = new Map((project.devices || []).map(d => [d.id, d]));
    const chips = [(page.widgets || []).length + ' 台设备', (page.edges || []).length + ' 条拓扑连接'];
    shell.innerHTML = buildHeader(page, chips) + '\n<div class="scene-body">\n  <div class="scene-viewport"><div class="scene-stage"></div></div>\n  <div class="scene-legend"></div>\n</div>';
    const viewport = shell.querySelector('.scene-viewport');
    const stage = shell.querySelector('.scene-stage');
    stage.style.width = W + 'px';
    stage.style.height = H + 'px';

    const NS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('class', 'scene-edges');
    svg.setAttribute('width', W); svg.setAttribute('height', H);
    svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    stage.appendChild(svg);

    const byWidget = new Map((page.widgets || []).map(w => [w.deviceId, w]));
    const EDGE_COLORS = { electrical: '#6b7280', process: '#376e98' };
    (page.edges || []).forEach(e => {
      const src = byWidget.get(e.from), tgt = byWidget.get(e.to);
      if (!src || !tgt) return;
      const s = { x: src.x + src.w / 2, y: src.y + src.h / 2 }, t = { x: tgt.x + tgt.w / 2, y: tgt.y + tgt.h / 2 };
      const dx = t.x - s.x, dy = t.y - s.y;
      let sx, sy, tx, ty, c1x, c1y, c2x, c2y, dir;
      if (Math.abs(dx) >= Math.abs(dy) * 0.75) {
        const k = Math.max(32, Math.abs(dx) * 0.45);
        if (dx >= 0) { sx = src.x + src.w; sy = s.y; tx = tgt.x; ty = t.y; c1x = sx + k; c1y = sy; c2x = tx - k; c2y = ty; }
        else { sx = src.x; sy = s.y; tx = tgt.x + tgt.w; ty = t.y; c1x = sx - k; c1y = sy; c2x = tx + k; c2y = ty; }
        dir = 'h';
      } else {
        const k = Math.max(26, Math.abs(dy) * 0.5);
        if (dy >= 0) { sx = s.x; sy = src.y + src.h; tx = t.x; ty = tgt.y; c1x = sx; c1y = sy + k; c2x = tx; c2y = ty - k; }
        else { sx = s.x; sy = src.y; tx = t.x; ty = tgt.y + tgt.h; c1x = sx; c1y = sy - k; c2x = tx; c2y = ty + k; }
        dir = 'v';
      }
      const d = 'M' + sx + ' ' + sy + ' C' + c1x + ' ' + c1y + ', ' + c2x + ' ' + c2y + ', ' + tx + ' ' + ty;
      const color = EDGE_COLORS[e.kind] || '#98b3c7';
      const base = document.createElementNS(NS, 'path');
      base.setAttribute('d', d); base.setAttribute('fill', 'none'); base.setAttribute('stroke', color); base.setAttribute('stroke-opacity', '0.22'); base.setAttribute('stroke-width', '1.6');
      svg.appendChild(base);
      const flow = document.createElementNS(NS, 'path');
      flow.setAttribute('d', d); flow.setAttribute('fill', 'none'); flow.setAttribute('stroke', color); flow.setAttribute('stroke-width', '1.8'); flow.setAttribute('stroke-opacity', '0.82');
      flow.setAttribute('stroke-dasharray', '5 13'); flow.setAttribute('stroke-linecap', 'round');
      flow.setAttribute('class', 'edge-flow edge-' + (e.kind || 'other'));
      flow.style.animationDelay = (-Math.random() * 1.2).toFixed(2) + 's';
      svg.appendChild(flow);
      if (e.label) {
        let pt = { x: (sx + tx) / 2, y: (sy + ty) / 2 };
        try { const L = base.getTotalLength(); pt = base.getPointAtLength(L * 0.5); } catch (err) { /* keep linear midpoint */ }
        // 连线标签是“锦上添花”：候选位置若会压到任何设备卡片、或离连线中点过远，
        // 就直接省略；密集拓扑里宁可不显示，也不遮挡卡片数值。
        let lx, ly;
        if (dir === 'v') {
          lx = pt.x + 12; ly = pt.y;
        } else {
          lx = (sx + tx) / 2; ly = Math.min(src.y, tgt.y) - 15;
        }
        const lw = e.label.length * 10 + 18, lh = 22;
        const bx1 = lx - lw / 2 - 5, bx2 = lx + lw / 2 + 5, by1 = ly - lh / 2 - 3, by2 = ly + lh / 2 + 3;
        const clashes = (page.widgets || []).some(w => !(bx2 < w.x || bx1 > w.x + w.w || by2 < w.y || by1 > w.y + w.h));
        const nearEdge = Math.abs(ly - pt.y) <= (dir === 'v' ? 55 : 95);
        const gapOk = dir === 'v' ? Math.abs(ty - sy) >= 26 : true;
        if (!clashes && nearEdge && gapOk) {
          const lb = document.createElement('div');
          lb.className = 'edge-label edge-label-' + dir + ' edge-label-' + (e.kind || 'other');
          lb.textContent = e.label;
          lb.style.left = Math.round(lx) + 'px';
          lb.style.top = Math.round(ly) + 'px';
          stage.appendChild(lb);
        }
      }
    });

    const bindings = [];
    (page.widgets || []).forEach(w => {
      const dev = devMap.get(w.deviceId) || { id: w.deviceId, name: w.deviceId, type: 'generic', category: w.category || 'process' };
      const ico = ZI.has(dev.icon || dev.type) ? (dev.icon || dev.type) : 'generic';
      const prim = w.primaryPointId ? engine.pointMap.get(w.primaryPointId) : null;
      const compact = w.h < 104, large = w.h >= 130;
      const el = document.createElement('div');
      el.className = 'hmi-widget ' + (compact ? 'is-compact ' : '') + (large ? 'is-large ' : '') + (prim ? '' : 'is-unbound ') + 'cat-' + (dev.category || w.category || 'process');
      el.dataset.widget = w.id;
      el.dataset.device = w.deviceId;
      el.style.left = w.x + 'px'; el.style.top = w.y + 'px'; el.style.width = w.w + 'px'; el.style.height = w.h + 'px';
      el.title = dev.name + ' · ' + (prim ? prim.name : '无测点拓扑节点（如集分水器、母排）');
      let html = '<div class="hmi-head"><span class="hmi-name">' + esc(dev.name) + '</span>';
      if (!prim) html += '<span class="hmi-badge is-passive">拓扑节点</span>';
      else if (w.runPointId || w.onlinePointId) html += '<span class="hmi-badge" data-role="badge"></span>';
      html += '</div>';
      if (!prim) {
        html += '<div class="hmi-unbound-body"><span class="hmi-unbound-ico">' + ZI.icon(ico, 26) + '</span><span>无测点 · 仅作连接节点</span></div>';
      } else {
        html += '<div class="hmi-body">';
        html += '<div class="hmi-watermark">' + ZI.icon(ico, large ? 82 : 62) + '</div>';
        html += '<div class="hmi-primary">';
        html += '<div class="hmi-value-line"><span class="hmi-value' + (prim.kind === 'status' ? ' is-text' : '') + '" data-role="value">--</span><span class="hmi-unit" data-role="unit">' + (prim.kind === 'status' ? '' : esc(prim.unit || '')) + '</span></div>';
        html += '<div class="hmi-primary-label">' + esc(prim.name) + '</div>';
        html += '</div>';
        const secs = (w.secondaryPointIds || []).map(pid => engine.pointMap.get(pid)).filter(p => p && p.kind !== 'status').slice(0, 2);
        if (secs.length) {
          html += '<div class="hmi-foot">' + secs.map(p => '<span class="hmi-chip" title="' + esc(p.name) + '"><span class="chip-label">' + esc(p.name) + '</span><b data-chip="' + esc(p.id) + '">--</b><i>' + esc(p.unit || '') + '</i></span>').join('') + '</div>';
        }
        html += '</div>';
      }
      el.innerHTML = html;
      if (view.mode !== 'embed') {
        el.classList.add('is-clickable');
        el.tabIndex=0;el.setAttribute('role','button');el.setAttribute('aria-label',dev.name+' 设备详情');
        el.addEventListener('keydown',event=>{if(event.key==='Enter' || event.key===' '){event.preventDefault();el.click();}});
        el.addEventListener('click', () => { if (typeof view.opts.onSelectWidget === 'function') view.opts.onSelectWidget(w.id, w, dev); });
      }
      stage.appendChild(el);
      const b = { w, el, prim, compact, valueEl: el.querySelector('[data-role="value"]'), unitEl: el.querySelector('[data-role="unit"]'), badgeEl: el.querySelector('[data-role="badge"]'), chips: [] };
      el.querySelectorAll('[data-chip]').forEach(ce => b.chips.push({ pid: ce.dataset.chip, el: ce, point: engine.pointMap.get(ce.dataset.chip) }));
      bindings.push(b);
    });

    const legend = shell.querySelector('.scene-legend');
    legend.innerHTML = '<div class="legend-left"><span class="lg-item"><i class="lg-line elec"></i>电气一次连接</span><span class="lg-item"><i class="lg-line proc"></i>工艺管线 / 介质流向</span><span class="lg-item"><i class="lg-dot run"></i>运行</span><span class="lg-item"><i class="lg-dot stop"></i>停机 / 备用</span>' + (view.mode === 'embed' ? '' : '<span class="lg-item lg-hint">' + ZI.icon('info', 13) + '点击设备查看点位并下发控制</span>') + '</div><div class="legend-right">画布 ' + W + ' × ' + H + ' · 自适应缩放 · 实时绑定</div>';

    // responsive scale
    const fit = () => {
      if (!view.alive) return;
      const vw = viewport.clientWidth || W;
      const s = Math.min(1, Math.max(0.26, vw / W));
      viewport.style.height = Math.round(H * s) + 'px';
      stage.style.left = Math.max(0, (vw - W * s) / 2) + 'px';
      stage.style.transform = 'scale(' + s + ')';
    };
    if (window.ResizeObserver) { view.ro = new ResizeObserver(fit); view.ro.observe(viewport); }
    fit();
    view.bindings = bindings;

    view.select = function (widgetId) {
      view.selectedId = widgetId || null;
      bindings.forEach(b => b.el.classList.toggle('is-selected', b.w.id === view.selectedId));
    };

    view.update = function (snap) {
      if (!view.alive) return;
      snap = snap || engine.snapshot();
      const vals = snap.values;
      const activeSet = new Set((snap.alarms || []).map(a => a.pointId));
      bindings.forEach(b => {
        const w = b.w;
        if (w.points && w.points.some(pid => activeSet.has(pid))) b.el.classList.add('has-alarm'); else b.el.classList.remove('has-alarm');
        if (b.prim) {
          const v = vals[b.prim.id];
          b.valueEl.textContent = fmtP(b.prim, v);
          if (b.unitEl) b.unitEl.textContent = b.prim.kind === 'status' ? '' : (b.prim.unit || '');
        }
        if (b.badgeEl) {
          if (w.runPointId && engine.pointMap.has(w.runPointId)) {
            const rp = engine.pointMap.get(w.runPointId);
            const on = Number(vals[w.runPointId]) >= 0.5;
            b.badgeEl.textContent = on ? '运行' : '停机';
            b.badgeEl.className = 'hmi-badge ' + (on ? 'is-on' : 'is-off');
            b.el.classList.toggle('is-running', on);
          } else if (w.onlinePointId && engine.pointMap.has(w.onlinePointId)) {
            const on = Number(vals[w.onlinePointId]) >= 0.5;
            b.badgeEl.textContent = on ? '在线' : '离线';
            b.badgeEl.className = 'hmi-badge ' + (on ? 'is-on' : 'is-off');
          }
        }
        b.chips.forEach(c => {
          if (!c.point) return;
          const v = vals[c.pid];
          c.el.textContent = fmtP(c.point, v);
        });
      });
    };
  }

  /* ============================== 趋势分析 ============================== */
  function buildTrend(view, shell, page) {
    const engine = view.engine;
    const series = page.series || [];
    const colors=['#336f9c','#51765a','#9c6b32','#756487'];
    const chips = [series.length + ' 条实时趋势', '60 s 滚动窗口'];
    let html = buildHeader(page, chips) + '\n<div class="trend-grid">';
    series.forEach((s, i) => {
      const p = engine.pointMap.get(s.pointId);
      html += '<article class="trend-card" data-trend="' + i + '" style="--series:' + colors[i%colors.length] + '">' +
        '<div class="trend-head"><div class="trend-id"><span class="series-dot"></span><div><h3>' + esc(s.title) + '</h3><span class="mono">' + esc(s.pointId) + '</span></div></div>' +
        '<div class="trend-current"><span class="trend-value" data-role="cur">--</span><span class="trend-unit">' + esc(s.unit || '') + '</span></div></div>' +
        '<div class="trend-canvas"><canvas></canvas></div>' +
        '<div class="trend-stats"><span>最小 <b data-role="min">--</b> ' + esc(s.unit || '') + '</span><span>最大 <b data-role="max">--</b> ' + esc(s.unit || '') + '</span><span>均值 <b data-role="avg">--</b> ' + esc(s.unit || '') + '</span><span class="trend-alarm" data-role="talarm"></span></div>' +
        '</article>';
    });
    html += '</div>';
    html += '<div class="trend-note"><span class="tn-ico">' + ZI.icon('pulse', 16) + '</span><div><b>趋势数据</b><span>显示最近 60 个仿真采样点。读数与项目点位绑定；暂停模拟后曲线停止更新。</span></div></div>';
    shell.innerHTML = html;

    const refs = series.map((s, i) => {
      const card = shell.querySelector('[data-trend="' + i + '"]');
      const canvas = card.querySelector('canvas');
      const chart = new ZCharts.LineChart(canvas, { color: colors[i%colors.length], precision: s.precision, unit: s.unit });
      view.charts.push(chart);
      return { s, card, chart, cur: card.querySelector('[data-role="cur"]'), min: card.querySelector('[data-role="min"]'), max: card.querySelector('[data-role="max"]'), avg: card.querySelector('[data-role="avg"]'), al: card.querySelector('[data-role="talarm"]') };
    });

    view.update = function (snap) {
      if (!view.alive) return;
      snap = snap || engine.snapshot();
      refs.forEach(r => {
        const arr = engine.historyFor(r.s.pointId, 60);
        r.chart.setData(arr);
        const vals = arr.length ? arr : [Number(snap.values[r.s.pointId]) || 0];
        const cur = vals[vals.length - 1];
        r.cur.textContent = fmtNum(cur, r.s.precision != null ? r.s.precision : 2);
        const mn = Math.min.apply(null, vals), mx = Math.max.apply(null, vals), av = vals.reduce((a, b) => a + b, 0) / vals.length;
        r.min.textContent = fmtNum(mn, r.s.precision); r.max.textContent = fmtNum(mx, r.s.precision); r.avg.textContent = fmtNum(av, r.s.precision);
        const hit = (snap.alarms || []).find(a => a.pointId === r.s.pointId);
        r.card.classList.toggle('is-alarm', !!hit);
        r.al.textContent = hit ? '越限 · ' + (hit.type === 'high' ? '高于上限 ' : '低于下限 ') + hit.threshold + (r.s.unit || '') : '';
      });
    };
  }

  function createPageView(root, project, page, engine, opts = {}) {
    root.innerHTML = '';
    const view = { root, project, page, engine, opts, mode: opts.mode || 'studio', kind: page.kind, charts: [], ro: null, alive: true, selectedId: null };
    const shell = document.createElement('div');
    shell.className = 'page-view kind-' + page.kind;
    root.appendChild(shell);
    view.shell = shell;
    if (page.kind === 'overview') buildOverview(view, shell, page);
    else if (page.kind === 'scene') buildScene(view, shell, page);
    else if (page.kind === 'trend') buildTrend(view, shell, page);
    else {
      shell.innerHTML = buildHeader(page, []) + '<div class="empty-view">暂不支持该页面类型</div>';
      view.update = function () {};
    }
    if (view.mode !== 'embed') {
      const meta = shell.querySelector('.view-meta');
      if (meta) {
        const a = document.createElement('a');
        a.className = 'meta-chip meta-open';
        a.target = '_blank';
        a.rel = 'noopener';
        a.title = '在新标签页中打开独立组态画面（可在浏览器中全屏演示）';
        a.href = '/preview/' + encodeURIComponent(project.id) + '?page=' + encodeURIComponent(page.id);
        a.textContent = '全屏预览 ↗';
        meta.appendChild(a);
      }
    }
    view.select = view.select || function () {};
    view.update(engine.snapshot());
    view.destroy = function () {
      view.alive = false;
      if (view.ro) view.ro.disconnect();
      view.ro = null;
      view.charts.forEach(c => { try { c.destroy(); } catch (e) { /* noop */ } });
      view.charts = [];
      shell.remove();
    };
    return view;
  }

  window.ZRender = { createPageView, esc, fmtNum, shortDev, deviceState };
})();
