"""Offline policy tests with fictional model metadata and calibration."""
import copy, hashlib, json, tempfile, unittest
from pathlib import Path
from vision_readiness import assess, inspect_onnx

def varint(n):
    out=bytearray()
    while n>=128:
        out.append((n&127)|128); n>>=7
    out.append(n);return bytes(out)
def field(k,v):
    return varint(k*8+2)+varint(len(v))+v
def mock_onnx(path, classes, license="test-only"):
    # Minimal metadata fixture (not executable inference).
    path.write_bytes(field(14,field(1,b'names')+field(2,repr(dict(enumerate(classes))).encode()))+
                     field(14,field(1,b'license')+field(2,license.encode())))
class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.path=self.root/"toy.onnx"
        self.zone={"name":"zone-1","type":"restricted","points":[[0,0],[1,0],[1,1],[0,1]]}
        self.config={"general":{"inference":{"model":"toy.onnx","provider":"ultralytics"}},
                     "rules":{"ppe_checks":["no_helmet","no_vest"],"smoking_classes":["cigarette"]},
                     "cameras":[{"id":"cam_01","source":"rtsp://example.invalid","zones":[self.zone]}]}
    def tearDown(self):self.temp.cleanup()
    def review(self,models):
        sha=hashlib.sha256(json.dumps(self.zone,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        return {"model_sha256s":[m["sha256"] for m in models],"license_reference":"TEST",
                "reviewer":"TEST","calibrated_restricted_zones":{"cam_01":{"zone-1":sha}},
                "evaluations":{k:{"tp":90,"fp":5,"fn":5,"min_precision":.9,"min_recall":.9,"accepted":True,
                    "held_out_set_reference":"TEST","acceptance_reference":"TEST","reviewer":"TEST"}
                    for k in ("helmet_missing","vest_missing","smoking_suspected","restricted_zone_intrusion")}}
    def inspect(self,classes):
        mock_onnx(self.path,classes)
        return [inspect_onnx(self.path)]
    def test_coco_cannot_approve_missing_classes(self):
        models=self.inspect(["person","cell phone"])
        r=assess(self.config,models,self.review(models),self.root)
        self.assertFalse(r["deployment_ready_for_human_signoff"])
        for k,v in [("helmet_missing","no_helmet"),("vest_missing","no_vest"),("smoking_suspected","cigarette")]:
            self.assertIn(v,r["statuses"][k]["missing_classes"])
    def test_names_aliases_and_metadata(self):
        mock_onnx(self.path,["human","no-hardhat","no safety vest"])
        m=inspect_onnx(self.path,{"person":["human"],"no_helmet":["no hardhat"],"no_vest":["no safety vest"]})
        self.assertEqual(set(m["classes"]),{"person","no_helmet","no_vest"})
    def test_review_and_source_are_mandatory(self):
        models=self.inspect(["person","no_helmet","no_vest","cigarette"])
        self.assertFalse(assess(self.config,models,None,self.root)["deployment_ready_for_human_signoff"])
        review=self.review(models)
        self.assertTrue(assess(self.config,models,review,self.root)["deployment_ready_for_human_signoff"])
        self.config["cameras"][0]["source"]=""
        self.assertFalse(assess(self.config,models,review,self.root)["deployment_ready_for_human_signoff"])
    def test_wrong_runtime_artifact_and_calibration_changes(self):
        models=self.inspect(["person","no_helmet","no_vest","cigarette"])
        review=self.review(models)
        self.zone["points"][0]=[.1,.1]
        r=assess(self.config,models,review,self.root)
        self.assertIn("camera_zone_calibration_missing",r["statuses"]["restricted_zone_intrusion"]["blockers"])
        self.path.write_bytes(b"changed weights")
        r=assess(self.config,models,review,self.root)
        self.assertIn("runtime_artifact_not_exact_onnx_inventory",r["statuses"]["helmet_missing"]["blockers"])
        self.config["general"]["inference"]["model"]="toy.pt"
        self.assertFalse(assess(self.config,models,review,self.root)["deployment_ready_for_human_signoff"])
    def test_low_measured_precision_not_accepted(self):
        models=self.inspect(["person","no_helmet","no_vest","cigarette"])
        review=self.review(models)
        review["evaluations"]["helmet_missing"]["fp"]=900
        r=assess(self.config,models,review,self.root)
        self.assertIn("evaluation_not_accepted",r["statuses"]["helmet_missing"]["blockers"])
    def test_failed_metadata_never_infers_classes(self):
        self.path.write_bytes(b'bad')
        with self.assertRaises(ValueError):inspect_onnx(self.path)
if __name__=="__main__":unittest.main()
