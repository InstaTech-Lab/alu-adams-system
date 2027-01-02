import sqlite3,time,json
from attendance_bridge import mapping,initialize,collect,deliver
local=sqlite3.connect(':memory:')
local.executescript("""
CREATE TABLE employees(employee_id TEXT, consent_record TEXT);
CREATE TABLE face_templates(employee_id TEXT,model_version TEXT,consent_record TEXT);
CREATE TABLE tracks(track_key TEXT,camera_id TEXT,last_seen REAL);
CREATE TABLE face_reviews(track_key TEXT,employee_id TEXT,similarity REAL,hits INT,updated REAL);
INSERT INTO employees VALUES ('local-private-id','fixture consent'),('no-consent','');
INSERT INTO face_templates VALUES ('local-private-id','opencv-sface-2021dec-v1','fixture'),('no-consent','opencv-sface-2021dec-v1','');
""")
now=time.time()
for track,cam,hits,age,employee in [('one','cam_01',3,2,'local-private-id'),('two','cam_01',2,1,'local-private-id'),('three','cam_02',3,30,'local-private-id'),('four','cam_03',3,1,'local-private-id'),('five','cam_01',3,1,'no-consent')]:
 local.execute('INSERT INTO tracks VALUES(?,?,?)',(track,cam,now-age))
 local.execute('INSERT INTO face_reviews VALUES(?,?,?,?,?)',(track,employee,.7,hits,now-age))
maps=mapping({'employees':{'local-private-id':123,'no-consent':124},'gates':{'cam_01':{'camera':1,'direction':'in'},'cam_02':{'camera':2,'direction':'out'}}})
db=sqlite3.connect(':memory:');initialize(db)
assert collect(local,db,maps,now)==1
assert collect(local,db,maps,now)==0
payload=json.loads(db.execute('SELECT payload FROM queue').fetchone()[0])
assert payload['employee_id']==123 and payload['identity_status']=='candidate'
assert 'local-private-id' not in str(payload) and 'similarity' not in payload and payload['direction']=='in'
def fail(_):raise TimeoutError
assert deliver(db,fail,now)==0
sent=[]
assert deliver(db,sent.append,now)==1 and sent==[payload]
assert deliver(db,sent.append,now)==0
try:
 mapping({'employees':{'a':1,'b':1},'gates':{'cam_01':{'camera':1,'direction':'in'}}})
 raise AssertionError('duplicate mapping accepted')
except ValueError:pass
print('PASS face candidate bridge: explicit mapping, consent, three hits, stale/unknown gates, no biometric fields, stable retry, no automatic verification')
# Exercise the real FastAPI stage endpoint (not Telegram, network or HR writes).
import os,tempfile,secrets
from pathlib import Path
from fastapi.testclient import TestClient
with tempfile.TemporaryDirectory() as t:
 cfg=Path(t)/'cams.json';cfg.write_text(json.dumps([{'name':'Gate fixture','src':'rtsp://example.invalid'}]))
 os.environ.update(SE_CONFIG=str(cfg),SE_DB=':memory:',SE_ORIGIN='https://erp.example',
    SE_KEY=secrets.token_hex(32),SE_VIEW=secrets.token_hex(32),SE_EXTERNAL_FRAMES='1',
    SE_ATTENDANCE_ENABLED='1',SE_ATTENDANCE_KEY=secrets.token_hex(32),SE_ATTENDANCE_VIEW=secrets.token_hex(32),
    SE_ATTENDANCE_GATES='{"1":"in"}')
 import app
 c=TestClient(app.app)
 url='/smart-eye/api/attendance/candidates'
 header={'Authorization':'Bearer '+os.environ['SE_ATTENDANCE_KEY']}
 response=c.post(url,headers=header,json=payload)
 assert response.json()=={'duplicate':False,'review_required':True},response.text
 assert c.post(url,headers=header,json=payload).json()=={'duplicate':True,'review_required':True}
 assert c.post(url,headers={'Authorization':'Bearer '+os.environ['SE_KEY']},json=payload).status_code==401
 assert c.get('/smart-eye/api/attendance/candidate?event_id='+payload['event_id'],headers={'X-SE-View':os.environ['SE_ATTENDANCE_VIEW']}).json()['candidate']['identity_status']=='candidate'
 print('PASS real attendance endpoint receives bridge payload, duplicate and independent-key rejection; review required')
