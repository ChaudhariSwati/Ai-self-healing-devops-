'use strict';

// Express API + static frontend for the resource-bounded self-healing demo.
const express = require('express');
const path = require('path');
const { assertChaosSafety, createChaosAuth } = require('./chaos-safety');

function createApp() {
  const enabled = String(process.env.ENABLE_CHAOS).toLowerCase() === 'true';
  const token = process.env.CHAOS_TOKEN || '';
  assertChaosSafety({ enabled, token });
  const requireChaosAuth = createChaosAuth({ enabled, token });
  const app = express();
  app.use(express.json());
  app.use(express.static(path.join(__dirname, 'public')));

  const VERSION_DEFAULT = process.env.APP_VERSION || 'v2.0-bad-capable';
  const MEM_CAP_MB = 512;
  let version = VERSION_DEFAULT;
  let items = [{ id: 1, text: 'Welcome to the self-healing demo app' }];
  let chaos = { badDeploy: false, replicas: 1 };
  let leak = [], leakTimer = null, burnTimer = null;
  let reqCount = 0, errCount = 0;

  app.get('/health', (req, res) => res.json({ status: 'ok', version }));
  app.get('/api/items', (req, res) => {
    reqCount++;
    if (chaos.badDeploy && Math.random() < 0.45) {
      errCount++;
      return res.status(500).json({ error: 'regression in ' + version });
    }
    res.json(items);
  });
  app.post('/api/items', (req, res) => {
    items.push({ id: Date.now(), text: String(req.body.text || '').slice(0, 200) });
    res.status(201).json(items);
  });

  let lastCpu = process.cpuUsage(), lastT = Date.now(), cpuPct = 0;
  const metricsTimer = setInterval(() => {
    const now = Date.now(), c = process.cpuUsage(lastCpu);
    cpuPct = Math.min(100, ((c.user + c.system) / 1000) / (now - lastT) * 100);
    lastCpu = process.cpuUsage();
    lastT = now;
  }, 1000);
  if (typeof metricsTimer.unref === 'function') metricsTimer.unref();
  const memPct = () => Math.min(100, process.memoryUsage().rss / 1048576 / MEM_CAP_MB * 100);
  app.get('/metrics.json', (req, res) => res.json({
    cpu: cpuPct, mem: memPct(), version, replicas: chaos.replicas,
  }));
  app.get('/metrics', (req, res) => {
    res.type('text/plain').send(
      `# TYPE app_cpu_percent gauge\napp_cpu_percent ${cpuPct.toFixed(1)}\n` +
      `# TYPE app_memory_percent gauge\napp_memory_percent ${memPct().toFixed(1)}\n` +
      `# TYPE app_requests_total counter\napp_requests_total ${reqCount}\n` +
      `# TYPE app_errors_total counter\napp_errors_total ${errCount}\n`);
  });

  app.post('/chaos/cpu', requireChaosAuth, (req, res) => {
    if (burnTimer) clearInterval(burnTimer);
    burnTimer = setInterval(() => {
      const ms = 700 / Math.pow(chaos.replicas, 3);
      const end = Date.now() + ms;
      while (Date.now() < end) {}
    }, 1000);
    res.json({ injected: 'cpu_overload' });
  });
  app.post('/chaos/memory', requireChaosAuth, (req, res) => {
    if (leakTimer) clearInterval(leakTimer);
    leakTimer = setInterval(() => {
      if (memPct() < 92) leak.push(Buffer.alloc(8 * 1024 * 1024, 1));
    }, 100);
    res.json({ injected: 'memory_exhaustion' });
  });
  app.post('/chaos/bad-deploy', requireChaosAuth, (req, res) => {
    chaos.badDeploy = true;
    res.json({ injected: 'bad_deployment' });
  });
  app.post('/chaos/crash', requireChaosAuth, (req, res) => {
    res.json({ injected: 'container_crash' });
    setTimeout(() => process.exit(1), 100);
  });

  app.post('/admin/scale', requireChaosAuth, (req, res) => {
    chaos.replicas = Math.max(1, Math.min(5, +req.body.replicas || 1));
    if (chaos.replicas >= 2 && burnTimer) {
      clearInterval(burnTimer);
      burnTimer = null;
    }
    res.json({ replicas: chaos.replicas });
  });
  app.post('/admin/reset', requireChaosAuth, (req, res) => {
    if (burnTimer) clearInterval(burnTimer);
    if (leakTimer) clearInterval(leakTimer);
    burnTimer = leakTimer = null;
    leak = [];
    chaos = { badDeploy: false, replicas: 1 };
    version = VERSION_DEFAULT;
    res.json({ ok: true, version });
  });
  app.post('/admin/rollback', requireChaosAuth, (req, res) => {
    version = 'v1.9-stable';
    chaos.badDeploy = false;
    res.json({ ok: true, version });
  });
  app.post('/admin/restart', requireChaosAuth, (req, res) => {
    res.json({ ok: true, restarting: true });
    setTimeout(() => process.exit(0), 100);
  });

  if (VERSION_DEFAULT.includes('stable')) chaos.badDeploy = false;
  return app;
}

function startServer() {
  const app = createApp();
  const port = Number(process.env.PORT || 3000);
  const host = process.env.HOST || '127.0.0.1';
  return app.listen(port, host, () => {
    console.log(`demo app listening on ${host}:${port}`);
  });
}

if (require.main === module) startServer();

module.exports = { createApp, startServer };
