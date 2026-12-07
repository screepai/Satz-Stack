import assert from 'node:assert/strict';
import test from 'node:test';
import { lessonPlan, lessonResult } from '../js/misaki-lesson.js';
import { createGermanRecorder, MAX_AUDIO_BYTES, MAX_RECORDING_MS } from '../js/misaki-recorder.js';

test('lesson uses a due review and the most recent missed grammar rule', () => {
  const cards = [{ key: 'dativ', topic: 'conditions' }, { key: 'perfekt', topic: 'functions' }, { key: 'v2', topic: 'functions' }];
  const review = { id: 'due', focus: { grammar: 'dativ' } };
  assert.deepEqual(lessonPlan(cards, { perfekt: { recent: [1, 0], updatedAt: 2 } }, [review], []),
    { grammar: 'perfekt', review });
  assert.equal(lessonPlan(cards, {}, [], ['functions']).grammar, 'perfekt');
  assert.equal(lessonPlan(cards, {}, [], []).grammar, 'dativ');
  assert.equal(lessonPlan([], {}, [], []), null);
  assert.deepEqual(lessonResult([{ correct: false }, { correct: true }, { text: 'looks good' }, null]),
    { checked: 2, right: 1 });
  // Level 2 reinforcement: regressed skills outrank regular misses; transfer_due outranks due reviews.
  const regPlan = lessonPlan(cards, { perfekt: { recent: [1, 0], updatedAt: 2 } }, [review], [], null, {
    transfer_skills: [{ grammar: 'v2', stage: 'regressed', confidence: 0.4, modes: ['puzzle', 'clinic'] }],
  });
  assert.equal(regPlan.grammar, 'v2');
  assert.equal(regPlan.basis, 'regressed');
  const tdPlan = lessonPlan(cards, {}, [review], [], null, {
    transfer_skills: [{ grammar: 'perfekt', stage: 'transfer_due', confidence: 0.72, modes: ['puzzle'] }],
  });
  assert.equal(tdPlan.grammar, 'perfekt');
  assert.equal(tdPlan.basis, 'transfer_due');
});

const flush = async () => { for (let n = 0; n < 8; n++) await new Promise((resolve) => setImmediate(resolve)); };

function recording(context, options = {}) {
  const states = [], errors = [], transcripts = [], sent = [];
  const track = { stopped: 0, stop() { this.stopped++; } };
  const stream = { getTracks: () => [track] };
  const original = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  Object.defineProperty(globalThis, 'navigator', { configurable: true, value: { mediaDevices: {
    getUserMedia: options.getUserMedia || (async () => stream),
  } } });
  const originalRecorder = globalThis.MediaRecorder;
  let current;
  class Recorder {
    static isTypeSupported = () => true;
    state = 'inactive';
    constructor() { current = this; }
    start() { this.state = 'recording'; }
    stop() {
      assert.equal(this.state, 'recording');
      this.state = 'inactive';
      this.ondataavailable({ data: new Blob([new Uint8Array(options.size || 20)]) });
      queueMicrotask(() => this.onstop());
    }
  }
  globalThis.MediaRecorder = Recorder;
  context.after(() => {
    if (original) Object.defineProperty(globalThis, 'navigator', original);
    else delete globalThis.navigator;
    if (originalRecorder) globalThis.MediaRecorder = originalRecorder;
    else delete globalThis.MediaRecorder;
  });
  const recorder = createGermanRecorder({
    transcribe: (body, signal) => { sent.push({ body, signal }); return options.transcribe?.(body, signal) || Promise.resolve({ transcript: ' Ich gehen Schule. ' }); },
    onState: (state) => states.push(state), onError: (error) => errors.push(error),
    onTranscript: (text) => transcripts.push(text),
  });
  context.after(() => recorder.cancel());
  return { recorder, states, errors, transcripts, sent, track, stream, current: () => current };
}

test('recording releases the microphone and returns an editable transcript without sending chat', async (context) => {
  const r = recording(context);
  r.recorder.toggle(); await flush();
  assert.equal(r.states.at(-1), 'recording');
  r.recorder.toggle(); r.recorder.toggle(); // a fast second click must not stop twice
  await flush();
  assert.equal(r.track.stopped, 1);
  assert.deepEqual(r.transcripts, ['Ich gehen Schule.']);
  assert.equal(r.sent.length, 1);
  assert.equal(r.sent[0].body.mime, 'audio/webm');
  assert.deepEqual(r.states, ['permission', 'recording', 'transcribing', 'idle']);
});

test('cancelling a pending permission stops a late-granted microphone', async (context) => {
  let grant;
  const r = recording(context, { getUserMedia: () => new Promise((resolve) => { grant = resolve; }) });
  r.recorder.toggle();
  r.recorder.cancel();
  grant(r.stream); await flush();
  assert.equal(r.track.stopped, 1);
  assert.equal(r.sent.length, 0);
  assert.equal(r.states.at(-1), 'idle');
});

test('cancel aborts transcription and ignores its late result', async (context) => {
  let finish;
  const r = recording(context, { transcribe: () => new Promise((resolve) => { finish = resolve; }) });
  r.recorder.toggle(); await flush(); r.recorder.toggle(); await flush();
  r.recorder.cancel();
  assert.equal(r.sent[0].signal.aborted, true);
  finish({ transcript: 'late' }); await flush();
  assert.deepEqual(r.transcripts, []);
});

test('recording automatically stops at fifteen seconds', async (context) => {
  context.mock.timers.enable({ apis: ['setTimeout'] });
  const r = recording(context);
  r.recorder.toggle(); await flush();
  context.mock.timers.tick(MAX_RECORDING_MS); await flush();
  assert.equal(r.track.stopped, 1);
  assert.equal(r.sent.length, 1);
});

test('oversized clips release the microphone without uploading', async (context) => {
  const r = recording(context, { size: MAX_AUDIO_BYTES + 1 });
  r.recorder.toggle(); await flush(); r.recorder.toggle(); await flush();
  assert.equal(r.track.stopped, 1);
  assert.deepEqual(r.errors, ['size']);
  assert.equal(r.sent.length, 0);
});

test('permission denial returns to idle', async (context) => {
  const r = recording(context, { getUserMedia: async () => { throw Object.assign(new Error(), { name: 'NotAllowedError' }); } });
  r.recorder.toggle(); await flush();
  assert.deepEqual(r.errors, ['permission']);
  assert.equal(r.states.at(-1), 'idle');
});

test('failed transcription releases tracks and leaves typed practice available', async (context) => {
  const r = recording(context, { transcribe: async () => { throw new Error('provider unavailable'); } });
  r.recorder.toggle(); await flush(); r.recorder.toggle(); await flush();
  assert.equal(r.track.stopped, 1);
  assert.deepEqual(r.errors, ['failed']);
  assert.deepEqual(r.transcripts, []);
  assert.equal(r.states.at(-1), 'idle');
});

test('microphone errors stop all tracks and never upload', async (context) => {
  const r = recording(context);
  r.recorder.toggle(); await flush();
  r.current().onerror(); await flush();
  assert.equal(r.track.stopped, 1);
  assert.equal(r.sent.length, 0);
  assert.deepEqual(r.errors, ['failed']);
});
