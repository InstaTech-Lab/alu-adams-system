"""Manual, short ONVIF PTZ jogs. Never infer camera motion from AI events.

One edge worker. Fixed server-side private IP allow-list, verified TLS and device-side
motion timeout are prerequisites. A failed stop latches that camera until a new Stop
receives an ONVIF acknowledgement; this is not physical confirmation.
"""
import base64
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import http.client
import ipaddress
import json
import os
import re
import secrets
import ssl
import threading
import time
from urllib.parse import urlparse
from xml.etree import ElementTree as ET

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

PREFIX = "/smart-eye/api/ptz"
KEY = re.compile(r"[A-Za-z0-9_-]{32,128}")
ENV_NAME = re.compile(r"SE_PTZ_[A-Z0-9_]{1,64}")
SOAP = "http://www.w3.org/2003/05/soap-envelope"
PTZ = "http://www.onvif.org/ver20/ptz/wsdl"
TT = "http://www.onvif.org/ver10/schema"
WSSE = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
WSU = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd"
TIMER_SECONDS = 0.30
IO_TIMEOUT = 1.5
DIRECTIONS = {
    "left": (-.2, 0, 0), "right": (.2, 0, 0),
    "up": (0, .2, 0), "down": (0, -.2, 0),
    "zoom_in": (0, 0, .2), "zoom_out": (0, 0, -.2),
}
LAN = tuple(ipaddress.ip_network(s) for s in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
FIELDS = {"port", "path", "profile", "user_env", "password_env", "manual_only", "verified_timeout"}
class DeviceError(Exception):
    """Only generic messages; never include an address, SOAP body, token or credential."""

@dataclass(frozen=True)
class Target:
    host: str = field(repr=False)
    port: int
    path: str = field(repr=False)
    profile: str = field(repr=False)
    username: str = field(repr=False)
    password: str = field(repr=False)

def _pairs(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("Duplicate field")
        out[k] = v
    return out

def _enabled(demo):
    return not demo and os.getenv("SE_PTZ_ENABLED") == "1"

def configure(demo, cams):
    """Fail closed on every invalid enablement. Do not connect to discover devices."""
    if not _enabled(demo):
        return "", {}, None
    control = os.getenv("SE_PTZ_KEY", "")
    peers = [os.getenv(k, "") for k in ("SE_KEY", "SE_VIEW", "SE_ATTENDANCE_KEY", "SE_ATTENDANCE_VIEW")]
    if not KEY.fullmatch(control) or control in peers:
        raise RuntimeError("PTZ requires an independent control key")
    try:
        config = json.loads(os.getenv("SE_PTZ_CAMERAS", ""), object_pairs_hook=_pairs)
        if not isinstance(config, dict) or not config or len(config) > len(cams):
            raise ValueError
        targets = {}
        # Gate cameras with calibrated attendance geometry are never manually moved.
        attendance_ids = set()
        if os.getenv("SE_ATTENDANCE_ENABLED")=="1":
            attendance_gates = json.loads(os.getenv("SE_ATTENDANCE_GATES","{}"), object_pairs_hook=_pairs)
            if not isinstance(attendance_gates,dict):
                raise ValueError
            attendance_ids=set(attendance_gates)
        seen = set()
        for number, v in config.items():
            if not re.fullmatch(r"[1-9][0-9]?", number) or not 1 <= int(number) <= len(cams) or number in attendance_ids:
                raise ValueError
            if not isinstance(v, dict) or set(v) != FIELDS or v["manual_only"] is not True or v["verified_timeout"] is not True:
                raise ValueError
            # PTZ address derives from the selected, already configured RTSP camera;
            # user requests and PTZ config cannot introduce a different host.
            host = urlparse(cams[int(number)-1]["src"]).hostname
            ip = ipaddress.IPv4Address(host)
            if not any(ip in network for network in LAN) or ip in seen:
                raise ValueError
            seen.add(ip)
            if type(v["port"]) != int or not 1 <= v["port"] <= 65535:
                raise ValueError
            if not isinstance(v["path"], str) or not re.fullmatch(r"/onvif/[A-Za-z0-9_/-]{1,96}", v["path"]) or "//" in v["path"]:
                raise ValueError
            if not isinstance(v["profile"], str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", v["profile"]):
                raise ValueError
            names = [v["user_env"], v["password_env"]]
            if (any(not isinstance(name, str) or not ENV_NAME.fullmatch(name) for name in names)
                    or names[0] == names[1] or any(name in {"SE_PTZ_KEY", "SE_PTZ_CAMERAS", "SE_PTZ_ENABLED", "SE_PTZ_CA"} for name in names)):
                raise ValueError
            user, password = (os.getenv(name, "") for name in names)
            if (not user or not password or len(user)>128 or len(password)>512
                    or user in [control,*peers] or password in [control,*peers]
                    or any(ord(ch)<32 for ch in user+password)):
                raise ValueError
            targets[int(number)] = Target(str(ip), v["port"], v["path"], v["profile"], user, password)
        context = ssl.create_default_context(cafile=os.getenv("SE_PTZ_CA") or None)
        return control, targets, context
    except Exception:
        # Suppress chained configuration errors which may contain the credential source.
        raise RuntimeError("Invalid PTZ camera configuration or TLS trust") from None

def _tag(ns, name):
    return "{"+ns+"}"+name

def soap_request(target, action, direction=None):
    envelope = ET.Element(_tag(SOAP, "Envelope"))
    header = ET.SubElement(envelope, _tag(SOAP, "Header"))
    security = ET.SubElement(header, _tag(WSSE, "Security"), {_tag(SOAP, "mustUnderstand"): "true"})
    token = ET.SubElement(security, _tag(WSSE, "UsernameToken"))
    ET.SubElement(token, _tag(WSSE, "Username")).text = target.username
    nonce = secrets.token_bytes(16)
    created = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    digest = hashlib.sha1(nonce+created.encode()+target.password.encode()).digest()
    ET.SubElement(token, _tag(WSSE, "Password"), {"Type": "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest"}).text = base64.b64encode(digest).decode()
    ET.SubElement(token, _tag(WSSE, "Nonce"), {"EncodingType": "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary"}).text = base64.b64encode(nonce).decode()
    ET.SubElement(token, _tag(WSU, "Created")).text = created
    element = ET.SubElement(ET.SubElement(envelope, _tag(SOAP, "Body")), _tag(PTZ, action))
    ET.SubElement(element, _tag(PTZ, "ProfileToken")).text = target.profile
    if action == "ContinuousMove":
        x, y, z = DIRECTIONS[direction]
        speed = ET.SubElement(element, _tag(PTZ, "Velocity"))
        # Explicit generic spaces are normalized [-1, 1], independent of vendor-specific defaults.
        if x or y:
            ET.SubElement(speed, _tag(TT, "PanTilt"), {
                "x": str(x), "y": str(y),
                "space": "http://www.onvif.org/ver10/tptz/PanTiltSpaces/VelocityGenericSpace"})
        if z:
            ET.SubElement(speed, _tag(TT, "Zoom"), {
                "x": str(z), "space": "http://www.onvif.org/ver10/tptz/ZoomSpaces/VelocityGenericSpace"})
        ET.SubElement(element, _tag(PTZ, "Timeout")).text = "PT0.3S"
    elif action == "Stop":
        ET.SubElement(element, _tag(PTZ, "PanTilt")).text = "true"
        ET.SubElement(element, _tag(PTZ, "Zoom")).text = "true"
    else:
        raise ValueError("Unsupported action")
    return ET.tostring(envelope, encoding="utf-8", xml_declaration=True)

class OnvifClient:
    def __init__(self, target, tls):
        self.target = target
        self.tls = tls

    def send(self, action, direction=None):
        connection = None
        try:
            connection = http.client.HTTPSConnection(self.target.host, self.target.port, timeout=IO_TIMEOUT, context=self.tls)
            connection.request("POST", self.target.path, soap_request(self.target, action, direction), {
                "Content-Type": f'application/soap+xml; charset=utf-8; action="{PTZ}/{action}"',
                "Connection": "close"})
            res = connection.getresponse()
            if res.status != 200:  # no redirect following, auth retries or alternative address
                raise DeviceError()
            raw = res.read(32769)
            if len(raw)>32768 or b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
                raise DeviceError()
            # Only UTF-8 SOAP; avoid UTF-16/encoded declarations bypassing our checks.
            if b"\x00" in raw:
                raise DeviceError()
            root = ET.fromstring(raw.decode("utf-8"))
            body = root.find(_tag(SOAP, "Body"))
            if (root.tag != _tag(SOAP,"Envelope") or body is None
                    or len(body)!=1 or body[0].tag != _tag(PTZ, action+"Response")):
                raise DeviceError()
        except Exception:
            raise DeviceError("PTZ device acknowledgement unavailable") from None
        finally:
            if connection is not None:
                try: connection.close()
                except Exception: pass

class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    camera: int = Field(strict=True, ge=1, le=25)
    command: Literal["left", "right", "up", "down", "zoom_in", "zoom_out", "stop"]

class Controller:
    def __init__(self, targets, tls, factory=OnvifClient, monotonic=time.monotonic):
        self.targets = targets
        self.clients = {i: factory(target,tls) for i,target in targets.items()}
        self.guard = threading.Lock()
        self.active = {}
        self.fault = set(targets)  # after restart require an explicit successful Stop first
        self.movements = {i: deque(maxlen=30) for i in targets}
        self.monotonic = monotonic

    def available(self):
        with self.guard:
            return [{"id": i, "stop_required": i in self.fault, "busy": i in self.active}
                    for i in sorted(self.targets)]

    def execute(self, camera, command):
        with self.guard:
            if camera not in self.clients:
                raise HTTPException(404, "PTZ camera unavailable")
            if camera in self.active:
                if command == "stop":
                    self.active[camera].set()
                    return {"status":"stop_requested"}  # not an acknowledgement
                raise HTTPException(409, "Camera busy")
            if command != "stop":
                if camera in self.fault:
                    raise HTTPException(409, "Stop acknowledgement required")
                recent = self.movements[camera]
                now = self.monotonic()
                if (recent and now-recent[-1]<0.75) or (len(recent)==30 and now-recent[0]<60):
                    raise HTTPException(429, "Wait before the next camera move")
                recent.append(now)
            stop_signal = threading.Event()
            self.active[camera] = stop_signal
        client = self.clients[camera]
        move_ok = command=="stop"
        stop_ok = False
        try:
            # Never move from startup, polling, hold-to-repeat, or programmatic rule.
            if command != "stop" and not stop_signal.is_set():
                client.send("ContinuousMove", command)
                move_ok = True
                stop_signal.wait(TIMER_SECONDS)
        except Exception:
            # Move may have reached the camera before a timeout/exception: always Stop.
            move_ok = False
        finally:
            try:
                client.send("Stop")
                stop_ok = True
            except Exception:
                pass
            finally:
                with self.guard:
                    if stop_ok:
                        self.fault.discard(camera)
                    else:
                        self.fault.add(camera)
                    self.active.pop(camera,None)
        if not stop_ok:
            raise HTTPException(503, "Stop unconfirmed; further motion blocked")
        if not move_ok:
            raise HTTPException(502, "Move unconfirmed; stop acknowledged")
        return {"status":"stop_acknowledged" if command=="stop" else "jog_acknowledged"}

def authorize(request, control):
    if not control:
        raise HTTPException(404)
    supplied = request.headers.get("authorization", "")
    if not secrets.compare_digest(supplied.encode(), ("Bearer "+control).encode()):
        raise HTTPException(401)
    if request.method not in ("GET", "POST"):
        raise HTTPException(405)
    if request.method=="POST":
        if request.headers.get("content-type","").split(";")[0].lower()!="application/json":
            raise HTTPException(415)
        size=request.headers.get("content-length","")
        if request.headers.get("transfer-encoding") or not re.fullmatch(r"[0-9]{1,3}", size) or not 1<=int(size)<=256:
            raise HTTPException(413)

def router(control, controller, online):
    routes=APIRouter(prefix=PREFIX)
    @routes.get("/cameras")
    def cameras(request:Request):
        authorize(request,control)
        return {"cameras":controller.available()}
    @routes.post("/command")
    def command(request:Request, value:Command):
        authorize(request,control)
        if value.camera not in controller.targets:
            raise HTTPException(404, "PTZ camera unavailable")
        # Only manual Stop is allowed without a fresh preview; never initiate
        # motion while the operator cannot see the current image.
        if value.command != "stop" and not online(value.camera):
            raise HTTPException(409, "Live preview unavailable")
        return controller.execute(value.camera,value.command)
    return routes
