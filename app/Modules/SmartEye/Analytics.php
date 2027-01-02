<?php
declare(strict_types=1);
namespace App\Modules\SmartEye;

use App\Core\{DB,HttpException,ListQuery,Router};
use App\Modules\Materials\MaterialRepository;
use App\Modules\Processing\ProcessingRepository;

/**
 * Deterministic, read-only operational summaries. No model or remote service.
 * Scope each query through the source register manifest before aggregating.
 */
final class Analytics
{
    private const MAX_GROUPS=20;
    public static function topic(string $q): ?string
    {
        // Explicit references are searches, not broad aggregate requests.
        if (preg_match('/\b[A-Z]{1,12}[-\/]\d[\w\/-]*\b/i',$q)) return null;
        if (preg_match('/الهدر|هدر|الفاقد|فاقد|الخردة|خردة|scrap|waste/iu',$q)) return 'scrap';
        if (preg_match('/(?:جودة|أداء|اداء|تقييم|التزام|تأخير|تاخير|مواعيد)\s+(?:ال)?مورد(?:ين|ون)?|supplier\s+(?:receipt|performance|quality|timeliness)|supplier\s+delivery/iu',$q)) return 'suppliers';
        return null;
    }

    /** An explicit 30 calendar day window; no requested period/vendor filter is parsed. */
    public static function plan(string $topic): array
    {
        $today=new \DateTimeImmutable('today',new \DateTimeZone('Africa/Cairo'));
        $from=$today->modify('-29 days')->format('Y-m-d'); $to=$today->format('Y-m-d');
        if (!can('smarteye.view') || !can('smarteye.ask')) throw new HttpException(403,'Analytics access denied.');
        if ($topic==='scrap') {
            foreach (['inventory.processing.view','inventory.view','vendors.view','materials.view'] as $key) {
                if (!can($key)) throw new HttpException(403,'Source access denied.');
            }
            $def=ListQuery::definition('processing_receipts');
            ListQuery::authorize($def);
            [$where,$params]=ListQuery::baseWhere($def);
            [$src,$sp]=MaterialRepository::scope('materials.view','src');
            [$dst,$dp]=MaterialRepository::scope('materials.view','t');
            // Same stock unit established by the original processing posting workflow.
            // Group by BOTH SKU identities and stock unit; never combine different units/material pairs.
            $sql="SELECT l.material_id,src.code AS source_code,l.target_material_id,t.code AS target_code,l.unit,
                COUNT(DISTINCT c.id) AS n,SUM(c.qty) AS accepted,SUM(c.scrap_qty) AS scrap,MIN(c.id) AS evidence_id
                FROM ".$def['from']." JOIN materials src ON src.id=l.material_id
                WHERE ($where) AND ($src) AND ($dst) AND l.deleted_at IS NULL AND src.deleted_at IS NULL AND t.deleted_at IS NULL
                AND c.status='posted' AND r.status IN ('sent','completed') AND c.date BETWEEN ? AND ?
                GROUP BY l.material_id,src.code,l.target_material_id,t.code,l.unit
                ORDER BY l.material_id,l.target_material_id,l.unit LIMIT ".(self::MAX_GROUPS+1);
            $params=[...$params,...$sp,...$dp];
        } elseif ($topic==='suppliers') {
            foreach (['inventory.grn.view','purchases.po.view','vendors.view','materials.view','inventory.view'] as $key) {
                if (!can($key)) throw new HttpException(403,'Source access denied.');
            }
            $def=ListQuery::definition('goods_receipt_items');
            ListQuery::authorize($def);
            [$where,$params]=ListQuery::baseWhere($def);
            // Receipt scope already includes the PO scope. Apply warehouse inventory, vendor and material
            // scopes as additional intersections rather than revealing hidden source identities.
            [$v,$vp]=ProcessingRepository::vendorScope();
            [$m,$mp]=MaterialRepository::scope('materials.view','mat');
            [$w,$wp]=\App\Modules\Inventory\StockRepository::warehouseScope('inventory.view');
            $sql="SELECT v.id AS vendor_id,v.name AS vendor_name,COUNT(*) AS n,
                SUM(CASE WHEN l.qty_rejected>0 THEN 1 ELSE 0 END) AS rejected_lines,
                SUM(CASE WHEN r.received_at>o.expected_delivery_at THEN 1 ELSE 0 END) AS late_lines,
                MIN(r.id) AS evidence_id
                FROM ".$def['from']." JOIN vendors v ON v.id=o.vendor_id JOIN materials mat ON mat.id=l.material_id
                WHERE ($where) AND ($v) AND ($m) AND ($w) AND v.deleted_at IS NULL AND mat.deleted_at IS NULL
                AND pi.po_id=o.id AND pi.material_id=l.material_id AND pi.unit=l.unit
                AND r.status='posted' AND (l.qty_received>0 OR l.qty_rejected>0)
                AND r.received_at BETWEEN ? AND ?
                GROUP BY v.id,v.name ORDER BY v.id LIMIT ".(self::MAX_GROUPS+1);
            $params=[...$params,...$vp,...$mp,...$wp];
        } else {
            throw new HttpException(422,'Unknown analytics topic.');
        }
        return ['sql'=>$sql,'params'=>[...$params,$from,$to],'from'=>$from,'to'=>$to];
    }

    public static function answer(string $topic,bool $ar): array
    {
        try {
            $plan=self::plan($topic);
            return self::format($topic,$ar,$plan,DB::all($plan['sql'],$plan['params']));
        } catch (HttpException $e) {
            if (!in_array($e->status,[403,404],true)) throw $e;
        } catch (\PDOException $e) {
            // Do not print internal SQL/connection details or fabricate a zero.
        }
        return [$ar?'البيانات المطلوبة غير متاحة لحسابك أو مصدرها غير جاهز. لا يمكن حساب مؤشر موثوق.':'Required evidence is unavailable or inaccessible. A reliable metric cannot be calculated.',[]];
    }

    /** SQL result formatter. Source route links point to examples, never imply complete evidence coverage. */
    public static function format(string $topic,bool $ar,array $plan,array $rows): array
    {
        $period=$plan['from'].' – '.$plan['to'];
        $intro=$ar?"آخر 30 يوما بتوقيت القاهرة ($period). كل السجلات المتاحة لصلاحيات حسابك؛ لا يوجد فلتر مورد أو فترة مخصصة.":"Last 30 Cairo calendar days ($period). All records visible to your account; no custom date or supplier filter.";
        if (!$rows) return [$intro."\n".($ar?'لا توجد سجلات منشورة مطابقة؛ هذا لا يثبت أن الهدر أو التأخير صفر.':'No matching posted evidence; this does not establish zero scrap or delay.'),[]];
        if (count($rows)>self::MAX_GROUPS) return [$intro."\n".($ar?'النتائج أكثر من 20 مجموعة؛ افتح سجل المصدر لمراجعتها. لم نحسب ملخصا جزئيا.':'More than 20 groups; inspect the source register. No partial aggregate is reported.'),self::register($topic,$ar)];
        $sources=self::register($topic,$ar);
        if ($topic==='scrap') {
            $intro.="\n".($ar?'خردة مؤكدة في دفعات المرتجع المنشورة من التشغيل الخارجي فقط، لا تقيس هدر المصنع كله أو انحراف BOM. الكميات منفصلة لكل زوج صنف ووحدة.':'Confirmed scrap in posted external-processing return batches only, not factory-wide waste or BOM variance. Quantities are separated by source/return SKU pair and stock unit.');
            foreach($rows as $r) {
                $label=$r['source_code'].' → '.$r['target_code'].' ('.$r['unit'].')';
                $line=$ar?"$label: خردة {$r['scrap']}، قبول {$r['accepted']}، دفعات {$r['n']}.":"$label: scrap {$r['scrap']}, accepted {$r['accepted']}, batches {$r['n']}.";
                $intro.="\n".$line;
                $sources[]=self::evidence('processing.receipts.show',(int)$r['evidence_id'],$label,$ar);
            }
        } else {
            $intro.="\n".($ar?'عدد بنود الاستلام الفعلية المنشورة، وعدد البنود التي سجلت رفض كمية، وعدد البنود التي سجل تاريخ استلامها بعد موعد التسليم المتوقع في أمر الشراء. ليست نسبة كميات ولا نسبة إكمال أو تقييم شامل؛ لا تشمل الطلبات غير المستلمة أو أسباب المرتجعات اللاحقة.':'Counts of non-empty posted receipt-line events, lines with a rejected quantity, and lines received after the PO expected delivery date. Not a quantity ratio, completion rate or overall supplier score; undelivered orders and later return reasons are not measured.');
            foreach($rows as $r) {
                $label=$r['vendor_name'];
                $intro.="\n".($ar?"$label: بنود {$r['n']}، بها رفض {$r['rejected_lines']}، بعد الموعد {$r['late_lines']}.":"$label: lines {$r['n']}, with rejection {$r['rejected_lines']}, after expected date {$r['late_lines']}.");
                $sources[]=self::evidence('receipts.show',(int)$r['evidence_id'],$label,$ar);
            }
        }
        return [$intro,$sources];
    }

    private static function register(string $topic,bool $ar): array
    {
        $name=$topic==='scrap'?'processing.index':'receipts.index';
        $title=$topic==='scrap'?($ar?'سجل التشغيل الخارجي':'External processing register'):($ar?'سجل الاستلام':'Goods receipt register');
        return Router::has($name)?[['title'=>$title,'url'=>route($name)]]:[];
    }
    private static function evidence(string $name,int $id,string $label,bool $ar): array
    {
        return ['title'=>($ar?'مثال سجل مصدر: ':'Example source record: ').$label,'url'=>route($name,['id'=>$id])];
    }
}
