"""No real device/network calls: TLS HTTP transport, web app and controller fixture."""
import os, json, ssl, secrets, tempfile, time, threading
from unittest.mock import patch
from pathlib import Path
from xml.etree import ElementTree as ET
from fastapi.testclient import TestClient
from fastapi import HTTPException
import ptz

def rejects(fn, status=None):
    try: fn()
    except (HTTPException, RuntimeError, ptz.DeviceError) as exc:
        if status is not None: assert isinstance(exc,HTTPException) and exc.status_code==status, repr(exc)
        return
    raise AssertionError("Expected rejection")

def test_config():
    cams=[{"name":"PTZ","src":"rtsp://camera-admin:private@192.168.1.20/live"},
          {"name":"Fixed","src":"rtsp://192.168.1.21/live"}]
    key=secrets.token_hex(32)
    fixture={"port":443,"path":"/onvif/ptz_service","profile":"profile-1","user_env":"SE_PTZ_DEVICE_USER",
             "password_env":"SE_PTZ_DEVICE_PASS","manual_only":True,"verified_timeout":True}
    config={"1":fixture}
    env=dict(SE_KEY=secrets.token_hex(32),SE_VIEW=secrets.token_hex(32),SE_PTZ_KEY=key,
             SE_PTZ_DEVICE_USER="operator",SE_PTZ_DEVICE_PASS="synthetic-password",SE_PTZ_CAMERAS=json.dumps(config))
    with patch.dict(os.environ,env,clear=True):
        assert ptz.configure(False,cams)==("",{},None)
        os.environ["SE_PTZ_ENABLED"]="1"
        assert ptz.configure(True,cams)==("",{},None)
        actual,targets,tls=ptz.configure(False,cams)
        assert actual==key and list(targets)==[1] and targets[1].host=="192.168.1.20"
        assert tls.check_hostname and tls.verify_mode==ssl.CERT_REQUIRED
        assert "synthetic-password" not in repr(targets[1])
        with patch.dict(os.environ,{"SE_PTZ_KEY":env["SE_VIEW"]}):
            rejects(lambda:ptz.configure(False,cams))
        for bad in [{"3":fixture},{"1":dict(fixture,verified_timeout=False)},{"1":dict(fixture,manual_only=False)},
                    {"1":dict(fixture,host="evil.local")},{"1":dict(fixture,path="/onvif/../other")},
                    {"1":dict(fixture,port=True)},{"1":dict(fixture,profile="<script>")},
                    {"1":dict(fixture,password_env="SE_PTZ_KEY")}]:
            with patch.dict(os.environ,{"SE_PTZ_CAMERAS":json.dumps(bad)}):
                rejects(lambda:ptz.configure(False,cams))
        for src in ["rtsp://127.0.0.1/x","rtsp://169.254.169.254/x","rtsp://8.8.8.8/x","rtsp://untrusted.example/x"]:
            rejects(lambda:ptz.configure(False,[{"src":src},cams[1]]))
        with patch.dict(os.environ,{"SE_ATTENDANCE_ENABLED":"1","SE_ATTENDANCE_GATES":'{"1":"in"}'}):
            rejects(lambda:ptz.configure(False,cams))
        with patch.dict(os.environ,{"SE_PTZ_CAMERAS":json.dumps({"1":fixture,"2":fixture})}):
            rejects(lambda:ptz.configure(False,[cams[0],cams[0]]))
    print("PASS PTZ off/demo, independent key, strict camera allow-list, TLS, no arbitrary hosts")

class FakeClient:
    def __init__(self,target,tls):
        self.calls=[];self.fail=set();self.active=threading.Event();self.block=None
    def send(self,action,direction=None):
        self.calls.append((action,direction))
        if action=="ContinuousMove":
            self.active.set()
            if self.block: self.block.wait(2)
        if action in self.fail:raise TimeoutError("SECRET")

def test_controller():
    t=ptz.Target("192.168.0.10",443,"/onvif/ptz","token","username","password")
    now=[100.]
    controller=ptz.Controller({1:t,3:t},None,FakeClient,lambda:now[0])
    c=controller.clients[1]
    assert controller.available()[0]=={"id":1,"stop_required":True,"busy":False}
    rejects(lambda:controller.execute(1,"left"),409)
    assert c.calls==[]
    assert controller.execute(1,"stop")=={"status":"stop_acknowledged"}
    assert controller.execute(1,"left")=={"status":"jog_acknowledged"}
    assert c.calls==[("Stop",None),("ContinuousMove","left"),("Stop",None)]
    rejects(lambda:controller.execute(1,"right"),429)
    rejects(lambda:controller.execute(2,"stop"),404)
    now[0]+=1;c.fail={"ContinuousMove"}
    rejects(lambda:controller.execute(1,"up"),502)
    assert c.calls[-2:]==[("ContinuousMove","up"),("Stop",None)]
    now[0]+=1;c.fail={"Stop"}
    rejects(lambda:controller.execute(1,"down"),503)
    assert controller.available()[0]["stop_required"]
    now[0]+=1
    rejects(lambda:controller.execute(1,"up"),409)
    rejects(lambda:controller.execute(1,"stop"),503)
    c.fail=set()
    assert controller.execute(1,"stop")["status"]=="stop_acknowledged"
    # Separate lock per camera; stop request is not acknowledgement until worker sends Stop.
    c.active.clear();c.block=threading.Event();out=[]
    mover=threading.Thread(target=lambda:out.append(controller.execute(1,"zoom_in")))
    mover.start();assert c.active.wait(1)
    rejects(lambda:controller.execute(1,"zoom_out"),409)
    assert controller.execute(1,"stop")=={"status":"stop_requested"}
    assert controller.available()[0]["busy"]
    assert controller.execute(3,"stop")=={"status":"stop_acknowledged"}
    c.block.set();mover.join(2); assert not mover.is_alive()
    assert c.calls[-2:]==[("ContinuousMove","zoom_in"),("Stop",None)]
    assert out==[{"status":"jog_acknowledged"}]
    print("PASS bounded jog, startup Stop gate, cooldown, stop-on-timeout, stop latch, busy guard")

def test_soap():
    t=ptz.Target("192.168.0.10",443,"/onvif/ptz","profile","<operator>","synthetic-secret")
    root=ET.fromstring(ptz.soap_request(t,"ContinuousMove","right"))
    assert root.find(".//"+ptz._tag(ptz.PTZ,"Timeout")).text=="PT0.3S"
    velocity=root.find(".//"+ptz._tag(ptz.TT,"PanTilt"))
    assert velocity.attrib["x"]=="0.2" and velocity.attrib["y"]=="0"
    assert root.find(".//"+ptz._tag(ptz.WSSE,"Username")).text=="<operator>"
    assert root.find(".//"+ptz._tag(ptz.WSSE,"Password")).text!="synthetic-secret"
    assert b"synthetic-secret" not in ptz.soap_request(t,"Stop")
    stop=ET.fromstring(ptz.soap_request(t,"Stop"))
    assert stop.find(".//"+ptz._tag(ptz.PTZ,"PanTilt")).text=="true"
    assert stop.find(".//"+ptz._tag(ptz.PTZ,"Zoom")).text=="true"
    class MockHTTPS:
        calls=[]
        scenario="ok"
        def __init__(self,host,port,timeout,context):
            assert (host,port,timeout)==("192.168.0.10",443,1.5)
            assert context.verify_mode==ssl.CERT_REQUIRED and context.check_hostname
        def request(self,method,path,body,headers):
            self.calls.append((method,path,headers))
            assert method=="POST" and path=="/onvif/ptz"
            assert "synthetic-secret" not in repr(body)
        def getresponse(self):
            if self.scenario=="timeout":raise TimeoutError("secret")
            return self
        @property
        def status(self):return 302 if self.scenario=="redirect" else 200
        def read(self,size):
            assert size==32769
            if self.scenario=="fault":return b"<Fault/>"
            if self.scenario=="oversized":return b"x"*32769
            return f'<s:Envelope xmlns:s="{ptz.SOAP}" xmlns:t="{ptz.PTZ}"><s:Body><t:StopResponse/></s:Body></s:Envelope>'.encode()
        def close(self):pass
    with patch.object(ptz.http.client,"HTTPSConnection",MockHTTPS):
        client=ptz.OnvifClient(t,ssl.create_default_context()); client.send("Stop")
        for error in ("fault","timeout","redirect","oversized"):
            MockHTTPS.scenario=error; rejects(lambda:client.send("Stop"))
    print("PASS SOAP bounds, WS-Security digest, fixed TLS endpoint, fault/timeout/redirection handling")

def test_api():
    with tempfile.TemporaryDirectory() as temp:
        cfg=Path(temp)/"cams.json"
        cfg.write_text(json.dumps([dict(name="PTZ",src="rtsp://192.168.0.1/live"),dict(name="fixed",src="rtsp://192.168.0.2/live")]))
        key,view,control=(secrets.token_hex(32) for _ in range(3))
        env=dict(SE_CONFIG=str(cfg),SE_ORIGIN="https://erp.example",SE_KEY=key,SE_VIEW=view,SE_DB=":memory:",
                 SE_PTZ_ENABLED="1",SE_PTZ_KEY=control,SE_PTZ_DEVICE_USER="operator",SE_PTZ_DEVICE_PASS="sample-password",
                 SE_PTZ_CAMERAS=json.dumps({"1":dict(port=443,path="/onvif/ptz",profile="main",user_env="SE_PTZ_DEVICE_USER",
                  password_env="SE_PTZ_DEVICE_PASS",manual_only=True,verified_timeout=True)}))
        with patch.dict(os.environ,env,clear=True):
            import app
            fake=FakeClient(None,None);app.ptz_controller.clients[1]=fake
            c=TestClient(app.app); base=ptz.PREFIX
            h={"Authorization":"Bearer "+control}
            data={"camera":1,"command":"stop"}
            assert c.get(base+"/cameras",headers={"X-SE-View":view}).status_code==401
            assert c.post(base+"/command",json=data,headers={"Authorization":"Bearer "+key}).status_code==401
            assert c.post(base+"/command",json=data,headers={"X-SE-View":view}).status_code==401
            assert c.post(base+"/command",json=data).status_code==401
            r=c.get(base+"/cameras",headers=h)
            assert r.status_code==200 and r.json()=={"cameras":[{"id":1,"stop_required":True,"busy":False}]}
            assert "sample-password" not in r.text and "192.168" not in r.text and r.headers["Cache-Control"]=="no-store"
            assert fake.calls==[]
            assert c.post(base+"/command",json={"camera":1,"command":"left"},headers=h).status_code==409
            assert c.post(base+"/command",json={"camera":2,"command":"stop"},headers=h).status_code==404
            for body in [{"camera":"1","command":"stop"}, {"camera":True,"command":"stop"}, {"camera":1,"command":"forever"},
                         {**data,"duration":600}, {**data,"host":"169.254.169.254"}, {**data,"velocity":999}]:
                assert c.post(base+"/command",json=body,headers=h).status_code==422
            assert c.post(base+"/command",data=data,headers=h).status_code==415
            assert c.post(base+"/command",json={**data,"ignored":"x"*300},headers=h).status_code==413
            # PTZ control key cannot read ordinary feeds or write events.
            assert c.get("/smart-eye/api/state",headers=h).status_code==403
            assert c.post("/smart-eye/api/events/edge",json={},headers=h).status_code==401
            assert c.post(base+"/command",json=data,headers=h).json()=={"status":"stop_acknowledged"}
            assert c.post(base+"/command",json={"camera":1,"command":"left"},headers=h).status_code==409
            app.latest[1]=(time.monotonic(),b'synthetic-preview')
            assert c.post(base+"/command",json={"camera":1,"command":"left"},headers=h).json()=={"status":"jog_acknowledged"}
            assert fake.calls==[("Stop",None),("ContinuousMove","left"),("Stop",None)]
    print("PASS integrated private API keys, strict payload/size/camera validation, capabilities and control")

if __name__=="__main__":
    test_config();test_controller();test_soap();test_api()
