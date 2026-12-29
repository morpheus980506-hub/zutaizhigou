/* Dependency-free contract tests for explicit frontend control commands. */
'use strict';
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..');
const project=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/runtime-project.json'),'utf8'));
const writes=[];let rejectNext=false;
const context={window:{},console,Date,Map,Set,setInterval,clearInterval,setTimeout,clearTimeout,fetch:async(url,request)=>{
  if(rejectNext){rejectNext=false;throw new Error('simulated network failure');}
  const body=JSON.parse(request.body);assert.equal(body.baseRevision,7,'commands include the loaded configuration revision');
  const updates=body.values;writes.push(updates);
  return {ok:true,json:async()=>({ok:true,liveValues:updates})};
}};
vm.runInNewContext(fs.readFileSync(path.join(root,'web/assets/runtime.js'),'utf8'),context);
const Engine=context.window.ZRuntime.Engine;
(async()=>{
  const engine=new Engine(project);
  engine.values['P01.RUN']=0;
  await engine.setPoint('VFD01.FREQ',25);
  assert.deepEqual(Object.keys(writes.at(-1)),['VFD01.FREQ']);
  assert.equal(engine.snapshot().values['P01.RUN'],0,'setting frequency must not start a stopped pump');
  assert.equal(engine.snapshot().values['VFD01.FREQ'],25);
  await engine.setPoint('P01.RUN',1);
  assert.equal(engine.snapshot().values['P01.RUN'],1);
  assert.equal(engine.snapshot().values['VFD01.FREQ'],25,'explicit start keeps the applied nonzero setting');
  await engine.setPoint('VFD01.FREQ',0);
  assert.equal(engine.snapshot().values['P01.RUN'],1,'frequency command does not implicitly send a stop command');
  const before=engine.snapshot().values['VFD01.FREQ'];rejectNext=true;
  await assert.rejects(()=>engine.setPoint('VFD01.FREQ',35),/simulated network failure/);
  assert.equal(engine.snapshot().values['VFD01.FREQ'],before,'failed writes leave the applied value intact');
  await assert.rejects(()=>engine.setPoint('G01.P',100),/只读/);
  for(const value of ['',null,NaN,Infinity,-1,51])await assert.rejects(()=>engine.setPoint('VFD01.FREQ',value),/有效数值|量程/);
  await engine.setPoint('VFD01.FREQ',25.05);
  assert.equal(engine.snapshot().values['VFD01.FREQ'],25.05,'valid precision is preserved');
  const first=engine.setPoint('VFD01.FREQ',20);
  await assert.rejects(()=>engine.setPoint('VFD01.FREQ',30),/尚未完成/);
  await first;
  engine.destroy();
  console.log('PASS: explicit start/stop, independent setpoints, retained applied value on failure, read-only rejection.');
})().catch(error=>{console.error(error);process.exitCode=1;});
