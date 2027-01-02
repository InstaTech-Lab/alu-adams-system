"""Optional pilot integration tests; synthetic detections only, no real video."""
import argparse, copy, sys, tempfile
from pathlib import Path
from datetime import datetime, timezone
import numpy as np

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--pilot-edge",required=True,type=Path,help="Pilot bench/edge directory")
    args=a.parse_args()
    sys.path.insert(0,str(args.pilot_edge.resolve()))
    from ppe_monitor_v2 import CameraMonitor, DEFAULT_RULES, Det
    import ppe_monitor_v2 as detector
    from edge_bridge import payload

    class Sink:
        def __init__(self):self.events=[]
        def submit(self,e,images):
            self.events.append(e)
            assert images and e["needs_review"] is True
    rules=copy.deepcopy(DEFAULT_RULES)
    rules.update(ppe_checks=["no_helmet","no_vest"],ppe_absence_detection=True,smoking_classes=["cigarette"],phone_classes=[],carry_classes=[],observation_gap_seconds=1)
    full=[[0,0],[1,0],[1,1],[0,1]]
    cam={"id":"cam_01","zones":[{"type":"ppe_required","name":"PPE","points":full}]}
    frame=np.zeros((480,640,3),np.uint8)
    local=datetime.now(timezone.utc)
    person=Det("person",.99,(100,50,300,450),1)
    bad=[Det("no_helmet",.99,(150,55,240,120)),Det("no_vest",.99,(145,170,250,280))]
    good=[Det("helmet",.99,(150,55,240,120)),Det("vest",.99,(145,170,250,280))]
    smoke=[Det("cigarette",.99,(190,120,205,128))]
    def run(parts, cfg=cam, times=None):
        sink=Sink(); monitor=CameraMonitor(cfg,copy.deepcopy(rules),sink,1)
        for t in times or [i*.125 for i in range(50)]:
            monitor.process(frame,[person,*parts],100+t,local)
        return sink.events
    assert run([])==[], "No missing-PPE inference from absence alone"
    assert run(good)==[]
    ev=run(bad)
    assert [x["event_type"] for x in ev]==["no_helmet","no_vest"]
    assert {payload(x)["action"] for x in ev}=={"helmet_missing","vest_missing"}
    assert all(x["evidence"]["detection_mode"]=="explicit" for x in ev)
    ev=run(smoke)
    assert [x["event_type"] for x in ev]==["smoking_suspected"]
    assert payload(ev[0])["action"]=="smoking_suspected"
    cfg={"id":"cam_01","zones":[{"type":"smoking_area","name":"allowed","points":full}]}
    assert run(smoke,cfg)==[]
    cfg={"id":"cam_01","zones":[{"type":"restricted","name":"closed","points":full,"dwell_seconds":2}]}
    assert run([],cfg,times=[0,.5,1,1.5])==[]
    ev=run([],cfg)
    assert [x["event_type"] for x in ev]==["restricted_zone_intrusion"]
    assert payload(ev[0])["action"]=="restricted_zone_intrusion"
    assert run([],cfg,times=[0,.5,4,4.5])==[]
    # The explicit class gate is exercised when the optional pilot patch is applied.
    if hasattr(detector,"configure_available_classes"):
        m=CameraMonitor(cam,copy.deepcopy(rules),Sink(),1)
        detector.configure_available_classes(m,{"person","helmet","vest","cell_phone"})
        assert m.rules["ppe_checks"]==[] and m.smoking_classes==set()
        m=CameraMonitor(cam,copy.deepcopy(rules),Sink(),1)
        detector.configure_available_classes(m,{"person","no_helmet","no_vest","cigarette","cell_phone"})
        assert m.rules["ppe_checks"]==["no_helmet","no_vest"] and m.smoking_classes=={"cigarette"}
        try:detector.configure_available_classes(m,{"helmet"})
        except SystemExit:pass
        else:raise AssertionError("Missing person class did not block startup")
        print("PASS patched local model class gate, affirmative missing-PPE evidence, smoking, required person class")
    print("PASS synthetic no-PPE absence, compliant PPE, explicit missing helmet/vest, smoking, allowed smoking area, zone dwell, gap reset, cooldown, bridge mapping")
if __name__=="__main__":main()
