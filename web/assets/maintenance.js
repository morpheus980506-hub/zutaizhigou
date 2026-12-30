/* Workspace maintenance: explicit scope, actual checks, isolated recovery. */
(function () {
  'use strict';
  const S=window.ZStudio, esc=S.esc;
  const labels={pass:'通过',warning:'建议处理',fail:'未通过',blocked:'尚未具备',manual:'待人工验收'};
  function open() {
    S.openModal(S.modalHead('', '维护与备份', '备份整个本地工作区，或检查交付环境。')+
      '<div class="modal-body maintenance-body"><section><h3>工作区备份</h3><p>包含所有项目、配置历史和已保存的模拟运行值。模型接口与密钥、程序、临时草稿、浏览器趋势和告警记录不在备份内。实验记录须从对照实验页面另行导出 JSON 和 CSV。虚拟联调的 PostgreSQL 数据须单独备份，方法见 docs/VIRTUAL_LAB.md。</p><button type="button" class="primary-btn" id="maintenanceBackup">下载工作区备份</button><p>恢复先写入新目录，校验后再按运维手册迁移。备份可能包含业务资料，请由项目负责人保管。</p></section>'+
      '<section><h3>交付检查</h3><label for="maintenanceProfile">使用环境</label> <select class="input" id="maintenanceProfile"><option value="local">本机单人使用</option><option value="lan">局域网多人使用</option><option value="field">现场采集与控制</option></select> <button class="ghost-btn" id="maintenanceCheck" type="button">重新检查</button><div id="maintenanceReport" aria-live="polite">正在检查…</div></section>'+
      '<section><h3>恢复与验收资料</h3><p>操作步骤见交付目录中的 docs/OPERATIONS.md；验收范围与未完成项见 docs/COMMERCIAL_DELIVERY.md。</p><p>检查结果用于确认缺口，不作为生产验收或认证结论。</p></section><p id="maintenanceStatus" role="status" aria-live="polite"></p></div><div class="workspace-dialog-actions"><button type="button" class="ghost-btn" data-close>关闭</button></div>',
      {size:'medium',onMount:modal=>{
        const $=q=>modal.querySelector(q);
        let checking=false,downloading=false;
        async function check() {
          if(checking)return;
          checking=true;$('#maintenanceCheck').disabled=true;$('#maintenanceProfile').disabled=true;
          try {
            const {report}=await S.api('/api/maintenance?profile='+encodeURIComponent($('#maintenanceProfile').value));
            $('#maintenanceReport').innerHTML='<ul class="maintenance-checks">'+report.checks.map(c=>'<li><span class="maintenance-result '+esc(c.status)+'">'+esc(labels[c.status] || c.status)+'</span><span>'+esc(c.detail)+'</span></li>').join('')+'</ul>';
          } catch(err) {$('#maintenanceReport').textContent='检查失败：'+err.message;}
          finally {checking=false;$('#maintenanceCheck').disabled=false;$('#maintenanceProfile').disabled=false;}
        }
        $('#maintenanceCheck').onclick=check;$('#maintenanceProfile').onchange=check;
        $('#maintenanceBackup').onclick=async()=>{
          if(downloading)return;
          downloading=true;$('#maintenanceBackup').disabled=true;$('#maintenanceStatus').textContent='正在读取并校验已保存的数据…';
          try {
            const res=await fetch('/api/maintenance/backup',{cache:'no-store'});
            if(!res.ok){let message='备份失败，请检查服务和磁盘';try{message=(await res.json()).error || message;}catch(_){}throw new Error(message);}
            const blob=await res.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');
            a.href=url;a.download='zutaizhigou-backup-'+new Date().toISOString().replace(/[:.]/g,'-')+'.zip';
            document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
            $('#maintenanceStatus').textContent='备份已交给浏览器下载，请确认文件已保存。未应用或未保存的输入不在备份中。';
          } catch(err) {$('#maintenanceStatus').textContent='备份失败：'+err.message;}
          finally {downloading=false;$('#maintenanceBackup').disabled=false;}
        };
        check();
      }});
  }
  document.querySelector('#btnMaintenance').addEventListener('click',open);
})();
