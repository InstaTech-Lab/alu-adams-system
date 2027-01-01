<?php
namespace App\Core {
    class Permission {public static function scope($key){return 'own';}}
    class DB {public static function value($sql,$args){return $args===[33,2,5];}}
}
namespace App\Modules\Employees {
    class EmployeeRepository {public static function find($id){return $id===77?['code'=>'E77']:null;}}
}
namespace App\Modules\StoreIssues {
    class StoreRepository {public static function find($id){return ['status'=>$id===33?'posted':'draft','warehouse_id'=>2,'kind'=>'issue'];}}
}
namespace {
    use App\Modules\SmartEye\ReviewRepository as R;
    require dirname(__DIR__).'/app/Modules/SmartEye/ReviewRepository.php';
    function can($k){return $GLOBALS['allowed'];}
    $row=['kind'=>'material_exit_suspected','verified_employee'=>77,'camera'=>3,'at'=>'test','issue_id'=>33,'warehouse_id'=>2,'material_id'=>5];
    foreach ([false,true] as $allowed) {
        $out=R::review([$row,['issue_id'=>34]+$row,['warehouse_id'=>1]+$row,['material_id'=>8]+$row,['verified_employee'=>9]+$row]);
        if ($out[0][3]!==($allowed?'E77':'') || $out[4][3]!=='' || R::activity()!==[]) throw new Exception('Scope');
        foreach ($out as $i=>$v) if(str_starts_with($v[4],'Posted')!==($allowed && in_array($i,[0,4])))throw new Exception('Issue');
    }
    echo "PASS isolated PHP review fixture, permissions, employee, voucher status, warehouse and SKU\n";
}
