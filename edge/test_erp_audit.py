"""Regression checks on synthetic ERP events only; no ERP records or writes."""
import os, secrets, tempfile, json
from pathlib import Path
from fastapi.testclient import TestClient
with tempfile.TemporaryDirectory() as d:
    cfg=Path(d)/'cams.json'
    cfg.write_text(json.dumps([{"name":"QA Gate","src":"rtsp://example.invalid/path"}]))
    os.environ.update(SE_CONFIG=str(cfg),SE_EXTERNAL_FRAMES='1',SE_ORIGIN='https://erp.example',SE_KEY=secrets.token_hex(32),SE_VIEW=secrets.token_hex(32),SE_DB=':memory:')
    import app
    c=TestClient(app.app)
    write={'Authorization':'Bearer '+app.key}
    url='/smart-eye/api/events/erp'
    def send(id,action,minute,**fields):
        res=c.post(url,headers=write,json=dict(id=id,action=action,at=f'2027-01-02T07:{minute:02d}:00Z',**fields))
        assert res.is_success,res.text
        return res.json()['reviews']
    assert send('i1','invoice_created',1,customer_id='A',reference='INV-1',amount=50)==0
    assert send('i2','invoice_created',2,customer_id='B',reference='INV-2',amount=50)==0
    assert send('i3','invoice_created',3,customer_id='A',reference='INV-1',amount=50)==1
    assert send('i4','invoice_created',4,customer_id='A',reference='INV-1',amount=50)==1 # one review, multiple matches
    assert send('i5','invoice_created',5,customer_id=' ',reference='INV-5',amount=50)==1
    # Future approval is stored before the older stock event.
    assert send('permit','permit_created',6,employee_id='P',reference='PO-1')==0
    assert send('approval','approval_granted',9,reference='PO-1')==0
    assert send('withdraw','stock_withdrawal',8,employee_id='A',item_id='X',quantity=1,reference='PO-1')>=1
    assert send('withdraw2','stock_withdrawal',10,employee_id='A',item_id='X',quantity=2,reference='PO-1')==0
    # Anonymous / missing item is not a duplicate (missing field review remains).
    assert send('x1','stock_adjustment',11,quantity=5,reason='QA')==1
    assert send('x2','stock_adjustment',12,quantity=5,reason='QA')==1
    assert send('s1','stock_withdrawal',13,employee_id='B',item_id='Y',quantity=33,reference='PO-1')==0
    assert send('s2','stock_withdrawal',14,employee_id='B',item_id='Y',quantity=34,reference='PO-1')==0
    assert send('s3','stock_withdrawal',15,employee_id='B',item_id='Y',quantity=35,reference='PO-1')==1
    assert send('t1','stock_withdrawal',16,employee_id='C',item_id='Z',quantity=1,reference='PO-1')==0
    assert send('t2','stock_withdrawal',17,employee_id='C',item_id='Z',quantity=2,reference='PO-1')==0
    assert send('t3','stock_withdrawal',18,employee_id='C',item_id='Z',quantity=3,reference='PO-1')==0
    print('PASS 17 synthetic API assertions: duplicate evidence, future approval, blank required fields, split threshold.')
    import erp_rules
    assert erp_rules._num('nan') is None and erp_rules._num('inf') is None
    print('PASS non-finite numeric normalization.')
