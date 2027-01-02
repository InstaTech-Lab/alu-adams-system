// JS behavior simulation using the actual ERP wall script, no live camera or browser.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

class Element {
  constructor() {
    this.children=[]; this.hidden=false; this.disabled=false; this.attrs={}; this.dataset={}; this.listeners={};
    this.style={setProperty:(k,v)=>this.style[k]=v}; this.classes=new Set();
    this.classList={remove:k=>this.classes.delete(k),toggle:k=>this.classes.has(k)?this.classes.delete(k):this.classes.add(k)};
  }
  append(...items){this.children.push(...items)}
  replaceChildren(){this.children=[]}
  get firstChild(){return this.children[0]}
  get lastChild(){return this.children.at(-1)}
  addEventListener(k,fn){this.listeners[k]=fn}
  setAttribute(k,v){this.attrs[k]=v}
  removeAttribute(k){delete this.attrs[k]}
  click(){return this.onclick?.()??this.listeners.click?.()}
  scrollIntoView(){}
}
async function main(){
 const elements=Object.fromEntries(['grid','health','eye-wall','wall-layout','wall-tv','wall-mode-status','wall-prev','wall-next','wall-page','eye-alerts'].map(k=>[k,new Element()]));
 elements['wall-layout'].value='5';
 const doc={getElementById:k=>elements[k],createElement:()=>new Element(),fullscreenElement:null,addEventListener(){}};
 elements['eye-wall'].requestFullscreen=async()=>{doc.fullscreenElement=elements['eye-wall']};
 doc.exitFullscreen=async()=>{doc.fullscreenElement=null};
 const code=fs.readFileSync(path.resolve(__dirname,'../app/Modules/SmartEye/views/index.php'),'utf8').match(/<script>\s*\(\(\)=>\{\s*const grid=([\s\S]*?)<\/script>/)[0].replace(/^<script>|<\/script>$/g,'');
 const cameraList=Array.from({length:25},(_,i)=>({id:i+1,name:'Camera '+(i+1),online:true,jpg:null}));
 vm.runInNewContext(code,{document:doc,fetch:async()=>({ok:true,json:async()=>({cameras:cameraList,alerts:[{camera:24,title:'Review',at:new Date().toISOString()}]})}),AbortSignal,Date,setTimeout:()=>0});
 await new Promise(setImmediate);
 const grid=elements.grid,layout=elements['wall-layout'],label=elements['wall-page'];
 const visible=()=>grid.children.filter(e=>!e.hidden);
 assert.equal(visible().length,25);
 layout.value='2'; layout.listeners.change(); assert.equal(visible().length,4);
 elements['wall-next'].click();assert.equal(label.textContent,'2 / 7');
 assert.equal(visible()[0].lastChild.textContent,'Camera 5');
 elements['eye-alerts'].children[0].click();assert.equal(label.textContent,'6 / 7');
 assert(visible().some(e=>e.classes.has('big') && e.lastChild.textContent.startsWith('Camera 24')));
 layout.value='1';layout.listeners.change();assert.equal(visible().length,1);
 await elements['wall-tv'].click();assert.equal(elements['wall-tv'].attrs['aria-pressed'],'true');
 await elements['wall-tv'].click();assert.equal(elements['wall-tv'].attrs['aria-pressed'],'false');
 console.log('PASS wall behavior simulation: layouts, paging, alert focus and fullscreen');
}
main().catch(e=>{console.error(e);process.exitCode=1});
