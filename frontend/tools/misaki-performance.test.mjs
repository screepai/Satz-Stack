import assert from 'node:assert/strict';
import test from 'node:test';
import { cleanPerformance, createPerformance, PARAMETER_LIMITS, POSE_PRESETS } from '../js/misaki-performance.js';

test('only semantic stage directions are accepted and values stay finite and bounded', () => {
  const value = cleanPerformance({
    pose: 'curious',
    gesture: 'arbitrary',
    motion: 'point',
    energy: Infinity,
    parameters: { Clothes2: 1, ParamMouthOpenY: 1 },
  });
  assert.deepEqual(value, { pose: 'curious', gesture: 'none', motion: 'point', energy: 0.35 });
  assert.deepEqual(cleanPerformance({ pose: 'unknown', energy: 5 }), {
    pose: 'default', gesture: 'none', motion: 'auto', energy: 1,
  });
});

test('voiced replies wait for actual speech before starting nod and beat motion', () => {
  const driver = createPerformance();
  driver.set({ pose: 'curious', gesture: 'nod', energy: 0.5 }, 0, { expectSpeech: true });
  let silent;
  for (let now = 0; now <= 1000; now += 20) silent = driver.sample(now, null);
  assert.equal(silent.pitch, 0);
  assert.equal(silent.body, 0);
  assert.ok(silent.parameters.AngleZ > 7.5);
  let spoken;
  for (let now = 1020; now <= 1320; now += 20) spoken = driver.sample(now, { opening: 0.8 });
  assert.ok(spoken.pitch > 0 && spoken.body > 0 && spoken.speaking > 0.6);
  let stopped;
  for (let now = 1340; now <= 7000; now += 20) stopped = driver.sample(now, null);
  assert.ok(Math.abs(stopped.parameters.AngleZ) < 0.001 && stopped.body < 0.01);
});

test('muted or text-only replies still play nod, shake, tilt, and wave without audio', () => {
  const driver = createPerformance();
  driver.set({ pose: 'greet', gesture: 'nod', motion: 'wave', energy: 0.6 }, 0, { expectSpeech: false });
  let maxPitch = 0;
  let maxWave = 0;
  for (let now = 0; now <= 1000; now += 20) {
    const frame = driver.sample(now, null);
    maxPitch = Math.max(maxPitch, Math.abs(frame.pitch));
    maxWave = Math.max(maxWave, Math.abs(frame.wave));
  }
  assert.ok(maxPitch > 1.5);
  assert.ok(maxWave > 0.05);

  driver.set({ pose: 'curious', gesture: 'tilt', energy: 0.7 }, 2000, { expectSpeech: false });
  let maxRoll = 0;
  for (let now = 2000; now <= 3200; now += 20) {
    maxRoll = Math.max(maxRoll, Math.abs(driver.sample(now, null).roll));
  }
  assert.ok(maxRoll > 3);
});

test('reduced motion retains facial expression but removes head, body, and wave movement', () => {
  const driver = createPerformance();
  driver.set({ pose: 'celebrate', gesture: 'shake', motion: 'wave', energy: 1 }, 0, { expectSpeech: false });
  let frame;
  for (let now = 0; now < 1000; now += 20) frame = driver.sample(now, { opening: 1 }, true);
  assert.equal(frame.parameters.AngleZ, 0);
  assert.equal(frame.parameters.LeanInput, 0);
  assert.equal(frame.yaw, 0);
  assert.equal(frame.pitch, 0);
  assert.equal(frame.body, 0);
  assert.equal(frame.wave, 0);
  assert.ok(frame.parameters.ParamMouthForm > 0.6);
  assert.ok(frame.parameters.EyeSmile > 0.5);
});

test('silent audio does not start a gesture before the first spoken syllable when speech is expected', () => {
  const driver = createPerformance();
  driver.set({ gesture: 'nod', energy: 1 }, 0, { expectSpeech: true });
  for (let now = 0; now < 2000; now += 20) {
    const frame = driver.sample(now, { opening: 0 });
    assert.equal(frame.pitch, 0);
    assert.equal(frame.body, 0);
  }
  let spoken;
  for (let now = 2000; now <= 2300; now += 20) spoken = driver.sample(now, { opening: 0.8 });
  assert.ok(spoken.pitch > 1 && spoken.body > 0);
});

test('interruption retargets smoothly and hiding the stage clears old movement', () => {
  const driver = createPerformance();
  driver.set({ pose: 'curious' }, 0);
  driver.sample(0, null);
  const first = driver.sample(200, null).parameters.AngleZ;
  driver.set({ pose: 'shrug' }, 200);
  const next = driver.sample(220, null).parameters.AngleZ;
  assert.ok(next < first && next > POSE_PRESETS.shrug.AngleZ);
  driver.reset();
  const reset = driver.sample(1000000, null);
  assert.ok(Object.values(reset.parameters).every((value) => value === 0));
  assert.equal(reset.pitch, 0);
});

test('irregular frames and stream gaps never generate an invalid rig pose', () => {
  const driver = createPerformance();
  driver.set({ pose: 'celebrate', gesture: 'shake', motion: 'wave', energy: 1e20 }, 0, { expectSpeech: true });
  for (const now of [0, 17, 110, 900, 5000, 5001, 50000]) {
    const frame = driver.sample(now, now === 900 ? null : { opening: 100 });
    for (const [key, value] of Object.entries(frame.parameters)) {
      assert.ok(Number.isFinite(value));
      assert.ok(value >= Math.min(0, PARAMETER_LIMITS[key][0]) && value <= PARAMETER_LIMITS[key][1]);
    }
    assert.ok(Number.isFinite(frame.pitch + frame.yaw + frame.roll + frame.body + frame.wave));
  }
});


test('curated professor, playful, and surprised poses activate safe toggles and attention reacts smoothly', () => {
  const driver = createPerformance();
  driver.set({ pose: 'professor', motion: 'point', energy: 0.4 }, 0);
  let frame;
  for (let now = 0; now <= 1000; now += 20) frame = driver.sample(now, null);
  assert.ok(frame.parameters.key11 > 0.95);
  assert.equal(frame.parameters.key6, 0);

  driver.set({ pose: 'default' }, 1000);
  driver.setAttention('recording');
  for (let now = 1020; now <= 2000; now += 20) frame = driver.sample(now, null);
  assert.ok(frame.parameters.LeanInput < -9);
  assert.ok(frame.parameters.EyeSmile > 0.2);

  // Reduced motion keeps facial toggles like glasses while smoothly decaying body/head lean to 0.
  driver.set({ pose: 'professor' }, 2000);
  for (let now = 2020; now <= 4000; now += 20) frame = driver.sample(now, null, true);
  assert.ok(frame.parameters.key11 > 0.95);
  assert.ok(Math.abs(frame.parameters.LeanInput) < 0.001);
});

test('cancelExpectedSpeech unblocks queued gesture when TTS fails or times out', () => {
  const driver = createPerformance();
  driver.set({ pose: 'encourage', gesture: 'nod', energy: 0.6 }, 0, { expectSpeech: true });
  assert.equal(driver.sample(500, null).pitch, 0);
  driver.cancelExpectedSpeech(600);
  let maxPitch = 0;
  for (let now = 620; now <= 1500; now += 20) {
    maxPitch = Math.max(maxPitch, Math.abs(driver.sample(now, null).pitch));
  }
  assert.ok(maxPitch > 1.0);
});
