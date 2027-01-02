"""Optional real weight smoke, not biometric accuracy. Run with authorized local pilot path."""
import argparse,hashlib,tempfile,time,sys
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser();p.add_argument('bench',type=Path);args=p.parse_args()
bench=args.bench.resolve();sys.path.insert(0,str(bench/'edge'))
from factory_face import FaceEngine,FaceStore,unit_vector
from factory_identity import IdentityStore
weights={'face_detection_yunet_2023mar.onnx':'8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4',
         'face_recognition_sface_2021dec.onnx':'0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79'}
for name,sha in weights.items():
 assert hashlib.sha256((bench/'models'/name).read_bytes()).hexdigest()==sha
fe=FaceEngine({'detector_model':str(bench/'models'/list(weights)[0]),'recognizer_model':str(bench/'models'/list(weights)[1]),'min_face_pixels':100})
assert fe.encode(np.zeros((480,640,3),np.uint8)) is None
gradient=np.broadcast_to(np.arange(112,dtype=np.uint8)[None,:,None],(112,112,3)).copy()
v=unit_vector(fe.recognizer.feature(gradient))
assert v.shape==(128,) and np.isfinite(v).all()
with tempfile.TemporaryDirectory() as d:
 s=IdentityStore(Path(d)/'identity.sqlite');f=FaceStore(s)
 for name in ('test1','test2'):s.register(name,'Synthetic employee','synthetic policy')
 a=np.zeros(128);a[0]=1;b=np.zeros(128);b[1]=1
 f.enroll('test1',[a],'fixture','operator');f.enroll('test2',[b],'fixture','operator')
 assert f.match(a)['candidate_employee_id']=='test1'
 assert f.match(a+b) is None and f.match(-a) is None
 ts=time.time();s.observe('track','cam_01','session',1,ts,[],[0,0,10,10])
 cand=f.match(a)
 assert not f.observe('track',cand,ts) and not f.observe('track',cand,ts+1)
 assert f.observe('track',cand,ts+2)[0]['needs_review']
 assert s.db.execute('SELECT employee_id FROM tracks WHERE track_key=?',('track',)).fetchone()==(None,)
 f.revoke('test1','operator');assert f.match(a) is None
 s.close()
print('PASS pinned local YuNet/SFace load, synthetic gradient inference, consent fixture, unknown/margin, candidate streak, no auto-verification, revoke')
