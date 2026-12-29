/* Local engineering review, revisions and evidence. All user data is escaped. */
(function () {
  'use strict';
  const S = window.ZStudio, esc = S.esc;
  const tables = ['devices', 'connections', 'points'];
  const cn = { devices: '设备表', connections: '连接表', points: '点位表' };
  const fields = { devices: ['id', 'name', 'type'], connections: ['from', 'to', 'kind', 'label'], points: ['deviceId', 'tag', 'name', 'kind', 'unit', 'min', 'max', 'init', 'alarmLow', 'alarmHigh', 'writable'] };
  const json = (v) => JSON.stringify(v, null, 2);
  const endpoint = (p, action) => '/api/projects/' + encodeURIComponent(p.id) + '/' + action;
  function inputOf(p) { return p.rawInputs || Object.assign({ name: p.title, industry: p.industry, requirement: p.requirement }, p.inputs); }
  function download(data, name, type) {
    const url = URL.createObjectURL(data instanceof Blob ? data : new Blob([data], { type: type || 'application/json;charset=utf-8' }));
    const a = document.createElement('a'); a.href = url; a.download = name; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }
  function issuesHtml(check) {
    const issues = (check && check.issues) || [];
    return issues.length ? '<ul class="wf-list">' + issues.map(i => '<li class="' + esc(i.level) + '"><b>' + (i.level === 'error' ? '错误' : '待核对') + '</b> <code>' + esc(i.path) + '</code><br>' + esc(i.message) + '</li>').join('') + '</ul>' : '<div class="wf-note">本次规则检查未发现结构问题。需求符合程度、阈值和工程合理性仍须人工确认。</div>';
  }
  function diffHtml(diff) {
    return '<div class="wf-note">共 ' + diff.count + ' 处配置变化。' + esc(diff.note || '') + '</div>' + diff.items.map(i => '<details class="wf-diff"><summary>' + esc(i.action) + '　' + esc(i.path) + '</summary><div class="wf-diff-grid"><div><small>修改前</small><pre>' + esc(json(i.before)) + '</pre></div><div><small>修改后</small><pre>' + esc(json(i.after)) + '</pre></div></div></details>').join('');
  }
  function template(table) { download('\ufeff' + fields[table].join(',') + '\r\n', table + '-template.csv', 'text/csv;charset=utf-8'); }
  async function evidence() {
    const p = S.state.current; if (!p) return;
    try {
      const res = await fetch(endpoint(p, 'evidence'), { cache: 'no-store' });
      if (!res.ok) throw new Error('证据包导出失败，请刷新工程后重试');
      download(await res.blob(), p.id + '-r' + (p.revision || 1) + '-证据包.zip');
      S.toast('证据包已导出，包含输入、配置、检查、复核和版本清单');
    } catch (err) { S.toast(err.message, 'err'); }
  }
  function updateBanner(p) {
    const node = document.querySelector('#reviewBanner'); if (!node) return;
    const confirmed = p.review && p.review.status === 'confirmed';
    node.classList.toggle('confirmed', confirmed);
    const count=(p.audit && (p.audit.errors+p.audit.warnings)) || 0;
    const reviewButton=document.querySelector('#btnReview');
    if(reviewButton) reviewButton.textContent='复核与版本'+(count?'（'+count+' 条提示）':'');
    const fallback=p.engine?.mode==='fallback';
    if ((!p.audit || !p.audit.errors) && !fallback) { node.innerHTML=''; return; }
    node.innerHTML='<span>'+(fallback?'模型调用未完成，本项目使用本地规则。'+esc(p.engine.fallbackReason || ''):count+' 项设置需要核对')+'</span><button type="button" id="bannerReview">查看检查</button>';
    node.querySelector('button').addEventListener('click', () => openWorkflow(false));
  }
  async function decode(file) {
    if (file.size > 4 * 1024 * 1024) throw new Error('文件超过 4MB，请拆分后导入');
    const bytes = await file.arrayBuffer();
    let text = new TextDecoder('utf-8').decode(bytes);
    if (text.includes('\ufffd')) text = new TextDecoder('gb18030').decode(bytes);
    return text.replace(/^\ufeff/, '');
  }
  function openWorkflow(isNew, initialInput) {
    const p = isNew ? null : S.state.current;
    if (!isNew && !p) { S.toast('请先打开工程', 'info'); return; }
    const inp = p ? inputOf(p) : initialInput || { name: '', industry: '工业监控', requirement: '', devices: [], connections: [], points: [] };
    const checks = p && p.audit;
    const auditPane = p ?
      '<div class="wf-stat-grid">' + [[checks ? checks.errors : '—', '独立检查错误'], [checks ? checks.warnings : '—', '待人工核对提示'], [(p.devices || []).length, '设备对象'], [(p.points || []).length, '数据点位']].map(x => '<div class="wf-stat"><b>' + esc(x[0]) + '</b><span>' + esc(x[1]) + '</span></div>').join('') + '</div>' +
      '<div class="wf-note">检查范围：引用完整性、图元边界和重叠、连接映射、点位入口、告警一致性。规则通过不等于需求全部满足，也不代表赛事评分。</div>' +
      '<div id="wfAuditList">' + (checks ? issuesHtml(checks) : '<p class="wf-note">旧版工程尚无独立检查记录，请点击重新检查。</p>') + '</div><button class="ghost-btn" type="button" id="wfRecheck">重新独立检查</button>' +
      '<h3 class="wf-subhead">需求逐条人工核对</h3><ul class="wf-list">' + (p.requirementItems || []).map(r => '<li><code>' + esc(r.id) + '</code> ' + esc(r.text) + '<br><small>候选承载：' + esc((r.targets || []).join(' / ')) + '；须在运行画面核实</small></li>').join('') + '</ul>' +
      '<h3 class="wf-subhead">显式阈值与配置对照</h3><div class="wf-note">仅匹配需求中明确出现的测点名称、数值和单位，不自动换算单位，不覆盖所有自然语言表达。</div><ul class="wf-list">' + ((checks && checks.requirementThresholds) || []).map(r => '<li class="' + (r.status === 'needs_review' ? 'warning' : '') + '">' + esc(r.text) + '<br><small>' + (r.status === 'literal_match' ? '字面阈值一致' : '待人工核对') + '；匹配点位：' + esc(r.pointIds.join('、') || '未定位') + '；配置：' + esc(JSON.stringify(r.configured)) + '</small></li>').join('') + '</ul>' +
      '<h3 class="wf-subhead">复核记录</h3>' + (p.review && p.review.status === 'confirmed' ? '<div class="wf-note">复核人：' + esc(p.review.reviewer) + '　' + esc(p.review.at) + '<br>' + esc(p.review.note) + '</div>' :
      '<div class="wf-grid"><label class="wf-field">复核人<input class="input" id="wfReviewer" maxlength="40" placeholder="填写实际复核人"></label><label class="wf-field">复核记录<textarea class="textarea" id="wfReviewNote" rows="3" maxlength="500" placeholder="说明核对了哪些需求、阈值和绑定，如何处理检查提示"></textarea></label></div><label class="wf-check"><input type="checkbox" id="wfAcknowledged"><span>我已核对需求、点位绑定、阈值及所有检查提示，确认这是仿真演示工程；此记录为本地人工复核记录。</span></label><button class="primary-btn" id="wfConfirm" type="button">确认当前版本</button>') : '';
    const pageRows = p ? p.pages.map(pg => '<tr><td>' + esc(pg.id) + '</td><td><input class="input" data-page-name="' + esc(pg.id) + '" value="' + esc(pg.name) + '" maxlength="24" aria-label="' + esc(pg.id) + ' 页面名称"></td></tr>').join('') : '';
    const bindings = p ? p.pages.flatMap(pg => (pg.widgets || []).map(w => {
      const options = p.points.filter(pt => pt.deviceId === w.deviceId || pt.id === w.primaryPointId);
      return '<tr><td>' + esc(pg.name) + '<br><code>' + esc(w.deviceId) + '</code></td><td><select class="input" data-binding-page="' + esc(pg.id) + '" data-binding-widget="' + esc(w.id) + '" aria-label="' + esc(w.deviceId) + ' 主显示点"><option value="">按规则自动选择</option>' + options.map(pt => '<option value="' + esc(pt.id) + '"' + (pt.id === w.primaryPointId ? ' selected' : '') + '>' + esc(pt.id + ' · ' + pt.name) + '</option>').join('') + '</select></td></tr>';
    })).join('') : '';
    const html = S.modalHead('ENGINEERING REVIEW', p ? '工程复核与修正' : '导入工程与三张对象表', p ? esc(p.title) + '　r' + (p.revision || 1) + ' · 修改先预览差异，确认后保存新版本，复核状态重新置为待确认。' : '导入原始输入或导出的工程 JSON，也可使用 CSV 模板准备设备、连接、点位表。') +
      '<div class="wf-tabs" role="tablist">' + (p ? '<button type="button" class="active" data-wf-tab="audit">检查与复核</button>' : '') + '<button type="button"' + (!p ? ' class="active"' : '') + ' data-wf-tab="input">输入与修改</button>' + (p ? '<button type="button" data-wf-tab="bindings">页面与绑定</button><button type="button" data-wf-tab="history">版本记录</button>' : '') + '</div>' +
      '<div class="modal-body">' + (p ? '<section class="wf-pane active" data-wf-pane="audit">' + auditPane + '</section>' : '') +
      '<section class="wf-pane' + (!p ? ' active' : '') + '" data-wf-pane="input"><div class="wf-grid"><div>' +
      '<label class="wf-field">工程名称<input class="input" id="wfTitle" maxlength="120" value="' + esc(inp.name || '') + '"></label><label class="wf-field">所属行业<input class="input" id="wfIndustry" maxlength="120" value="' + esc(inp.industry || '') + '"></label><label class="wf-field">需求原文<textarea class="textarea" id="wfRequirement" rows="9" maxlength="20000">' + esc(inp.requirement || '') + '</textarea><small>需求映射仅作候选说明，请通过运行效果逐条核实。</small></label>' +
      '<label class="wf-file">导入工程 JSON<input type="file" id="wfJsonFile" accept=".json,application/json"></label>' +
      '<label class="wf-field">生成方式<select class="input" id="wfMode"><option value="offline">离线领域规则（本地可复现）</option><option value="auto">AI 增强（已配置时调用，否则降级）</option></select></label>' +
      '<label class="wf-field">修改说明<input class="input" id="wfChangeNote" maxlength="300" placeholder="例如：补充压力告警并调整首页名称" value="' + (p ? '' : '导入新工程') + '"></label><div class="wf-actions"><button class="ghost-btn" type="button" id="wfPreflight">检查输入</button><button class="primary-btn" type="button" id="wfPreview">' + (p ? '预览修改差异' : '生成工程草稿') + '</button></div>' +
      '</div><div><div class="wf-input-head"><b>对象表编辑</b><span class="foot-note">CSV / JSON</span></div>' + tables.map((t, n) => '<details class="wf-table-editor"' + (n === 0 ? ' open' : '') + '><summary>' + cn[t] + '　' + inp[t].length + ' 条</summary><div><div class="wf-file"><input type="file" data-csv="' + t + '" accept=".csv,text/csv" aria-label="导入' + cn[t] + '"><button class="ghost-btn" data-template="' + t + '" type="button">下载模板</button></div><textarea class="textarea" data-table="' + t + '" spellcheck="false" aria-label="' + cn[t] + ' JSON">' + esc(json(inp[t])) + '</textarea></div></details>').join('') + '</div></div><div id="wfPreflightResult"></div></section>' +
      (p ? '<section class="wf-pane" data-wf-pane="bindings"><div class="wf-note">修改页面名称或主显示点后，切到“输入与修改”，填写说明并预览。其余点位仍在设备检查器中可访问。清空修改会按重新生成结果恢复。</div><div class="wf-grid"><div><h3 class="wf-subhead">页面名称</h3><table class="wf-table"><thead><tr><th>页面编号</th><th>名称</th></tr></thead><tbody>' + pageRows + '</tbody></table></div><div><h3 class="wf-subhead">图元主显示点</h3><div class="wf-table-wrap"><table class="wf-table"><thead><tr><th>页面 / 设备</th><th>主显示点</th></tr></thead><tbody>' + bindings + '</tbody></table></div></div></div></section><section class="wf-pane" data-wf-pane="history"><div class="wf-note">还原会先预览差异，再创建新版本，保留当前及历史配置。模拟运行值不参与配置差异比较。</div><div id="wfHistory">正在读取版本记录…</div><div class="wf-actions"><button class="ghost-btn" type="button" id="wfCompare">离线 / AI 同输入对比</button><button class="ghost-btn" type="button" id="wfEvidence">导出当前版本证据包</button></div><div id="wfComparison"></div></section>' : '') +
      '<div id="wfStatus" class="wf-status" role="status" aria-live="polite"></div><div id="wfDiff"></div><div id="wfCommitRow" class="wf-actions hidden"><button class="primary-btn" type="button" id="wfCommit">确认保存这个预览</button><span class="foot-note">保存的是本次预览配置，不会再次调用模型</span></div></div><div class="wf-foot"><span>输入 → 检查 → 生成草稿 → 人工修正 → 复核 → 证据交付</span><button class="ghost-btn" type="button" data-close>关闭</button></div>';
    S.openModal(html, { size: 'workflow', onMount: modal => {
      const $ = sel => modal.querySelector(sel);
      let draft = null, importedOverrides = {}, busy = false;
      const capture=()=>JSON.stringify(Array.from(modal.querySelectorAll('input:not([type=file]),textarea,select')).map(n=>[n.value,n.type==='checkbox'?n.checked:null]));
      const original=capture();
      const configCapture=()=>JSON.stringify(Array.from(modal.querySelectorAll('[data-table],[data-page-name],[data-binding-widget],#wfTitle,#wfIndustry,#wfRequirement')).map(n=>n.value));
      const originalConfig=configCapture();
      S.guardModal(modal,{dirty:()=>capture()!==original,busy:()=>busy});
      const status = (msg, error) => { $('#wfStatus').textContent = msg; $('#wfStatus').classList.toggle('error', !!error); };
      const clearDraft = () => { draft = null; $('#wfCommitRow').classList.add('hidden'); $('#wfDiff').innerHTML = ''; };
      const act = async fn => { if (busy) return; busy = true; const controls=Array.from(modal.querySelectorAll('button,input,select,textarea')),disabled=controls.map(n=>n.disabled);controls.forEach(n=>n.disabled=true); status('正在处理…'); try { await fn(); } catch (err) { status(err.message, true); } finally { busy = false; controls.forEach((n,i)=>n.disabled=disabled[i]); } };
      function readInput() {
        const input = { name: $('#wfTitle').value.trim(), industry: $('#wfIndustry').value.trim(), requirement: $('#wfRequirement').value.trim() };
        if (!input.name || !input.requirement) throw new Error('请填写工程名称与需求原文');
        tables.forEach(t => { try { input[t] = JSON.parse($('[data-table="' + t + '"]').value); } catch (err) { throw new Error(cn[t] + ' JSON 格式错误：' + err.message); } });
        return input;
      }
      function overrides() {
        if (!p) return importedOverrides;
        const pages = Array.from(modal.querySelectorAll('[data-page-name]')).map(el => ({ id: el.dataset.pageName, name: el.value }));
        const bindings = Array.from(modal.querySelectorAll('[data-binding-widget]')).filter(el => el.value).map(el => ({ pageId: el.dataset.bindingPage, widgetId: el.dataset.bindingWidget, pointId: el.value }));
        return { pages, bindings };
      }
      modal.querySelectorAll('[data-wf-tab]').forEach(btn => btn.addEventListener('click', () => {
        modal.querySelectorAll('[data-wf-tab]').forEach(b => b.classList.toggle('active', b === btn));
        modal.querySelectorAll('[data-wf-pane]').forEach(pane => pane.classList.toggle('active', pane.dataset.wfPane === btn.dataset.wfTab));
      }));
      const updateCounts = () => tables.forEach(t => {
        const area = $('[data-table="' + t + '"]');
        try { const rows = JSON.parse(area.value); area.closest('details').querySelector('summary').textContent = cn[t] + '　' + (Array.isArray(rows) ? rows.length + ' 条' : '需填写数组'); }
        catch (_) { area.closest('details').querySelector('summary').textContent = cn[t] + '　JSON 待修正'; }
      });
      modal.addEventListener('input', () => { clearDraft(); updateCounts(); });
      modal.addEventListener('change', event=>{if(event.target.matches('input,select,textarea')){clearDraft();updateCounts();}});
      modal.querySelectorAll('[data-template]').forEach(btn => btn.addEventListener('click', () => template(btn.dataset.template)));
      modal.querySelectorAll('[data-csv]').forEach(el => el.addEventListener('change', () => act(async () => {
        if (!el.files[0]) return;
        const t = el.dataset.csv, data = await S.api('/api/import/csv', { method: 'POST', body: { table: t, csv: await decode(el.files[0]) } });
        $('[data-table="' + t + '"]').value = json(data.rows); clearDraft(); updateCounts(); status('已导入' + cn[t] + ' ' + data.rows.length + ' 行，请检查输入');
      })));
      $('#wfJsonFile').addEventListener('change', () => act(async () => {
        if (!$('#wfJsonFile').files[0]) return;
        const obj = JSON.parse(await decode($('#wfJsonFile').files[0]));
        const source = obj.project || obj, input = source.rawInputs || (source.inputs ? inputOf(source) : source);
        if (!input || typeof input !== 'object' || tables.some(t => !Array.isArray(input[t]))) throw new Error('JSON 必须包含 devices、connections、points 三个数组');
        $('#wfTitle').value = input.name || source.title || ''; $('#wfIndustry').value = input.industry || ''; $('#wfRequirement').value = input.requirement || '';
        tables.forEach(t => $('[data-table="' + t + '"]').value = json(input[t]));
        importedOverrides = source.overrides || {};
        if (p) importedOverrides = {};
        clearDraft(); updateCounts(); status('已载入输入。' + (p ? '当前工程的页面与绑定修正以本窗口设置为准。' : '原工程的人工修正将随新工程重新校验；旧复核记录不继承。'));
      }));
      $('#wfPreflight').addEventListener('click', () => act(async () => {
        clearDraft(); const data = await S.api('/api/preflight', { method: 'POST', body: readInput() });
        $('#wfPreflightResult').innerHTML = issuesHtml(data.check); status('输入检查：' + data.check.errors + ' 个错误，' + data.check.warnings + ' 个待核对提示。', !data.check.ok);
      }));
      const showPreview = data => { draft = data; $('#wfDiff').innerHTML = diffHtml(data.diff) + issuesHtml(data.project.audit); $('#wfCommitRow').classList.toggle('hidden', !data.project.audit.ok); status('修改预览已生成，当前工程尚未改变。请检查差异后确认保存。'); $('#wfDiff').scrollIntoView({ behavior: 'smooth', block: 'start' }); };
      $('#wfPreview').addEventListener('click', () => act(async () => {
        clearDraft(); const input = readInput();
        const data = await S.api('/api/preflight', { method: 'POST', body: input });
        $('#wfPreflightResult').innerHTML = issuesHtml(data.check);
        if (!data.check.ok) throw new Error('输入有错误，请按路径修改后再生成');
        if (p) {
          showPreview(await S.api(endpoint(p, 'preview'), { method: 'POST', body: { input, baseRevision: p.revision || 1, mode: $('#wfMode').value, overrides: overrides(), note: $('#wfChangeNote').value } }));
        } else {
          const data = await S.api('/api/generate', { method: 'POST', body: Object.assign(input, { mode: $('#wfMode').value, overrides: importedOverrides }) });
          await S.refreshProjects(); S.closeModal(true); await S.openProject(null, { project: data.project }); S.toast('已生成工程草稿，请人工复核');
        }
      }));
      $('#wfCommit').addEventListener('click', () => act(async () => {
        if (!draft || !p) return;
        const data = await S.api(endpoint(p, 'commit'), { method: 'POST', body: { draftId: draft.draftId, baseRevision: p.revision || 1 } });
        await S.refreshProjects(); S.closeModal(true); await S.openProject(null, { project: data.project, pageId:S.state.pageId }); S.toast('已保存 r' + data.project.revision + '，请重新复核');
      }));
      if (p) {
        const confirm = $('#wfConfirm');
        if (confirm) confirm.addEventListener('click', () => act(async () => {
          if(configCapture()!==originalConfig)throw new Error('存在未保存的配置修改，请先预览并保存，再确认当前版本。');
          const data = await S.api(endpoint(p, 'review'), { method: 'POST', body: { baseRevision: p.revision || 1, reviewer: $('#wfReviewer').value, note: $('#wfReviewNote').value, acknowledged: $('#wfAcknowledged').checked } });
          await S.refreshProjects(); S.closeModal(true); await S.openProject(null, { project: data.project, pageId:S.state.pageId }); S.toast('当前版本已记录人工复核');
        }));
        $('#wfRecheck').addEventListener('click', () => act(async () => { const data = await S.api(endpoint(p, 'audit')); $('#wfAuditList').innerHTML = issuesHtml(data.audit); status('检查完成：' + data.audit.errors + ' 个错误，' + data.audit.warnings + ' 个提示'); }));
        $('#wfEvidence').addEventListener('click', evidence);
        $('#wfCompare').addEventListener('click', () => act(async () => {
          const data = await S.api(endpoint(p, 'compare'), { method: 'POST', body: {} });
          $('#wfComparison').innerHTML = '<div class="wf-note">离线：' + Number(data.comparison.baseline.ms).toFixed(1) + ' ms；增强路径：' + esc(data.comparison.enhanced.engine.label) + '，' + Number(data.comparison.enhanced.ms).toFixed(1) + ' ms。' + esc(data.comparison.note) + '</div>' + diffHtml(data.comparison.diff);
          download(json(data.comparison), p.id + '-模型对比.json'); status('对比完成，原工程未改动');
        }));
        S.api(endpoint(p, 'history')).then(data => {
          $('#wfHistory').innerHTML = data.history.map(r => '<div class="wf-history"><div><b>r' + r.revision + '</b>　' + esc(r.note) + '<small>' + esc(r.updatedAt || '') + '　' + (r.review.status === 'confirmed' ? '已人工复核' : '待人工复核') + '</small></div>' + (r.revision !== (p.revision || 1) ? '<button class="ghost-btn" type="button" data-restore="' + r.revision + '">预览还原</button>' : '<span>当前版本</span>') + '</div>').join('');
          modal.querySelectorAll('[data-restore]').forEach(btn => btn.addEventListener('click', () => act(async () => {
            clearDraft(); showPreview(await S.api(endpoint(p, 'preview'), { method: 'POST', body: { baseRevision: p.revision || 1, restoreRevision: Number(btn.dataset.restore), note: '还原历史版本 r' + btn.dataset.restore } }));
          })));
        }).catch(err => { if ($('#wfHistory')) $('#wfHistory').textContent = err.message; });
      }
    }});
  }
  document.addEventListener('zc:project', e => updateBanner(e.detail));
  window.ZWorkflow={importInput:input=>openWorkflow(true,input)};
  document.querySelector('#btnReview').addEventListener('click', () => openWorkflow(false));
  document.querySelector('#btnImport').addEventListener('click', () => openWorkflow(true));
  document.querySelector('#btnEvidence').addEventListener('click', evidence);
})();
