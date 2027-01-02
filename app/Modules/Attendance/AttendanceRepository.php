<?php
declare(strict_types=1);
namespace App\Modules\Attendance;

use App\Core\{Auth, DB, Env, HttpException, Request};
use App\Modules\Employees\EmployeeRepository;

final class AttendanceRepository
{
    public static function requireView(bool $review=false): void
    {
        if (Env::get('SE_ATTENDANCE_ENABLED')!=='1'
            || !can('hr.employees.view') || !can('hr.attendance.view')
            || ($review&&!can('hr.attendance.review')))
            throw new HttpException(403,'Attendance is disabled or permission is missing.');
    }

    public static function eventId(mixed $id): string
    {
        if (!is_string($id) || !preg_match('/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}$/D',$id))
            throw new HttpException(422,'Invalid attendance event.');
        return $id;
    }

    // Normalize the authenticated edge payload; reject unexpected fields, evidence and names.
    public static function candidate(array $v, ?\DateTimeImmutable $now=null): array
    {
        $keys=['event_id','employee_id','camera','direction','observed_at','identity_status'];
        if (count($v)!==count($keys)||array_diff($keys,array_keys($v)))
            throw new HttpException(502,'Invalid candidate payload.');
        $id=self::eventId($v['event_id']);
        if (!is_int($v['employee_id'])||$v['employee_id']<1||$v['employee_id']>999999999
            ||!is_int($v['camera'])||$v['camera']<1||$v['camera']>25
            ||!in_array($v['direction'],['in','out'],true)
            ||!in_array($v['identity_status'],['candidate','verified'],true)
            ||!is_string($v['observed_at'])
            ||!preg_match('/^20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}\+00:00$/D',$v['observed_at']))
            throw new HttpException(502,'Invalid candidate payload.');
        $dt=\DateTimeImmutable::createFromFormat('!Y-m-d\TH:i:s.uP',$v['observed_at']);
        if (!$dt||$dt->format('Y-m-d\TH:i:s.uP')!==$v['observed_at'])
            throw new HttpException(502,'Invalid candidate timestamp.');
        $now=$now??new \DateTimeImmutable('now',new \DateTimeZone('UTC'));
        if ($dt>$now || $dt<$now->sub(new \DateInterval('P7D')))
            throw new HttpException(422,'Attendance candidate outside review window.');
        return ['event_id'=>$id,'employee_id'=>$v['employee_id'],'camera'=>$v['camera'],'direction'=>$v['direction'],
            'observed_at'=>$dt->format('Y-m-d\TH:i:s.uP'),'identity_status'=>$v['identity_status']];
    }

    public static function hash(array $v): string
    {
        return hash('sha256',json_encode($v,JSON_THROW_ON_ERROR|JSON_UNESCAPED_SLASHES));
    }

    private static function edge(string $path,array $query): array
    {
        $base=rtrim((string)Env::get('SE_URL'),'/');
        $key=(string)Env::get('SE_ATTENDANCE_VIEW');
        if (!preg_match('~^(https://[a-z0-9.-]+|http://127\.0\.0\.1)(:\d+)?$~iD',$base)
            ||!preg_match('/^[A-Za-z0-9_-]{32,128}$/D',$key)
            ||$key===Env::get('SE_VIEW')||$key===Env::get('SE_KEY'))
            throw new HttpException(503,'Attendance candidate service not configured.');
        $context=stream_context_create(['http'=>['timeout'=>4,'follow_location'=>0,
            'header'=>"X-SE-View: $key\r\nAccept: application/json\r\n"]]);
        $raw=@file_get_contents($base.'/smart-eye/api/attendance/'.$path.'?'.http_build_query($query),false,$context,0,500000);
        $v=json_decode((string)$raw,true);
        if (!is_array($v)||($v['demo']??null)!==false)
            throw new HttpException(503,'Attendance candidate service unavailable.');
        return $v;
    }

    private static function employee(int $id,bool $review=false,bool $lock=false): ?array
    {
        [$where,$args]=EmployeeRepository::scope('hr.attendance.view');
        if ($review) {
            [$more,$moreArgs]=EmployeeRepository::scope('hr.attendance.review');
            $where.=" AND ($more)";$args=[...$args,...$moreArgs];
        }
        return DB::one("SELECT r.id,r.code,r.name,r.status,r.hire_date,r.user_id FROM employees r
            WHERE r.id=? AND ($where)".($lock?' FOR UPDATE':''),[$id,...$args]);
    }

    public static function day(mixed $value): string
    {
        $now=new \DateTimeImmutable('today',new \DateTimeZone('Africa/Cairo'));
        $value=$value??$now->format('Y-m-d');
        if (!is_string($value)||!preg_match('/^20\d\d-\d\d-\d\d$/D',$value)
            ||!checkdate((int)substr($value,5,2),(int)substr($value,8),(int)$value)
            ||$value>$now->format('Y-m-d'))
            throw new HttpException(422,'Invalid attendance day.');
        return $value;
    }

    public static function ledger(string $day): array
    {
        self::requireView();
        $local=new \DateTimeImmutable($day,new \DateTimeZone('Africa/Cairo'));
        $utc=new \DateTimeZone('UTC');
        [$scope,$args]=EmployeeRepository::scope('hr.attendance.view');
        return DB::all("SELECT a.id,a.source_event_id,a.camera,a.direction,a.observed_at_utc,a.decision,a.review_reason,
                a.reviewed_at_utc,a.reviewed_by,r.code,r.name FROM hr_attendance_reviews a JOIN employees r ON r.id=a.employee_id
                WHERE a.observed_at_utc>=? AND a.observed_at_utc<? AND ($scope)
                ORDER BY a.observed_at_utc,a.id LIMIT 1001",
            [$local->setTimezone($utc)->format('Y-m-d H:i:s.u'),
             $local->modify('+1 day')->setTimezone($utc)->format('Y-m-d H:i:s.u'),...$args]);
    }

    public static function candidates(string $day,int $after): array
    {
        self::requireView();
        $v=self::edge('candidates',['day'=>$day,'after'=>$after]);
        if (!isset($v['rows'])||!is_array($v['rows'])||count($v['rows'])>100
            ||(!is_null($v['next']??null)&&(!is_int($v['next'])||$v['next']<=$after)))
            throw new HttpException(502,'Invalid attendance candidate page.');
        $out=[];
        foreach($v['rows'] as $raw) {
            if (!is_array($raw)) throw new HttpException(502,'Invalid attendance candidate.');
            try {$c=self::candidate($raw);} catch(HttpException $e) {if($e->status===422)continue;throw $e;}
            $employee=self::employee($c['employee_id']);
            if (!$employee||$employee['status']!=='active')continue;
            if (DB::value('SELECT id FROM hr_attendance_reviews WHERE source_event_id=?',[$c['event_id']]))continue;
            $out[]=$c+['hash'=>self::hash($c),'code'=>$employee['code'],'name'=>$employee['name'],
                'may_review'=>can('hr.attendance.review') && self::employee($c['employee_id'],true)!==null
                    && (int)$employee['user_id']!==Auth::id()];
        }
        return ['rows'=>$out,'next'=>$v['next']??null];
    }

    public static function review(string $eventId,string $hash,string $decision,string $reason): int
    {
        self::requireView(true);
        $eventId=self::eventId($eventId);
        $reason=trim($reason);
        if (!preg_match('/^[0-9a-f]{64}$/D',$hash)||!in_array($decision,['approved','rejected'],true)
            ||mb_strlen($reason)<5||mb_strlen($reason)>500)
            throw new HttpException(422,'Select a decision and enter a review reason (5–500 characters).');
        // Retry remains idempotent even if the private edge candidate has expired.
        $existing=DB::one('SELECT id,employee_id,source_payload_sha256,decision FROM hr_attendance_reviews WHERE source_event_id=?',[$eventId]);
        if ($existing) {
            $employee=self::employee((int)$existing['employee_id'],true);
            if (!$employee||(int)$employee['user_id']===Auth::id()) throw new HttpException(404,'Attendance record not available.');
            return self::sameDecision($existing,$hash,$decision);
        }
        $v=self::edge('candidate',['event_id'=>$eventId]);
        if (!is_array($v['candidate']??null))throw new HttpException(502,'Candidate unavailable.');
        $c=self::candidate($v['candidate']);
        if ($c['event_id']!==$eventId||!hash_equals(self::hash($c),$hash))
            throw new HttpException(409,'The candidate changed; review it again.');
        return self::record($c,$hash,$decision,$reason);
    }

    private static function sameDecision(array $existing,string $hash,string $decision): int
    {
        if (!hash_equals($existing['source_payload_sha256'],$hash)||$existing['decision']!==$decision)
            throw new HttpException(409,'A reviewed attendance record is immutable.');
        return (int)$existing['id'];
    }

    // Repository transaction: repeated event returns same id; conflicting review never overwrites.
    // Called only from server-side review with fetched and validated edge candidate.
    private static function record(array $c,string $hash,string $decision,string $reason): int
    {
        return DB::transaction(function() use($c,$hash,$decision,$reason) {
            $employee=self::employee($c['employee_id'],true,true);
            if (!$employee||$employee['status']!=='active'||(int)$employee['user_id']===Auth::id())
                throw new HttpException(404,'The employee is unavailable for independent review.');
            $at=new \DateTimeImmutable($c['observed_at']);
            if ($at->setTimezone(new \DateTimeZone('Africa/Cairo'))->format('Y-m-d')<$employee['hire_date'])
                throw new HttpException(422,'Observation precedes the employee hire date.');
            $existing=DB::one('SELECT id,employee_id,source_payload_sha256,decision FROM hr_attendance_reviews WHERE source_event_id=? FOR UPDATE',[$c['event_id']]);
            if ($existing) {
                if ((int)$existing['employee_id']!==$c['employee_id'])throw new HttpException(409,'Event identity conflict.');
                return self::sameDecision($existing,$hash,$decision);
            }
            // Serialize per employee; nearby identical-direction signals need rejection/manual investigation.
            if ($decision==='approved' && DB::value(
                "SELECT id FROM hr_attendance_reviews WHERE employee_id=? AND direction=? AND decision='approved'
                    AND observed_at_utc BETWEEN ? AND ? LIMIT 1 FOR UPDATE",
                [$c['employee_id'],$c['direction'],$at->modify('-30 seconds')->format('Y-m-d H:i:s.u'),
                 $at->modify('+30 seconds')->format('Y-m-d H:i:s.u')]))
                throw new HttpException(409,'A nearby same-direction attendance event is already confirmed. Reject the duplicate.');
            $id=DB::insert('hr_attendance_reviews',[
                'source_event_id'=>$c['event_id'],'source_payload_sha256'=>$hash,'employee_id'=>$c['employee_id'],
                'camera'=>$c['camera'],'direction'=>$c['direction'],'observed_at_utc'=>$at->format('Y-m-d H:i:s.u'),
                'source_identity_status'=>$c['identity_status'],'decision'=>$decision,'review_reason'=>$reason,
                'reviewed_by'=>Auth::id(),'reviewed_at_utc'=>(new \DateTimeImmutable('now',new \DateTimeZone('UTC')))->format('Y-m-d H:i:s.u'),
            ]);
            // Fail closed if the audit row cannot be inserted. No identity or biometrics in generic Audit payload.
            DB::insert('audit_log',['user_id'=>Auth::id(),'ip'=>Request::ip(),'entity_type'=>'hr_attendance_review',
                'entity_id'=>$id,'action'=>$decision==='approved'?'confirm':'reject','reason'=>'Independent attendance candidate review']);
            return $id;
        });
    }

    public static function localTime(string $utc): string
    {
        return (new \DateTimeImmutable($utc,new \DateTimeZone('UTC')))->setTimezone(new \DateTimeZone('Africa/Cairo'))->format('Y-m-d H:i:s P');
    }
}
