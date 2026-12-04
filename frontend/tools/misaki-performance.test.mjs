import assert from 'node:assert/strict';
import test from 'node:test';
import { cleanPerformance, createPerformance, PARAMETER_LIMITS } from '../js/misaki-performance.js';

test('only expressive parameters can be driven and every value stays finite and bounded', () => {
  const value = cleanPerformance({ parameters: { AngleX: 1000, AngleY: NaN, Clothes2: 1, ParamMouthOpenY: 1 }, energy: Infinity, gesture: 'arbitrary' });
  assert.deepEqual(value, { parameters: { AngleX: 12 }, energy: 0.35, gesture: 'none', motion: 'auto' });
});

test('head and body react to actual speech, not to an outstanding network request', () => {
  const driver = createPerformance();
  driver.set({ parameters: { AngleZ: 4 }, gesture: 'nod', energy: 0.5 }, 0);
  let silent;
  for (let now = 0; now <= 1000; now += 20) silent = driver.sample(now, null);
  assert.equal(silent.pitch, 0); assert.equal(silent.body, 0);
  assert.ok(silent.parameters.AngleZ > 3.9);
  let spoken;
  for (let now = 1020; now <= 1320; now += 20) spoken = driver.sample(now, { opening: 0.8 });
  assert.ok(spoken.pitch > 0 && spoken.body > 0 && spoken.speaking > 0.6);
  let stopped;
  for (let now = 1340; now <= 7000; now += 20) stopped = driver.sample(now, null);
  assert.ok(Math.abs(stopped.parameters.AngleZ) < 0.001 && stopped.body < 0.01);
});

test('reduced motion retains expression but removes procedural head movement', () => {
  const driver = createPerformance();
  driver.set({ parameters: { AngleX: 10, ParamMouthForm: 0.4 }, gesture: 'shake', energy: 1 }, 0);
  let frame;
  for (let now = 0; now < 1000; now += 20) frame = driver.sample(now, { opening: 1 }, true);
  assert.equal(frame.parameters.AngleX, 0);
  assert.equal(frame.yaw, 0); assert.equal(frame.pitch, 0); assert.equal(frame.body, 0);
  assert.ok(frame.parameters.ParamMouthForm > 0.39);
});

test('silent audio does not start a gesture before the first spoken syllable', () => {
  const driver = createPerformance();
  driver.set({ gesture: 'nod', energy: 1 }, 0);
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
  driver.set({ parameters: { AngleX: 12 } }, 0);
  driver.sample(0, null);
  const first = driver.sample(100, null).parameters.AngleX;
  driver.set({ parameters: { AngleX: -12 } }, 100);
  const next = driver.sample(116, null).parameters.AngleX;
  assert.ok(next < first && next > -12);
  driver.reset();
  const reset = driver.sample(1000000, null);
  assert.ok(Object.values(reset.parameters).every(value => value === 0));
  assert.equal(reset.pitch, 0);
});

test('irregular frames and stream gaps never generate an invalid rig pose', () => {
  const driver = createPerformance();
  driver.set({ parameters: Object.fromEntries(Object.keys(PARAMETER_LIMITS).map(key => [key, 1e20])), gesture: 'shake', energy: 1 }, 0);
  for (const now of [0, 17, 110, 900, 5000, 5001, 50000]) {
    const frame = driver.sample(now, now === 900 ? null : { opening: 100 });
    for (const [key, value] of Object.entries(frame.parameters)) {
      assert.ok(Number.isFinite(value));
      assert.ok(value >= Math.min(0, PARAMETER_LIMITS[key][0]) && value <= PARAMETER_LIMITS[key][1]);
    }
    assert.ok(Number.isFinite(frame.pitch + frame.yaw + frame.roll + frame.body));
  }
});

test('body and arm offsets can combine with a custom expression and a wave', () => {
  const driver = createPerformance();
  driver.set({ parameters: { PositionX: 4, LeanInput: -6, EyeSmile: 0.5, ParamMouthForm: 0.3, Param62: 0.15 }, motion: 'wave', energy: 0.6 }, 0);
  let frame;
  for (let now = 0; now < 1000; now += 20) frame = driver.sample(now, { opening: 0.8 });
  assert.ok(frame.parameters.PositionX > 3.9 && frame.parameters.LeanInput < -5.9);
  assert.ok(frame.parameters.EyeSmile > 0.49 && frame.parameters.Param62 > 0.14);
  assert.ok(Math.abs(frame.wave) > 0.001);
  for (let now = 1000; now < 4000; now += 20) frame = driver.sample(now, { opening: 0.8 }, true);
  assert.ok(Math.abs(frame.parameters.PositionX) < 0.001 && Math.abs(frame.parameters.Param62) < 0.001);
  assert.ok(frame.parameters.EyeSmile > 0.49); assert.equal(frame.wave, 0);
});
