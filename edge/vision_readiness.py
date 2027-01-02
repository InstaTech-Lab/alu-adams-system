#!/usr/bin/env python3
"""Read-only Smart Eye detector inventory/validation gate.

This tool never loads pickle weights or camera frames. Class coverage is a
necessary condition, not proof of accuracy or legal approval. A production
preflight must fail unless exact artifacts, evaluation and calibration have
been reviewed by responsible humans. The private evidence JSON is NOT for Git.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import re
from pathlib import Path

EVENT_CLASSES = {
    "helmet_missing": {"person", "no_helmet"},
    "vest_missing": {"person", "no_vest"},
    "smoking_suspected": {"person", "cigarette"},
    "restricted_zone_intrusion": {"person"},
}

def _varint(buf, pos):
    value = 0
    for shift in range(0, 70, 7):
        if pos >= len(buf):
            raise ValueError("Truncated protobuf varint")
        b = buf[pos]; pos += 1
        value |= (b & 127) << shift
        if not b & 128:
            return value, pos
    raise ValueError("Invalid protobuf varint")

def _fields(buf):
    """Only parse ModelProto's metadata field, not tensor data (no execution)."""
    pos = 0
    while pos < len(buf):
        key, pos = _varint(buf, pos)
        field, wire = key >> 3, key & 7
        if not field:
            raise ValueError("Invalid protobuf field")
        if wire == 0:
            _, pos = _varint(buf, pos); continue
        if wire == 1:
            pos += 8
        elif wire == 5:
            pos += 4
        elif wire == 2:
            size, pos = _varint(buf, pos)
            end = pos + size
            if end > len(buf):
                raise ValueError("Truncated protobuf field")
            yield field, buf[pos:end]
            pos = end
        else:
            raise ValueError("Unsupported protobuf field")
        if pos > len(buf):
            raise ValueError("Truncated protobuf scalar")

def canonical_class(label, aliases):
    def norm(x):
        return re.sub(r"[^a-z0-9]+", "_", str(x).lower()).strip("_")
    key = norm(label)
    for canonical, values in aliases.items():
        values = values if isinstance(values, (list, tuple)) else [values]
        if key == norm(canonical) or any(key == norm(v) for v in values):
            return canonical
    return key

def inspect_onnx(path: Path, aliases=None):
    """ONNX ModelProto metadata_props is field 14 (key/value string messages)."""
    path = Path(path)
    if path.suffix.lower() != ".onnx" or not path.is_file():
        raise ValueError("Provide an existing ONNX artifact; no .pt deserialization")
    if path.stat().st_size > 512 * 1024 * 1024:
        raise ValueError("Unexpectedly large ONNX artifact")
    raw = path.read_bytes()
    meta = {}
    for number, payload in _fields(memoryview(raw)):
        if number != 14:
            continue
        pair = {k: bytes(v).decode("utf-8") for k, v in _fields(payload) if k in (1,2)}
        if 1 in pair and 2 in pair:
            if pair[1] in meta:
                raise ValueError("Duplicate ONNX metadata key")
            meta[pair[1]] = pair[2]
    if len(meta.get("names", "")) > 100_000:
        raise ValueError("Unexpected class metadata length")
    try:
        labels = ast.literal_eval(meta["names"])
    except (KeyError, SyntaxError, ValueError) as exc:
        raise ValueError("ONNX class metadata 'names' missing or invalid") from exc
    labels = labels.values() if isinstance(labels, dict) else labels
    if not isinstance(labels, (list, tuple, type({}.values()))) or not all(isinstance(v, str) for v in labels):
        raise ValueError("Invalid ONNX classes")
    return {
        "artifact": path.name,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "class_count": len(labels),
        "classes": sorted({canonical_class(v, aliases or {}) for v in labels}),
        "declared_license": meta.get("license", "unknown"),
        "description": meta.get("description", ""),
    }

def _polygon(zone):
    points=zone.get("points")
    if not isinstance(points,list) or len(points)<3:
        return False
    try:
        p=[tuple(map(float,a)) for a in points]
        if any(len(a)!=2 or not all(math.isfinite(v) and 0<=v<=1 for v in a) for a in p):
            return False
        if len(set(p))!=len(p):
            return False
        area=abs(sum(x1*y2-y1*x2 for (x1,y1),(x2,y2) in zip(p,p[1:]+p[:1])))/2
        return area>1e-6
    except (ValueError,TypeError):
        return False

def assess(config, models, review=None, runtime_root=None):
    """Return evidence eligibility; actual approval remains a human responsibility."""
    review=review or {}
    classes=set().union(*(set(m["classes"]) for m in models)) if models else set()
    hashes={m["sha256"] for m in models}
    reviewed=review.get("model_sha256s",[])
    # Require exact tested artifacts. A manifest cannot declare a license in place
    # of rights verification; require actual review reference as well as reviewer.
    rights_ok=bool(hashes and set(reviewed)==hashes and review.get("license_reference") and review.get("reviewer"))
    source_cameras=[c for c in config.get("cameras",[]) if c.get("source")]
    calibrated=review.get("calibrated_restricted_zones",{})
    # Config acquires actual camera URLs locally; never emit them in the report.
    configured=[(c.get("id"), z) for c in source_cameras
                for z in c.get("zones",[]) if z.get("type")=="restricted"]
    statuses={}
    settings=config.get("rules") or {}
    for event, required in EVENT_CLASSES.items():
        missing=sorted(required-classes)
        blockers=[]
        if missing: blockers.append("missing_model_classes")
        if not source_cameras: blockers.append("camera_sources_not_configured")
        if not rights_ok: blockers.append("deployment_rights_or_exact_artifact_review_missing")
        data=(review.get("evaluations") or {}).get(event,{})
        # Deliberately do not manufacture evidence from unlabeled FPS samples.
        tp,fp,fn = (data.get(x) for x in ("tp","fp","fn"))
        measured=all(type(v) is int and v>=0 for v in (tp,fp,fn))
        valid=measured and (tp+fp)>0 and (tp+fn)>0 and bool(
            data.get("held_out_set_reference") and data.get("acceptance_reference") and data.get("reviewer"))
        targets=[data.get("min_precision"),data.get("min_recall")]
        target_ok=all(type(t) in (int,float) and math.isfinite(t) and 0<t<=1 for t in targets)
        if not valid:
            blockers.append("held_out_labeled_evaluation_missing")
        elif (data.get("accepted") is not True or not target_ok or
              tp/(tp+fp)<targets[0] or tp/(tp+fn)<targets[1]):
            blockers.append("evaluation_not_accepted")
        if event=="restricted_zone_intrusion":
            valid_zones=[]
            for cam, zone in configured:
                fingerprint=hashlib.sha256(json.dumps(zone,sort_keys=True,separators=(",",":")).encode()).hexdigest()
                if _polygon(zone) and isinstance(calibrated.get(cam),dict) and calibrated[cam].get(zone.get("name"))==fingerprint:
                    valid_zones.append((cam,zone))
            if not valid_zones or len(valid_zones)!=len(configured):
                blockers.append("camera_zone_calibration_missing")
        if event in ("helmet_missing","vest_missing"):
            required_check=next(x for x in required if x!="person")
            enabled=any(required_check in ((c.get("rules") or {}).get("ppe_checks",settings.get("ppe_checks",[]))) for c in source_cameras)
            if not enabled: blockers.append("rule_disabled")
        if event=="smoking_suspected":
            enabled=any((c.get("rules") or {}).get("smoking_classes",settings.get("smoking_classes",[])) for c in source_cameras)
            if not enabled: blockers.append("rule_disabled")
        statuses[event]={
            "class_coverage":not missing,"missing_classes":missing,
            "evidence_status":"eligible_for_human_signoff" if not blockers else "blocked",
            "blockers":blockers,
        }
    # Exact artifact review only; runtime references must be export-compatible.
    # An ONNX sibling does not prove the configured .pt or .engine weights match.
    refs=config.get("general",{}).get("inference",{})
    model_refs=[Path(refs[k]) for k in ("model","behavior_model","ppe_model","pose_model") if refs.get(k)]
    runtime_hashes=set()
    if runtime_root is not None and refs.get("provider","ultralytics")=="ultralytics":
        for path in model_refs:
            path=Path(runtime_root)/path
            if path.suffix.lower()==".onnx" and path.is_file() and path.stat().st_size <= 512*1024*1024:
                runtime_hashes.add(hashlib.sha256(path.read_bytes()).hexdigest())
    runtime_match=bool(model_refs) and bool(hashes) and runtime_hashes==hashes and len(runtime_hashes)==len(set(model_refs))
    if not runtime_match:
        for status in statuses.values():
            status["blockers"].append("runtime_artifact_not_exact_onnx_inventory")
            status["evidence_status"]="blocked"
    return {
        "models":models,
        "camera_count":len(config.get("cameras",[])),
        "configured_camera_sources":len(source_cameras),
        "configured_restricted_zones":len(configured),
        "statuses":statuses,
        "deployment_ready_for_human_signoff":all(s["evidence_status"]=="eligible_for_human_signoff" for s in statuses.values()),
    }

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--config",required=True,type=Path)
    ap.add_argument("--onnx",action="append",type=Path,required=True)
    ap.add_argument("--private-review",type=Path)
    ap.add_argument("--runtime-root",type=Path,help="Working directory of actual vision engine")
    ap.add_argument("--require-ready",action="store_true")
    args=ap.parse_args()
    import yaml
    c=yaml.safe_load(args.config.read_text())
    a=c.get("general",{}).get("inference",{}).get("class_aliases",{})
    models=[inspect_onnx(p,a) for p in args.onnx]
    review=json.loads(args.private_review.read_text()) if args.private_review else {}
    result=assess(c,models,review,args.runtime_root)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if args.require_ready and not result["deployment_ready_for_human_signoff"]:
        raise SystemExit(2)
if __name__=="__main__":
    main()
