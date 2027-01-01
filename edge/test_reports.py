import os, tempfile, json, secrets, time
from pathlib import Path
from fastapi.testclient import TestClient
with tempfile.TemporaryDirectory() as d:
    cfg=Path(d)/'test.json'
    cfg.write_text(json.dumps([dict(src='rtsp://example.invalid/demo',name=f'Camera {i}') for i in range(1,26)]))
    os.environ.update(SE_CONFIG=str(cfg),SE_DB=':memory:',SE_KEY=secrets.token_hex(32),
                      SE_VIEW=secrets.token_hex(32),SE_ORIGIN='https://erp.example')
    import app
    client=TestClient(app.app)
    read={'X-SE-View':app.viewer}
    root='/smart-eye/api/'
    q='history?start=2027-01-01&end=2027-01-01'
    def get(path=q):
        return client.get(root+path,headers=read)
    assert client.get(root+q).status_code==403
    app.latest[25]=(time.monotonic(),bytes([25])+b'jpeg')
    grid=get('grid').json()['cameras']
    assert len(grid)==25 and grid[-1]['jpg']=='anBlZw==' and not grid[0]['jpg']
    assert 'rtsp' not in str(grid)
    for i in range(36):
        event=dict(id=str(i),camera=25,employee_id='private',at='2026-12-31T22:10:00Z',action='station_away')
        assert client.post(root+'events/edge',json=event,headers={'Authorization':'Bearer '+app.key}).status_code==200
    assert len(get().json()['rows'])==36 and 'private' not in get().text
    assert not get(q+'&camera=2').json()['rows']
    assert not get(q+'&kind=camera_offline').json()['rows']
    assert get(q+'&camera=26').status_code==422
    assert get('history?start=2027-01-01&end=2027-02-01').status_code==422
    print('PASS grid, viewer key, time zone, redaction, 36 event history, filters and limits')
