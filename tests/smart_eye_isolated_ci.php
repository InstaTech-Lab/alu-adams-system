<?php
declare(strict_types=1);
// Disposable GitHub runner only. Never run on a factory or production database.
require dirname(__DIR__) . '/app/bootstrap.php';
use App\Core\{App,Auth,DB,Env,Permission,Router};
use App\Modules\Dashboard\MetricRepository;
use App\Modules\SmartEye\ReviewRepository;
if (getenv('SMART_EYE_CI') !== '1' || Env::get('APP_ENV') !== 'local' || Env::get('DB_HOST') !== 'db' || Env::get('DB_NAME') !== 'aluadams') {
    throw new RuntimeException('Isolated CI only');
}
ob_start();
function ok(bool $on,string $msg): void {
    if (!$on) throw new RuntimeException($msg);
    echo "PASS $msg\n";
}
function actor(int $id): void {
    $_SESSION=['user_id'=>$id];
    (new ReflectionClass(Auth::class))->getProperty('user')->setValue(null,null);
    (new ReflectionClass(Auth::class))->getProperty('loaded')->setValue(null,false);
    Permission::reset();
}
function sid(int $id): array {
    session_id('');
    App::startSession();
    $_SESSION=['user_id'=>$id,'last_seen'=>time(),'session_version'=>1,'_csrf'=>bin2hex(random_bytes(32))];
    $out=[session_id(),$_SESSION['_csrf']];
    session_write_close();
    return $out;
}
function request(string $url, array $headers=[],?string $payload=null): array {
    $ctx=stream_context_create(['http'=>['method'=>$payload===null?'GET':'POST','header'=>implode("\r\n",$headers),'content'=>$payload??'','ignore_errors'=>true,'follow_location'=>0,'timeout'=>12]]);
    $body=file_get_contents($url,false,$ctx);
    $status=(int)(explode(' ',$http_response_header[0]??'')[1]??0);
    return [$status,(string)$body];
}
function web(string $path,?array $session=null,?string $form=null): array {
    $h=['X-Requested-With: XMLHttpRequest'];
    if ($session) $h[]='Cookie: aluadams_sid='.$session[0];
    if ($form!==null) $h[]='Content-Type: application/x-www-form-urlencoded';
    return request('http://127.0.0.1'.$path,$h,$form);
}
Router::load();
Permission::sync();
$admin=(int)DB::value("SELECT u.id FROM users u JOIN roles r ON r.id=u.role_id WHERE r.is_super=1 LIMIT 1");
ok($admin>0,'fresh MariaDB has installed administrator');
foreach(['smarteye.view','smarteye.camera','smarteye.ask','smarteye.export'] as $p) {
    ok((int)DB::value('SELECT COUNT(*) FROM permissions WHERE `key`=? AND is_active=1',[$p])===1,'permission registered: '.$p);
}
DB::update('users',['must_change_password'=>0],'id=?',[$admin]);
$adminSid=sid($admin); actor($admin);
$before=array_column(MetricRepository::rows(),'value','metric_key');
ok(count($before)===14,'all 14 ERP KPI queries execute on real MariaDB');
$emp=DB::insert('employees',['code'=>'QA-FICTIONAL-001','name'=>'Synthetic employee','hire_date'=>date('Y-m-d'),'created_by'=>$admin]);
$after=array_column(MetricRepository::rows(),'value','metric_key');
ok((int)$after['employees_active']===(int)$before['employees_active']+1,'employee KPI reflects real database insert');
$warehouse=DB::insert('warehouses',['name'=>'QA fictional warehouse']);
$otherWarehouse=DB::insert('warehouses',['name'=>'QA unrelated warehouse']);
$vendor=DB::insert('vendors',['code'=>'QA-V','name'=>'Fictional supplier','category'=>'Aluminium','commercial_register_no'=>'TEST','tax_card_no'=>'TEST']);
$cat=(int)DB::value('SELECT id FROM material_categories LIMIT 1');
$unit=(int)DB::value('SELECT id FROM units LIMIT 1');
$material=DB::insert('materials',['code'=>'QA-SKU','name'=>'Fictional profile','category_id'=>$cat,'unit_id'=>$unit,'default_vendor_id'=>$vendor]);
$otherMat=DB::insert('materials',['code'=>'QA-SKU-2','name'=>'Fictional other profile','category_id'=>$cat,'unit_id'=>$unit,'default_vendor_id'=>$vendor]);
$issue=DB::insert('store_documents',['number'=>'QA-ISSUE-001','kind'=>'issue','warehouse_id'=>$warehouse,'date'=>date('Y-m-d'),'currency'=>'EGP','received_by_name'=>'Fictional recipient','notes'=>'Synthetic CI fixture only','status'=>'posted','created_by'=>$admin]);
$line=DB::insert('store_document_items',['document_id'=>$issue,'material_id'=>$material,'unit'=>'PCS','qty'=>3]);
DB::insert('stock_movements',['material_id'=>$material,'warehouse_id'=>$warehouse,'type'=>'issue','qty'=>-3,'source_type'=>'issue','source_id'=>$issue,'source_line'=>$line]);
$now=(new DateTimeImmutable('now',new DateTimeZone('UTC')))->format(DATE_ATOM);
$record=['id'=>'qa-material','action'=>'material_exit_suspected','camera'=>3,'at'=>$now,'issue_id'=>$issue,'warehouse_id'=>$warehouse,'material_id'=>$material];
$headers=['Authorization: Bearer '.Env::get('SE_KEY'),'Content-Type: application/json'];
$edge='http://127.0.0.1:8765/smart-eye/api/';
[$status,$body]=request($edge.'events/edge',$headers,json_encode($record,JSON_THROW_ON_ERROR));
ok($status===200 && json_decode($body,true)['duplicate']===false,'real bridge accepted a synthetic material-review event');
[$status,$body]=request($edge.'events/edge',$headers,json_encode($record,JSON_THROW_ON_ERROR));
ok($status===200 && json_decode($body,true)['duplicate']===true,'duplicate event stays idempotent');
$employeeRecord=['id'=>'qa-employee','action'=>'station_away','camera'=>7,'at'=>$now,'verified_employee'=>$emp];
ok(request($edge.'events/edge',$headers,json_encode($employeeRecord,JSON_THROW_ON_ERROR))[0]===200,'synthetic employee event accepted');
[$status,$body]=request($edge.'history?start='.date('Y-m-d').'&end='.date('Y-m-d'),['X-SE-View: '.Env::get('SE_VIEW')]);
$rows=json_decode($body,true)['rows']??[];
ok($status===200 && count($rows)===2,'bridge history returns exactly two unique events');
$review=ReviewRepository::review($rows);
$byCamera=array_column($review,null,1);
ok(str_contains($byCamera[3][4],'Posted issue candidate only'),'real stock ledger matches material, voucher and warehouse');
ok($byCamera[7][3]==='QA-FICTIONAL-001','authorized synthetic staff code resolves through real HR');
$bad=$rows[array_search(3,array_column($rows,'camera'),true)];
foreach([['warehouse_id'=>$otherWarehouse],['material_id'=>$otherMat],['issue_id'=>999999999]] as $change) {
    $r=ReviewRepository::review([array_replace($bad,$change)]);
    ok(!str_contains($r[0][4],'Posted issue candidate only'),'mismatched context fails closed');
}
DB::update('store_document_items',['deleted_at'=>date('Y-m-d H:i:s')],'id=?',[$line]);
ok(!str_contains(ReviewRepository::review([$bad])[0][4],'Posted issue candidate only'),'deleted ledger line cannot be considered a match');
DB::update('store_document_items',['deleted_at'=>null],'id=?',[$line]);
$role=DB::insert('roles',['name'=>'QA overview only','slug'=>'qa-overview','is_super'=>0]);
$uid=DB::insert('users',['name'=>'QA reader','username'=>'qa-reader','password_hash'=>password_hash(bin2hex(random_bytes(24)),PASSWORD_DEFAULT),'role_id'=>$role,'is_active'=>1,'ip_exempt'=>1,'must_change_password'=>0]);
DB::run("INSERT INTO role_permissions(role_id,permission_id,scope) SELECT ?,id,'all' FROM permissions WHERE `key`='smarteye.view'",[$role]);
$limited=sid($uid);
actor($uid); $redacted=ReviewRepository::review($rows); $limitedBy=array_column($redacted,null,1);
ok($limitedBy[7][3]==='' && !str_contains($limitedBy[3][4],'Posted issue candidate only'),'limited user cannot resolve staff identity or warehouse data');
ok(web('/ai-center/frames')[0]===401,'anonymous camera access denied');
ok(web('/ai-center/frames',$limited)[0]===403,'limited camera access denied');
ok(web('/ai-center/export',$limited)[0]===403,'limited camera export denied');
ok(web('/ai-center?tab=wall',$limited)[0]===403,'limited live-wall access denied');
[$status,$html]=web('/ai-center?tab=overview',$limited);
ok($status===200 && str_contains($html,'Smart Eye') && !str_contains($html,'QA-FICTIONAL-001'),'overview remains usable without HR data');
foreach(['overview','wall','reports','review','audit','ask'] as $tab) {
    [$status,$html]=web('/ai-center?tab='.$tab,$adminSid);
    ok($status===200 && str_contains($html,'Smart Eye'),'actual ERP HTTP tab: '.$tab);
}
[$status,$html]=web('/ai-center?tab=review',$adminSid);
ok($status===200 && str_contains($html,'QA-FICTIONAL-001'),'real HTTP review renders verified synthetic staff code');
[$status,$json]=web('/ai-center/frames',$adminSid);
$data=json_decode($json,true);
ok($status===200 && count($data['cameras']??[])===25 && !str_contains($json,'verified_employee'),'actual camera proxy returns 25 channels without staff identity');
[$status,$csv]=web('/ai-center/export?start='.date('Y-m-d').'&end='.date('Y-m-d'),$adminSid);
ok($status===200 && str_contains($csv,'qa-material') && !str_contains($csv,'QA-FICTIONAL-001'),'actual CSV export contains event ID only, not staff identity');
ok(web('/ai-center/ask',$adminSid,http_build_query(['question'=>'كام كاميرا شغالة؟']))[0]===403,'assistant POST without CSRF denied');
[$status,$answer]=web('/ai-center/ask',$adminSid,http_build_query(['question'=>'كام كاميرا شغالة؟','_token'=>$adminSid[1]]));
ok($status===200 && str_contains($answer,'Smart Eye'),'assistant responds via real authenticated HTTP route');
echo "SUCCESS: disposable MariaDB, actual ERP HTTP, real edge API and 25 synthetic channels. No production data or cameras.\n";
