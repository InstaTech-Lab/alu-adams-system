<?php
declare(strict_types=1);
namespace App\Modules\SmartEye;

use App\Core\{Controller,Env,HttpException,Permission,Search,DB,Auth,Request};
use App\Modules\Dashboard\MetricRepository;
use App\Modules\Employees\EmployeeRepository;

final class EyeController extends Controller
{
    public const TYPES=['helmet_missing'=>'Helmet missing','vest_missing'=>'Safety vest missing','smoking_suspected'=>'Suspected smoking · review','station_returned'=>'Station return','station_interrupted'=>'Tracking interrupted','station_away'=>'Away from station','restricted_zone_intrusion'=>'Restricted area',
        'material_exit_suspected'=>'Material exit for review','camera_offline'=>'Camera disconnected'];

    private function requireView(bool $camera=false): void
    {
        header('Cache-Control: private, no-store');
        if (!can('smarteye.view') || ($camera && Permission::scope('smarteye.camera')!=='all')) {
            throw new HttpException(403,'Smart Eye permission required.');
        }
    }

    private function edge(string $path,array $params=[]): ?array
    {
        $base=rtrim((string)Env::get('SE_URL'),'/');
        $key=(string)Env::get('SE_VIEW');
        if (!preg_match('~^(https://[a-z0-9.-]+|http://127\.0\.0\.1)(:\d+)?$~iD',$base)
            || !preg_match('/^[a-zA-Z0-9_-]{32,128}$/D',$key)) return null;
        $ctx=stream_context_create(['http'=>['timeout'=>4,'follow_location'=>0,
            'header'=>"X-SE-View: $key\r\nAccept: application/json\r\n"]]);
        $raw=@file_get_contents($base.'/smart-eye/api/'.$path.'?'.http_build_query($params),false,$ctx,0,10000000);
        $v=json_decode((string)$raw,true);
        return is_array($v) && !($v['demo']??false) ? $v : null;
    }

    public function frames(): void
    {
        $this->requireView(true);
        session_write_close();
        $v=$this->edge('grid');
        if (!isset($v['cameras'])) $this->json(['offline'=>true],503);
        $this->json($v);
    }


    public function evidence(): void
    {
        $this->requireView(true);
        if (Permission::scope('smarteye.evidence')!=='all') throw new HttpException(403,'Evidence denied.');
        $id=$_GET['id']??null;
        if (!is_string($id) || strlen($id)<1 || strlen($id)>160) throw new HttpException(422,'Invalid event ID.');
        session_write_close();
        $v=$this->edge('evidence',['event_id'=>$id]);
        if (!isset($v['jpeg'],$v['sha256'],$v['event_id']) || $v['event_id']!==$id) throw new HttpException(404,'Evidence unavailable.');
        $image=base64_decode((string)$v['jpeg'],true);
        if ($image===false || strlen($image)>350000 || !hash_equals(hash('sha256',$image),(string)$v['sha256'])) throw new HttpException(502,'Evidence integrity error.');
        header('Content-Type: image/jpeg');
        header('X-Content-Type-Options: nosniff');
        header('Content-Disposition: inline; filename="event-evidence.jpg"');
        header('X-Evidence-SHA256: '.$v['sha256']);
        echo $image;
    }

    public function locate(): void
    {
        $this->requireView(true);
        if (Permission::scope('smarteye.locate')!=='all' || !can('hr.employees.view')) throw new HttpException(403,'Location lookup denied.');
        $code=$_POST['code']??null;
        if (!is_string($code) || !strlen(trim($code)) || mb_strlen($code)>60) throw new HttpException(422,'Invalid employee code.');
        [$scope,$params]=EmployeeRepository::scope();
        $employee=DB::one('SELECT r.id FROM employees r WHERE r.code=? AND r.status=\'active\' AND ('.$scope.')',[trim($code),...$params]);
        if (!$employee) throw new HttpException(404,'Employee unavailable.');
        $id=(int)$employee['id'];
        // If the audit insert fails, fail closed: no employee location is disclosed.
        DB::insert('audit_log',[
            'user_id'=>Auth::id(),'ip'=>Request::ip(),'entity_type'=>'employee','entity_id'=>$id,
            'action'=>'smart_eye_location_lookup','reason'=>'Authorized last sighting query'
        ]);
        $v=$this->edge('last-seen',['employee_id'=>$id]);
        if (!$v || !in_array($v['status']??'', ['not_seen','ambiguous','last_seen'],true)) $this->json(['status'=>'unavailable'],503);
        $this->json($v);
    }

    public static function filters(array $input): array
    {
        $now=new \DateTimeImmutable('today',new \DateTimeZone('Africa/Cairo'));
        $d=[];
        foreach (['start','end'] as $key) {
            $v=$input[$key]??$now->format('Y-m-d');
            if (!is_string($v) || !preg_match('/^20\d\d-\d\d-\d\d$/D',$v)
                || !checkdate((int)substr($v,5,2),(int)substr($v,8),(int)$v))
                throw new HttpException(422,'Invalid date.');
            $d[$key]=$v;
        }
        $camera=filter_var($input['camera']??0,FILTER_VALIDATE_INT);
        $kind=$input['kind']??'';
        if ($camera===false || $camera<0 || $camera>25 || !is_string($kind)
            || ($kind!=='' && !isset(self::TYPES[$kind])) || $d['start']>$d['end']
            || (new \DateTimeImmutable($d['start']))->diff(new \DateTimeImmutable($d['end']))->days>30)
            throw new HttpException(422,'Select a valid camera, event and up to 31 days.');
        return $d+compact('camera','kind');
    }

    public function download(): void
    {
        $this->requireView(true);
        if (Permission::scope('smarteye.export')!=='all') throw new HttpException(403,'Export denied.');
        $f=self::filters($_GET);
        $r=$this->edge('history',$f);
        if (!isset($r['rows'])) throw new HttpException(503,'Camera service unavailable.');
        if ($r['truncated']) throw new HttpException(422,'Over 5000 events. Narrow the report filters.');
        header('Content-Type: text/csv; charset=UTF-8');
        header('Content-Disposition: attachment; filename="Camera-'.$f['start'].'-'.$f['end'].'.csv"');
        $fp=fopen('php://output','w');
        echo "\xEF\xBB\xBF";
        fputcsv($fp,['Cairo time','Camera','Event','Event ID'],',', '"','');
        foreach ($r['rows'] as $row) {
            $id=preg_replace('/[\x00-\x1f]/',' ',(string)$row['id']);
            fputcsv($fp,[$row['at'],(int)$row['camera'],self::TYPES[$row['kind']]??'Review',"ID: ".$id],',','"','');
        }
        fclose($fp);
    }

    public function index(): void
    {
        $this->requireView();
        $live=Permission::scope('smarteye.camera')==='all';
        $tabs=['overview'=>'AI Overview'];
        if ($live) $tabs+=['wall'=>'Live cameras','reports'=>'Camera reports','review'=>'Event review'];
        if ($live && Permission::scope('smarteye.locate')==='all' && can('hr.employees.view')) $tabs['location']='Last verified sighting';
        if (Permission::scope('system.audit.view')==='all') $tabs['audit']='ERP activity';
        if (can('smarteye.ask')) $tabs['ask']='AI Assistant';
        $post=$_SERVER['REQUEST_METHOD']==='POST';
        $tab=$post?'ask':($_GET['tab']??'overview');
        if (!is_string($tab)||!isset($tabs[$tab])) throw new HttpException(403,'Tab unavailable.');
        $f=self::filters($tab==='reports'?$_GET:[]);
        $state=$live?$this->edge('state'):null;
        $cams=$state['cameras']??[];
        $online=count(array_filter($cams,fn($c)=>$c['online']));
        $report=$live && $tab!=='wall' ? $this->edge('history',$f):null;
        $rows=$report['rows']??[];
        $review=$tab==='review'?ReviewRepository::review($rows):[];
        $activity=$tab==='audit'?ReviewRepository::activity():[];
        $audit=$tab==='audit'?$this->edge('audit',['start'=>$f['start'],'end'=>$f['end']]):null;
        $metrics=can('dashboard.kpis.view')?MetricRepository::rows():[];
        $links=MetricRepository::links($metrics);
        $q=$answer=''; $sources=[];
        if ($post) {
            $q=is_string($_POST['question']??null)?trim($_POST['question']):'';
            if (mb_strlen($q)<2 || mb_strlen($q)>220) throw new HttpException(422,'Use 2–220 characters.');
            [$answer,$sources]=Assistant::answer($q,$metrics,$links,$state,$report);
        }
        $this->view('smarteye::index',compact('audit','review','activity','tabs','tab','live','cams','online','state','report','rows','metrics','links','f','q','answer','sources')+['title'=>'Smart Eye']);
    }
}
