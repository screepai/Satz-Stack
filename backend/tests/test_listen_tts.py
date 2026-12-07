import io
import os
import time
import wave

import pytest

from app import listen_tts as tts
from app import pvp, ranked, rooms
from .test_listen import listening_row, fetch


@pytest.fixture
def fake(monkeypatch, tmp_path, listening_row):
    calls = []
    monkeypatch.setattr(tts, 'available', lambda: True)
    monkeypatch.setattr(tts, 'CACHE', tmp_path)
    monkeypatch.setattr(tts, '_hits', {})
    def synth(text, path):
        calls.append(text)
        with wave.open(str(path), 'wb') as wav:
            wav.setparams((1, 2, 22050, 0, 'NONE', 'not compressed'))
            wav.writeframes(b'\0\0' * 2205)
    monkeypatch.setattr(tts, '_synthesize', synth)
    return calls


@pytest.mark.parametrize('custom', [False, True])
def test_audio(client, listening_row, fake, custom):
    if custom:
        listening_row['id'] = 'c-abcdefgh-1'
    url = fetch(client, listen=True)['speech_audio']
    first = client.get(url)
    assert first.status_code == 200
    assert first.headers['content-type'] == 'audio/wav'
    assert first.headers['cache-control'] == 'public, max-age=31536000, immutable'
    with wave.open(io.BytesIO(first.content)) as wav:
        assert (wav.getnchannels(), wav.getsampwidth()) == (1, 2)
    assert client.get(url).content == first.content
    assert len(fake) == 1
    assert client.get(url[:-5] + ('a' if url[-5] != 'a' else 'b') + '.wav').status_code == 404


@pytest.mark.parametrize('field', ['room', 'player_token', 'run_id', 'run_token', 'match_id', 'match_token'])
def test_no_managed_audio(client, listening_row, fake, field):
    assert 'speech_audio' not in fetch(client, listen=True, **{field: 'test'})


@pytest.mark.parametrize('module,flags', [
    (rooms, {'room': 'test', 'player_token': 'test'}),
    (ranked, {'run_id': 'test', 'run_token': 'test'}),
    (pvp, {'match_id': 'test', 'match_token': 'test'}),
])
def test_managed_audio(client, listening_row, fake, monkeypatch, module, flags):
    monkeypatch.setattr(module, 'serve_puzzle', lambda *a, **kw: (listening_row, 'easy') + (() if module is rooms else ('r_' + '0' * 20,)))  # scored serves add an alias
    assert 'speech_audio' not in fetch(client, listen=True, **flags)


def test_missing(client, listening_row, fake, monkeypatch):
    url = tts.issue('Hallo.')
    monkeypatch.setattr(tts, 'available', lambda: False)
    assert 'speech_audio' not in fetch(client, listen=True)
    assert client.get(url).status_code == 503
    assert client.get('/api/listen/bad.wav').status_code == 404


def test_missing_voice_logged_once(monkeypatch, caplog):
    monkeypatch.setattr(tts, '_voice', None)
    monkeypatch.setattr(tts, '_failed', False)
    monkeypatch.setattr(tts, 'VOICE', tts.DATA / 'absent-model.onnx')
    assert not tts.available()
    assert not tts.available()
    assert sum('Listening audio unavailable' in r.message for r in caplog.records) == 1


def test_rate_limit_only_misses(client, fake, monkeypatch):
    monkeypatch.setattr(tts, 'RATE_LIMIT', 1)
    url = tts.issue('Hallo.')
    assert client.get(url).status_code == 200
    assert client.get(tts.issue('Guten Tag.')).status_code == 429
    assert client.get(url).status_code == 200
    assert len(fake) == 1


def test_prunes_lru(client, fake, monkeypatch):
    monkeypatch.setattr(tts, 'MAX_BYTES', 4500)
    first = tts.issue('Eins.')
    second = tts.issue('Zwei.')
    assert client.get(first).status_code == 200
    for old in tts.CACHE.glob('*.wav'):  # both writes can land in one clock tick
        os.utime(old, (0, 0))
    assert client.get(second).status_code == 200
    assert len(list(tts.CACHE.glob('*.wav'))) == 1
    assert client.get(first).status_code == 200
    assert len(fake) == 3


def test_real_voice(tmp_path):
    if not tts.VOICE.is_file() or not os.getenv('SATZ_TEST_REAL_TTS'):
        pytest.skip('Optional real voice test: set SATZ_TEST_REAL_TTS=1 with voice installed')
    assert tts.available()
    start = time.perf_counter()
    path = tmp_path / 'real.wav'
    tts._synthesize('Ich gebe dem Mann das Buch.', path)
    elapsed = time.perf_counter() - start
    with wave.open(str(path)) as wav:
        assert (wav.getnchannels(), wav.getsampwidth()) == (1, 2)
        print(f'WAV duration={wav.getnframes()/wav.getframerate():.3f}s synthesis={elapsed:.3f}s')

