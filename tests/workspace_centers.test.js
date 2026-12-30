/* Static navigation contracts and dependency-free review-center rendering checks. */
'use strict';
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..');
const index=fs.readFileSync(path.join(root,'web/index.html'),'utf8');
const workspace=fs.readFileSync(path.join(root,'web/assets/workspace.js'),'utf8');
const workflow=fs.readFileSync(path.join(root,'web/assets/workflow.js'),'utf8');
for(const id of ['navReview','navReviewBadge','navExperiments'])assert.ok(index.includes('id="'+id+'"'),id+' exists');
assert.ok(index.indexOf('/assets/centers.js')<index.indexOf('/assets/workspace.js'),'center module loads before the router');
assert.ok(index.includes('/assets/centers.css'),'center styles are loaded');
assert.ok(!index.includes('href="#"'),'no placeholder links');
for(const route of ["'review'","'experiments'"])assert.ok(workspace.includes(route),'router supports '+route);
assert.ok(workflow.includes('openCurrent:tab=>openWorkflow(false,null,tab)'),'existing review dialog supports direct tab navigation');
const context={window:{ZStudio:{esc:value=>String(value??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]))}},document:{addEventListener(){},querySelector(){return null;}},console};
vm.runInNewContext(fs.readFileSync(path.join(root,'web/assets/centers.js'),'utf8'),context);
const projects=[
  {id:'pjt_aaaaaaaaaa',title:'待复核 <工程>',industry:'泵站',revision:2,aiPending:3,audit:{errors:1,warnings:2},review:{status:'pending'},publication:{status:'draft'}},
  {id:'pjt_bbbbbbbbbb',title:'已发布工程',industry:'配电',revision:1,aiPending:0,audit:{errors:0,warnings:0},review:{status:'confirmed'},publication:{status:'published',revision:1}},
];
const html=context.window.ZCenters.reviewHtml(projects,'');
assert.ok(html.includes('待复核 &lt;工程&gt;'),'project titles are escaped');
assert.ok(html.includes('3 项待处理'),'AI pending count is visible');
assert.ok(html.includes('data-center-tab="ai"'),'pending AI project links to the AI tab');
assert.ok(html.includes('配置变化，待重新发布')===false,'draft project is not mislabeled as a changed published configuration');
assert.ok(html.includes('已发布'),'published state is visible');
assert.strictEqual(context.window.ZCenters.reviewHtml(projects,'不存在的工程').includes('data-center-review'),false,'search filters project rows');
const pendingSummary=context.window.ZCenters.summaryHtml({totalRecords:1,confirmedRecords:0,pendingRecords:1,groups:{enhanced:{firstPassRate:null,manualBindingAccuracy:null,faultDetectionRate:null}}});
assert.ok(pendingSummary.includes('待录入'),'missing real measurements stay pending instead of becoming zero');
assert.ok(pendingSummary.includes('不进入汇总'),'pending records are excluded from summary claims');
const confirmedSummary=context.window.ZCenters.summaryHtml({totalRecords:2,confirmedRecords:2,pendingRecords:0,groups:{enhanced:{firstPassRate:50,manualBindingAccuracy:80,faultDetectionRate:75}}});
assert.ok(confirmedSummary.includes('50%')&&confirmedSummary.includes('80%')&&confirmedSummary.includes('75%'),'confirmed aggregate rates are visible');
console.log('PASS: workspace routes, review deep links, escaped content and evidence-safe experiment summaries.');
