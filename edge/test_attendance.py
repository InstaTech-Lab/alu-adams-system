"""Synthetic private edge API + real PHP review repository over loopback, fixture ERP DB."""
import os, sys, tempfile, secrets, json, subprocess, socket, threading, time
from datetime import datetime, timezone, timedelta
from pathlib import Path
import uvicorn
from fastapi.testclient import TestClient

ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as d:
    cfg=Path(d)/"cams.json"
    cfg.write_text(json.dumps([{"name":"Entry","src":"rtsp://example.invalid"},{"name":"Exit","src":"rtsp://example.invalid"}]))
    os.environ.update(SE_CONFIG=str(cfg),SE_DB=":memory:",SE_ORIGIN="https://erp.example",
                      SE_KEY=secrets.token_hex(32),SE_VIEW=secrets.token_hex(32),
                      SE_ATTENDANCE_KEY=secrets.token_hex(32),SE_ATTENDANCE_VIEW=secrets.token_hex(32),
                      SE_ATTENDANCE_ENABLED="1",SE_ATTENDANCE_GATES='{"1":"in","2":"out"}')
    import app
    from attendance import PREFIX, configure, prune
    client=TestClient(app.app)
    write={"Authorization":"Bearer "+os.environ["SE_ATTENDANCE_KEY"]}
    read={"X-SE-View":os.environ["SE_ATTENDANCE_VIEW"]}
    p=PREFIX+"/candidates"
    now=datetime.now(timezone.utc)-timedelta(minutes=3)
    def candidate(event_id,employee=11,seconds=0,direction="in"):
        return dict(event_id=event_id,employee_id=employee,camera=1 if direction=="in" else 2,
                    direction=direction,observed_at=(now+timedelta(seconds=seconds)).isoformat(),identity_status="candidate")
    one=candidate("one")
    assert client.post(p,json=one).status_code==401
    assert client.post(p,json=one,headers={"Authorization":"Bearer "+os.environ["SE_KEY"]}).status_code==401
    assert client.get(PREFIX+"/candidate",params={"event_id":"one"},headers={"X-SE-View":os.environ["SE_VIEW"]}).status_code==403
    os.environ["SE_ATTENDANCE_ENABLED"]="0"
    assert client.post(p,json=one,headers=write).status_code==404
    os.environ["SE_ATTENDANCE_ENABLED"]="1"
    assert client.post(p,json={**one,"identity_status":"unknown"},headers=write).status_code==422
    assert client.post(p,json={**one,"employee_id":"11"},headers=write).status_code==422
    assert client.post(p,json={**one,"face_template":"forbidden"},headers=write).status_code==422
    assert client.post(p,json={**one,"face_template":"X"*2048},headers=write).status_code==413
    assert client.post(p,data="not json",headers=write).status_code==415
    assert client.post(p,json={**one,"observed_at":123},headers=write).status_code==422
    assert client.post(p,json={**one,"camera":2},headers=write).status_code==422
    assert client.post(p,json={**one,"observed_at":(now+timedelta(days=1)).isoformat()},headers=write).status_code==422
    assert client.post(p,json={**one,"observed_at":(now-timedelta(days=9)).isoformat()},headers=write).status_code==422
    r=client.post(p,json=one,headers=write)
    assert r.status_code==200,r.text
    assert r.json()=={"duplicate":False,"review_required":True}
    assert client.post(p,json=one,headers=write).json()["duplicate"]
    assert client.post(p,json={**one,"employee_id":12},headers=write).status_code==409
    for c in [candidate("near",seconds=4),candidate("out",seconds=20,direction="out"),
              candidate("outside",employee=12),candidate("self",employee=13),
              candidate("retired",employee=14),candidate("reject",seconds=50),candidate("auditfail",seconds=85)]:
        r=client.post(p,json=c,headers=write);assert r.status_code==200,r.text
    assert app.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]==0, "attendance not sent to violation events"
    candidate_result=client.get(PREFIX+"/candidate",params={"event_id":"one"},headers=read).json()["candidate"]
    assert set(candidate_result)==set(one)
    site_day=now.astimezone(__import__("zoneinfo").ZoneInfo("Africa/Cairo")).date().isoformat()
    page=client.get(p,params={"day":site_day},headers=read).json()
    assert len(page["rows"])==8 and page["next"] is None,page
    assert client.get(p,params={"day":site_day,"after":-1},headers=read).status_code==422
    # Invalid gate config and shared secrets cannot activate.
    old=os.environ["SE_ATTENDANCE_GATES"]
    os.environ["SE_ATTENDANCE_GATES"]='{"3":"in"}'
    try: configure(False,2);raise AssertionError("Bad gate")
    except RuntimeError: pass
    os.environ["SE_ATTENDANCE_GATES"]=old
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        os.environ["SE_URL"]="http://127.0.0.1:"+str(sock.getsockname()[1])
        server=uvicorn.Server(uvicorn.Config(app.app,lifespan="off",log_level="error"))
        th=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        th.start()
        try:
            for _ in range(100):
                if server.started: break
                time.sleep(.02)
            assert server.started
            print(subprocess.check_output([os.environ.get("PHP","php"),str(ROOT/"tests/hr_attendance.php")],text=True).strip())
        finally:
            server.should_exit=True;th.join(3)
    for i in range(105):
        c=candidate("paging-"+str(i),seconds=0)
        assert client.post(p,json=c,headers=write).status_code==200
    first=client.get(p,params={"day":site_day},headers=read).json()
    second=client.get(p,params={"day":site_day,"after":first["next"]},headers=read).json()
    assert len(first["rows"])==100 and len(second["rows"])==13 and second["next"] is None
    assert not ({r["event_id"] for r in first["rows"]}&{r["event_id"] for r in second["rows"]})
    prune(app.db,datetime.now(timezone.utc)+timedelta(days=8))
    assert app.db.execute("SELECT count(*) FROM attendance_candidates").fetchone()[0]==0
print("PASS attendance candidate dedicated auth, gate direction, validation, idempotency, no general event leakage and expiry")
