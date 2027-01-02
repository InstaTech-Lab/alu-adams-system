<?php
// Explicit grant required; no default role promotion.
return [
    'key'=>'attendance','name'=>'HR Attendance','order'=>601,
    'permissions'=>[
        'hr.attendance.view'=>['View Smart Eye attendance candidates and ledger','sensitive'=>true],
        'hr.attendance.review'=>['Confirm or reject Smart Eye attendance candidates','sensitive'=>true],
    ],
    'routes'=>[
        ['GET','/hr/attendance','AttendanceController@index','hr.attendance.view','attendance.index'],
        ['POST','/hr/attendance/review','AttendanceController@review','hr.attendance.review','attendance.review'],
    ],
    'menu'=>[['group'=>'hr','label'=>'Attendance review','icon'=>'users-group','route'=>'attendance.index','permission'=>'hr.attendance.view']],
];
