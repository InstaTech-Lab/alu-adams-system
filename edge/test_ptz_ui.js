// Actual SmartEye PTZ script with DOM/fetch fixtures. No real camera, HTTP or browser.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
class E{
 constructor(){this.children=[];this.disabled=false;this.value='';this.textContent='';this.events={};this.dataset={}}
 append(o){this.children.push(o);if(!this.value)this.value=o.value}
 replaceChildren(){this.children=[];this.value=''}
 addEventListener(k,f){this.events[k]=f}
}
(async()=>{
 const ids=Object.fromEntries(['ptz-control','ptz-form','ptz-camera','ptz-status','ptz-refresh'].map(k=>[k,new E()]));
 const buttons=['up','down','left','right','zoom_in','zoom_out','stop'].map(k=>{let b=new E();b.dataset.ptzCommand=k;return b;});
 const box=ids['ptz-control'];box.dataset={list:'/list',command:'/command'};box.querySelectorAll=()=>buttons;
 ids['ptz-form'].elements={namedItem:()=>({value:'csrf-fixture'})};
 const doc={hidden:false,getElementById:k=>ids[k],createElement:()=>new E()};
 let response='stop_acknowledged', listResult={cameras:[{id:1,stop_required:true,busy:false}]}, calls=[];
 const fetch=async(url,opts)=>{calls.push([url,opts.method,opts.body?.toString()]);
     if(url==='/list')return {ok:true,json:async()=>listResult};
     return response==='error'?{ok:false}:{ok:true,json:async()=>({status:response})};};
 let code=fs.readFileSync(path.resolve(__dirname,'../app/Modules/SmartEye/views/ptz.php'),'utf8').match(/<script>([\s\S]*?)<\/script>/)[1];
 code=code.replace(/<\?= json_encode\([^\n]*\) \?>/,'{"1":"PTZ fixture"}');
 vm.runInNewContext(code,{document:doc,URLSearchParams,fetch,AbortSignal});
 await new Promise(setImmediate);
 assert.equal(calls.length,1);assert.equal(calls[0][0],'/list');
 const stop=buttons.find(b=>b.dataset.ptzCommand==='stop'),left=buttons.find(b=>b.dataset.ptzCommand==='left');
 assert.ok(left.disabled&&!stop.disabled);
 await left.events.click();assert.equal(calls.length,1); // handler defends disabled controls
 await stop.events.click();assert.equal(calls[1][2],'_token=csrf-fixture&camera=1&command=stop');
 assert.ok(!left.disabled);
 response='jog_acknowledged';await left.events.click();assert.match(calls[2][2],/command=left$/);
 response='error';await left.events.click();assert.equal(calls.length,4);assert.ok(left.disabled&&!stop.disabled);
 await left.events.click();assert.equal(calls.length,4); // no auto retry
 response='stop_requested';await stop.events.click();assert.ok(left.disabled);
 response='stop_acknowledged';await stop.events.click();assert.ok(!left.disabled);
 doc.hidden=true;await left.events.click();assert.equal(calls.length,6);
 console.log('PASS PTZ UI initial read-only query, explicit Stop, bounded click-only motion, motion blocked after uncertainty; no auto-retry');
})().catch(e=>{console.error(e);process.exitCode=1});
