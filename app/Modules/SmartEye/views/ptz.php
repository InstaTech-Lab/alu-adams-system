<?php
use App\Core\Csrf;
use App\Modules\SmartEye\PtzController;
// This view is only included on the existing Smart Eye Live Wall.
?>
<article id="ptz-control" data-list="<?= e(route('eye.ptz.cameras')) ?>" data-command="<?= e(route('eye.ptz.command')) ?>">
<h2><?= e(t('PTZ cameras · manual control')) ?></h2>
<p>التحكم اليدوي في الكاميرات المتحركة المصرح بها فقط. كل ضغطة تحرك الكاميرا لفترة قصيرة، ولا يوجد تحريك تلقائي. تأكد من ظهور البث بعد كل حركة.</p>
<form id="ptz-form" method="post" action="<?= e(route('eye.ptz.command')) ?>">
<input type="hidden" name="_token" value="<?= e(Csrf::token()) ?>">
<label for="ptz-camera">الكاميرا</label><select id="ptz-camera" name="camera" disabled>
<option value="">تحميل الكاميرات المصرح بها...</option>
</select>
<div role="group" aria-label="أوامر تحريك الكاميرا">
<?php foreach(['up'=>'أعلى','down'=>'أسفل','left'=>'يسار','right'=>'يمين','zoom_in'=>'تقريب','zoom_out'=>'إبعاد','stop'=>'إيقاف'] as $command=>$text): ?>
<button type="button" data-ptz-command="<?= e($command) ?>" <?= $command==='stop'?'class="go"':'' ?> disabled><?= e($text) ?></button>
<?php endforeach ?>
</div>
<button id="ptz-refresh" type="button">تحديث حالة التحكم</button>
</form>
<p id="ptz-status" aria-live="polite" role="status">لا توجد حركة تلقائية.</p>
</article>
<script>
(()=>{
 const box=document.getElementById('ptz-control'), form=document.getElementById('ptz-form'), camera=document.getElementById('ptz-camera');
 const status=document.getElementById('ptz-status'), refresh=document.getElementById('ptz-refresh');
 const buttons=[...box.querySelectorAll('[data-ptz-command]')], token=form.elements.namedItem('_token').value;
 const names=<?= json_encode(array_column($cams,'name','id'),JSON_HEX_TAG|JSON_HEX_AMP|JSON_HEX_APOS|JSON_HEX_QUOT|JSON_INVALID_UTF8_SUBSTITUTE) ?>;
 let rows=new Map(), sending=false, loading=false;
 function updateControls(){
  const row=rows.get(Number(camera.value)); camera.disabled=sending||loading||rows.size===0;
  refresh.disabled=sending||loading;
  for(const b of buttons)b.disabled=loading||!row||sending||(b.dataset.ptzCommand!=='stop'&&(row.stop_required||row.busy));
  if(!sending&&!loading&&row?.stop_required)status.textContent='يلزم تأكيد الإيقاف أولا قبل السماح بالتحريك.';
 }
 async function list(){
  if(sending||loading)return;
  loading=true;updateControls();
  const previous=camera.value;
  try{
   const res=await fetch(box.dataset.list,{cache:'no-store',credentials:'same-origin',redirect:'error',headers:{'X-Requested-With':'XMLHttpRequest'},signal:AbortSignal.timeout(10000)});
   if(!res.ok)throw Error();
   const value=await res.json();
   rows=new Map(value.cameras.map(row=>[row.id,row]));
   camera.replaceChildren();
   for(const [id] of rows){const opt=document.createElement('option');opt.value=String(id);opt.textContent=names[id]||('كاميرا '+id);camera.append(opt)}
   if(rows.has(Number(previous)))camera.value=previous;
   status.textContent=rows.size?'اختار كاميرا وأمر تحكم واحد.':'لا توجد كاميرات متحركة مصرح بها.';
  }catch{rows.clear();camera.replaceChildren();status.textContent='التحكم غير متاح؛ لم يتم إرسال أمر حركة.'}
  finally{loading=false;updateControls()}
 }
 async function send(command){
  const row=rows.get(Number(camera.value));
  if(!row||sending||loading||document.hidden||((row.stop_required||row.busy)&&command!=='stop'))return;
  sending=true;updateControls();
  status.textContent='جاري انتظار تأكيد الكاميرا...';
  try{
   const body=new URLSearchParams({_token:token,camera:String(row.id),command});
   const res=await fetch(box.dataset.command,{method:'POST',body,cache:'no-store',credentials:'same-origin',redirect:'error',headers:{'X-Requested-With':'XMLHttpRequest'},signal:AbortSignal.timeout(10000)});
   if(!res.ok)throw Error();
   const value=await res.json();
   if(value.status==='stop_requested') {
    row.stop_required=true;status.textContent='تم طلب الإيقاف، لكنه غير مؤكد. تحقق من البث واضغط إيقاف مرة أخرى.';
   }else if(value.status==='stop_acknowledged'||(value.status==='jog_acknowledged'&&command!=='stop')){
    row.stop_required=false;row.busy=false;status.textContent='الكاميرا أقرت الأمر والإيقاف. تحقق بصريا من البث.';
   }else throw Error();
  }catch{
   // No automatic retry. Reserve the next user action for explicit Stop.
   row.stop_required=true;row.busy=false;status.textContent='لم يتم تأكيد النتيجة. تحقق من البث واضغط إيقاف؛ لا تعاود الحركة.';
  }finally{sending=false;updateControls()}
 }
 form.addEventListener('submit',e=>e.preventDefault());
 camera.addEventListener('change',updateControls);
 refresh.addEventListener('click',list);
 for(const button of buttons)button.addEventListener('click',()=>send(button.dataset.ptzCommand));
 list(); // capability query only; never a motion or stop on page load.
})();
</script>
