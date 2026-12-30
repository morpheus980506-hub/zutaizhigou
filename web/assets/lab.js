(function(){'use strict';
  const $=s=>document.querySelector(s), esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const devices={'sim-pump-01':'1#虚拟水泵','sim-transformer-01':'1#虚拟变压器'},tags={frequency:'运行频率',pressure:'出口压力',running:'运行状态',voltage:'电压',temperature:'温度',power:'功率'},qualities={good:'正常',bad:'无效',uncertain:'不确定',stale:'已过期'};
  let paused=false,busy=false,last=null,lastAt=0;
  function date(s){const d=new Date(s);return Number.isNaN(d.getTime())?'—':d.toLocaleString('zh-CN',{hour12:false});}
  function render(){if(!last)return;
    $('#counts').textContent='已存事件 '+last.events+' 条 · 点位历史 '+last.readings+' 条 · 已拒绝消息 '+last.rejected+' 条';
    $('#points').innerHTML=last.latest.map(p=>{const expired=p.ageSeconds+(Date.now()-lastAt)/1000>5,q=expired?'stale':p.quality,alarm=q==='good'&&p.alarm;return '<article class="point '+esc(q)+(alarm?' alarm':'')+'"><h3>'+esc(devices[p.deviceId]||p.deviceId)+' / '+esc(tags[p.tag]||p.tag)+'</h3><div class="value">'+esc(p.tag==='running'?(p.value?'运行':'停止'):p.value)+' <small>'+esc(p.unit)+'</small></div><span class="quality">'+esc(qualities[q]||q)+(alarm?' · 高限提示':'')+'</span><p>采集：'+esc(date(p.sourceTimestamp))+'</p></article>';}).join('')||'<p>尚未收到设备事件，请检查网关和订阅服务。</p>';
    $('#history').innerHTML=last.history.map(p=>'<tr><td>'+esc(date(p.sourceTimestamp))+'</td><td>'+esc(devices[p.deviceId]||p.deviceId)+'</td><td>'+esc(tags[p.tag]||p.tag)+'</td><td>'+esc(p.value)+' '+esc(p.unit)+'</td><td>'+esc(qualities[p.quality]||p.quality)+'</td><td>'+(p.alarm===true?'超过高限':p.alarm===false?'正常':'—')+'</td></tr>').join('')||'<tr><td colspan="6">等待采集记录</td></tr>';
  }
  async function refresh(){if(busy)return;busy=true;$('#refresh').disabled=true;
    try{const r=await fetch('/api/telemetry',{cache:'no-store',signal:AbortSignal.timeout(5000)}),p=await r.json();if(!r.ok||!p.ok||p.source!=='virtual-device')throw new Error();last=p;lastAt=Date.now();$('#connection').className='';$('#connection').textContent=paused?'面板刷新已暂停，后台采集继续':'数据库已连接 · 每秒读取一次';render();}
    catch(_){$('#connection').className='error';$('#connection').textContent='数据连接中断，保留上次读数；超过5秒将标为过期。';render();}
    finally{busy=false;$('#refresh').disabled=false;}
  }
  $('#refresh').onclick=refresh;$('#pause').onclick=()=>{paused=!paused;$('#pause').textContent=paused?'继续面板刷新':'暂停面板刷新';$('#connection').textContent=paused?'面板刷新已暂停，后台采集继续':'正在继续读取…';if(!paused)refresh();};
  setInterval(()=>{render();if(!paused&&!document.hidden)refresh();},1000);refresh();
})();
