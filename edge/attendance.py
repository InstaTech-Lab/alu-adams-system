"""Opt-in private attendance candidates. Candidate is never an HR attendance record.
No biometric data, scores, names, snapshots or payroll decisions are accepted.
"""
from datetime import datetime, date, timedelta, timezone
from zoneinfo import ZoneInfo
import json, os, re, secrets, sqlite3
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, AwareDatetime, field_validator

RETENTION = timedelta(days=7)
MAX_CANDIDATES = 100_000
KEY_FORMAT = re.compile(r"[A-Za-z0-9_-]{32,128}")
ID_FORMAT = r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}$"
PREFIX = "/smart-eye/api/attendance"

def enabled(demo: bool) -> bool:
    return not demo and os.getenv("SE_ATTENDANCE_ENABLED") == "1"

def configure(demo: bool, camera_count: int):
    if not enabled(demo):
        return {}
    write, read = os.getenv("SE_ATTENDANCE_KEY", ""), os.getenv("SE_ATTENDANCE_VIEW", "")
    general = [os.getenv("SE_KEY", ""), os.getenv("SE_VIEW", "")]
    if (not KEY_FORMAT.fullmatch(write) or not KEY_FORMAT.fullmatch(read)
            or len(set([write, read, *general])) != 4):
        raise RuntimeError("Attendance needs independent candidate-write and HR-read keys")
    try:
        gates = json.loads(os.getenv("SE_ATTENDANCE_GATES", ""), object_pairs_hook=_unique)
        if not isinstance(gates, dict) or not gates or any(
                not isinstance(k, str) or not re.fullmatch(r"[1-9][0-9]?", k)
                or not 1 <= int(k) <= camera_count or v not in ("in", "out")
                for k, v in gates.items()):
            raise ValueError
        return {int(k): v for k, v in gates.items()}
    except (TypeError, ValueError) as exc:
        raise RuntimeError("Attendance gate cameras require explicit in/out configuration") from exc

def _unique(items):
    result = {}
    for k, v in items:
        if k in result: raise ValueError("Duplicate camera")
        result[k] = v
    return result

def authorize(request: Request, demo: bool) -> None:
    if not enabled(demo):
        raise HTTPException(404)
    if request.method == "POST":
        header = request.headers.get("authorization", "")
        key = os.getenv("SE_ATTENDANCE_KEY", "")
        if not KEY_FORMAT.fullmatch(key) or not secrets.compare_digest(header.encode("utf-8"), ("Bearer " + key).encode("ascii")):
            raise HTTPException(401)
        if request.headers.get("content-type", "").split(";")[0].lower() != "application/json":
            raise HTTPException(415, "Candidate must be JSON")
        size = request.headers.get("content-length", "")
        if not re.fullmatch(r"[0-9]{1,4}", size) or not 1 <= int(size) <= 2048:
            raise HTTPException(413, "Candidate payload exceeds 2 KB")
    elif request.method == "GET":
        header = request.headers.get("x-se-view", "")
        key = os.getenv("SE_ATTENDANCE_VIEW", "")
        if not KEY_FORMAT.fullmatch(key) or not secrets.compare_digest(header.encode("utf-8"), key.encode("ascii")):
            raise HTTPException(403)
    else:
        raise HTTPException(405)

class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(min_length=1, max_length=120, pattern=ID_FORMAT)
    employee_id: int = Field(strict=True, ge=1, le=999999999)
    camera: int = Field(strict=True, ge=1, le=25)
    direction: Literal["in", "out"]
    observed_at: AwareDatetime
    identity_status: Literal["candidate", "verified"]

    @field_validator("observed_at", mode="before")
    @classmethod
    def timestamp_text(cls, value):
        if not isinstance(value, str) or not re.fullmatch(
                r"20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)", value):
            raise ValueError("Use ISO 8601 with explicit UTC offset")
        return value

def initialize(db: sqlite3.Connection):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS attendance_candidates (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id TEXT NOT NULL UNIQUE, observed_at TEXT NOT NULL, raw TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS attendance_time ON attendance_candidates(observed_at)")

def normalize(c: Candidate):
    v = c.model_dump(mode="json")
    v["observed_at"] = c.observed_at.astimezone(timezone.utc).isoformat(timespec="microseconds")
    return v

def prune(db, now: datetime):
    with db:
        return db.execute("DELETE FROM attendance_candidates WHERE observed_at<?",
                          ((now - RETENTION).astimezone(timezone.utc).isoformat(timespec="microseconds"),)).rowcount

def submit(db, c: Candidate, gates: dict, now: datetime):
    if gates.get(c.camera) != c.direction:
        raise HTTPException(422, "Camera is not configured for this direction")
    if not now - RETENTION <= c.observed_at <= now:
        raise HTTPException(422, "Candidate outside allowed review window")
    prune(db, now)
    v = normalize(c)
    raw = json.dumps(v, sort_keys=True, separators=(",", ":"))
    with db:
        prev = db.execute("SELECT raw FROM attendance_candidates WHERE event_id=?", (c.event_id,)).fetchone()
        if prev:
            if prev[0] != raw:
                raise HTTPException(409, "Candidate ID conflict")
            return {"duplicate": True, "review_required": True}
        if db.execute("SELECT COUNT(*) FROM attendance_candidates").fetchone()[0] >= MAX_CANDIDATES:
            raise HTTPException(507, "Candidate queue full")
        db.execute("INSERT INTO attendance_candidates(event_id,observed_at,raw) VALUES(?,?,?)",
                   (v["event_id"], v["observed_at"], raw))
    return {"duplicate": False, "review_required": True}

def router(db, demo: bool, camera_count: int):
    gates = configure(demo, camera_count)
    initialize(db)
    routes = APIRouter(prefix=PREFIX)
    cairo = ZoneInfo("Africa/Cairo")

    @routes.post("/candidates")
    async def receive(request: Request, c: Candidate):
        authorize(request, demo)
        return submit(db, c, gates, datetime.now(timezone.utc))

    @routes.get("/candidates")
    async def candidates(request: Request, day: date, after: int = 0):
        authorize(request, demo)
        now = datetime.now(timezone.utc)
        if after < 0 or not (now.astimezone(cairo).date() - timedelta(days=7) <= day <= now.astimezone(cairo).date()):
            raise HTTPException(422, "Invalid candidate day or cursor")
        prune(db, now)
        lo = datetime.combine(day, datetime.min.time(), cairo).astimezone(timezone.utc)
        hi = datetime.combine(day + timedelta(days=1), datetime.min.time(), cairo).astimezone(timezone.utc)
        rows = db.execute("""SELECT seq,raw FROM attendance_candidates
              WHERE observed_at>=? AND observed_at<? AND seq>? ORDER BY seq LIMIT 101""",
              (lo.isoformat(timespec="microseconds"), hi.isoformat(timespec="microseconds"), after)).fetchall()
        return {"demo": False, "rows": [json.loads(r[1]) for r in rows[:100]],
                "next": rows[99][0] if len(rows)>100 else None}

    @routes.get("/candidate")
    async def candidate(request: Request, event_id: str):
        authorize(request, demo)
        if not re.fullmatch(ID_FORMAT, event_id):
            raise HTTPException(422)
        prune(db, datetime.now(timezone.utc))
        row = db.execute("SELECT raw FROM attendance_candidates WHERE event_id=?", (event_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Candidate unavailable or expired")
        return {"demo": False, "candidate": json.loads(row[0])}

    return routes

if __name__ == "__main__":
    # Schedule daily on the private edge host even when no requests arrive.
    db_path = os.getenv("SE_DB", "")
    if not db_path or not os.getenv("SE_CONFIG") or not os.path.isfile(db_path):
        raise SystemExit("Configure private existing edge DB")
    with sqlite3.connect(db_path) as db:
        initialize(db)
        print("Expired candidates removed:", prune(db, datetime.now(timezone.utc)))
