import sqlite3, json
from datetime import datetime,timezone
from telegram_notify import setup, notices, send_once
db=sqlite3.connect(':memory:')
db.execute('CREATE TABLE events(k TEXT PRIMARY KEY, raw TEXT, flags TEXT)')
for key, at, priority in [('edge:private-name','2027-01-02T01:00:00+00:00','high'),('erp:private-id','2027-01-02T01:00:01+00:00','high'),('erp:low','2027-01-02T01:00:02+00:00','low'),('edge:old','2027-01-01T01:00:00+00:00','high')]:
    db.execute('INSERT INTO events VALUES(?,?,?)',(key,json.dumps({'at':at,'employee_id':'PRIVATE'}),json.dumps([{'priority':priority,'title':'PRIVATE'}])))
setup(db)
start=datetime(2027,1,2,tzinfo=timezone.utc);end=datetime(2027,1,2,2,tzinfo=timezone.utc)
items=notices(db,start,end);assert len(items)==2
sent=[]
assert send_once(db,*items[0],sent.append)
assert not send_once(db,*items[0],sent.append)
assert len(sent)==1 and 'private' not in sent[0].lower()
def timeout(_):raise TimeoutError
assert not send_once(db,*items[1],timeout)
assert not send_once(db,*items[1],sent.append)
assert db.execute("SELECT state FROM telegram_delivery WHERE notice_id=?",(items[1][0],)).fetchone()==('uncertain',)
day=notices(db,start,datetime(2027,1,3,2,tzinfo=timezone.utc),True)
assert len(day)==1 and 'أحداث ERP للمراجعة: 2' in day[0][1] and 'أحداث كاميرات للمراجعة: 1' in day[0][1]
print('PASS cutoff, high alerts, redaction, dedup, ambiguous delivery and daily summary; mock transport only')
