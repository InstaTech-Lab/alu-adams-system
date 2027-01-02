"""Optional local worker bridging review-only YuNet/SFace candidates into HR.
No image, face template, score, name or local identifier leaves the engine.
The ERP verifier still makes the decision; no actual gate direction is inferred.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

def unique_json(items):
    result={}
    for k,v in items:
        if k in result:raise ValueError('Duplicate mapping key')
        result[k]=v
    return result

def mapping(document):
    """Explicit operator-maintained ERP mapping + physically one-way gates."""
    employees=document.get('employees',{})
    gates=document.get('gates',{})
    if not isinstance(employees,dict) or not isinstance(gates,dict) or not employees or not gates:
        raise ValueError('Explicit employee and gate maps required')
    if any(not isinstance(k,str) or not k or type(v) is not int or not 1<=v<=999999999 for k,v in employees.items()):
        raise ValueError('Invalid employee mapping')
    if len(set(employees.values()))!=len(employees):
        raise ValueError('Employee mapping must be unique')
    for name, gate in gates.items():
        if not isinstance(name,str) or not re.fullmatch(r'cam_(0[1-9]|1[0-9]|2[0-5])',name) or not isinstance(gate,dict):
            raise ValueError('Invalid gate mapping')
        if set(gate)!={'camera','direction'} or type(gate['camera']) is not int or not 1<=gate['camera']<=25 or gate['direction'] not in ('in','out'):
            raise ValueError('Only explicit one-way gate mappings accepted')
    if len({g['camera'] for g in gates.values()})!=len(gates):
        raise ValueError('Duplicate camera mapping')
    return employees,gates

def collect(local, outbox, maps, now):
    employees,gates=maps
    # Read review metadata only, and require live track, enrollment/policy and >=3 observations.
    # A candidate must never be represented as verified by this worker.
    rows=local.execute("""SELECT f.track_key,f.employee_id,f.hits,f.updated,t.camera_id
          FROM face_reviews f JOIN tracks t ON t.track_key=f.track_key
          JOIN face_templates e ON e.employee_id=f.employee_id
          JOIN employees p ON p.employee_id=f.employee_id
          WHERE f.hits>=3 AND f.similarity>=0.55 AND f.updated>=? AND f.updated<=?
          AND t.last_seen>=? AND t.last_seen<=?
          AND e.model_version='opencv-sface-2021dec-v1'
          AND trim(e.consent_record)<>'' AND trim(p.consent_record)<>''
          ORDER BY f.updated LIMIT 500""",(now-15,now,now-15,now+2))
    added=0
    with outbox:
        for track,employee,hits,at,cam in rows:
            if employee not in employees or cam not in gates:
                continue
            gate=gates[cam]
            # Exactly one candidate per camera-session track. Preserve the first payload
            # even if the candidate changes later. The reviewer decides identity.
            event_id='face-'+hashlib.sha256(('gate-v1:'+track).encode()).hexdigest()
            payload=dict(event_id=event_id,employee_id=employees[employee],camera=gate['camera'],
                         direction=gate['direction'],observed_at=datetime.fromtimestamp(at,timezone.utc).isoformat(),
                         identity_status='candidate')
            added+=outbox.execute('INSERT OR IGNORE INTO queue VALUES(?,?,?,?)',
                (event_id,json.dumps(payload,sort_keys=True),'pending',at)).rowcount
    return added

def initialize(db):
    db.execute('CREATE TABLE IF NOT EXISTS queue(event_id TEXT PRIMARY KEY,payload TEXT NOT NULL,state TEXT NOT NULL,at REAL NOT NULL)')
    db.commit()

def deliver(db,sender,now):
    ok=0
    with db:
        db.execute("UPDATE queue SET state='expired' WHERE state='pending' AND at<?",(now-86400,))
    for event,payload in db.execute("SELECT event_id,payload FROM queue WHERE state='pending' ORDER BY at LIMIT 50").fetchall():
        try:
            sender(json.loads(payload))
        except HTTPError as e:
            if e.code in (400,409,422):
                with db: db.execute("UPDATE queue SET state='review' WHERE event_id=?",(event,))
            else:break
        except (OSError,ValueError):break
        else:
            with db:db.execute("UPDATE queue SET state='sent' WHERE event_id=?",(event,))
            ok+=1
    # Short-lived dedup metadata persists for 48h; track candidate freshness is only 15s.
    with db:db.execute("DELETE FROM queue WHERE state IN ('sent','expired') AND at<?",(now-172800,))
    return ok

def local_sender(token):
    if len(token)<32:raise ValueError('Separate enrollment/attendance sender key is required')
    def send(payload):
        req=Request('http://127.0.0.1:8091/smart-eye/api/attendance/candidates',
          json.dumps(payload).encode(),{'Content-Type':'application/json','Authorization':'Bearer '+token})
        # Loopback only; do not forward the credential through redirects.
        import urllib.request
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs):return None
        with urllib.request.build_opener(NoRedirect).open(req,timeout=5) as response:
            result=json.loads(response.read(65536))
            if result.get('review_required') is not True or type(result.get('duplicate')) is not bool:
                raise ValueError('Unexpected attendance acknowledgement')
    return send

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--identity-db',type=Path,required=True);p.add_argument('--map',type=Path,required=True)
    p.add_argument('--outbox',type=Path,required=True);p.add_argument('--send',action='store_true')
    args=p.parse_args()
    if not args.send or os.getenv('SE_ATTENDANCE_ENABLED')!='1':
        print('Disabled/dry run. No candidate transmitted or database modified.');return
    if not os.getenv('SE_FACE_ACCEPTANCE_REFERENCE','').strip():
        raise SystemExit('Documented face/site acceptance required before transmitting candidates')
    if not args.identity_db.is_file():raise SystemExit('Local identity store missing')
    os.umask(0o077)
    maps=mapping(json.loads(args.map.read_text(),object_pairs_hook=unique_json))
    local=sqlite3.connect(args.identity_db.resolve().as_uri()+'?mode=ro',uri=True,timeout=5)
    outbox=sqlite3.connect(args.outbox,timeout=5);initialize(outbox)
    now=time.time()
    print('Queued:',collect(local,outbox,maps,now),'confirmed posts:',deliver(outbox,local_sender(os.environ['SE_ATTENDANCE_KEY']),now))
if __name__=='__main__':main()
