import json, os, secrets, tempfile, subprocess, time, sqlite3, re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from edge_bridge import payload
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)/'cfg.json'
    p.write_text(json.dumps([dict(name=str(i),src='rtsp://example.invalid/demo') for i in range(25)]))
    os.environ.update(SE_CONFIG=str(p),SE_EXTERNAL_FRAMES='1',SE_DB=':memory:',SE_KEY=secrets.token_hex(32),SE_VIEW=secrets.token_hex(32),SE_ORIGIN='https://erp.example')
    import app
    root='/smart-eye/api/'
    w={'Authorization':'Bearer '+app.key}
    r={'X-SE-View':app.viewer}
    clips=sorted((Path(__file__).resolve().parents[1]/'bench').glob('*.mp4'))
    def decode(i):
        data=subprocess.check_output(['ffmpeg','-v','error','-threads','1','-i',str(clips[i%5]),'-an','-vf','fps=5,scale=416:234','-frames:v','10','-threads','1','-c:v','mjpeg','-f','image2pipe','-'])
        frames=[x+b'\xff\xd9' for x in data.split(b'\xff\xd9') if x]
        assert len(frames)==10
        return frames
    if len(clips)==5:
        t=time.monotonic()
        with ThreadPoolExecutor(4) as pool:frames=list(pool.map(decode,range(25)))
        print('25 file decoders, 250 scaled JPEG frames including process startup, seconds',round(time.monotonic()-t,3))
    else:
        frames=[[b'\xff\xd8fake\xff\xd9']*10]*25
        print('Mock frame transport only')
    with TestClient(app.app) as c:
        assert c.post(root+'preview/1',headers=r,content=frames[0][0]).status_code==401
        assert c.post(root+'preview/26',headers=w,content=frames[0][0]).status_code==404
        assert c.post(root+'preview/1',headers=w,content=b'x'*150001).status_code==413
        t=time.monotonic()
        for n in range(10):
            for i,seq in enumerate(frames,1):
                assert c.post(root+f'preview/{i}',headers=w,content=seq[n]).is_success
            grid=c.get(root+'grid',headers=r).json()['cameras']
            assert len(grid)==25 and all(x['online'] and x['jpg'] for x in grid)
        print('250 preview posts and 10 grid reads, TestClient seconds',round(time.monotonic()-t,3))
        for i,kind in [(3,'material_exit_suspected'),(7,'station_away'),(24,'restricted_zone_intrusion')]:
            ev=payload(dict(camera_id=f'cam_{i:02}',event_type=kind,event_id=str(i),timestamp='2027-01-01T12:00:00Z',erp_employee_id=77,identity_status='verified' if i==7 else 'unknown',issue_id=33,warehouse_id=2,material_id=5))
            assert c.post(root+'events/edge',headers=w,json=ev).is_success
            assert c.post(root+'events/edge',headers=w,json=ev).json()['duplicate']
        rows=c.get(root+'history?start=2027-01-01&end=2027-01-01',headers=r).json()['rows']
        by={i['camera']:i for i in rows}
        assert len(rows)==3 and by[7]['verified_employee']==77 and 'verified_employee' not in by[3] and by[3]['issue_id']==33 and 'issue_id' not in by[24]
        alerts=c.get(root+'grid',headers=r).json()['alerts']
        assert {a['camera'] for a in alerts}=={3,7,24}
        assert all(set(a)=={'camera','title','at'} for a in alerts)
        assert 'verified_employee' not in c.get(root+'grid',headers=r).text
        print('PASS access, bounds, replay, verified-only identity, issue context, restricted area')
    db=sqlite3.connect(':memory:')
    db.executescript("""CREATE TABLE stock_movements(source_id,source_line,material_id,warehouse_id,source_type,type,qty);
    CREATE TABLE store_document_items(document_id,id,material_id,deleted_at);
    INSERT INTO stock_movements VALUES(33,10,5,2,'issue','issue',-3);
    INSERT INTO store_document_items VALUES(33,10,5,NULL);""")
    src=(Path(__file__).resolve().parents[1]/'app/Modules/SmartEye/ReviewRepository.php').read_text()
    sql=re.search(r'DB::value\("([^"]+)"',src)[1]
    for args in [(33,2,5),(32,2,5),(33,1,5),(33,2,6)]:
        assert bool(db.execute(sql,args).fetchone())==(args==(33,2,5))
    db.execute('update store_document_items set deleted_at=1')
    assert not db.execute(sql,(33,2,5)).fetchone()
    print('PASS SQLite fixture for exact ledger SQL, wrong issue/store/SKU and deleted line')
