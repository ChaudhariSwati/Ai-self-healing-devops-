'use strict';

const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const MIN_TOKEN_LENGTH = 32;

function isBoundedDocker(root = '/') {
  const dockerMarker = path.join(root, '.dockerenv');
  if (!fs.existsSync(dockerMarker)) return false;

  const read = file => {
    try { return fs.readFileSync(path.join(root, file), 'utf8').trim(); }
    catch (error) { return null; }
  };

  const memoryV2 = read('sys/fs/cgroup/memory.max');
  const memoryV1 = read('sys/fs/cgroup/memory/memory.limit_in_bytes');
  const memoryLimit = memoryV2 && memoryV2 !== 'max'
    ? Number(memoryV2)
    : Number(memoryV1);
  const memoryBounded = Number.isFinite(memoryLimit) && memoryLimit > 0 && memoryLimit < 2 ** 60;

  const cpuV2 = read('sys/fs/cgroup/cpu.max');
  let cpuBounded = false;
  if (cpuV2) {
    const [quota, period] = cpuV2.split(/\s+/).map(Number);
    cpuBounded = Number.isFinite(quota) && quota > 0 && Number.isFinite(period) && period > 0;
  } else {
    const quota = Number(read('sys/fs/cgroup/cpu/cpu.cfs_quota_us'));
    const period = Number(read('sys/fs/cgroup/cpu/cpu.cfs_period_us'));
    cpuBounded = Number.isFinite(quota) && quota > 0 && Number.isFinite(period) && period > 0;
  }

  return memoryBounded && cpuBounded;
}

function assertChaosSafety({ enabled, token, root = '/' }) {
  if (!enabled) return;
  if (typeof token !== 'string' || token.length < MIN_TOKEN_LENGTH) {
    throw new Error(`CHAOS_TOKEN must be at least ${MIN_TOKEN_LENGTH} characters when chaos is enabled`);
  }
  if (!isBoundedDocker(root)) {
    throw new Error('Chaos requires a Docker container with finite CPU and memory cgroup limits');
  }
}

function createChaosAuth({ enabled, token }) {
  return (req, res, next) => {
    if (!enabled) return res.sendStatus(404);
    const provided = req.get('X-Chaos-Token') || '';
    const expectedBuffer = Buffer.from(token || '');
    const providedBuffer = Buffer.from(provided);
    const authorized = expectedBuffer.length >= MIN_TOKEN_LENGTH
      && expectedBuffer.length === providedBuffer.length
      && crypto.timingSafeEqual(expectedBuffer, providedBuffer);
    if (!authorized) return res.status(401).json({ error: 'valid X-Chaos-Token required' });
    next();
  };
}

module.exports = { assertChaosSafety, createChaosAuth, isBoundedDocker, MIN_TOKEN_LENGTH };
