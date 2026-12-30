(function () {
  'use strict';
  const S = window.ZStudio, esc = S.esc;
  const clone = value => JSON.parse(JSON.stringify(value));
  const pointKey = p => p.deviceId + '.' + String(p.tag).toUpperCase();
  const rawInput = p => clone(p.rawInputs || Object.assign({name:p.title,industry:p.industry,requirement:p.requirement},p.inputs));
  const descriptions = {
    pump_station: ['能源泵站','看看水泵是否运行，监测压力、液位和流量。','pump'],
    cold_station: ['冷源机房','查看冷水机组、水泵和供回水参数。','chiller'],
    building_distribution: ['楼宇配电','查看电压、电流和用电功率。','transformer']
  };
  function renderHome() {
    if(window.ZWorkspace){window.ZWorkspace.render();return;}
    const root = document.querySelector('#simpleScenarios');
    if (!root) return;
    root.innerHTML = (S.state.samples || []).map(s => {
      const d = descriptions[s.id] || [s.shortName || s.name,s.summary || '', 'grid'];
      return '<article class="simple-card"><span class="simple-card-icon">' + ZI.icon(d[2],24) + '</span><h2>' + esc(d[0]) + '</h2><p>' + esc(d[1]) + '</p><div class="simple-card-actions"><button class="primary-btn easy-launch" type="button" data-easy-launch="' + esc(s.id) + '">打开' + esc(d[0]) + ' →</button></div></article>';
    }).join('') || '<p class="simple-home-note">暂时无法加载场景，请确认本地服务已启动，然后刷新页面。</p>';
  }
  function inputChanges(before,after) {
    const rows=[];
    if(before.name!==after.name) rows.push('项目名称：'+before.name+' → '+after.name);
    if(before.requirement!==after.requirement) rows.push('已更新监控要求');
    const old=new Map(before.points.map(p=>[pointKey(p),p]));
    const labels={init:'初始值',alarmLow:'低限告警',alarmHigh:'高限告警'};
    after.points.forEach(p=>Object.keys(labels).forEach(k=>{
      const b=old.get(pointKey(p)) || {};
      if((b[k] ?? null)!==(p[k] ?? null)) rows.push(p.name+' · '+labels[k]+'：'+(b[k] ?? '自动/未设置')+' → '+(p[k] ?? '自动/未设置')+(p.unit?' '+p.unit:''));
    }));
    return rows;
  }
  function friendlyIssues(check,input) {
    const labels={min:'量程下限',max:'量程上限',init:'初始值',alarmLow:'低限告警',alarmHigh:'高限告警'};
    return check.issues.filter(i=>i.level==='error').map(i=>{
      const match=/^points\[(\d+)\](?:\.(\w+))?/.exec(i.path);
      const where=match && input.points[Number(match[1])] ? input.points[Number(match[1])].name+' '+(labels[match[2]] || '') : i.path;
      return where+'：'+i.message;
    }).join('\n');
  }
  async function openWizard(presetId,project) {
    const editing=!!project, samples=S.state.samples || [];
    const initial=editing?rawInput(project):null;
    let input=initial, baseline=initial, busy=false, draft=null, loadSequence=0;
    const options=samples.map(s=>'<option value="'+esc(s.id)+'"'+(s.id===presetId?' selected':'')+'>'+esc((descriptions[s.id] || [s.shortName || s.name])[0])+'</option>').join('');
    const html=S.modalHead('',editing?'编辑项目配置':'新建项目',editing?'保存后更新项目配置。运行参数仍在设备控制区应用。':'选择模板并填写名称，设备和监测项会自动带入。')+
      '<div class="modal-body">'+(!editing?'<label>模板<select class="input" id="simpleScene">'+options+'</select></label>':'')+
      (!editing?'<div class="simple-card-actions"><button class="ghost-btn" type="button" id="simplePackage">导入标准工程成果包</button></div>':'')+
      '<p class="simple-source" id="simpleSource">正在准备设备…</p><label>项目名称<input class="input" id="simpleTitle" maxlength="120" autocomplete="off"></label><label>生成方式<select class="input" id="simpleMode"><option value="offline">本地规则</option><option value="auto"'+(S.state.health?.ai?.configured?'':' disabled')+'>当前模型接口'+(S.state.health?.ai?.configured?' · '+esc(S.state.health.ai.label):'（请先配置）')+'</option></select></label>'+
      '<details class="simple-options"><summary>监控要求（可选）</summary><div><label>监控要求 <small>已经填好，可按需修改。</small><textarea class="textarea" rows="5" id="simpleRequirement" maxlength="20000"></textarea></label></div></details>'+
      '<details class="simple-options"><summary>调整初始值和告警（可选）</summary><div><p>留空表示自动取值或不设置告警。改完后会检查量程和上下限。</p><div class="simple-point-wrap" id="simplePoints"></div></div></details>'+
      '<details class="simple-options"><summary>使用自定义设备（高级）</summary><div><p>如果这三个场景不合适，可以导入自己的设备清单，或者编辑完整配置。</p><div class="simple-card-actions"><button class="ghost-btn" type="button" id="simpleImport">导入自己的设备表</button>'+(!editing?'<button class="ghost-btn" type="button" id="simpleAdvanced">编辑完整配置</button>':'')+'</div></div></details>'+
      '<div class="simple-feedback" id="simpleFeedback" role="status" aria-live="polite"></div><div id="simplePreview"></div><div class="simple-actions"><button type="button" class="ghost-btn" data-close>取消</button><button type="button" class="primary-btn" id="simpleGenerate" disabled>'+(editing?'保存修改':'创建并打开')+'</button></div></div>';
    S.openModal(html,{size:'simple-wizard',onMount:modal=>{
      const $=sel=>modal.querySelector(sel);
      const feedback=(text,error)=>{ $('#simpleFeedback').textContent=text; $('#simpleFeedback').classList.toggle('error',!!error); };
      function showInput() {
        $('#simpleTitle').value=input.name || project?.title || '';
        $('#simpleRequirement').value=input.requirement || '';
        $('#simpleSource').textContent='已带入 '+input.devices.length+' 台设备、'+input.points.length+' 个监测项。';
        const devices=new Map(input.devices.map(d=>[d.id,d.name]));
        function numberField(p,i,key) {
          return '<input class="input" type="number" step="any" data-simple-point="'+i+'" data-simple-field="'+key+'" value="'+esc(p[key] ?? '')+'" placeholder="未设置" aria-label="'+esc((devices.get(p.deviceId)||p.deviceId)+' '+p.name+' '+({init:'初始值',alarmLow:'低限告警',alarmHigh:'高限告警'}[key]))+'">';
        }
        $('#simplePoints').innerHTML='<table class="simple-point-table"><thead><tr><th>监测项目</th><th>初始值</th><th>低限告警</th><th>高限告警</th></tr></thead><tbody>'+input.points.slice(0,100).map((p,i)=>{
          const measure=['measure','测量','遥测','模拟量','ai'].includes(String(p.kind).toLowerCase()) && !/TOTAL|累计/.test(p.tag+' '+p.name);
          return '<tr><td>'+esc(p.name)+(p.unit?' ('+esc(p.unit)+')':'')+'<small>'+esc(devices.get(p.deviceId)||p.deviceId)+'</small></td><td>'+numberField(p,i,'init')+'</td><td>'+(measure?numberField(p,i,'alarmLow'):'—')+'</td><td>'+(measure?numberField(p,i,'alarmHigh'):'—')+'</td></tr>';
        }).join('')+'</tbody></table>'+(input.points.length>100?'<p>这里显示前 100 项，其余点位可在“更多 → 复核与版本”中修改。</p>':'');
        if(!baseline)baseline=clone(input);
        updateSaveState();
      }
      async function loadScene() {
        const seq=++loadSequence;
        $('#simpleGenerate').disabled=true;
        feedback('正在载入场景…');
        try {
          const data=await S.api('/api/samples/'+encodeURIComponent($('#simpleScene').value));
          if(seq!==loadSequence || !modal.isConnected) return;
          input=clone(data.sample);
          const names=new Set(S.state.projects.map(p=>p.title));
          if(names.has(input.name)){let n=1;const base=input.name;while(names.has(base+' - 副本 '+n))n++;input.name=base+' - 副本 '+n;}
          baseline=null;showInput();feedback('');
        } catch(err) { if(modal.isConnected) feedback(err.message,true); }
      }
      async function perform(fn) {
        if(busy) return;
        busy=true;const controls=Array.from(modal.querySelectorAll('button,input,textarea,select'));const disabled=controls.map(n=>n.disabled);controls.forEach(n=>n.disabled=true);
        try {await fn();} catch(err) {feedback(err.message,true);}
        finally {busy=false;controls.forEach((n,i)=>n.disabled=disabled[i]);updateSaveState();}
      }
      function readInput() {
        if(!input) throw new Error('场景还在加载，请稍等');
        const result=clone(input);
        result.name=$('#simpleTitle').value.trim(); result.requirement=$('#simpleRequirement').value.trim();
        if(!result.name || !result.requirement) throw new Error('请填写项目名称和监控要求。');
        modal.querySelectorAll('[data-simple-point]').forEach(el=>{
          result.points[Number(el.dataset.simplePoint)][el.dataset.simpleField]=el.value===''?null:Number(el.value);
        });
        return result;
      }
      function dirty(){if(!baseline)return false;try{return inputChanges(baseline,readInput()).length>0 || $('#simpleMode').value!=='offline';}catch(_){return true;}}
      function updateSaveState(){$('#simpleGenerate').disabled=busy || !input || (editing && !dirty());}
      S.guardModal(modal,{dirty,busy:()=>busy});
      modal.addEventListener('input',()=>{draft=null;updateSaveState();});
      modal.addEventListener('keydown',event=>{if(event.key==='Enter' && event.target.id==='simpleTitle'){event.preventDefault();if(!$('#simpleGenerate').disabled)$('#simpleGenerate').click();}});
      $('#simpleImport').addEventListener('click',()=>{if(S.closeModal())document.querySelector('#btnImport').click();});
      if($('#simplePackage')) $('#simplePackage').addEventListener('click',()=>{if(S.closeModal())window.ZWorkflow.importPackage();});
      if($('#simpleAdvanced')) $('#simpleAdvanced').addEventListener('click',()=>{if(S.closeModal())window.ZWorkflow.importInput(clone(input));});
      if(editing) showInput(); else {let previousScene=$('#simpleScene').value;$('#simpleScene').addEventListener('change',()=>{if(dirty()){$('#simpleScene').value=previousScene;feedback('当前表单有修改。请先创建项目，或关闭并放弃修改后再更换模板。',true);return;}previousScene=$('#simpleScene').value;loadScene();});loadScene();}
      $('#simpleGenerate').addEventListener('click',()=>perform(async()=>{
        draft=null; $('#simplePreview').innerHTML='';
        const candidate=readInput();
        const check=(await S.api('/api/preflight',{method:'POST',body:candidate})).check;
        if(!check.ok) throw new Error('这几项需要调整：\n'+friendlyIssues(check,candidate));
        feedback(editing?'正在保存配置…':'正在创建项目…');
        if(!editing) {
          const data=await S.api('/api/generate',{method:'POST',body:Object.assign(candidate,{mode:$('#simpleMode').value})});
          await S.refreshProjects(); S.closeModal(true); await S.openProject(null,{project:data.project});renderHome();S.toast('监控画面已生成。点选设备，就能查看或调节数值。');
        } else {
          const lines=inputChanges(initial,candidate);
          if(!lines.length && $('#simpleMode').value==='offline') {feedback('还没有修改内容，可以直接关闭。');return;}
          const data=await S.api('/api/projects/'+encodeURIComponent(project.id)+'/preview',{method:'POST',body:{baseRevision:project.revision||1,input:candidate,mode:$('#simpleMode').value,note:('界面调整：'+(lines.join('；') || '按当前模型接口重新生成')).slice(0,290)}});
          if(!data.project.audit.ok)throw new Error('配置检查未通过，请修正错误后保存。');
          const saved=await S.api('/api/projects/'+encodeURIComponent(project.id)+'/commit',{method:'POST',body:{draftId:data.draftId,baseRevision:project.revision||1}});
          await S.refreshProjects();S.closeModal(true);await S.openProject(null,{project:saved.project,pageId:S.state.pageId});renderHome();S.toast('项目配置已保存'+(saved.project.audit.warnings?'，有 '+saved.project.audit.warnings+' 项提示待复核':'')+'。');
        }
      }));
    }});
  }
  window.ZSimpleUI={create:id=>openWizard(id,null),edit:()=>{if(S.state.current)openWizard(null,S.state.current);}};
  document.querySelector('#simpleEdit').addEventListener('click',window.ZSimpleUI.edit);
  document.addEventListener('zc:ready',renderHome);
  document.addEventListener('zc:project',renderHome);
  document.addEventListener('click',event=>{
    const create=event.target.closest('[data-simple-create]'),view=event.target.closest('[data-simple-view]');
    if(create) openWizard(create.dataset.simpleCreate,null);
    if(view) S.openProject(view.dataset.simpleView);
    const menu=document.querySelector('#advancedMenu');
    if(menu && (!menu.contains(event.target) || event.target.closest('.advanced-actions button'))) menu.open=false;
  });
})();
