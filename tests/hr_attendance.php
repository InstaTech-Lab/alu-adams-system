<?php
// Synthetic ERP database fixture; real AttendanceRepository + Controller + view + HTTP edge service.
namespace App\Core {
    final class Auth {public static function id(){return 42;}}
    final class Request {public static function ip(){return '127.0.0.1';}}
    final class DB {
        public static array $employees=[
            11=>['id'=>11,'code'=>'DEMO-11','name'=>'Test Worker <x>','status'=>'active','hire_date'=>'2020-01-01','user_id'=>111],
            12=>['id'=>12,'code'=>'DEMO-12','name'=>'Other Worker','status'=>'active','hire_date'=>'2020-01-01','user_id'=>112],
            13=>['id'=>13,'code'=>'DEMO-13','name'=>'Self','status'=>'active','hire_date'=>'2020-01-01','user_id'=>42],
            14=>['id'=>14,'code'=>'DEMO-14','name'=>'Retired','status'=>'resigned','hire_date'=>'2020-01-01','user_id'=>114],
        ];
        public static array $rows=[],$audit=[];
        public static bool $failAudit=false;
        public static function one($sql,$args) {
            if(str_contains($sql,'FROM employees r')) {
                if(!str_contains($sql,'fixture_view_scope'))throw new \RuntimeException('Employee view scope absent');
                if(str_contains($sql,'FOR UPDATE')&&!str_contains($sql,'fixture_review_scope'))throw new \RuntimeException('Employee row-lock and review scope absent');
                $employee=self::$employees[$args[0]]??null;
                if (!$employee||$args[0]===12)return null;
                return $employee;
            }
            if(str_contains($sql,'source_event_id=?'))return self::$rows[$args[0]]??null;
            throw new \RuntimeException('Unexpected one query: '.$sql);
        }
        public static function value($sql,$args) {
            if(str_contains($sql,'source_event_id=?'))return self::$rows[$args[0]]['id']??null;
            if(str_contains($sql,'BETWEEN ? AND ? LIMIT 1 FOR UPDATE')) {
                foreach(self::$rows as $r) if($r['employee_id']===$args[0]&&$r['direction']===$args[1]
                    &&$r['decision']==='approved'&&$args[2]<=$r['observed_at_utc']&&$r['observed_at_utc']<=$args[3])return $r['id'];
                return null;
            }
            throw new \RuntimeException('Unexpected value query: '.$sql);
        }
        public static function all($sql,$args) {
            if(!str_contains($sql,'JOIN employees r')||!str_contains($sql,'fixture_view_scope'))throw new \RuntimeException('Ledger scope absent');
            return array_values(array_map(fn($r)=>$r+self::$employees[$r['employee_id']],self::$rows));
        }
        public static function transaction($fn) {
            $rows=self::$rows;$audit=self::$audit;
            try{return $fn();}catch(\Throwable $e){self::$rows=$rows;self::$audit=$audit;throw $e;}
        }
        public static function insert($table,$data) {
            if($table==='hr_attendance_reviews'){
                if(isset(self::$rows[$data['source_event_id']]))throw new \RuntimeException('Unexpected duplicate');
                $data['id']=count(self::$rows)+1;self::$rows[$data['source_event_id']]=$data;return $data['id'];
            }
            if($table==='audit_log'){
                if(self::$failAudit)throw new \RuntimeException('Fixture audit write failure');
                self::$audit[]=$data;return count(self::$audit);
            }
            throw new \RuntimeException('Unexpected write '.$table);
        }
    }
}
namespace App\Modules\Employees {
    final class EmployeeRepository {
        public static function scope($verb='view') {
            if($verb==='hr.attendance.view')return ['fixture_view_scope',[]];
            if($verb==='hr.attendance.review')return ['fixture_review_scope',[]];
            throw new \RuntimeException('Scope not intersected with employee view');
        }
    }
}
namespace {
    use App\Core\{DB,Permission,Router,View,HttpException,Csrf};
    use App\Modules\Attendance\{AttendanceRepository as A,AttendanceController};
    define('BASE_PATH',dirname(__DIR__));
    spl_autoload_register(function($c){
        $f=BASE_PATH.'/app/'.str_replace('\\','/',substr($c,4)).'.php';
        if(is_file($f))require_once $f;
    });
    require BASE_PATH.'/app/Core/helpers.php';
    function verify($ok,$msg='assertion'){if(!$ok)throw new \RuntimeException('Failed: '.$msg);}
    function denied($fn,$code){try{$fn();}catch(HttpException $e){verify($e->status===$code,"expected $code got ".$e->status);return;}throw new \RuntimeException("Expected $code");}
    $m=require BASE_PATH.'/app/Modules/Attendance/module.php';
    (new ReflectionProperty(App\Core\Modules::class,'modules'))->setValue(null,
        ['attendance'=>$m+['dir'=>BASE_PATH.'/app/Modules/Attendance','namespace'=>'App\\Modules\\Attendance']]);
    Router::load();
    verify(Router::routeAccess('attendance.index')==='hr.attendance.view');
    verify(Router::match('POST','/hr/attendance/review')[0]['access']==='hr.attendance.review');
    $grant=new ReflectionProperty(Permission::class,'granted');
    putenv('SE_ATTENDANCE_ENABLED=0');
    $grant->setValue(null,['hr.attendance.view'=>'all','hr.attendance.review'=>'all','hr.employees.view'=>'all']);
    denied(fn()=>A::requireView(),403);
    putenv('SE_ATTENDANCE_ENABLED=1');
    $grant->setValue(null,['hr.attendance.view'=>'all']);
    denied(fn()=>A::requireView(),403);
    $grant->setValue(null,['hr.attendance.view'=>'all','hr.employees.view'=>'department']);
    denied(fn()=>A::requireView(true),403);
    $grant->setValue(null,['hr.attendance.view'=>'all','hr.attendance.review'=>'all','hr.employees.view'=>'department']);
    $_SESSION=['_csrf'=>'fixture-token'];
    $_POST=['_token'=>'wrong'];
    denied(fn()=>(new AttendanceController)->review(),419);
    $_POST=['_token'=>'fixture-token','event_id'=>'one','hash'=>str_repeat('a',64),'decision'=>'approved','reason'=>'Confirmed witness','confirmed'=>'0'];
    denied(fn()=>(new AttendanceController)->review(),422);
    $day=(new \DateTimeImmutable('today',new \DateTimeZone('Africa/Cairo')))->format('Y-m-d');
    denied(fn()=>A::day('2026-02-30'),422);
    denied(fn()=>A::eventId('../secret'),422);
    $a=A::candidates($day,0);
    $by=[];foreach($a['rows'] as $r)$by[$r['event_id']]=$r;
    verify(isset($by['one'],$by['near'],$by['out'],$by['self'],$by['reject'],$by['auditfail']),'visible candidates');
    verify(!isset($by['outside'],$by['retired']) && !$by['self']['may_review'],'scope, status, independent review');
    $approve=fn($ev,$digest=null)=>A::review($ev,$digest??$by[$ev]['hash'],'approved','Confirmed independent source');
    denied(fn()=>$approve('self'),404);
    denied(fn()=>$approve('one',str_repeat('0',64)),409);
    verify($approve('one')===1 && $approve('one')===1,'idempotent approve');
    verify(count(DB::$audit)===1&&count(DB::$rows)===1,'exactly one audit and ledger record');
    denied(fn()=>A::review('one',$by['one']['hash'],'rejected','Changed decision'),409);
    denied(fn()=>$approve('near'),409);
    verify(A::review('near',$by['near']['hash'],'rejected','Duplicate same-direction event')===2);
    verify($approve('out')===3,'out is independent from in');
    verify(A::review('reject',$by['reject']['hash'],'rejected','Identity not independently confirmed')===4);
    DB::$failAudit=true;
    try{$approve('auditfail');throw new \LogicException('Expected audit failure');}
    catch(\RuntimeException $e){verify($e->getMessage()==='Fixture audit write failure');}
    verify(count(DB::$rows)===4&&count(DB::$audit)===4&&!isset(DB::$rows['auditfail']),'audit failure rolled back');
    DB::$failAudit=false;
    verify($approve('auditfail')===5);
    $ledger=A::ledger($day);
    verify(count($ledger)===5 && count(array_filter($ledger,fn($r)=>$r['decision']==='approved'))===3,'reviewed ledger');
    verify(!str_contains(json_encode(DB::$audit),'Test Worker'),'generic audit does not include identity');
    ['rows'=>$rows,'next'=>$next]=A::candidates($day,0);
    verify(count($rows)===1&&$rows[0]['event_id']==='self','reviewed items not pending');
    $edgeError=false;$title='HR Attendance review';
    $html=View::partial('attendance::index',compact('title','day','rows','next','ledger','edgeError'));
    verify(!str_contains($html,'Worker <x>')&&str_contains($html,'Worker &lt;x&gt;'),'output escaping');
    verify(str_contains($html,'معتمد')&&str_contains($html,'مرفوض'),'decision labels');
    echo "PASS HR permission and CSRF, real private HTTP, scoped candidates, candidate hash, independent approval/rejection, duplicate suppression, immutable ledger, atomic audit fixture, escaped HR view\n";
}
