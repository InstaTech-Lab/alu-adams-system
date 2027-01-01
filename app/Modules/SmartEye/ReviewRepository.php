<?php
declare(strict_types=1);
namespace App\Modules\SmartEye;
use App\Core\{DB,Permission};
use App\Modules\StoreIssues\StoreRepository;
use App\Modules\Employees\EmployeeRepository;

final class ReviewRepository
{
    public static function activity(): array
    {
        if (Permission::scope('system.audit.view') !== 'all') return [];
        return DB::all('SELECT created_at,entity_type,action FROM audit_log ORDER BY id DESC LIMIT 40');
    }

    public static function review(array $rows): array
    {
        $result=[];
        $people=[];
        $issues=[];
        foreach (array_slice($rows,0,50) as $row) {
            $employee='';
            $id=(int)($row['verified_employee']??0);
            if ($id>0 && can('hr.employees.view')) {
                if (!array_key_exists($id,$people)) $people[$id]=EmployeeRepository::find($id);
                $employee=$people[$id]['code']??'';
            }
            $check='Review required';
            $d=(int)($row['issue_id']??0);
            $w=(int)($row['warehouse_id']??0);
            $m=(int)($row['material_id']??0);
            if ($row['kind']==='material_exit_suspected' && can('inventory.issues.view') && can('inventory.view')) {
                $check='Missing or inaccessible voucher context';
                if (min($d,$m,$w)>0) {
                    if (!array_key_exists($d,$issues)) $issues[$d]=StoreRepository::find($d);
                    $doc=$issues[$d];
                    if ($doc) {
                        $check='Check voucher, warehouse and material';
                        if ($doc['kind']==='issue' && $doc['status']==='posted' && (int)$doc['warehouse_id']===$w) {
                            $candidate=DB::value("SELECT 1 FROM stock_movements s JOIN store_document_items l
                              ON l.document_id=s.source_id AND l.id=s.source_line AND l.material_id=s.material_id
                              WHERE s.source_type='issue' AND s.type='issue' AND s.source_id=? AND s.warehouse_id=?
                              AND s.material_id=? AND s.qty<0 AND l.deleted_at IS NULL LIMIT 1",[$d,$w,$m]);
                            if ($candidate) $check='Posted issue candidate only. Verify time, quantity and release.';
                        }
                    }
                }
            }
            $result[]=[$row['at'],$row['camera'],$row['kind'],$employee,$check];
        }
        return $result;
    }
}
