<?php
declare(strict_types=1);
namespace App\Modules\SmartEye;

use App\Core\{Auth, Controller, Csrf, DB, Env, HttpException, Permission, Request};

final class PtzController extends Controller
{
    public const COMMANDS=['left','right','up','down','zoom_in','zoom_out','stop'];

    public static function enabled(): bool
    {
        return Env::get('SE_PTZ_ENABLED') === '1'
            && can('smarteye.view')
            && Permission::scope('smarteye.camera') === 'all'
            && Permission::scope('smarteye.ptz') === 'all';
    }

    private function guard(): void
    {
        header('Cache-Control: private, no-store');
        if (!self::enabled()) throw new HttpException(403,'PTZ permission required.');
    }

    public static function validated(array $post): array
    {
        $camera=$post['camera']??null; $command=$post['command']??null;
        if (!is_string($camera) || !preg_match('/^[1-9][0-9]?$/D',$camera) || (int)$camera>25
            || !is_string($command) || !in_array($command,self::COMMANDS,true))
            throw new HttpException(422,'Invalid camera command.');
        return ['camera'=>(int)$camera,'command'=>$command];
    }

    // No browser-controlled address, profile, velocity, duration, username or key.
    // Only two fixed paths are ever called with the dedicated edge credential.
    private static function edge(bool $write,array $body=[]): array
    {
        $base=rtrim((string)Env::get('SE_URL'),'/'); $key=(string)Env::get('SE_PTZ_KEY');
        if (!preg_match('~^(https://[a-z0-9.-]+|http://127\.0\.0\.1)(:\d+)?$~iD',$base)
            || !preg_match('/^[a-zA-Z0-9_-]{32,128}$/D',$key)
            || in_array($key,[(string)Env::get('SE_VIEW'),(string)Env::get('SE_KEY'),(string)Env::get('SE_ATTENDANCE_VIEW'),(string)Env::get('SE_ATTENDANCE_KEY')],true))
            throw new HttpException(503,'PTZ unavailable.');
        $http=['method'=>$write?'POST':'GET','timeout'=>8,'follow_location'=>0,'max_redirects'=>0,
            'ignore_errors'=>true,'header'=>"Authorization: Bearer $key\r\nAccept: application/json\r\nConnection: close\r\n"];
        if($write) {
            $http['content']=json_encode($body,JSON_THROW_ON_ERROR);
            $http['header'].="Content-Type: application/json\r\n";
        }
        $ctx=stream_context_create(['http'=>$http,'ssl'=>['verify_peer'=>true,'verify_peer_name'=>true]]);
        $raw=@file_get_contents($base.'/smart-eye/api/ptz/'.($write?'command':'cameras'),false,$ctx,0,4097);
        if ($raw===false || strlen($raw)>4096) throw new HttpException(503,'PTZ acknowledgement unavailable.');
        if(!preg_match('~^HTTP/[^ ]+ ([0-9]{3})~',$http_response_header[0]??'',$m))
            throw new HttpException(503,'PTZ acknowledgement unavailable.');
        $status=(int)$m[1];
        if ($status!==200) {
            // A server error or timeout may mean the command reached the camera.
            // Do not forward raw device errors, addresses or secrets.
            if($status===409 || $status===429) throw new HttpException($status,'Camera busy, rate-limited, or needs Stop.');
            if($status===404) throw new HttpException(404,'PTZ camera unavailable.');
            throw new HttpException(503,'PTZ acknowledgement unavailable. Use Stop and verify the camera.');
        }
        $result=json_decode($raw,true);
        if(!is_array($result)) throw new HttpException(503,'PTZ acknowledgement unavailable.');
        return $result;
    }

    public function cameras(): void
    {
        $this->guard();
        session_write_close();
        $v=self::edge(false);
        if(!is_array($v['cameras']??null)||count($v['cameras'])>25) throw new HttpException(503,'PTZ unavailable.');
        $rows=[];
        foreach($v['cameras'] as $r) {
            if(!is_array($r) || !is_int($r['id']??null) || $r['id']<1 || $r['id']>25
                || isset($rows[$r['id']]) || !is_bool($r['stop_required']??null) || !is_bool($r['busy']??null))
                throw new HttpException(503,'PTZ unavailable.');
            $rows[$r['id']]=['id'=>$r['id'],'stop_required'=>$r['stop_required'],'busy'=>$r['busy']];
        }
        $this->json(['cameras'=>array_values($rows)]);
    }

    public function command(): void
    {
        $this->guard();
        Csrf::verify();
        $body=self::validated($_POST);
        // Motion must be auditable; an explicit authorized emergency Stop
        // must not be blocked solely because the audit store is unavailable.
        try {
            DB::insert('audit_log',['user_id'=>Auth::id(),'ip'=>Request::ip(),'entity_type'=>'smarteye_ptz',
                'entity_id'=>$body['camera'],'action'=>'manual_ptz_attempt','reason'=>'Manual camera command: '.$body['command']]);
        } catch (\Throwable $e) {
            if ($body['command']!=='stop') throw $e;
            error_log('Smart Eye PTZ: authorized stop audit unavailable');
        }
        session_write_close();
        $v=self::edge(true,$body);
        $status=$v['status']??null;
        $allowed=$body['command']==='stop'?['stop_acknowledged','stop_requested']:['jog_acknowledged'];
        if(!in_array($status,$allowed,true)) throw new HttpException(503,'PTZ acknowledgement unavailable.');
        $this->json(['status'=>$status]);
    }
}
