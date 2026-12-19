'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');
const { assertChaosSafety, createChaosAuth, isBoundedDocker } = require('../chaos-safety');
const { createApp } = require('../server');

function makeCgroup(root, { memory = '268435456', cpu = '50000 100000' } = {}) {
  fs.mkdirSync(path.join(root, 'sys/fs/cgroup'), { recursive: true });
  fs.writeFileSync(path.join(root, '.dockerenv'), '');
  fs.writeFileSync(path.join(root, 'sys/fs/cgroup/memory.max'), memory);
  fs.writeFileSync(path.join(root, 'sys/fs/cgroup/cpu.max'), cpu);
}

test('chaos is safe only in a Docker container with finite CPU and memory limits', t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'chaos-safety-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));

  makeCgroup(root);
  assert.equal(isBoundedDocker(root), true);
  assert.doesNotThrow(() => assertChaosSafety({ enabled: true, token: 'x'.repeat(32), root }));

  makeCgroup(root, { memory: 'max' });
  assert.equal(isBoundedDocker(root), false);
  assert.throws(() => assertChaosSafety({ enabled: true, token: 'x'.repeat(32), root }), /finite CPU and memory/);
});

test('chaos requires a strong token when enabled and is allowed to remain disabled', () => {
  assert.doesNotThrow(() => assertChaosSafety({ enabled: false, token: '' }));
  assert.throws(() => assertChaosSafety({ enabled: true, token: 'short' }), /at least 32 characters/);
});

test('chaos auth fails closed when disabled and rejects missing or invalid tokens', () => {
  const response = () => ({
    statusCode: 200,
    status(code) { this.statusCode = code; return this; },
    json(body) { this.body = body; return this; },
    sendStatus(code) { this.statusCode = code; return this; },
  });
  const request = token => ({ get: () => token });
  const token = 's'.repeat(32);
  let nextCalled = false;

  createChaosAuth({ enabled: false, token })(request(token), response(), () => { nextCalled = true; });
  assert.equal(nextCalled, false);

  const missing = response();
  createChaosAuth({ enabled: true, token })(request(''), missing, () => { nextCalled = true; });
  assert.equal(missing.statusCode, 401);
  assert.equal(nextCalled, false);

  const valid = response();
  createChaosAuth({ enabled: true, token })(request(token), valid, () => { nextCalled = true; });
  assert.equal(nextCalled, true);
});

test('victim chaos and admin routes are hidden by default', async t => {
  const previous = process.env.ENABLE_CHAOS;
  process.env.ENABLE_CHAOS = 'false';
  const app = createApp();
  if (previous === undefined) delete process.env.ENABLE_CHAOS;
  else process.env.ENABLE_CHAOS = previous;
  const server = app.listen(0, '127.0.0.1');
  t.after(() => new Promise(resolve => server.close(resolve)));
  await new Promise(resolve => server.once('listening', resolve));
  const port = server.address().port;

  for (const route of [
    '/chaos/cpu', '/chaos/memory', '/chaos/bad-deploy', '/chaos/crash',
    '/admin/scale', '/admin/reset', '/admin/rollback', '/admin/restart',
  ]) {
    const response = await fetch(`http://127.0.0.1:${port}${route}`, { method: 'POST' });
    assert.equal(response.status, 404, route);
  }
});
