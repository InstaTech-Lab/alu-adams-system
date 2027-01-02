<?php use App\Core\{Csrf,View}; use App\Modules\Attendance\AttendanceRepository as A; ?>
<?= View::partial('partials/page_header',['title'=>$title,'subtitle'=>t('Smart Eye candidates require independent HR identity and direction confirmation. No automatic attendance or payroll posting.')]) ?>
<p>هذه القائمة للمراجعة البشرية فقط؛ لا تعتمد على التعرّف الآلي وحده. تحقق من هوية الموظف واتجاه الدخول أو الخروج من مصدر مستقل قبل الاعتماد. لا توجد خصومات أو قرارات حضور آلية.</p>
<form method="get" action="<?= e(route('attendance.index')) ?>">
<label for="attendance-day"><?= e(t('Attendance day (Cairo)')) ?></label>
<input id="attendance-day" name="day" type="date" required value="<?= e($day) ?>">
<button class="btn btn-light"><?= e(t('Show')) ?></button>
</form>
<h2><?= e(t('Pending candidates')) ?></h2>
<?php if($edgeError): ?><p role="status">خدمة ترشيحات الكاميرات غير متاحة لهذا اليوم. السجل المعتمد محفوظ أدناه.</p><?php endif; ?>
<?php if(!$rows&&!$edgeError): ?><p><?= e(t('No reviewable candidates on this page.')) ?></p><?php endif; ?>
<div class="table-responsive"><table class="table"><thead><tr><th><?= e(t('Employee')) ?></th><th><?= e(t('Camera')) ?></th><th><?= e(t('Direction / Cairo time')) ?></th><th><?= e(t('Review')) ?></th></tr></thead><tbody>
<?php foreach($rows as $r): ?><tr>
<td><?= e($r['code'].' · '.$r['name']) ?></td><td><?= e((string)$r['camera']) ?></td>
<td><?= e($r['direction']==='in'?'دخول':'خروج') ?><br><?= e(A::localTime($r['observed_at'])) ?></td>
<td><?php if($r['may_review']): ?><form method="post" action="<?= e(route('attendance.review')) ?>">
<input type="hidden" name="_token" value="<?= e(Csrf::token()) ?>">
<input type="hidden" name="event_id" value="<?= e($r['event_id']) ?>">
<input type="hidden" name="hash" value="<?= e($r['hash']) ?>">
<input type="hidden" name="day" value="<?= e($day) ?>">
<label>سبب قرار المراجعة <input name="reason" required minlength="5" maxlength="500"></label>
<label><input type="checkbox" required name="confirmed" value="1"> راجعت الهوية والاتجاه من مصدر مستقل</label>
<button name="decision" value="approved" class="btn btn-primary">اعتماد حضور / انصراف</button>
<button name="decision" value="rejected" class="btn btn-light">رفض الترشيح</button>
</form><?php else: ?><span><?= e(t('Review unavailable for this account')) ?></span><?php endif; ?></td></tr><?php endforeach; ?>
</tbody></table></div>
<?php if($next!==null): ?><a class="btn btn-light" href="<?= e(route('attendance.index',[],['day'=>$day,'after'=>$next])) ?>"><?= e(t('Next candidate page')) ?></a><?php endif; ?>
<h2><?= e(t('Reviewed HR attendance ledger')) ?></h2>
<?php if(count($ledger)>1000): ?><p role="status"><?= e(t('Showing first 1,000 records only.')) ?></p><?php endif; ?>
<div class="table-responsive"><table class="table"><thead><tr><th><?= e(t('Employee')) ?></th><th><?= e(t('Direction / Cairo time')) ?></th><th><?= e(t('Decision')) ?></th><th><?= e(t('Reason')) ?></th><th><?= e(t('Reviewer / time')) ?></th></tr></thead><tbody>
<?php foreach(array_slice($ledger,0,1000) as $r): ?><tr>
<td><?= e($r['code'].' · '.$r['name']) ?></td><td><?= e($r['direction']==='in'?'دخول':'خروج') ?><br><?= e(A::localTime($r['observed_at_utc'])) ?></td>
<td><?= e($r['decision']==='approved'?'معتمد':'مرفوض') ?></td>
<td><?= e($r['review_reason']) ?></td><td><?= e((string)$r['reviewed_by']) ?> · <?= e(A::localTime($r['reviewed_at_utc'])) ?></td></tr><?php endforeach; ?>
</tbody></table></div>
