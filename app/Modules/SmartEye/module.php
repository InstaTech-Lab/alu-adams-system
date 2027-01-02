<?php
return [
    'key'=>'smarteye','name'=>'Smart Eye','order'=>2,
    'permissions'=>[
        'smarteye.view'=>['Open AI overview','sensitive'=>true],
        'smarteye.camera'=>['View all factory cameras and incidents','sensitive'=>true],
        'smarteye.ptz'=>['Manually jog configured PTZ cameras','sensitive'=>true],
        'smarteye.ask'=>['Ask ERP assistant','sensitive'=>true],
        'smarteye.locate'=>['Look up last verified staff sighting','sensitive'=>true],
        'smarteye.evidence'=>['View stored incident evidence','sensitive'=>true],
        'smarteye.export'=>['Download camera reports','sensitive'=>true],
    ],
    'menu'=>[['group'=>'main','label'=>'Smart Eye','icon'=>'layout-dashboard','route'=>'eye.home','permission'=>'smarteye.view','order'=>2]],
    'routes'=>[
        ['GET','/ai-center','EyeController@index','smarteye.view','eye.home'],
        ['GET','/ai-center/frames','EyeController@frames','smarteye.camera','eye.frames'],
        ['GET','/ai-center/ptz-cameras','PtzController@cameras','smarteye.ptz','eye.ptz.cameras'],
        ['POST','/ai-center/ptz','PtzController@command','smarteye.ptz','eye.ptz.command'],
        ['GET','/ai-center/evidence','EyeController@evidence','smarteye.evidence','eye.evidence'],
        ['GET','/ai-center/export','EyeController@download','smarteye.export','eye.export'],
        ['POST','/ai-center/location','EyeController@locate','smarteye.locate','eye.locate'],
        ['POST','/ai-center/ask','EyeController@index','smarteye.ask','eye.ask'],
    ],
];
