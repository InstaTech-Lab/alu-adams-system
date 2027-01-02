<?php
// Synthetic permissions and audit failure; no network or ERP database calls.
namespace App\Core {
    final class Auth {public static function id(){return 42;}}
    final class Request {public static function ip(){return '127.0.0.1';}}
    final class DB {
        public static array $attempts=[];
        public static function insert($table,$data) {
            if($table!=='audit_log')throw new \RuntimeException('Unexpected DB write');
            self::$attempts[]=$data;
            throw new \RuntimeException('fixture audit unavailable');
        }
    }
    final class Lang { public static function get($k,$replace=[]){return $k;} }
}
namespace {
    use App\Core\{DB,Permission,Router,View,HttpException};
    use App\Modules\SmartEye\PtzController as P;
    define('BASE_PATH',dirname(__DIR__));
    spl_autoload_register(function($name){
        $f=BASE_PATH.'/app/'.str_replace('\\','/',substr($name,4)).'.php';
        if(is_file($f))require_once $f;
    });
    require BASE_PATH.'/app/Core/helpers.php';
    function ok($value,$message){if(!$value)throw new \RuntimeException('Failed: '.$message);}
    function denied($fn,$code){try{$fn();}catch(HttpException $e){ok($e->status===$code,"expected $code got ".$e->status);return;}throw new \RuntimeException("Expected $code");}
    $m=require BASE_PATH.'/app/Modules/SmartEye/module.php';
    ok(!isset($m['permissions']['smarteye.ptz']['roles']),'no default role promotion');
    (new \ReflectionProperty(App\Core\Modules::class,'modules'))->setValue(null,
        ['smarteye'=>$m+['dir'=>BASE_PATH.'/app/Modules/SmartEye','namespace'=>'App\\Modules\\SmartEye']]);
    Router::load();
    ok(Router::routeAccess('eye.ptz.cameras')==='smarteye.ptz','capabilities require independent permission');
    ok(Router::match('POST','/ai-center/ptz')[0]['access']==='smarteye.ptz','command requires independent permission');
    denied(fn()=>Router::match('GET','/ai-center/ptz'),405);
    $grant=new \ReflectionProperty(Permission::class,'granted');
    $permission=['smarteye.view'=>'all','smarteye.camera'=>'all','smarteye.ptz'=>'all'];
    $grant->setValue(null,$permission);
    putenv('SE_PTZ_ENABLED=0');
    denied(fn()=>(new P)->cameras(),403);
    denied(fn()=>(new P)->command(),403);
    putenv('SE_PTZ_ENABLED=1');
    foreach(array_keys($permission) as $missing) {
        $grant->setValue(null,array_diff_key($permission,[$missing=>true]));
        denied(fn()=>(new P)->cameras(),403);
        denied(fn()=>(new P)->command(),403);
    }
    foreach(['smarteye.camera','smarteye.ptz'] as $restricted) {
        $grant->setValue(null,array_replace($permission,[$restricted=>'assigned']));
        denied(fn()=>(new P)->command(),403);
    }
    $grant->setValue(null,$permission);
    ok(P::enabled(),'all grants required');
    $_SESSION=['_csrf'=>'fixture-token'];
    $_POST=['_token'=>'wrong','camera'=>'1','command'=>'left'];
    denied(fn()=>(new P)->command(),419);
    ok(!DB::$attempts,'csrf before audit or edge');
    foreach([['camera'=>['1'],'command'=>'left'],['camera'=>'01','command'=>'left'],
             ['camera'=>'26','command'=>'left'],['camera'=>'1','command'=>['left']],['camera'=>'1','command'=>'continuous'],
             ['camera'=>'1.0','command'=>'stop']] as $bad) denied(fn()=>P::validated($bad),422);
    ok(P::validated(['camera'=>'25','command'=>'zoom_out','host'=>'evil'])===['camera'=>25,'command'=>'zoom_out'],'fixed fields only');
    $_POST=['_token'=>'fixture-token','camera'=>'1','command'=>'left','password'=>'secret'];
    try{(new P)->command();throw new \LogicException('Expected audit failure');}
    catch(\RuntimeException $e){ok($e->getMessage()==='fixture audit unavailable','fail before edge call');}
    ok(count(DB::$attempts)===1&&DB::$attempts[0]['reason']==='Manual camera command: left','attempt audit');
    ok(!str_contains(json_encode(DB::$attempts),'secret'),'audit no credentials');
    putenv('SE_URL=');
    $_POST=['_token'=>'fixture-token','camera'=>'1','command'=>'stop'];
    denied(fn()=>(new P)->command(),503); // Reaches edge configuration guard despite failed audit; no network.
    ok(count(DB::$attempts)===2&&DB::$attempts[1]['reason']==='Manual camera command: stop','stop not blocked by audit failure');
    $view=View::partial('smarteye::ptz',['cams'=>[['id'=>1,'name'=>'</script><script>evil()</script>']]]);
    ok(!str_contains($view,'</script><script>evil()'),'escape embedded camera labels');
    ok(str_contains($view,'data-ptz-command="stop"'),'stop present');
    ok(str_contains($view,'type="button"'),'no default motion on form submit');
    echo "PASS permission route, disabled state, scope, CSRF, strict input, fail-closed audit, UI escapes\n";
}
