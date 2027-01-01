<?php
use App\Core\{Csrf,Permission};
use App\Modules\SmartEye\EyeController;
$home=route('eye.home');
$txt=fn($v)=>e(t($v));
?>
<style>
.eye{display:grid;gap:18px;min-width:0}.eye nav,.eye form,.eye header{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.eye header{justify-content:space-between}.eye h1,.eye h2{margin:0}.eye nav a,.eye button,.eye .dl{border-radius:9px;padding:10px 15px;font-weight:600;border:1px solid var(--border);text-decoration:none;cursor:pointer;background:var(--bg-surface);color:var(--text)}.eye nav [aria-current],.eye .dl,.eye .go{background:var(--primary);color:var(--white)}.eye .tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(210px,100%),1fr));gap:12px}.eye article,.eye .tile{display:grid;gap:10px;border:1px solid var(--border);padding:18px;border-radius:14px;background:var(--bg-surface);overflow:auto}.eye .tile strong{font-size:26px;color:var(--brand-600)}.eye small,.eye label{color:var(--text-muted)}.eye input,.eye select{display:block;width:100%;padding:10px;border-radius:7px;border:1px solid var(--border);background:var(--bg-surface);color:var(--text)}.eye form{align-items:end}.eye table{width:100%;text-align:start}.eye td,.eye th{text-align:start;padding:10px;border-block-end:1px solid var(--border)}.eye #grid{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:6px}.eye #grid button{padding:5px;background:var(--ink-900);color:var(--white);overflow:hidden}.eye img{width:100%;aspect-ratio:16/9;object-fit:contain}.eye #grid .big{grid-column:1/-1;grid-row:1}.eye .offline{color:var(--danger)}@media(max-width:850px){.eye #grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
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
<?php elseif($tab==='ask'): ?>
<article><h2><?= $txt('Ask about your ERP') ?></h2>
<form method="post" action="<?= e(route('eye.ask')) ?>"><input type="hidden" name="_token" value="<?= e(Csrf::token()) ?>">
<label style="flex:1;min-width:180px" for="eye-q"><?= $txt('Question or record number') ?><input id="eye-q" required minlength="2" maxlength="220" name="question" dir="auto" value="<?= e($q) ?>"></label><button class="go"><?= $txt('Ask') ?></button></form>
<div><?php foreach(['How many cameras are online?','Active projects count','General summary'] as $sample): ?><button type="button" onclick="document.getElementById('eye-q').value=this.textContent"><?= $txt($sample) ?></button> <?php endforeach ?></div>
<?php if($answer!==''): ?><p style="white-space:pre-line" dir="auto"><?= e($answer) ?></p><?php foreach($sources as $i=>$r): ?><a href="<?= e($r['url']) ?>"><?= $i+1 ?>. <?= e($r['title']) ?> <small><?= e($r['subtitle']??'') ?></small></a><?php endforeach;endif ?>
</article>
<?php elseif($tab==='wall'): ?>
<small id="health"><?= $txt('Preview · select a camera to enlarge') ?></small>
<div id="eye-alerts" aria-live="polite"></div>
<div id="grid"  data-url="<?= e(route('eye.frames')) ?>"></div>
<script>
(()=>{
 const grid=document.getElementById('grid'), status=document.getElementById('health'), cards=new Map();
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
    link.onclick=()=>cards.get(alert.camera)?.click();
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
   status.textContent=cameras.filter(c=>c.online).length+' / '+cameras.length+' online · '+new Date().toLocaleTimeString();
  }catch{document.getElementById('eye-alerts').replaceChildren();grid.replaceChildren();cards.clear();status.textContent='Preview unavailable'}
  finally{setTimeout(update,1000)}
 }
 update();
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
<table><thead><tr><th><?= $txt('Cairo time') ?></th><th><?= $txt('Camera') ?></th><th><?= $txt('Event') ?></th></tr></thead><tbody>
<?php foreach(array_slice($rows,0,$tab==='overview'?8:100) as $r): ?><tr><td><?= e($r['at']) ?></td><td><?= (int)$r['camera'] ?></td><td><?= $txt(EyeController::TYPES[$r['kind']]??'Review') ?></td></tr><?php endforeach ?>
</tbody></table><?php endif ?></article><?php endif ?>
</section>
