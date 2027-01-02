"""Optional last verified sighting, not biometric recognition or live coordinates.
One record per employee/camera; 24-hour lookback. No face template, image or trajectory.
"""
from datetime import datetime, timedelta, timezone

TTL = timedelta(hours=24)

def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS sightings(
        employee_id INTEGER NOT NULL, camera INTEGER NOT NULL, seen_at TEXT NOT NULL,
        PRIMARY KEY(employee_id,camera))""")

def record(db, employee, camera, at, now):
    at=at.astimezone(timezone.utc);now=now.astimezone(timezone.utc)
    if at>now+timedelta(seconds=2) or at<now-TTL:
        raise ValueError('Timestamp outside permitted interval')
    with db:
        db.execute("DELETE FROM sightings WHERE seen_at<?",((now-TTL).isoformat(),))
        db.execute("""INSERT INTO sightings VALUES(?,?,?)
          ON CONFLICT(employee_id,camera) DO UPDATE SET seen_at=excluded.seen_at
          WHERE excluded.seen_at>sightings.seen_at""",(employee,camera,at.isoformat()))

def last(db, employee, now):
    now=now.astimezone(timezone.utc)
    rows=db.execute("""SELECT camera,seen_at FROM sightings
       WHERE employee_id=? AND seen_at>=? AND seen_at<=?
       ORDER BY seen_at DESC LIMIT 2""",(employee,(now-TTL).isoformat(),now.isoformat())).fetchall()
    if not rows:return {'status':'not_seen'}
    camera, ts=rows[0]
    age=max(0,(now-datetime.fromisoformat(ts)).total_seconds())
    if len(rows)>1 and (datetime.fromisoformat(ts)-datetime.fromisoformat(rows[1][1])).total_seconds()<2:
        return {'status':'ambiguous','seen_at':ts}
    return {'status':'last_seen','camera':camera,'seen_at':ts,'age_seconds':round(age,1),'stale':age>30}

def prune(db, now):
    with db:
        return db.execute("DELETE FROM sightings WHERE seen_at<?",((now.astimezone(timezone.utc)-TTL).isoformat(),)).rowcount

if __name__=='__main__':
    import os, sqlite3
    if not os.getenv('SE_DB') or not os.getenv('SE_CONFIG') or os.getenv('SE_DEMO')=='1':
        raise SystemExit('Require configured private DB')
    db=sqlite3.connect(os.environ['SE_DB'],timeout=5)
    print('Expired sighting rows removed:',prune(db,datetime.now(timezone.utc)))
