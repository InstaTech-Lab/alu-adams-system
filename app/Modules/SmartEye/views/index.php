<?php
use App\Core\{Csrf,Permission};
use App\Modules\SmartEye\EyeController;
$home=route('eye.home');
$txt=fn($v)=>e(t($v));
?>
<style>
.eye{display:grid;gap:18px;min-width:0}.eye nav,.eye form,.eye header{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.eye header{justify-content:space-between}.eye h1,.eye h2{margin:0}.eye nav a,.eye button,.eye .dl{border-radius:9px;padding:10px 15px;font-weight:600;border:1px solid var(--border);text-decoration:none;cursor:pointer;background:var(--bg-surface);color:var(--text)}.eye nav [aria-current],.eye .dl,.eye .go{background:var(--primary);color:var(--white)}.eye .tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(210px,100%),1fr));gap:12px}.eye article,.eye .tile{display:grid;gap:10px;border:1px solid var(--border);padding:18px;border-radius:14px;background:var(--bg-surface);overflow:auto}.eye .tile strong{font-size:26px;color:var(--brand-600)}.eye small,.eye label{color:var(--text-muted)}.eye input,.eye select{display:block;width:100%;padding:10px;border-radius:7px;border:1px solid var(--border);background:var(--bg-surface);color:var(--text)}.eye form{align-items:end}.eye table{width:100%;text-align:start}.eye td,.eye th{text-align:start;padding:10px;border-block-end:1px solid var(--border)}.eye #grid{display:grid;grid-template-columns:repeat(var(--wall-columns,5),minmax(0,1fr));gap:6px}.eye #grid button{padding:5px;background:var(--ink-900);color:var(--white);overflow:hidden}.eye img{width:100%;aspect-ratio:16/9;object-fit:contain}.eye #grid [hidden]{display:none!important}.eye #grid .big{grid-column:1/-1;grid-row:1}.eye .offline{color:var(--danger)}.eye #eye-wall:fullscreen{background:#101c2b;color:white;overflow:auto;padding:20px}.eye #eye-wall:fullscreen button{color:white;background:#233346}.eye #eye-wall:fullscreen #grid{gap:5px}.eye #layout-options select{width:auto}@media(max-width:850px){.eye #grid{grid-template-columns:repeat(var(--wall-columns,2),minmax(0,1fr))}}
</style>
<section class="eye">
<header><div><small>ALU ADAMS · <?= $txt('Operations') ?></small><h1>Smart Eye</h1></div>
<?php if($live): ?><span><?= $state?$txt('Camera service connected'):$txt('Camera service unavailable') ?></span><?php endif ?></header>
<nav><?php foreach($tabs as $k=>$name): ?><a <?= $tab===$k?'aria-current="page"':'' ?> href="<?= e($home.'?tab='.$k) ?>"><?= $txt($name) ?></a><?php endforeach ?></nav>
<?php if($tab==='overview'): ?>
<div class="tiles">
<?php if($live): ?>
<a class="tile" href="<?= e($home) ?>?tab=wall"><?= $txt('Online cameras') ?><strong><?= $state?$online.' / '.count($cams):'—' ?></strong><?= $txt('Open live wall') ?></a>
<a class="tile" href="<?= e($home) ?>?tab=reports"><?= $txt('Camera events today') ?><strong><?= $report?count($rows).($report['truncated']?'+':''):'—' ?></strong><?= $txt('Cairo time') ?></a>
<?php endif ?>
<?php foreach($metrics as $m): ?><a class="tile" href="<?= e($links[$m['metric_key']]) ?>"><?= e($m['metric']) ?><strong><?= (int)$m['value'] ?></strong><small><?= e($m['unit']) ?></small></a><?php endforeach ?>
</div>
<article><h2><?= $txt('My ERP access') ?></h2>
<div class="tiles"><?php foreach(['inventory.index'=>'Warehouse stock','employees.index'=>'Employees','settings.index'=>'Settings'] as $routeName=>$label):
$access=\App\Core\Router::routeAccess($routeName); ?>
<?php if($access && can($access)): ?><a href="<?= e(route($routeName)) ?>"><?= $txt($label) ?> ↗</a><?php else: ?><small><?= $txt($label) ?> · <?= $txt('Restricted') ?></small><?php endif ?>
<?php endforeach ?></div></article>
<?php if(!$metrics): ?><small><?= $txt('No accessible ERP indicators.') ?></small><?php endif ?>
<?php elseif($tab==='audit'): ?>
<h2><?= $txt('ERP audit findings · review required') ?></h2>
<?php if(!isset($audit['rows'])): ?><p><?= $txt('Audit feed unavailable') ?></p><?php elseif(!$audit['rows']): ?><p><?= $txt('No findings in recorded events today; this does not confirm full ERP coverage') ?></p><?php else: ?>
<table><thead><tr><th><?= $txt('Time') ?></th><th><?= $txt('Action') ?></th><th><?= $txt('Finding') ?></th></tr></thead><tbody>
<?php foreach($audit['rows'] as $a):foreach($a['findings'] as $finding): ?><tr><td><?= e($a['at']) ?></td><td><?= e($a['action']) ?></td><td><?= e($finding['priority'].' · '.$finding['title']) ?></td></tr><?php endforeach;endforeach ?>
</tbody></table><?php if($audit['truncated']??false): ?><small><?= $txt('Results truncated') ?></small><?php endif;endif ?>
<h2><?= $txt('Latest ERP activity · up to 40 records') ?></h2>
<table><thead><tr><th><?= $txt('Time') ?></th><th><?= $txt('Record type') ?></th><th><?= $txt('Action') ?></th></tr></thead><tbody>
<?php foreach ($activity as $a): ?><tr><td><?= e($a['created_at']) ?></td><td><?= e($a['entity_type']) ?></td><td><?= e($a['action']) ?></td></tr><?php endforeach ?>
</tbody></table>
<?php elseif($tab==='review'): ?>
<h2><?= $txt('Latest 50 events today · supervisor review only') ?></h2>
<?php if (!$report): ?><p><?= $txt('Service unavailable') ?></p><?php endif ?>
<table><thead><tr><?php foreach(['Time','Camera','Event','Verified staff code','Check'] as $label): ?><th><?= $txt($label) ?></th><?php endforeach ?></tr></thead><tbody>
<?php foreach ($review as [$at,$camera,$kind,$code,$check]): ?><tr><td><?= e($at) ?></td><td><?= (int)$camera ?></td><td><?= $txt(EyeController::TYPES[$kind]??'Review') ?></td><td><?= e((string)$code) ?></td><td><?= $txt($check) ?></td></tr><?php endforeach ?>
</tbody></table>
<?php elseif($tab==='location'): ?>
<article><h2><?= $txt('Last verified sighting') ?></h2>
<p><?= $txt('Last verified camera observation only. Not a live position; ambiguous or missing sightings are not guessed.') ?></p>
<form id="location-query" method="post" action="<?= e(route('eye.locate')) ?>">
<input type="hidden" name="_token" value="<?= e(Csrf::token()) ?>">
<label><?= $txt('Employee code') ?><input name="code" required maxlength="60" autocomplete="off"></label><button type="submit"><?= $txt('Search') ?></button>
</form><p id="location-result" aria-live="polite"></p></article>
<script>
(()=>{const form=document.getElementById('location-query'),out=document.getElementById('location-result');let running=false;
form.onsubmit=async e=>{e.preventDefault();if(running)return;running=true;out.textContent='جاري الاستعلام…';
try{const r=await fetch(form.action,{method:'POST',body:new FormData(form),cache:'no-store',headers:{'X-Requested-With':'XMLHttpRequest'},signal:AbortSignal.timeout(7000)});
if(!r.ok)throw Error();const v=await r.json();
if(v.status==='last_seen')out.textContent='آخر ظهور موثق: '+v.camera_name+' · '+new Date(v.seen_at).toLocaleString('ar-EG',{timeZone:'Africa/Cairo'})+(v.stale?' · قديم، المكان الحالي غير مؤكد':' · لا يمثل مكانا لحظيا');
else if(v.status==='ambiguous')out.textContent='ظهور متعارض، لا يمكن تحديد المكان بثقة.';
else out.textContent='لا يوجد ظهور موثق في آخر 24 ساعة.';
}catch{out.textContent='الاستعلام غير متاح أو السجل غير مصرح به.'}finally{running=false}}})();
</script>
<?php elseif($tab==='ask'): ?>
<article><h2><?= $txt('Ask about your ERP') ?></h2>
<form method="post" action="<?= e(route('eye.ask')) ?>"><input type="hidden" name="_token" value="<?= e(Csrf::token()) ?>">
<label style="flex:1;min-width:180px" for="eye-q"><?= $txt('Question or record number') ?><input id="eye-q" required minlength="2" maxlength="220" name="question" dir="auto" value="<?= e($q) ?>"></label><button class="go"><?= $txt('Ask') ?></button></form>
<div><?php foreach(['How many cameras are online?','Active projects count','General summary','External processing scrap','Supplier receipt quality and timeliness'] as $sample): ?><button type="button" onclick="document.getElementById('eye-q').value=this.textContent"><?= $txt($sample) ?></button> <?php endforeach ?></div>
<?php if($answer!==''): ?><p style="white-space:pre-line" dir="auto"><?= e($answer) ?></p><?php foreach($sources as $i=>$r): ?><a href="<?= e($r['url']) ?>"><?= $i+1 ?>. <?= e($r['title']) ?> <small><?= e($r['subtitle']??'') ?></small></a><?php endforeach;endif ?>
</article>
<?php elseif($tab==='wall'): ?>
<section id="eye-wall">
<div id="layout-options" style="display:flex;gap:12px;align-items:center;flex-wrap:wrap">
<label for="wall-layout"><?= $txt('Camera layout') ?></label>
<select id="wall-layout"><option value="1">1 × 1</option><option value="2">2 × 2</option><option value="3">3 × 3</option><option value="4">4 × 4</option><option value="5" selected>5 × 5</option></select>
<button id="wall-prev" type="button" aria-label="Previous camera page">‹</button><span id="wall-page" aria-live="polite"></span><button id="wall-next" type="button" aria-label="Next camera page">›</button>
<button id="wall-tv" type="button"><?= $txt('TV Mode') ?></button>
<span id="wall-mode-status" aria-live="polite"></span>
</div>
<?php if(\App\Modules\SmartEye\PtzController::enabled()): ?>
<?= \App\Core\View::partial('smarteye::ptz',['cams'=>$cams]) ?>
<?php endif ?>
<small id="health"><?= $txt('Preview · select a camera to enlarge') ?></small>
<div id="eye-alerts" aria-live="polite"></div>
<div id="grid"  data-url="<?= e(route('eye.frames')) ?>"></div></section>
<script>
(()=>{
 const grid=document.getElementById('grid'), status=document.getElementById('health'), cards=new Map();
 const wall=document.getElementById('eye-wall'), layout=document.getElementById('wall-layout'), tv=document.getElementById('wall-tv');
 let page=0;const prev=document.getElementById('wall-prev'),next=document.getElementById('wall-next'),pageLabel=document.getElementById('wall-page');
 const size=()=>Number(layout.value)**2;
 const ordered=()=>[...cards.entries()].sort((a,b)=>a[0]-b[0]);
 function paginate(){const entries=ordered(), pages=Math.max(1,Math.ceil(entries.length/size()));page=Math.max(0,Math.min(page,pages-1));entries.forEach(([,b],i)=>{b.hidden=i<page*size()||i>=(page+1)*size()});prev.disabled=page===0;next.disabled=page>=pages-1;pageLabel.textContent=(page+1)+' / '+pages}
 function clearFocus(){for(const b of cards.values())b.classList.remove('big')}
 prev.onclick=()=>{page--;clearFocus();paginate()};next.onclick=()=>{page++;clearFocus();paginate()};
 layout.addEventListener('change',()=>{if(/^[1-5]$/.test(layout.value)){grid.style.setProperty('--wall-columns',layout.value);page=0;clearFocus();paginate()}});
 grid.style.setProperty('--wall-columns',layout.value);
 const syncTV=()=>tv.setAttribute('aria-pressed',String(document.fullscreenElement===wall));
 tv.addEventListener('click',async()=>{const status=document.getElementById('wall-mode-status');try{if(document.fullscreenElement===wall)await document.exitFullscreen();else if(wall.requestFullscreen)await wall.requestFullscreen();else throw Error();status.textContent=''}catch{status.textContent='Fullscreen unavailable'}syncTV()});
 document.addEventListener('fullscreenchange',syncTV);syncTV();
 async function update(){
  try{
   if(document.hidden)return;
   const res=await fetch(grid.dataset.url,{cache:'no-store',headers:{'X-Requested-With':'XMLHttpRequest'},signal:AbortSignal.timeout(6000)});
   if(!res.ok)throw Error();
   const {cameras,alerts=[]}=await res.json();
   const recent=alerts.filter(a=>Date.now()-Date.parse(a.at)<60000 && Date.now()>=Date.parse(a.at));
   const list=document.getElementById('eye-alerts');
   list.replaceChildren();
   for(const alert of recent.slice(0,5)){
    const link=document.createElement('button');
    link.type='button';link.textContent='#'+alert.camera+' · '+alert.title;
    link.onclick=()=>{const i=ordered().findIndex(([id])=>id===alert.camera);if(i>=0){page=Math.floor(i/size());paginate();cards.get(alert.camera)?.click()}};
    list.append(link);
   }
   for(const c of cameras){
    if(!cards.has(c.id)){
     const b=document.createElement('button'); b.type='button';
     b.append(document.createElement('img'),document.createElement('span'));
     b.onclick=()=>{for(const x of cards.values())if(x!==b)x.classList.remove('big');b.classList.toggle('big');grid.scrollIntoView({block:'start'})};
     cards.set(c.id,b);grid.append(b);
    }
    const b=cards.get(c.id),im=b.firstChild; im.alt=c.name;
    const flagged=recent.some(a=>a.camera===c.id);
    b.style.outline=flagged?'3px solid var(--danger, currentColor)':'';
    if(c.jpg)im.src='data:image/jpeg;base64,'+c.jpg;else im.removeAttribute('src');
    b.lastChild.textContent=c.name+(flagged?' · !':'')+(c.online?'':' · Offline');
   }
   for(const [id,b] of cards)if(!cameras.some(c=>c.id===id)){b.remove();cards.delete(id)}
   paginate();status.textContent=cameras.filter(c=>c.online).length+' / '+cameras.length+' online · '+new Date().toLocaleTimeString();
  }catch{document.getElementById('eye-alerts').replaceChildren();grid.replaceChildren();cards.clear();paginate();status.textContent='Preview unavailable'}
  finally{setTimeout(update,1000)}
 }
 paginate();update();
})();
</script>
<?php else: ?>
<form action="<?= e($home) ?>" method="get"><input type="hidden" name="tab" value="reports">
<?php foreach(['start'=>'From','end'=>'Through'] as $k=>$label): ?><label for="eye-<?= $k ?>"><?= $txt($label) ?><input id="eye-<?= $k ?>" type="date" required name="<?= $k ?>" value="<?= e($f[$k]) ?>"></label><?php endforeach ?>
<label for="eye-c"><?= $txt('Camera') ?><select id="eye-c" name="camera"><option value="0"><?= $txt('All cameras') ?></option><?php foreach($cams as $c): ?><option value="<?= (int)$c['id'] ?>" <?= $f['camera']==$c['id']?'selected':'' ?>><?= e($c['name']) ?></option><?php endforeach ?></select></label>
<label for="eye-kind"><?= $txt('Event') ?><select id="eye-kind" name="kind"><option value=""><?= $txt('All events') ?></option><?php foreach(EyeController::TYPES as $k=>$name): ?><option value="<?= e($k) ?>" <?= $k===$f['kind']?'selected':'' ?>><?= $txt($name) ?></option><?php endforeach ?></select></label>
<button class="go"><?= $txt('Filter') ?></button>
<?php if($report && !$report['truncated'] && Permission::scope('smarteye.export')==='all'): ?><a class="dl" href="<?= e(route('eye.export').'?'.http_build_query($f)) ?>"><?= $txt('Download CSV') ?></a><?php endif ?></form>
<?php endif ?>
<?php if($live && in_array($tab,['overview','reports'],true)): ?>
<article><h2><?= $txt('Camera events for review') ?></h2>
<?php if(!$report): ?><?= $txt('History unavailable') ?><?php elseif(!$rows): ?><?= $txt('No events in this period') ?><?php else: ?>
<small><?= $txt('Showing latest records') ?> · <?= min(count($rows),$tab==='overview'?8:100) ?> / <?= count($rows) ?><?= $report['truncated']?$txt('+ Narrow filters to export'):'' ?></small>
<table><thead><tr><th><?= $txt('Cairo time') ?></th><th><?= $txt('Camera') ?></th><th><?= $txt('Event') ?></th><th><?= $txt('Evidence') ?></th></tr></thead><tbody>
<?php foreach(array_slice($rows,0,$tab==='overview'?8:100) as $r): ?><tr><td><?= e($r['at']) ?></td><td><?= (int)$r['camera'] ?></td><td><?= $txt(EyeController::TYPES[$r['kind']]??'Review') ?></td><td><?php if(($r['has_evidence']??false) && Permission::scope('smarteye.evidence')==='all'): ?><a target="_blank" rel="noopener noreferrer" href="<?= e(route('eye.evidence').'?'.http_build_query(['id'=>$r['id']])) ?>"><?= $txt('View evidence') ?></a><?php else: ?>—<?php endif ?></td></tr><?php endforeach ?>
</tbody></table><?php endif ?></article><?php endif ?>
</section>
