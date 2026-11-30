"""Signed listening audio, with a bounded persistent Piper cache."""
import base64
import hashlib
import hmac
import logging
import os
from pathlib import Path
import secrets
import tempfile
import threading
import time
import wave

from fastapi import HTTPException

log = logging.getLogger(__name__)
VOICE_ID = 'de_DE-thorsten-medium:03b8afc6a42ab34599a268d00c874e0024f4345c'
DATA = Path(__file__).resolve().parents[1] / 'data'
VOICE = Path(os.getenv('SATZ_TTS_VOICE', str(DATA / 'tts-voice' / 'de_DE-thorsten-medium.onnx')))
CACHE = Path(os.getenv('SATZ_TTS_CACHE', '/var/lib/syntax-stack/tts' if Path('/var/lib/syntax-stack').exists() else str(DATA / 'tts-cache')))
MAX_BYTES = 300 * 1024 * 1024
RATE_LIMIT = 60
_secret = os.getenv('SATZ_LISTEN_SECRET', '').encode()
if not _secret:
    _secret = secrets.token_bytes(32)
    log.warning('SATZ_LISTEN_SECRET missing; listening URLs will expire on process restart')
_lock = threading.Lock()
_slots = threading.Semaphore(2)
_cache_lock = threading.Lock()
_rate_lock = threading.Lock()
_hits = {}
_voice = None
_failed = False


def available():
    global _voice, _failed
    with _lock:
        if _voice is None and not _failed:
            try:
                from piper import PiperVoice
                if not VOICE.is_file() or not Path(str(VOICE) + '.json').is_file():
                    raise FileNotFoundError(VOICE)
                _voice = PiperVoice.load(str(VOICE))
            except Exception:
                _failed = True
                log.warning('Listening audio unavailable: Piper or voice could not be loaded', exc_info=True)
        return _voice is not None


def issue(text):
    if not available():
        return None
    payload = base64.urlsafe_b64encode(text.encode()).rstrip(b'=')
    signature = hmac.new(_secret, payload, hashlib.sha256).hexdigest()
    return '/api/listen/' + payload.decode() + '.' + signature + '.wav'


def read_token(token):
    try:
        if len(token) > 16000:
            raise ValueError()
        payload, signature = token.rsplit('.', 1)
        expected = hmac.new(_secret, payload.encode('ascii'), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError()
        return base64.b64decode(payload + '=' * (-len(payload) % 4), altchars=b'-_', validate=True).decode()
    except (ValueError, UnicodeError, TypeError):
        raise HTTPException(404, 'Audio not found') from None


def _take_slot(client):
    now = time.time()
    key = hashlib.sha256((client or 'unknown').encode()).hexdigest()
    with _rate_lock:
        for old in [k for k, v in _hits.items() if not v or v[-1] <= now - 3600]:
            del _hits[old]
        recent = [t for t in _hits.get(key, []) if t > now - 3600]
        if len(recent) >= RATE_LIMIT:
            raise HTTPException(429, 'Listening synthesis limit reached')
        _hits[key] = recent + [now]


def _synthesize(text, path):
    with wave.open(str(path), 'wb') as wav:
        _voice.synthesize_wav(text, wav)


def _hit(path):
    with _cache_lock:
        try:
            data = path.read_bytes()
            path.touch()
            return data
        except FileNotFoundError:
            return None


def audio(token, client):
    text = read_token(token)
    if not available():
        raise HTTPException(503, 'Listening audio unavailable')
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / (hashlib.sha256((VOICE_ID + text).encode()).hexdigest() + '.wav')
    data = _hit(path)
    if data is not None:
        return data
    with _slots:
        data = _hit(path)
        if data is not None:
            return data
        _take_slot(client)
        fd, name = tempfile.mkstemp(dir=CACHE, suffix='.tmp')
        os.close(fd)
        tmp = Path(name)
        try:
            _synthesize(text, tmp)
            data = tmp.read_bytes()
            with _cache_lock:
                tmp.replace(path)
                files = sorted(CACHE.glob('*.wav'), key=lambda p: p.stat().st_mtime)
                total = sum(p.stat().st_size for p in files)
                for old in files:
                    if total <= MAX_BYTES:
                        break
                    total -= old.stat().st_size
                    old.unlink()
            return data
        finally:
            tmp.unlink(missing_ok=True)
