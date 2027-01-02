"""Single-site staging bridge. One Uvicorn worker on loopback."""
import asyncio as a,os,json,sqlite3,time,secrets,shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from datetime import datetime,timezone
from fastapi import FastAPI,Request,WebSocket,WebSocketDisconnect,HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel,Field,ConfigDict,AwareDatetime
import erp_rules, evidence, observations, attendance, ptz
ROOT=Path(__file__).resolve().parent
key=os.getenv('SE_KEY','')
viewer=os.getenv('SE_VIEW','')
origin=os.getenv('SE_ORIGIN','')
config=os.getenv('SE_CONFIG','')
demo=not config
if demo and os.getenv('SE_DEMO')!='1':
    raise RuntimeError('Set SE_CONFIG before starting the bridge')
if not demo and (min(len(key),len(viewer))<32 or key==viewer or not origin.startswith('https://')):
    raise RuntimeError('Configure separate write and view secrets and HTTPS ERP origin')
if demo:
    clips=sorted((ROOT/'media').glob('*.mp4'))
    if len(clips)!=5: raise RuntimeError('Five demo clips required')
    cams=[dict(name=('بوابة' if i<2 else 'مخرج' if i<6 else 'منطقة عمل' if i<21 else 'منطقة محظورة')+' '+str(i+1).zfill(2),src=str(clips[(i+i//5)%5])) for i in range(25)]
else:
    cams=json.loads(Path(config).read_text())
    if not 1<=len(cams)<=25 or not all(c['src'].startswith('rtsp://') and c['name'] for c in cams):raise ValueError('Invalid config')
db=sqlite3.connect(os.getenv('SE_DB','demo.sqlite' if demo else 'stage.sqlite'),check_same_thread=False)
db.execute('CREATE TABLE IF NOT EXISTS events(k TEXT PRIMARY KEY, raw TEXT, flags TEXT)')
evidence.initialize(db)
observations.initialize(db)
latest={}
async def reader(i,src):
    while True:
        args=['-re','-stream_loop','-1'] if demo else ['-rtsp_transport','tcp','-timeout','5000000']
        p=await a.create_subprocess_exec('ffmpeg','-nostdin','-loglevel','error','-threads','1',*args,'-i',src,'-an','-vf','fps=3,scale=416:234:force_original_aspect_ratio=decrease,pad=416:234:(ow-iw)/2:(oh-ih)/2','-threads','1','-q:v','6','-c:v','mjpeg','-f','image2pipe','-',stdout=-1,stderr=-3,limit=1024*1024)
        try:
            while True:
                b=await a.wait_for(p.stdout.readuntil(b'\xff\xd9'),10)
                if b.startswith(b'\xff\xd8'):latest[i]=(time.monotonic(),bytes([i])+b)
        except (a.IncompleteReadError,a.LimitOverrunError,TimeoutError):pass
        finally:
            if p.returncode is None:
                try:p.kill()
                except ProcessLookupError:pass
            await p.communicate()
            latest.pop(i,None)
        await a.sleep(2)
@asynccontextmanager
async def lifespan(app):
    if not shutil.which('ffmpeg'):raise RuntimeError('FFmpeg missing')
    tasks=[] if os.getenv("SE_EXTERNAL_FRAMES")=="1" else [a.create_task(reader(i,c['src'])) for i,c in enumerate(cams,1)]
    try:yield
    finally:
        for t in tasks:t.cancel()
        await a.gather(*tasks,return_exceptions=True)
app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
app.include_router(attendance.router(db,demo,len(cams)))
try:
    ptz_key, ptz_targets, ptz_tls = ptz.configure(demo,cams)
except RuntimeError:
    # A misconfigured optional actuator must not take the live wall offline.
    import logging
    logging.getLogger("smarteye").warning("PTZ configuration invalid; PTZ disabled")
    ptz_key, ptz_targets, ptz_tls = "", {}, None
ptz_controller = ptz.Controller(ptz_targets,ptz_tls)
app.include_router(ptz.router(ptz_key,ptz_controller,
    lambda camera: camera in latest and time.monotonic()-latest[camera][0]<3))
def view(r):
    if demo:return r.headers.get('host') in ('localhost:8091','127.0.0.1:8091')
    return secrets.compare_digest(r.headers.get('x-se-view',''),viewer)
@app.middleware('http')
async def check(r:Request,call):
    if r.url.path.startswith(ptz.PREFIX+'/'):
        try:
            ptz.authorize(r,ptz_key)
        except HTTPException as exc:
            return __import__('fastapi').Response(status_code=exc.status_code)
        res=await call(r)
        res.headers['Cache-Control']='no-store'
        res.headers['Content-Security-Policy']="frame-ancestors 'self'"
        return res
    if r.url.path.startswith(attendance.PREFIX+'/'):
        try: attendance.authorize(r,demo)
        except HTTPException as exc: return __import__('fastapi').Response(status_code=exc.status_code)
        res=await call(r)
        res.headers['Cache-Control']='no-store'
        res.headers['Content-Security-Policy']="frame-ancestors 'self'"
        return res
    if r.method=='GET' and not view(r):return __import__('fastapi').Response(status_code=403)
    if r.method=='POST' and (not key or not secrets.compare_digest(r.headers.get('authorization',''),'Bearer '+key)):return __import__('fastapi').Response(status_code=401)
    res=await call(r)
    res.headers['Cache-Control']='no-store'
    res.headers['Content-Security-Policy']="frame-ancestors 'self'"
    return res
@app.get('/smart-eye/')
async def wall():return FileResponse(ROOT/'wall.html')
def state():
    alerts=[]
    for (row,) in db.execute("SELECT flags FROM events WHERE flags!='[]' ORDER BY rowid DESC LIMIT 30"):
        alerts.extend(json.loads(row))
    return dict(demo=demo,cameras=[dict(id=i,name=c['name'],online=i in latest and time.monotonic()-latest[i][0]<3) for i,c in enumerate(cams,1)],alerts=alerts[:30])
@app.get('/smart-eye/api/state')
async def status():return state()
class Event(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False,str_max_length=160)
    id:str=Field(min_length=1)
    action:str
    at:AwareDatetime
    camera:int|None=Field(default=None,ge=1,le=len(cams))
    verified_employee:int|None=Field(default=None,strict=True,ge=1,le=999999999)
    issue_id:int|None=Field(default=None,strict=True,ge=1,le=999999999)
    warehouse_id:int|None=Field(default=None,strict=True,ge=1,le=999999999)
    material_id:int|None=Field(default=None,strict=True,ge=1,le=999999999)
    employee_id:str|None=None
    user_id:str|None=None
    reference:str|None=None
    approved_by:str|None=None
    requested_by:str|None=None
    item_id:str|None=None
    quantity:float|None=None
    stock_balance:float|None=None
    reason:str|None=None
    reference_status:str|None=None
    device_known:bool|None=None
    unit_price:float|None=None
    avg_price:float|None=None
    amount:float|None=None
    customer_id:str|None=None
    zone:str|None=None
camera_types={'helmet_missing':'عدم ارتداء الخوذة','vest_missing':'عدم ارتداء سترة الأمان','smoking_suspected':'اشتباه تدخين للمراجعة','station_returned':'عودة لموقع العمل','station_interrupted':'انقطاع الرصد','station_away':'مغادرة منطقة العمل','material_exit_suspected':'خروج خامة يحتاج مراجعة','restricted_zone_intrusion':'دخول منطقة محظورة','camera_offline':'فقد الاتصال بالكاميرا'}
@app.post('/smart-eye/api/events/{source}')
async def receive(source:str,e:Event):
    v=e.model_dump(exclude_none=True)
    v['at']=e.at.astimezone(timezone.utc).isoformat()
    k=source+':'+e.id
    raw=json.dumps(v,sort_keys=True)
    prev=db.execute('SELECT raw FROM events WHERE k=?',(k,)).fetchone()
    if prev:
        if raw!=prev[0]:raise HTTPException(409,'ID conflict')
        return {'duplicate':True}
    if source=='edge' and e.action in camera_types and e.camera:
        flags=[] if e.action=='station_returned' else [('camera','high',camera_types[e.action])]
    elif source=='erp' and e.action in {'stock_withdrawal','stock_adjustment','invoice_created','invoice_deleted','price_changed','permit_created','approval_granted','goods_received','login','invoice_edited'}:
        history=[json.loads(r[0]) for r in db.execute("SELECT raw FROM events WHERE k LIKE 'erp:%' ORDER BY rowid DESC LIMIT 500")]
        flags=erp_rules.evaluate(v,history,None,erp_rules.merged(None))
    else:raise HTTPException(422,'Invalid source/action or missing camera')
    out=[dict(key=k,source=source,camera=e.camera,title=msg,priority=priority,at=v['at']) for _,priority,msg in flags]
    with db:db.execute('INSERT INTO events VALUES(?,?,?)',(k,raw,json.dumps(out)))
    return {'duplicate':False,'reviews':len(out)}
@app.websocket('/smart-eye/ws')
async def ws(w:WebSocket):
    allowed='http://'+w.headers['host'] if demo else origin
    if not view(w) or w.headers.get('origin')!=allowed:
        await w.close(code=1008);return
    await w.accept()
    sent={};last=0
    try:
        while True:
            now=time.monotonic()
            if now-last>=1:
                await w.send_json(state());last=now
            for i,(t,b) in list(latest.items()):
                if sent.get(i)!=t and now-t<3:
                    await a.wait_for(w.send_bytes(b),2);sent[i]=t
            await a.sleep(.08)
    except (WebSocketDisconnect,TimeoutError,OSError):pass

# Private endpoints consumed server-side by the ERP, never by browser keys.
from datetime import date, timedelta
from zoneinfo import ZoneInfo
import base64
cairo=ZoneInfo('Africa/Cairo')

@app.get('/smart-eye/api/grid')
async def grid():
    s=state()
    return {'demo':demo,'alerts':[{k:a[k] for k in ('camera','title','at')} for a in s['alerts'] if a['source']=='edge'],'cameras':[dict(c,jpg=base64.b64encode(latest[c['id']][1][1:]).decode() if c['online'] else None)
                       for c in s['cameras']]}

@app.get('/smart-eye/api/history')
async def history(start:date,end:date,camera:int=0,kind:str=''):
    if not 0 <= (end-start).days <= 30 or not 0<=camera<=len(cams) or (kind and kind not in camera_types):
        raise HTTPException(422,'Invalid filters')
    stamp=lambda d:datetime.combine(d,datetime.min.time(),cairo).astimezone(timezone.utc).isoformat()
    sql="""SELECT raw FROM events WHERE k LIKE 'edge:%' AND json_extract(raw,'$.at')>=?
        AND json_extract(raw,'$.at')<?"""
    args=[stamp(start),stamp(end+timedelta(days=1))]
    for field,val in [('camera',camera),('action',kind)]:
        if val:
            sql+=f" AND json_extract(raw,'$.{field}')=?"
            args.append(val)
    rows=[]
    for raw, in db.execute(sql+" ORDER BY json_extract(raw,'$.at') DESC,rowid DESC LIMIT 5001",args):
        v=json.loads(raw)
        rows.append(dict(at=datetime.fromisoformat(v['at']).astimezone(cairo).isoformat(),
                         camera=v['camera'],kind=v['action'],id=v['id'],**{k:v[k] for k in ('verified_employee','issue_id','warehouse_id','material_id') if k in v and not demo}))
    # Evidence existence only; neither images nor hashes in general history.
    keys={r[0] for r in db.execute("SELECT event_key FROM evidence")}
    for row in rows:
        row['has_evidence']=not demo and 'edge:'+row['id'] in keys
    return dict(demo=demo,rows=rows[:5000],truncated=len(rows)>5000)

@app.post('/smart-eye/api/preview/{camera}')
async def preview(camera:int,r:Request):
    if os.getenv('SE_EXTERNAL_FRAMES')!='1' or not 1<=camera<=len(cams):
        raise HTTPException(404)
    body=bytearray()
    async for chunk in r.stream():
        if len(body)+len(chunk)>150000:raise HTTPException(413)
        body.extend(chunk)
    if not body.startswith(b'\xff\xd8') or not body.endswith(b'\xff\xd9'):raise HTTPException(422)
    latest[camera]=(time.monotonic(),bytes([camera])+bytes(body))
    return {'accepted':True}

# Proof comes from the actual event frame supplied by the trusted vision engine.
# Never silently capture a later preview and represent it as an incident frame.
@app.post('/smart-eye/api/evidence')
async def put_evidence(r:Request, event_id:str):
    if demo or os.getenv('SE_EVIDENCE_ENABLED')!='1':
        raise HTTPException(404)
    if not 1<=len(event_id)<=160:
        raise HTTPException(422)
    k='edge:'+event_id
    match=db.execute("SELECT raw, flags FROM events WHERE k=?", (k,)).fetchone()
    if not match or not json.loads(match[1]):
        raise HTTPException(404)
    if json.loads(match[0])['action']=='camera_offline':
        raise HTTPException(422)
    if r.headers.get('content-type','').split(';')[0].lower()!='image/jpeg':
        raise HTTPException(415)
    data=bytearray()
    async for chunk in r.stream():
        if len(data)+len(chunk)>evidence.MAX_BYTES:
            raise HTTPException(413)
        data.extend(chunk)
    try:
        return evidence.save(db,k,bytes(data),datetime.now(timezone.utc).isoformat())
    except ValueError:
        raise HTTPException(422,'Invalid evidence image')
    except FileExistsError:
        raise HTTPException(409,'Existing proof cannot be replaced')
    except OverflowError:
        raise HTTPException(507,'Archive quota reached')

@app.get('/smart-eye/api/evidence')
async def get_evidence(event_id:str):
    if demo or os.getenv('SE_EVIDENCE_ENABLED')!='1' or not 1<=len(event_id)<=160:
        raise HTTPException(404)
    try:
        item=evidence.read(db,'edge:'+event_id)
    except ValueError:
        raise HTTPException(500,'Evidence integrity verification failed')
    if not item:
        raise HTTPException(404)
    row=db.execute("SELECT raw FROM events WHERE k=?",('edge:'+event_id,)).fetchone()
    if not row:
        raise HTTPException(404)
    ev=json.loads(row[0])
    return dict(item, event_id=event_id, camera=ev['camera'], at=ev['at'], demo=False)

@app.get('/smart-eye/api/audit')
async def audit(start:date,end:date):
    if demo or not 0<=(end-start).days<=30:
        raise HTTPException(422)
    stamp=lambda d:datetime.combine(d,datetime.min.time(),cairo).astimezone(timezone.utc).isoformat()
    rows=[]
    for raw, flags in db.execute("""SELECT raw,flags FROM events WHERE k LIKE 'erp:%'
        AND json_extract(raw,'$.at')>=? AND json_extract(raw,'$.at')<?
        AND flags!='[]' ORDER BY json_extract(raw,'$.at') DESC LIMIT 501""",
        (stamp(start),stamp(end+timedelta(days=1)))):
        v=json.loads(raw)
        rows.append(dict(at=v['at'], action=v['action'], findings=[
            dict(priority=f['priority'], title=f['title']) for f in json.loads(flags)]))
    return dict(demo=False,rows=rows[:500],truncated=len(rows)>500)

# Feature gated; identity must come from a separately validated engine.
class Sighting(BaseModel):
    model_config=ConfigDict(extra='forbid')
    employee_id:int=Field(strict=True,ge=1,le=999999999)
    camera:int=Field(strict=True,ge=1,le=len(cams))
    seen_at:AwareDatetime
    identity_status:Literal['verified']

@app.post('/smart-eye/api/observations')
async def observe(s:Sighting):
    if demo or os.getenv('SE_LOCATION_ENABLED')!='1':raise HTTPException(404)
    try:observations.record(db,s.employee_id,s.camera,s.seen_at,datetime.now(timezone.utc))
    except ValueError:raise HTTPException(422)
    return {'accepted':True}

@app.get('/smart-eye/api/last-seen')
async def last_seen(employee_id:int):
    if demo or os.getenv('SE_LOCATION_ENABLED')!='1' or not 1<=employee_id<=999999999:
        raise HTTPException(404)
    item=observations.last(db,employee_id,datetime.now(timezone.utc))
    if item.get('camera'):
        item['camera_name']=cams[item['camera']-1]['name'] if item['camera']<=len(cams) else 'Unavailable'
    return dict(item,demo=False)
