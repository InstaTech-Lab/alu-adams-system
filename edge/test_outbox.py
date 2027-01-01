import os,sys,threading,json,sqlite3,tempfile,secrets,time
from pathlib import Path
import uvicorn
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'bench/edge'))
from ppe_monitor_v2 import EventSender
with tempfile.TemporaryDirectory() as d:
    p=Path(d)
    cfg=p/'cfg'
    cfg.write_text(json.dumps([dict(name='Test',src='rtsp://example.invalid')]))
    os.environ.update(SE_KEY=secrets.token_hex(32),SE_VIEW=secrets.token_hex(32),SE_CONFIG=str(cfg),SE_DB=':memory:',SE_ORIGIN='https://erp.example',SE_LOCAL_BRIDGE='1',SE_EXTERNAL_FRAMES='1')
    import app
    import socket
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        from unittest.mock import patch
        import urllib.request
        original=urllib.request.urlopen
        def local(request,**opts):
            assert request.full_url=='http://127.0.0.1:8091/smart-eye/api/events/edge'
            request.full_url=request.full_url.replace(':8091/',':%d/'%sock.getsockname()[1])
            return original(request,**opts)
        server=uvicorn.Server(uvicorn.Config(app.app,log_level='error'))
        th=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True)
        th.start()
        try:
            for i in range(100):
                if server.started:break
                time.sleep(.02)
            sender=EventSender(p/'out',p/'sent','',None,2,2,1)
            ev=dict(event_id='sample',event_type='material_exit_suspected',camera_id='cam_01',timestamp='2027-01-01T12:00:00Z',issue_id=33,material_id=5,warehouse_id=2,employee_id='private')
            sender.submit(ev,[])
            with patch('urllib.request.urlopen',side_effect=TimeoutError):
                sender._retry_pending()
                assert (p/'out/sample/event.json').exists()
            with patch('urllib.request.urlopen',side_effect=local):
                sender._retry_pending()
                assert (p/'sent/sample/event.json').exists()
                assert sender._send(p/'sent/sample')
            raw,=app.db.execute('SELECT raw FROM events').fetchall()
            assert 'private' not in raw[0] and json.loads(raw[0])['issue_id']==33
            print('PASS durable delivery after timeout, loopback HTTP, idempotent retry and privacy')
        finally:server.should_exit=True;th.join(timeout=3)
