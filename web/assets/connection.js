/* Preserve entered values on connection loss; never silently reload a live form. */
(function(){'use strict';
  let offline=false,busy=false;
  const banner=document.createElement('div');banner.className='connection-banner';banner.hidden=true;banner.setAttribute('role','status');
  banner.innerHTML='<span>本机服务连接中断。保留当前输入，请先恢复连接再保存或控制。</span><button type="button">重新连接</button>';
  document.querySelector('.topbar').after(banner);
  function setOnline(value){offline=!value;banner.hidden=value;document.body.classList.toggle('connection-lost',!value);}
  async function check(){if(busy)return;busy=true;banner.querySelector('button').disabled=true;
    try{const r=await fetch('/api/health',{cache:'no-store',signal:AbortSignal.timeout(4000)}),p=await r.json();setOnline(r.ok&&p.ok===true&&p.name==='组态智构');}
    catch(_){setOnline(false);}finally{busy=false;banner.querySelector('button').disabled=false;}
  }
  banner.querySelector('button').onclick=check;
  window.ZConnection={get offline(){return offline;},setOnline,check};
  document.addEventListener('zc:ready',()=>{check();setInterval(()=>{if(!document.hidden)check();},15000);},{once:true});
})();
