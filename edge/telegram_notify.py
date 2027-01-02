"""Opt-in, one-shot Telegram notifier for authorized admin chat. Run independently.
Only generic counts / event ID, no private employee data or photos. No live send in tests.
"""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
import argparse, hashlib, json, os, re, sqlite3, urllib.request

def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS telegram_delivery(
        notice_id TEXT PRIMARY KEY, state TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    db.commit()

def notices(db, start, now, daily=False):
    """Read only; ISO UTC timestamps and explicit cutoff prevent historical flood."""
    if start.tzinfo is None or now.tzinfo is None or start > now:
        raise ValueError('Explicit aware start required')
    start=start.astimezone(timezone.utc); now=now.astimezone(timezone.utc)
    if daily:
        cairo=ZoneInfo('Africa/Cairo')
        day=now.astimezone(cairo).date()-timedelta(days=1)
        left=max(start,datetime.combine(day,time.min,cairo).astimezone(timezone.utc))
        right=datetime.combine(day+timedelta(days=1),time.min,cairo).astimezone(timezone.utc)
        if left>=right:return []
        rows=db.execute("""SELECT k,flags FROM events WHERE json_extract(raw,'$.at')>=?
                             AND json_extract(raw,'$.at')<? AND flags!='[]'""",(left.isoformat(),right.isoformat())).fetchall()
        cam=erp=high=0
        for k,flags in rows:
            if k.startswith('edge:'):cam+=1
            elif k.startswith('erp:'):erp+=1
            high+=any(f.get('priority')=='high' for f in json.loads(flags))
        return [('daily:'+day.isoformat(),f'Smart Eye | ملخص {day}\nأحداث كاميرات للمراجعة: {cam}\nأحداث ERP للمراجعة: {erp}\nأحداث ذات أولوية عالية: {high}\nالأرقام للأحداث المستلمة فقط. راجع لوحة الإدارة.')]
    result=[]
    start=max(start,now-timedelta(hours=24))
    has_delivery=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='telegram_delivery'").fetchone()
    pending=" AND NOT EXISTS(SELECT 1 FROM telegram_delivery d WHERE d.notice_id=events.k)" if has_delivery else ""
    for k,raw,flags in db.execute("""SELECT k,raw,flags FROM events WHERE
          json_extract(raw,'$.at')>=? AND json_extract(raw,'$.at')<=?
          AND flags!='[]' AND EXISTS(SELECT 1 FROM json_each(flags) f WHERE json_extract(f.value,'$.priority')='high')"""+pending+" ORDER BY rowid LIMIT 2000",(start.isoformat(),now.isoformat())):
        if not any(f.get('priority')=='high' for f in json.loads(flags)):continue
        v=json.loads(raw)
        source='كاميرات' if k.startswith('edge:') else 'ERP'
        # Hash rather than raw identifier, which may contain identifying information.
        ref=hashlib.sha256(k.encode()).hexdigest()[:16]
        result.append((k,f'Smart Eye | حالة تحتاج مراجعة\nالمصدر: {source}\nالوقت: {v["at"]}\nمرجع التنبيه: {ref}\nراجع لوحة الإدارة. لا يمثل التنبيه إثبات مخالفة.'))
    return result

def send_once(db, notice_id, message, transport):
    # Mark claimed before HTTP; concurrent workers cannot send the same notification.
    # On lost response, do not retry automatically (Telegram has no idempotency key).
    now=datetime.now(timezone.utc).isoformat()
    with db:
        n=db.execute("INSERT OR IGNORE INTO telegram_delivery VALUES(?,?,?)",(notice_id,'sending',now)).rowcount
    if n!=1:return False
    try:
        transport(message)
    except Exception:
        with db:db.execute("UPDATE telegram_delivery SET state='uncertain',updated_at=? WHERE notice_id=?",(datetime.now(timezone.utc).isoformat(),notice_id))
        return False
    with db:db.execute("UPDATE telegram_delivery SET state='sent',updated_at=? WHERE notice_id=?",(datetime.now(timezone.utc).isoformat(),notice_id))
    return True

def telegram_transport(token, chat):
    if not re.fullmatch(r'[0-9]{5,20}:[A-Za-z0-9_-]{20,100}', token) or not re.fullmatch(r'-?[0-9]{5,20}', chat):
        raise ValueError('Configure authorized bot and numeric chat')
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    opener=urllib.request.build_opener(NoRedirect)
    def send(text):
        req=urllib.request.Request('https://api.telegram.org/bot'+token+'/sendMessage',
            json.dumps({'chat_id':chat,'text':text,'disable_web_page_preview':True}).encode(),
            {'Content-Type':'application/json'})
        with opener.open(req,timeout=8) as r:
            if not json.loads(r.read(65536)).get('ok'):raise RuntimeError('Delivery not confirmed')
    return send

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--send',action='store_true');p.add_argument('--daily',action='store_true')
    args=p.parse_args()
    if not os.environ.get('SE_DB') or not os.environ.get('SE_CONFIG') or os.getenv('SE_DEMO')=='1':
        raise SystemExit('Require non-demo configured private database')
    cutoff=datetime.fromisoformat(os.environ['SE_TELEGRAM_START'])
    db=sqlite3.connect(os.environ['SE_DB'],timeout=10)
    items=notices(db,cutoff,datetime.now(timezone.utc),args.daily)
    if not args.send:
        print('Dry run: eligible notices:',len(items));return
    if os.getenv('SE_TELEGRAM_ENABLED')!='1':raise SystemExit('Telegram disabled')
    transport=telegram_transport(os.environ['SE_TELEGRAM_TOKEN'],os.environ['SE_TELEGRAM_CHAT'])
    setup(db)
    sent=0
    for key,text in items[:10]:
        # bounded attempts including ambiguous failures
        sent+=send_once(db,key,text,transport)
    print('Confirmed deliveries:',sent)

if __name__=='__main__':main()
