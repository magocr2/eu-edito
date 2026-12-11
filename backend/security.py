"""
Security, Privacy & LGPD Hardening Module (v41) for EU EDITO:
- Cryptographically signed HttpOnly/SameSite/Secure session cookies (HMAC-SHA256)
- Strict per-session resource isolation (prevents IDOR across videos, SRTs, photos, covers & jobs)
- Path-traversal & ID format guards + real media magic-byte & Pillow validation
- Automatic EXIF/GPS metadata stripping on uploaded photos
- Sliding-window per-IP rate limiting against abuse/DoS
- Strict HTTP security headers (CSP, HSTS, X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy)
- Safe error sanitization (never leaks internal paths, stack traces, or API keys)
"""
import hashlib
import hmac
import io
import os
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from flask import g, jsonify, request
from PIL import Image, ImageOps

from storage import STORAGE_ROOT

_COOKIE_NAME = "eu_edito_sid"
_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{10,64}$")
_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: dict[str, deque] = defaultdict(deque)

# Sliding-window rate limits: (max_requests, window_seconds)
RATE_LIMITS = {
    "upload": (18, 600),       # 18 uploads / 10 min per IP
    "transcribe": (20, 600),   # 20 transcriptions / 10 min
    "render": (15, 600),       # 15 renders / 10 min
    "ai_director": (30, 600),  # 30 AI Director calls / 10 min
    "cover": (40, 600),        # 40 cover operations / 10 min
    "default": (240, 60),      # 240 API requests / min
}

# Allowed media signatures / extensions
ALLOWED_VIDEO_EXTS = {".mp4", ".mov", ".webm", ".m4v", ".mkv", ".avi", ".3gp", ".mts", ".ts", ".mpg", ".mpeg"}
ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def _load_or_create_secret() -> bytes:
    """
    Use EU_EDITO_SECRET_KEY from environment if set; otherwise persist a 256-bit
    random secret inside private storage so signed sessions survive worker threads.
    """
    env_sec = (os.environ.get("EU_EDITO_SECRET_KEY") or "").strip()
    if len(env_sec) >= 16:
        return env_sec.encode("utf-8")
    sec_file = STORAGE_ROOT / ".session_secret"
    try:
        if sec_file.exists():
            raw = sec_file.read_text(encoding="utf-8").strip()
            if len(raw) >= 32:
                return raw.encode("utf-8")
        gen = secrets.token_hex(32)
        sec_file.write_text(gen, encoding="utf-8")
        try:
            os.chmod(sec_file, 0o600)
        except Exception:
            pass
        return gen.encode("utf-8")
    except Exception:
        return secrets.token_bytes(32)


_SECRET_KEY = _load_or_create_secret()


def new_secure_id(prefix: str = "") -> str:
    """Generate a 128-bit unguessable URL-safe resource ID."""
    tok = secrets.token_hex(16)
    return f"{prefix}{tok}" if prefix else tok


def is_valid_id(val: str) -> bool:
    return bool(val and isinstance(val, str) and _ID_RE.match(val))


def is_safe_subpath(base_dir: Path, target_path: Path) -> bool:
    """Prevent directory/path traversal outside base_dir."""
    try:
        return target_path.resolve().is_relative_to(base_dir.resolve())
    except Exception:
        return False


def _sign_sid(raw_sid: str) -> str:
    sig = hmac.new(_SECRET_KEY, raw_sid.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
    return f"{raw_sid}.{sig}"


def _verify_cookie_sid(cookie_val: str) -> str | None:
    if not cookie_val or "." not in cookie_val:
        return None
    parts = cookie_val.split(".", 1)
    if len(parts) != 2:
        return None
    raw_sid, sig = parts
    if not re.match(r"^[a-f0-9]{32}$", raw_sid):
        return None
    expected = hmac.new(_SECRET_KEY, raw_sid.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
    if hmac.compare_digest(sig, expected):
        return raw_sid
    return None


def owner_hash(raw_sid: str) -> str:
    """Store only a keyed HMAC hash of the session ID on disk (never the raw cookie token)."""
    return hmac.new(_SECRET_KEY, f"owner:{raw_sid}".encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def ensure_session():
    """
    Flask before_request hook: validate existing signed HttpOnly session cookie
    or mint a fresh 128-bit session token for this browser.
    """
    cookie_val = request.cookies.get(_COOKIE_NAME, "")
    raw_sid = _verify_cookie_sid(cookie_val)
    if raw_sid:
        g.raw_sid = raw_sid
        g.owner_id = owner_hash(raw_sid)
        g.set_sid_cookie = False
    else:
        raw_sid = secrets.token_hex(16)
        g.raw_sid = raw_sid
        g.owner_id = owner_hash(raw_sid)
        g.set_sid_cookie = True


def current_owner_id() -> str:
    return getattr(g, "owner_id", "")


def check_owner(stored_owner: str | None) -> bool:
    """Verify the requesting session owns the resource using constant-time comparison."""
    if not stored_owner:
        return False
    cur = current_owner_id()
    if not cur:
        return False
    return hmac.compare_digest(str(stored_owner), str(cur))


def get_client_ip() -> str:
    xff = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    return xff or (request.remote_addr or "unknown")


def enforce_rate_limit(bucket_name: str = "default"):
    """
    Return a Flask 429 response tuple if the client IP exceeded the bucket limit,
    or None if allowed.
    """
    max_req, win_s = RATE_LIMITS.get(bucket_name, RATE_LIMITS["default"])
    key = f"{bucket_name}:{get_client_ip()}"
    now = time.monotonic()
    cutoff = now - win_s
    with _RATE_LOCK:
        dq = _RATE_BUCKETS[key]
        while dq and dq[0] < cutoff:
            dq.popleft()
        if len(dq) >= max_req:
            retry = max(5, int(dq[0] + win_s - now))
            resp = jsonify({
                "error": f"Muitas requisições em sequência. Aguarde {retry}s e tente novamente.",
                "retry_after": retry,
            })
            resp.status_code = 429
            resp.headers["Retry-After"] = str(retry)
            return resp
        dq.append(now)
    return None


def is_https_request() -> bool:
    if request.is_secure:
        return True
    proto = (request.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
    return proto == "https"


def apply_security_headers(resp):
    """Attach signed HttpOnly session cookie (if newly minted) + strict production security headers."""
    if getattr(g, "set_sid_cookie", False) and getattr(g, "raw_sid", None):
        resp.set_cookie(
            _COOKIE_NAME,
            _sign_sid(g.raw_sid),
            max_age=7 * 24 * 3600,
            httponly=True,
            samesite="Lax",
            secure=is_https_request(),
            path="/",
        )

    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
    resp.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    resp.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    if is_https_request():
        resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

    # Strict CSP allowing only self + blob/data media previews (blocks XSS script exfiltration)
    csp = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' blob: data:; "
        "media-src 'self' blob: data:; "
        "font-src 'self' data:; "
        "connect-src 'self'; "
        "worker-src 'self'; "
        "object-src 'none'; "
        "base-uri 'self'; "
        "frame-ancestors 'none'; "
        "form-action 'self'"
    )
    resp.headers.setdefault("Content-Security-Policy", csp)

    # Prevent proxies/shared devices from caching private API responses
    if request.path.startswith("/api/"):
        if "Cache-Control" not in resp.headers:
            resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
            resp.headers["Pragma"] = "no-cache"

    # Never expose server version banner
    resp.headers.pop("Server", None)
    return resp


def validate_video_magic(file_path: Path) -> bool:
    """Quick magic-byte header verification rejecting disguised HTML/SVG/EXE uploads."""
    try:
        with open(file_path, "rb") as f:
            head = f.read(64)
        if len(head) < 12:
            return False
        # MP4/MOV/M4V/3GP ISO BMFF ('ftyp' at offset 4 or within first 64 bytes)
        if head[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip", b"uuid", b"pnot"):
            return True
        if b"ftyp" in head[:48]:
            return True
        # WebM / Matroska EBML
        if head[:4] == b"\x1a\x45\xdf\xa3":
            return True
        # AVI RIFF....AVI
        if head[:4] == b"RIFF" and head[8:12] == b"AVI ":
            return True
        # MPEG-TS / FLV / MPEG-PS
        if head[:3] == b"FLV" or head[0] == 0x47 or head[:4] in (b"\x00\x00\x01\xba", b"\x00\x00\x01\xb3"):
            return True
        return False
    except Exception:
        return False


def sanitize_and_save_photo(file_storage, out_path: Path, max_bytes: int = 20 * 1024 * 1024) -> tuple[int, int]:
    """
    Validate uploaded image via Pillow, reject fake/corrupt files & bombs,
    apply EXIF orientation, and re-save as clean RGB JPEG stripping ALL EXIF/GPS metadata!
    """
    raw = file_storage.read(max_bytes + 1)
    if not raw:
        raise ValueError("Arquivo de imagem vazio.")
    if len(raw) > max_bytes:
        raise ValueError("Foto muito grande (máximo 20 MB).")

    Image.MAX_IMAGE_PIXELS = 40_000_000  # Defend against decompression bombs
    try:
        img = Image.open(io.BytesIO(raw))
        img.verify()
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img).convert("RGB")
    except Exception:
        raise ValueError("Arquivo inválido. Envie uma foto JPG, PNG ou WebP válida.")

    # Cap huge dimensions cleanly while keeping full portrait quality
    if max(img.size) > 2400:
        img.thumbnail((2400, 2400), Image.Resampling.LANCZOS)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    # Re-saving fresh RGB pixels strips ALL EXIF, GPS location, camera serial & ICC bloat!
    img.save(str(out_path), format="JPEG", quality=93, subsampling=0)
    return img.size


def sanitize_job_for_client(job: dict) -> dict:
    """
    Return a clean client-safe copy of job state:
    strips internal server paths (`src_path`, `out_mp4`) and owner hashes!
    """
    hidden_keys = {"src_path", "owner_id", "out_mp4", "ass_path"}
    return {k: v for k, v in (job or {}).items() if k not in hidden_keys}


def safe_public_error(exc: Exception, fallback_msg: str = "Ocorreu um erro interno ao processar sua solicitação.") -> str:
    """Return a clean user-friendly PT-BR error without leaking server paths or stack internals."""
    msg = str(exc or "").strip()
    if not msg:
        return fallback_msg
    # Strip any Windows/Linux absolute paths or API key prefixes if accidentally present
    if any(tok in msg for tok in ("C:\\", "/app/", "/data/", "/tmp/", "Traceback", "gsk_", "AIza", "sk-")):
        return fallback_msg
    if len(msg) > 220:
        return fallback_msg
    return msg
