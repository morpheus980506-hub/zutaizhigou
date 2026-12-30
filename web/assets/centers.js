/* Workspace review center and evidence-preserving comparison experiments. */
(function () {
  'use strict';
  const S = window.ZStudio, esc = S.esc;
  const GROUPS = [['baseline', '离线规则'], ['enhanced', '模型增强'], ['pureModel', '纯模型']];
  const experiment = {
    projectId: '', cost: '', running: false, result: null, message: '', error: false, runId: 0,
    records: [], summary: null, loaded: false, loading: false, recordsError: '', openRecordId: '',
  };
  const $ = selector => document.querySelector(selector);
  const isPublished = p => p.publication?.status === 'published' && p.publication?.revision === (p.revision || 1) && p.review?.status === 'confirmed';
  const issueCount = p => (p.audit?.errors || 0) + (p.audit?.warnings || 0);
  const pending = value => value === null || value === undefined ? '待录入' : esc(value);
  const percent = value => value === null || value === undefined ? '待录入' : esc(value) + '%';
  const date = value => {
    const parsed = new Date(value || '');
    return Number.isNaN(parsed.getTime()) ? '—' : parsed.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
  };

  function syncBadges(projects) {
    const badge = $('#navReviewBadge');
    if (!badge) return;
    const count = (projects || []).filter(p => !isPublished(p) || (p.aiPending || 0) > 0).length;
    badge.textContent = String(count);
    badge.classList.toggle('hidden', count === 0);
    badge.setAttribute('aria-label', count + ' 个工程待复核');
  }

  function reviewHtml(projects, query) {
    const all = projects || [];
    const pendingAi = all.reduce((sum, p) => sum + (p.aiPending || 0), 0);
    const unpublished = all.filter(p => !isPublished(p)).length;
    const issues = all.reduce((sum, p) => sum + issueCount(p), 0);
    const published = all.length - unpublished;
    const metrics = [
      [pendingAi, '待处理 AI 建议', '逐项采纳、拒绝或人工修改'],
      [unpublished, '待复核发布工程', '当前配置需人工确认'],
      [issues, '结构检查错误与提示', '规则检查不能替代人工判断'],
      [published, '当前版本已发布', '版本与配置指纹均一致'],
    ];
    const items = all.filter(p => [p.title, p.industry].filter(Boolean).join(' ').toLowerCase().includes((query || '').toLowerCase()));
    const rows = items.map(p => {
      const ai = p.aiPending || 0, count = issueCount(p), publishedNow = isPublished(p);
      const status = publishedNow ? '<span class="center-status ok">已发布</span>' : '<span class="center-status warn">' + (p.review?.status === 'confirmed' ? '配置变化，待重新发布' : '待复核') + '</span>';
      return '<tr><td><button class="project-title-link" type="button" data-workspace-project="' + esc(p.id) + '">' + esc(p.title) + '</button><small class="center-subline">' + esc(p.industry || '工业监控') + '</small></td>' +
        '<td>' + (ai ? '<span class="center-status warn">' + ai + ' 项待处理</span>' : '<span class="center-muted">无待处理</span>') + '</td>' +
        '<td>' + (count ? '<span class="center-status warn">' + count + ' 项</span>' : '<span class="center-status ok">无异常</span>') + '</td>' +
        '<td>r' + esc(p.revision || 1) + '</td><td>' + status + '</td>' +
        '<td class="resource-action"><button class="text-action" type="button" data-center-review="' + esc(p.id) + '" data-center-tab="' + (ai ? 'ai' : 'audit') + '">' + (ai ? '处理建议' : '打开复核') + '</button><button class="text-action center-secondary-action" type="button" data-center-review="' + esc(p.id) + '" data-center-tab="bindings">告警修正</button></td></tr>';
    }).join('');
    return '<div class="center-metrics">' + metrics.map(m => '<div class="center-metric"><b>' + esc(m[0]) + '</b><span>' + esc(m[1]) + '</span><small>' + esc(m[2]) + '</small></div>').join('') + '</div>' +
      '<div class="resource-table-wrap center-review-table"><table class="resource-table"><thead><tr><th>工程</th><th>AI建议</th><th>检查提示</th><th>版本</th><th>发布状态</th><th class="resource-action">操作</th></tr></thead><tbody>' + rows + '</tbody></table></div>' +
      (!rows ? '<div class="workspace-empty">没有匹配的工程。</div>' : '');
  }

  function experimentProjects() {
    const projects = S.state.projects || [];
    if (!projects.some(p => p.id === experiment.projectId)) experiment.projectId = projects[0]?.id || '';
    return projects;
  }

  function resultForSelection() {
    return experiment.result && experiment.result.projectId === experiment.projectId ? experiment.result.comparison : null;
  }

  function renderResult() {
    const root = $('#workspaceExperimentResult');
    if (!root) return;
    const result = resultForSelection();
    root.innerHTML = result && window.ZWorkflow ? '<h3 class="center-section-title">本次程序原始结果</h3>' + window.ZWorkflow.comparisonHtml(result) : '';
  }

  function summaryHtml(summary) {
    const data = summary || { totalRecords: 0, confirmedRecords: 0, pendingRecords: 0, groups: {} };
    const enhanced = data.groups.enhanced || {};
    const metrics = [
      [data.confirmedRecords + ' / ' + data.totalRecords, '已确认 / 全部记录', data.pendingRecords + ' 条待确认，不进入汇总'],
      [percent(enhanced.firstPassRate), '模型增强首次通过率', '仅本批已确认记录，非泛化结论'],
      [percent(enhanced.manualBindingAccuracy), '人工核对绑定准确率', '依据人工录入的正确数与标准总数'],
      [percent(enhanced.faultDetectionRate), '故障检出率', '依据人工设置的故障与检出结果'],
    ];
    return '<div class="center-metrics experiment-metrics">' + metrics.map(item => '<div class="center-metric"><b>' + item[0] + '</b><span>' + item[1] + '</span><small>' + item[2] + '</small></div>').join('') + '</div>';
  }

  function numberInput(recordId, group, field, label, value, step) {
    return '<label class="center-field">' + esc(label) + '<input class="input" type="number" min="0" step="' + (step || '1') + '" value="' + esc(value ?? '') + '" placeholder="待录入" data-manual-group="' + esc(group) + '" data-manual-field="' + esc(field) + '" data-record-id="' + esc(recordId) + '"></label>';
  }

  function manualGroupHtml(record, key, label) {
    const values = record.manual.groups[key] || {};
    return '<details class="center-manual-group"><summary>' + esc(label) + ' · 人工指标</summary><div class="center-manual-grid">' +
      numberInput(record.id, key, 'totalBindings', '标准绑定总数', values.totalBindings) +
      numberInput(record.id, key, 'correctBindings', '人工确认正确绑定数', values.correctBindings) +
      numberInput(record.id, key, 'injectedFaults', '注入故障总数', values.injectedFaults) +
      numberInput(record.id, key, 'detectedFaults', '正确检出故障数', values.detectedFaults) +
      numberInput(record.id, key, 'manualCorrections', '人工修正次数', values.manualCorrections) +
      numberInput(record.id, key, 'reviewMinutes', '复核耗时（分钟）', values.reviewMinutes, 'any') +
      '</div></details>';
  }

  function conditionSnapshotHtml(snapshot) {
    if (!snapshot || !snapshot.groups) return '<div class="center-note">这条旧版记录未包含实验条件自动快照；已有原始结果和人工记录保持不变。</div>';
    const model = snapshot.model || {}, parameters = snapshot.generationParameters || {}, prompts = snapshot.promptTemplates || {};
    const rows = GROUPS.map(([key, label]) => {
      const row = snapshot.groups[key] || {};
      const prompt = key === 'baseline' ? null : prompts[key === 'enhanced' ? 'semantic' : 'pureModel'];
      return '<tr><td>' + esc(label) + '</td><td>' + esc(row.actualMode || '—') + '</td><td>' + esc(row.startedAt || '—') + '</td><td>' + esc(row.requestAttempts ?? 0) + ' / ' + esc(row.retryCount ?? 0) + '</td><td>' + (row.ruleFallback ? '是' : '否') + '</td><td>' + esc(prompt?.version || '不适用') + '</td><td>' + esc(row.failureReason || row.fallbackReason || '—') + '</td></tr>';
    }).join('');
    return '<details class="center-manual-group" data-condition-snapshot><summary>实验条件自动快照 · 只读</summary><div class="center-note">' +
      '软件 ' + esc(snapshot.softwareVersion || '—') + ' · 规则库 ' + esc(snapshot.rulesVersion || '—') + '<br>' +
      '接口：' + esc([model.label, model.provider, model.model].filter(Boolean).join(' · ') || '离线规则') + '<br>' +
      '案例：' + esc(snapshot.case?.caseId || '—') + '<br>输入 SHA-256：<code>' + esc(snapshot.case?.inputFingerprint || '—') + '</code><br>' +
      '生成参数：temperature=' + esc(parameters.temperature || '—') + '，top_p=' + esc(parameters.topP || '—') + '；未显式设置的参数由服务商决定。<br>' +
      esc(snapshot.attributionNote || '') + '</div>' +
      '<div class="resource-table-wrap"><table class="resource-table"><thead><tr><th>实验组</th><th>实际模式</th><th>开始时间</th><th>请求/重试</th><th>规则回退</th><th>提示词版本</th><th>失败或回退原因</th></tr></thead><tbody>' + rows + '</tbody></table></div></details>';
  }

  function recordHtml(record) {
    const manual = record.manual, confirmation = record.confirmation || {};
    const confirmed = record.status === 'confirmed';
    const blind = manual.blindTest === null || manual.blindTest === undefined ? '' : String(manual.blindTest);
    const interfaceLabel = [record.interface?.label, record.interface?.model].filter(Boolean).join(' · ') || '未记录接口名称';
    return '<details class="center-record" data-record="' + esc(record.id) + '"' + (experiment.openRecordId === record.id ? ' open' : '') + '><summary><span><b>' + esc(record.projectTitle) + '</b><small>' + esc(date(record.createdAt)) + ' · r' + esc(record.projectRevision) + ' · ' + esc(record.id) + '</small></span><span class="center-status ' + (confirmed ? 'ok' : 'warn') + '">' + (confirmed ? '已确认' : '待确认') + '</span></summary>' +
      '<div class="center-record-body"><div class="center-note"><b>证据范围：</b>' + esc(record.evidenceScope) + '<br><b>接口记录：</b>' + esc(interfaceLabel) + '；软件版本 ' + esc(record.softwareVersion) + '。</div>' +
      conditionSnapshotHtml(record.conditionSnapshot) +
      '<h4>程序自动结果</h4><p class="center-help">以下内容由本次运行自动填写，本页面不能改写。组名表示实验路径，不自动证明使用了真实云端模型。</p>' +
      (window.ZWorkflow ? window.ZWorkflow.comparisonHtml(record.comparison) : '') +
      '<h4>实验信息与人工补录</h4><div class="center-manual-meta">' +
      '<label class="center-field">实验人员<input class="input" maxlength="40" value="' + esc(manual.tester) + '" data-manual-meta="tester" placeholder="填写实际实验人员"></label>' +
      '<label class="center-field">实验日期<input class="input" type="date" value="' + esc(manual.testDate || record.createdAt.slice(0, 10)) + '" data-manual-meta="testDate"></label>' +
      '<label class="center-field">是否独立盲测<select class="input" data-manual-meta="blindTest"><option value=""' + (blind === '' ? ' selected' : '') + '>待确认</option><option value="true"' + (blind === 'true' ? ' selected' : '') + '>是</option><option value="false"' + (blind === 'false' ? ' selected' : '') + '>否</option></select></label>' +
      '<label class="center-field">冻结代码版本或哈希<input class="input" maxlength="120" value="' + esc(manual.codeVersion) + '" data-manual-meta="codeVersion" placeholder="盲测时必填"></label>' +
      '<label class="center-field center-wide-field">实验环境<input class="input" maxlength="300" value="' + esc(manual.environment) + '" data-manual-meta="environment" placeholder="电脑、操作系统、模型接口、网络及是否使用 Mock"></label>' +
      '<label class="center-field">人工组态基线耗时（分钟）<input class="input" type="number" min="0" step="any" value="' + esc(manual.manualBaselineMinutes ?? '') + '" data-manual-meta="manualBaselineMinutes" placeholder="有实际人工对照时填写"></label>' +
      '</div><div class="center-manual-groups">' + GROUPS.map(([key, label]) => manualGroupHtml(record, key, label)).join('') + '</div>' +
      '<label class="center-field">实验备注<textarea class="textarea" rows="3" maxlength="2000" data-manual-meta="notes" placeholder="记录案例来源、标准答案依据、异常情况和不能得出的结论">' + esc(manual.notes) + '</textarea></label>' +
      '<label class="center-confirmation"><input type="checkbox" data-manual-acknowledged' + (confirmation.acknowledged ? ' checked' : '') + '><span>我确认这条记录来自实际执行，已如实填写实验环境；不会把 Mock 当作真实模型，也不会把软件接口实验表述为现场设备实测或独立盲测。</span></label>' +
      (confirmed ? '<div class="center-note">确认时间：' + esc(date(confirmation.confirmedAt)) + '。如需修正，可重新编辑并保存为待确认记录。</div>' : '') +
      '<div class="center-record-actions"><button class="ghost-btn" type="button" data-experiment-save="' + esc(record.id) + '" data-confirm="false">保存人工记录</button><button class="primary-btn" type="button" data-experiment-save="' + esc(record.id) + '" data-confirm="true">确认实验记录</button><button class="ghost-btn" type="button" data-experiment-download="' + esc(record.id) + '">下载完整 JSON</button></div>' +
      '<div class="center-status-message" data-record-status role="status" aria-live="polite"></div></div></details>';
  }

  function renderRecords() {
    const root = $('#workspaceExperimentRecords');
    if (!root) return;
    const records = experiment.records || [];
    root.innerHTML = '<div class="center-records-head"><div><h3 class="center-section-title">实验记录与人工汇总</h3><p class="center-help">空白指标显示“待录入”，不会按零计算；只有已确认记录进入汇总。</p></div><button class="ghost-btn" type="button" id="workspaceExportExperiments"' + (!records.length ? ' disabled' : '') + '>导出汇总 CSV</button></div>' +
      summaryHtml(experiment.summary) + (experiment.recordsError ? '<div class="center-status-message error">' + esc(experiment.recordsError) + '</div>' : '') +
      (!experiment.loaded && experiment.loading ? '<div class="workspace-empty">正在读取实验记录…</div>' : '') +
      (experiment.loaded && !records.length ? '<div class="workspace-empty">尚无实验记录。实际运行三组对照后，系统才会自动填写原始结果。</div>' : '') +
      '<div class="center-record-list">' + records.map(recordHtml).join('') + '</div>';
  }

  async function loadExperiments(force) {
    if (experiment.loading || (experiment.loaded && !force)) return;
    experiment.loading = true;
    try {
      const data = await S.api('/api/experiments');
      experiment.records = data.records || [];
      experiment.summary = data.summary || null;
      experiment.loaded = true;
      experiment.recordsError = '';
    } catch (error) {
      experiment.recordsError = error.message;
    } finally {
      experiment.loading = false;
      renderRecords();
    }
  }

  function renderExperiments(container) {
    const projects = experimentProjects();
    container.className = 'center-experiment';
    if (!projects.length) {
      container.innerHTML = '<div class="workspace-empty">还没有可用于实验的工程。请先创建或导入一个工程。</div><button class="primary-btn" type="button" data-center-projects>返回项目</button>';
      return;
    }
    const ai = S.state.health?.ai;
    container.innerHTML = '<div class="center-panel"><div class="center-form-grid">' +
      '<label class="center-field">选择实验工程<select class="input" id="workspaceExperimentProject">' + projects.map(p => '<option value="' + esc(p.id) + '"' + (p.id === experiment.projectId ? ' selected' : '') + '>' + esc(p.title) + ' · r' + esc(p.revision || 1) + '</option>').join('') + '</select></label>' +
      '<label class="center-field">每千 Token 综合单价（选填）<input class="input" type="number" min="0" step="any" id="workspaceExperimentCost" value="' + esc(experiment.cost) + '" placeholder="按实际模型价格填写"></label>' +
      '<button class="primary-btn center-run" type="button" id="workspaceRunExperiment"' + (experiment.running ? ' disabled' : '') + '>' + (experiment.running ? '正在运行三组对照…' : '运行三组对照并保存记录') + '</button></div>' +
      '<div class="center-note">' + (ai?.configured ? '当前模型：' + esc(ai.label || ai.model || '已配置接口') + '。真实调用可能产生费用；请在实验环境中如实注明接口或 Mock。' : '当前未配置模型接口。可以查看实验入口，但运行前需在左下角“模型接口设置”中配置并测试接口。') + '</div>' +
      '<div class="center-note">三组使用同一工程输入，每组运行一次。纯模型草稿只在内存中检查，不保存、不发布、不进入控制链路。运行后自动保存原始结果；人工指标需另行录入，单次结果不代表成功率或泛化能力。</div>' +
      '<div class="center-status-message" id="workspaceExperimentStatus" role="status" aria-live="polite"></div><div id="workspaceExperimentResult"></div></div><section id="workspaceExperimentRecords" class="center-records"></section>';
    $('#workspaceExperimentProject').addEventListener('change', event => {
      experiment.projectId = event.target.value;
      experiment.result = null;
      experiment.message = '';
      experiment.error = false;
      $('#workspaceExperimentResult').innerHTML = '';
      $('#workspaceExperimentStatus').textContent = '';
    });
    $('#workspaceExperimentCost').addEventListener('input', event => { experiment.cost = event.target.value; });
    $('#workspaceRunExperiment').addEventListener('click', runExperiment);
    const status = $('#workspaceExperimentStatus');
    status.textContent = experiment.message;
    status.classList.toggle('error', experiment.error);
    renderResult();
    renderRecords();
    loadExperiments(false);
  }

  async function runExperiment() {
    if (experiment.running || !experiment.projectId) return;
    const raw = experiment.cost.trim();
    const cost = raw === '' ? null : Number(raw);
    const status = $('#workspaceExperimentStatus');
    if (cost !== null && (!Number.isFinite(cost) || cost < 0)) {
      status.textContent = '综合单价必须是非负有效数值。';
      status.classList.add('error');
      return;
    }
    const projectId = experiment.projectId, runId = ++experiment.runId;
    experiment.running = true;
    experiment.message = '';
    experiment.error = false;
    const button = $('#workspaceRunExperiment');
    button.disabled = true;
    button.textContent = '正在运行三组对照…';
    status.classList.remove('error');
    status.textContent = '正在使用同一输入运行三组实验，请勿重复提交。';
    try {
      const data = await S.api('/api/projects/' + encodeURIComponent(projectId) + '/compare', { method: 'POST', body: { costPer1kTokens: cost } });
      if (runId !== experiment.runId) return;
      experiment.result = { projectId, comparison: data.comparison };
      experiment.openRecordId = data.record.id;
      experiment.message = '原始结果已自动保存，人工指标仍待录入。接口运行记录不等于现场实测。';
      await loadExperiments(true);
    } catch (error) {
      if (runId !== experiment.runId) return;
      experiment.result = null;
      experiment.message = error.message;
      experiment.error = true;
    } finally {
      if (runId !== experiment.runId) return;
      experiment.running = false;
      const currentStatus = $('#workspaceExperimentStatus');
      const currentButton = $('#workspaceRunExperiment');
      if (currentStatus) {
        currentStatus.textContent = experiment.message;
        currentStatus.classList.toggle('error', experiment.error);
      }
      if (currentButton) {
        currentButton.disabled = false;
        currentButton.textContent = '运行三组对照并保存记录';
      }
      renderResult();
      renderRecords();
    }
  }

  function readManual(recordId) {
    const root = document.querySelector('[data-record="' + CSS.escape(recordId) + '"]');
    if (!root) throw new Error('找不到实验记录，请刷新后重试');
    const manual = { groups: {} };
    root.querySelectorAll('[data-manual-meta]').forEach(input => {
      const key = input.dataset.manualMeta;
      if (key === 'blindTest') manual[key] = input.value === '' ? null : input.value === 'true';
      else if (key === 'manualBaselineMinutes') manual[key] = input.value.trim() === '' ? null : Number(input.value);
      else manual[key] = input.value;
    });
    GROUPS.forEach(([key]) => { manual.groups[key] = {}; });
    root.querySelectorAll('[data-manual-group]').forEach(input => {
      manual.groups[input.dataset.manualGroup][input.dataset.manualField] = input.value.trim() === '' ? null : Number(input.value);
    });
    return { manual, acknowledged: !!root.querySelector('[data-manual-acknowledged]')?.checked };
  }

  async function saveRecord(button) {
    const recordId = button.dataset.experimentSave;
    const root = button.closest('[data-record]');
    const status = root.querySelector('[data-record-status]');
    const controls = Array.from(root.querySelectorAll('button,input,select,textarea'));
    controls.forEach(control => { control.disabled = true; });
    status.classList.remove('error');
    status.textContent = '正在保存人工记录…';
    try {
      const payload = readManual(recordId);
      payload.confirm = button.dataset.confirm === 'true';
      await S.api('/api/experiments/' + encodeURIComponent(recordId) + '/verification', { method: 'POST', body: payload });
      experiment.openRecordId = recordId;
      await loadExperiments(true);
      S.toast(payload.confirm ? '实验记录已确认；仅已确认记录进入汇总' : '人工记录已保存，当前仍为待确认状态');
    } catch (error) {
      status.textContent = error.message;
      status.classList.add('error');
    } finally {
      controls.forEach(control => { control.disabled = false; });
    }
  }

  document.addEventListener('click', async event => {
    const review = event.target.closest('[data-center-review]');
    if (review) {
      if (!S.closeModal()) return;
      const opened = await S.openProject(review.dataset.centerReview);
      if (opened && window.ZWorkflow) window.ZWorkflow.openCurrent(review.dataset.centerTab || 'audit');
      return;
    }
    if (event.target.closest('[data-center-projects]')) { window.ZWorkspace.showProjects(); return; }
    const save = event.target.closest('[data-experiment-save]');
    if (save) { await saveRecord(save); return; }
    const download = event.target.closest('[data-experiment-download]');
    if (download) {
      const record = experiment.records.find(row => row.id === download.dataset.experimentDownload);
      if (record && window.ZWorkflow) window.ZWorkflow.download(JSON.stringify(record, null, 2), record.id + '-实验记录.json');
      return;
    }
    if (event.target.closest('#workspaceExportExperiments')) {
      try {
        const response = await fetch('/api/experiments/export.csv', { cache: 'no-store' });
        if (!response.ok) throw new Error('汇总 CSV 导出失败');
        if (window.ZWorkflow) window.ZWorkflow.download(await response.blob(), '实验记录汇总.csv');
      } catch (error) { S.toast(error.message, 'err'); }
    }
  });

  document.addEventListener('toggle', event => {
    const record = event.target.closest?.('[data-record]');
    if (record?.open) experiment.openRecordId = record.dataset.record;
  }, true);

  window.ZCenters = { reviewHtml, renderExperiments, syncBadges, summaryHtml };
})();
