/* One-click scene opening and visible, simulated equipment controls. */
(function () {
  'use strict';
  const S=window.ZStudio, esc=S.esc;
  const drafts=new Map();
  const pending=new Set();
  let generation=0;
  const root=document.querySelector('#easyControls');
  const clean=name=>String(name).replace(/[（(].*?[）)]/g,'').trim();
  function inspect(did) {
    const p=S.state.current;
    if(!p)return;
    const dev=p.devices.find(d=>d.id===did);
    const w=p.pages.flatMap(pg=>pg.widgets || []).find(w=>w.deviceId===did) || {id:'device_'+did,deviceId:did};
    if(dev)S.selectWidget(w.id,w,dev);
  }
  function controlsFor(project) {
    let devices=project.devices.filter(d=>d.type==='pump');
    if(!devices.length)devices=project.devices.filter(d=>['motor','fan'].includes(d.type));
    return devices.map(dev=>{
      const own=project.points.filter(p=>p.deviceId===dev.id);
      const run=own.find(p=>p.writable && p.kind==='status' && p.tag==='RUN');
      let speed=own.find(p=>p.writable && p.kind==='setpoint' && p.tag==='FREQ');
      if(!speed) {
        const upstream=project.connections.filter(c=>c.to===dev.id && c.kind==='electrical').map(c=>c.from);
        speed=project.points.find(p=>upstream.includes(p.deviceId) && p.writable && p.kind==='setpoint' && p.tag==='FREQ');
      }
      return {dev,run,speed};
    }).filter(c=>c.run || c.speed);
  }
  function renderControls(project) {
    if(!root)return;
    generation++;
    pending.clear();
    const controls=controlsFor(project);
    function card(c) {
      const title=clean(c.dev.name);
      return '<article class="easy-control" data-control-device="'+esc(c.dev.id)+'"><div class="easy-control-head"><b>'+esc(title)+'</b>'+(c.run?'<span class="equipment-status" data-run-status="'+esc(c.run.id)+'">读取中</span>':'')+'</div>'+
        (c.run?'<div class="command-actions"><button type="button" class="command-start" data-run-command="'+esc(c.run.id)+'" data-command-value="1" aria-label="启动 '+esc(title)+'">启动</button><button type="button" class="command-stop" data-run-command="'+esc(c.run.id)+'" data-command-value="0" aria-label="停止 '+esc(title)+'">停止</button></div>':'')+
        (c.speed?'<div class="parameter-cell"><label class="parameter-label"><span>频率 ('+esc(c.speed.unit || 'Hz')+')</span><div class="parameter-input"><input type="number" step="0.1" min="'+c.speed.min+'" max="'+c.speed.max+'" data-speed-number="'+esc(c.speed.id)+'" aria-label="'+esc(title)+' 频率设定"><button type="button" class="ghost-btn parameter-apply" data-speed-apply="'+esc(c.speed.id)+'" aria-label="应用 '+esc(title)+' 频率" disabled>应用</button><button type="button" class="ghost-btn" data-speed-cancel="'+esc(c.speed.id)+'" aria-label="取消 '+esc(title)+' 频率修改" disabled>取消</button></div></label><span class="applied-value" data-applied-speed="'+esc(c.speed.id)+'">—</span><div class="parameter-feedback" data-speed-message="'+esc(c.speed.id)+'" role="status"></div></div>':'<div></div>')+
        '<button type="button" class="easy-inspect" data-easy-inspect="'+esc(c.dev.id)+'">设备详情</button></article>';
    }
    const first=project.devices.find(d=>project.points.some(p=>p.deviceId===d.id));
    root.innerHTML=controls.length?'<div class="easy-guide"><b>设备控制</b><span>仿真</span></div><div class="easy-control-grid">'+controls.slice(0,2).map(card).join('')+'</div>'+
      (controls.length>2?'<details class="easy-more-devices"><summary>其余设备 ('+(controls.length-2)+')</summary><div class="easy-control-grid">'+controls.slice(2).map(card).join('')+'</div></details>':''):
      '<div class="easy-guide easy-readonly"><div><b>运行监测</b><span>此项目为只读监测，可查看设备详情和趋势。</span></div>'+(first?'<button class="primary-btn" type="button" data-easy-inspect="'+esc(first.id)+'">设备详情</button>':'')+'</div>';
    drafts.clear();
    updateControls(S.state.lastSnap || S.state.engine?.snapshot());
  }
  function nodes(attr,pid) {return Array.from(root.querySelectorAll('['+attr+']')).filter(n=>n.getAttribute(attr)===pid);}
  function updateControls(snapshot) {
    if(!snapshot || !root)return;
    const values=snapshot.values || {};
    root.querySelectorAll('[data-run-status]').forEach(node=>{
      const pid=node.dataset.runStatus,on=Number(values[pid])>=.5;
      node.textContent=pending.has(pid)?'执行中…':on?'运行中':'已停止';node.classList.toggle('running',on);
    });
    root.querySelectorAll('[data-run-command]').forEach(button=>{
      const pid=button.dataset.runCommand,on=Number(values[pid])>=.5;
      button.disabled=pending.has(pid) || (Number(button.dataset.commandValue)===1?on:!on);
    });
    root.querySelectorAll('[data-speed-number]').forEach(input=>{
      const pid=input.dataset.speedNumber,point=S.state.engine?.pointMap.get(pid),actual=Number(values[pid]);
      if(!point)return;
      const draft=drafts.get(pid),value=draft?draft.value:String(actual),number=Number(value);
      const valid=value.trim()!=='' && Number.isFinite(number) && number>=point.min && number<=point.max;
      const changed=draft && (!valid || Math.abs(number-actual)>.0001),busy=pending.has(pid);
      if(input.value!==value && document.activeElement!==input)input.value=value;
      input.disabled=busy;
      nodes('data-easy-speed',pid).forEach(slider=>{if(valid)slider.value=number;slider.disabled=busy;});
      nodes('data-applied-speed',pid).forEach(n=>n.textContent='已应用：'+(Number.isFinite(actual)?actual.toFixed(1):'—')+' '+(point.unit || ''));
      nodes('data-speed-apply',pid).forEach(b=>b.disabled=busy || !changed || !valid);
      nodes('data-speed-cancel',pid).forEach(b=>b.disabled=busy || !draft);
      nodes('data-speed-message',pid).forEach(n=>{n.textContent=busy?'正在应用…':draft?.error || (!valid?'请输入 '+point.min+'—'+point.max+' 范围内的数值':changed?'尚未应用':'');n.classList.toggle('error',!valid || !!draft?.error);});
    });
  }
  async function setPoint(pid,value) {
    const engine=S.state.engine,projectId=S.state.current?.id;
    const currentGeneration=generation;
    if(!engine || pending.has(pid))return;
    const submitted=drafts.get(pid);pending.add(pid);updateControls(engine.snapshot());
    try {await engine.setPoint(pid,value);if(generation===currentGeneration && drafts.get(pid)===submitted)drafts.delete(pid);}
    catch(error) {if(generation===currentGeneration){if(submitted)submitted.error='应用失败：'+error.message;else S.toast('操作失败：'+error.message,'err');}}
    finally {if(generation===currentGeneration){pending.delete(pid);if(S.state.engine===engine && S.state.current?.id===projectId)updateControls(engine.snapshot());}}
  }
  root.addEventListener('click',event=>{
    const command=event.target.closest('[data-run-command]');
    if(command)setPoint(command.dataset.runCommand,Number(command.dataset.commandValue));
    const apply=event.target.closest('[data-speed-apply]');
    if(apply){const draft=drafts.get(apply.dataset.speedApply);if(draft)setPoint(apply.dataset.speedApply,Number(draft.value));}
    const cancel=event.target.closest('[data-speed-cancel]');
    if(cancel){const pid=cancel.dataset.speedCancel,snapshot=S.state.engine.snapshot();drafts.delete(pid);nodes('data-speed-number',pid).forEach(input=>input.value=String(snapshot.values[pid]));updateControls(snapshot);}
    const detail=event.target.closest('[data-easy-inspect]');if(detail)inspect(detail.dataset.easyInspect);
  });
  root.addEventListener('input',event=>{
    const input=event.target.closest('[data-easy-speed],[data-speed-number]');
    if(input){const pid=input.dataset.easySpeed || input.dataset.speedNumber;drafts.set(pid,{value:input.value});updateControls(S.state.engine.snapshot());}
  });
  document.addEventListener('zc:project',event=>renderControls(event.detail));
  document.addEventListener('zc:live',event=>updateControls(event.detail));
  document.addEventListener('zc:reset',()=>{drafts.clear();if(S.state.engine)updateControls(S.state.engine.snapshot());});
  root.addEventListener('keydown',event=>{const number=event.target.closest('[data-speed-number]');if(!number)return;const pid=number.dataset.speedNumber;if(event.key==='Enter'){event.preventDefault();nodes('data-speed-apply',pid).find(b=>!b.disabled)?.click();}if(event.key==='Escape'){event.preventDefault();event.stopPropagation();nodes('data-speed-cancel',pid).find(b=>!b.disabled)?.click();}});
  document.querySelector('#easyHome').addEventListener('click',()=>window.ZWorkspace?.showProjects());
  document.querySelector('#easyNewProject').addEventListener('click',()=>S.openNewProject());
})();
