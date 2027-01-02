import os, secrets, tempfile, json, io, hashlib
from pathlib import Path
from PIL import Image
from fastapi.testclient import TestClient
with tempfile.TemporaryDirectory() as tmp:
    cfg=Path(tmp)/'cams.json'
    cfg.write_text(json.dumps([{'name':'Gate','src':'rtsp://example.invalid/path'}]))
    os.environ.update(SE_CONFIG=str(cfg),SE_ORIGIN='https://erp.example',SE_KEY=secrets.token_hex(32),
                      SE_VIEW=secrets.token_hex(32),SE_DB=':memory:',SE_EXTERNAL_FRAMES='1',SE_EVIDENCE_ENABLED='1')
    import app
    c=TestClient(app.app)
    read={'X-SE-View':app.viewer}
    write={'Authorization':'Bearer '+app.key,'Content-Type':'image/jpeg'}
    event='/smart-eye/api/events/edge'; proof='/smart-eye/api/evidence?event_id=evt'
    def jpg(color):
        out=io.BytesIO(); Image.new('RGB',(64,64),color).save(out,format='JPEG');return out.getvalue()
    original=jpg('red')
    assert c.post(proof,headers=write,content=original).status_code==404
    assert c.get(proof).status_code==403
    assert c.post(event,headers={'Authorization':'Bearer '+app.key},json={'id':'evt','action':'helmet_missing','camera':1,'at':'2027-01-02T01:00:00Z'}).json()['reviews']==1
    assert c.post(proof,headers=read,content=original).status_code==401
    assert c.post(proof,headers=write,content=b'not jpeg').status_code==422
    assert c.post(proof,headers=write,content=b'x'*350001).status_code==413
    assert c.post(proof,headers=write,content=original).json()['sha256']==hashlib.sha256(original).hexdigest()
    assert c.post(proof,headers=write,content=original).json()['duplicate']
    assert c.post(proof,headers=write,content=jpg('blue')).status_code==409
    import base64
    assert base64.b64decode(c.get(proof,headers=read).json()['jpeg'])==original
    assert c.get(proof,headers=write).status_code==403
    hist=c.get('/smart-eye/api/history?start=2027-01-02&end=2027-01-02',headers=read).json()
    assert hist['rows'][0]['has_evidence'] is True and 'jpeg' not in str(hist)
    # ERP audit feed lists findings, does not expose records or personal fields.
    assert c.post('/smart-eye/api/events/erp',headers={'Authorization':'Bearer '+app.key},json={'id':'x','action':'stock_withdrawal','quantity':-1,'employee_id':'private','at':'2027-01-02T01:00:00Z'}).is_success
    r=c.get('/smart-eye/api/audit?start=2027-01-02&end=2027-01-02',headers=read)
    assert r.is_success and r.json()['rows'] and 'private' not in r.text
    assert c.get('/smart-eye/api/audit?start=2027-01-02&end=2027-01-02').status_code==403
    with app.db: app.db.execute("UPDATE evidence SET jpeg=?",(jpg('blue'),))
    assert c.get(proof,headers=read).status_code==500
    os.environ['SE_EVIDENCE_ENABLED']='0'
    assert c.get(proof,headers=read).status_code==404
print('PASS evidence auth, event association, validation, immutability, integrity, opt-in, audit findings and redaction')
from evidence_worker import archive_one
with tempfile.TemporaryDirectory() as t:
    p=Path(t)/'test-evt';p.mkdir()
    (p/'event.json').write_text(json.dumps({'event_id':'test-evt','camera_id':'cam_01','event_type':'no_vest','timestamp':'2027-01-02T01:00:00Z'}))
    (p/'snap_1.jpg').write_bytes(b'old')
    (p/'snap_10.jpg').write_bytes(b'final event frame')
    sent=[]
    def mock(ev,data):
        from edge_bridge import payload
        assert payload(ev)['action']=='vest_missing'
        sent.append(data)
        return {'sha256':hashlib.sha256(data).hexdigest()}
    assert archive_one(p,mock)=='archived'
    assert sent==[b'final event frame']
    assert archive_one(p,mock)=='skip'
print('PASS engine event mapping and actual final snapshot selection, persistent receipt')
