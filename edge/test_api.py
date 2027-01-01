import os,secrets,tempfile,json
from pathlib import Path
from fastapi.testclient import TestClient
with tempfile.TemporaryDirectory() as d:
    cfg=Path(d)/'cams.json'
    cfg.write_text(json.dumps([{"name":"Gate","src":"rtsp://example.invalid/path"}]))
    os.environ.update(SE_CONFIG=str(cfg), SE_ORIGIN='https://erp.example', SE_KEY=secrets.token_hex(32),SE_VIEW=secrets.token_hex(32),SE_DB=':memory:')
    import app
    c=TestClient(app.app)
    root='/smart-eye/'
    read={'X-SE-View':app.viewer}
    write={'Authorization':'Bearer '+app.key}
    url=root+'api/events/edge'
    state=root+'api/state'
    ev=dict(id='a',action='station_away',at='2026-12-31T10:00:00+02:00',camera=1)
    assert c.get(state).status_code==403
    assert c.post(url,json=ev,headers=read).status_code==401
    assert c.post(url,json=ev,headers=write).json()['reviews']==1
    assert c.post(url,json=ev,headers=write).json()['duplicate']
    assert c.post(url,json=dict(ev,action='camera_offline'),headers=write).status_code==409
    assert c.post(url,json=dict(ev,camera=2),headers=write).status_code==422
    assert c.post(root+'api/events/erp',headers=write,json=dict(id='a',action='stock_withdrawal',quantity=3,at=ev['at'])).json()['reviews']>=1
    r=c.get(state,headers=read)
    assert len(r.json()['alerts'])>=2 and 'rtsp:' not in r.text
    from starlette.websockets import WebSocketDisconnect
    try:
        with c.websocket_connect(root+'ws',headers={**read,'origin':'https://evil.example'}):raise AssertionError
    except WebSocketDisconnect:pass
    with c.websocket_connect(root+'ws',headers={**read,'origin':app.origin}) as ws:
        assert ws.receive_json()['alerts']==r.json()['alerts']
        print('PASS: read/write separation, retry, conflicts, camera bounds, ERP rules, redaction, WS origin and initial replay',flush=True)
from edge_bridge import payload
assert payload(dict(camera_id="cam_01",event_id="a",event_type="station_away",timestamp=ev["at"],employee_id="private"))==ev
print("PASS: adapter mapping excludes employee details")
