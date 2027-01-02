"""Run periodically beside the vision engine. Archives its final event JPEG.
No inference or notification work on the critical video path.
"""
import argparse
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError
from edge_bridge import payload,publish_evidence

def archive_one(directory, sender=publish_evidence):
    """Only after the main sender has moved the event to its sent directory."""
    event_file=directory/'event.json'
    if not event_file.is_file() or (directory/'proof.receipt').exists():return 'skip'
    try:
        ev=json.loads(event_file.read_text(encoding='utf-8'))
        if ev.get('event_id')!=directory.name:return 'invalid'
        mapped=payload(ev)
        if mapped is None or mapped['action'] in ('station_returned','camera_offline'):return 'skip'
        shots=[]
        for p in directory.glob('snap_*.jpg'):
            match=re.fullmatch(r'snap_([1-9][0-9]*)\.jpg',p.name)
            if match:shots.append((int(match[1]),p))
        if not shots:return 'no-image'
        p=max(shots,key=lambda x:x[0])[1]
        # Final persisted snapshot is selected by the engine, not a later preview.
        if p.is_symlink() or p.stat().st_size>350000:return 'invalid'
        import hashlib
        data=p.read_bytes()
        receipt=sender(ev,data)
        if receipt.get('sha256')!=hashlib.sha256(data).hexdigest():return 'invalid-ack'
        tmp=directory/'proof.receipt.tmp'
        tmp.write_text(json.dumps(receipt),encoding='utf-8');tmp.replace(directory/'proof.receipt')
        return 'archived'
    except HTTPError as exc:
        # Never replace an existing record; keep original local for manual review.
        return 'conflict' if exc.code==409 else 'retry'
    except (ValueError,KeyError,TypeError,OSError):return 'retry'

def main():
    p=argparse.ArgumentParser();p.add_argument('sent_dir',type=Path);p.add_argument('--send',action='store_true');args=p.parse_args()
    if not args.sent_dir.is_dir():raise SystemExit('Private engine sent directory required')
    if not args.send or os.getenv('SE_EVIDENCE_ENABLED')!='1':
        print('Dry run; no evidence transmitted');return
    from collections import Counter
    result=Counter()
    processed=0
    for d in sorted(args.sent_dir.iterdir(),key=lambda p:p.stat().st_mtime,reverse=True):
        if d.is_symlink() or not d.is_dir():continue
        status=archive_one(d);result[status]+=1
        if status not in ('skip','no-image'):processed+=1
        if processed>=50:break
    print(dict(result))
if __name__=='__main__':main()
