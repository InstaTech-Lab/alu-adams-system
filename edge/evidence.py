"""Immutable event JPEG archive; no inferred pictures, no public URLs."""
import base64
import hashlib
import io
import sqlite3
from PIL import Image, UnidentifiedImageError

MAX_BYTES = 350_000
MAX_PIXELS = 1920 * 1080
MAX_TOTAL = 250 * 1024 * 1024

def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS evidence(
        event_key TEXT PRIMARY KEY, sha256 TEXT NOT NULL, jpeg BLOB NOT NULL,
        received_at TEXT NOT NULL)""")

def validate_jpeg(data):
    if not 0 < len(data) <= MAX_BYTES:
        raise ValueError("Invalid image size")
    if not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):
        raise ValueError("Expected JPEG")
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.format != 'JPEG' or not 0 < im.width * im.height <= MAX_PIXELS:
                raise ValueError("Invalid JPEG dimensions")
            im.verify()
        with Image.open(io.BytesIO(data)) as im:
            im.load()
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValueError("Invalid JPEG") from exc

def save(db, event_key, data, received_at):
    validate_jpeg(data)
    sha = hashlib.sha256(data).hexdigest()
    # One Uvicorn worker. No await between checks and transaction.
    with db:
        found = db.execute("SELECT sha256 FROM evidence WHERE event_key=?", (event_key,)).fetchone()
        if found:
            if found[0] != sha:
                raise FileExistsError("Proof already recorded")
            return {"duplicate": True, "sha256": sha}
        total, = db.execute("SELECT COALESCE(SUM(length(jpeg)),0) FROM evidence").fetchone()
        if total + len(data) > MAX_TOTAL:
            raise OverflowError("Archive quota reached; operator review required")
        db.execute("INSERT INTO evidence VALUES(?,?,?,?)", (event_key, sha, data, received_at))
    return {"duplicate": False, "sha256": sha}

def read(db, key):
    row = db.execute("SELECT sha256,jpeg,received_at FROM evidence WHERE event_key=?", (key,)).fetchone()
    if not row:
        return None
    sha, data, received_at = row
    if hashlib.sha256(data).hexdigest() != sha:
        raise ValueError("Evidence integrity mismatch")
    return {"sha256": sha, "jpeg": base64.b64encode(data).decode("ascii"), "received_at": received_at}
