(function(){
  'use strict';
  const S=window.ZStudio, esc=S.esc;
  const presets={custom:['','',''],deepseek:['DeepSeek','https://api.deepseek.com/chat/completions','deepseek-flash'],qwen:['通义千问','https://dashscope.aliyuncs.com/compatible-mode/v1','qwen-plus'],openai:['OpenAI','https://api.openai.com/v1',''],local:['本地模型','http://127.0.0.1:11434/v1','']};
  async function refreshStatus(){S.state.health=await S.api('/api/health');S.renderEngineStatus();}
  function openSettings(){
    S.openModal(S.modalHead('','模型接口设置','保存多个接口，自定义名称，选择生成时使用的接口。')+
      '<div class="modal-body"><div class="profile-layout"><div><div class="profile-list" id="modelList"></div><button type="button" class="ghost-btn profile-settings" id="newModel">添加接口</button></div><form class="profile-form" id="modelForm">'+
      '<label>服务预设<select class="input" id="modelPreset"><option value="custom">自定义（Chat Completions 兼容）</option><option value="deepseek">DeepSeek</option><option value="qwen">通义千问（北京）</option><option value="openai">OpenAI</option><option value="local">本地模型</option></select></label>'+
      '<label>接口名称<input class="input" id="modelName" maxlength="60" required placeholder="例如：答辩备用接口"></label><label>接口地址<input class="input" id="modelBase" type="url" required placeholder="https://服务地址/v1"></label><label>模型名<input class="input" id="modelCode" maxlength="160" required placeholder="填写服务商提供的模型标识"></label>'+
      '<details><summary>生成参数（可选）</summary><label>Temperature<input class="input" id="modelTemperature" type="number" min="0" max="2" step="any" placeholder="留空使用服务商默认值"></label><label>Top P<input class="input" id="modelTopP" type="number" min="0" max="1" step="any" placeholder="留空使用服务商默认值"></label><p class="mode-note">仅填写服务商支持的参数。实验开始后固定接口和参数，切换接口不影响正在运行的实验。</p></details>'+
      '<label>API Key<input class="input" id="modelKey" type="password" autocomplete="new-password" placeholder="请输入 API Key"></label><label class="inline-check"><input type="checkbox" id="modelClearKey">清除已保存的密钥</label>'+
      '<div class="profile-actions"><button type="submit" class="primary-btn" id="saveModel">保存接口</button><button type="button" class="ghost-btn" id="testModel" disabled>测试连接</button><button type="button" class="ghost-btn" id="useModel" disabled>设为当前接口</button><button type="button" class="ghost-btn" id="deleteModel" disabled>删除</button></div><div class="profile-status" id="modelStatus" role="status"></div>'+
      '<p class="mode-note">保存不会调用模型；测试连接会发送一条简短请求，可能产生少量费用。Key 保存在本机配置文件中，页面不回显。新建项目时可选择本地规则或当前模型接口。不同地域请填写对应地址。</p></form></div><div class="profile-actions"><button type="button" class="ghost-btn" id="useOffline">使用本地规则</button><button type="button" class="ghost-btn" id="useEnvironment">使用 ai.env 配置</button><button type="button" class="ghost-btn" data-close>关闭</button></div></div>',
      {size:'medium',onMount:modal=>{
        const $=s=>modal.querySelector(s);let data={profiles:[],active:'environment'},selected=null,busy=false,baseline='';
        const capture=()=>JSON.stringify(['modelName','modelBase','modelCode','modelKey','modelPreset','modelTemperature','modelTopP'].map(id=>$('#'+id).value).concat($('#modelClearKey').checked));
        const status=(message,error)=>{$('#modelStatus').textContent=message;$('#modelStatus').classList.toggle('error',!!error);};
        const dirty=()=>capture()!==baseline;
        S.guardModal(modal,{dirty,busy:()=>busy});
        function buttons(){['testModel','useModel','deleteModel'].forEach(id=>$('#'+id).disabled=!selected || busy || dirty());}
        function fill(profile){selected=profile?.id || null;$('#deleteModel').dataset.confirm='';$('#deleteModel').textContent='删除';$('#modelPreset').value='custom';$('#modelName').value=profile?.name || '';$('#modelBase').value=profile?.base || '';$('#modelCode').value=profile?.model || '';$('#modelTemperature').value=profile?.temperature ?? '';$('#modelTopP').value=profile?.top_p ?? '';$('#modelKey').value='';$('#modelKey').placeholder=profile?.hasKey?'已保存；留空保留原密钥':'请输入 API Key（本机服务可留空）';$('#modelClearKey').checked=false;baseline=capture();status('');buttons();}
        function render(){ $('#modelList').innerHTML='<p class="mode-note">当前：'+esc(data.active==='offline'?'本地规则':data.active==='environment'?'ai.env 配置':data.profiles.find(p=>p.id===data.active)?.name || '本地规则')+'</p>'+data.profiles.map(p=>'<button type="button" class="ghost-btn'+(selected===p.id?' active':'')+'" data-profile="'+esc(p.id)+'">'+esc(p.name)+(data.active===p.id?' · 当前':'')+'</button>').join(''); }
        async function load(){data=await S.api('/api/models');render();}
        async function act(fn){if(busy)return;busy=true;const controls=Array.from(modal.querySelectorAll('input,select,button'));const states=controls.map(n=>n.disabled);controls.forEach(n=>n.disabled=true);status('正在处理…');try{await fn();}catch(err){status(err.message,true);}finally{busy=false;controls.forEach((n,i)=>n.disabled=states[i]);buttons();}}
        $('#modelForm').addEventListener('input',buttons);$('#modelForm').addEventListener('change',buttons);
        $('#modelPreset').addEventListener('change',()=>{const p=presets[$('#modelPreset').value];if(!p)return;if(p[0])$('#modelName').value=p[0];$('#modelBase').value=p[1];$('#modelCode').value=p[2];$('#modelTemperature').value='';$('#modelTopP').value='';$('#modelKey').value='';buttons();});
        $('#newModel').onclick=()=>{if(busy)return;if(dirty()){status('请先保存当前输入，或关闭窗口放弃修改。',true);return;}fill(null);render();$('#modelName').focus();};
        $('#modelList').addEventListener('click',e=>{const b=e.target.closest('[data-profile]');if(!b || busy)return;if(dirty()){status('请先保存当前输入，或关闭窗口放弃修改。',true);return;}fill(data.profiles.find(p=>p.id===b.dataset.profile));render();});
        $('#modelForm').addEventListener('submit',e=>{e.preventDefault();act(async()=>{const saved=await S.api('/api/models/save',{method:'POST',body:{id:selected,name:$('#modelName').value,base:$('#modelBase').value,model:$('#modelCode').value,key:$('#modelKey').value,temperature:$('#modelTemperature').value===''?null:Number($('#modelTemperature').value),top_p:$('#modelTopP').value===''?null:Number($('#modelTopP').value),clearKey:$('#modelClearKey').checked}});await load();fill(data.profiles.find(p=>p.id===saved.id));render();status('接口已保存。可测试连接，或设为当前接口。');});});
        $('#testModel').onclick=()=>act(async()=>{await S.api('/api/models/test',{method:'POST',body:{id:selected}});status('连接成功，接口已返回模型消息。工程生成仍需校验输出。');});
        async function activate(id){if(dirty()){status('请先保存当前输入。',true);return;}await S.api('/api/models/activate',{method:'POST',body:{id}});await load();await refreshStatus();status(id==='offline'?'已切换为本地规则。':'当前接口已更新，新建项目时选择“当前模型接口”即可使用。');}
        $('#useModel').onclick=()=>act(()=>activate(selected));$('#useOffline').onclick=()=>act(()=>activate('offline'));$('#useEnvironment').onclick=()=>act(()=>activate('environment'));
        $('#deleteModel').onclick=()=>{if(!selected)return;status('再次点击“确认删除”移除此接口；当前使用的接口被删除后切换到本地规则。');const b=$('#deleteModel');if(b.dataset.confirm==='1'){act(async()=>{await S.api('/api/models/delete',{method:'POST',body:{id:selected}});await load();fill(null);render();await refreshStatus();});b.dataset.confirm='';b.textContent='删除';}else{b.dataset.confirm='1';b.textContent='确认删除';}};
        fill(null);act(async()=>{await load();status('选择已有接口，或点击“添加接口”。');});
      }});
  }
  document.querySelector('#btnModels').addEventListener('click',openSettings);
})();
