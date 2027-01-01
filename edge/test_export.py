"""Run with the ERP root as argument. In-memory fixture, local socket, no cameras."""
import os,sys,tempfile,json,subprocess,secrets,threading,time,socket,csv,io
from pathlib import Path
import uvicorn
with tempfile.TemporaryDirectory() as d, socket.socket() as sock:
    cfg=Path(d)/'cfg'
    cfg.write_text(json.dumps([{'name':'Test','src':'rtsp://example.invalid'}]))
    sock.bind(('127.0.0.1',0))
    os.environ.update(SE_URL='http://127.0.0.1:'+str(sock.getsockname()[1]),SE_TEST_EXPORT='1',
                      SE_CONFIG=str(cfg),SE_DB=':memory:',SE_KEY=secrets.token_hex(32),SE_VIEW=secrets.token_hex(32),SE_ORIGIN='https://erp.example')
    import app
    raw=dict(id='=example',at='2026-12-31T22:01:00+00:00',camera=1,action='station_away',employee_id='private')
    app.db.execute("INSERT INTO events VALUES(?,?,?)",('edge:1',json.dumps(raw),'[]'))
    server=uvicorn.Server(uvicorn.Config(app.app,lifespan='off',log_level='error'))
    th=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True)
    th.start()
    try:
        for _ in range(100):
            if server.started:break
            time.sleep(.02)
        content=subprocess.check_output([os.getenv('PHP','php'),str(Path(sys.argv[1])/'tests/smart_eye.php')]).decode('utf-8-sig')
        rows=list(csv.reader(io.StringIO(content)))
        assert len(rows)==2 and rows[1]==['2027-01-01T00:01:00+02:00','1','Away from station','ID: =example'],rows
        print('PASS PHP to private FastAPI, CSV and Cairo date rollover')
    finally:
        server.should_exit=True
        th.join(3)
