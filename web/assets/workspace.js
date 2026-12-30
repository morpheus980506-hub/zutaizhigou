/* Conventional project workspace, explicit navigation and browser history. */
(function () {
  'use strict';
  const S=window.ZStudio,esc=S.esc;
  const modes=['projects','templates','review','experiments'];
  let mode=modes.includes(location.hash.slice(2))?location.hash.slice(2):'projects';
  let ready=false,routing=false,inFlight='';
  const $=selector=>document.querySelector(selector);
  function routeForUI(){return S.state.current && S.state.view==='studio'?'#/project/'+S.state.current.id+'/'+S.state.pageId:'#/'+mode;}
  function syncNavigation(){
    $('#navStudio').classList.toggle('active',mode==='projects' || S.state.view==='studio');
    $('#navTemplates').classList.toggle('active',mode==='templates' && S.state.view==='welcome');
    $('#navReview').classList.toggle('active',mode==='review' && S.state.view==='welcome');
    $('#navExperiments').classList.toggle('active',mode==='experiments' && S.state.view==='welcome');
    if(S.state.view==='welcome')$('#crumbCur').textContent=({templates:'模板库',review:'复核中心',experiments:'对照实验'})[mode] || '全部项目';
  }
  function remember(replace){
    if(!ready || routing)return;
    const hash=routeForUI();
    if(replace)history.replaceState({route:hash},'',hash);
    else if(location.hash!==hash)history.pushState({route:hash},'',hash);
    syncNavigation();
  }
  function date(text){const d=new Date(text || '');return Number.isNaN(d.getTime())?'—':d.toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});}
  function renderCenter(query){
    const review=mode==='review';
    $('#workspaceTitle').textContent=review?'复核中心':'对照实验';
    $('#workspaceDescription').textContent=review?'集中处理 AI 建议、结构检查、告警修正与当前版本发布。':'运行三组同输入实验，分别保存程序原始结果与人工核验数据。';
    $('#workspaceNew').classList.add('hidden');
    $('#projectSearch').classList.toggle('hidden',!review);
    $('#projectSearch').placeholder='搜索待复核工程';
    $('#projectSearch').setAttribute('aria-label','搜索待复核工程');
    $('#workspaceCount').textContent=review?S.state.projects.length+' 个工程':S.state.projects.length+' 个可选工程';
    $('#workspaceEmpty').classList.add('hidden');
    $('.workspace-footnote').textContent=review?'复核记录仅用于本地工程治理，不代表身份认证、赛事验收或第三方认证。':'软件运行记录不自动等同于真实云端模型、现场设备实测或独立盲测。';
    if(review){
      $('#simpleScenarios').className='center-workspace';
      $('#simpleScenarios').innerHTML=window.ZCenters.reviewHtml(S.state.projects,query);
    }else window.ZCenters.renderExperiments($('#simpleScenarios'));
    syncNavigation();
  }
  function render(){
    const query=$('#projectSearch').value.trim().toLowerCase();
    if(mode==='review'||mode==='experiments'){renderCenter(query);return;}
    $('#workspaceNew').classList.remove('hidden');
    $('#projectSearch').classList.remove('hidden');
    $('.workspace-footnote').textContent='本地仿真工作区。配置修改需保存，设备参数需点击“应用”。';
    const templates=mode==='templates';
    $('#workspaceTitle').textContent=templates?'模板库':'项目';
    $('#workspaceDescription').textContent=templates?'使用模板会创建一个新项目；已有项目请在“项目”中打开。':'打开已有项目继续使用，或新建项目。';
    $('#projectSearch').placeholder=templates?'搜索模板':'搜索项目名称或行业';
    $('#projectSearch').setAttribute('aria-label',templates?'搜索模板':'搜索项目');
    const items=(templates?S.state.samples:S.state.projects).filter(p=>[p.title,p.name,p.industry].filter(Boolean).join(' ').toLowerCase().includes(query));
    $('#workspaceCount').textContent=items.length+(templates?' 个模板':' 个项目');
    $('#workspaceEmpty').classList.toggle('hidden',items.length!==0);
    $('#workspaceEmpty').textContent=query?'未找到匹配结果。':templates?'暂无可用模板。':'还没有项目，点击“新建项目”开始。';
    const summaries={pump_station:'供配电、水泵及压力、液位、流量监测',cold_station:'冷水机组、冷冻泵、冷却泵及冷却塔',building_distribution:'进线、变压器、馈线和用电负载'};
    $('#simpleScenarios').className='resource-table-wrap';
    $('#simpleScenarios').innerHTML=items.length?'<table class="resource-table"><thead><tr><th scope="col">'+(templates?'模板名称':'项目名称')+'</th>'+(templates?'<th scope="col" class="resource-scope">监控范围</th>':'<th scope="col" class="resource-industry">行业</th><th scope="col" class="resource-number">设备</th><th scope="col" class="resource-points resource-number">点位</th><th scope="col" class="resource-updated">更新时间</th>')+'<th scope="col" class="resource-action">操作</th></tr></thead><tbody>'+items.map(p=>templates?
      '<tr><td><b>'+esc(p.shortName || p.name)+'</b></td><td class="resource-scope">'+esc(summaries[p.id] || p.industry || '')+'</td><td class="resource-action"><button class="text-action" type="button" data-workspace-template="'+esc(p.id)+'">使用模板</button></td></tr>':
      '<tr><td><button class="project-title-link" type="button" data-workspace-project="'+esc(p.id)+'">'+esc(p.title)+'</button></td><td class="resource-industry">'+esc(p.industry || '工业监控')+'</td><td class="resource-number">'+(p.counts?.devices || 0)+'</td><td class="resource-points resource-number">'+(p.counts?.points || 0)+'</td><td class="resource-updated">'+esc(date(p.updatedAt || p.createdAt))+'</td><td class="resource-action"><button class="text-action" type="button" data-workspace-project="'+esc(p.id)+'">打开项目</button></td></tr>'
    ).join('')+'</tbody></table>':'';
    syncNavigation();
  }
  function showHome(next){
    if(!S.closeModal())return false;
    mode=next;S.showWelcome();render();$('#welcome').scrollTop=0;remember();return true;
  }
  async function navigate(){
    const hash=location.hash;
    if(routing || inFlight===hash)return;
    if(!S.closeModal()){history.pushState({route:routeForUI()},'',routeForUI());return;}
    inFlight=hash;routing=true;
    try {
      const match=hash.match(/^#\/project\/(pjt_[a-f0-9]{10})(?:\/([A-Za-z0-9_-]+))?$/);
      if(match){
        if(S.state.current?.id===match[1])await S.switchPage(match[2] || 'overview');
        else if(!await S.openProject(match[1],{pageId:match[2] || 'overview'})){mode='projects';S.showWelcome();}
        if(!S.state.current){mode='projects';S.showWelcome();}
      } else {const next=hash.slice(2);mode=modes.includes(next)?next:'projects';S.showWelcome();}
      render();
      if(location.hash===hash && location.hash!==routeForUI())history.replaceState({route:routeForUI()},'',routeForUI());
    } finally {routing=false;inFlight='';if(location.hash!==routeForUI())queueMicrotask(navigate);}
  }
  function requestReset(){
    if(!S.state.current)return;
    S.openModal(S.modalHead('','重置仿真？','将本项目的模拟运行值恢复到初始状态。项目配置、已保存版本和其他项目不受影响。')+
      '<div class="modal-body reset-explanation">这是重置当前模拟运行，不是撤销配置修改。</div><div class="workspace-dialog-actions"><button class="ghost-btn" type="button" data-close>取消</button><button class="primary-btn" type="button" id="confirmSimulationReset">重置仿真</button></div>',
      {size:'small',onMount:modal=>{modal.querySelector('#confirmSimulationReset').addEventListener('click',async event=>{const button=event.currentTarget;button.disabled=true;if(await S.resetScenario())S.closeModal(true);else button.disabled=false;});}});
  }
  window.ZWorkspace={render,showProjects:()=>showHome('projects'),showTemplates:()=>showHome('templates'),showReview:()=>showHome('review'),showExperiments:()=>showHome('experiments'),requestReset};
  $('#navTemplates').addEventListener('click',()=>showHome('templates'));
  $('#navReview').addEventListener('click',()=>showHome('review'));
  $('#navExperiments').addEventListener('click',()=>showHome('experiments'));
  $('#goProjects').addEventListener('click',()=>showHome('projects'));
  $('#workspaceNew').addEventListener('click',()=>S.openNewProject());
  $('#projectSearch').addEventListener('input',render);
  document.addEventListener('click',async event=>{
    const project=event.target.closest('[data-workspace-project]');
    if(project){if(S.closeModal())await S.openProject(project.dataset.workspaceProject);return;}
    const template=event.target.closest('[data-workspace-template]');
    if(template)S.openNewProject(template.dataset.workspaceTemplate);
  });
  document.addEventListener('zc:projects',()=>{window.ZCenters.syncBadges(S.state.projects);render();});
  document.addEventListener('zc:project',()=>{mode='projects';render();remember();});
  document.addEventListener('zc:page',()=>remember());
  document.addEventListener('zc:home',()=>{render();remember();});
  document.addEventListener('zc:ready',()=>{ready=true;render();remember(true);});
  window.addEventListener('popstate',navigate);
  window.addEventListener('hashchange',()=>{if(location.hash!==routeForUI())navigate();});
  document.addEventListener('keydown',event=>{
    if((event.ctrlKey || event.metaKey) && event.key.toLowerCase()==='s'){
      if(!S.state.current && !$('.simple-wizard'))return;
      event.preventDefault();
      const save=$('.simple-wizard #simpleGenerate');
      if(save && !save.disabled)save.click();
      else S.toast($('#easyControls [data-speed-apply]:not(:disabled)')?'设备参数尚未应用，请点击对应的“应用”按钮。':'当前没有待保存的项目配置。');
    }
  });
})();
