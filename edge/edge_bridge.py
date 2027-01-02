"""Invoke from an outbox worker, never in the video inference thread."""
import os, json, urllib.request, re
def payload(event):
    m=re.fullmatch('cam_(0[1-9]|1[0-9]|2[0-5])', event['camera_id'])
    if not m:raise ValueError('Camera mapping required')
    kind={'no_helmet':'helmet_missing','no_vest':'vest_missing'}.get(event['event_type'],event['event_type'])
    if kind not in ('helmet_missing','vest_missing','smoking_suspected','station_away','station_returned','station_interrupted','restricted_zone_intrusion','material_exit_suspected','camera_offline'):
        return None
    extra={}
    if event.get('identity_status')=='verified' and re.fullmatch('[1-9][0-9]{0,8}',str(event.get('erp_employee_id'))):
        extra['verified_employee']=int(event['erp_employee_id'])
    if event['event_type']=='material_exit_suspected':
        for name in ('issue_id','warehouse_id','material_id'):
            if name in event:extra[name]=event[name]
    return dict(**extra,id=event['event_id'],at=event['timestamp'],action=kind,camera=int(m[1]))
def publish(event):
    data=payload(event)
    if data is None:return 'ignored'
    req=urllib.request.Request('http://127.0.0.1:8091/smart-eye/api/events/edge',json.dumps(data).encode(),{'Content-Type':'application/json','Authorization':'Bearer '+os.environ['SE_KEY']})
    with urllib.request.urlopen(req,timeout=3) as res:return json.load(res)

def publish_evidence(event, jpeg):
    """Call only with the original persisted incident JPEG, after event ACK."""
    from urllib.parse import urlencode
    data=payload(event)
    if data is None:
        return 'ignored'
    req=urllib.request.Request('http://127.0.0.1:8091/smart-eye/api/evidence?'+urlencode({'event_id':data['id']}),jpeg,
        {'Content-Type':'image/jpeg','Authorization':'Bearer '+os.environ['SE_KEY']})
    with urllib.request.urlopen(req,timeout=5) as res:
        return json.load(res)
