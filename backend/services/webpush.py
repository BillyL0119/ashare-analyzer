"""
Browser notifications (Web Push, RFC 8030) sent from our own server, for price and earnings alerts.

When someone turns on notifications, their browser gives us a subscription {endpoint, keys: {p256dh, auth}}. To
notify them we POST an encrypted body to that endpoint, which belongs to the browser maker's push service
(Google, Mozilla, Apple, Microsoft). Two standards are involved:
  - RFC 8292 (VAPID): a short JWT signed with our key, so the push service knows the message comes from the
    server the subscription was made for.
  - RFC 8291 (message encryption, "aes128gcm" from RFC 8188): only the browser can read the message.
Both are done here with `cryptography`; tests/test_alerts.py checks the encryption against RFC 8291's example.

Our key pair (P-256) is created on the server the first time it is needed and kept in data/push/vapid.json, never
in the repo. Changing it would cancel every subscription, so the file is created once and only read after that.

A subscription is user input: only the push services' own hosts are accepted as endpoints (and redirects are not
followed), so nobody can make the server send requests to an address of their choosing.
"""

import base64
import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

log = logging.getLogger("webpush")

_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "push")
_KEY_PATH = os.path.join(_DIR, "vapid.json")
SUBJECT = "https://bestfriendstock.com/contact"     # who runs this server (RFC 8292 asks for a contact URL)
RECORD_SIZE = 4096
MAX_PAYLOAD = 3000                                    # bytes of JSON; push services accept about 4 KB in all

# Push services of the browsers people use: Chrome / Edge (Chromium) / Opera / Samsung (Google FCM), Firefox
# (Mozilla), Safari on macOS and iOS (Apple), legacy Edge (Windows WNS). A leading dot accepts subdomains.
PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com", ".push.apple.com",
              ".notify.windows.com")


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s: str) -> bytes:
    s = "".join(str(s).split())
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _public_bytes(key) -> bytes:
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


# ── Our key pair ──────────────────────────────────────────────────────────────

_lock = threading.Lock()
_key = None


def _read_key():
    with open(_KEY_PATH, encoding="utf-8") as f:
        d = json.load(f)
    return ec.derive_private_key(int.from_bytes(unb64u(d["private"]), "big"), ec.SECP256R1())


def _load_or_create():
    for _ in range(20):
        try:
            return _read_key()
        except FileNotFoundError:
            pass
        except (ValueError, KeyError, json.JSONDecodeError):
            time.sleep(0.1)                   # the other backend copy is writing it right now
            continue
        os.makedirs(_DIR, exist_ok=True)
        key = ec.generate_private_key(ec.SECP256R1())
        tmp = f"{_KEY_PATH}.{os.getpid()}.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"private": b64u(key.private_numbers().private_value.to_bytes(32, "big")),
                       "public": b64u(_public_bytes(key)),
                       "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}, f)
        try:
            os.link(tmp, _KEY_PATH)           # atomic "create if missing": if the other copy won, use its key
        except FileExistsError:
            pass
        finally:
            os.unlink(tmp)
    return _read_key()


def private_key():
    global _key
    with _lock:
        if _key is None:
            _key = _load_or_create()
        return _key


def public_key() -> str:
    """Our public key, base64url: the browser needs it to subscribe (applicationServerKey)."""
    return b64u(_public_bytes(private_key()))


# ── RFC 8291: encrypting one message for one browser ──────────────────────────

def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def encrypt(payload: bytes, p256dh: str, auth: str, *, salt: bytes = None, sender=None) -> bytes:
    """The request body for one push message: the aes128gcm header (salt, record size, our one-off public key)
    followed by the single encrypted record. `salt` and `sender` are only passed by the tests."""
    ua_public = unb64u(p256dh)
    auth_secret = unb64u(auth)
    if len(ua_public) != 65 or ua_public[0] != 4 or len(auth_secret) != 16:
        raise ValueError("bad subscription keys")
    if len(payload) > RECORD_SIZE - 17:
        raise ValueError("message too long")
    sender = sender or ec.generate_private_key(ec.SECP256R1())
    as_public = _public_bytes(sender)
    shared = sender.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public))
    ikm = _hkdf(auth_secret, shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    record = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)      # 0x02: last (and only) record, no padding
    return salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(as_public)]) + as_public + record


# ── RFC 8292: the VAPID header ────────────────────────────────────────────────

_jwt_cache: dict[str, tuple[float, str]] = {}


def vapid_header(endpoint: str) -> str:
    u = urlparse(endpoint)
    aud = f"{u.scheme}://{u.netloc}"
    now = time.time()
    hit = _jwt_cache.get(aud)
    if not hit or hit[0] - now < 3600:
        exp = int(now) + 12 * 3600
        head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
        claims = b64u(json.dumps({"aud": aud, "exp": exp, "sub": SUBJECT}, separators=(",", ":")).encode())
        r, s = decode_dss_signature(private_key().sign(f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256())))
        hit = (exp, f"{head}.{claims}.{b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}")
        _jwt_cache[aud] = hit
    return f"vapid t={hit[1]}, k={public_key()}"


# ── Sending ───────────────────────────────────────────────────────────────────

def allowed_endpoint(endpoint) -> bool:
    try:
        u = urlparse(str(endpoint))
        port = u.port
    except ValueError:
        return False
    if u.scheme != "https" or not u.hostname or port not in (None, 443) or u.username or u.password:
        return False
    if len(str(endpoint)) > 1000:
        return False
    h = u.hostname.lower()
    return any(h == p or (p.startswith(".") and h.endswith(p)) for p in PUSH_HOSTS)


def clean_subscription(sub) -> dict | None:
    """{endpoint, keys: {p256dh, auth}} as the browser's PushSubscription.toJSON() gives it, else None."""
    if not isinstance(sub, dict):
        return None
    endpoint, keys = sub.get("endpoint"), sub.get("keys") or {}
    if not isinstance(endpoint, str) or not allowed_endpoint(endpoint) or not isinstance(keys, dict):
        return None
    try:
        if len(unb64u(keys.get("p256dh", ""))) != 65 or len(unb64u(keys.get("auth", ""))) != 16:
            return None
    except (ValueError, TypeError):
        return None
    return {"endpoint": endpoint, "keys": {"p256dh": str(keys["p256dh"]).strip(), "auth": str(keys["auth"]).strip()}}


def send(sub: dict, message: dict, ttl: int = 24 * 3600, urgency: str = "normal") -> str:
    """Deliver one message. Returns 'ok', 'gone' (the browser cancelled it: forget the subscription) or 'error'."""
    endpoint = (sub or {}).get("endpoint", "")
    if not allowed_endpoint(endpoint):
        return "gone"
    data = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode()
    if len(data) > MAX_PAYLOAD:
        log.warning("push message too long (%d bytes), not sent", len(data))
        return "error"
    try:
        body = encrypt(data, sub["keys"]["p256dh"], sub["keys"]["auth"])
    except (KeyError, ValueError, TypeError):
        return "gone"
    headers = {"Authorization": vapid_header(endpoint), "TTL": str(int(ttl)), "Urgency": urgency,
               "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream"}
    try:
        r = requests.post(endpoint, data=body, headers=headers, timeout=10, allow_redirects=False)
    except requests.RequestException as e:
        log.warning("push to %s failed: %s", urlparse(endpoint).hostname, e)
        return "error"
    if r.status_code in (200, 201, 202):
        return "ok"
    if r.status_code in (404, 410):
        return "gone"
    log.warning("push to %s answered %s %s", urlparse(endpoint).hostname, r.status_code, r.text[:200])
    return "error"
