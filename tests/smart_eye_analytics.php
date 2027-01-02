<?php
declare(strict_types=1);
use App\Core\{Permission,Router};
use App\Modules\SmartEye\{Analytics,Assistant};

if (PHP_SAPI!=='cli') exit;
define('BASE_PATH',dirname(__DIR__));
spl_autoload_register(function($c) {
    $file=BASE_PATH.'/app/'.str_replace('\\','/',substr($c,4)).'.php';
    if (is_file($file)) require_once $file;
});
require BASE_PATH.'/app/Core/helpers.php';
function verify($ok,string $label): void {if(!$ok) throw new RuntimeException($label);}
putenv('SE_LOCAL_MODEL=');
$_SESSION=['user_id'=>71];
// Use the real source register manifests and their actual scope factories; no database load.
$modules=[];
(new ReflectionProperty(App\Core\Lang::class,"lines"))->setValue(null,[]);
foreach(['SmartEye','Processing','Receiving','Orders'] as $dir) {
    $path=BASE_PATH.'/app/Modules/'.$dir;
    $m=require $path.'/module.php';
    $modules[$m['key']]=$m+['dir'=>$path,'namespace'=>'App\\Modules\\'.$dir];
}
(new ReflectionProperty(App\Core\Modules::class,'modules'))->setValue(null,$modules);
Router::load();
$grant=new ReflectionProperty(Permission::class,'granted');
$all=array_fill_keys(['smarteye.view','smarteye.ask','inventory.processing.view','inventory.view','vendors.view','materials.view','inventory.grn.view','purchases.po.view'],'all');
$own=$all;
foreach(['inventory.processing.view','inventory.view','vendors.view','materials.view','inventory.grn.view','purchases.po.view'] as $key)$own[$key]='own';
$grant->setValue(null,$all);$plans=[];
foreach(['scrap','suppliers'] as $topic)$plans[$topic]['all']=Analytics::plan($topic);
$grant->setValue(null,$own);
foreach(['scrap','suppliers'] as $topic)$plans[$topic]['own']=Analytics::plan($topic);
if (($argv[1]??'')==='--plans') {echo json_encode($plans); exit;}
verify(Analytics::topic('ملخص الهدر')==='scrap','Arabic scrap');
verify(Analytics::topic('تقييم الموردين')==='suppliers','Arabic supplier');
verify(Analytics::topic('External processing scrap')==='scrap','English scrap');
verify(Analytics::topic('Supplier receipt quality and timeliness')==='suppliers','English supplier');
verify(Analytics::topic('Find PRR-2027-12 scrap')===null,'Reference search precedence');
verify(Analytics::topic('vendor bills overdue')===null,'Other KPIs unchanged');
foreach(['scrap'=>'inventory.processing.view','suppliers'=>'inventory.grn.view'] as $topic=>$key) {
    $g=$all;unset($g[$key]);$grant->setValue(null,$g);
    [$answer,$sources]=Analytics::answer($topic,true);
    verify(!$sources && str_contains($answer,'غير متاحة'),'Source denial: '.$topic);
}
$g=$all;unset($g['purchases.po.view']);$grant->setValue(null,$g);
verify(Analytics::answer('suppliers',false)[1]===[],'PO denial');
$g=$all;unset($g['vendors.view']);$grant->setValue(null,$g);
verify(Assistant::answer('تقييم الموردين',[],[],null,null)[1]===[],'Assistant integration fail closed');
$grant->setValue(null,$all);
[$msg,$sources]=Analytics::format('scrap',true,$plans['scrap']['all'],[
 ['source_code'=>'A','target_code'=>'B','unit'=>'kg','scrap'=>'2.003','accepted'=>'10.000','n'=>2,'evidence_id'=>3],
 ['source_code'=>'A','target_code'=>'C','unit'=>'piece','scrap'=>'1.000','accepted'=>'4.000','n'=>1,'evidence_id'=>4],
]);
verify(str_contains($msg,'2.003')&&str_contains($msg,'1.000')&&str_contains($msg,'kg')&&str_contains($msg,'piece')&&str_contains($msg,'لا تقيس هدر المصنع كله'),'No mixed quantity or overclaim');
verify($sources[1]['url']==='/processing-returns/3' && $sources[2]['url']==='/processing-returns/4','Evidence links');
[$msg,$sources]=Analytics::format('suppliers',false,$plans['suppliers']['all'],[['vendor_name'=>'Example','n'=>3,'rejected_lines'=>2,'late_lines'=>1,'evidence_id'=>7]]);
verify(str_contains($msg,'not measured')&&str_contains($msg,'with rejection 2')&&str_contains($msg,'after expected date 1')&&$sources[1]['url']==='/goods-receipts/7','Supplier definition and evidence');
[$msg,$sources]=Analytics::format('scrap',false,$plans['scrap']['all'],[]);
verify(!$sources&&str_contains($msg,'does not establish zero'),'No false zero');
[$msg,$sources]=Analytics::format('scrap',false,$plans['scrap']['all'],array_fill(0,21,[]));
verify(count($sources)===1&&str_contains($msg,'More than 20 groups'),'No truncated aggregates');
echo "PASS analytics topics, 4 denial checks, source links, independent units, limitations and empty/truncated evidence\n";
