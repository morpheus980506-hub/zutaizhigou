/* Pure startup/connection state tests. No browser, filesystem navigation or IO. */
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const root=path.resolve(__dirname,'..'),html=fs.readFileSync(path.join(root,'web/index.html'),'utf8');
const bootstrap=html.match(/<script>\s*([\s\S]*?)<\/script>/)[1];
function boot(protocol){const events={},timers=[],elements={entryReason:{textContent:''},entryRetry:{}};const doc={documentElement:{dataset:{}},getElementById:id=>elements[id],addEventListener:(k,fn)=>events[k]=fn};const context={document:doc,location:{protocol,href:'',reload(){}},addEventListener:(k,fn)=>events[k]=fn,setTimeout:fn=>timers.push(fn)};vm.runInNewContext(bootstrap,context);events.DOMContentLoaded();return {events,timers,doc,elements};}
let p=boot('file:');assert.equal(p.doc.documentElement.dataset.entry,'blocked');assert.match(p.elements.entryReason.textContent,/HTML/);p.events.error({target:{tagName:'SCRIPT'}});assert.equal(p.doc.documentElement.dataset.entry,'blocked');
p=boot('http:');p.events['zc:ready']();p.timers.forEach(fn=>fn());assert.equal(p.doc.documentElement.dataset.entry,undefined);
p=boot('http:');p.timers.forEach(fn=>fn());assert.equal(p.doc.documentElement.dataset.entry,'blocked');assert.match(p.elements.entryReason.textContent,/启动窗口/);
p=boot('http:');p.events.error({target:{tagName:'LINK'}});p.events['zc:ready']();assert.equal(p.doc.documentElement.dataset.entry,'blocked');assert.match(p.elements.entryReason.textContent,/资源/);
console.log('PASS: direct-file warning, healthy startup, unavailable-service fallback, missing-asset fallback.');
