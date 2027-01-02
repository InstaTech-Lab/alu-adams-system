import os, secrets, tempfile,json
from pathlib import Path
from datetime import datetime,timedelta,timezone
from fastapi.testclient import TestClient
with tempfile.TemporaryDirectory() as t:
    cfg=Path(t)/'cfg';cfg.write_text(json.dumps([{'name':str(i),'src':'rtsp://example.invalid'} for i in range(2)]))
    os.environ.update(SE_CONFIG=str(cfg),SE_ORIGIN='https://erp.example',SE_KEY=secrets.token_hex(32),
                      SE_VIEW=secrets.token_hex(32),SE_DB=':memory:',SE_EXTERNAL_FRAMES='1')
    import app,observations
    c=TestClient(app.app);r={'X-SE-View':app.viewer};w={'Authorization':'Bearer '+app.key}
    url='/smart-eye/api/observations';query='/smart-eye/api/last-seen?employee_id=12'
    now=datetime.now(timezone.utc)
    ev={'employee_id':12,'camera':1,'seen_at':(now-timedelta(seconds=5)).isoformat(),'identity_status':'verified'}
    assert c.post(url,json=ev,headers=w).status_code==404
    os.environ['SE_LOCATION_ENABLED']='1'
    assert c.post(url,json=ev,headers=r).status_code==401
    assert c.get(query,headers=w).status_code==403
    assert c.post(url,json=dict(ev,identity_status='unknown'),headers=w).status_code==422
    assert c.post(url,json=dict(ev,seen_at=(now+timedelta(hours=1)).isoformat()),headers=w).status_code==422
    assert c.post(url,json=dict(ev,seen_at=(now-timedelta(days=2)).isoformat()),headers=w).status_code==422
    assert c.get(query,headers=r).json()['status']=='not_seen'
    assert c.post(url,json=ev,headers=w).is_success
    v=c.get(query,headers=r).json();assert v['camera']==1 and not v['stale'] and 'employee_id' not in v
    assert c.post(url,json=dict(ev,camera=2,seen_at=(now-timedelta(seconds=4)).isoformat()),headers=w).is_success
    assert c.get(query,headers=r).json()['status']=='ambiguous'
    assert c.post(url,json=dict(ev,seen_at=(now-timedelta(seconds=35)).isoformat()),headers=w).is_success
    assert c.get(query,headers=r).json()['status']=='ambiguous' # older packet cannot overwrite
    assert observations.last(app.db,12,now+timedelta(minutes=1))['status']=='ambiguous'
    assert observations.prune(app.db,now+timedelta(days=2))==2
    assert c.get(query,headers=r).json()['status']=='not_seen'
print('PASS disabled default, auth, verified-only, clock bounds, last sighting, ambiguity, out of order, cleanup')
