<?php
declare(strict_types=1);
use App\Core\{Permission,Router,View,HttpException};
use App\Modules\SmartEye\{Assistant,EyeController};
if (PHP_SAPI!=='cli') exit;
define('BASE_PATH',dirname(__DIR__));
spl_autoload_register(function($c) {
    $file=BASE_PATH.'/app/'.str_replace('\\','/',substr($c,4)).'.php';
    if (is_file($file)) require_once $file;
});
require BASE_PATH.'/app/Core/helpers.php';
function verify($ok) {if (!$ok) throw new RuntimeException('Failed assertion');}
function denied($fn,$code) {
    try {$fn();} catch(HttpException $e) {verify($e->status===$code);return;}
    throw new RuntimeException('Expected denial');
}
putenv('SE_LOCAL_MODEL=');
$grant=new ReflectionProperty(Permission::class,'granted');
$grant->setValue(null,['smarteye.view'=>'all','smarteye.camera'=>'all']);
// Isolate from finance manifests that read MariaDB on load.
$dir=BASE_PATH.'/app/Modules/SmartEye';
$m=require $dir.'/module.php';
(new ReflectionProperty(App\Core\Modules::class,'modules'))->setValue(null,
    ['smarteye'=>$m+['dir'=>$dir,'namespace'=>'App\\Modules\\SmartEye']]);
Router::load();
verify(Router::routeAccess('eye.export')==='smarteye.export');
verify(Router::match('POST','/ai-center/ask')[0]['access']==='smarteye.ask');
denied(fn()=>(new EyeController)->download(),403);
denied(fn()=>(new EyeController)->evidence(),403);
denied(fn()=>(new EyeController)->locate(),403);
verify(Router::routeAccess('eye.locate')==='smarteye.locate');
verify(Router::routeAccess('eye.evidence')==='smarteye.evidence');
denied(fn()=>EyeController::filters(['camera'=>26]),422);
denied(fn()=>EyeController::filters(['end'=>'2027-02-30']),422);
$state=['cameras'=>[['name'=>'A','online'=>true],['name'=>'B','online'=>false]]];
$report=['rows'=>[],'review'=>[],'activity'=>[],'truncated'=>false];
verify(str_contains(Assistant::answer('كام كاميرا شغالة؟',[],[],$state,$report)[0],'1 من 2'));
$metrics=[['metric_key'=>'employees_active','metric'=>'Employees','value'=>12,'unit'=>'Staff','definition'=>'Active']];
$links=['employees_active'=>'/employees'];
verify(str_contains(Assistant::answer('عدد الموظفين',$metrics,$links,null,null)[0],'12'));
$tabs=['overview'=>'AI Overview','wall'=>'Live cameras','reports'=>'Camera reports','audit'=>'ERP activity','review'=>'Event review','location'=>'Last verified sighting','ask'=>'AI Assistant'];
foreach ($tabs as $tab=>$label) {
    $html=View::partial('smarteye::index',compact('tab','tabs','state','report','metrics','links')+
        ['f'=>EyeController::filters([]),'cams'=>[],'live'=>true,'online'=>1,'rows'=>[],'review'=>[],'activity'=>[],
        'answer'=>'<script>alert(42)</script>','q'=>'test','sources'=>[]]);
    verify(str_contains($html,'Smart Eye') && !str_contains($html,'<script>alert') && !str_contains($html,'Download CSV'));
}
$grant->setValue(null,['smarteye.view'=>'all','smarteye.camera'=>'own']);
denied(fn()=>(new EyeController)->frames(),403);
if (getenv('SE_TEST_EXPORT')==='1') {
    $grant->setValue(null,['smarteye.view'=>'all','smarteye.camera'=>'all','smarteye.export'=>'all']);
    $_GET=['start'=>'2027-01-01','end'=>'2027-01-01'];
    (new EyeController)->download();
    exit;
}
echo "PASS routes, six views, date/camera validation, permission denial, escaping and Arabic queries\n";
