<?php
declare(strict_types=1);
namespace App\Modules\Attendance;

use App\Core\{Controller,Csrf,HttpException,Flash};

final class AttendanceController extends Controller
{
    public function index(): void
    {
        header('Cache-Control: private, no-store');
        AttendanceRepository::requireView();
        $day=AttendanceRepository::day($_GET['day']??null);
        $after=filter_var($_GET['after']??0,FILTER_VALIDATE_INT);
        if ($after===false||$after<0)throw new HttpException(422,'Invalid page cursor.');
        $ledger=AttendanceRepository::ledger($day);
        $rows=[];$next=null;$edgeError=false;
        try {
            ['rows'=>$rows,'next'=>$next]=AttendanceRepository::candidates($day,$after);
        }catch(HttpException $e){$edgeError=true;}
        $this->view('attendance::index',compact('day','rows','next','ledger','edgeError')+['title'=>'HR Attendance review']);
    }

    public function review(): void
    {
        header('Cache-Control: private, no-store');
        Csrf::verify();
        AttendanceRepository::requireView(true);
        foreach(['event_id','hash','decision','reason','confirmed'] as $field)
            if (!is_string($_POST[$field]??null))throw new HttpException(422,'Invalid review.');
        if ($_POST['confirmed']!=='1')throw new HttpException(422,'Confirm an independent human review.');
        $day=AttendanceRepository::day($_POST['day']??null);
        AttendanceRepository::review($_POST['event_id'],$_POST['hash'],$_POST['decision'],$_POST['reason']);
        Flash::set('success','Attendance review recorded.');
        $this->redirect(route('attendance.index',[],['day'=>$day]));
    }
}
